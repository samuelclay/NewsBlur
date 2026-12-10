//
//  TeamSecurityFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamSecurityFixtures.swift: what the Security tab (TeamSecurityView.swift) opens for "Try it" and "Choose file": the
/// app's browser sheet and the system's document picker, or in a simulator build with the user default
/// team_security_fixture set, the stand ins below. The app target defines no DEBUG for Swift, so the simulator is what
/// keeps the fixtures out of every device and App Store build, as TeamBillingFixtures.swift does.
enum TeamSecurityFixtures {
    static let key = "team_security_fixture"
    /// "small" or "large": the metadata file "Choose file" takes in place of the picker's, in a fixture.
    static let fileKey = "team_security_file"

    @MainActor static func browser() -> SingleSignOnBrowsing {
        #if targetEnvironment(simulator)
        if UserDefaults.standard.string(forKey: key) != nil { return TeamSecurityFixtureBrowser() }
        #endif
        return SingleSignOnSheet { TeamMarkRead.topPresenter()?.view.window }
    }

    /// The file a fixture hands "Choose file", written to the app's temporary folder; nil everywhere else, where the
    /// picker opens.
    static func pickedFile() -> URL? {
        #if targetEnvironment(simulator)
        guard UserDefaults.standard.string(forKey: key) != nil, let size = UserDefaults.standard.string(forKey: fileKey) else {
            return nil
        }
        let made = "<EntityDescriptor entityID=\"https://idp.acme.example/made-up\"><!-- made up for the simulator --></EntityDescriptor>"
        var data = Data(made.utf8)
        if size == "large" {
            data.append(Data(repeating: 0x20, count: TeamSecurityRules.maxMetadataBytes))
        }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(size == "large" ? "large-metadata.xml" : "metadata.xml")
        do {
            try data.write(to: url)
        } catch {
            return nil
        }
        return url
        #else
        return nil
        #endif
    }
}

#if targetEnvironment(simulator)
/// TeamSecurityFixtures.swift: simulator builds only. GET /team/ is read from the server as always (an Enterprise
/// state reads its plan as Premium Team Enterprise); GET /team/sso is an answer in the contract's shape for the state,
/// shaped for the reader's real role as the server shapes it (a manager gets no record value, no secret hint, no test
/// address and no SCIM), so every state can be looked at without changing any account:
/// - "empty": Enterprise with nothing set up.
/// - "domains": a domain in each state, one of them with a name that isn't ASCII.
/// - "full", "full-one": as many domains as the team may have (3, or 1).
/// - "saml-new", "oidc-new", "oidc-nosecrets": a protocol chosen and nothing saved (no client secrets in the last).
/// - "saml": a SAML provider saved, its certificate ending soon, a test that worked with a note, and SCIM on.
/// - "saml-failing": a SAML provider whose daily check fails, and a test that didn't work.
/// - "oidc": an OpenID Connect provider saved with a secret, not tried yet.
/// - "ended": an Enterprise plan that ended, with what was saved.
/// - "readfail": the first read fails, the next ones answer as "domains".
/// Changes answer from what the fixture holds and nothing is sent: add, Verify (not found, then too soon for 10
/// seconds, then verified), Remove, a protocol chosen, saves and removing the provider. "Try it" (TeamSecurityFixtureBrowser)
/// opens nothing; its test lands 7 seconds after, so the tab finds it reading again every 5 seconds. Every value is
/// plainly made up.
@MainActor final class TeamSecurityFixtureRequests: TeamRequesting {
    /// When the fixture's "Try it" was pressed, for the test it lands (TeamSecurityFixtureBrowser).
    static var testStarted: Date?

    let state: String
    private let server = AppTeamRequests()
    private var role = "owner"
    private var reads = 0
    private var domains: [[String: Any]]
    private var provider: [String: Any]?
    private var checked: [Int: Date] = [:]
    private var nextId = 900

    init(state: String) {
        self.state = state
        domains = Self.domains(state)
        provider = Self.provider(state)
    }

