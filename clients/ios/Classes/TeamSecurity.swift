//
//  TeamSecurity.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamSecurity.swift: the rules of the team dialog's Security tab (TeamSecurityView.swift), kept apart from its drawing
/// so NewsBlurTests/TeamSecurityTests.swift can check them: GET /team/sso as the server sends it (apps/team/sso_views.py,
/// the single sign-on client contract), what the tab is for each role and plan, what each domain's row says and offers,
/// the exact strings Copy puts on the clipboard, what the identity provider and the test sign in say, what each save
/// sends, and the short setup help for each SAML provider. The rules and the words are the web's
/// (media/js/newsblur/common/team_security.js). Only the owner and managers of a team get the tab, so an account on no
/// team, and a member, run none of this.

// MARK: - The read

/// One of the team's email domains (contract, GET /team/sso <domain>).
struct TeamSecurityDomain: Equatable, Identifiable {
    static let states: Set<String> = ["waiting", "verified", "failing", "lost"]

    let id: Int
    /// The domain as a person reads it ("bücher.de"), never its encoded form, unless the answer has no name.
    let name: String
    /// waiting, verified, failing or lost; a state this app doesn't know reads as waiting.
    let state: String
    /// The TXT record's name and value, exactly as sent; a manager's read has no value.
    let recordName: String?
    let recordValue: String?
    let verifiedDate: Date?
    let failingSince: Date?
    let unverifyDate: Date?

    init?(json: Any?) {
        guard let domain = json as? [String: Any], let id = TeamReadStatus.intValue(domain["domain_id"]) else { return nil }
        self.id = id
        name = TeamSecurityRead.text(domain["name"]) ?? TeamSecurityRead.text(domain["domain"]) ?? ""
        let state = domain["state"] as? String ?? ""
        self.state = Self.states.contains(state) ? state : "waiting"
        recordName = domain["record_name"] as? String
        recordValue = domain["record_value"] as? String
        verifiedDate = TeamDialogDates.parse(domain["verified_date"])
        failingSince = TeamDialogDates.parse(domain["failing_since"])
        unverifyDate = TeamDialogDates.parse(domain["unverify_date"])
    }
}

/// The provider's last test sign in (contract, provider.test).
struct TeamSecurityTest: Equatable {
    /// not_tried, worked or failed.
    let state: String
    let date: Date?
    /// The test's date as the server wrote it, which the watch after "Try it" compares (TeamSecurityRules.testWaiting).
    let dateText: String?
    let email: String?
    let message: String?
    /// Why the email of a test that worked wouldn't let a teammate join, in the server's words.
    let emailNote: String?

    init(json: Any?) {
        let test = json as? [String: Any] ?? [:]
        state = test["state"] as? String ?? "not_tried"
        dateText = TeamSecurityRead.text(test["date"])
        date = TeamDialogDates.parse(test["date"])
        email = TeamSecurityRead.text(test["email"])
        message = TeamSecurityRead.text(test["message"])
        emailNote = TeamSecurityRead.text((test["email_note"] as? [String: Any])?["message"])
    }
}

/// The team's identity provider (contract, "The identity provider" and "SAML"): the protocol chosen, NewsBlur's details
/// for it, and once saved, what was saved, how its daily check went and its last test sign in.
struct TeamSecurityProvider: Equatable {
    /// "oidc" or "saml".
    let kind: String
    /// newsblur_details: each value exactly as sent, by its key.
    let details: [String: String]
    let saved: Bool
    let issuer: String?
    let issuerHost: String?
    let clientId: String?
    let clientSecretSaved: Bool
    /// The saved client secret's last four, the owner's alone; never the secret.
    let clientSecretHint: String?
    let discoveryRefreshed: Date?
    let failing: Bool
    let failingSince: Date?
    let checkMessage: String?
    let test: TeamSecurityTest
    /// The test sign in's address, the owner's alone and only once saved.
    let testURL: String?
    let signInURL: String?
    let providerMetadataURL: String?
    let metadataRefreshed: Date?
    let subjectSource: String?
    let certificateValidUntil: Date?
    let certificateWarning: String?

