import SwiftUI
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
        json["can_change_seat_limit"] = true
        json["billing"] = ["currency": "usd", "provider": provider, "comped": provider == "comp", "month": "2026-12",
                           "paid_through": provider == "comp" ? NSNull() : 1798761600 as Any, "pending_plan": NSNull(),
                           "base_cents": provider == "comp" ? 0 : 4900, "teammate_cents": provider == "comp" ? 0 : 600,
                           "active_teammates": [], "teammates_so_far_cents": 0, "teammates_so_far_rounded_cents": 0,
                           "last_month": NSNull(), "agreed": NSNull(), "next_rates": NSNull()]
        json["invites"] = [["id": 2, "email": "casey@example.invalid", "role": "member", "invited_by": "maya",
                            "created_date": "2026-11-27 21:25:54.590255", "expire_date": "2026-12-11 21:25:54.590255"]]
        json["join_link"] = ["url": "https://localhost/team/join/ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G",
                             "created_date": "2026-11-27 21:25:43.846609"]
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
        XCTAssertEqual(TeamDialogRules.abilities(owner), TeamDialogAbilities(rename: true, invite: true, inviteManagers: false,
                                                                            handOver: true, leave: false, fullActivity: true))
        XCTAssertEqual(TeamDialogRules.abilities(manager), TeamDialogAbilities(rename: true, invite: true, inviteManagers: false,
                                                                              handOver: false, leave: true, fullActivity: true))
        XCTAssertEqual(TeamDialogRules.abilities(memberTeam), TeamDialogAbilities(rename: true, invite: true, inviteManagers: false,
                                                                                 handOver: false, leave: true, fullActivity: true))
        XCTAssertFalse(TeamDialogRules.abilities(team("owner", status: "inactive")).invite,
                       "A team whose plan ended takes no invites (Team.invite_by_email)")
        var withoutInvites = teamJSON("manager")
        withoutInvites["invites"] = nil
        XCTAssertFalse(TeamDialogRules.abilities(try XCTUnwrap(TeamDialogTeam(json: withoutInvites))).invite,
                       "Inviting follows the answer listing invites, never the role's name")
        XCTAssertNil(TeamDialogTeam(json: NSNull()), "An account on no team gets no team, and nothing to do with one")

        // TeamDialogTests.swift: flat-team principle — every active teammate removes any other non-owner teammate; no role changes.
        let otherManager = member(28, "casey", "manager")
        let five = team("manager", extraMembers: [otherManager])
        func controls(_ team: TeamDialogTeam, _ viewerId: Int, _ userId: Int) -> TeamSeatControls {
            TeamDialogRules.seatControls(team, viewer: viewer(viewerId), member: team.members.first { $0.userId == userId }!)
        }
        XCTAssertEqual(controls(owner, 23, 23), TeamSeatControls())
        XCTAssertEqual(controls(owner, 23, 24), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(owner, 23, 25), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(five, 24, 25), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(five, 24, 28), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(five, 24, 23), TeamSeatControls(), "Nobody removes the owner")
        XCTAssertEqual(controls(five, 24, 24), TeamSeatControls(changeRole: false, remove: false, leave: true))
        XCTAssertEqual(controls(memberTeam, 25, 26), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(memberTeam, 25, 25), TeamSeatControls(changeRole: false, remove: false, leave: true))
        XCTAssertTrue(TeamDialogViewer(userId: nil, username: "priya").isSelf(memberTeam.members[2]),
                      "Before the feed list gives the viewer's id, they are known by their username")

        XCTAssertEqual(TeamDialogRules.handOverCandidates(owner).map(\.username), ["devon", "priya", "jordan"])
    }

    // MARK: - Taking the team over

    /// GET /team/'s transfer as the teammate asked to take the team over reads it (apps/team/client_billing.py
    /// transfer_terms): what they pay from the day they pay, or a comp's nothing.
    private func transferJSON(_ terms: [String: Any]) -> [String: Any] {
        ["pending_owner_id": 24, "pending_owner": "devon", "expire_date": "2026-12-07 10:00:00", "is_pending_owner": true,
         "plan": "team"].merging(terms) { $1 }
    }

    private let paidTerms: [String: Any] = [
        "currency": "usd", "base_cents": 5500, "teammate_cents": 700, "rate_version": 2, "seat_limit": 10,
        "message": "It's $55 a month, plus $7 for each other teammate who reads a story that month. The team keeps its maximum size of 10 people.",
    ]

    /// Rule: a take over is free only when the server says so, with no rate version or with both prices 0. A paid one
    /// shows what it costs and goes to the web, and a transfer whose prices are missing is never read as a comp.
    func test_aTakeOverIsAcceptedInTheAppOnlyWhenTheServerSaysItIsFree() throws {
        let comp = try XCTUnwrap(TeamDialogTransfer(json: transferJSON([
            "currency": "usd", "base_cents": 0, "teammate_cents": 0, "rate_version": NSNull(), "seat_limit": 10,
            "message": "The team's plan is free, so there's nothing to pay."])))
        XCTAssertTrue(TeamDialogRules.acceptsHandOverInApp(comp))
        XCTAssertTrue(try XCTUnwrap(TeamDialogTransfer(json: transferJSON(["rate_version": NSNull()]))).comped,
                      "No rate version to agree to is a comp")
        let paid = try XCTUnwrap(TeamDialogTransfer(json: transferJSON(paidTerms)))
        XCTAssertFalse(TeamDialogRules.acceptsHandOverInApp(paid), "Taking over a team that is paid for is paying for it on the web")
        let unpriced = try XCTUnwrap(TeamDialogTransfer(json: transferJSON(["monthly_price": 79])))
        XCTAssertFalse(TeamDialogRules.acceptsHandOverInApp(unpriced), "A transfer whose prices are missing is not a comp")

        let manager = team("manager", transfer: transferJSON(paidTerms))
        XCTAssertEqual(paid.message, paidTerms["message"] as? String)
        XCTAssertEqual(TeamDialogText.transferMost(paid), "At its maximum size of 10 people, the team costs at most $118 a month.")
        XCTAssertEqual(TeamDialogText.transferText(manager, paid),
                       "From the day you pay, the team is yours, and maya stays on as a member. This request runs out on December 7, 2026.")
        XCTAssertNil(TeamDialogText.transferMost(comp), "A comp costs nothing at any size")
        XCTAssertEqual(TeamDialogText.transferText(manager, comp), "maya stays on as a member. This request runs out on December 7, 2026.")

        // TeamDialogTests.swift: an Accept the server turns away for a paid team shows its words.
        let requests = Requests()
        let model = loadedModel("manager", viewerId: 24, requests: requests)
        model.send(.acceptHandOver)
        requests.sent.last?.done(["code": -1, "reason": "transfer_needs_payment", "message": "To take over this team, buy its plan."])
        XCTAssertEqual(model.errors["transfer"], "To take over this team, buy its plan.")
    }

    // MARK: - The team's size

    /// Rule: everyone sees the team's maximum size the owner sets and the places used, and a team at its maximum says
    /// who can raise it. No size is made up when the answer has none.
    func test_theTeamSizeIsTheMaximumTheOwnerSet() throws {
        var json = teamJSON("manager")
        json["seat_limit"] = 25
        let big = try XCTUnwrap(TeamDialogTeam(json: json))
        XCTAssertEqual(TeamDialogText.teamSize(big, limit: 25), "4 of a maximum of 25 people")
        XCTAssertEqual(TeamDialogText.openPlaces(big, limit: 25), "21 places are open")
        XCTAssertFalse(TeamDialogText.isFull(big))
        json["seat_limit"] = 5
        XCTAssertEqual(TeamDialogText.openPlaces(try XCTUnwrap(TeamDialogTeam(json: json)), limit: 5), "1 place is open")
        json["seat_limit"] = 4
        let full = try XCTUnwrap(TeamDialogTeam(json: json))
        XCTAssertTrue(TeamDialogText.isFull(full))
        XCTAssertEqual(TeamDialogText.openPlaces(full, limit: 4), "Every place is taken")
        XCTAssertEqual(TeamDialogText.fullLine(full),
                       "The team is at its maximum size, so nobody can join until a place opens or you raise it.")
        var lockedJSON = json
        lockedJSON["can_change_seat_limit"] = false
        XCTAssertEqual(TeamDialogText.fullLine(try XCTUnwrap(TeamDialogTeam(json: lockedJSON))),
                       "The team is at its maximum size, so nobody can join until a place opens or the owner raises it.")
        var ownerJSON = teamJSON("owner")
        ownerJSON["seat_limit"] = 4
        XCTAssertEqual(TeamDialogText.fullLine(try XCTUnwrap(TeamDialogTeam(json: ownerJSON))),
                       "The team is at its maximum size, so nobody can join until a place opens or you raise it.")

        json["seat_limit"] = nil
        let unsized = try XCTUnwrap(TeamDialogTeam(json: json))
        XCTAssertNil(unsized.seatLimit, "An answer without a size gets none made up")
        XCTAssertFalse(TeamDialogText.isFull(unsized))
    }

    /// Rule: the owner's formatted bill (an amount and a date for every reader) is built only to draw the Billing tab,
    /// and once for each payload: never while another tab shows, however often the dialog redraws, and not again when
    /// the same payload is redrawn. The dialog is drawn for real, with 200 readers on the bill.
    func test_theBillIsBuiltOnlyToDrawBilling_onceForEachPayload() throws {
        var json = teamJSON("owner", provider: "stripe")
        var billing = json["billing"] as? [String: Any] ?? [:]
        billing["active_teammates"] = (0..<200).map { index -> [String: Any] in
            ["user_id": 1000 + index, "username": "reader\(index)", "first_read_date": 1798761600 + index * 60, "cents": 600]
        }
        json["billing"] = billing
        let requests = Requests()
        let model = TeamDialogModel(tab: .members, viewer: viewer(23), requests: requests)
        var builds = 0
        model.buildBill = { team in
            builds += 1
            return TeamBillingRules.tab(team)
        }
        model.reload()
        requests.sent.last?.done(["code": 1, "team": json])

        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        let host = UIHostingController(rootView: TeamDialogView(model: model, close: {}))
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            previousWindow?.makeKeyAndVisible()
        }
        func redraw(_ times: Int) {
            for _ in 0..<times {
                model.objectWillChange.send()
                RunLoop.main.run(until: Date().addingTimeInterval(0.1))
                host.view.layoutIfNeeded()
            }
        }

        redraw(6)
        XCTAssertEqual(TeamDialogRules.tabs(model.team).last, .billing, "The owner gets the Billing tab")
        XCTAssertEqual(builds, 0, "Members, with the Billing tab in the bar, builds no bill")
        model.select(.billing)
        redraw(6)
        XCTAssertEqual(builds, 1, "Billing builds the bill once, however often it is redrawn")

        // TeamDialogTests.swift: the team is read again, a new payload, which is built once more.
        model.reload()
        requests.sent.last?.done(["code": 1, "team": json])
        redraw(4)
        XCTAssertEqual(builds, 2)
        model.select(.members)
        redraw(4)
        XCTAssertEqual(builds, 2, "Going back to Members builds nothing")
    }

    /// Rule: Flat-team principle — every active teammate gets the Billing tab when billing is in the payload.
    func test_allTeammatesGetTheBillingTab() throws {
        XCTAssertEqual(TeamDialogRules.tabs(team("owner", provider: "stripe")),
                       [.members, .groups, .activity,
                        .folders, .sources, .searchAI, .digests,
                        .coverage, .notifications, .usage,
                        .integrations, .security, .billing])
        for role in ["manager", "member"] {
            var json = teamJSON("owner", provider: "stripe")
            json["role"] = role
            let teammate = try XCTUnwrap(TeamDialogTeam(json: json))
            XCTAssertTrue(TeamDialogRules.tabs(teammate).contains(.billing), role)
            XCTAssertNotNil(TeamBillingRules.tab(teammate), role)
            XCTAssertEqual(TeamDialogRules.shownTab(.billing, team: teammate), .billing, role)
        }
        XCTAssertFalse(TeamDialogRules.tabs(nil).contains(.billing), "Before the team is read there is no Billing")
        XCTAssertEqual(TeamBillingText.teammateLine(team("member")), "maya owns this team and pays for its plan.")
        XCTAssertEqual(TeamBillingText.teammateLine(team("member", status: "inactive")),
                       "The team's plan has ended. When maya pays for it again, the team comes straight back.")
    }

    /// Rule: the team dialog exposes 4 grouped sections (Team, Content, Monitoring, Settings) containing all 13
    /// first-class screens in section order for every teammate (Owner and Member), each with a non-empty title,
    /// a real SF Symbol, and matching section ownership.
    func test_fourSectionsAndThirteenTabsInSectionOrderForEveryTeammate() throws {
        let expectedSections: [(TeamDialogSection, String, [TeamDialogTab])] = [
            (.team, "Team", [.members, .groups, .activity]),
            (.content, "Content", [.folders, .sources, .searchAI, .digests]),
            (.monitoring, "Monitoring", [.coverage, .notifications, .usage]),
            (.settings, "Settings", [.integrations, .security, .billing]),
        ]
        XCTAssertEqual(TeamDialogSection.allCases, expectedSections.map(\.0))
        for (section, title, tabs) in expectedSections {
            XCTAssertEqual(section.title, title)
            XCTAssertEqual(section.tabs, tabs)
            for tab in tabs {
                XCTAssertEqual(tab.section, section, "\(tab.rawValue) must belong to \(section.rawValue)")
            }
        }

        let expectedTabs = expectedSections.flatMap(\.2)
        XCTAssertEqual(expectedTabs.count, 13)
        XCTAssertEqual(TeamDialogTab.allCases, expectedTabs)
        XCTAssertEqual(expectedTabs.map(\.rawValue), [
            "members", "groups", "activity",
            "folders", "sources", "search_ai", "digests",
            "coverage", "notifications", "usage",
            "integrations", "security", "billing",
        ])

        for tab in TeamDialogTab.allCases {
            XCTAssertFalse(tab.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, tab.rawValue)
            XCTAssertFalse(tab.symbolName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, tab.rawValue)
            XCTAssertNotNil(UIImage(systemName: tab.symbolName), "Missing SF Symbol '\(tab.symbolName)' for \(tab.rawValue)")
        }

        let ownerTeam = team("owner")
        let memberTeam = team("member")
        XCTAssertEqual(TeamDialogRules.tabs(ownerTeam), expectedTabs, "Owner sees all 13 tabs in section order")
        XCTAssertEqual(TeamDialogRules.tabs(memberTeam), expectedTabs, "Member sees all 13 tabs in section order")
        XCTAssertEqual(TeamDialogRules.sections(ownerTeam).map(\.section), TeamDialogSection.allCases)
        XCTAssertEqual(TeamDialogRules.sections(memberTeam).map(\.section), TeamDialogSection.allCases)
        XCTAssertTrue(TeamDialogRules.tabs(nil).isEmpty)
        XCTAssertTrue(TeamDialogRules.sections(nil).isEmpty)
        XCTAssertEqual(TeamDialogRules.shownTab(.groups, team: nil), .members)
        XCTAssertEqual(TeamDialogRules.shownTab(.groups, team: memberTeam), .groups)
    }

    /// Rule: sidebarMeta formats teammate count using the native Localizable.stringsdict plural ("%@ teammates")
    /// and appends Enterprise when on an Enterprise plan.
    func test_sidebarMetaUsesNativePluralForTeammateCount() throws {
        var soloJSON = teamJSON("owner")
        soloJSON["members"] = [member(23, "maya", "owner")]
        let solo = try XCTUnwrap(TeamDialogTeam(json: soloJSON))
        XCTAssertEqual(TeamDialogText.sidebarMeta(solo), "1 teammate")

        let standard = team("owner")
        XCTAssertEqual(TeamDialogText.sidebarMeta(standard), "4 teammates")

        var enterpriseJSON = teamJSON("owner")
        enterpriseJSON["plan"] = "team_enterprise"
        let enterprise = try XCTUnwrap(TeamDialogTeam(json: enterpriseJSON))
        XCTAssertEqual(TeamDialogText.sidebarMeta(enterprise), "4 teammates · Enterprise")
    }

    /// Rule: selecting any promoted first-class screen — or opening the dialog directly on it before GET /team/
    /// returns — loads its backing model endpoints, and leaving Integrations clears transient raw API key secrets.
    func test_selectingAndOpeningPromotedTabsLoadsTheirModelsAndClearsTransientSecrets() throws {
        let requests = Requests()
        let model = loadedModel("member", viewerId: 25, requests: requests)

        let promotedExpectations: [(tab: TeamDialogTab, expectedPaths: [String], forbiddenPaths: [String])] = [
            (.groups, ["/team/groups", "/team/workspaces"], ["/team/usage_dashboard", "/team/security/auth", "/team/compliance"]),
            (.sources, ["/team/library"], []),
            (.searchAI, ["/team/ai/prompts"], []),
            (.digests, ["/team/digests"], []),
            (.usage, ["/team/usage_dashboard"], ["/team/groups", "/team/workspaces", "/team/security/auth", "/team/compliance"]),
            (.integrations, ["/team/integrations"], []),
            (.security, ["/team/sso", "/team/security/auth", "/team/compliance"], ["/team/groups", "/team/workspaces", "/team/usage_dashboard"]),
        ]
        for (tab, expectedPaths, forbiddenPaths) in promotedExpectations {
            let before = requests.sent.count
            model.select(tab)
            let addedPaths = requests.sent.dropFirst(before).map(\.path)
            for expectedPath in expectedPaths {
                XCTAssertTrue(addedPaths.contains(expectedPath),
                              "Selecting .\(tab.rawValue) should request \(expectedPath), got \(addedPaths)")
            }
            for forbiddenPath in forbiddenPaths {
                XCTAssertFalse(addedPaths.contains(forbiddenPath),
                               "Selecting .\(tab.rawValue) should not request \(forbiddenPath), got \(addedPaths)")
            }
        }

        // Opening directly on a promoted tab triggers its load as soon as GET /team/ arrives.
        let directRequests = Requests()
        let direct = TeamDialogModel(tab: .digests, viewer: viewer(25), requests: directRequests)
        direct.reload()
        directRequests.sent.first?.done(["code": 1, "team": teamJSON("member")])
        XCTAssertTrue(directRequests.sent.map(\.path).contains("/team/digests"),
                      "Opening directly on .digests loads digests once GET /team/ completes")

        // Secret hygiene: leaving Integrations clears any one-time raw Team API key immediately.
        model.select(.integrations)
        model.integrations.createAPIKey(name: "Bot", scopes: ["read"], folderIds: [])
        let createReq = try XCTUnwrap(requests.sent.last { $0.path == "/team/integrations/api_keys/create" })
        createReq.done([
            "code": 1,
            "raw_key": "nb_team_secret_once",
            "api_key": ["id": 9, "name": "Bot", "key_prefix": "nb_team_secr", "scopes": ["read"], "folder_ids": [], "folders": [], "enabled": true],
        ])
        XCTAssertEqual(model.integrations.newlyCreatedRawKey, "nb_team_secret_once")
        model.select(.members)
        XCTAssertNil(model.integrations.newlyCreatedRawKey, "Switching away from Integrations clears transient raw API keys")
    }

    // MARK: - The link to the web's team plans

    /// Where the profile says the web's team plans are, in these tests.
    private let plansAddress = URL(string: "https://teamplans.example/?next=premium&plan=teams")!

    /// A dialog that has read GET /team/ (nil for an account on no team) and, unless storefront is nil, asked that
    /// storefront and heard its answer.
    private func storefrontDialog(_ json: [String: Any]?, viewerId: Int, tab: TeamDialogTab,
                                  storefront: TeamStorefrontReader?) -> TeamDialogModel {
        let requests = Requests()
        let model = TeamDialogModel(tab: tab, viewer: viewer(viewerId), requests: requests)
        let address = plansAddress
        model.plansURL = { address }
        model.reload()
        requests.sent.first?.done(["code": 1, "team": json.map { $0 as Any } ?? NSNull()])
        if let storefront {
            model.askStorefront(storefront)
            let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while model.storefrontAllowsLinkOut == nil, Date() < deadline {
                RunLoop.main.run(until: Date().addingTimeInterval(0.01))
            }
            XCTAssertNotNil(model.storefrontAllowsLinkOut, "The storefront answered")
        }
        return model
    }

    /// Rule: every place in the dialog that leads to the web's team plans shows its button only where the storefront
    /// allows a link to a purchase outside the app: the no team tab, an ended team's notice and its Billing tab's Bring
    /// it back for its owner, a paid take over, and the Billing tab's foot. In any other storefront, or one that can't
    /// be read, the line that team plans are managed on the web shows alone, and before the storefront answers neither
    /// shows. Each dialog is drawn for real in a window and read through what its views say they draw (TeamDrawn):
    /// every TeamButton's title and the line.
    func test_everyPlaceThatLeadsToTheWebsTeamPlansHasItsButtonOnlyWhereTheStorefrontAllowsIt() throws {
        let ended = teamJSON("owner", status: "inactive", provider: "stripe")
        let places: [(name: String, json: [String: Any]?, viewerId: Int, tab: TeamDialogTab)] = [
            ("the no team tab", nil, 30, .members),
            ("an ended team's notice", ended, 23, .members),
            ("a paid take over", teamJSON("manager", transfer: transferJSON(paidTerms)), 24, .members),
            ("an ended team's Bring it back", ended, 23, .billing),
            ("the Billing tab's foot", teamJSON("owner", provider: "stripe"), 23, .billing),
        ]
        let storefronts: [(code: String??, button: Bool, line: Bool)] = [
            (.some("USA"), true, true),
            (.some("usa"), true, true),
            (.some("FRA"), false, true),
            (.some("GBR"), false, true),
            (.some(nil), false, true),
            (nil, false, false),
        ]
        for place in places {
            for storefront in storefronts {
                let reader = storefront.code.map { code in TeamStorefrontReader { code } }
                let model = storefrontDialog(place.json, viewerId: place.viewerId, tab: place.tab, storefront: reader)
                let drawn = try TeamDrawn.elements(TeamDialogView(model: model, close: {}))
                let state = "\(place.name), storefront \(storefront.code.map { $0 ?? "unreadable" } ?? "not answered")"
                XCTAssertEqual(drawn.filter(\.leadsToTheWebsPlans).count, storefront.button ? 1 : 0, state)
                XCTAssertEqual(drawn.filter { $0.label == TeamPlanText.managedOnWeb }.count, storefront.line ? 1 : 0, state)
            }
        }
    }

    /// Rule: the dialog asks the storefront as it opens and keeps that answer while it is open, so the button never
    /// comes or goes under the reader; a storefront that changed while the app ran counts from the next dialog, as the
    /// answer is never kept for the app's life.
    func test_eachDialogAsksTheStorefrontAsItOpens_andKeepsItsAnswerWhileOpen() {
        var code: String? = "USA"
        var asked = 0
        let reader = TeamStorefrontReader {
            asked += 1
            return code
        }
        let open = storefrontDialog(teamJSON("owner", provider: "stripe"), viewerId: 23, tab: .billing, storefront: reader)
        XCTAssertEqual(open.webPlans, .button(plansAddress))
        code = "FRA"
        open.reload()
        open.select(.members)
        XCTAssertEqual(asked, 1, "An open dialog doesn't ask again")
        XCTAssertEqual(open.webPlans, .button(plansAddress))

        let next = storefrontDialog(teamJSON("owner", provider: "stripe"), viewerId: 23, tab: .billing, storefront: reader)
        XCTAssertEqual(asked, 2, "The next dialog asks again")
        XCTAssertEqual(next.webPlans, .lineOnly, "and hears the storefront as it is now")
        code = "USA"
        let after = storefrontDialog(nil, viewerId: 30, tab: .members, storefront: reader)
        XCTAssertEqual(after.webPlans, .button(plansAddress))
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
        XCTAssertEqual(owner.question?.message, "The team stays comped, so they have nothing to pay, and you stay on as a member.")
        owner.cancelQuestion()
        XCTAssertEqual(TeamDialogText.handOverNote(team("owner", provider: "stripe")),
                       "They pay for the team from the day they take it over, and you stay on as a member. The unused part of this month's base is refunded to you, and the teammates who read a story before then are charged to you.")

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
        model.send(.invite(emails: "casey@example.invalid", role: "member"))
        requests.sent.last?.done(["code": -1, "reason": "team_full", "places_left": 0,
                                  "message": "This team is at its maximum size, counting the invites still waiting. You can raise the team's maximum size."])
        XCTAssertEqual(model.errors["invite"],
                       "This team is at its maximum size, counting the invites still waiting. You can raise the team's maximum size.")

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
        "sites_marked_read", "sites_marked_unread", "stories_marked_read", "sites_read_undone", "relevance_reset",
        "folders_reorganized", "folders_reorganization_undone", "notification_rule_created", "notification_rule_changed",
        "notification_rule_required", "notification_rule_optional", "notification_rule_deleted", "notification_limits_changed",
        "notification_test_sent", "channel_added", "channel_renamed", "channel_reconnected", "channel_secret_rolled", "channel_test_sent",
        "channel_resumed", "channel_removed", "channel_broken", "slack_connected", "slack_reconnected", "slack_disconnected", "slack_removed",
        // TeamDialogTests.swift: single sign-on (sso-client-contract.md, every "Activity" table): apps/team/sso_domains.py,
        // sso_connection.py, sso_people.py, sso_require.py, sso_sessions.py, sso_recovery.py and scim.py.
        "domain_added", "domain_verified", "domain_failing", "domain_unverified", "domain_removed", "sso_provider_saved",
        "sso_provider_removed", "sso_check_failing", "sso_check_recovered", "sso_linked", "sso_join_refused",
        "sso_joining_changed", "require_sso_on", "require_sso_off", "session_days_changed", "scim_token_made",
        "scim_turned_off", "scim_owner_kept", "staff_sent_closed_sites", "staff_opened_closed_account",
    ]

    private func entry(_ action: String, actor: String? = "maya", actorId: Int? = 23, details: [String: Any]) -> TeamActivityEntry {
        TeamActivityEntry(json: ["id": 1, "action": action, "actor": actor as Any, "actor_id": actorId as Any, "details": details,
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

        // TeamDialogTests.swift: the owner sets the team's maximum size and is named; staff are not.
        let team = [TeamDialogMember(json: member(23, "maya", "owner"))!]
        func size(_ actor: String?, _ actorId: Int?, _ limit: Int) -> String {
            TeamActivityLog.sentence(entry("seat_limit_changed", actor: actor, actorId: actorId, details: ["seat_limit": limit, "old_seat_limit": 10]),
                                     members: team, viewerRole: "manager").text
        }
        XCTAssertEqual(size("maya", 23, 25), "maya raised the team's maximum size to 25")
        XCTAssertEqual(size("maya", 23, 5), "maya lowered the team's maximum size to 5")
        XCTAssertEqual(size("staffer", 99, 25), "The team's maximum size was raised to 25", "Staff aren't named")
        XCTAssertEqual(size(nil, nil, 5), "The team's maximum size was lowered to 5")
    }

    /// The team's notification rules, limits and tests (apps/team/notify_edits.py, notify_test_send.py), and what a rule
    /// that went with its folder or site adds to the older entries, each only when its key is there (contract section 8,
    /// "A rule whose folder or site changes"), in the web's words (reader_team.js activity_message).
    func test_eachNotificationEntryReadsAsItsOwnSentence_andADeletedAccountIsNeverNamed() {
        func say(_ action: String, _ details: [String: Any], role: String = "owner") -> String {
            TeamActivityLog.sentence(entry(action, actor: "priya", actorId: 25, details: details), members: [], viewerRole: role).text
        }
        let courts: [String: Any] = ["rule_id": 12, "folder_id": 31, "folder_path": ["Courts"]]
        func at(_ extra: [String: Any]) -> [String: Any] { courts.merging(extra) { $1 } }
        XCTAssertEqual(say("notification_rule_created", at(["trigger": "every", "required": true])),
                       "priya turned on required notifications for every new story in Courts")
        XCTAssertEqual(say("notification_rule_created", ["rule_id": 15, "feed_id": 4512, "feed_title": "Courthouse Wire West", "trigger": "off"]),
                       "priya turned off the notifications for Courthouse Wire West")
        XCTAssertEqual(say("notification_rule_changed", at(["changes": ["phone": [true, false], "email": [false, true]]])),
                       "priya changed how the notifications for Courts are sent")
        XCTAssertEqual(say("notification_rule_changed", at(["changes": ["frequency": ["immediately", "hour_1"], "audience": ["everyone", "chosen"]]])),
                       "priya changed the notifications for Courts")
        XCTAssertEqual(say("notification_rule_optional", at(["required_by": ["user_id": 24, "username": "devon"],
                                                             "required_date": "2026-11-28T15:00:00Z"])),
                       "priya made the notifications for Courts optional. devon had made them required on November 28.")
        XCTAssertEqual(say("notification_rule_deleted", at(["trigger": "every", "required": true, "required_by": NSNull(),
                                                            "required_date": "2026-11-28T15:00:00Z"]), role: "member"),
                       "priya removed the required notifications for Courts", "An account deleted since is not named")
        XCTAssertEqual(say("notification_limits_changed", ["limits": ["notify_fetch_limit": ["old": 3, "new": 1, "default": false]]]),
                       "priya lowered the team's notification limit to 1 story per site per check for each teammate")
        XCTAssertEqual(say("notification_limits_changed", ["limits": ["channel_hourly_limit": ["old": 90, "new": 60, "default": true]]]),
                       "priya put the team's notification limit back to the default of 60 channel posts an hour")
        XCTAssertEqual(say("notification_test_sent", ["test_id": 41, "everyone": false, "user_ids": [24, 26], "usernames": ["devon", "jordan"]]),
                       "priya sent a test notification to devon and jordan")
        XCTAssertEqual(say("folder_deleted", ["folder_path": ["Budget"], "rules": 1]),
                       "priya deleted the folder Budget and everything in it, including 1 notification rule")
        XCTAssertEqual(say("site_removed", ["feed_title": "Bayport Ledger", "folder_path": ["Budget"], "rules": 1]),
                       "priya removed Bayport Ledger from Budget. Its notification rule went with it, since no other team folder holds it.")
        XCTAssertEqual(say("site_removed", ["feed_title": "Bayport Ledger", "folder_path": ["Budget"]]), "priya removed Bayport Ledger from Budget")
        XCTAssertEqual(say("folders_reorganized", ["reorganization_id": 3, "rules_moved": 2]),
                       "priya reorganized the team's folders with AI: 2 notification rules moved with their folders")
        XCTAssertEqual(say("folders_reorganization_undone", ["reorganization_id": 3, "applied_by": ["user_id": 25, "username": "priya"],
                                                             "rules_removed": 1]),
                       "priya undid the AI reorganization of the team's folders they had applied. It removed 1 notification rule a teammate made since on a site it took out of the team's folders.")
    }

    /// The team's channels (contract section 10, "Activity entries") and a rule whose channels changed, each in the
    /// web's words (reader_team.js activity_message) from only the keys the entry carries, never an address.
    func test_eachChannelEntryReadsAsTheWebsSentence_fromOnlyTheKeysItCarries_neverAnAddress() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "priya") -> String {
            TeamActivityLog.sentence(entry(action, actor: actor, actorId: actor == nil ? nil : 25, details: details), members: [],
                                     viewerRole: "owner").text
        }
        let wall: [String: Any] = ["channel_id": 31, "name": "Newsroom wall", "kind": "webhook", "address": "https://hooks.example.com/abc"]
        func at(_ extra: [String: Any]) -> [String: Any] { wall.merging(extra) { $1 } }
        let courts: [String: Any] = ["rule_id": 12, "folder_id": 31, "folder_path": ["Courts"]]
        let transit: [String: Any] = ["rule_id": 13, "folder_id": 36, "folder_path": ["Transit"], "rule_deleted": true]
        XCTAssertEqual(say("channel_added", wall), "priya added the webhook Newsroom wall")
        XCTAssertEqual(say("channel_added", ["channel_id": 32, "name": "#courts-alerts", "kind": "slack", "workspace_id": 4]),
                       "priya added #courts-alerts in Slack")
        XCTAssertEqual(say("channel_renamed", at(["name": "Wall", "old_name": "Newsroom wall"])), "priya renamed the channel Newsroom wall to Wall")
        XCTAssertEqual(say("channel_reconnected", wall), "priya gave Newsroom wall a new address")
        XCTAssertEqual(say("channel_resumed", wall, actor: "devon"), "devon turned posts to Newsroom wall back on")
        XCTAssertEqual(say("channel_removed", at(["places": [courts, transit]]), actor: "jordan"),
                       "jordan removed the webhook Newsroom wall. Courts and Transit stopped posting there, and the notifications for Transit went with it.")
        XCTAssertEqual(say("channel_removed", at(["places": [courts]])), "priya removed the webhook Newsroom wall. Courts stopped posting there.")
        XCTAssertEqual(say("channel_removed", ["channel_id": 32, "name": "#courts-alerts", "kind": "slack", "places": [Any]()]),
                       "priya removed #courts-alerts in Slack")
        XCTAssertEqual(say("channel_broken", at(["reason": "gone"]), actor: nil),
                       "Posts to Newsroom wall were paused because its address answered that it is gone")
        XCTAssertEqual(say("channel_broken", at(["reason": "failing", "days": 3]), actor: nil),
                       "Posts to Newsroom wall were paused after every post to it failed for 3 days")
        XCTAssertEqual(say("channel_broken", at(["reason": "failing", "days": 1]), actor: nil),
                       "Posts to Newsroom wall were paused after every post to it failed for 1 day")
        XCTAssertEqual(say("channel_broken", ["channel_id": 36, "name": "#legal-desk", "kind": "slack", "reason": "missing_scope"], actor: nil),
                       "Posts to #legal-desk were paused until someone reconnects Slack")
        XCTAssertEqual(say("slack_connected", ["workspace_id": 4, "name": "Harbor Dispatch"]), "priya connected the Harbor Dispatch Slack")
        XCTAssertEqual(say("slack_disconnected", ["workspace_id": 4, "name": "Harbor Dispatch", "channels": ["#courts-alerts", "#transit-desk"],
                                                  "places": [courts, transit]], actor: "jordan"),
                       "jordan disconnected the Harbor Dispatch Slack and its channels #courts-alerts and #transit-desk. Courts and Transit stopped posting there, and the notifications for Transit went with it.")
        XCTAssertEqual(say("slack_disconnected", ["workspace_id": 4, "name": "Harbor Dispatch", "channels": ["#courts-alerts"]]),
                       "priya disconnected the Harbor Dispatch Slack and its channel #courts-alerts")
        XCTAssertEqual(say("slack_removed", ["workspace_id": 4, "name": "Harbor Dispatch", "channels": ["#courts-alerts"]], actor: nil),
                       "NewsBlur was removed from the Harbor Dispatch Slack, so posts to #courts-alerts were paused")
        XCTAssertEqual(say("notification_rule_created", courts.merging(["trigger": "every", "channels_added": ["Newsroom wall", "#courts-alerts"]]) { $1 }),
                       "priya turned on notifications for every new story in Courts. They also post to Newsroom wall and #courts-alerts.")
        XCTAssertEqual(say("notification_rule_changed", courts.merging(["changes": ["channel_ids": [[31], [32]]], "channels_added": ["#courts-alerts"],
                                                                         "channels_removed": ["Newsroom wall"]]) { $1 }),
                       "priya changed how the notifications for Courts are sent. They now also post to #courts-alerts. They no longer post to Newsroom wall.")
        XCTAssertEqual(say("notification_rule_changed", courts.merging(["changes": ["frequency": ["immediately", "hour_1"]]]) { $1 }),
                       "priya changed how often the notifications for Courts are sent", "A change of no channel reads as before")
        for action in ["channel_added", "channel_renamed", "channel_removed", "channel_broken", "channel_test_sent"] {
            XCTAssertFalse(say(action, at(["old_name": "Wall", "places": [courts]])).contains("hooks.example.com"), action)
        }
    }

    /// The Notifications tab reads the team's rules and checkup only when it is shown for a team; an account on no team
    /// asks for nothing new.
    func test_theNotificationsTabReadsOnlyWhenShownForATeam_andAnAccountOnNoTeamAsksNothing() {
        let requests = Requests()
        let model = loadedModel("member", viewerId: 25, requests: requests)
        XCTAssertFalse(requests.sent.contains { $0.path.hasPrefix("/team/notifications") }, "Another tab reads nothing of it")
        model.select(.notifications)
        XCTAssertEqual(requests.sent.filter { $0.path.hasPrefix("/team/notifications") }.map(\.path),
                       ["/team/notifications", "/team/notifications/checkup"])
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/channels" }.count, 1, "The team's channels are read with the tab")
        let none = Requests()
        let noTeam = TeamDialogModel(tab: .notifications, viewer: viewer(31), requests: none)
        noTeam.reload()
        none.sent.last?.done(["code": 1, "team": NSNull()])
        noTeam.select(.notifications)
        XCTAssertEqual(none.sent.map(\.path), ["/team/"])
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

    // MARK: - The team's reorganization with AI in Activity

    // TeamDialogTests.swift: the ways the two entries and their Undo can go wrong (apps/team/reorganize.py, and
    // media/js/newsblur/reader/reader_team.js for the words): an entry falls to the general line, or leaves a name out,
    // for the reader's own, another's or a deleted account's; a count of 0 is said or a count of 1 is plural; Undo is
    // offered on an entry the server doesn't say can be undone, or to a member; the request names the wrong
    // reorganization or team; a reason something was left gets no sentence, or an unknown one is dropped; undo_until is
    // read as local time; a refusal's message is lost.

    private let maya: [String: Any] = ["user_id": 23, "username": "maya"]
    private let devon: [String: Any] = ["user_id": 24, "username": "devon"]

    /// GET /team/activity's entry of an apply, as the owner and managers are given it.
    private func reorganizedJSON(id: Int, reorganizationId: Int, undoable: Bool, until: String?,
                                 counts: [String: Any] = ["moved": 3, "folders_created": 1]) -> [String: Any] {
        var details: [String: Any] = ["reorganization_id": reorganizationId, "proposal_id": "6b147abfdb539a63ad810a7b",
                                      "made_by": devon]
        details.merge(counts) { $1 }
        return ["id": id, "action": "folders_reorganized", "actor": "maya", "actor_id": 23, "details": details,
                "date": "2026-12-05 20:57:35.131109", "undoable": undoable, "undo_until": until.map { $0 as Any } ?? NSNull()]
    }

    private func reorganizationUndoneJSON(id: Int, reorganizationId: Int) -> [String: Any] {
        ["id": id, "action": "folders_reorganization_undone", "actor": "devon", "actor_id": 24,
         "details": ["reorganization_id": reorganizationId, "applied_by": maya, "put_back": 12, "replaced": 0, "left": 0],
         "date": "2026-12-05 21:10:00.393723"]
    }

    /// Rule: an apply of the team's reorganization and its undo each read as a sentence of their own, the web's: who
    /// applied it and what it changed, from the counts that aren't 0 in the web's order, each singular at 1, with whose
    /// proposal it was when someone else made it and a form for nothing changed; who undid whose, the undoer's own, or a
    /// deleted account's, then what it replaced and what it couldn't put back, each only when it isn't 0.
    func test_aTeamsAIReorganizationAndItsUndoEachReadAsASentenceOfTheirOwn_namingWhoDidItAndWhoseItWas() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya", actorId: Int? = 23) -> TeamSentence {
            TeamActivityLog.sentence(entry(action, actor: actor, actorId: actorId, details: details), members: [], viewerRole: "owner")
        }
        let counts: [String: Any] = ["reorganization_id": 3, "moved": 3, "copied": 1, "folders_created": 1, "folders_changed": 0,
                                     "folders_merged": 0, "folders_removed": 0, "muted": 0, "unsubscribed": 0, "added": 2, "icons": 0]
        func with(_ maker: Any) -> [String: Any] { counts.merging(["made_by": maker]) { $1 } }
        let changed = "3 sites moved, 1 site added to a second folder, 1 folder added, 2 new sites followed"
        let theirs = say("folders_reorganized", with(devon))
        XCTAssertEqual(theirs.text, "maya reorganized the team's folders with AI, from a proposal devon made: \(changed)")
        XCTAssertEqual(Array(theirs.arguments.prefix(2)), [.name("maya"), .name("devon")], "Both people are named, in bold")
        XCTAssertEqual(say("folders_reorganized", with(maya)).text, "maya reorganized the team's folders with AI: \(changed)")
        XCTAssertEqual(say("folders_reorganized", with(NSNull())).text, "maya reorganized the team's folders with AI: \(changed)",
                       "A proposal by an account deleted since names nobody")

        let all = ["moved", "copied", "folders_created", "folders_changed", "folders_merged", "folders_removed", "muted",
                   "unsubscribed", "added", "icons"]
        func every(_ count: Int) -> [String: Any] {
            Dictionary(uniqueKeysWithValues: all.map { ($0, count as Any) }).merging(["made_by": maya]) { $1 }
        }
        XCTAssertEqual(say("folders_reorganized", every(1)).text,
                       "maya reorganized the team's folders with AI: 1 site moved, 1 site added to a second folder, 1 folder added, " +
                       "1 folder renamed or moved, 1 folder merged into another, 1 empty folder removed, 1 dead site muted, " +
                       "1 dead site no longer followed, 1 new site followed, 1 new folder icon")
        XCTAssertEqual(say("folders_reorganized", every(2)).text,
                       "maya reorganized the team's folders with AI: 2 sites moved, 2 sites added to a second folder, 2 folders added, " +
                       "2 folders renamed or moved, 2 folders merged into others, 2 empty folders removed, 2 dead sites muted, " +
                       "2 dead sites no longer followed, 2 new sites followed, 2 new folder icons")
        XCTAssertEqual(say("folders_reorganized", every(0).merging(["made_by": devon]) { $1 }).text,
                       "maya applied an AI reorganization of the team's folders that devon proposed, and nothing changed")
        XCTAssertEqual(say("folders_reorganized", every(0)).text,
                       "maya applied an AI reorganization of the team's folders, and nothing changed")

        func undone(_ applier: Any, replaced: Int, left: Int, actor: String? = "devon", actorId: Int? = 24) -> TeamSentence {
            say("folders_reorganization_undone", ["reorganization_id": 3, "applied_by": applier, "put_back": 12,
                                                  "replaced": replaced, "left": left], actor: actor, actorId: actorId)
        }
        let whose = undone(maya, replaced: 0, left: 0)
        XCTAssertEqual(whose.text, "devon undid maya's AI reorganization of the team's folders.")
        XCTAssertEqual(whose.arguments, [.name("devon"), .name("maya")])
        XCTAssertEqual(undone(devon, replaced: 0, left: 0).text,
                       "devon undid the AI reorganization of the team's folders they had applied.")
        XCTAssertEqual(undone(NSNull(), replaced: 0, left: 0).text, "devon undid an AI reorganization of the team's folders.")
        XCTAssertEqual(undone(maya, replaced: 1, left: 1).text,
                       "devon undid maya's AI reorganization of the team's folders. It replaced 1 change a teammate made since. " +
                       "1 change couldn't be put back.")
        XCTAssertEqual(undone(NSNull(), replaced: 2, left: 0).text,
                       "devon undid an AI reorganization of the team's folders. It replaced 2 changes teammates made since.")
        XCTAssertEqual(undone(devon, replaced: 0, left: 3).text,
                       "devon undid the AI reorganization of the team's folders they had applied. 3 changes couldn't be put back.")
    }

    /// Rule: Flat-team principle — Undo of the team's reorganization is offered on the one entry the server says can be
    /// undone to every active teammate, with its last day read as UTC.
    func test_undoOfTheTeamsReorganizationIsOfferedOnlyOnTheEntryTheServerSaysCanBeUndone() throws {
        let applied = reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: true, until: "2026-12-12 20:57:35.129915")
        let older = reorganizedJSON(id: 922900, reorganizationId: 1100, undoable: false, until: nil)
        let undone = reorganizationUndoneJSON(id: 922901, reorganizationId: 1100)
        for (role, viewerId) in [("owner", 23), ("manager", 24), ("member", 25)] {
            let requests = Requests()
            let model = loadedModel(role, viewerId: viewerId, requests: requests)
            model.select(.activity)
            requests.sent.last?.done(activityJSON([applied, undone, older], hasMore: false))
            XCTAssertEqual(model.activity.map(model.offersReorganizeUndo), [true, false, false], role)
            let drawn = try TeamDrawn.elements(TeamDialogView(model: model, close: {}))
            XCTAssertEqual(drawn.filter { $0.isButton && $0.label == "Undo" }.count, 1, "\(role) is drawn its Undo")
            model.ask(.undoReorganize(reorganizationId: 1143))
            XCTAssertNotNil(model.question, "\(role) is asked to undo it")
            model.cancelQuestion()
            model.ask(.undoReorganize(reorganizationId: 1100))
            XCTAssertNil(model.question, "An entry the server says can't be undone is never asked about")
        }

        let entry = try XCTUnwrap(TeamActivityEntry(json: applied))
        XCTAssertEqual(entry.undoUntil, Date(timeIntervalSince1970: 1_797_109_055), "undo_until is read as UTC")
        let zone = NSTimeZone.default
        defer { NSTimeZone.default = zone }
        NSTimeZone.default = try XCTUnwrap(TimeZone(identifier: "America/Los_Angeles"))
        let line = TeamReorganize.undoUntil(try XCTUnwrap(entry.undoUntil))
        XCTAssertTrue(line.hasPrefix("Any teammate can undo this until Dec 12") && line.contains("12:57"),
                      "The last day is shown in the reader's own time: \(line)")
    }

    /// Rule: Undo asks first in the web's words, sends the entry's reorganization and the team, shows what came of it
    /// over the log, and reads the log again so Undo moves to the entry that can be undone now; a refusal shows the
    /// server's message under the entry, and an answer that never came says so.
    func test_undoOfTheTeamsReorganizationAsksInTheWebsWords_sendsTheEntrysReorganization_andSaysWhatCameOfIt() throws {
        let requests = Requests()
        let model = loadedModel("manager", viewerId: 24, requests: requests)
        model.select(.activity)
        requests.sent.last?.done(activityJSON([reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: true,
                                                               until: "2026-12-12 20:57:35.129915")], hasMore: false))
        let undo = try XCTUnwrap(model.activity.first?.reorganizeUndo)
        model.ask(undo)
        XCTAssertEqual(model.question?.title, "Undo this reorganization for everyone on Harbor Dispatch?")
        XCTAssertEqual(model.question?.message,
                       "The folders and sites it changed go back to how they were before it, also where teammates changed them since.")
        model.confirm()
        let sent = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(sent.method, "POST")
        XCTAssertEqual(sent.path, "/team/undo_reorganize")
        XCTAssertEqual(sent.parameters, ["team_id": "1", "reorganization_id": "1143"])
        sent.done(["code": 1, "put_back": 12, "replaced": 2, "left": 1,
                   "left_items": [["kind": "site", "feed_id": 5, "reason": "site_limit"]],
                   "renamed": [["folder_id": 9, "title": "Design (2)"]]])
        XCTAssertEqual(model.reorganizeOutcome?.map(\.text), [
            "12 folders and sites went back to how they were",
            "2 of them went back over changes teammates made since",
            "1 site stays muted, since the team has no room to make it active again",
            "A folder came back as “Design (2)”, since its old name is taken now.",
        ])
        XCTAssertEqual(model.reorganizeOutcome?.last?.arguments, [.name("Design (2)")], "The folder's title is set in bold")
        XCTAssertEqual(requests.sent.last?.path, "/team/activity")
        XCTAssertEqual(requests.sent.last?.parameters["page"], "1", "The log is read again from its first page")
        requests.sent.last?.done(activityJSON([
            reorganizationUndoneJSON(id: 922965, reorganizationId: 1143),
            reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: false, until: nil),
            reorganizedJSON(id: 922900, reorganizationId: 1100, undoable: true, until: "2026-12-11 09:00:00"),
        ], hasMore: false))
        XCTAssertEqual(model.activity.filter(model.offersReorganizeUndo).map(\.reorganizationId), [1100],
                       "Undo moves to the entry the server now says can be undone")

        let older = try XCTUnwrap(model.activity.last?.reorganizeUndo)
        model.ask(older)
        model.confirm()
        XCTAssertNil(model.reorganizeOutcome, "What an earlier undo said goes once another is sent")
        try XCTUnwrap(requests.sent.last(where: { $0.path == "/team/undo_reorganize" }))
            .done(["code": -1, "reason": "superseded", "message": "The team's folders were reorganized again since, so only the newest reorganization can be undone."])
        XCTAssertEqual(model.errors[older.key], "The team's folders were reorganized again since, so only the newest reorganization can be undone.")
        XCTAssertNil(model.reorganizeOutcome)
        XCTAssertEqual(requests.sent.last?.path, "/team/activity", "The log is read again after a refusal too")

        model.ask(older)
        model.confirm()
        XCTAssertNil(model.errors[older.key], "A new press clears the last refusal")
        try XCTUnwrap(requests.sent.last(where: { $0.path == "/team/undo_reorganize" })).done(nil)
        XCTAssertEqual(model.errors[older.key], "That didn't go through. Check your connection and try again.")
    }

    /// Rule: what an undo answered reads as one line for each count that isn't 0: what went back, what of that went back
    /// over a teammate's change, a sentence of its own for each reason something was left, singular at 1, and a general
    /// line for whatever was left for a reason the app doesn't know.
    func test_whatAnUndoOfTheTeamsReorganizationLeftReadsASentenceForEachReason_andAnUnknownReasonFallsToAGeneralLine() {
        let reasons = ["not_covered", "left_team", "folder_gone", "site_limit", "kept_for_teammates", "would_cycle"]
        func lines(_ each: Int, unknown: Int, unlisted: Int, putBack: Int = 1, replaced: Int = 0) -> [String] {
            let items = reasons.flatMap { reason in Array(repeating: ["kind": "site", "feed_id": 5, "reason": reason], count: each) } +
                Array(repeating: ["kind": "folder", "folder_id": 7, "reason": "a_reason_from_later"], count: unknown)
            return TeamReorganize.undoLines(["put_back": putBack, "replaced": replaced, "left": items.count + unlisted,
                                             "left_items": items, "renamed": [Any]()]).map(\.text)
        }
        XCTAssertEqual(lines(1, unknown: 1, unlisted: 1), [
            "1 folder or site went back to how it was",
            "1 stayed as it is, since its folder is shared with chosen teammates or read personally or with read receipts now",
            "1 site wasn't put back, since the team stopped following it or it is gone",
            "1 wasn't put back, since the folder it was in is gone",
            "1 site stays muted, since the team has no room to make it active again",
            "1 folder the reorganization made stays, since it holds what a teammate put there",
            "1 folder stays where it is, since the folder it was in is inside it now",
            "2 changes couldn't be undone",
        ])
        XCTAssertEqual(lines(2, unknown: 0, unlisted: 1, putBack: 2, replaced: 1), [
            "2 folders and sites went back to how they were",
            "1 of them went back over a change a teammate made since",
            "2 stayed as they are, since their folders are shared with chosen teammates or read personally or with read receipts now",
            "2 sites weren't put back, since the team stopped following them or they are gone",
            "2 weren't put back, since the folders they were in are gone",
            "2 sites stay muted, since the team has no room to make them active again",
            "2 folders the reorganization made stay, since they hold what teammates put there",
            "2 folders stay where they are, since the folders they were in are inside them now",
            "1 change couldn't be undone",
        ])
        XCTAssertEqual(lines(0, unknown: 0, unlisted: 0, putBack: 0), [], "A count of 0 says nothing")
    }

    // MARK: - Undo of the team's reorganization: the answer's corners

    // TeamDialogTests.swift: the ways taking an Undo's answer can go wrong (TeamDialogView.swift reorganizationUndone):
    // an answer that comes once the dialog holds another team or role shows its outcome, status or line anyway; a lost
    // answer's line stays after a read shows the undo went through, or goes for a read that doesn't show it, or for an
    // undo of another reorganization, or the feed list isn't read again; Undo stays to be pressed after an answer said it
    // was undone, while the log is read again or after that read fails; opening the question, or cancelling it,
    // forgets that the last answer was lost.

    private let undoneAnswer: [String: Any] = ["code": 1, "put_back": 12, "replaced": 0, "left": 0,
                                               "left_items": [Any](), "renamed": [Any]()]

    /// A manager's dialog on Activity with reorganization 1143 undoable, its Undo sent, and that request.
    private func sentReorganizeUndo(_ requests: Requests) throws -> (TeamDialogModel, TeamDialogChange, Requests.Sent) {
        let model = loadedModel("manager", viewerId: 24, requests: requests)
        model.select(.activity)
        requests.sent.last?.done(activityJSON([reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: true,
                                                               until: "2026-12-12 20:57:35.129915")], hasMore: false))
        let undo = try XCTUnwrap(model.activity.first?.reorganizeUndo)
        model.ask(undo)
        model.confirm()
        let sent = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(sent.path, "/team/undo_reorganize")
        return (model, undo, sent)
    }

    /// Rule: an answer to Undo of the team's reorganization belongs to the team and role that asked. Once the dialog
    /// holds another team, or the reader another role, an undone, refused or lost answer shows nothing: no outcome over
    /// the log, no "Undone", no line under the entry.
    func test_anAnswerToUndoOfTheTeamsReorganizationShowsNothingOnceTheTeamOrTheRoleChangedBeforeItCame() throws {
        var anotherTeam = teamJSON("manager")
        anotherTeam["id"] = 2
        let refused: [String: Any] = ["code": -1, "reason": "already_undone", "message": "That change was already undone."]
        let answers: [(String, Any?)] = [("undone", undoneAnswer), ("refused", refused), ("lost", nil)]
        for (label, after) in [("made a member", teamJSON("member")), ("on another team", anotherTeam)] {
            for (kind, answer) in answers {
                let requests = Requests()
                let (model, undo, sent) = try sentReorganizeUndo(requests)
                model.reload()
                requests.sent.last?.done(["code": 1, "team": after])
                sent.done(answer)
                XCTAssertNil(model.reorganizeOutcome, "\(label), \(kind)")
                XCTAssertNotEqual(model.status, "Undone", "\(label), \(kind)")
                XCTAssertNil(model.errors[undo.key], "\(label), \(kind)")
                XCTAssertTrue(model.lostReorganizeUndos.isEmpty, "\(label), \(kind)")
            }
        }

        let requests = Requests()
        let (model, undo, sent) = try sentReorganizeUndo(requests)
        model.reload()
        requests.sent.last?.done(["code": 1, "team": teamJSON("manager")])
        sent.done(undoneAnswer)
        XCTAssertNotNil(model.reorganizeOutcome, "The same team and role read again still takes the answer")
        XCTAssertEqual(model.status, "Undone")
        model.reload()
        requests.sent.last?.done(["code": 1, "team": teamJSON("member")])
        XCTAssertNil(model.reorganizeOutcome, "A change of role drops what the answer said")
        XCTAssertFalse(model.reorganizationsUndone.contains(1143))
        XCTAssertNil(model.errors[undo.key])
    }

    /// Rule: a lost answer says it didn't go through and leaves Undo to be pressed, until a read of the log shows that
    /// same reorganization undone; then the line goes, Undo goes, and the feed list is read again. A read that doesn't
    /// show it, one that fails, or one showing an undo of another reorganization leaves the line, and a refusal stays as
    /// the server said it.
    func test_aLostAnswerToUndoGoesOnceAReadOfTheLogShowsThatReorganizationUndone_andTheFeedListIsReadAgain() throws {
        let requests = Requests()
        let (model, undo, sent) = try sentReorganizeUndo(requests)
        var feedListReads = 0
        model.feedListChanged = { feedListReads += 1 }
        sent.done(nil)
        let lost = "That didn't go through. Check your connection and try again."
        XCTAssertEqual(model.errors[undo.key], lost)
        let applied = reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: true, until: "2026-12-12 20:57:35.129915")
        func read(_ answer: Any?) {
            model.loadActivity(page: 1)
            requests.sent.last?.done(answer)
        }
        let reads: [(String, Any?)] = [
            ("a log without the undone entry", activityJSON([applied], hasMore: false)),
            ("a read that failed", nil),
            ("an undo of another reorganization", activityJSON([reorganizationUndoneJSON(id: 922901, reorganizationId: 1142), applied],
                                                              hasMore: false)),
        ]
        for (label, answer) in reads {
            read(answer)
            XCTAssertEqual(model.errors[undo.key], lost, label)
            XCTAssertEqual(feedListReads, 0, label)
            XCTAssertTrue(model.activity.contains { $0.reorganizationId == 1143 && model.offersReorganizeUndo($0) }, label)
        }
        read(activityJSON([reorganizationUndoneJSON(id: 922965, reorganizationId: 1143), applied], hasMore: false))
        XCTAssertNil(model.errors[undo.key], "A read showing that reorganization undone takes the line back")
        XCTAssertEqual(feedListReads, 1, "and reads the feed list again")
        XCTAssertFalse(model.activity.contains { model.offersReorganizeUndo($0) }, "and Undo goes")
        read(activityJSON([reorganizationUndoneJSON(id: 922965, reorganizationId: 1143)], hasMore: false))
        XCTAssertEqual(feedListReads, 1, "only once")

        let refusedRequests = Requests()
        let (refusedModel, refusedUndo, refusedSent) = try sentReorganizeUndo(refusedRequests)
        refusedSent.done(["code": -1, "reason": "already_undone", "message": "That change was already undone."])
        refusedModel.loadActivity(page: 1)
        refusedRequests.sent.last?.done(activityJSON([reorganizationUndoneJSON(id: 922965, reorganizationId: 1143)], hasMore: false))
        XCTAssertEqual(refusedModel.errors[refusedUndo.key], "That change was already undone.", "A refusal stays as the server said it")
    }

    /// Rule: once the answer says it was undone, the entry offers no Undo, nor its last day, at once: while the log is
    /// read again, and after that read fails.
    func test_undoOfTheTeamsReorganizationIsNoLongerOfferedOnceItsAnswerSaysItWasUndone_beforeTheLogIsReadAgain() throws {
        let requests = Requests()
        let (model, _, sent) = try sentReorganizeUndo(requests)
        sent.done(undoneAnswer)
        let entry = try XCTUnwrap(model.activity.first)
        XCTAssertTrue(entry.reorganizeUndoable, "The log shown still says it can be undone")
        XCTAssertEqual(requests.sent.last?.path, "/team/activity", "The log is being read again")
        XCTAssertFalse(model.offersReorganizeUndo(entry), "No Undo while the log is read again")
        requests.sent.last?.done(nil)
        XCTAssertNotNil(model.activityError)
        XCTAssertFalse(model.offersReorganizeUndo(entry), "No Undo after that read failed")
        XCTAssertNotNil(model.reorganizeOutcome, "What the undo did stays over the log")
    }

    /// Rule: opening the question again after a lost answer, or opening it and cancelling, keeps that the answer was
    /// lost, so a later read showing the undo went through still takes the line back. Only sending another Undo starts
    /// afresh.
    func test_theQuestionKeepsThatAnUndosAnswerWasLost_soALaterReadStillShowsItWentThrough() throws {
        for cancels in [false, true] {
            let requests = Requests()
            let (model, undo, sent) = try sentReorganizeUndo(requests)
            sent.done(nil)
            model.ask(undo)
            XCTAssertNotNil(model.question)
            if cancels { model.cancelQuestion() }
            model.loadActivity(page: 1)
            requests.sent.last?.done(activityJSON([reorganizationUndoneJSON(id: 922965, reorganizationId: 1143)], hasMore: false))
            XCTAssertNil(model.errors[undo.key], cancels ? "opened and cancelled" : "opened")
        }
    }

    /// Rule: what is kept of a lost answer is kept for its own reorganization. Sending the Undo of another one, and
    /// that one's answer, leave it, so a later read showing the first undo went through still takes its line back and
    /// reads the feed list again.
    func test_sendingTheUndoOfAnotherReorganizationKeepsThatTheFirstOnesAnswerWasLost() throws {
        let requests = Requests()
        let model = loadedModel("manager", viewerId: 24, requests: requests)
        var feedListReads = 0
        model.feedListChanged = { feedListReads += 1 }
        model.select(.activity)
        let newer = reorganizedJSON(id: 922964, reorganizationId: 1143, undoable: true, until: "2026-12-12 20:57:35.129915")
        let older = reorganizedJSON(id: 922900, reorganizationId: 1142, undoable: true, until: "2026-12-11 09:12:00.000000")
        requests.sent.last?.done(activityJSON([newer, older], hasMore: false))
        let first = try XCTUnwrap(model.activity.first { $0.reorganizationId == 1143 }?.reorganizeUndo)
        let second = try XCTUnwrap(model.activity.first { $0.reorganizationId == 1142 }?.reorganizeUndo)

        model.ask(first)
        model.confirm()
        requests.sent.last?.done(nil)
        let lost = "That didn't go through. Check your connection and try again."
        XCTAssertEqual(model.errors[first.key], lost)
        requests.sent.last?.done(activityJSON([newer, older], hasMore: false))

        model.ask(second)
        model.confirm()
        XCTAssertEqual(requests.sent.last?.path, "/team/undo_reorganize")
        requests.sent.last?.done(undoneAnswer)
        XCTAssertEqual(model.errors[first.key], lost, "The other reorganization's line stays while its undo is unknown")

        requests.sent.last?.done(activityJSON([reorganizationUndoneJSON(id: 922966, reorganizationId: 1142),
                                               reorganizationUndoneJSON(id: 922965, reorganizationId: 1143),
                                               newer, older], hasMore: false))
        XCTAssertNil(model.errors[first.key], "A read showing the first reorganization undone takes its line back")
        XCTAssertEqual(feedListReads, 1, "and reads the feed list again")
        XCTAssertFalse(model.activity.contains { model.offersReorganizeUndo($0) })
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
        let full = "This team is at its maximum size. Ask maya, its owner, to raise it."
        XCTAssertEqual(TeamJoinRules.acceptState(["code": -1, "reason": "seat_limit", "message": full], previous: ready),
                       .refused(reason: "seat_limit", message: full))
        XCTAssertEqual(TeamJoinRules.refusalText("seat_limit", message: full), full,
                       "A full team's refusal names the owner who can raise its size, in the server's words")
        XCTAssertNil(TeamJoinRules.acceptState(nil, previous: ready), "No answer keeps the screen, with an error")
    }

    /// accept_invite's sso_message (the single sign-on client contract, "Joining a team that requires it"): the joined
    /// screen carries it as sent, and an answer without it, from a team that doesn't require single sign-on or from an
    /// older server, joins exactly as before.
    func test_joiningATeamThatRequiresSingleSignOnCarriesItsSentenceAsSent() {
        let ready = TeamJoinRules.previewState(preview(["kind": "none"]))
        let sentence = "Harbor Dispatch requires single sign-on, so from now on you sign in with \"Sign in with single sign-on\" and your work email."
        XCTAssertEqual(TeamJoinRules.acceptState(["code": 1, "team": teamJSON("member"), "sso_message": sentence], previous: ready),
                       .joined(teamName: "Harbor Dispatch", ssoMessage: sentence))
        for absent: Any? in [NSNull(), "", nil] {
            var answer: [String: Any] = ["code": 1, "team": teamJSON("member")]
            answer["sso_message"] = absent
            XCTAssertEqual(TeamJoinRules.acceptState(answer, previous: ready), .joined(teamName: "Harbor Dispatch", ssoMessage: nil))
        }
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

    // MARK: - Single sign-on outside the Security tab

    /// Rule: every single sign-on entry (sso-client-contract.md, each "Activity" table) reads as the web's sentence
    /// (reader_team.js activity_message) from only the keys it carries: a domain by its name as a person reads it, a
    /// provider by its protocol and host, someone with no account by their email's domain, each count as the reader's
    /// language counts it. An entry missing a value still reads whole, a domain entry naming no domain and an action
    /// the app doesn't know read as any unknown entry, and none reads a key, a placeholder or "null".
    func test_everySingleSignOnEntryReadsAsTheWebsSentence_fromOnlyTheKeysItCarries() {
        let members = [TeamDialogMember(json: member(23, "maya", "owner"))!, TeamDialogMember(json: member(28, "casey", "member"))!]
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
            TeamActivityLog.sentence(entry(action, actor: actor, actorId: actor == nil ? nil : 23, details: details), members: members,
                                     viewerRole: "owner").text
        }
        func on(_ base: [String: Any], _ more: [String: Any]) -> [String: Any] { base.merging(more) { $1 } }
        // TeamDialogTests.swift: apps/team/sso_domains.py names a domain as a person reads it, and the encoded name too.
        let domain: [String: Any] = ["domain_id": 7, "domain": "xn--bcher-kva.de", "name": "bücher.de"]
        let provider: [String: Any] = ["protocol": "oidc", "issuer_host": "idp.acme.example"]
        let sentences: [(String, String)] = [
            (say("domain_added", domain), "maya added the domain bücher.de"),
            (say("domain_verified", domain), "maya verified bücher.de"),
            (say("domain_verified", on(domain, ["again": true])), "maya found bücher.de's DNS record again"),
            (say("domain_verified", on(domain, ["again": true]), actor: nil), "bücher.de's DNS record was found again"),
            (say("domain_failing", on(domain, ["unverify_date": "2027-12-10T12:00:00Z"]), actor: nil),
             "NewsBlur couldn't find bücher.de's DNS record. The domain loses its verification on December 10 unless the record is back."),
            (say("domain_failing", domain, actor: nil),
             "NewsBlur couldn't find bücher.de's DNS record. The domain will lose its verification unless the record is back."),
            (say("domain_unverified", on(domain, ["days": 7]), actor: nil),
             "bücher.de lost its verification after its DNS record was missing for 7 days"),
            (say("domain_unverified", on(domain, ["days": 1]), actor: nil),
             "bücher.de lost its verification after its DNS record was missing for 1 day"),
            (say("domain_unverified", domain, actor: nil), "bücher.de lost its verification after its DNS record went missing"),
            (say("domain_removed", on(domain, ["was_verified": true])), "maya removed the domain bücher.de"),
            (say("domain_added", ["domain_id": 7]), "maya changed the team"),
            (say("domain_failing", ["domain_id": 7, "name": NSNull()], actor: nil), "The team was changed"),
            (say("sso_provider_saved", provider), "maya saved idp.acme.example as the team's OpenID Connect provider"),
            (say("sso_provider_saved", on(provider, ["protocol": "saml"])), "maya saved idp.acme.example as the team's SAML provider"),
            (say("sso_provider_saved", on(provider, ["protocol": "other"])),
             "maya saved idp.acme.example as the team's single sign-on provider"),
            (say("sso_provider_saved", on(provider, ["issuer_host": ""])), "maya saved the team's single sign-on provider"),
            (say("sso_provider_removed", provider), "maya removed idp.acme.example, the team's single sign-on provider"),
            (say("sso_provider_removed", ["protocol": "oidc"]), "maya removed the team's single sign-on provider"),
            (say("sso_check_failing", provider, actor: nil),
             "NewsBlur couldn't check the single sign-on settings at idp.acme.example. Sign in keeps using the last settings that worked."),
            (say("sso_check_failing", ["protocol": "oidc"], actor: nil),
             "NewsBlur couldn't check the single sign-on provider's settings. Sign in keeps using the last settings that worked."),
            (say("sso_check_recovered", provider, actor: nil), "NewsBlur could check the single sign-on settings at idp.acme.example again"),
            (say("sso_check_recovered", [:], actor: nil), "NewsBlur could check the single sign-on provider's settings again"),
            (say("member_joined", ["role": "member", "via": "sso"]), "maya joined with single sign-on"),
            (say("member_joined", ["role": "member", "via": "sso", "earlier_seat": true]), "maya joined with single sign-on"),
            (say("sso_linked", domain), "maya linked their account to single sign-on"),
            (say("sso_join_refused", on(domain, ["reason": "seat_limit"])), "maya couldn't join because the team is full"),
            (say("sso_join_refused", on(domain, ["reason": "seat_limit"]), actor: nil),
             "Someone from bücher.de couldn't join because the team is full"),
            (say("sso_join_refused", ["reason": "seat_limit", "domain": NSNull(), "name": NSNull()], actor: nil),
             "Someone couldn't join because the team is full"),
            (say("sso_join_refused", on(domain, ["reason": "joining_off"])),
             "maya signed in with single sign-on but didn't join, since joining at first sign in is off"),
            (say("sso_join_refused", on(domain, ["reason": "joining_off"]), actor: nil),
             "Someone from bücher.de signed in with single sign-on but didn't join, since joining at first sign in is off"),
            (say("sso_join_refused", ["reason": "joining_off", "name": NSNull()], actor: nil),
             "Someone signed in with single sign-on but didn't join, since joining at first sign in is off"),
            (say("sso_joining_changed", ["join_on_sign_in": true]), "maya let people join at first sign in"),
            (say("sso_joining_changed", ["join_on_sign_in": false]), "maya turned off joining at first sign in"),
            (say("sso_joining_changed", [:]), "maya changed who joins at first sign in"),
            (say("require_sso_on", ["teammates": 12]), "maya required single sign-on for 12 teammates"),
            (say("require_sso_on", ["teammates": 1]), "maya required single sign-on for 1 teammate"),
            (say("require_sso_on", ["teammates": 0]), "maya required single sign-on for 0 teammates"),
            (say("require_sso_on", [:]), "maya required single sign-on"),
            (say("require_sso_off", ["teammates": 12]), "maya stopped requiring single sign-on"),
            (say("session_days_changed", ["old_days": NSNull(), "days": 30]), "maya made teammates sign in again after 30 days"),
            (say("session_days_changed", ["old_days": 30, "days": 1]), "maya made teammates sign in again after 1 day"),
            (say("session_days_changed", ["old_days": 7, "days": NSNull()]), "maya stopped limiting how long teammates stay signed in"),
            (say("session_days_changed", [:]), "maya changed how long teammates stay signed in"),
            (say("scim_token_made", ["replaced": false]), "maya turned on SCIM"),
            (say("scim_token_made", ["replaced": true]), "maya made a new SCIM token, and the old one stopped working"),
            (say("scim_turned_off", ["provider_removed": false]), "maya turned off SCIM"),
            (say("scim_turned_off", ["provider_removed": true]), "maya removed the single sign-on provider, which turned off SCIM"),
            (say("scim_owner_kept", ["user_id": 23], actor: nil), "Your directory turned off maya, who owns the team and stays on it"),
            (say("scim_owner_kept", [:], actor: nil), "Your directory turned off the owner, who owns the team and stays on it"),
            (say("staff_sent_closed_sites", ["user_id": 28, "username": "casey"], actor: "staffer"),
             "NewsBlur staff sent casey the sites of their closed account"),
            (say("staff_opened_closed_account", ["user_id": 28], actor: "staffer"), "NewsBlur staff opened casey's closed account"),
            (say("sso_some_later_action", ["made_up": true]), "maya changed the team"),
        ]
        for (actual, expected) in sentences {
            XCTAssertEqual(actual, expected)
            XCTAssertFalse(actual.contains("null") || actual.contains("%") || actual.contains("_"), actual)
        }
    }

    /// Rule: a removal or a leave says the account was closed exactly when its entry carries account_closed true
    /// (apps/team/sso_accounts.py close_account adds it, and leaves it out otherwise), whoever removed them: the owner, a
    /// manager, or the team's directory (apps/team/scim.py, no actor, via scim).
    func test_aRemovalOrALeaveSaysTheAccountWasClosedOnlyWhenItsEntrySaysSo() {
        let members = [TeamDialogMember(json: member(28, "casey", "member"))!]
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
            TeamActivityLog.sentence(entry(action, actor: actor, actorId: actor == nil ? nil : 23, details: details), members: members,
                                     viewerRole: "owner").text
        }
        XCTAssertEqual(say("member_removed", ["user_id": 28, "username": "casey", "account_closed": true]),
                       "maya removed casey and their account was closed")
        XCTAssertEqual(say("member_removed", ["user_id": 28, "username": "casey"]), "maya removed casey")
        XCTAssertEqual(say("member_removed", ["user_id": 28, "account_closed": false]), "maya removed casey",
                       "A removal that closed nothing says nothing of it")
        XCTAssertEqual(say("member_left", ["account_closed": true], actor: "casey"), "casey left the team and their account was closed")
        XCTAssertEqual(say("member_left", [:], actor: "casey"), "casey left the team")
        XCTAssertEqual(say("member_left", ["account_closed": false], actor: "casey"), "casey left the team")
        XCTAssertEqual(say("member_removed", ["user_id": 28, "username": "casey", "via": "scim"], actor: nil), "Your directory removed casey")
        XCTAssertEqual(say("member_removed", ["user_id": 28, "username": "casey", "via": "scim", "account_closed": true], actor: nil),
                       "Your directory removed casey and their account was closed")
        XCTAssertEqual(say("member_removed", ["user_id": 99, "via": "scim", "account_closed": false], actor: nil),
                       "Your directory removed a teammate")
    }

    /// A dialog that has read the team as a role, with keys laid over the team's answer.
    private func dialog(_ role: String, viewerId: Int, keys: [String: Any], requests given: Requests? = nil) -> TeamDialogModel {
        let requests = given ?? Requests()
        let model = TeamDialogModel(tab: .members, viewer: viewer(viewerId), requests: requests)
        model.reload()
        requests.sent.last?.done(["code": 1, "team": teamJSON(role).merging(keys) { $1 }])
        return model
    }

    /// Rule: removing a teammate whose account the team's single sign-on made asks "Remove priya from the team?" with the
    /// server's closing sentence after it, in place of their plan's; on a team where a removal signs the person out,
    /// that sentence comes last, for every teammate. Both are shown as sent, each on its own line, to the owner and the
    /// managers, whose answers carry them, and an answer without the keys asks as before.
    func test_removingATeammateWhoseAccountSingleSignOnMadeSaysItCloses_andSigningOutComesLast() throws {
        // TeamDialogTests.swift: sentences that read nothing like the app's own, so one reworded or put in order shows.
        let closing = "Leur compte a été créé par votre authentification unique, donc le retirer le ferme aussi."
        let signsOut = "Le retirer le déconnecte aussi de NewsBlur sur chaque appareil."
        let keys: [String: Any] = ["removal_closes_account": ["user_ids": [25], "message": closing], "removal_signs_out": signsOut]
        let requests = Requests()
        let owner = dialog("owner", viewerId: 23, keys: keys, requests: requests)
        owner.ask(.remove(userId: 25))
        XCTAssertEqual(owner.question?.title, "Remove priya from the team?")
        XCTAssertEqual(owner.question?.message, closing + "\n" + signsOut)
        XCTAssertEqual(owner.question?.button, "Remove")
        owner.cancelQuestion()
        owner.ask(.remove(userId: 26))
        XCTAssertEqual(owner.question?.title, "Remove jordan from the team? Their account goes back to its own plan right away.")
        XCTAssertEqual(owner.question?.message, signsOut, "A teammate whose account stays hears only that they are signed out")
        owner.cancelQuestion()
        XCTAssertEqual(requests.sent.count, 1, "Asking sends nothing")

        let manager = dialog("manager", viewerId: 24, keys: keys)
        manager.ask(.remove(userId: 25))
        XCTAssertEqual(manager.question?.message, closing + "\n" + signsOut, "A manager's answer carries the same sentences")

        let closesOnly = dialog("owner", viewerId: 23, keys: ["removal_closes_account": ["user_ids": [25], "message": closing],
                                                             "removal_signs_out": NSNull()])
        closesOnly.ask(.remove(userId: 25))
        XCTAssertEqual(closesOnly.question?.message, closing)

        // TeamDialogTests.swift: an older server, a Premium Team, or a team where a removal does neither.
        let neither: [[String: Any]] = [[:], ["removal_closes_account": NSNull(), "removal_signs_out": NSNull()]]
        for keys in neither {
            let plain = dialog("owner", viewerId: 23, keys: keys)
            plain.ask(.remove(userId: 25))
            XCTAssertEqual(plain.question?.title, "Remove priya from the team? Their account goes back to its own plan right away.")
            XCTAssertNil(plain.question?.message)
        }
    }

    /// Rule: when leaving would close the viewer's account, which the team's single sign-on made, the Leave row's hint is
    /// the server's sentence, the sentence also follows "Leave Harbor Dispatch now?", and the button reads "Leave and
    /// close it"; with the key null or missing, the row, the question and its button read as before.
    func test_leavingAnAccountSingleSignOnMadeSaysItCloses_andAnyoneElsesLeaveReadsAsBefore() throws {
        let leaving = "Ce compte a été créé par l'authentification unique de Harbor Dispatch, donc le quitter le ferme."
        let plan = "Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep."
        let closes = dialog("member", viewerId: 25, keys: ["leaving_closes_account": leaving])
        XCTAssertEqual(TeamDialogText.leaveRowHint(try XCTUnwrap(closes.team)), leaving)
        closes.ask(.leave)
        XCTAssertEqual(closes.question?.title, "Leave Harbor Dispatch now?")
        XCTAssertEqual(closes.question?.message, leaving)
        XCTAssertEqual(closes.question?.button, "Leave and close it")
        XCTAssertEqual(closes.question?.destructive, true)

        let before: [[String: Any]] = [["leaving_closes_account": NSNull()], [:]]
        for keys in before {
            let plain = dialog("member", viewerId: 25, keys: keys)
            XCTAssertEqual(TeamDialogText.leaveRowHint(try XCTUnwrap(plain.team)), plan)
            plain.ask(.leave)
            XCTAssertEqual(plain.question?.title, "Leave Harbor Dispatch now?")
            XCTAssertEqual(plain.question?.message, plan)
            XCTAssertEqual(plain.question?.button, "Leave")
        }
    }

    private let askSentence = "Add a personal email so you can get back into this account if you leave Harbor Dispatch."

    /// GET /team/sso/personal_email's personal_email (apps/team/sso_recovery.py personal_email_state).
    private func personalEmailJSON(asked: Bool, email: String? = nil, pending: String? = nil) -> [String: Any] {
        ["asked": asked, "message": asked ? askSentence as Any : NSNull(), "email": email.map { $0 as Any } ?? NSNull(),
         "confirmed": email != nil, "pending_email": pending.map { $0 as Any } ?? NSNull()]
    }

    /// A dialog that has read the team as priya and drawn Members, with GET /team/sso/personal_email answered so, or not
    /// at all for nil.
    private func personalEmailDialog(_ json: [String: Any]?, requests: Requests) -> TeamPersonalEmailModel {
        let model = loadedModel("member", viewerId: 25, requests: requests)
        model.membersShown()
        requests.sent.last?.done(json.map { ["code": 1, "personal_email": $0] as [String: Any] })
        return model.personalEmail
    }

    /// Rule: the personal email line shows only when the read says the account is asked or holds an address (the
    /// contract's "Apps' Account line"): the server's ask with a field and Add when asked with none, the waiting address
    /// with Send again and a way to use another, the confirmed address with Change and Remove, and Remove alone for
    /// someone no longer asked. A read that failed, or one asking nothing and holding nothing, draws nothing.
    func test_thePersonalEmailLineShowsOnlyWhenAskedOrHoldingAnAddress() {
        func shown(_ json: [String: Any]?, editing: Bool = false) -> TeamPersonalEmailShown? {
            TeamPersonalEmailRules.shown(TeamPersonalEmailState(json: json), editing: editing, notice: nil)
        }
        XCTAssertNil(shown(nil), "A failed read draws nothing")
        XCTAssertNil(shown(personalEmailJSON(asked: false)), "Someone not asked, holding nothing, sees nothing")
        XCTAssertEqual(shown(personalEmailJSON(asked: true)), TeamPersonalEmailShown(hint: askSentence, field: true))
        XCTAssertEqual(shown(personalEmailJSON(asked: true, pending: "priya@home.example")),
                       TeamPersonalEmailShown(lines: [.waiting("priya@home.example")], sendAgain: "priya@home.example", otherAddress: true))
        XCTAssertEqual(shown(personalEmailJSON(asked: true, email: "priya@home.example")),
                       TeamPersonalEmailShown(address: "priya@home.example", change: true, remove: true))
        XCTAssertEqual(shown(personalEmailJSON(asked: true, email: "priya@home.example"), editing: true),
                       TeamPersonalEmailShown(lines: [.stays("priya@home.example")], field: true, cancel: true),
                       "Change keeps the confirmed address until a new one is confirmed")
        XCTAssertEqual(shown(personalEmailJSON(asked: true, email: "priya@home.example", pending: "reads@home.example")),
                       TeamPersonalEmailShown(lines: [.waiting("reads@home.example"), .stays("priya@home.example")],
                                              sendAgain: "reads@home.example", otherAddress: true, remove: true))
        XCTAssertEqual(shown(personalEmailJSON(asked: false, email: "priya@home.example")),
                       TeamPersonalEmailShown(address: "priya@home.example", remove: true), "Someone no longer asked can only remove it")
        XCTAssertEqual(shown(personalEmailJSON(asked: false, pending: "priya@home.example")),
                       TeamPersonalEmailShown(lines: [.waiting("priya@home.example")], remove: true))
        var unconfirmed = personalEmailJSON(asked: false)
        unconfirmed["email"] = "priya@home.example"
        XCTAssertNil(shown(unconfirmed), "An address the server doesn't call confirmed isn't shown as one")
        XCTAssertEqual(TeamPersonalEmailSaying.waiting("priya@home.example").sentence.text,
                       "priya@home.example is waiting to be confirmed. Open the link we sent.")
    }

    /// Rule: Send again sends the waiting address exactly as the server sent it, whatever the field holds; Add sends the
    /// address typed, trimmed, and nothing else, and an empty field sends nothing. The answer's sentence shows as sent.
    func test_sendAgainSendsTheAddressWaiting_andAddSendsWhatWasTypedTrimmed() throws {
        let requests = Requests()
        let model = personalEmailDialog(personalEmailJSON(asked: true, pending: "Priya@Home.example"), requests: requests)
        model.draft = "  someone.else@home.example "
        model.sendAgain()
        let again = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(again.path, "/team/sso/personal_email/add")
        XCTAssertEqual(again.parameters, ["email": "Priya@Home.example"])
        let sent = "We sent a link to Priya@Home.example. Open it within 7 days to confirm the address."
        again.done(["code": 1, "message": sent, "personal_email": personalEmailJSON(asked: true, pending: "Priya@Home.example")])
        XCTAssertEqual(model.shown?.lines, [.server(sent)], "The server's sentence takes the waiting line's place")

        model.edit(true)
        model.draft = "   "
        let count = requests.sent.count
        model.add()
        XCTAssertEqual(requests.sent.count, count, "An empty field sends nothing")
        model.draft = "  someone.else@home.example \n"
        model.add()
        XCTAssertEqual(requests.sent.last?.path, "/team/sso/personal_email/add")
        XCTAssertEqual(requests.sent.last?.parameters, ["email": "someone.else@home.example"])
    }

    /// Rule: Remove asks first, in place, and only the answered question posts /team/sso/personal_email/remove, with
    /// nothing in it; its answer's sentence shows as sent, even once nothing else is left to show.
    func test_removeAsksFirst_andOnlyTheAnsweredQuestionSends() throws {
        let requests = Requests()
        let model = personalEmailDialog(personalEmailJSON(asked: false, email: "priya@home.example"), requests: requests)
        let count = requests.sent.count
        model.askRemove()
        XCTAssertTrue(model.askingRemove)
        XCTAssertEqual(requests.sent.count, count, "Remove sends nothing before it is answered")
        model.cancelRemove()
        XCTAssertFalse(model.askingRemove)
        XCTAssertEqual(requests.sent.count, count)
        model.askRemove()
        model.confirmRemove()
        let removal = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(removal.method, "POST")
        XCTAssertEqual(removal.path, "/team/sso/personal_email/remove")
        XCTAssertEqual(removal.parameters, [:])
        removal.done(["code": 1, "message": "Your personal email is removed.", "personal_email": personalEmailJSON(asked: false)])
        XCTAssertEqual(model.shown?.lines, [.server("Your personal email is removed.")])
    }

    /// Rule: Add, Send again and Remove go through one path that draws only the newest answer: an answer that comes after
    /// a later request's never draws the personal email as it was before that request.
    func test_anOlderAnswerIsNeverDrawnOverANewerOne() throws {
        let requests = Requests()
        let model = personalEmailDialog(personalEmailJSON(asked: true, pending: "priya@home.example"), requests: requests)
        model.sendAgain()
        let again = try XCTUnwrap(requests.sent.last)
        model.edit(true)
        model.draft = "reads@home.example"
        model.add()
        let add = try XCTUnwrap(requests.sent.last)
        let newer = "We sent a link to reads@home.example. Open it within 7 days to confirm the address."
        add.done(["code": 1, "message": newer, "personal_email": personalEmailJSON(asked: true, pending: "reads@home.example")])
        again.done(["code": 1, "message": "We sent a link to priya@home.example. Open it within 7 days to confirm the address.",
                    "personal_email": personalEmailJSON(asked: true, pending: "priya@home.example")])
        XCTAssertEqual(model.state?.pending, "reads@home.example", "The older answer isn't drawn over the newer one")
        XCTAssertEqual(model.shown?.lines, [.server(newer)])
        XCTAssertNil(model.sending)
    }

    /// Rule: a refusal shows the server's sentence as sent, never the app's own, and keeps the field with what was
    /// typed; only an answer that never came reads the app's own sentence.
    func test_aPersonalEmailRefusalShowsTheServersSentenceAsSent_andKeepsWhatWasTyped() throws {
        let requests = Requests()
        let model = personalEmailDialog(personalEmailJSON(asked: true), requests: requests)
        model.draft = "priya@harbor.example"
        model.add()
        let refusal = "C'est l'adresse de ce compte. Ajoutez-en une que vous garderez si vous quittez l'équipe."
        requests.sent.last?.done(["code": -1, "reason": "own_email", "message": refusal])
        XCTAssertEqual(model.error, refusal)
        XCTAssertEqual(model.draft, "priya@harbor.example")
        XCTAssertEqual(model.shown?.field, true)
        XCTAssertNil(model.sending)
        model.add()
        requests.sent.last?.done(nil)
        XCTAssertEqual(model.error, "That didn't go through. Check your connection and try again.")
    }

    /// Rule: the personal email is read when Members opens for an account on a team, once for the dialog, never before
    /// the team is read and never for an account on no team; a read that fails draws nothing.
    func test_thePersonalEmailIsReadWhenMembersOpensForATeam_onceAndNeverForAnAccountOnNoTeam() throws {
        func reads(_ requests: Requests) -> Int { requests.sent.filter { $0.path == "/team/sso/personal_email" }.count }

        let none = Requests()
        let noTeam = TeamDialogModel(tab: .members, viewer: viewer(28), requests: none)
        noTeam.membersShown()
        XCTAssertEqual(reads(none), 0, "Nothing is read before the team is")
        noTeam.reload()
        none.sent.last?.done(["code": 1, "team": NSNull()])
        noTeam.membersShown()
        XCTAssertEqual(reads(none), 0, "An account on no team asks nothing")

        let requests = Requests()
        let model = loadedModel("member", viewerId: 25, requests: requests, tab: .activity)
        model.membersShown()
        XCTAssertEqual(reads(requests), 0, "A dialog open on another tab reads nothing")
        model.select(.members)
        model.membersShown()
        model.membersShown()
        XCTAssertEqual(reads(requests), 1, "Members reads it once for the dialog")
        requests.sent.last?.done(nil)
        XCTAssertNil(model.personalEmail.shown, "A failed read draws nothing")
    }

    // MARK: - The personal email in Preferences, and the member line

    /// Preferences for an account the feed list puts on a team, or not, whose Account section takes the given model.
    private func preferences(onTeam: @escaping () -> Bool, model: TeamPersonalEmailModel) -> PreferencesViewModel {
        let preferences = PreferencesViewModel(isMac: false)
        preferences.onTeam = onTeam
        preferences.personalEmailModel = { model }
        return preferences
    }

    /// Rule: Preferences' Account section draws the personal email line under the same rule as Members, from GET
    /// /team/sso/personal_email alone, read each time Preferences opens and never before: when the read says the
    /// account is asked or holds an address, and nothing otherwise or when the read fails.
    func test_preferencesAccountShowsTheLineOnlyWhenTheReadSaysAskedOrHolding_readEachTimeItOpens() {
        let requests = Requests()
        let preferences = preferences(onTeam: { true }, model: TeamPersonalEmailModel(requests: requests))
        XCTAssertTrue(requests.sent.isEmpty, "Nothing is read before Preferences opens")
        XCTAssertFalse(preferences.showsPersonalEmail)
        let reads: [([String: Any], Bool)] = [
            (personalEmailJSON(asked: true), true),
            (personalEmailJSON(asked: false), false),
            (personalEmailJSON(asked: false, email: "priya@home.example"), true),
            (personalEmailJSON(asked: true, pending: "priya@home.example"), true),
        ]
        for (json, shows) in reads {
            preferences.preferencesShown()
            XCTAssertEqual(requests.sent.last?.path, "/team/sso/personal_email")
            requests.sent.last?.done(["code": 1, "personal_email": json])
            XCTAssertEqual(preferences.showsPersonalEmail, shows, "\(json)")
        }
        preferences.preferencesShown()
        requests.sent.last?.done(nil)
        XCTAssertFalse(preferences.showsPersonalEmail, "A failed read draws nothing")
        XCTAssertEqual(requests.sent.count, 5, "Each opening reads once")
    }

    /// Rule: the team dialog's Members tab and Preferences draw one model for the signed in account, so a change made
    /// in one place is what the other shows, and the next opening of either reads the server again; another account
    /// gets a model of its own.
    func test_aChangeInOnePlaceIsWhatTheOtherShows_andAnotherAccountHasItsOwn() throws {
        let requests = Requests()
        let account = "priya-\(UUID().uuidString)"
        let dialog = TeamDialogModel(tab: .members, viewer: viewer(25), requests: requests,
                                     personalEmail: TeamPersonalEmailModel.shared(account: account, requests: { requests }))
        dialog.reload()
        requests.sent.last?.done(["code": 1, "team": teamJSON("member")])
        dialog.membersShown()
        requests.sent.last?.done(["code": 1, "personal_email": personalEmailJSON(asked: false, email: "priya@home.example")])
        let preferences = preferences(onTeam: { true }, model: TeamPersonalEmailModel.shared(account: account, requests: { Requests() }))
        preferences.preferencesShown()
        requests.sent.last?.done(["code": 1, "personal_email": personalEmailJSON(asked: false, email: "priya@home.example")])
        XCTAssertEqual(preferences.personalEmail?.shown?.address, "priya@home.example")

        // TeamDialogTests.swift: Remove in the Members tab.
        dialog.personalEmail.askRemove()
        dialog.personalEmail.confirmRemove()
        XCTAssertEqual(requests.sent.last?.path, "/team/sso/personal_email/remove")
        requests.sent.last?.done(["code": 1, "message": "Your personal email is removed.", "personal_email": personalEmailJSON(asked: false)])
        XCTAssertEqual(preferences.personalEmail?.shown?.lines, [.server("Your personal email is removed.")],
                       "Preferences shows what Members did")
        XCTAssertNil(preferences.personalEmail?.shown?.address)

        preferences.preferencesShown()
        XCTAssertEqual(requests.sent.last?.path, "/team/sso/personal_email", "The next opening reads again")
        requests.sent.last?.done(["code": 1, "personal_email": personalEmailJSON(asked: false)])
        XCTAssertFalse(preferences.showsPersonalEmail)
        XCTAssertNil(dialog.personalEmail.shown, "Members draws what Preferences read")

        let other = TeamPersonalEmailModel.shared(account: "devon-\(UUID().uuidString)", requests: { Requests() })
        XCTAssertNil(other.shown, "Another account starts with nothing of priya's")
    }

    /// Rule: Preferences asks nothing for an account the feed list puts on no team, and a line drawn while the account
    /// was on one is gone once it is on none.
    func test_preferencesAsksNothingForAnAccountOnNoTeam() {
        let none = Requests()
        let noTeam = preferences(onTeam: { false }, model: TeamPersonalEmailModel(requests: none))
        noTeam.preferencesShown()
        XCTAssertTrue(none.sent.isEmpty, "No read for an account on no team")
        XCTAssertFalse(noTeam.showsPersonalEmail)

        var onTeam = true
        let requests = Requests()
        let leaving = preferences(onTeam: { onTeam }, model: TeamPersonalEmailModel(requests: requests))
        leaving.preferencesShown()
        requests.sent.last?.done(["code": 1, "personal_email": personalEmailJSON(asked: true)])
        XCTAssertTrue(leaving.showsPersonalEmail)
        onTeam = false
        leaving.preferencesShown()
        XCTAssertEqual(requests.sent.count, 1, "Once on no team, opening asks nothing")
        XCTAssertFalse(leaving.showsPersonalEmail)
    }

    /// Rule: a member of a team that requires single sign-on reads "Your team signs in with single sign-on." under the
    /// team's name, as on the web (reader_team.js sso_member_line), which tells such a team by GET /team/ sending
    /// personal_email at all (common/team_security.js requires_sso). The owner and managers have the Security tab and
    /// read nothing here, and an answer without the key, or with it null, draws nothing.
    func test_aMemberOfATeamThatRequiresSingleSignOnReadsSoUnderTheTeamsName_andNobodyElse() {
        func line(_ role: String, _ keys: [String: Any]) -> String? {
            TeamDialogText.ssoMemberLine(TeamDialogTeam(json: teamJSON(role).merging(keys) { $1 })!)
        }
        let requires: [String: Any] = ["personal_email": personalEmailJSON(asked: true)]
        XCTAssertEqual(line("member", requires), "Your team signs in with single sign-on.")
        XCTAssertEqual(line("member", ["personal_email": personalEmailJSON(asked: false)]), "Your team signs in with single sign-on.",
                       "A member who isn't asked for a personal email is still on a team that requires single sign-on")
        XCTAssertNil(line("manager", requires))
        XCTAssertNil(line("owner", requires))
        XCTAssertNil(line("member", ["personal_email": NSNull()]))
        XCTAssertNil(line("member", [:]))
    }
}