    private var enterprise: Bool { state != "team" }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        if trimmed == "/team/sso", enterprise {
            reads += 1
            if state == "readfail", reads == 1 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { done(nil) }
                return
            }
            return answer(done, read())
        }
        server.get(path, parameters) { [weak self] response in
            guard let self, trimmed == "/team", var answer = response as? [String: Any],
                  var team = answer["team"] as? [String: Any] else { return done(response) }
            self.role = team["role"] as? String ?? "member"
            if self.enterprise { team["plan"] = "team_enterprise" }
            answer["team"] = team
            done(answer)
        }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        guard enterprise, trimmed.hasPrefix("/team/sso/"), role == "owner" else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(nil) }
            return
        }
        answer(done, change(String(trimmed.dropFirst("/team/sso/".count)), parameters))
    }

    /// A metadata file: saved like pasted metadata, and the fixture never reads it.
    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
        post(path, parameters, done: done)
    }

    private func answer(_ done: @escaping (Any?) -> Void, _ response: [String: Any]) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { done(response) }
    }

    // MARK: The read

    private func read() -> [String: Any] {
        let owner = role == "owner"
        let ended = state == "ended"
        landTest()
        var read: [String: Any] = [
            "code": 1, "team_id": 1, "plan": "team_enterprise",
            "enterprise_refusal": ended ? ["reason": "enterprise_only",
                                           "message": "This team's plan has ended, so its single sign-on can't be changed right now."] as Any : NSNull(),
            "can_change": owner && !ended,
            "domains": domains.map { domain -> [String: Any] in
                var domain = domain
                if !owner { domain["record_value"] = NSNull() }
                return domain
            },
            "domains_limit": state == "full" ? 3 : state == "full-one" ? 1 : 20,
            "client_secrets_available": state != "oidc-nosecrets",
            "provider": provider.map { provider -> Any in
                var provider = provider
                if !owner {
                    provider["client_secret_hint"] = NSNull()
                    provider["test_url"] = NSNull()
                }
                return provider
            } ?? NSNull(),
            "scim": owner ? ["on": state == "saml"] as Any : NSNull(),
        ]
        // TeamSecurityFixtures.swift: the keys of later pieces, which this tab leaves unread.
        read["joining"] = ["join_on_sign_in": true, "seat_limit": 10]
        read["require_sso"] = ["on": false]
        return read
    }

    /// The test "Try it" started lands 7 seconds after it was pressed, as a sign in that worked.
    private func landTest() {
        guard let started = Self.testStarted, Date().timeIntervalSince(started) >= 7, provider != nil else { return }
        Self.testStarted = nil
        provider?["test"] = ["state": "worked", "date": Self.date(Date()), "email": "you@acme.example", "worked_date": Self.date(Date()),
                             "email_note": NSNull(), "message": NSNull(), "reason": NSNull()]
    }

    // MARK: Changes

    private func change(_ action: String, _ parameters: [String: String]) -> [String: Any] {
        switch action {
        case "domains/add":
            let typed = (parameters["domain"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            if typed.contains("@") {
                return refusal("domain_has_at", "That's an email address. Type just its domain, \(typed.split(separator: "@").last ?? "").")
            }
            if domains.count >= (state == "full" ? 3 : state == "full-one" ? 1 : 20) {
                return refusal("too_many_domains", "A team can add up to 20 domains. Remove one to add another.")
            }
            if typed.isEmpty || !typed.contains(".") { return refusal("invalid_domain", "That isn't a domain name.") }
            nextId += 1
            domains.append(Self.domain(nextId, typed, typed, "waiting"))
            var answer = read()
            answer["domain_id"] = nextId
            return answer
        case "domains/verify":
            let domainId = Int(parameters["domain_id"] ?? "") ?? 0
            guard let index = domains.firstIndex(where: { TeamReadStatus.intValue($0["domain_id"]) == domainId }) else {
                return refusal("domain_not_found", "That domain wasn't found.")
            }
            let now = Date()
            if let last = checked[domainId], now.timeIntervalSince(last) < 10 {
                return ["code": -1, "reason": "verify_too_soon", "message": "Wait a few seconds before checking again.",
                        "retry_date": Self.date(last.addingTimeInterval(10))]
            }
            let first = checked[domainId] == nil
            checked[domainId] = now
            if first {
                return refusal("record_not_found", "We didn't find the record yet. Check its name and value, then try again in a few minutes.")
            }
            domains[index]["state"] = "verified"
            domains[index]["verified_date"] = Self.date(now)
            return read()
        case "domains/remove":
            let domainId = Int(parameters["domain_id"] ?? "") ?? 0
            domains.removeAll { TeamReadStatus.intValue($0["domain_id"]) == domainId }
            return read()
        case "provider":
            let kind = parameters["protocol"] ?? ""
            guard kind == "saml" || kind == "oidc" else { return refusal("invalid_protocol", "Choose SAML 2.0 or OpenID Connect.") }
            provider = Self.unsaved(kind)
            return read()
        case "oidc":
            guard provider?["protocol"] as? String == "oidc" else { return refusal("invalid_protocol", "Choose SAML 2.0 or OpenID Connect.") }
            let issuer = parameters["issuer"] ?? ""
            guard issuer.hasPrefix("https://") else {
                return refusal("invalid_issuer", "That isn't an issuer URL. It starts with https://, like https://acme.okta.com.")
            }
            guard !(parameters["client_id"] ?? "").isEmpty else { return refusal("client_id_missing", "Type the client ID your provider gave you.") }
            let typedSecret = parameters["client_secret"] != nil
            let hadSecret = (provider?["client_secret_saved"] as? Bool) == true
            guard typedSecret || hadSecret else {
                return refusal("client_secret_missing", "Type the client secret your provider gave you.")
            }
            provider?["saved"] = true
            provider?["issuer"] = issuer
            provider?["issuer_host"] = URL(string: issuer)?.host ?? issuer
            provider?["client_id"] = parameters["client_id"] ?? ""
            provider?["client_secret_saved"] = true
            // TeamSecurityFixtures.swift: a made up hint, never read from what was typed.
            provider?["client_secret_hint"] = "8f2c"
            provider?["discovery_refreshed_date"] = Self.date(Date())
            provider?["test_url"] = Self.testURL
            return read()
        case "saml":
            guard provider?["protocol"] as? String == "saml" else { return refusal("invalid_protocol", "Choose SAML 2.0 or OpenID Connect.") }
            if let url = parameters["metadata_url"] {
                guard url.hasPrefix("https://") else { return refusal("invalid_metadata_url", "That isn't a metadata URL. It starts with https://.") }
                provider?["provider_metadata_url"] = url
            } else if let entity = parameters["entity_id"] {
                guard !entity.isEmpty else { return refusal("entity_id_missing", "Type your provider's entity ID.") }
                provider?["provider_metadata_url"] = NSNull()
                provider?["issuer"] = entity
            } else {
                provider?["provider_metadata_url"] = NSNull()
            }
            provider?["saved"] = true
            provider?["issuer_host"] = "idp.acme.example"
            if provider?["issuer"] is NSNull { provider?["issuer"] = "https://idp.acme.example/made-up" }
            provider?["sign_in_url"] = parameters["sign_in_url"] ?? "https://idp.acme.example/sso"
            provider?["subject_source"] = parameters["subject_source"] ?? "nameid"
            provider?["metadata_refreshed_date"] = Self.date(Date())
            provider?["certificate_valid_until"] = Self.date(Date().addingTimeInterval(400 * 86400))
            provider?["test_url"] = Self.testURL
            return read()
        case "remove":
            provider = nil
            return read()
        default:
            return refusal("not_allowed", "You can't do that.")
        }
    }

    private func refusal(_ reason: String, _ message: String) -> [String: Any] {
        ["code": -1, "reason": reason, "message": message]
    }

    // MARK: Each state

    private static let host = "https://newsblur.example"
    private static let publicId = "fixture0example0"
    /// TeamSecurityFixtures.swift: a reserved, made up host that no browser sheet opens; the fixture's browser opens
    /// nothing anyway.
    static let testURL = "https://newsblur.example/sso/start/fixture0example0?purpose=test"

    static func date(_ date: Date) -> String {
        TeamNotifyFixtureRequests.date(date)
    }

    private static func ago(_ days: Double) -> String { date(Date().addingTimeInterval(-days * 86400)) }

    private static func ahead(_ days: Double) -> String { date(Date().addingTimeInterval(days * 86400)) }

    private static func domain(_ id: Int, _ domain: String, _ name: String, _ state: String) -> [String: Any] {
        ["domain_id": id, "domain": domain, "name": name, "state": state, "record_name": "_newsblur.\(domain)",
         "record_value": "newsblur-verification=made-up-token-\(id)", "added_by": ["user_id": 1, "username": "maya"],
         "added_date": ago(9), "verified_date": state == "verified" ? ago(3) as Any : NSNull(),
         "last_checked_date": ago(0.2), "failing_since": NSNull(), "unverify_date": NSNull()]
    }

    private static func domains(_ state: String) -> [[String: Any]] {
        switch state {
        case "domains", "readfail":
            var failing = domain(102, "beta.acme.example", "beta.acme.example", "failing")
            failing["failing_since"] = ago(2)
            failing["unverify_date"] = ahead(5)
            return [
                domain(101, "acme.example", "acme.example", "verified"),
                domain(103, "xn--bcher-kva.example", "bücher.example", "waiting"),
                failing,
                domain(104, "gamma.acme.example", "gamma.acme.example", "failing"),
                domain(105, "old.acme.example", "old.acme.example", "lost"),
            ]
        case "full":
            return [domain(101, "acme.example", "acme.example", "verified"), domain(102, "beta.acme.example", "beta.acme.example", "verified"),
                    domain(103, "gamma.acme.example", "gamma.acme.example", "waiting")]
        case "empty", "oidc-new", "oidc-nosecrets":
            return []
        default:
            return [domain(101, "acme.example", "acme.example", "verified")]
        }
    }

    private static func unsaved(_ kind: String) -> [String: Any] {
        let details: [String: Any] = kind == "oidc" ? ["redirect_uri": "\(host)/sso/oidc/callback"] : [
            "entity_id": "\(host)/sso/saml/\(publicId)/metadata",
            "acs_url": "\(host)/sso/saml/\(publicId)/acs",
            "sign_on_url": "\(host)/sso/start/\(publicId)",
            "metadata_url": "\(host)/sso/saml/\(publicId)/metadata",
            "acs_url_pattern": "^https:\\/\\/newsblur\\.example\\/sso\\/saml\\/\(publicId)\\/acs$",
        ]
        return ["protocol": kind, "newsblur_details": details, "saved": false, "issuer": NSNull(), "issuer_host": NSNull(),
                "sign_in_url": NSNull(), "provider_metadata_url": NSNull(), "metadata_refreshed_date": NSNull(),
                "subject_source": kind == "saml" ? "nameid" as Any : NSNull(), "certificate_valid_until": NSNull(),
                "certificate_warning": NSNull(), "encryption_available": kind == "saml" ? false as Any : NSNull(), "client_id": "",
                "client_secret_saved": false, "client_secret_hint": NSNull(), "checked_date": NSNull(),
                "discovery_refreshed_date": NSNull(), "failing": false, "failing_since": NSNull(), "check_error": NSNull(),
                "check_message": NSNull(),
                "test": ["state": "not_tried", "date": NSNull(), "email": NSNull(), "by": NSNull(), "worked_date": NSNull(),
                         "reason": NSNull(), "message": NSNull(), "email_note": NSNull()],
                "test_url": NSNull()]
    }

    private static func provider(_ state: String) -> [String: Any]? {
        switch state {
        case "saml-new": return unsaved("saml")
        case "oidc-new", "oidc-nosecrets": return unsaved("oidc")
        case "saml", "saml-failing", "ended":
            var provider = unsaved("saml")
            provider["saved"] = true
            provider["issuer"] = "https://idp.acme.example/made-up"
            provider["issuer_host"] = "idp.acme.example"
            provider["sign_in_url"] = "https://idp.acme.example/sso"
            provider["provider_metadata_url"] = "https://idp.acme.example/metadata"
            provider["metadata_refreshed_date"] = state == "saml" ? date(Date()) : ago(4)
            provider["subject_source"] = state == "saml" ? "attribute:made_up_id" : "nameid"
            provider["checked_date"] = ago(0.1)
            provider["test_url"] = testURL
            if state == "saml" {
                let ends = Date().addingTimeInterval(20 * 86400)
                let day = DateFormatter()
                day.locale = Locale(identifier: "en_US_POSIX")
                day.timeZone = TimeZone(identifier: "UTC")
                day.dateFormat = "MMM d, yyyy"
                provider["certificate_valid_until"] = date(ends)
                provider["certificate_warning"] = ["reason": "certificate_expiring",
                                                   "message": "That certificate expires on \(day.string(from: ends)). Ask your provider for the new one soon."]
                provider["test"] = ["state": "worked", "date": ago(1), "email": "maya@acme.example", "by": ["user_id": 1, "username": "maya"],
                                    "worked_date": ago(1), "reason": NSNull(), "message": NSNull(),
                                    "email_note": ["reason": "email_not_verified",
                                                   "message": "Your provider didn't mark this email as verified, so people who sign in like this can't join your team."]]
            } else {
                provider["certificate_valid_until"] = ahead(300)
            }
            if state == "saml-failing" {
                provider["failing"] = true
                provider["failing_since"] = ago(3)
                provider["check_error"] = "unreachable"
                provider["check_message"] = "We couldn't reach your provider's settings when we last checked."
                provider["test"] = ["state": "failed", "date": ago(2), "email": NSNull(), "by": NSNull(), "worked_date": NSNull(),
                                    "reason": "bad_signature", "message": "The signature didn't match the certificate we have.",
                                    "email_note": NSNull()]
            }
            return provider
        case "oidc":
            var provider = unsaved("oidc")
            provider["saved"] = true
            provider["issuer"] = "https://acme.example/oauth2"
            provider["issuer_host"] = "acme.example"
            provider["client_id"] = "made-up-client-id"
            provider["client_secret_saved"] = true
            provider["client_secret_hint"] = "8f2c"
            provider["checked_date"] = ago(2)
            provider["discovery_refreshed_date"] = ago(2)
            provider["test_url"] = testURL
            return provider
        default:
            return nil
        }
    }
}

/// TeamSecurityFixtures.swift: "Try it" in a fixture. It opens nothing: the sheet closes a second later, as when the
/// owner closes it, and the test it started lands 7 seconds after it was pressed (TeamSecurityFixtureRequests).
@MainActor final class TeamSecurityFixtureBrowser: SingleSignOnBrowsing {
    private var opened: UUID?

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        let id = UUID()
        opened = id
        TeamSecurityFixtureRequests.testStarted = Date()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
            guard let self, self.opened == id else { return }
            self.opened = nil
            completion(nil, nil)
        }
        return true
    }

    func close() {
        opened = nil
    }
}
#endif