    init?(json: Any?) {
        guard let provider = json as? [String: Any] else { return nil }
        kind = provider["protocol"] as? String ?? ""
        var details: [String: String] = [:]
        for (key, value) in provider["newsblur_details"] as? [String: Any] ?? [:] {
            if let value = value as? String { details[key] = value }
        }
        self.details = details
        saved = (provider["saved"] as? NSNumber)?.boolValue == true
        issuer = TeamSecurityRead.text(provider["issuer"])
        issuerHost = TeamSecurityRead.text(provider["issuer_host"])
        clientId = TeamSecurityRead.text(provider["client_id"])
        clientSecretSaved = (provider["client_secret_saved"] as? NSNumber)?.boolValue == true
        clientSecretHint = TeamSecurityRead.text(provider["client_secret_hint"])
        discoveryRefreshed = TeamDialogDates.parse(provider["discovery_refreshed_date"])
        failing = (provider["failing"] as? NSNumber)?.boolValue == true
        failingSince = TeamDialogDates.parse(provider["failing_since"])
        checkMessage = TeamSecurityRead.text(provider["check_message"])
        test = TeamSecurityTest(json: provider["test"])
        testURL = TeamSecurityRead.text(provider["test_url"])
        signInURL = TeamSecurityRead.text(provider["sign_in_url"])
        providerMetadataURL = TeamSecurityRead.text(provider["provider_metadata_url"])
        metadataRefreshed = TeamDialogDates.parse(provider["metadata_refreshed_date"])
        subjectSource = TeamSecurityRead.text(provider["subject_source"])
        certificateValidUntil = TeamDialogDates.parse(provider["certificate_valid_until"])
        certificateWarning = TeamSecurityRead.text((provider["certificate_warning"] as? [String: Any])?["message"])
    }
}

/// GET /team/sso, which every change's answer is too. joining, require_sso, session_length and scim are read by
/// TeamSecurityPolicy.swift; keys this app doesn't know are left unread, and keys an older server lacks, or a manager's
/// null, read as nothing to draw. A scim_token beside a read is never kept here (TeamSecurityModel.requestToken).
struct TeamSecurityRead: Equatable {
    let plan: String
    /// enterprise_refusal: the team is not an active Premium Team Enterprise team, with the server's sentence.
    let refused: Bool
    let refusalMessage: String
    let canChange: Bool
    let domains: [TeamSecurityDomain]
    let domainsLimit: Int?
    /// False only when the server says it can't keep a client secret.
    let clientSecretsAvailable: Bool
    let provider: TeamSecurityProvider?
    let joining: TeamSecurityJoining?
    let requireSSO: TeamSecurityRequire?
    let sessions: TeamSecuritySessions?
    /// The owner's alone; a manager reads null.
    let scim: TeamSecurityScim?

    /// SCIM is on, so removing the provider turns it off too.
    var scimOn: Bool { scim?.on == true }

    /// A read: code 1 with a list of domains, as the web takes one (reader_team.js load_security).
    init?(json: Any?) {
        guard let read = json as? [String: Any], TeamReadStatus.intValue(read["code"]) == 1,
              let domains = read["domains"] as? [Any] else { return nil }
        plan = read["plan"] as? String ?? "team"
        let refusal = read["enterprise_refusal"] as? [String: Any]
        refused = refusal != nil
        refusalMessage = refusal?["message"] as? String ?? ""
        canChange = (read["can_change"] as? NSNumber)?.boolValue == true
        self.domains = domains.compactMap(TeamSecurityDomain.init(json:))
        domainsLimit = TeamReadStatus.intValue(read["domains_limit"])
        clientSecretsAvailable = (read["client_secrets_available"] as? NSNumber)?.boolValue != false
        provider = TeamSecurityProvider(json: read["provider"])
        joining = TeamSecurityJoining(json: read["joining"])
        requireSSO = TeamSecurityRequire(json: read["require_sso"])
        sessions = TeamSecuritySessions(json: read["session_length"])
        scim = TeamSecurityScim(json: read["scim"])
    }

    /// A string the server sent, or nil for null, a missing key or anything that isn't text, so nothing reads "null".
    static func text(_ value: Any?) -> String? {
        guard let text = value as? String, !text.isEmpty else { return nil }
        return text
    }

    func domain(_ id: Int) -> TeamSecurityDomain? {
        domains.first { $0.id == id }
    }
}

// MARK: - What the tab draws

/// What the tab is for the reader (team_security.js tab_mode). changes: the reader may change things; controls: the
/// change controls are drawn at all; disabled: they are drawn as a preview nothing can press (Premium Team).
struct TeamSecurityMode: Equatable {
    enum Kind: Equatable { case owner, manager, preview, ended }

    let kind: Kind
    var changes = false
    var controls = false
    var disabled = false
    /// The card that says what Premium Team Enterprise adds, with the switch for the owner alone.
    var card = false
    var switchPlan = false
    /// An Enterprise plan that ended: the server's sentence.
    var notice: String?
    /// "Only the team's owner can change these settings."
    var readOnlyLine = false
}

/// A line of the tab: a sentence of the app's with its values laid in, or one the server wrote, shown exactly as sent.
struct TeamSecurityLine: Equatable {
    let sentence: TeamSentence
    var tone: TeamNotifyTone?