/// TeamDialogTests.swift: a team screen drawn for real in a window, read through the words its views say they draw
/// (TeamDrawnTexts in TeamPlansView.swift): every TeamButton's title, and the team plans block's line and its button
/// on the premium screen. SwiftUI builds preferences whatever the device's accessibility settings are. It builds a
/// hosted view's accessibility elements only where app accessibility is on, which a simulator booted for one CI run
/// has off, so reading those found nothing there. It sees only the words views mark, so it can count those, but it
/// can't say that no text anywhere on the screen carries something.
@MainActor enum TeamDrawn {
    struct Element {
        let label: String
        let isButton: Bool

        /// A button that opens the web's team plans (TeamWebPlansLink, TeamPlansSection).
        var leadsToTheWebsPlans: Bool { isButton && label == TeamPlanText.openOnWeb }
    }

    /// How long a view has to come on the screen: far past the stalls CI's slow runners show, short enough that a view
    /// that never comes costs one brief failure, after which the test stops instead of trying its next state.
    static let appearTimeout: TimeInterval = 15

    /// A view on the screen in a window of its own, until close takes it away.
    @MainActor final class Shown {
        private let window: UIWindow
        private let previousWindow: UIWindow?
        fileprivate let drawn: Drawn

        fileprivate init(window: UIWindow, previousWindow: UIWindow?, drawn: Drawn) {
            self.window = window
            self.previousWindow = previousWindow
            self.drawn = drawn
        }

