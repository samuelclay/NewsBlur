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

    /// Every string reachable from a value's stored properties, except the requests it sends (where a save goes out),
    /// views, and the properties named in skipping.
    private func strings(in value: Any, depth: Int = 0, skipping: Set<String> = ["requests"]) -> [String] {
        if depth > 8 || value is UIView || value is TeamRequesting { return [] }
        if let text = value as? String { return [text] }
        if let data = value as? Data { return [String(decoding: data, as: UTF8.self)] }
        return Mirror(reflecting: value).children.flatMap { child -> [String] in
            skipping.contains(child.label ?? "") ? [] : strings(in: child.value, depth: depth + 1, skipping: skipping)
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

    // MARK: - The second half: Joining, Require single sign-on, Sessions, Provisioning (TeamSecurityPolicy.swift)

    private nonisolated static let joiningMessage = "Each one who reads a story in a month adds $9 to that month, for the part of the month they were on the team. Your team's maximum size is 10, so a month costs at most $160."
    private nonisolated static let joiningQuestion = "Let people join at first sign in? Each new teammate who reads adds $9 a month. A month costs at most $160 at your maximum size of 10."
    private nonisolated static let requireQuestion = "Require single sign-on for 12 teammates? From now on they sign in only through your provider."
    private nonisolated static let requireOffQuestion = "Stop requiring single sign-on? Teammates can sign in with their passwords again."
    private nonisolated static let baseURL = "https://newsblur.example/scim/v2"
    private nonisolated static let token = "made-up-scim-token-103"

    /// joining as the server sends it: amounts and the question for the owner alone.
    private nonisolated static func joiningJSON(on: Bool = false, owner: Bool = true) -> [String: Any] {
        ["join_on_sign_in": on, "seat_limit": 10, "comped": false, "currency": "usd",
         "teammate_cents": owner ? 900 as Any : NSNull(), "most_a_month_cents": owner ? 16000 as Any : NSNull(),
         "message": owner ? joiningMessage as Any : NSNull(), "confirm_message": owner ? joiningQuestion as Any : NSNull()]
    }

    private nonisolated static func requireJSON(on: Bool = false, canTurnOn: Bool = true, reasons: [[String: Any]] = [], covered: Any = 12,
                                                unlinked: Any = 4, by: Any = ["user_id": 23, "username": "maya"],
                                                needsTest: Bool = false, owner: Bool = true) -> [String: Any] {
        guard owner else {
            return ["on": on, "since": NSNull(), "by": NSNull(), "covered": NSNull(), "unlinked": NSNull(), "can_turn_on": false,
                    "reasons": NSNull(), "needs_test": false, "needs_test_message": NSNull(), "confirm_message": NSNull(),
                    "off_confirm_message": NSNull()]
        }
        return ["on": on, "since": on ? "2026-12-08T15:00:00Z" as Any : NSNull(), "by": on ? by : NSNull(), "covered": covered,
                "unlinked": unlinked, "can_turn_on": !on && canTurnOn, "reasons": reasons, "needs_test": needsTest,
                "needs_test_message": needsTest ? "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. Try signing in to check it." as Any : NSNull(),
                "confirm_message": requireQuestion, "off_confirm_message": requireOffQuestion]
    }

    private nonisolated static func sessionJSON(days: Any = NSNull(), refusal: Any = NSNull(), owner: Bool = true) -> [String: Any] {
        guard owner else {
            return ["days": days, "min_days": NSNull(), "max_days": NSNull(), "can_change": false, "hint": NSNull(), "refusal": NSNull()]
        }
        return ["days": days, "min_days": 1, "max_days": 365, "can_change": refusal is NSNull,
                "hint": "Teammates sign in again after this long, on the web and in the apps. This includes you.", "refusal": refusal]
    }

    private nonisolated static func scimJSON(on: Bool = false, used: Any = NSNull(), people: Int = 0, signedIn: Int = 0,
                                             refusal: Any = NSNull()) -> [String: Any] {
        ["on": on, "token_hint": on ? "0103" as Any : NSNull(), "token_date": on ? "2026-12-05T10:00:00Z" as Any : NSNull(),
         "token_by": on ? ["user_id": 23, "username": "maya"] as Any : NSNull(), "last_request_date": used, "base_url": baseURL,
         "people": people, "signed_in": signedIn, "can_change": refusal is NSNull, "refusal": refusal]
    }

    /// GET /team/sso with the second half's keys, as the owner of an active Enterprise team reads it unless told otherwise.
    private func policyJSON(joining: Any = Test_TeamSecurity.joiningJSON(), require: Any = Test_TeamSecurity.requireJSON(),
                            session: Any = Test_TeamSecurity.sessionJSON(), scim: Any = Test_TeamSecurity.scimJSON(),
                            refusal: String? = nil, canChange: Bool = true) -> [String: Any] {
        var json = readJSON(refusal: refusal, canChange: canChange, domains: [domainJSON(1, "acme.example", state: "verified")],
                            provider: providerJSON("saml"), scim: scim)
        json["joining"] = joining
        json["require_sso"] = require
        json["session_length"] = session
        return json
    }

    private var utc: TeamSecurityFormats { TeamSecurityFormats(timeZone: TimeZone(identifier: "UTC")!, now: now) }

    /// Rule: a manager reads whether people join, the team's maximum size, whether single sign-on is required and the
    /// session length, with no control that changes anything, no amount and nothing about SCIM, even when an answer
    /// carries the owner's values.
    func test_aManagerReadsTheSecondHalfWithNoControlNoAmountAndNoSCIM() throws {
        let requests = Requests()
        let managerRead = policyJSON(joining: Self.joiningJSON(on: true, owner: false), require: Self.requireJSON(on: true, owner: false),
                                     session: Self.sessionJSON(days: 30, owner: false), scim: NSNull())
        let model = try loadedModel(requests, managerRead, role: "manager")
        let drawn = try XCTUnwrap(model.read)
        XCTAssertFalse(model.mode.controls)
        let joining = TeamSecurityRules.joiningView(try XCTUnwrap(drawn.joining), owner: false, pending: nil, teamName: "Harbor Dispatch")
        XCTAssertEqual(joining.lines.map(\.text), ["Your team's maximum size is 10."])
        XCTAssertFalse(joining.changeSize)
        let require = TeamSecurityRules.requireView(try XCTUnwrap(drawn.requireSSO), owner: false, pending: nil, formats: utc)
        XCTAssertTrue(require.on)
        XCTAssertTrue(require.lines.isEmpty && require.reasons.isEmpty, "A manager reads only whether it is on")
        XCTAssertEqual(TeamSecurityRules.sessionLine(drawn.sessions?.days).text, "Teammates are signed out after 30 days.")
        XCTAssertFalse(TeamSecurityRules.scimShown(drawn, role: "manager"))

        // Test_TeamSecurity: an answer shaped for the owner, read by a manager, still shows no amount, no SCIM and no count.
        let ownerShaped = try read(policyJSON(joining: Self.joiningJSON(on: true), require: Self.requireJSON(on: true),
                                              scim: Self.scimJSON(on: true, people: 14, signedIn: 9)))
        let asManager = TeamSecurityRules.joiningView(try XCTUnwrap(ownerShaped.joining), owner: false, pending: nil, teamName: "Harbor Dispatch")
        XCTAssertFalse(asManager.lines.contains { $0.text.contains("$") }, "No amount")
        XCTAssertFalse(asManager.changeSize)
        XCTAssertTrue(TeamSecurityRules.requireView(try XCTUnwrap(ownerShaped.requireSSO), owner: false, pending: nil, formats: utc).lines.isEmpty)
        XCTAssertFalse(TeamSecurityRules.scimShown(ownerShaped, role: "manager"))

        let before = requests.sent.count
        model.switchJoining(false)
        model.switchRequire(false)
        model.confirmRequire()
        model.daysDraft = "7"
        model.saveDays()
        model.makeToken()
        model.askScimOff()
        XCTAssertEqual(requests.sent.count, before, "Nothing a manager presses sends anything")
        XCTAssertNil(model.asking)
    }

    /// Rule: turning joining on asks first, in the server's own words, and sends only once answered; turning it off asks
    /// nothing. The owner reads the server's sentence about cost exactly as sent.
    func test_joiningAsksBeforeTurningOn_andTurnsOffAtOnce() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON())
        let joining = try XCTUnwrap(model.read?.joining)
        let view = TeamSecurityRules.joiningView(joining, owner: true, pending: nil, teamName: "Harbor Dispatch")
        XCTAssertEqual(view.lines.map(\.text), [Self.joiningMessage], "The amounts are the server's, shown as sent")
        XCTAssertTrue(view.changeSize)
        XCTAssertEqual(view.hint, "Only people you invite, or people your directory adds, join when they sign in.")
        XCTAssertEqual(joining.confirmMessage, Self.joiningQuestion)

        let before = requests.sent.count
        model.switchJoining(true)
        XCTAssertEqual(model.asking, .joiningOn)
        XCTAssertEqual(requests.sent.count, before, "Nothing is sent before the question is answered")
        model.confirmJoining()
        let on = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(on.path, "/team/sso/joining")
        XCTAssertEqual(on.parameters, ["team_id": "1", "join_on_sign_in": "true"])
        on.done(policyJSON(joining: Self.joiningJSON(on: true)))
        XCTAssertNil(model.asking)
        XCTAssertEqual(TeamSecurityRules.joiningView(try XCTUnwrap(model.read?.joining), owner: true, pending: nil, teamName: "Harbor Dispatch").hint,
                       "Anyone your provider signs in with an address on a verified domain joins Harbor Dispatch.")

        model.switchJoining(false)
        XCTAssertNil(model.asking, "Turning it off asks nothing")
        XCTAssertEqual(requests.security.last?.parameters, ["team_id": "1", "join_on_sign_in": "false"])
    }

    /// Rule: a refused change puts the switch back to what is saved and says why on its own row, while the switch shows
    /// the choice as long as it is out.
    func test_aRefusedJoiningPutsTheSwitchBack() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON())
        model.switchJoining(true)
        model.confirmJoining()
        let joining = try XCTUnwrap(model.read?.joining)
        XCTAssertTrue(TeamSecurityRules.joiningView(joining, owner: true, pending: model.pendingJoining, teamName: "Harbor Dispatch").on,
                      "The switch shows the choice while it is out")
        try XCTUnwrap(requests.security.last).done(["code": -1, "reason": "no_connection", "message": "Choose your provider before changing who joins."])
        XCTAssertFalse(TeamSecurityRules.joiningView(joining, owner: true, pending: model.pendingJoining, teamName: "Harbor Dispatch").on,
                       "A refusal puts the switch back")
        XCTAssertEqual(model.errors["sso_joining"], "Choose your provider before changing who joins.")
        XCTAssertEqual(model.errors.keys.sorted(), ["sso_joining"], "The refusal shows on the Joining row alone")
    }

    /// Rule: while the server says Require single sign-on can't turn on, it can't, and its reasons are the things to do
    /// first, in the order sent.
    func test_requireCantBeTurnedOnWhileTheServerSaysNotYet() throws {
        let reasons: [[String: Any]] = [["reason": "no_verified_domain", "message": "Verify a domain first."],
                                        ["reason": "provider_not_saved", "message": "Save your provider's settings first."],
                                        ["reason": "not_tested", "message": "Try signing in first. A test that worked in the last 30 days is needed."]]
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(require: Self.requireJSON(canTurnOn: false, reasons: reasons)))
        let view = TeamSecurityRules.requireView(try XCTUnwrap(model.read?.requireSSO), owner: true, pending: nil, formats: utc)
        XCTAssertFalse(view.canTurnOn)
        XCTAssertEqual(view.reasons.map(\.text), ["Verify a domain first.", "Save your provider's settings first.",
                                                  "Try signing in first. A test that worked in the last 30 days is needed."])
        let before = requests.sent.count
        model.switchRequire(true)
        XCTAssertNil(model.asking, "On can't be pressed")
        model.confirmRequire()
        XCTAssertEqual(requests.sent.count, before)
    }

    /// Rule: Require single sign-on asks before turning on and before turning off, each in the server's own words, and
    /// sends only once answered; once on, the owner reads since when, by whom and whom it covers.
    func test_requireAsksBeforeTurningOnAndOff() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON())
        let before = requests.sent.count
        model.switchRequire(true)
        XCTAssertEqual(model.asking, .requireOn)
        XCTAssertEqual(requests.sent.count, before)
        model.confirmRequire()
        let on = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(on.parameters, ["team_id": "1", "on": "true"])
        on.done(policyJSON(require: Self.requireJSON(on: true)))
        XCTAssertNil(model.asking)
        let view = TeamSecurityRules.requireView(try XCTUnwrap(model.read?.requireSSO), owner: true, pending: nil, formats: utc)
        XCTAssertEqual(view.lines.map(\.text), ["On since Dec 8, turned on by maya.", "It covers 12 teammates.",
                                                "4 of them haven't signed in through this provider yet."])

        let sent = requests.sent.count
        model.switchRequire(false)
        XCTAssertEqual(model.asking, .requireOff)
        XCTAssertEqual(model.read?.requireSSO?.offConfirmMessage, Self.requireOffQuestion)
        XCTAssertEqual(requests.sent.count, sent, "Turning it off asks first too")
        model.confirmRequire()
        XCTAssertEqual(requests.security.last?.parameters, ["team_id": "1", "on": "false"])
    }

    /// Rule: every count is the reader's language's plural, so one reads "1 teammate", "1 person" and "1 day", and the
    /// days field's words follow the number typed in it.
    func test_aCountOfOneReadsAsOne() throws {
        let single = try read(policyJSON(require: Self.requireJSON(on: true, covered: 1, unlinked: 1, by: NSNull(), needsTest: true),
                                         session: Self.sessionJSON(days: 1), scim: Self.scimJSON(on: true, people: 1)))
        let require = TeamSecurityRules.requireView(try XCTUnwrap(single.requireSSO), owner: true, pending: nil, formats: utc)
        XCTAssertEqual(require.lines.map(\.text), ["On since Dec 8.", "It covers 1 teammate.", "1 of them hasn't signed in through this provider yet.",
                                                   "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. Try signing in to check it."])
        XCTAssertEqual(require.lines.last?.tone, .wait)
        XCTAssertEqual(TeamSecurityRules.sessionLine(single.sessions?.days).text, "Teammates are signed out after 1 day.")
        XCTAssertEqual(TeamSecurityRules.scimPeople(try XCTUnwrap(single.scim))?.text, "1 person from your directory, 0 signed in.")
        XCTAssertEqual(TeamSecurityRules.scimPeople(try XCTUnwrap(read(policyJSON(scim: Self.scimJSON(on: true, people: 14, signedIn: 9))).scim))?.text,
                       "14 people from your directory, 9 signed in.")
        XCTAssertNil(TeamSecurityRules.scimPeople(try XCTUnwrap(read(policyJSON()).scim)), "Nothing while the directory sent nobody")
        XCTAssertEqual(TeamSecurityRules.daysWords("1").after, " day")
        XCTAssertEqual(TeamSecurityRules.daysWords("30").after, " days")
        XCTAssertEqual(TeamSecurityRules.daysWords("").after, " days")
        XCTAssertEqual(TeamSecurityRules.daysWords("30").before, "")
    }

    /// Rule: a session length outside the server's range, or not a whole number, is refused here in the server's own
    /// words and never sent; digits typed on an Arabic keyboard are the digits they are.
    func test_aSessionLengthOutsideTheRangeIsNeverSent() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(session: Self.sessionJSON(days: 30)))
        XCTAssertEqual(model.daysShown, "30")
        let before = requests.sent.count
        for typed in ["400", "0", "1.5", "-3", "thirty", "366"] {
            model.daysDraft = typed
            model.saveDays()
            XCTAssertEqual(model.errors["sso_days"], "Type a whole number of days from 1 to 365, or leave it empty for no limit.", typed)
        }
        XCTAssertEqual(requests.sent.count, before, "Nothing outside the range is sent")
        model.daysDraft = " ٤٥ "
        model.saveDays()
        XCTAssertEqual(requests.security.last?.parameters, ["team_id": "1", "days": "45"])
    }

    /// Rule: no limit is sent as an empty days, never left out, since the server refuses a missing one; the request
    /// really carries it.
    func test_noLimitIsSentAsAnEmptyDays() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(session: Self.sessionJSON(days: 30)))
        model.daysDraft = ""
        model.saveDays()
        let save = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(save.path, "/team/sso/session_days")
        XCTAssertEqual(save.parameters["days"], "", "No limit is an empty days")
        var error: NSError?
        let request = AFHTTPRequestSerializer().request(withMethod: "POST", urlString: "https://localhost/team/sso/session_days",
                                                        parameters: save.parameters, error: &error)
        XCTAssertNil(error)
        let fields = String(decoding: try XCTUnwrap(request.httpBody), as: UTF8.self).split(separator: "&").map(String.init)
        XCTAssertTrue(fields.contains("days="), "The body carries days, empty: \(fields)")
        save.done(policyJSON(session: Self.sessionJSON()))
        XCTAssertNil(model.daysDraft)
        XCTAssertEqual(model.daysShown, "")
    }

    /// Rule: before a protocol is chosen the session length can't be typed or sent and the server's reason shows; a
    /// length the server refuses keeps what was typed.
    func test_theServersSessionRefusalTurnsTheFieldOff_andARefusedSaveKeepsWhatWasTyped() throws {
        let refusal: [String: Any] = ["reason": "no_connection", "message": "Choose your provider before setting how long teammates stay signed in."]
        let requests = Requests()
        // Test_TeamSecurity: the refusal alone turns the field off, whatever can_change says.
        var refused = Self.sessionJSON(refusal: refusal)
        refused["can_change"] = true
        let model = try loadedModel(requests, policyJSON(session: refused))
        let sessions = try XCTUnwrap(model.read?.sessions)
        XCTAssertEqual(sessions.refusal, "Choose your provider before setting how long teammates stay signed in.")
        XCTAssertFalse(TeamSecurityRules.daysOpen(sessions, mode: model.mode, busy: false))
        let before = requests.sent.count
        model.daysDraft = "7"
        model.saveDays()
        XCTAssertEqual(requests.sent.count, before)

        let able = try loadedModel(requests, policyJSON())
        able.daysDraft = "45"
        able.saveDays()
        try XCTUnwrap(requests.security.last).done(["code": -1, "reason": "invalid_session_days",
                                                    "message": "Type a whole number of days from 1 to 365, or leave it empty for no limit."])
        XCTAssertEqual(able.daysDraft, "45", "A refusal keeps what was typed")
        XCTAssertNotNil(able.errors["sso_days"])
    }

    /// Rule: "Make a token" makes the first one at once; "Make a new token" and "Turn off" each ask first and send
    /// only once answered; no token is made before the provider is saved.
    func test_makeANewTokenAndTurnOffAskFirst() throws {
        let requests = Requests()
        let off = try loadedModel(requests, policyJSON())
        off.makeToken()
        XCTAssertNil(off.asking)
        XCTAssertEqual(requests.security.last?.path, "/team/sso/scim_token", "The first token is made at once")

        let on = try loadedModel(requests, policyJSON(scim: Self.scimJSON(on: true)))
        let before = requests.sent.count
        on.makeToken()
        XCTAssertEqual(on.asking, .scimNew)
        on.askScimOff()
        XCTAssertEqual(on.asking, .scimOff)
        XCTAssertEqual(requests.sent.count, before, "Nothing is sent before a question is answered")
        on.confirmScimOff()
        XCTAssertEqual(requests.security.last?.path, "/team/sso/scim_off")
        try XCTUnwrap(requests.security.last).done(policyJSON())
        XCTAssertNil(on.asking)

        let unsaved = try loadedModel(requests, policyJSON(scim: Self.scimJSON(refusal: ["reason": "provider_not_saved",
                                                                                             "message": "Save your provider's settings first."])))
        let sent = requests.sent.count
        unsaved.makeToken()
        XCTAssertEqual(requests.sent.count, sent, "No token before the provider is saved")
    }

    /// The owner's model, its read drawn, and a token's answer in: the token's sheet is open.
    private func tokenModel(_ requests: Requests, token: String = Test_TeamSecurity.token) throws -> TeamSecurityModel {
        let model = try loadedModel(requests, policyJSON())
        model.makeToken()
        var answer = policyJSON(scim: Self.scimJSON(on: true))
        answer["scim_token"] = token
        try XCTUnwrap(requests.security.last).done(answer)
        XCTAssertTrue(model.tokenShown)
        XCTAssertEqual(model.tokenHolder.value, token)
        return model
    }

    /// Rule: a new token's answer draws the token in its sheet alone: not in the read the tab keeps, any other state a
    /// redraw reads, an error, the status pill or a user default; Copy copies it exactly.
    func test_aTokensAnswerDrawsTheTokenInItsSheetAlone() throws {
        let requests = Requests()
        let token = "made-up-scim-token-\(UUID().uuidString.prefix(8))"
        let model = try tokenModel(requests, token: token)
        XCTAssertFalse(strings(in: try XCTUnwrap(model.read)).contains { $0.contains(token) }, "The read holds no token")
        XCTAssertFalse(strings(in: model, skipping: ["requests", "tokenHolder"]).contains { $0.contains(token) },
                       "Nothing but the token's holder keeps it")
        XCTAssertFalse(String(describing: UserDefaults.standard.dictionaryRepresentation()).contains(token))
        model.copyToken()
        model.copy(.scimBaseURL)
        XCTAssertEqual(copied, [token, Self.baseURL], "Copy copies exactly")
        model.closeToken()
        XCTAssertFalse(strings(in: model).contains { $0.contains(token) }, "Nothing keeps it once its sheet closes")
    }

    /// Rule: the token goes with each event that closes its sheet, one by one, and stays through reads and answers
    /// that leave SCIM on and the owner able to change things.
    func test_theTokenGoesWithEachEventThatClosesItsSheet() throws {
        let requests = Requests()
        let done = try tokenModel(requests)
        done.closeToken()
        XCTAssertNil(done.tokenHolder.value, "Done")
        XCTAssertFalse(done.tokenShown)

        let swiped = TeamSecurityTokenLabel()
        swiped.text = Self.token
        TeamSecurityTokenText.dismantleUIView(swiped, coordinator: ())
        XCTAssertEqual(swiped.text, "", "The sheet's label empties itself as the sheet goes")

        let left = try tokenModel(requests)
        left.tabLeft()
        XCTAssertNil(left.tokenHolder.value, "Leaving the tab")

        let replaced = try tokenModel(requests)
        replaced.makeToken()
        replaced.confirmNewToken()
        var newer = policyJSON(scim: Self.scimJSON(on: true))
        newer["scim_token"] = "made-up-scim-token-104"
        try XCTUnwrap(requests.security.last).done(newer)
        XCTAssertEqual(replaced.tokenHolder.value, "made-up-scim-token-104", "A new token takes the old one's place")

        let kept = try tokenModel(requests)
        kept.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON(on: true, used: "2026-12-09T10:00:00Z")))
        kept.daysDraft = "7"
        kept.saveDays()
        try XCTUnwrap(requests.security.last).done(policyJSON(session: Self.sessionJSON(days: 7), scim: Self.scimJSON(on: true)))
        XCTAssertEqual(kept.tokenHolder.value, Self.token, "A read or answer with SCIM on leaves it")

        let scimOff = try tokenModel(requests)
        scimOff.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON()))
        XCTAssertNil(scimOff.tokenHolder.value, "A kept read that says SCIM is off")

        let noScim = try tokenModel(requests)
        noScim.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: NSNull()))
        XCTAssertNil(noScim.tokenHolder.value, "A kept read with no scim")

        let ended = try tokenModel(requests)
        ended.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON(on: true),
                                                              refusal: "This team's plan has ended, so its single sign-on can't be changed right now.",
                                                              canChange: false))
        XCTAssertNil(ended.tokenHolder.value, "A kept read that leaves the reader unable to change things")
        XCTAssertFalse(ended.tokenShown)

        let away = try loadedModel(requests, policyJSON())
        away.makeToken()
        let out = try XCTUnwrap(requests.security.last)
        away.tabLeft()
        var late = policyJSON(scim: Self.scimJSON(on: true))
        late["scim_token"] = Self.token
        out.done(late)
        XCTAssertNil(away.tokenHolder.value, "A token that comes after the tab was left is never held")
        XCTAssertFalse(away.tokenShown)

        let dialogRequests = Requests()
        weak var holder: TeamSecurityTokenHolder?
        do {
            let open = dialog("owner", requests: dialogRequests)
            open.select(.security)
            try XCTUnwrap(dialogRequests.security.last).done(policyJSON())
            open.security.makeToken()
            var answer = policyJSON(scim: Self.scimJSON(on: true))
            answer["scim_token"] = Self.token
            try XCTUnwrap(dialogRequests.security.last).done(answer)
            XCTAssertEqual(open.security.tokenHolder.value, Self.token)
            holder = open.security.tokenHolder
        }
        XCTAssertNil(holder, "Closing the dialog lets go of the token with its model")
    }

    // MARK: A new token made and not shown
    //
    // The ways it can fail, listed before its code (the web's node/tests/team_security.test.js has the same list): the
    // notice shows when the token was shown; it is missing when the token's answer came after the tab was left, or once
    // the reader could no longer change things; the dropped token is held anywhere once the notice is set; the notice
    // stays after a new token is shown, SCIM is turned off, or a kept read says SCIM is off or ends the owner's changes;
    // leaving the tab and coming back loses it; a refused request shows it in place of the refusal's own sentence.

    private nonisolated static let missedToken = "made-up-scim-token-1031"
    private nonisolated static let tokenMissed = "A new token was made but wasn't shown, and the one before it has stopped working. Make a new token to copy one."

    /// SCIM on with the token the server made in place of the one before (scimJSON's 0103).
    private nonisolated static func remadeJSON() -> [String: Any] {
        var scim = scimJSON(on: true)
        scim["token_hint"] = "1031"
        scim["token_date"] = "2026-12-11T10:00:00Z"
        return scim
    }

    /// What the token's row says where it shows a refusal, as TeamSecurityPolicyView.swift draws it.
    private func rowNotices(_ model: TeamSecurityModel) throws -> [String] {
        TeamSecurityRules.tokenNotices(try XCTUnwrap(model.read?.scim), missed: model.tokenMissed).map(\.text)
    }

    /// The owner confirms "Make a new token" and leaves the tab while it is out; the server makes it and answers; the
    /// owner comes back to Security, which reads again.
    private func tokenAnsweredAway(_ requests: Requests) throws -> TeamSecurityModel {
        let model = try loadedModel(requests, policyJSON(scim: Self.scimJSON(on: true)))
        model.makeToken()
        model.confirmNewToken()
        let out = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(out.path, "/team/sso/scim_token")
        model.tabLeft()
        var answer = policyJSON(scim: Self.remadeJSON())
        answer["scim_token"] = Self.missedToken
        out.done(answer)
        XCTAssertNil(model.tokenHolder.value, "The token answered away is dropped")
        model.show(teamId: 1, role: "owner")
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON()))
        return model
    }

    /// Rule: a new token shown in its sheet leaves its row without the notice; one answered after the tab was left is
    /// dropped unseen, held nowhere, and its row says a new one was made, through leaving the tab and coming back.
    func test_aTokenAnsweredAfterTheTabWasLeftIsDroppedAndItsRowSaysOneWasMade() throws {
        let requests = Requests()
        let shown = try tokenModel(requests)
        XCTAssertFalse(try rowNotices(shown).contains(Self.tokenMissed), "A token shown leaves no notice")
        shown.closeToken()
        XCTAssertFalse(try rowNotices(shown).contains(Self.tokenMissed), "nor once Done lets it go")

        let away = try tokenAnsweredAway(requests)
        XCTAssertFalse(away.tokenShown)
        XCTAssertNil(away.tokenHolder.value, "The holder is empty")
        XCTAssertFalse(strings(in: away).contains { $0.contains(Self.missedToken) }, "Nothing in the model keeps the token")
        XCTAssertEqual(try rowNotices(away), [Self.tokenMissed])
        away.tabLeft()
        away.show(teamId: 1, role: "owner")
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(away), [Self.tokenMissed], "Leaving the tab and coming back keeps it")
    }

    /// Rule: a new token that comes once the reader can no longer change things is never held, and the token's row says
    /// one was made when the tab can change things again.
    func test_aTokenAnsweredOnceTheReaderCantChangeThingsIsNeverHeldAndItsRowSaysSo() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON())
        model.makeToken()
        let token = try XCTUnwrap(requests.security.last)
        model.daysDraft = "45"
        model.saveDays()
        let days = try XCTUnwrap(requests.security.last)
        XCTAssertEqual([token.path, days.path], ["/team/sso/scim_token", "/team/sso/session_days"])
        // TeamSecurityTests.swift: the server makes the token, then finds the plan ended; the session length's answer,
        // which says so, comes before the token's.
        days.done(policyJSON(session: Self.sessionJSON(days: 45), scim: Self.remadeJSON(),
                             refusal: "This team's plan has ended, so its single sign-on can't be changed right now.", canChange: false))
        var answer = policyJSON(scim: Self.remadeJSON())
        answer["scim_token"] = Self.missedToken
        token.done(answer)
        XCTAssertNil(model.tokenHolder.value)
        XCTAssertFalse(model.tokenShown)
        XCTAssertFalse(strings(in: model).contains { $0.contains(Self.missedToken) })
        // The read made once both are in finds the plan going again, with the token the server made.
        let catchUp = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(catchUp.method, "GET")
        catchUp.done(policyJSON(scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(model), [Self.tokenMissed])
    }

    /// Rule: the notice goes once a new token is shown, SCIM is turned off, or a kept read says SCIM is off or leaves
    /// the reader unable to change things.
    func test_theNoticeGoesWithANewTokenSCIMTurnedOffOrAKeptReadThatEndsIt() throws {
        let requests = Requests()

        let replaced = try tokenAnsweredAway(requests)
        replaced.makeToken()
        replaced.confirmNewToken()
        var newer = policyJSON(scim: Self.remadeJSON())
        newer["scim_token"] = "made-up-scim-token-1032"
        try XCTUnwrap(requests.security.last).done(newer)
        XCTAssertTrue(replaced.tokenShown)
        replaced.closeToken()
        XCTAssertEqual(try rowNotices(replaced), [], "A new token shown")

        // TeamSecurityTests.swift: a session length saved while "Turn off" is out is answered first, from before SCIM
        // went off, so it is "Turn off"'s own answer that ends the notice.
        let turnedOff = try tokenAnsweredAway(requests)
        turnedOff.askScimOff()
        turnedOff.confirmScimOff()
        let off = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(off.path, "/team/sso/scim_off")
        turnedOff.daysDraft = "45"
        turnedOff.saveDays()
        try XCTUnwrap(requests.security.last).done(policyJSON(session: Self.sessionJSON(days: 45), scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(turnedOff), [Self.tokenMissed])
        off.done(policyJSON(scim: Self.scimJSON()))
        XCTAssertEqual(try rowNotices(turnedOff), [], "SCIM turned off")

        let scimOff = try tokenAnsweredAway(requests)
        scimOff.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON()))
        XCTAssertEqual(try rowNotices(scimOff), [], "A kept read with SCIM off")

        let ended = try tokenAnsweredAway(requests)
        ended.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON(),
                                                              refusal: "This team's plan has ended, so its single sign-on can't be changed right now.",
                                                              canChange: false))
        ended.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(ended), [], "A kept read whose plan ended, which a later read with the plan going doesn't undo")
    }

    /// Rule: a refused token request makes no token, so its row shows the refusal's own sentence and no notice, even
    /// when it is answered after the tab was left.
    func test_aRefusedTokenRequestShowsItsOwnSentenceAndNoNotice() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(scim: Self.scimJSON(on: true)))
        model.makeToken()
        model.confirmNewToken()
        let out = try XCTUnwrap(requests.security.last)
        model.tabLeft()
        out.done(["code": -1, "reason": "provider_not_saved", "message": "Save your provider's settings first."])
        model.show(teamId: 1, role: "owner")
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON(on: true)))
        XCTAssertEqual(model.errors[TeamSecurityChange.scimToken.key], "Save your provider's settings first.")
        XCTAssertEqual(try rowNotices(model), [])
    }

    /// The owner's model with SCIM as given, and a token request ("Make a new token", or "Make a token" with SCIM off)
    /// that got the answer given: nil when none came.
    private func tokenRequestAnswered(_ requests: Requests, scim: [String: Any], answer: Any?) throws -> TeamSecurityModel {
        let model = try loadedModel(requests, policyJSON(scim: scim))
        model.makeToken()
        model.confirmNewToken()
        let out = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(out.path, "/team/sso/scim_token")
        out.done(answer)
        return model
    }

    /// Rule: a token request that got no answer shows what it shows today, and the next read the tab keeps decides:
    /// another token hint sets the notice; the same hint, or SCIM still off, sets none.
    func test_aTokenRequestWithNoAnswerIsDecidedByTheNextRead() throws {
        let requests = Requests()
        // TeamSecurityTests.swift: SCIM as the tab showed it when the request went out, SCIM as the next read finds it,
        // and whether the notice shows then. With SCIM off the request is "Make a token", with no hint before it.
        let cases: [(String, [String: Any], [String: Any], Bool)] = [
            ("another hint", Self.scimJSON(on: true), Self.remadeJSON(), true),
            ("the same hint", Self.scimJSON(on: true), Self.scimJSON(on: true), false),
            ("SCIM was off and is on", Self.scimJSON(), Self.remadeJSON(), true),
            ("SCIM still off", Self.scimJSON(), Self.scimJSON(), false),
        ]
        for (name, before, after, notice) in cases {
            let model = try tokenRequestAnswered(requests, scim: before, answer: nil)
            XCTAssertEqual(model.errors[TeamSecurityChange.scimToken.key], TeamDialogRules.refusalMessage([:]), name)
            XCTAssertEqual(try rowNotices(model), [], "\(name): nothing is said before the read")
            model.retryRead()
            try XCTUnwrap(requests.security.last).done(policyJSON(scim: after))
            XCTAssertEqual(try rowNotices(model), notice ? [Self.tokenMissed] : [], name)
        }
    }

    /// Rule: the token hint remembered after a request that got no answer is let go once a read has compared it, so a
    /// token made later, in another window, sets no notice.
    func test_theHintRememberedAfterNoAnswerIsLetGoOnceCompared() throws {
        let requests = Requests()
        let model = try tokenRequestAnswered(requests, scim: Self.scimJSON(on: true), answer: nil)
        model.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.scimJSON(on: true)))
        model.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(model), [])
    }

    /// Rule: a refusal is the server's own answer, so no token was made and no hint is remembered: a later read with
    /// another token hint (one made in another window) sets no notice.
    func test_aRefusedTokenRequestRemembersNoHint() throws {
        let requests = Requests()
        let refusal: [String: Any] = ["code": -1, "reason": "provider_not_saved", "message": "Save your provider's settings first."]
        let model = try tokenRequestAnswered(requests, scim: Self.scimJSON(on: true), answer: refusal)
        XCTAssertEqual(model.errors[TeamSecurityChange.scimToken.key], "Save your provider's settings first.")
        model.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: Self.remadeJSON()))
        XCTAssertEqual(try rowNotices(model), [])
    }

    /// Rule: while its scene isn't active the token's label shows nothing, so the app switcher's snapshot has no token.
    func test_theTokenIsHiddenWhileItsSceneIsntActive() {
        let label = TeamSecurityTokenLabel()
        label.text = Self.token
        NotificationCenter.default.post(name: UIScene.willDeactivateNotification, object: nil)
        XCTAssertEqual(label.alpha, 0)
        NotificationCenter.default.post(name: UIScene.didActivateNotification, object: nil)
        XCTAssertEqual(label.alpha, 1)
    }

    /// Rule: of two changes to these groups out at once, only the newer one's answer is drawn, and the tab reads once
    /// more after both are in; a read that crossed one of them isn't drawn.
    func test_anOlderAnswerNeverDrawsOverANewerOneForTheseGroups() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(joining: Self.joiningJSON(on: true)))
        model.retryRead()
        let crossing = try XCTUnwrap(requests.security.last)
        model.switchJoining(false)
        let joining = try XCTUnwrap(requests.security.last)
        model.daysDraft = "7"
        model.saveDays()
        let days = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(days.path, "/team/sso/session_days")

        crossing.done(policyJSON(joining: Self.joiningJSON(on: true), session: Self.sessionJSON(days: 99)))
        XCTAssertNil(model.read?.sessions?.days, "A read that crossed a change isn't drawn")
        days.done(policyJSON(session: Self.sessionJSON(days: 7)))
        joining.done(policyJSON(session: Self.sessionJSON()))
        XCTAssertEqual(model.read?.sessions?.days, 7, "The older change's answer isn't drawn over the newer one's")
        XCTAssertEqual(model.read?.joining?.on, false)
        let followUp = try XCTUnwrap(requests.security.last)
        XCTAssertEqual(followUp.method, "GET", "Changes that overlapped are followed by one more read")
        followUp.done(policyJSON(session: Self.sessionJSON(days: 7)))
        XCTAssertEqual(model.read?.sessions?.days, 7)
    }

    /// Rule: a read from a server without these keys, with a manager's null, or with values this app doesn't know,
    /// leaves those groups out; values it lacks inside a group never read "null".
    func test_aReadWithoutTheseKeysOrWithNullLeavesThemOut() throws {
        let bare = try read(readJSON(scim: NSNull()))
        XCTAssertNil(bare.joining)
        XCTAssertNil(bare.requireSSO)
        XCTAssertNil(bare.sessions)
        XCTAssertNil(bare.scim)

        var odd = readJSON(scim: ["on": "yes", "base_url": Self.baseURL])
        odd["joining"] = ["seat_limit": 10, "message": "made up"]
        odd["require_sso"] = ["on": NSNull()]
        odd["session_length"] = ["days": "thirty", "min_days": 1, "max_days": 365]
        let unknown = try read(odd)
        XCTAssertNil(unknown.joining, "A missing switch draws nothing rather than a guess")
        XCTAssertNil(unknown.requireSSO)
        XCTAssertNil(unknown.sessions)
        XCTAssertNil(unknown.scim)

        let sparse = try read(policyJSON(joining: ["join_on_sign_in": true, "seat_limit": NSNull(), "message": NSNull()],
                                         require: ["on": true, "since": "2026-12-08T15:00:00Z", "by": NSNull(), "covered": NSNull(),
                                                   "unlinked": NSNull(), "reasons": NSNull(), "needs_test": true, "needs_test_message": NSNull()],
                                         session: ["days": NSNull(), "min_days": NSNull(), "max_days": NSNull(), "can_change": true],
                                         scim: ["on": true, "token_hint": NSNull(), "token_date": NSNull(), "token_by": NSNull(),
                                                "last_request_date": NSNull(), "base_url": NSNull(), "people": NSNull()]))
        XCTAssertFalse(try XCTUnwrap(sparse.sessions).canChange, "Without its range the field can't be checked, so it is off")
        var words = TeamSecurityRules.joiningView(try XCTUnwrap(sparse.joining), owner: true, pending: nil, teamName: "Harbor Dispatch").lines.map(\.text)
        words += TeamSecurityRules.requireView(try XCTUnwrap(sparse.requireSSO), owner: true, pending: nil, formats: utc).lines.map(\.text)
        words += [TeamSecurityRules.sessionLine(sparse.sessions?.days).text]
        words += TeamSecurityRules.scimLines(try XCTUnwrap(sparse.scim), now: now, formats: utc).map(\.text)
        XCTAssertEqual(Array(words.prefix(2)), ["On since Dec 8.", "Teammates stay signed in until they sign out."],
                       "No maximum size, no count and no caution without the server's values")
        XCTAssertEqual(words.last, "Not used yet.")
        for text in words {
            XCTAssertFalse(text.lowercased().contains("null"), text)
            XCTAssertFalse(text.contains("nil") || text.contains("Optional"), text)
        }
        XCTAssertNil(TeamSecurityRules.copyValue(sparse, .scimBaseURL))

        // Test_TeamSecurity: SCIM on without the token's date or its hint says only that it is on, never a sentence with
        // a gap; with both it says when, by whom and the hint.
        XCTAssertEqual(TeamSecurityRules.scimLines(try XCTUnwrap(sparse.scim), now: now, formats: utc).map(\.text), ["On.", "Not used yet."])
        var noHint = Self.scimJSON(on: true)
        noHint["token_hint"] = ""
        var noDate = Self.scimJSON(on: true)
        noDate["token_date"] = NSNull()
        for (name, json) in [("a date without a hint", noHint), ("a hint without a date", noDate)] {
            let first = TeamSecurityRules.scimLines(try XCTUnwrap(read(policyJSON(scim: json)).scim), now: now, formats: utc).first?.text
            XCTAssertEqual(first, "On.", name)
        }
        let whole = TeamSecurityRules.scimLines(try XCTUnwrap(read(policyJSON(scim: Self.scimJSON(on: true))).scim), now: now, formats: utc)
        XCTAssertEqual(whole.first?.text, "On. Token made Dec 5 by maya, ends in 0103.")
    }

    /// Rule: each SCIM setup help names the SCIM base URL for its field, with its own Copy, and opens only while the
    /// owner's SCIM group is drawn.
    func test_eachSCIMHelpHasTheBaseURLToPaste() throws {
        let requests = Requests()
        let model = try loadedModel(requests, policyJSON(scim: Self.scimJSON(on: true)))
        for name in TeamSecurityRules.scimHelpProviders {
            let sheet = try XCTUnwrap(TeamSecurityRules.helpSheet(name), name)
            XCTAssertTrue(sheet.scim)
            for field in sheet.fields {
                XCTAssertEqual(TeamSecurityRules.helpValue(model.read, sheet: sheet, key: field.key), Self.baseURL, "\(name): \(field.field)")
                model.copy(TeamSecurityRules.helpCopy(sheet, key: field.key))
            }
            XCTAssertTrue(sheet.metadata.contains { $0.text.contains("work email") }, name)
        }
        XCTAssertEqual(copied, [Self.baseURL, Self.baseURL])

        model.help = "scim_okta"
        model.retryRead()
        try XCTUnwrap(requests.security.last).done(policyJSON(scim: NSNull()))
        XCTAssertNil(model.help, "The SCIM help goes when no SCIM group is drawn")
        let owners = try read(policyJSON(scim: Self.scimJSON(on: true)))
        XCTAssertFalse(TeamSecurityRules.helpOpen("scim_entra", read: owners, mode: TeamSecurityRules.mode(owners, role: "manager"), role: "manager"),
                       "Nor for a manager")
    }
}