    var text: String { sentence.text }

    static func ours(_ format: String, _ arguments: [TeamSentence.Argument] = [], tone: TeamNotifyTone? = nil) -> TeamSecurityLine {
        TeamSecurityLine(sentence: TeamSentence(format: format, arguments: arguments), tone: tone)
    }

    /// The server's sentence is a value laid into "%@", never read as a format of its own.
    static func server(_ message: String, tone: TeamNotifyTone? = nil) -> TeamSecurityLine {
        TeamSecurityLine(sentence: TeamSentence(format: "%@", arguments: [.text(message)]), tone: tone)
    }
}

/// What a domain's row says and offers (team_security.js domain_row).
struct TeamSecurityDomainRow: Equatable {
    let name: String
    let tone: TeamNotifyTone
    let lines: [TeamSecurityLine]
    let verify: Bool
    let remove: Bool
    let record: Bool
}

/// What a Copy button copies, by the value's place in the read (team_security.js copy_value).
enum TeamSecurityCopy: Hashable {
    case recordName(Int)
    case recordValue(Int)
    case detail(String)
    /// SCIM's base URL (TeamSecurityPolicy.swift); the token is copied from its sheet alone.
    case scimBaseURL
}

/// The OpenID Connect form as typed. The client secret is not here: it lives in its secure field alone
/// (TeamSecurityView.swift TeamSecretInput).
struct TeamSecurityOIDCForm: Equatable {
    var issuer = ""
    var clientId = ""
}

/// A metadata file chosen with the document picker, read only once it is known to be 1 MB or less.
struct TeamSecurityMetadataFile: Equatable {
    let name: String
    let data: Data
}

/// The SAML form as typed: the way chosen (url, file or hand), each way's fields, and who each person is.
struct TeamSecuritySAMLForm: Equatable {
    var way = "url"
    var url = ""
    var xml = ""
    var entityId = ""
    var signInURL = ""
    var certificate = ""
    var subject = "nameid"
    var attribute = ""
    var file: TeamSecurityMetadataFile?
}

/// What a SAML save sends, or why the app refuses it without sending.
enum TeamSecuritySAMLSave: Equatable {
    case send([String: String], file: TeamUploadFile?)
    case refused(String)
}

/// A metadata file as the picker gave it: read, too large to send, or not readable.
enum TeamSecurityFileRead: Equatable {
    case file(TeamSecurityMetadataFile)
    case tooLarge
    case unreadable
}

/// The test sign in started by "Try it": when, and the date of the test the read carried then.
struct TeamSecurityWatch: Equatable {
    let started: Date
    let before: String?
}

/// One change the tab sends, each to its endpoint under /team/sso (apps/team/sso_views.py). Each answer is the whole read.
enum TeamSecurityChange: Equatable {
    case addDomain(String)
    case verify(domainId: Int)
    case removeDomain(domainId: Int)
    case chooseProtocol(String)
    case saveOIDC([String: String])
    case saveSAML([String: String], file: TeamUploadFile?)
    case removeProvider
    /// TeamSecurityPolicy.swift's: who joins at first sign in, requiring single sign-on, the session length ("" for no
    /// limit), a SCIM token made (or a new one in place of the old) and SCIM turned off.
    case joining(Bool)
    case requireSSO(Bool)
    case sessionDays(String)
    case scimToken
    case scimOff

    /// The control the change belongs to: its refusal shows there, and it stays off while the change is out.
    var key: String {
        switch self {
        case .addDomain: return "add"
        case let .verify(domainId): return "verify:\(domainId)"
        case let .removeDomain(domainId): return "remove_domain:\(domainId)"
        case .chooseProtocol: return "protocol"
        case .saveOIDC: return "oidc"
        case .saveSAML: return "saml"
        case .removeProvider: return "remove_provider"
        case .joining: return "sso_joining"
        case .requireSSO: return "sso_require"
        case .sessionDays: return "sso_days"
        case .scimToken: return "sso_scim_token"
        case .scimOff: return "sso_scim_off"
        }
    }
}

/// One provider's short setup help (contract, "What each provider needs on its side"): where to go there, each of its
/// fields with the NewsBlur detail to paste, what to set besides, and where its metadata is.
struct TeamSecurityHelpSheet: Equatable {
    struct Field: Equatable {
        /// The provider's own name for the field, as it prints it.
        let field: String
        /// The NewsBlur detail it takes (newsblur_details).
        let key: String
    }

    let name: String
    let whereLines: [TeamSecurityLine]
    let fields: [Field]
    let settings: [TeamSecurityLine]
    let metadata: [TeamSecurityLine]
    /// SCIM's help (TeamSecurityPolicy.swift scimHelpSheet): its field takes the SCIM base URL, not a SAML detail.
    var scim = false
}