        /// Takes the view off the screen, as a sheet closing does.
        func close() {
            window.rootViewController = nil
            window.isHidden = true
            previousWindow?.makeKeyAndVisible()
        }
    }

    /// What the view said it draws, and whether it has come on the screen.
    fileprivate final class Drawn: @unchecked Sendable {
        var texts: [TeamDrawnText]?
        var appeared = false
    }

    /// The test's own mark at the root of what it draws. It arrives in the same pass as everything under it, so once
    /// it is there the whole view has said what it draws.
    private static let root = TeamDrawnText(text: "TeamDrawn root", isButton: false)

    /// Draws the view in a window and waits until it is on the screen and has said what it draws. A view that doesn't
    /// come within appearTimeout fails once and throws, which stops the test.
    static func show<V: View>(_ view: V, height: CGFloat = 5000) throws -> Shown {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let drawn = Drawn()
        let marked = view
            .transformPreference(TeamDrawnTexts.self) { $0.append(root) }
            .onPreferenceChange(TeamDrawnTexts.self) { texts in drawn.texts = texts }
            .onAppear { drawn.appeared = true }
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 430, height: height)
        window.rootViewController = UIHostingController(rootView: marked)
        window.makeKeyAndVisible()
        let shown = Shown(window: window, previousWindow: previousWindow, drawn: drawn)
        let deadline = Date().addingTimeInterval(appearTimeout)
        while !(drawn.appeared && drawn.texts?.contains(root) == true) && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        }
        let appeared = drawn.appeared && drawn.texts?.contains(root) == true
        if !appeared {
            shown.close()
        }
        return try XCTUnwrap(appeared ? shown : nil, "The view came on the screen within \(Int(appearTimeout)) seconds")
    }

    /// Draws the view in a tall window and reads every element it says it draws.
    static func elements<V: View>(_ view: V) throws -> [Element] {
        let shown = try show(view)
        defer { shown.close() }
        return (shown.drawn.texts ?? []).filter { $0 != root }.map { Element(label: $0.text, isButton: $0.isButton) }
    }
}
