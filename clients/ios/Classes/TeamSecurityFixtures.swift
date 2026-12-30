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
/// The second half's states (TeamSecurityPolicy.swift), each with a verified domain and a SAML provider whose test
/// worked, unless said otherwise:
/// - "i3-off": joining off, Require off and able to turn on, no session limit, SCIM off.
/// - "i3-on": joining on, Require on for 12 teammates (4 not signed in through it yet), a 30 day limit, SCIM on and used
///   3 minutes ago, with 14 people from the directory.
/// - "i3-caution": Require on for 1 teammate who hasn't signed in through it, with the caution that the provider needs a
///   new test, a 1 day limit, SCIM on and not used yet, with 1 person from the directory.
/// - "i3-blocked": no provider chosen and no verified domain: joining refused when changed, Require's reasons, the
///   session length's refusal and SCIM's.
/// Require's reasons are worked out from what the fixture holds, in the contract's order, as the server does.
/// Changes answer from what the fixture holds and nothing is sent: add, Verify (not found, then too soon for 10
/// seconds, then verified), Remove, a protocol chosen, saves and removing the provider, joining, Require, the session
/// length, a SCIM token (made-up-scim-token-1031 and on, never a real token's form) and SCIM off. "Try it"
/// (TeamSecurityFixtureBrowser) opens nothing; its test lands 7 seconds after, so the tab finds it reading again every 5
/// seconds. Every value is plainly made up.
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
    // TeamSecurityFixtures.swift: the second half's settings (TeamSecurityPolicy.swift).
    private var joiningOn = true
    private var requireSince: Date?
    private var covered = 4
    private var unlinked = 4
    private var needsTest = false
    private var sessionDays: Int?
    private var scimMade: Date?
    private var scimHint: String?
    private var scimUsed: Date?
    private var scimPeople = 0
    private var scimSignedIn = 0
    private var tokens = 1030

    init(state: String) {
        self.state = state
        domains = Self.domains(state)
        provider = Self.provider(state)
        let now = Date()
        switch state {
        case "i3-off":
            joiningOn = false
        case "i3-on":
            requireSince = now.addingTimeInterval(-2 * 86400)
            covered = 12
            sessionDays = 30
            scimMade = now.addingTimeInterval(-5 * 86400)
            scimHint = "1030"
            scimUsed = now.addingTimeInterval(-3 * 60)
            scimPeople = 14
            scimSignedIn = 9
        case "i3-caution":
            requireSince = now.addingTimeInterval(-6 * 86400)
            covered = 1
            unlinked = 1
            needsTest = true
            sessionDays = 1
            scimMade = now.addingTimeInterval(-86400)
            scimHint = "1030"
            scimPeople = 1
        case "ended":
            requireSince = now.addingTimeInterval(-20 * 86400)
            unlinked = 0
            sessionDays = 14
            scimMade = now.addingTimeInterval(-30 * 86400)
            scimHint = "1030"
            scimUsed = now.addingTimeInterval(-86400)
            scimPeople = 3
            scimSignedIn = 3
        case "saml":
            scimMade = now.addingTimeInterval(-2 * 86400)
            scimHint = "1030"
        default:
            break
        }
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
        ]
        read["joining"] = joiningJSON(owner: owner)
        read["require_sso"] = requireJSON(owner: owner, ended: ended)
        read["session_length"] = sessionJSON(owner: owner, ended: ended)
        read["scim"] = owner ? scimJSON(ended: ended) as Any : NSNull()
        return read
    }

    private var providerSaved: Bool { (provider?["saved"] as? Bool) == true }

    /// joining, shaped as the server shapes it: amounts and questions for the owner alone.
    private func joiningJSON(owner: Bool) -> [String: Any] {
        var joining: [String: Any] = ["join_on_sign_in": joiningOn, "seat_limit": 10, "comped": false, "currency": "usd",
                                      "teammate_cents": NSNull(), "most_a_month_cents": NSNull(), "message": NSNull(),
                                      "confirm_message": NSNull()]
        if owner {
            joining["teammate_cents"] = 900
            joining["most_a_month_cents"] = 16000
            joining["message"] = "Each one who reads a story in a month adds $9 to that month, for the part of the month they were on the team. Your team's maximum size is 10, so a month costs at most $160."
            joining["confirm_message"] = "Let people join at first sign in? Each new teammate who reads adds $9 a month. A month costs at most $160 at your maximum size of 10."
        }
        return joining
    }

    /// Why Require single sign-on can't be turned on now, in the contract's order, from what the fixture holds.
    private func requireReasons() -> [[String: Any]] {
        var reasons: [[String: Any]] = []
        if !domains.contains(where: { $0["state"] as? String == "verified" }) {
            reasons.append(["reason": "no_verified_domain", "message": "Verify a domain first."])
        }
        if !providerSaved {
            reasons.append(["reason": "provider_not_saved", "message": "Save your provider's settings first."])
        }
        let test = provider?["test"] as? [String: Any]
        if test?["state"] as? String != "worked" {
            reasons.append(["reason": "not_tested", "message": "Try signing in first. A test that worked in the last 30 days is needed."])
        } else if test?["email_note"] is [String: Any] {
            reasons.append(["reason": "test_email_not_counted",
                            "message": "Your last test's email wouldn't let a teammate join. Fix that at your provider, then try signing in again."])
        }
        if (provider?["failing"] as? Bool) == true {
            reasons.append(["reason": "connection_failing", "message": "Your provider's settings couldn't be checked today. Fix that first."])
        }
        return reasons
    }

    /// require_sso: whether it is on for everyone who reads it, everything else for the owner alone.
    private func requireJSON(owner: Bool, ended: Bool) -> [String: Any] {
        let on = requireSince != nil
        guard owner else {
            return ["on": on, "since": NSNull(), "by": NSNull(), "covered": NSNull(), "unlinked": NSNull(), "can_turn_on": false,
                    "reasons": NSNull(), "needs_test": false, "needs_test_message": NSNull(), "confirm_message": NSNull(),
                    "off_confirm_message": NSNull()]
        }
        let reasons = on || ended ? [] : requireReasons()
        let teammates = covered == 1 ? "1 teammate" : "\(covered) teammates"
        return ["on": on, "since": requireSince.map(Self.date) as Any? ?? NSNull(),
                "by": on ? ["user_id": 1, "username": "maya"] as Any : NSNull(), "covered": covered, "unlinked": unlinked,
                "can_turn_on": !on && !ended && reasons.isEmpty, "reasons": reasons, "needs_test": on && needsTest,
                "needs_test_message": on && needsTest ?
                    "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. Try signing in to check it." as Any : NSNull(),
                "confirm_message": "Require single sign-on for \(teammates)? From now on they sign in only through your provider. Sessions they started another way end now, on every device they signed in on since NewsBlur added single sign-on. A device that has stayed signed in since before then stays signed in until they sign out there.",
                "off_confirm_message": "Stop requiring single sign-on? Teammates can sign in with their passwords again."]
    }

    /// session_length: the limit for everyone who reads it, the range, hint and refusal for the owner alone.
    private func sessionJSON(owner: Bool, ended: Bool) -> [String: Any] {
        let days: Any = sessionDays ?? NSNull()
        guard owner else {
            return ["days": days, "min_days": NSNull(), "max_days": NSNull(), "can_change": false, "hint": NSNull(), "refusal": NSNull()]
        }
        let connected = provider != nil
        return ["days": days, "min_days": 1, "max_days": 365, "can_change": connected && !ended,
                "hint": "Teammates sign in again after this long, on the web and in the apps. This includes you.",
                "refusal": connected || ended ? NSNull() as Any :
                    ["reason": "no_connection", "message": "Choose your provider before setting how long teammates stay signed in."]]
    }

    /// scim, the owner's alone. The token itself is never in a read.
    private func scimJSON(ended: Bool) -> [String: Any] {
        let on = scimMade != nil
        return ["on": on, "token_hint": scimHint as Any? ?? NSNull(), "token_date": scimMade.map(Self.date) as Any? ?? NSNull(),
                "token_by": on ? ["user_id": 1, "username": "maya"] as Any : NSNull(),
                "last_request_date": scimUsed.map(Self.date) as Any? ?? NSNull(), "base_url": "\(Self.host)/scim/v2",
                "people": scimPeople, "signed_in": scimSignedIn, "can_change": providerSaved && !ended,
                "refusal": providerSaved || ended ? NSNull() as Any :
                    ["reason": "provider_not_saved", "message": "Save your provider's settings first."]]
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
            if requireSince != nil { return refusal("require_sso_is_on", "Turn off Require single sign-on first.") }
            provider = nil
            scimMade = nil
            scimHint = nil
            scimUsed = nil
            return read()
        case "joining":
            guard let value = parameters["join_on_sign_in"], value == "true" || value == "false" else {
                return refusal("invalid_joining", "Choose whether people join at first sign in.")
            }
            guard provider != nil else { return refusal("no_connection", "Choose your provider before changing who joins.") }
            joiningOn = value == "true"
            return read()
        case "require":
            guard let value = parameters["on"], value == "true" || value == "false" else {
                return refusal("invalid_require", "Choose whether to require single sign-on.")
            }
            if value == "false" {
                requireSince = nil
            } else if requireSince == nil {
                if let first = requireReasons().first { return ["code": -1, "reason": first["reason"] ?? "", "message": first["message"] ?? ""] }
                requireSince = Date()
            }
            return read()
        case "session_days":
            let invalid = refusal("invalid_session_days", "Type a whole number of days from 1 to 365, or leave it empty for no limit.")
            guard let raw = parameters["days"] else { return invalid }
            guard provider != nil else {
                return refusal("no_connection", "Choose your provider before setting how long teammates stay signed in.")
            }
            let typed = raw.trimmingCharacters(in: .whitespaces)
            if typed.isEmpty {
                sessionDays = nil
                return read()
            }
            guard typed.unicodeScalars.allSatisfy({ $0.value >= 0x30 && $0.value <= 0x39 }), let days = Int(typed),
                  (1...365).contains(days) else { return invalid }
            sessionDays = days
            return read()
        case "scim_token":
            guard providerSaved else { return refusal("provider_not_saved", "Save your provider's settings first.") }
            tokens += 1
            let token = "made-up-scim-token-\(tokens)"
            scimMade = Date()
            scimHint = String(token.suffix(4))
            scimUsed = nil
            var answer = read()
            answer["scim_token"] = token
            return answer
        case "scim_off":
            scimMade = nil
            scimHint = nil
            scimUsed = nil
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
        case "i3-blocked":
            return [domain(103, "acme.example", "acme.example", "waiting")]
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
        case "saml", "saml-failing", "ended", "i3-off", "i3-on", "i3-caution":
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
            if state.hasPrefix("i3-") {
                provider["test"] = ["state": "worked", "date": ago(2), "email": "maya@acme.example", "by": ["user_id": 1, "username": "maya"],
                                    "worked_date": ago(2), "reason": NSNull(), "message": NSNull(), "email_note": NSNull()]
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

/// TeamSecurityFixtures.swift: simulator builds only, with the user default team_sso_fixture set (a launch argument,
/// -team_sso_fixture <state>, sets it for one launch). What single sign-on changes outside the Security tab, which the
/// demo team, on Premium Team, never sends: GET /team/ is read from the server and gains the keys of a Premium Team
/// Enterprise team that requires single sign-on, shaped for the reader's real role as the server shapes them; GET
/// /team/activity and GET /team/sso/personal_email are answered here. The states:
/// - "closing": a removal closes the accounts of priya and noor, which the team's single sign-on made, and signs the
///   person out (removal_closes_account and removal_signs_out, for the owner and managers); leaving closes the
///   account of priya or noor reading it (leaving_closes_account).
/// - "activity": the Activity tab lists every single sign-on entry, the two account_closed ones first, and one action
///   the app doesn't know.
/// - "pe-asked", "pe-asked-made": the reader is asked for a personal email, with none (an account that existed, or
///   one the team's single sign-on made); "pe-waiting": one waits for its link; "pe-confirmed": one is confirmed;
///   "pe-replacing": one is confirmed and a new one waits; "pe-held": not asked, holding a confirmed one. In these
///   states the team requires single sign-on, so a member reads the member line; in the others it doesn't. The same
///   answers reach Preferences' Account, which reads the personal email through the same connection.
/// Add and Remove answer from what the fixture holds, in the server's sentences, and nothing is sent: an address
/// without an @ is invalid, one containing "taken" is another account's, the confirmed one again is already confirmed,
/// and a fourth link in a launch is one too many. Every other change gets no answer, so nothing is sent: a Remove or
/// Leave confirmed here removes nobody. Every address is on an example domain.
@MainActor final class TeamSSOOutsideFixtureRequests: TeamRequesting {
    static let key = "team_sso_fixture"
    static let closingMessage = "Their account was made by your single sign-on, so removing them also closes it. Their sites and folders are kept."
    static let signsOutMessage = "Removing them also signs them out of NewsBlur on every device they signed in on since NewsBlur added single sign-on, and disconnects the apps they connected to their account."
    static let leavingMessage = "This account was made by Harbor Dispatch's single sign-on, so leaving closes it. Your sites and folders are kept."

    let state: String
    private let server = AppTeamRequests()
    private var asked: Bool
    private var email: String?
    private var pending: String?
    private var links = 0
    private var ids: [String: Int] = [:]

    init(state: String) {
        self.state = state
        asked = state.hasPrefix("pe-") && state != "pe-held"
        switch state {
        case "pe-waiting":
            pending = "priya@home.example"
        case "pe-confirmed", "pe-held":
            email = "priya@home.example"
        case "pe-replacing":
            email = "priya@home.example"
            pending = "priya.reads@home.example"
        default:
            break
        }
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        if trimmed == TeamPersonalEmailRules.readPath {
            return answer(done, ["code": 1, "personal_email": personalEmail()])
        }
        if trimmed == "/team/activity", state == "activity" {
            return answer(done, ["code": 1, "activities": activities(), "has_more": false])
        }
        server.get(path, parameters) { [weak self] response in
            guard let self, trimmed == "/team", var answer = response as? [String: Any],
                  let team = answer["team"] as? [String: Any] else { return done(response) }
            answer["team"] = self.dressed(team)
            done(answer)
        }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        switch trimmed {
        case TeamPersonalEmailRules.addPath: answer(done, add(parameters["email"] ?? ""))
        case TeamPersonalEmailRules.removePath: answer(done, remove())
        default: DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(nil) }
        }
    }

    private func answer(_ done: @escaping (Any?) -> Void, _ response: [String: Any]) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { done(response) }
    }

    // MARK: The team

    /// The team as an Enterprise team that requires single sign-on, with what this state sends the reader's role.
    private func dressed(_ read: [String: Any]) -> [String: Any] {
        var team = read
        let role = team["role"] as? String ?? "member"
        for case let member as [String: Any] in team["members"] as? [Any] ?? [] {
            if let username = member["username"] as? String, let id = TeamReadStatus.intValue(member["user_id"]) { ids[username] = id }
        }
        team["plan"] = "team_enterprise"
        // TeamSecurityFixtures.swift: the personal email states are a team that requires single sign-on, which GET
        // /team/ says by sending personal_email (null on any other team), as the member line reads it.
        if state.hasPrefix("pe-") {
            team["personal_email"] = role == "owner" ? personalEmail(asked: false) : personalEmail()
        } else {
            team["personal_email"] = NSNull()
        }
        guard state == "closing" else { return team }
        let made = ["priya", "noor"]
        if role == "owner" || role == "manager" {
            team["removal_closes_account"] = ["user_ids": made.compactMap { ids[$0] }, "message": Self.closingMessage]
            team["removal_signs_out"] = Self.signsOutMessage
        }
        let viewer = (team["members"] as? [[String: Any]] ?? []).first { ($0["user_id"] as? NSNumber)?.intValue == TeamFeedList.shared.viewerId }
        let viewerMade = (viewer?["username"] as? String).map(made.contains) ?? false
        team["leaving_closes_account"] = role != "owner" && viewerMade ? Self.leavingMessage : NSNull()
        return team
    }

    // MARK: The personal email

    private func personalEmail(asked override: Bool? = nil) -> [String: Any] {
        let isAsked = override ?? asked
        let message: Any = !isAsked ? NSNull() : state == "pe-asked-made" ?
            "Add a personal email so we can send you your sites if you leave Harbor Dispatch." :
            "Add a personal email so you can get back into this account if you leave Harbor Dispatch."
        return ["asked": isAsked, "message": message, "email": email as Any? ?? NSNull(), "confirmed": email != nil,
                "pending_email": pending as Any? ?? NSNull()]
    }

    private func add(_ typed: String) -> [String: Any] {
        let address = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard asked else { return refusal("not_asked", "A personal email is for teammates on a team that requires single sign-on.") }
        guard address.contains("@"), !address.contains(" ") else { return refusal("invalid_email", "That isn't an email address.") }
        if address.contains("taken") { return refusal("email_taken", "Another account uses that email. Try a different one.") }
        if address.lowercased() == email?.lowercased() {
            return refusal("already_confirmed", "That address is already your confirmed personal email.")
        }
        guard links < 3 else { return refusal("too_many_links", "You can send up to 3 links a day. Try again tomorrow.") }
        links += 1
        pending = address
        return ["code": 1, "message": "We sent a link to \(address). Open it within 7 days to confirm the address.",
                "personal_email": personalEmail()]
    }

    private func remove() -> [String: Any] {
        guard email != nil || pending != nil else { return refusal("no_personal_email", "There's no personal email to remove.") }
        email = nil
        pending = nil
        return ["code": 1, "message": "Your personal email is removed.", "personal_email": personalEmail()]
    }

    private func refusal(_ reason: String, _ message: String) -> [String: Any] {
        ["code": -1, "reason": reason, "message": message]
    }

    // MARK: Activity

    private func activities() -> [[String: Any]] {
        let now = Date()
        func at(_ minutes: Double) -> String { TeamSecurityFixtureRequests.date(now.addingTimeInterval(-minutes * 60)) }
        let harbor: [String: Any] = ["domain_id": 7, "domain": "harbor.example", "name": "harbor.example"]
        let dispatch: [String: Any] = ["domain_id": 8, "domain": "dispatch.example", "name": "dispatch.example"]
        let provider: [String: Any] = ["protocol": "saml", "issuer_host": "idp.harbor.example"]
        func with(_ base: [String: Any], _ more: [String: Any]) -> [String: Any] { base.merging(more) { $1 } }
        let entries: [(String, String?, [String: Any])] = [
            ("member_removed", "maya", ["user_id": ids["noor"] ?? 0, "username": "noor", "account_closed": true]),
            ("member_left", "jordan", ["account_closed": true]),
            ("member_removed", "maya", ["user_id": ids["jordan"] ?? 0, "username": "jordan"]),
            ("require_sso_on", "maya", ["teammates": 12]),
            ("member_joined", "noor", ["role": "member", "via": "sso"]),
            ("sso_provider_saved", "maya", provider),
            ("domain_verified", "maya", harbor),
            ("domain_failing", nil, with(dispatch, ["unverify_date": TeamSecurityFixtureRequests.date(now.addingTimeInterval(4 * 86400))])),
            ("session_days_changed", "maya", ["old_days": NSNull(), "days": 30]),
            ("scim_token_made", "maya", ["replaced": false]),
            ("sso_join_refused", nil, with(harbor, ["reason": "seat_limit"])),
            ("member_removed", nil, ["user_id": ids["jordan"] ?? 0, "username": "jordan", "via": "scim", "account_closed": true]),
            ("scim_owner_kept", nil, ["user_id": ids["maya"] ?? 0, "username": "maya"]),
            ("require_sso_on", "maya", ["teammates": 1]),
            ("session_days_changed", "maya", ["old_days": 30, "days": 1]),
            ("session_days_changed", "maya", ["old_days": 1, "days": NSNull()]),
            ("domain_unverified", nil, with(dispatch, ["days": 7])),
            ("domain_verified", nil, with(harbor, ["again": true])),
            ("domain_added", "maya", dispatch),
            ("domain_removed", "maya", with(dispatch, ["was_verified": false])),
            ("sso_provider_removed", "maya", provider),
            ("sso_check_failing", nil, provider),
            ("sso_check_recovered", nil, provider),
            ("sso_linked", "devon", harbor),
            ("sso_join_refused", nil, with(harbor, ["reason": "joining_off"])),
            ("sso_joining_changed", "maya", ["join_on_sign_in": false]),
            ("require_sso_off", "maya", ["teammates": 12]),
            ("scim_turned_off", "maya", ["provider_removed": true]),
            ("scim_token_made", "maya", ["replaced": true]),
            ("staff_sent_closed_sites", "newsblur_staff", ["user_id": ids["noor"] ?? 0, "username": "noor"]),
            ("staff_opened_closed_account", "newsblur_staff", ["user_id": ids["noor"] ?? 0, "username": "noor"]),
            ("sso_some_later_action", "maya", ["made_up": true]),
        ]
        return entries.enumerated().map { index, entry in
            ["id": 9000 - index, "action": entry.0, "actor": entry.1 as Any? ?? NSNull(),
             "actor_id": entry.1.flatMap { ids[$0] } as Any? ?? NSNull(), "details": entry.2, "date": at(Double(index * 7 + 2))]
        }
    }
}
#endif