/// Days in the tab, in the reader's zone and language (reader_team.js security_formats): "Dec 3", with the year when
/// it isn't this year's, and a certificate's last day always with its year, "Jan 2, 2027".
struct TeamSecurityFormats {
    var timeZone: TimeZone = .current
    var now = Date()

    private var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        return calendar
    }

    func day(_ date: Date) -> String {
        let thisYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        return format(date, thisYear ? "MMMd" : "yMMMd")
    }

    func fullDay(_ date: Date) -> String {
        format(date, "yMMMd")
    }

    func isToday(_ date: Date) -> Bool {
        calendar.isDate(date, inSameDayAs: now)
    }

    private func format(_ date: Date, _ template: String) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: TeamReadStatus.language + "@numbers=latn")
        formatter.timeZone = timeZone
        formatter.setLocalizedDateFormatFromTemplate(template)
        return formatter.string(from: date)
    }
}

// MARK: - The rules

enum TeamSecurityRules {
    /// The largest metadata file the server reads (apps/team/sso_saml.py MAX_DOCUMENT). A larger one is refused in the
    /// app, never read whole and never sent.
    static let maxMetadataBytes = 1024 * 1024
    /// After "Try it", the tab reads again every testPollSeconds while it shows, for at most testWatchSeconds, until the
    /// read carries a newer test.
    static let testPollSeconds: TimeInterval = 5
    static let testWatchSeconds: TimeInterval = 10 * 60
    /// The scheme of the test sign in's browser sheet. A test ends on a page, not on a return to the app, so whatever
    /// comes back is only a sign that the sheet closed.
    static let testCallbackScheme = "newsblur-auth"
    static let helpProviders = ["okta", "entra", "google", "onelogin"]

    private static let detailKeys: [String: [String]] = [
        "saml": ["entity_id", "acs_url", "sign_on_url", "metadata_url", "acs_url_pattern"],
        "oidc": ["redirect_uri"],
    ]

    // MARK: Who sees what

    /// Only the owner and managers get the tab (reader_team.js tabs, roles owner and manager), so a member's app and
    /// an account on no team never ask GET /team/sso.
    static func visible(_ team: TeamDialogTeam?) -> Bool {
        guard let role = team?.role else { return false }
        return role == "owner" || role == "manager"
    }

    static func mode(_ read: TeamSecurityRead?, role: String) -> TeamSecurityMode {
        if let read, read.refused, read.plan == "team_enterprise" {
            return TeamSecurityMode(kind: .ended, notice: read.refusalMessage)
        }
        if let read, read.refused {
            return TeamSecurityMode(kind: .preview, controls: true, disabled: true, card: true, switchPlan: role == "owner")
        }
        if let read, read.canChange, role == "owner" {
            return TeamSecurityMode(kind: .owner, changes: true, controls: true)
        }
        return TeamSecurityMode(kind: .manager, readOnlyLine: true)
    }

    // MARK: Domains

    static func domainRow(_ domain: TeamSecurityDomain, changes: Bool, formats: TeamSecurityFormats) -> TeamSecurityDomainRow {
        var lines: [TeamSecurityLine] = []
        let tone: TeamNotifyTone
        switch domain.state {
        case "verified":
            tone = .good
            lines.append(domain.verifiedDate.map {
                .ours(NBLocalization.text("Verified on %@"), [.text(formats.day($0))])
            } ?? .ours(NBLocalization.text("Verified")))
        case "failing":
            tone = .wait
            if let since = domain.failingSince, let until = domain.unverifyDate {
                lines.append(.ours(NBLocalization.text("Not found since %1$@. Teammates keep signing in, but nobody new joins through it after %2$@."),
                                   [.text(formats.day(since)), .text(formats.day(until))]))
            } else {
                lines.append(.ours(NBLocalization.text("Its DNS record wasn't found at the last check. Teammates keep signing in.")))
            }
        default:
            tone = domain.state == "lost" ? .wait : .none
            lines.append(.ours(NBLocalization.text("Waiting for its DNS record")))
            if domain.state == "lost" {
                lines.append(.ours(NBLocalization.text("It lost its verification after its DNS record went missing. Verify it again once the record is back."),
                                   tone: .wait))
            }
        }
        let unverified = domain.state != "verified"
        let record = changes && unverified && !(domain.recordName ?? "").isEmpty && !(domain.recordValue ?? "").isEmpty
        return TeamSecurityDomainRow(name: domain.name, tone: tone, lines: lines, verify: changes && unverified, remove: changes,
                                     record: record)
    }

