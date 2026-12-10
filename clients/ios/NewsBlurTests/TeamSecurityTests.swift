import UIKit
import XCTest

@testable import NewsBlur

/// TeamSecurityTests.swift checks the team dialog's Security tab (TeamSecurity.swift, TeamSecurityView.swift): who
/// gets it and asks GET /team/sso, what the owner, a manager, a Premium Team team and an ended plan may do, what each
/// change sends, which answer is drawn, where the client secret goes, the test sign in's reading again, and what the
/// tab says for every value an answer may carry or lack. The rules are the web's (media/js/newsblur/common/team_security.js,
/// node/tests/team_security.test.js) and the answers have the shapes apps/team/sso_views.py sends. Every value is made up.
@MainActor final class Test_TeamSecurity: XCTestCase {
    private var previousLanguage: Any?
    private var now = Date(timeIntervalSince1970: 1_796_000_000)
    private var scheduled: [(delay: TimeInterval, work: @MainActor () -> Void)] = []
    private var copied: [String] = []
    private var browser = Browser()

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        scheduled = []
        copied = []
        browser = Browser()
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    // MARK: - Doubles

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: String]
            let file: TeamUploadFile?
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        var security: [Sent] { sent.filter { $0.path.hasPrefix("/team/sso") } }

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, file: nil, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, file: nil, done: done))
        }

        func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, file: file, done: done))
        }
    }

    @MainActor private final class Browser: SingleSignOnBrowsing {
        var opened: [URL] = []
        var completion: ((URL?, Error?) -> Void)?

        func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
            opened.append(url)
            self.completion = completion
            return true
        }

        func close() {
            completion = nil
        }

        func closedByOwner() {
            let completion = self.completion
            self.completion = nil
            completion?(nil, NSError(domain: "made.up.cancel", code: 1))
        }
    }

    // MARK: - Answers

    private nonisolated static let testURL = "https://newsblur.example/sso/start/made0up0public00?purpose=test"
    private nonisolated static let pattern = "^https:\\/\\/newsblur\\.example\\/sso\\/saml\\/made0up0public00\\/acs$"

    private func domainJSON(_ id: Int, _ name: String, state: String = "waiting", value: Any = "newsblur-verification=made-up-token")
        -> [String: Any] {
        ["domain_id": id, "domain": name, "name": name, "state": state, "record_name": "_newsblur.\(name)", "record_value": value,
         "added_by": ["user_id": 23, "username": "maya"], "added_date": "2026-12-01T10:00:00Z",
         "verified_date": state == "verified" ? "2026-12-03T10:00:00Z" as Any : NSNull(), "last_checked_date": "2026-12-09T10:00:00Z",
         "failing_since": NSNull(), "unverify_date": NSNull()]
    }

    private func testJSON(_ state: String = "not_tried", date: Any = NSNull(), email: Any = NSNull(), message: Any = NSNull())
        -> [String: Any] {
        ["state": state, "date": date, "email": email, "by": NSNull(), "worked_date": state == "worked" ? date : NSNull(),
         "reason": state == "failed" ? "provider_refused" as Any : NSNull(), "message": message, "email_note": NSNull()]
    }

    private func providerJSON(_ kind: String, saved: Bool = true, test: [String: Any]? = nil, hint: Any = "8f2c",
                              testURL: Any = Test_TeamSecurity.testURL) -> [String: Any] {
        let details: [String: Any] = kind == "oidc" ? ["redirect_uri": "https://newsblur.example/sso/oidc/callback"] : [
            "entity_id": "https://newsblur.example/sso/saml/made0up0public00/metadata",
            "acs_url": "https://newsblur.example/sso/saml/made0up0public00/acs",
            "sign_on_url": "https://newsblur.example/sso/start/made0up0public00",
            "metadata_url": "https://newsblur.example/sso/saml/made0up0public00/metadata",
            "acs_url_pattern": Self.pattern,
        ]
        return ["protocol": kind, "newsblur_details": details, "saved": saved,
                "issuer": saved ? (kind == "oidc" ? "https://acme.example/oauth2" : "https://idp.acme.example/made-up") as Any : NSNull(),
                "issuer_host": saved ? (kind == "oidc" ? "acme.example" : "idp.acme.example") as Any : NSNull(),
                "sign_in_url": kind == "saml" && saved ? "https://idp.acme.example/sso" as Any : NSNull(),
                "provider_metadata_url": kind == "saml" && saved ? "https://idp.acme.example/metadata" as Any : NSNull(),
                "metadata_refreshed_date": kind == "saml" && saved ? "2026-12-05T10:00:00Z" as Any : NSNull(),
                "subject_source": kind == "saml" ? "nameid" as Any : NSNull(), "certificate_valid_until": NSNull(),
                "certificate_warning": NSNull(), "encryption_available": NSNull(),
                "client_id": kind == "oidc" && saved ? "made-up-client-id" : "", "client_secret_saved": kind == "oidc" && saved,
                "client_secret_hint": kind == "oidc" && saved ? hint : NSNull(), "checked_date": NSNull(),
                "discovery_refreshed_date": NSNull(), "failing": false, "failing_since": NSNull(), "check_error": NSNull(),
                "check_message": NSNull(), "test": test ?? testJSON(), "test_url": saved ? testURL : NSNull()]
    }

    /// GET /team/sso as an active Premium Team Enterprise team's owner reads it, unless told otherwise.
    private func readJSON(plan: String = "team_enterprise", refusal: String? = nil, canChange: Bool = true,
                          domains: [[String: Any]] = [], limit: Any = 20, secrets: Bool = true, provider: Any = NSNull(),
                          scim: Any = ["on": false]) -> [String: Any] {
        ["code": 1, "team_id": 1, "plan": plan,
         "enterprise_refusal": refusal.map { ["reason": "enterprise_only", "message": $0] } as Any? ?? NSNull(),
         "can_change": canChange, "domains": domains, "domains_limit": limit, "client_secrets_available": secrets,
         "provider": provider, "scim": scim]
    }

    private func read(_ json: [String: Any]) throws -> TeamSecurityRead {
        try XCTUnwrap(TeamSecurityRead(json: json))
    }

    /// The tab's model, shown for the team as role reads it, with the clock, timers, clipboard and browser the test
    /// holds.
    private func shownModel(_ requests: Requests, role: String = "owner") -> TeamSecurityModel {
        let model = TeamSecurityModel(requests: requests)
        model.clock = { [unowned self] in self.now }
        model.schedule = { [unowned self] delay, work in self.scheduled.append((delay, work)) }
        model.pasteboard = { [unowned self] in self.copied.append($0) }
        let browser = self.browser
        model.makeBrowser = { browser }
        model.fixtureFile = { nil }
        model.show(teamId: 1, role: role)
        return model
    }

    /// A model that has drawn read.
    private func loadedModel(_ requests: Requests, _ json: [String: Any], role: String = "owner") throws -> TeamSecurityModel {
        let model = shownModel(requests, role: role)
        try XCTUnwrap(requests.security.last).done(json)
        XCTAssertNotNil(model.read)
        return model
    }

    private func runScheduled() {
        let work = scheduled
        scheduled = []
        work.forEach { $0.work() }
    }

    // MARK: - The dialog

    private func member(_ userId: Int, _ username: String, _ role: String) -> [String: Any] {
        ["user_id": userId, "username": username, "role": role, "joined_date": "2026-11-27 21:25:43.823725", "photo_url": NSNull()]
    }

    private func teamJSON(_ role: String) -> [String: Any] {
        let members = [member(23, "maya", "owner"), member(24, "devon", "manager"), member(25, "priya", "member")]
        return ["id": 1, "name": "Harbor Dispatch", "name_needs_confirming": false, "plan": "team", "status": "active", "seat_limit": 10,
                "seats_used": members.count, "role": role, "members": members, "transfer": NSNull(), "members_edit_folders": true,
                "can_change_members_edit_folders": role != "member", "can_edit_folders": true, "can_change_seat_limit": role == "owner"]
    }

    private func dialog(_ role: String?, requests: Requests, tab: TeamDialogTab = .members) -> TeamDialogModel {
        let model = TeamDialogModel(tab: tab, viewer: TeamDialogViewer(userId: 23, username: nil), requests: requests)
        model.reload()
        requests.sent.last?.done(["code": 1, "team": role.map(teamJSON) as Any? ?? NSNull()])
        return model
    }

    /// Rule: only the owner and managers get the tab, and only a shown tab reads. A member's app, an account on no
    /// team, and an owner who never opens Security never ask GET /team/sso.
    func test_onlyTheOwnerAndManagersGetTheTab_andOnlyAShownTabAsks() {
        let members = Requests()
        let memberDialog = dialog("member", requests: members, tab: .security)
        memberDialog.select(.security)
        memberDialog.reload()
        members.sent.last?.done(["code": 1, "team": teamJSON("member")])
        XCTAssertFalse(TeamDialogRules.tabs(memberDialog.team).contains(.security))
        XCTAssertTrue(members.security.isEmpty, "A member's app never asks")

        let nobody = Requests()
        let noTeam = dialog(nil, requests: nobody, tab: .security)
        noTeam.select(.security)
        XCTAssertFalse(TeamDialogRules.tabs(nil).contains(.security))
        XCTAssertTrue(nobody.security.isEmpty, "An account on no team never asks")

        let owners = Requests()
        let ownerDialog = dialog("owner", requests: owners)
        ownerDialog.select(.notifications)
        ownerDialog.reload()
        owners.sent.last?.done(["code": 1, "team": teamJSON("owner")])
        XCTAssertTrue(owners.security.isEmpty, "A dialog whose Security tab is never opened never asks")
        ownerDialog.select(.security)
        XCTAssertEqual(owners.security.map(\.path), ["/team/sso"])
        XCTAssertEqual(owners.security.last?.parameters, ["team_id": "1"])

        let managers = Requests()
        let managerDialog = dialog("manager", requests: managers)
        XCTAssertTrue(TeamDialogRules.tabs(managerDialog.team).contains(.security))
        managerDialog.select(.security)
        XCTAssertEqual(managers.security.map(\.method), ["GET"], "A manager reads the tab")
    }

    // MARK: - Modes

    /// Rule: a manager reads everything and changes nothing: no form, so no client secret or its hint; no Verify,
    /// record, Remove or "Try it"; and nothing a control would send goes out, even when the answer is the owner's.
    func test_aManagerSeesNoChangeControlNorTheSecret() throws {
        let requests = Requests()
        let oidc = providerJSON("oidc", hint: "8f2c")
        let json = readJSON(canChange: true, domains: [domainJSON(1, "acme.example")], provider: oidc)
        let model = try loadedModel(requests, json, role: "manager")
        let mode = model.mode
        XCTAssertEqual(mode.kind, .manager)
        XCTAssertFalse(mode.changes)
        XCTAssertFalse(mode.controls)
        XCTAssertTrue(mode.readOnlyLine)

        model.startChange()
        model.startReplacingSecret()
        XCTAssertFalse(TeamSecurityRules.formShown(model.read?.provider, mode: mode, editing: true),
                       "No form, so neither the secret's field nor its hint, is drawn for a manager")
        XCTAssertFalse(TeamSecurityRules.formShown(model.read?.provider, mode: mode, editing: model.editing))
        let row = TeamSecurityRules.domainRow(try XCTUnwrap(model.read?.domains.first), changes: mode.changes, formats: model.formats)
        XCTAssertFalse(row.verify || row.record || row.remove)
        XCTAssertNil(TeamSecurityRules.testAddress(model.read?.provider, mode: mode))

        let before = requests.sent.count
        model.domainDraft = "beta.example"
        model.addDomain()
        model.verify(1)
        model.askRemoveDomain(1)
        model.confirmQuestion()
        model.choose("saml")
        model.saveOIDC()
        model.saveSAML()
        model.askRemoveProvider()
        model.confirmQuestion()
        model.tryTest()
        XCTAssertEqual(requests.sent.count, before, "Nothing a manager presses sends anything")
        XCTAssertTrue(browser.opened.isEmpty)
    }

    /// Rule: on Premium Team the groups are drawn as a preview that nothing can change, with the switch for the owner
    /// alone; an Enterprise plan that ended shows the server's sentence over what was saved, unchangeable too.
    func test_premiumTeamShowsTheGroupsWithNothingWorking() throws {
        let requests = Requests()
        let teamRead = readJSON(plan: "team", refusal: "Single sign-on is part of Premium Team Enterprise.", canChange: false,
                                domains: [domainJSON(1, "acme.example")], provider: providerJSON("saml", saved: false))
        let model = try loadedModel(requests, teamRead)
        XCTAssertEqual(model.mode.kind, .preview)
        XCTAssertTrue(model.mode.disabled)
        XCTAssertTrue(model.mode.card)
        XCTAssertTrue(model.mode.switchPlan, "The owner gets the switch")
        XCTAssertFalse(TeamSecurityRules.mode(model.read, role: "manager").switchPlan, "A manager doesn't")

        let before = requests.sent.count
        model.domainDraft = "beta.example"
        model.addDomain()
        model.verify(1)
        model.choose("oidc")
        model.saveSAML()
        model.askRemoveDomain(1)
        model.confirmQuestion()
        XCTAssertEqual(requests.sent.count, before, "The preview sends nothing")
        XCTAssertFalse(TeamSecurityRules.domainRow(try XCTUnwrap(model.read?.domains.first), changes: model.mode.changes,
                                                   formats: model.formats).verify)

        let ended = TeamSecurityRules.mode(try read(readJSON(refusal: "This team's plan has ended, so its single sign-on can't be changed right now.",
                                                             canChange: false)), role: "owner")
        XCTAssertEqual(ended.kind, .ended)
        XCTAssertFalse(ended.changes)
        XCTAssertFalse(ended.card)
        XCTAssertEqual(ended.notice, "This team's plan has ended, so its single sign-on can't be changed right now.")
    }

    /// Rule: when the plan ends, or the reader stops being able to change things, while the tab shows, the next read
    /// lets go of the form, the drafts, the open records and the test's watch.
    func test_aReadThatEndsChangingLetsGoOfEverythingTyped() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(domains: [domainJSON(1, "acme.example")], provider: providerJSON("oidc")))
        let field = UITextField()
        model.secret.field = field
        model.startChange()
        field.text = "made-up-typed-secret"
        model.oidc.issuer = "https://typed.example"
        model.domainDraft = "typed.example"
        model.toggleRecord(1)
        model.tryTest()
        XCTAssertNotNil(model.watch)

        model.retryRead()
        try XCTUnwrap(requests.security.last).done(readJSON(refusal: "This team's plan has ended, so its single sign-on can't be changed right now.",
                                                            canChange: false, domains: [domainJSON(1, "acme.example")],
                                                            provider: providerJSON("oidc")))
        XCTAssertEqual(model.mode.kind, .ended)
        XCTAssertFalse(model.editing)
        XCTAssertEqual(model.oidc, TeamSecurityOIDCForm())
        XCTAssertEqual(model.domainDraft, "")
        XCTAssertTrue(model.openRecords.isEmpty)
        XCTAssertNil(model.watch)
        XCTAssertEqual(field.text, "")
    }

    // MARK: - Reading

    /// Rule: only the newest answer is drawn. A read sent before a change answers after it and isn't drawn; of two
    /// changes out at once only the later one's answer is drawn, and the tab is read once more after both are in.
    func test_anOlderAnswerNeverDrawsOverANewerOne() throws {
        let requests = Requests()
        let model = shownModel(requests)
        model.retryRead()
        XCTAssertEqual(requests.security.count, 1, "A read asked while one is out waits for it")
        try XCTUnwrap(requests.security.last).done(readJSON())
        XCTAssertEqual(requests.security.count, 2, "Then it goes out")
        try XCTUnwrap(requests.security.last).done(readJSON(domains: [domainJSON(1, "acme.example")]))
        XCTAssertEqual(model.read?.domains.map(\.id), [1])

        model.retryRead()
        let stale = try XCTUnwrap(requests.security.last)
        model.domainDraft = "beta.example"
        model.addDomain()
        let add = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(add.path, "/team/sso/domains/add")
        var added = readJSON(domains: [domainJSON(1, "acme.example"), domainJSON(2, "beta.example")])
        added["domain_id"] = 2
        add.done(added)
        stale.done(readJSON(domains: [domainJSON(1, "acme.example")]))
        XCTAssertEqual(model.read?.domains.map(\.id), [1, 2], "The read sent before the add isn't drawn over its answer")
        let followUp = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(followUp.method, "GET", "A read that wasn't drawn is asked again at once when no change is out")
        followUp.done(readJSON(domains: [domainJSON(1, "acme.example"), domainJSON(2, "beta.example")]))

        model.verify(1)
        let verify = try XCTUnwrap(requests.security.last)
        model.askRemoveDomain(2)
        model.confirmQuestion()
        let remove = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(remove.path, "/team/sso/domains/remove")
        remove.done(readJSON(domains: [domainJSON(1, "acme.example")]))
        verify.done(readJSON(domains: [domainJSON(1, "acme.example", state: "verified"), domainJSON(2, "beta.example")]))
        XCTAssertEqual(model.read?.domains.map(\.id), [1], "The older change's answer isn't drawn")
        let last = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(last.method, "GET", "Changes that overlapped are followed by one more read")
        last.done(readJSON(domains: [domainJSON(1, "acme.example", state: "verified")]))
        XCTAssertEqual(model.read?.domains.first?.state, "verified")
    }

    /// Rule: a read sent while a change is out isn't drawn, even when the change's answer comes back first, since the
    /// read may be from before it; once no change is out the tab is read once more, and that read is drawn.
    func test_aReadSentDuringAnAddNeverDrawsOverTheAddsAnswer() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(domains: [domainJSON(1, "acme.example")]))
        model.domainDraft = "beta.example"
        model.addDomain()
        let add = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(add.path, "/team/sso/domains/add")
        model.retryRead()
        let during = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(during.method, "GET")
        var added = readJSON(domains: [domainJSON(1, "acme.example"), domainJSON(2, "beta.example")])
        added["domain_id"] = 2
        add.done(added)
        XCTAssertEqual(model.openRecords, [2])

        let before = requests.security.count
        during.done(readJSON(domains: [domainJSON(1, "acme.example")]))
        XCTAssertEqual(model.read?.domains.map(\.id), [1, 2], "The read sent during the add isn't drawn over its answer")
        XCTAssertEqual(model.openRecords, [2], "The new domain's record stays open")
        XCTAssertEqual(requests.security.count, before + 1, "The tab is read once more")
        let followUp = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(followUp.method, "GET")

        followUp.done(readJSON(domains: [domainJSON(1, "acme.example", state: "verified"), domainJSON(2, "beta.example")]))
        XCTAssertEqual(model.read?.domains.map(\.state), ["verified", "waiting"], "The read made after the add is drawn")
        XCTAssertEqual(model.openRecords, [2])
        XCTAssertEqual(requests.security.count, before + 1, "One more read, and no other")
    }

    /// Rule: the same holds when the change is refused: a read that crossed it isn't drawn, what was drawn stays, and
    /// the read made once no change is out is drawn. It is made at once when the refusal came first, and when the
    /// refusal is in when the read came back while the change was out.
    func test_aReadThatCrossesARefusedChangeIsReadAgainAndThenDrawn() throws {
        let refusal: [String: Any] = ["code": -1, "reason": "public_domain",
                                      "message": "beta.example is a public email provider, so it can't belong to a team."]
        let drawn = readJSON(domains: [domainJSON(1, "acme.example")])
        let later = readJSON(domains: [domainJSON(1, "acme.example", state: "verified")])

        // The read goes out during the add, and the refusal comes back first.
        let requests = Requests()
        let model = try loadedModel(requests, drawn)
        model.domainDraft = "beta.example"
        model.addDomain()
        let add = try XCTUnwrap(requests.security.last)
        model.retryRead()
        let during = try XCTUnwrap(requests.security.last)
        add.done(refusal)
        XCTAssertNotNil(model.errors["add"])
        let before = requests.security.count
        during.done(later)
        XCTAssertEqual(model.read?.domains.first?.state, "waiting", "What was drawn before stays")
        XCTAssertEqual(requests.security.count, before + 1, "The tab is read once more at once")
        try XCTUnwrap(requests.security.last).done(later)
        XCTAssertEqual(model.read?.domains.first?.state, "verified", "The read made after the refusal is drawn")

        // The read goes out before the add and comes back while it is out; the refusal comes back last.
        let crossing = Requests()
        let refused = try loadedModel(crossing, drawn)
        refused.retryRead()
        let early = try XCTUnwrap(crossing.security.last)
        refused.domainDraft = "beta.example"
        refused.addDomain()
        let slow = try XCTUnwrap(crossing.security.last)
        early.done(later)
        XCTAssertEqual(refused.read?.domains.first?.state, "waiting", "A read that comes back while a change is out isn't drawn")
        let waiting = crossing.security.count
        XCTAssertEqual(crossing.security.last?.method, "POST", "Nothing is read while the change is out")
        slow.done(refusal)
        XCTAssertEqual(refused.read?.domains.first?.state, "waiting", "A refusal draws nothing")
        XCTAssertEqual(crossing.security.count, waiting + 1, "The refusal being in reads the tab once more")
        let followUp = try XCTUnwrap(crossing.security.last)
        XCTAssertEqual(followUp.method, "GET")
        followUp.done(later)
        XCTAssertEqual(refused.read?.domains.first?.state, "verified", "The read made after the refusal is drawn")
    }

    /// Rule: a refusal shows at its control until the next try goes out, and a good answer leaves no error behind; a
    /// failed read keeps what is drawn under a notice until a read goes through.
    func test_anErrorDoesNotStayAfterAGoodSave() throws {
        let requests = Requests()
        let model = shownModel(requests)
        try XCTUnwrap(requests.security.last).done(nil)
        XCTAssertEqual(model.readError, TeamDialogRules.failedMessage)
        model.retryRead()
        try XCTUnwrap(requests.security.last).done(readJSON(provider: providerJSON("oidc", saved: false)))
        XCTAssertNil(model.readError)

        model.domainDraft = "acme.example"
        model.addDomain()
        try XCTUnwrap(requests.security.last).done(["code": -1, "reason": "public_domain",
                                                    "message": "acme.example is a public email provider, so it can't belong to a team."])
        XCTAssertEqual(model.errors["add"], "acme.example is a public email provider, so it can't belong to a team.")
        XCTAssertEqual(model.domainDraft, "acme.example", "The draft stays to be fixed")
        model.domainDraft = "acme.example"
        model.addDomain()
        var added = readJSON(domains: [domainJSON(7, "acme.example")], provider: providerJSON("oidc", saved: false))
        added["domain_id"] = 7
        try XCTUnwrap(requests.security.last).done(added)
        XCTAssertNil(model.errors["add"])

        model.oidc = TeamSecurityOIDCForm(issuer: "acme.example", clientId: "made-up-client-id")
        model.saveOIDC()
        try XCTUnwrap(requests.security.last).done(["code": -1, "reason": "invalid_issuer",
                                                    "message": "That isn't an issuer URL. It starts with https://, like https://acme.okta.com."])
        XCTAssertNotNil(model.errors["oidc"])
        model.oidc.issuer = "https://acme.example/oauth2"
        model.saveOIDC()
        try XCTUnwrap(requests.security.last).done(readJSON(domains: [domainJSON(7, "acme.example")], provider: providerJSON("oidc")))
        XCTAssertNil(model.errors["oidc"])
    }

    /// Rule: a read may lack the keys of later pieces, or carry keys and values this app doesn't know; it draws what
    /// it knows and nothing else.
    func test_aReadWithUnknownOrMissingKeysDrawsWhatItKnows() throws {
        var json: [String: Any] = ["code": 1, "domains": [["domain_id": 3, "domain": "acme.example", "name": "acme.example", "state": "paused",
                                                         "colour": "teal"]],
                                   "joining": ["join_on_sign_in": true], "require_sso": ["on": true], "session_length": 7,
                                   "something_new": [1, 2, 3]]
        let bare = try read(json)
        XCTAssertEqual(bare.domains.first?.state, "waiting", "A state this app doesn't know reads as waiting")
        XCTAssertNil(bare.domainsLimit)
        XCTAssertFalse(TeamSecurityRules.domainsFull(bare))
        XCTAssertTrue(bare.clientSecretsAvailable)
        XCTAssertNil(bare.provider)
        XCTAssertFalse(bare.scimOn)
        XCTAssertEqual(TeamSecurityRules.mode(bare, role: "owner").kind, .manager, "Without can_change nothing is changed")

        json["provider"] = ["protocol": "kerberos", "newsblur_details": ["entity_id": 5, "future": "x"], "saved": true,
                            "test": ["state": "pending"]]
        json["can_change"] = true
        let odd = try read(json)
        XCTAssertTrue(TeamSecurityRules.detailRows(odd.provider).isEmpty)
        XCTAssertEqual(TeamSecurityRules.testLines(odd.provider, formats: TeamSecurityFormats()).map(\.text), ["Not tried yet."])
        XCTAssertTrue(TeamSecurityRules.providerLines(odd.provider, formats: TeamSecurityFormats()).isEmpty,
                      "A protocol this app doesn't know isn't described")
        XCTAssertNil(TeamSecurityRead(json: ["code": 1]), "An answer without domains is not a read")
        XCTAssertNil(TeamSecurityRead(json: ["code": -1, "reason": "enterprise_only", "domains": []]))
    }

    /// Rule: a value the answer leaves null or out reads as nothing: no "null" in a domain's name, a date or a test's
    /// email; a domain without a name shows its domain.
    func test_aMissingDateOrNameNeverReadsNull() throws {
        var unnamed = domainJSON(1, "xn--bcher-kva.example", state: "verified")
        unnamed["name"] = NSNull()
        unnamed["verified_date"] = NSNull()
        var nameless = domainJSON(2, "x", state: "failing")
        nameless["name"] = NSNull()
        nameless["domain"] = NSNull()
        nameless["failing_since"] = "2026-12-01T10:00:00Z"
        var provider = providerJSON("saml", test: testJSON("worked", date: "2026-12-04T10:00:00Z", email: NSNull()))
        provider["issuer_host"] = NSNull()
        provider["metadata_refreshed_date"] = NSNull()
        provider["certificate_valid_until"] = "not a date"
        provider["failing"] = true
        provider["check_message"] = NSNull()
        let shown = try read(readJSON(domains: [unnamed, nameless], provider: provider))
        let formats = TeamSecurityFormats(timeZone: TimeZone(identifier: "UTC")!, now: now)

        let rows = shown.domains.map { TeamSecurityRules.domainRow($0, changes: true, formats: formats) }
        XCTAssertEqual(rows.map(\.name), ["xn--bcher-kva.example", ""])
        XCTAssertEqual(rows[0].lines.map(\.text), ["Verified"])
        XCTAssertEqual(rows[1].lines.map(\.text), ["Its DNS record wasn't found at the last check. Teammates keep signing in."])
        var words = rows.flatMap { [$0.name] + $0.lines.map(\.text) }
        words += TeamSecurityRules.providerLines(shown.provider, formats: formats).map(\.text)
        words += TeamSecurityRules.testLines(shown.provider, formats: formats).map(\.text)
        XCTAssertFalse(words.isEmpty)
        for text in words {
            XCTAssertFalse(text.lowercased().contains("null"), text)
            XCTAssertFalse(text.contains("nil"), text)
            XCTAssertFalse(text.contains("Optional"), text)
        }
        XCTAssertEqual(TeamSecurityRules.testLines(shown.provider, formats: formats).map(\.text), ["Worked on Dec 4."])
    }

    // MARK: - Domains

    /// Rule: at the limit the add row says so, as a plural in the reader's language.
    func test_theLimitSentenceIsAPlural() throws {
        let one = try read(readJSON(domains: [domainJSON(1, "acme.example")], limit: 1))
        XCTAssertTrue(TeamSecurityRules.domainsFull(one))
        XCTAssertEqual(TeamSecurityRules.limitLine(one), "A team can add up to 1 domain.")
        let twenty = try read(readJSON(limit: 20))
        XCTAssertFalse(TeamSecurityRules.domainsFull(twenty))
        XCTAssertEqual(TeamSecurityRules.limitLine(twenty), "A team can add up to 20 domains.")
    }

    /// Rule: a good add opens the new domain's DNS record; Remove asks first and sends only on yes; a record closes once
    /// its domain is verified or gone.
    func test_aGoodAddOpensItsRecord_andRemoveAsksFirst() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(domains: [domainJSON(1, "acme.example", state: "verified")]))
        model.domainDraft = "  beta.example "
        model.addDomain()
        let add = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(add.parameters, ["team_id": "1", "domain": "beta.example"])
        var added = readJSON(domains: [domainJSON(1, "acme.example", state: "verified"), domainJSON(2, "beta.example")])
        added["domain_id"] = 2
        add.done(added)
        XCTAssertEqual(model.openRecords, [2])
        XCTAssertEqual(model.domainDraft, "")

        let before = requests.sent.count
        model.askRemoveDomain(2)
        XCTAssertEqual(model.question, .removeDomain(2))
        XCTAssertEqual(requests.sent.count, before, "Remove asks before sending")
        XCTAssertEqual(TeamSecurityRules.removeDomainQuestion(try XCTUnwrap(model.read?.domain(2))),
                       "Remove beta.example? Nobody new joins through it. People already signed in with single sign-on keep signing in.")
        model.confirmQuestion()
        let remove = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(remove.parameters, ["team_id": "1", "domain_id": "2"])
        remove.done(readJSON(domains: [domainJSON(1, "acme.example", state: "verified")]))
        XCTAssertTrue(model.openRecords.isEmpty)
    }

    /// Rule: a refusal of Verify shows on that domain's row alone, and verify_too_soon keeps its Verify off until the
    /// retry date.
    func test_verifyTooSoonKeepsVerifyOffUntilItsRetryDate() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(domains: [domainJSON(1, "acme.example"), domainJSON(2, "beta.example")]))
        model.verify(1)
        let retry = now.addingTimeInterval(10)
        let formatter = ISO8601DateFormatter()
        try XCTUnwrap(requests.security.last).done(["code": -1, "reason": "verify_too_soon", "message": "Wait a few seconds before checking again.",
                                                    "retry_date": formatter.string(from: retry)])
        XCTAssertEqual(model.errors["verify:1"], "Wait a few seconds before checking again.")
        XCTAssertNil(model.errors["verify:2"], "The refusal shows on its own row")
        XCTAssertFalse(model.verifyOpen(1))
        XCTAssertTrue(model.verifyOpen(2))
        let before = requests.sent.count
        model.verify(1)
        XCTAssertEqual(requests.sent.count, before, "Verify sends nothing before the retry date")
        XCTAssertFalse(scheduled.isEmpty, "The tab draws again once the retry date passes")
        now = retry.addingTimeInterval(1)
        XCTAssertTrue(model.verifyOpen(1))
        model.verify(1)
        XCTAssertEqual(requests.security.last?.parameters, ["team_id": "1", "domain_id": "1"])
    }

    /// Rule: Copy puts exactly the string the server sent on the clipboard: the record's name and value each, and
    /// NewsBlur's details, backslashes and all.
    func test_copyCopiesExactlyWhatTheServerSent() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(domains: [domainJSON(4, "acme.example", value: "newsblur-verification=made-up-token")],
                                                       provider: providerJSON("saml")))
        model.copy(.recordName(4))
        model.copy(.recordValue(4))
        model.copy(.detail("acs_url_pattern"))
        model.copy(.detail("entity_id"))
        XCTAssertEqual(copied, ["_newsblur.acme.example", "newsblur-verification=made-up-token", Self.pattern,
                                "https://newsblur.example/sso/saml/made0up0public00/metadata"])
        model.copy(.recordName(99))
        XCTAssertEqual(copied.count, 4, "A value the read lacks copies nothing")
    }

    // MARK: - The identity provider

    /// Rule: the protocol already chosen sends nothing, and the other is off while a provider is saved.
    func test_choosingAProtocolSendsOnlyARealChange() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("oidc", saved: false)))
        let before = requests.sent.count
        model.choose("oidc")
        XCTAssertEqual(requests.sent.count, before, "Choosing the protocol already chosen sends nothing")
        model.choose("saml")
        XCTAssertEqual(requests.security.last?.parameters, ["team_id": "1", "protocol": "saml"])
        XCTAssertFalse(TeamSecurityRules.protocolChoosable(try read(readJSON(provider: providerJSON("oidc"))).provider, "saml"),
                       "The other protocol is off while a provider is saved")
        XCTAssertTrue(TeamSecurityRules.protocolChoosable(nil, "saml"))
    }

    /// Rule: Save takes the secret out of its field as it goes out, so the field is empty while the save is out and
    /// after any answer, and Cancel and leaving the tab empty it too.
    func test_theSecretFieldIsEmptiedAsTheSaveGoesOut() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("oidc", saved: false)))
        let field = UITextField()
        model.secret.field = field
        model.oidc = TeamSecurityOIDCForm(issuer: "https://acme.example/oauth2", clientId: "made-up-client-id")
        field.text = "made-up-typed-secret"
        model.saveOIDC()
        let save = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(save.parameters["client_secret"], "made-up-typed-secret")
        XCTAssertEqual(field.text, "", "The field is empty while the save is out")
        save.done(["code": -1, "reason": "unreachable", "message": "We couldn't reach that address."])
        XCTAssertEqual(field.text, "")

        field.text = "made-up-typed-secret"
        model.cancelChange()
        XCTAssertEqual(field.text, "", "Cancel empties it")
        field.text = "made-up-typed-secret"
        model.tabLeft()
        XCTAssertEqual(field.text, "", "Leaving the tab empties it")
        field.text = "made-up-typed-secret"
        TeamSecretField.dismantleUIView(field, coordinator: ())
        XCTAssertEqual(field.text, "", "A field that leaves the screen is emptied")
    }

    /// Rule: the typed secret is held by its field alone: nothing a redraw reads (the model), nothing a restored
    /// screen reads (the user defaults) and no answer keeps it.
    func test_theSecretIsKeptNowhereElse() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("oidc", saved: false)))
        let field = UITextField()
        model.secret.field = field
        model.oidc = TeamSecurityOIDCForm(issuer: "https://acme.example/oauth2", clientId: "made-up-client-id")
        let secret = "made-up-typed-secret-\(UUID().uuidString)"
        field.text = secret
        XCTAssertFalse(strings(in: model).contains { $0.contains(secret) }, "Typing keeps it in the field alone")
        model.saveOIDC()
        XCTAssertFalse(strings(in: model).contains { $0.contains(secret) }, "Nothing in the model holds it while the save is out")
        try XCTUnwrap(requests.security.last).done(readJSON(provider: providerJSON("oidc")))
        XCTAssertFalse(strings(in: model).contains { $0.contains(secret) }, "Nor after the answer")
        XCTAssertFalse(String(describing: UserDefaults.standard.dictionaryRepresentation()).contains(secret))
    }

    /// Every string reachable from a value's stored properties, except the requests it sends (where a save goes out)
    /// and views.
    private func strings(in value: Any, depth: Int = 0) -> [String] {
        if depth > 8 || value is UIView || value is TeamRequesting { return [] }
        if let text = value as? String { return [text] }
        if let data = value as? Data { return [String(decoding: data, as: UTF8.self)] }
        return Mirror(reflecting: value).children.flatMap { child -> [String] in
            child.label == "requests" ? [] : strings(in: child.value, depth: depth + 1)
        }
    }

    /// Rule: a blank secret is never sent, so the saved one stays; a typed one goes as typed.
    func test_aBlankSecretIsNeverSent() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("oidc")))
        let field = UITextField()
        model.secret.field = field
        model.startChange()
        field.text = "   "
        model.saveOIDC()
        let save = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(save.path, "/team/sso/oidc")
        XCTAssertNil(save.parameters["client_secret"], "A blank secret keeps the one saved")
        XCTAssertEqual(save.parameters["issuer"], "https://acme.example/oauth2")
        XCTAssertEqual(save.parameters["client_id"], "made-up-client-id")
    }

    /// Rule: a SAML save sends the fields of the way chosen alone, never another way's typed earlier; an attribute
    /// without a name is refused in the app.
    func test_aSAMLSaveSendsOnlyTheWayChosen() {
        var form = TeamSecuritySAMLForm()
        form.url = " https://idp.acme.example/metadata "
        form.xml = "<EntityDescriptor/>"
        form.entityId = "https://idp.acme.example/made-up"
        form.signInURL = "https://idp.acme.example/sso"
        form.certificate = "MADE-UP-CERTIFICATE"
        let file = TeamSecurityMetadataFile(name: "metadata.xml", data: Data("<EntityDescriptor/>".utf8))

        form.way = "url"
        XCTAssertEqual(TeamSecurityRules.samlSave(form), .send(["metadata_url": "https://idp.acme.example/metadata", "subject_source": "nameid"],
                                                               file: nil))
        form.way = "hand"
        XCTAssertEqual(TeamSecurityRules.samlSave(form), .send(["entity_id": "https://idp.acme.example/made-up",
                                                                "sign_in_url": "https://idp.acme.example/sso",
                                                                "certificate": "MADE-UP-CERTIFICATE", "subject_source": "nameid"], file: nil))
        form.way = "file"
        XCTAssertEqual(TeamSecurityRules.samlSave(form), .send(["metadata_xml": "<EntityDescriptor/>", "subject_source": "nameid"], file: nil))
        form.file = file
        XCTAssertEqual(TeamSecurityRules.samlSave(form),
                       .send(["subject_source": "nameid"],
                             file: TeamUploadFile(name: "metadata_file", filename: "metadata.xml", mimeType: "application/xml", data: file.data)))

        form.subject = "attribute"
        form.attribute = "  "
        XCTAssertEqual(TeamSecurityRules.samlSave(form), .refused("Type the name of the attribute that says who each person is."))
        form.attribute = "made_up_id"
        XCTAssertEqual(TeamSecurityRules.samlSave(form),
                       .send(["subject_source": "attribute:made_up_id"],
                             file: TeamUploadFile(name: "metadata_file", filename: "metadata.xml", mimeType: "application/xml", data: file.data)))
    }

    /// Rule: a metadata file over 1 MB is refused in the app with the server's sentence and never sent; one of 1 MB
    /// goes as an upload.
    func test_aMetadataFileOverOneMegabyteIsNeverSent() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("team-security-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let large = folder.appendingPathComponent("large.xml")
        let exact = folder.appendingPathComponent("exact.xml")
        try Data(repeating: 0x20, count: TeamSecurityRules.maxMetadataBytes + 1).write(to: large)
        try Data(repeating: 0x20, count: TeamSecurityRules.maxMetadataBytes).write(to: exact)

        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("saml", saved: false)))
        model.saml.way = "file"
        model.chooseFile(large)
        XCTAssertNil(model.saml.file)
        XCTAssertEqual(model.errors["saml"], "That metadata is larger than 1 MB.")
        let before = requests.sent.count
        model.saveSAML()
        XCTAssertTrue(requests.sent[before...].allSatisfy { $0.file == nil }, "No file goes out")
        requests.sent.last?.done(["code": -1, "reason": "saml_details_missing",
                                  "message": "Give your provider's metadata URL, its metadata file, or its entity ID, sign in URL and signing certificate."])

        model.chooseFile(exact)
        XCTAssertNil(model.errors["saml"])
        model.saveSAML()
        let upload = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(upload.path, "/team/sso/saml")
        XCTAssertEqual(upload.file?.name, "metadata_file")
        XCTAssertEqual(upload.file?.data.count, TeamSecurityRules.maxMetadataBytes)
        XCTAssertNil(upload.parameters["metadata_url"])
    }

    // MARK: - The test sign in

    /// Rule: "Try it" opens the test sign in; when its sheet closes the tab reads again, and while the tab shows it
    /// reads every 5 seconds until a read carries a newer test, whose result the row then shows.
    func test_aTestsResultRefreshesTheRow() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("saml")))
        XCTAssertEqual(TeamSecurityRules.testLines(model.read?.provider, formats: model.formats).map(\.text), ["Not tried yet."])
        model.tryTest()
        XCTAssertEqual(browser.opened.map(\.absoluteString), [Self.testURL])
        XCTAssertEqual(scheduled.map(\.delay), [5])

        runScheduled()
        let tick = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(tick.method, "GET", "The tab reads again after 5 seconds")
        tick.done(readJSON(provider: providerJSON("saml")))
        XCTAssertEqual(scheduled.map(\.delay), [5], "A read without a newer test keeps waiting")

        let reads = requests.security.count
        browser.closedByOwner()
        XCTAssertEqual(requests.security.count, reads + 1, "The sheet closing reads the tab again")
        let worked = testJSON("worked", date: "2026-12-10T10:00:00Z", email: "maya@acme.example")
        try XCTUnwrap(requests.security.last).done(readJSON(provider: providerJSON("saml", test: worked)))
        let formats = TeamSecurityFormats(timeZone: TimeZone(identifier: "UTC")!, now: now)
        XCTAssertEqual(TeamSecurityRules.testLines(model.read?.provider, formats: formats).map(\.text),
                       ["Worked on Dec 10 for maya@acme.example."])
        XCTAssertNil(model.watch, "A newer test ends the watch")
        runScheduled()
        XCTAssertEqual(requests.security.count, reads + 1, "A read scheduled before it does nothing")
    }

    /// Rule: the reads every 5 seconds stop when the tab is left, start again when it comes back within the 10
    /// minutes, stop after 10 minutes, and stop when the dialog closes.
    func test_theTestReadsStopWhenTheTabOrDialogIsLeftOrAfterTenMinutes() throws {
        let requests = Requests()
        let model = try loadedModel(requests, readJSON(provider: providerJSON("oidc")))
        model.tryTest()
        XCTAssertEqual(scheduled.count, 1)
        model.tabLeft()
        let reads = requests.security.count
        runScheduled()
        XCTAssertEqual(requests.security.count, reads, "No read after the tab is left")

        model.show(teamId: 1, role: "owner")
        try XCTUnwrap(requests.security.last).done(readJSON(provider: providerJSON("oidc")))
        XCTAssertEqual(scheduled.map(\.delay), [5], "Coming back within 10 minutes picks the watch up")
        now = now.addingTimeInterval(TeamSecurityRules.testWatchSeconds + 1)
        runScheduled()
        try XCTUnwrap(requests.security.last).done(readJSON(provider: providerJSON("oidc")))
        XCTAssertNil(model.watch, "After 10 minutes the tab stops waiting")
        XCTAssertTrue(scheduled.isEmpty)

        // Test_TeamSecurity: the dialog closes while a read is scheduled.
        let dialogRequests = Requests()
        weak var closed: TeamDialogModel?
        do {
            let open = dialog("owner", requests: dialogRequests)
            let browser = self.browser
            open.security.makeBrowser = { browser }
            open.security.schedule = { [unowned self] delay, work in self.scheduled.append((delay, work)) }
            open.security.clock = { [unowned self] in self.now }
            open.select(.security)
            try XCTUnwrap(dialogRequests.security.last).done(readJSON(provider: providerJSON("oidc")))
            open.security.tryTest()
            closed = open
        }
        XCTAssertNil(closed, "Closing the dialog lets go of its model")
        let dialogReads = dialogRequests.security.count
        runScheduled()
        browser.closedByOwner()
        XCTAssertEqual(dialogRequests.security.count, dialogReads, "Nothing is read after the dialog closed")
    }

    // MARK: - The setup help

    /// Rule: each provider's help names, for each of its fields, a value of NewsBlur's SAML details, so every field
    /// it lists has a value to paste and Copy.
    func test_everyHelpFieldHasADetailToPaste() throws {
        let saml = try read(readJSON(provider: providerJSON("saml")))
        for name in TeamSecurityRules.helpProviders {
            let sheet = try XCTUnwrap(TeamSecurityRules.helpSheet(name), name)
            XCTAssertFalse(sheet.fields.isEmpty, name)
            for field in sheet.fields {
                XCTAssertNotNil(TeamSecurityRules.copyValue(saml, .detail(field.key)), "\(name): \(field.field)")
            }
            XCTAssertFalse(sheet.whereLines.isEmpty || sheet.metadata.isEmpty, name)
        }
        XCTAssertNil(TeamSecurityRules.helpSheet("kerberos"))
    }
}