    /// Whether a domain's Verify can be pressed: not while its look is out, nor before the retry date a
    /// verify_too_soon answer gave.
    static func verifyOpen(busy: Bool, retry: Date?, now: Date) -> Bool {
        if busy { return false }
        guard let retry else { return true }
        return retry <= now
    }

    static func domainsFull(_ read: TeamSecurityRead) -> Bool {
        guard let limit = read.domainsLimit, limit > 0 else { return false }
        return read.domains.count >= limit
    }

    /// The line in place of "Add a domain" once the team has as many as it may.
    static func limitLine(_ read: TeamSecurityRead) -> String {
        NBLocalization.plural("A team can add up to %@ domains.", count: NSNumber(value: read.domainsLimit ?? 0))
    }

    // MARK: Copy

    /// The exact string a Copy button copies: nothing trimmed, wrapped or added; nil for a value the read lacks.
    static func copyValue(_ read: TeamSecurityRead?, _ key: TeamSecurityCopy) -> String? {
        switch key {
        case let .recordName(domainId): return read?.domain(domainId)?.recordName
        case let .recordValue(domainId): return read?.domain(domainId)?.recordValue
        case let .detail(name): return read?.provider?.details[name]
        case .scimBaseURL: return read?.scim?.baseURL
        }
    }

    // MARK: The identity provider

    static func protocolName(_ kind: String) -> String {
        switch kind {
        case "oidc": return "OpenID Connect"
        case "saml": return "SAML"
        default: return ""
        }
    }

    /// Whether a protocol's card can be chosen: not the one already chosen, which would change nothing, and not the
    /// other while a provider is saved, which the server refuses (provider_saved).
    static func protocolChoosable(_ provider: TeamSecurityProvider?, _ kind: String) -> Bool {
        guard let provider else { return true }
        if provider.kind == kind { return false }
        return !provider.saved
    }

    /// NewsBlur's details for the chosen protocol, in the web's order, each with its label, for each one the read carries.
    static func detailRows(_ provider: TeamSecurityProvider?) -> [(key: String, label: String)] {
        guard let provider else { return [] }
        return (detailKeys[provider.kind] ?? []).compactMap { key in
            guard let value = provider.details[key], !value.isEmpty else { return nil }
            return (key, detailLabel(key))
        }
    }

    static func detailLabel(_ key: String) -> String {
        switch key {
        case "entity_id": return NBLocalization.text("Entity ID")
        case "acs_url": return NBLocalization.text("ACS URL")
        case "sign_on_url": return NBLocalization.text("Sign on URL")
        case "metadata_url": return NBLocalization.text("Metadata URL")
        case "acs_url_pattern": return NBLocalization.text("ACS URL as a pattern (OneLogin)")
        default: return NBLocalization.text("Redirect URI")
        }
    }

    /// Whether the provider's form is drawn: for the owner, until a provider is saved, and while Change is open.
    static func formShown(_ provider: TeamSecurityProvider?, mode: TeamSecurityMode, editing: Bool) -> Bool {
        guard let provider, mode.changes else { return false }
        return !provider.saved || editing
    }

    /// A saved provider in a line or two (team_security.js provider_lines): its host and protocol (a SAML provider with
    /// its certificate's last day), when its settings were last read, the server's caution about a certificate that
    /// ends soon, and the daily check failing.
    static func providerLines(_ provider: TeamSecurityProvider?, formats: TeamSecurityFormats) -> [TeamSecurityLine] {
        let name = protocolName(provider?.kind ?? "")
        guard let provider, provider.saved, !name.isEmpty else { return [] }
        let host = provider.issuerHost ?? provider.issuer ?? ""
        var lines: [TeamSecurityLine] = []
        if provider.kind == "saml", let until = provider.certificateValidUntil {
            lines.append(.ours(NBLocalization.text("%1$@ (%2$@). Signing certificate valid until %3$@."),
                               [.name(host), .text(name), .text(formats.fullDay(until))]))
        } else {
            lines.append(.ours(NBLocalization.text("%1$@ (%2$@)."), [.name(host), .text(name)]))
        }
        if let checked = provider.kind == "saml" ? provider.metadataRefreshed : provider.discoveryRefreshed {
            lines.append(formats.isToday(checked) ? .ours(NBLocalization.text("Settings checked today.")) :
                .ours(NBLocalization.text("Settings checked on %@."), [.text(formats.day(checked))]))
        }
        if let warning = provider.certificateWarning {
            lines.append(.server(warning, tone: .wait))
        }
        if provider.failing, let message = provider.checkMessage {
            lines.append(.server(message, tone: .bad))
            if let since = provider.failingSince {
                lines.append(.ours(NBLocalization.text("Failing since %@. Sign in keeps using the last settings that worked."),
                                   [.text(formats.day(since))], tone: .bad))
            }
        }
        return lines
    }

    /// What "Remove this provider" asks, and with SCIM on, that it turns off too. The server mails nobody at a removal
    /// and the read counts nobody, so the question promises no email and names no number.
    static func removeProviderQuestion(_ read: TeamSecurityRead?) -> (title: String, message: String?) {
        let title = NBLocalization.text("Remove single sign-on? Teammates sign in with their passwords again. Anyone whose account single sign-on made has no password yet, and sets one with \"Forgot password?\" on the login page.")
        return (title, read?.scimOn == true ? NBLocalization.text("SCIM turns off too.") : nil)
    }

    static func removeDomainQuestion(_ domain: TeamSecurityDomain) -> String {
        String(format: NBLocalization.text("Remove %@? Nobody new joins through it. People already signed in with single sign-on keep signing in."),
               domain.name)
    }

    /// What the saved secret's place says to the owner: "Saved, ends in 8f2c", or "Saved" without a hint.
    static func secretSaved(_ provider: TeamSecurityProvider) -> String {
        guard let hint = provider.clientSecretHint else { return NBLocalization.text("Saved") }
        return String(format: NBLocalization.text("Saved, ends in %@"), hint)
    }

    /// What an OpenID Connect save sends: the issuer and client id, and the client secret only when one was typed, since
    /// leaving it out keeps the one saved.
    static func oidcParameters(issuer: String, clientId: String, secret: String) -> [String: String] {
        var parameters = ["issuer": issuer.trimmingCharacters(in: .whitespacesAndNewlines),
                          "client_id": clientId.trimmingCharacters(in: .whitespacesAndNewlines)]
        if !secret.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { parameters["client_secret"] = secret }
        return parameters
    }

    /// What a SAML save sends, from the way chosen alone, so a URL typed earlier never rides along with a file. A file
    /// goes as metadata_file (an upload, apps/team/sso_views.py saml_save), pasted text as metadata_xml.
    static func samlSave(_ form: TeamSecuritySAMLForm) -> TeamSecuritySAMLSave {
        var subject = "nameid"
        if form.subject == "attribute" {
            let name = form.attribute.trimmingCharacters(in: .whitespacesAndNewlines)
            if name.isEmpty { return .refused(NBLocalization.text("Type the name of the attribute that says who each person is.")) }
            subject = "attribute:" + name
        }
        switch form.way {
        case "file":
            if let file = form.file {
                if file.data.count > maxMetadataBytes { return .refused(fileRefusal) }
                return .send(["subject_source": subject],
                             file: TeamUploadFile(name: "metadata_file", filename: file.name, mimeType: "application/xml", data: file.data))
            }
            return .send(["metadata_xml": form.xml, "subject_source": subject], file: nil)
        case "hand":
            return .send(["entity_id": form.entityId.trimmingCharacters(in: .whitespacesAndNewlines),
                          "sign_in_url": form.signInURL.trimmingCharacters(in: .whitespacesAndNewlines),
                          "certificate": form.certificate, "subject_source": subject], file: nil)
        default:
            return .send(["metadata_url": form.url.trimmingCharacters(in: .whitespacesAndNewlines), "subject_source": subject], file: nil)
        }
    }

    /// The server's sentence for metadata over 1 MB (contract, metadata_too_large), for a file the app won't send.
    static var fileRefusal: String { NBLocalization.text("That metadata is larger than 1 MB.") }

    static var fileUnreadable: String { NBLocalization.text("That file couldn't be opened.") }

    /// Reads a metadata file the picker gave, never more than one byte past the limit: a larger file is refused and
    /// its bytes are never held.
    static func readMetadataFile(_ url: URL) -> TeamSecurityFileRead {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        if let size = (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize, size > maxMetadataBytes { return .tooLarge }
        guard let handle = try? FileHandle(forReadingFrom: url) else { return .unreadable }
        defer { try? handle.close() }
        let data: Data
        do {
            data = try handle.read(upToCount: maxMetadataBytes + 1) ?? Data()
        } catch {
            return .unreadable
        }
        if data.count > maxMetadataBytes { return .tooLarge }
        return .file(TeamSecurityMetadataFile(name: url.lastPathComponent, data: data))
    }

    /// The SAML form as Change opens it: what was saved, its metadata address's way when it has one, else the file's.
    static func samlForm(_ provider: TeamSecurityProvider) -> TeamSecuritySAMLForm {
        var form = TeamSecuritySAMLForm()
        form.way = provider.providerMetadataURL != nil ? "url" : "file"
        form.url = provider.providerMetadataURL ?? ""
        form.entityId = provider.issuer ?? ""
        form.signInURL = provider.signInURL ?? ""
        form.attribute = subjectAttribute(provider.subjectSource)
        form.subject = form.attribute.isEmpty ? "nameid" : "attribute"
        return form
    }

    /// The attribute a saved subject_source names, or "" for the NameID.
    static func subjectAttribute(_ source: String?) -> String {
        guard let source, source.hasPrefix("attribute:") else { return "" }
        return String(source.dropFirst("attribute:".count))
    }

    // MARK: The test sign in

    /// The test row's state: not tried, worked (with the email the provider gave, and why that email wouldn't let a
    /// teammate join), or didn't work in the server's words. Without a saved provider it says to save one first.
    static func testLines(_ provider: TeamSecurityProvider?, formats: TeamSecurityFormats) -> [TeamSecurityLine] {
        guard let provider, provider.saved else {
            return [.ours(NBLocalization.text("Save your provider's settings before trying them."), tone: TeamNotifyTone.none)]
        }
        let test = provider.test
        if test.state == "worked", let date = test.date {
            var lines: [TeamSecurityLine] = [test.email.map {
                .ours(NBLocalization.text("Worked on %1$@ for %2$@."), [.text(formats.day(date)), .name($0)], tone: .good)
            } ?? .ours(NBLocalization.text("Worked on %@."), [.text(formats.day(date))], tone: .good)]
            if let note = test.emailNote { lines.append(.server(note, tone: .wait)) }
            return lines
        }
        if test.state == "failed", let date = test.date {
            return [test.message.map {
                .ours(NBLocalization.text("Didn't work on %1$@: %2$@"), [.text(formats.day(date)), .text($0)], tone: .bad)
            } ?? .ours(NBLocalization.text("Didn't work on %@."), [.text(formats.day(date))], tone: .bad)]
        }
        return [.ours(NBLocalization.text("Not tried yet."), tone: TeamNotifyTone.none)]
    }

    /// The address "Try it" opens: the owner's, once saved, and only https.
    static func testAddress(_ provider: TeamSecurityProvider?, mode: TeamSecurityMode) -> URL? {
        guard mode.changes, let provider, provider.saved, let address = provider.testURL, let url = URL(string: address),
              url.scheme?.lowercased() == "https", url.host?.isEmpty == false else { return nil }
        return url
    }

    /// Whether the tab still waits on a test sign in it started: at most testWatchSeconds, and until the read carries a
    /// test newer than the one it had when "Try it" was pressed.
    static func testWaiting(_ watch: TeamSecurityWatch?, read: TeamSecurityRead?, now: Date) -> Bool {
        guard let watch else { return false }
        if now.timeIntervalSince(watch.started) > testWatchSeconds { return false }
        guard let date = read?.provider?.test.dateText else { return true }
        return date == watch.before
    }

    // MARK: What each change sends

    static func readRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/sso", parameters: ["team_id": String(teamId)])
    }

    static func request(_ change: TeamSecurityChange, teamId: Int) -> TeamMenuRequest {
        var parameters = ["team_id": String(teamId)]
        switch change {
        case let .addDomain(domain):
            parameters["domain"] = domain
            return TeamMenuRequest(path: "/team/sso/domains/add", parameters: parameters)
        case let .verify(domainId):
            parameters["domain_id"] = String(domainId)
            return TeamMenuRequest(path: "/team/sso/domains/verify", parameters: parameters)
        case let .removeDomain(domainId):
            parameters["domain_id"] = String(domainId)
            return TeamMenuRequest(path: "/team/sso/domains/remove", parameters: parameters)
        case let .chooseProtocol(kind):
            parameters["protocol"] = kind
            return TeamMenuRequest(path: "/team/sso/provider", parameters: parameters)
        case let .saveOIDC(fields):
            parameters.merge(fields) { _, field in field }
            return TeamMenuRequest(path: "/team/sso/oidc", parameters: parameters)
        case let .saveSAML(fields, file):
            parameters.merge(fields) { _, field in field }
            return TeamMenuRequest(path: "/team/sso/saml", parameters: parameters, file: file)
        case .removeProvider:
            return TeamMenuRequest(path: "/team/sso/remove", parameters: parameters)
        case let .joining(on):
            parameters["join_on_sign_in"] = on ? "true" : "false"
            return TeamMenuRequest(path: "/team/sso/joining", parameters: parameters)
        case let .requireSSO(on):
            parameters["on"] = on ? "true" : "false"
            return TeamMenuRequest(path: "/team/sso/require", parameters: parameters)
        case let .sessionDays(days):
            // TeamSecurity.swift: no limit goes as an empty days, never left out, which the server refuses.
            parameters["days"] = days
            return TeamMenuRequest(path: "/team/sso/session_days", parameters: parameters)
        case .scimToken:
            return TeamMenuRequest(path: "/team/sso/scim_token", parameters: parameters)
        case .scimOff:
            return TeamMenuRequest(path: "/team/sso/scim_off", parameters: parameters)
        }
    }

    // MARK: The setup help

    /// The short help for one SAML provider. Product names, menu paths, field names and values stay as the provider
    /// prints them, as values of the sentences around them.
    static func helpSheet(_ provider: String) -> TeamSecurityHelpSheet? {
        func go(_ product: String, _ path: String) -> TeamSecurityLine {
            .ours(NBLocalization.text("In %1$@, go to %2$@."), [.text(product), .text(path)])
        }
        func set(_ field: String, _ value: String, _ other: String? = nil) -> TeamSecurityLine {
            guard let other else { return .ours(NBLocalization.text("Set %1$@ to %2$@."), [.text(field), .text(value)]) }
            return .ours(NBLocalization.text("Set %1$@ to %2$@, or to %3$@."), [.text(field), .text(value), .text(other)])
        }
        typealias Field = TeamSecurityHelpSheet.Field
        switch provider {
        case "okta":
            return TeamSecurityHelpSheet(
                name: "Okta",
                whereLines: [go("Okta", "Applications › Create App Integration › SAML 2.0")],
                fields: [Field(field: "Single sign-on URL", key: "acs_url"), Field(field: "Audience URI (SP Entity ID)", key: "entity_id")],
                settings: [
                    set("Name ID format", "EmailAddress", "Persistent"),
                    set("Application username", "Email", "Okta username"),
                    .ours(NBLocalization.text("Add the attribute statement %1$@ with the value %2$@."), [.text("email"), .text("user.email")]),
                ],
                metadata: [.ours(NBLocalization.text("The metadata URL is on the app's %@ tab. Paste it under \"Metadata URL\" here."),
                                 [.text("Sign On")])])
        case "entra":
            return TeamSecurityHelpSheet(
                name: "Microsoft Entra ID",
                whereLines: [
                    go("Microsoft Entra ID", "Enterprise applications › New application › Create your own › SAML"),
                    .ours(NBLocalization.text("Fill in %@:"), [.text("Basic SAML Configuration")]),
                ],
                fields: [Field(field: "Identifier (Entity ID)", key: "entity_id"), Field(field: "Reply URL", key: "acs_url"),
                         Field(field: "Sign on URL", key: "sign_on_url")],
                settings: [
                    .ours(NBLocalization.text("Under %@, keep the email claim."), [.text("Attributes and Claims")]),
                    .ours(NBLocalization.text("For a value that never changes, add the object ID claim too. Then under \"Who is each person\" here, choose \"An attribute\" and type that claim's name.")),
                ],
                metadata: [.ours(NBLocalization.text("The metadata URL is %@. Paste it under \"Metadata URL\" here."),
                                 [.text("App Federation Metadata Url")])])
        case "google":
            return TeamSecurityHelpSheet(
                name: "Google Workspace",
                whereLines: [go("Google Workspace", "Admin console › Apps › Web and mobile apps › Add custom SAML app")],
                fields: [Field(field: "ACS URL", key: "acs_url"), Field(field: "Entity ID", key: "entity_id"),
                         Field(field: "Start URL", key: "sign_on_url")],
                settings: [set("Name ID format", "EMAIL"), set("Name ID", "Primary email")],
                metadata: [
                    .ours(NBLocalization.text("Google offers a metadata file, not an address. Download it and choose it under \"Metadata file\" here.")),
                    .ours(NBLocalization.text("Then turn the app on for the people who should use it.")),
                ])
        case "onelogin":
            return TeamSecurityHelpSheet(
                name: "OneLogin",
                whereLines: [go("OneLogin", "Applications › SAML Custom Connector (Advanced)")],
                fields: [
                    Field(field: "Audience (EntityID)", key: "entity_id"), Field(field: "Recipient", key: "acs_url"),
                    Field(field: "ACS (Consumer) URL", key: "acs_url"), Field(field: "ACS URL Validator", key: "acs_url_pattern"),
                    Field(field: "Login URL", key: "sign_on_url"),
                ],
                settings: [set("SAML signature element", "Both", "Assertion")],
                metadata: [.ours(NBLocalization.text("The metadata URL is %1$@ on the %2$@ tab. Paste it under \"Metadata URL\" here."),
                                 [.text("Issuer URL"), .text("SSO")])])
        default:
            return scimHelpSheet(provider)
        }
    }
}
