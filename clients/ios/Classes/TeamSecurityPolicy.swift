//
//  TeamSecurityPolicy.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamSecurityPolicy.swift: the rules of the Security tab's second half (TeamSecurityPolicyView.swift), kept apart from
/// its drawing so NewsBlurTests/TeamSecurityTests.swift can check them: who joins at their first sign in, whether the team
/// requires single sign-on, how long teammates stay signed in, and SCIM provisioning, each as GET /team/sso sends it
/// (the single sign-on client contract: "GET /team/sso gains joining", "require_sso", "session_length" and "scim").
/// The rules and the words are the web's (media/js/newsblur/common/team_security.js joining_view, require_view,
/// session_days, days_words, session_line, scim_lines, scim_people and token_stays). Every amount and count the server
/// words is shown as it was sent; the app works out and formats none of them.

// MARK: - The read

extension TeamSecurityRead {
    /// A boolean the server sent, or nil for anything else, so a missing switch is never guessed.
    static func flag(_ value: Any?) -> Bool? {
        guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
        return number.boolValue
    }

    /// A whole number of zero or more the server sent, or nil for null, a boolean, a fraction or anything else.
    static func whole(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue >= 0, number.doubleValue == number.doubleValue.rounded(),
              number.doubleValue <= Double(Int32.max) else { return nil }
        return number.intValue
    }

    /// A person's username, from {"user_id", "username"}, or nil for nobody.
    static func username(_ value: Any?) -> String? {
        text((value as? [String: Any])?["username"])
    }

    /// The message of a refusal the read carries ({"reason", "message"}), or nil.
    static func refusalText(_ value: Any?) -> String? {
        text((value as? [String: Any])?["message"])
    }
}

/// Who joins at their first sign in (contract, "GET /team/sso gains joining"). The sentences that hold amounts are the
/// owner's alone and are shown exactly as sent.
struct TeamSecurityJoining: Equatable {
    let on: Bool
    /// The team's maximum size, owner included.
    let seatLimit: Int?
    /// What joiners cost, in the server's words (the owner's alone).
    let message: String?
    /// The question before turning it on, in the server's words (the owner's alone).
    let confirmMessage: String?

    /// nil, and the group left out, unless the switch's own value is a boolean.
    init?(json: Any?) {
        guard let joining = json as? [String: Any], let on = TeamSecurityRead.flag(joining["join_on_sign_in"]) else { return nil }
        self.on = on
        seatLimit = TeamSecurityRead.whole(joining["seat_limit"])
        message = TeamSecurityRead.text(joining["message"])
        confirmMessage = TeamSecurityRead.text(joining["confirm_message"])
    }
}

/// Whether the team requires single sign-on (contract, "GET /team/sso gains require_sso"). Everything but on is the
/// owner's alone.
struct TeamSecurityRequire: Equatable {
    let on: Bool
    let since: Date?
    let by: String?
    let covered: Int?
    let unlinked: Int?
    let canTurnOn: Bool
    /// Why it can't be turned on now, each in the server's words, in the order sent.
    let reasons: [String]
    let needsTest: Bool
    let needsTestMessage: String?
    let confirmMessage: String?
    let offConfirmMessage: String?

    init?(json: Any?) {
        guard let require = json as? [String: Any], let on = TeamSecurityRead.flag(require["on"]) else { return nil }
        self.on = on
        since = TeamDialogDates.parse(require["since"])
        by = TeamSecurityRead.username(require["by"])
        covered = TeamSecurityRead.whole(require["covered"])
        unlinked = TeamSecurityRead.whole(require["unlinked"])
        canTurnOn = TeamSecurityRead.flag(require["can_turn_on"]) == true
        reasons = (require["reasons"] as? [Any] ?? []).compactMap(TeamSecurityRead.refusalText)
        needsTest = TeamSecurityRead.flag(require["needs_test"]) == true
        needsTestMessage = TeamSecurityRead.text(require["needs_test_message"])
        confirmMessage = TeamSecurityRead.text(require["confirm_message"])
        offConfirmMessage = TeamSecurityRead.text(require["off_confirm_message"])
    }
}

/// How long teammates stay signed in (contract, "GET /team/sso gains session_length").
struct TeamSecuritySessions: Equatable {
    /// The limit in days, or nil for no limit.
    let days: Int?
    let minDays: Int?
    let maxDays: Int?
    /// The owner may set it now: the server says so and sent the range to check it against.
    let canChange: Bool
    let hint: String?
    /// Why it can't be set yet, in the server's words (no_connection, before a protocol is chosen).
    let refusal: String?

    /// nil, and the group left out, unless days is null (no limit) or a whole number of one or more.
    init?(json: Any?) {
        guard let session = json as? [String: Any] else { return nil }
        if session["days"] is NSNull {
            days = nil
        } else if let days = TeamSecurityRead.whole(session["days"]), days >= 1 {
            self.days = days
        } else {
            return nil
        }
        minDays = TeamSecurityRead.whole(session["min_days"])
        maxDays = TeamSecurityRead.whole(session["max_days"])
        canChange = TeamSecurityRead.flag(session["can_change"]) == true && minDays != nil && maxDays != nil
        hint = TeamSecurityRead.text(session["hint"])
        refusal = TeamSecurityRead.refusalText(session["refusal"])
    }
}

/// SCIM provisioning (contract, "GET /team/sso gains scim"), which the server sends the owner alone; a manager reads
/// null. The token itself is never in a read.
struct TeamSecurityScim: Equatable {
    let on: Bool
    /// The token's last four characters.
    let tokenHint: String?
    let tokenDate: Date?
    let tokenBy: String?
    /// When the provider last sent a request.
    let lastRequest: Date?
    let baseURL: String?
    let people: Int
    let signedIn: Int
    let canChange: Bool
    /// Why no token can be made yet, in the server's words (provider_not_saved).
    let refusal: String?

    init?(json: Any?) {
        guard let scim = json as? [String: Any], let on = TeamSecurityRead.flag(scim["on"]) else { return nil }
        self.on = on
        tokenHint = TeamSecurityRead.text(scim["token_hint"])
        tokenDate = TeamDialogDates.parse(scim["token_date"])
        tokenBy = TeamSecurityRead.username(scim["token_by"])
        lastRequest = TeamDialogDates.parse(scim["last_request_date"])
        baseURL = TeamSecurityRead.text(scim["base_url"])
        people = TeamSecurityRead.whole(scim["people"]) ?? 0
        signedIn = TeamSecurityRead.whole(scim["signed_in"]) ?? 0
        canChange = TeamSecurityRead.flag(scim["can_change"]) == true
        refusal = TeamSecurityRead.refusalText(scim["refusal"])
    }
}

// MARK: - What the groups say

/// The Joining group (team_security.js joining_view): the switch as shown, the hint for it, and what follows it.
struct TeamSecurityJoiningView: Equatable {
    let on: Bool
    let hint: String
    let lines: [TeamSecurityLine]
    /// "Change the maximum size", which goes to Billing: the owner's, with the server's sentence about cost.
    let changeSize: Bool
}

/// The Require single sign-on group (team_security.js require_view).
struct TeamSecurityRequireView: Equatable {
    let on: Bool
    let canTurnOn: Bool
    /// The things to do first, while it is off and can't be turned on.
    let reasons: [TeamSecurityLine]
    let lines: [TeamSecurityLine]
}

/// What the session length field sends, or the sentence it is refused with in the app, never sent.
enum TeamSecurityDaysChoice: Equatable {
    case send(String)
    case refused(String)
}

extension TeamSecurityRules {
    /// The SCIM setup help's providers (team_security.js SCIM_HELP_PROVIDERS).
    static let scimHelpProviders = ["scim_okta", "scim_entra"]

    // MARK: Joining

    /// The owner reads the server's own sentence about cost, which holds every amount, and the way to the maximum size;
    /// anyone else reads the maximum size alone. pending is a choice whose change is still out, shown meanwhile.
    static func joiningView(_ joining: TeamSecurityJoining, owner: Bool, pending: Bool?, teamName: String) -> TeamSecurityJoiningView {
        let on = pending ?? joining.on
        var lines: [TeamSecurityLine] = []
        let priced = owner && joining.message != nil
        if priced, let message = joining.message {
            lines.append(.server(message))
        } else if let limit = joining.seatLimit, limit > 0 {
            lines.append(.ours(NBLocalization.text("Your team's maximum size is %@."), [.count(limit)]))
        }
        let hint = on ? String(format: NBLocalization.text("Anyone your provider signs in with an address on a verified domain joins %@."), teamName) :
            NBLocalization.text("Only people you invite, or people your directory adds, join when they sign in.")
        return TeamSecurityJoiningView(on: on, hint: hint, lines: lines, changeSize: priced)
    }

    // MARK: Require single sign-on

    /// While it is off and the server says it can't turn on, the reasons it gave are the things to do first, in its
    /// order. Once it is on, the owner reads since when and by whom, how many teammates it covers, how many of them
    /// haven't signed in through the provider yet, and the server's caution when the provider needs a new test. Anyone
    /// else reads only whether it is on.
    static func requireView(_ require: TeamSecurityRequire, owner: Bool, pending: Bool?,
                            formats: TeamSecurityFormats) -> TeamSecurityRequireView {
        var lines: [TeamSecurityLine] = []
        if require.on, owner {
            if let since = require.since {
                lines.append(require.by.map {
                    .ours(NBLocalization.text("On since %1$@, turned on by %2$@."), [.text(formats.day(since)), .name($0)])
                } ?? .ours(NBLocalization.text("On since %@."), [.text(formats.day(since))]))
            }
            if let covered = require.covered {
                lines.append(.ours(NBLocalization.text("It covers %@ teammates."), [.count(covered)]))
            }
            if let unlinked = require.unlinked, unlinked > 0 {
                lines.append(.ours(NBLocalization.text("%@ of them haven't signed in through this provider yet."), [.count(unlinked)]))
            }
            if require.needsTest, let message = require.needsTestMessage {
                lines.append(.server(message, tone: .wait))
            }
        }
        let canTurnOn = owner && !require.on && require.canTurnOn
        let reasons = owner && !require.on && !canTurnOn ? require.reasons.map { TeamSecurityLine.server($0, tone: .wait) } : []
        return TeamSecurityRequireView(on: pending ?? require.on, canTurnOn: canTurnOn, reasons: reasons, lines: lines)
    }

    // MARK: Sessions

    /// Digits typed on an Arabic or Persian keyboard, as the digits they are.
    static func westernDigits(_ text: String) -> String {
        String(text.unicodeScalars.map { scalar -> Character in
            switch scalar.value {
            case 0x0660...0x0669: return Character(String(scalar.value - 0x0660))
            case 0x06F0...0x06F9: return Character(String(scalar.value - 0x06F0))
            default: return Character(scalar)
            }
        })
    }

    /// A whole number of ASCII digits, or nil.
    private static func typedDays(_ text: String) -> Int? {
        let typed = westernDigits(text).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !typed.isEmpty, typed.unicodeScalars.allSatisfy({ $0.value >= 0x30 && $0.value <= 0x39 }) else { return nil }
        return Int(typed)
    }

    /// What the field sends (contract, POST /team/sso/session_days): an empty days for no limit, never left out, since
    /// the server refuses a missing one; a whole number from min to max; anything else is refused here in the server's
    /// own words and never sent.
    static func sessionDays(_ text: String, min: Int, max: Int) -> TeamSecurityDaysChoice {
        if westernDigits(text).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return .send("") }
        if let days = typedDays(text), days >= min, days <= max { return .send(String(days)) }
        return .refused(String(format: NBLocalization.text("Type a whole number of days from %1$@ to %2$@, or leave it empty for no limit."),
                               String(min), String(max)))
    }

    /// The saved limit as the field shows it: its number, or empty for no limit.
    static func daysText(_ sessions: TeamSecuritySessions) -> String {
        sessions.days.map(String.init) ?? ""
    }

    /// The words around the field, "[30] days": one sentence in every language, split where the field goes and worded
    /// for the number in it. Empty, or not a whole number, reads as no number.
    static func daysWords(_ text: String) -> (before: String, after: String) {
        let marker = "\u{E002}"
        let count = typedDays(text) ?? 0
        let message = TeamReadStatus.plural(NBLocalization.text("%1$@ days"), [marker, NSNumber(value: count)])
        guard let at = message.range(of: marker) else { return ("", message) }
        return (String(message[..<at.lowerBound]), String(message[at.upperBound...]))
    }

    /// How long teammates stay signed in, as a sentence: a manager's whole row, and an ended plan's.
    static func sessionLine(_ days: Int?) -> TeamSecurityLine {
        guard let days else { return .ours(NBLocalization.text("Teammates stay signed in until they sign out.")) }
        return .ours(NBLocalization.text("Teammates are signed out after %@ days."), [.count(days)])
    }

    /// Whether the days can be typed in and saved: the owner, while the server takes them and no change of them is out.
    static func daysOpen(_ sessions: TeamSecuritySessions, mode: TeamSecurityMode, busy: Bool) -> Bool {
        mode.changes && sessions.canChange && sessions.refusal == nil && !busy
    }

    // MARK: SCIM

    /// SCIM is the owner's alone: a manager's read has none, and a manager's tab has no such group.
    static func scimShown(_ read: TeamSecurityRead?, role: String) -> Bool {
        read?.scim != nil && role == "owner"
    }

    /// Off, or on with when and by whom its token was made and the token's last four characters, then when the provider
    /// last sent a request, as the dialog says how long ago. Without the token's date or its hint the line says only
    /// "On.", never a sentence with a gap where a value should be.
    static func scimLines(_ scim: TeamSecurityScim, now: Date, formats: TeamSecurityFormats) -> [TeamSecurityLine] {
        guard scim.on else { return [.ours(NBLocalization.text("Off."))] }
        var lines: [TeamSecurityLine]
        if let date = scim.tokenDate, let hint = scim.tokenHint {
            let made = formats.day(date)
            lines = [scim.tokenBy.map {
                .ours(NBLocalization.text("On. Token made %1$@ by %2$@, ends in %3$@."), [.text(made), .name($0), .text(hint)])
            } ?? .ours(NBLocalization.text("On. Token made %1$@, ends in %2$@."), [.text(made), .text(hint)])]
        } else {
            lines = [.ours(NBLocalization.text("On."))]
        }
        lines.append(scim.lastRequest.map {
            .ours(NBLocalization.text("Last used %@."), [.text(TeamReadStatus.relativeTime(Int(now.timeIntervalSince($0))))])
        } ?? .ours(NBLocalization.text("Not used yet.")))
        return lines
    }

    /// How many people the directory sent and how many of them have signed in, or nil while it has sent nobody.
    static func scimPeople(_ scim: TeamSecurityScim) -> TeamSecurityLine? {
        guard scim.people > 0 else { return nil }
        return .ours(NBLocalization.text("%1$@ people from your directory, %2$@ signed in."), [.count(scim.people), .count(scim.signedIn)])
    }

    /// Whether "Make a token" or "Make a new token" can be pressed.
    static func scimTokenOpen(_ scim: TeamSecurityScim, mode: TeamSecurityMode, busy: Set<String>) -> Bool {
        mode.changes && scim.canChange && scim.refusal == nil && !busy.contains(TeamSecurityChange.scimToken.key) &&
            !busy.contains(TeamSecurityChange.scimOff.key)
    }

    /// Whether an open token's sheet stays once the tab keeps this read (team_security.js token_stays). A read holds no
    /// token, so one that comes while the sheet is open, in any order with other answers, leaves it open while it says
    /// SCIM is on and the reader can still change things, the one mode the sheet is drawn in. One that says SCIM is
    /// off, carries no scim, or leaves the reader unable to change things (the plan ended, the Premium Team preview, a
    /// manager) closes it, so the token is never held without its sheet.
    static func tokenStays(_ read: TeamSecurityRead, mode: TeamSecurityMode) -> Bool {
        read.scim?.on == true && mode.changes
    }

    /// What the token's row says where it shows a refusal (team_security.js token_notices): the server's reason no
    /// token can be made yet, and, while missed (TeamSecurityModel.tokenMissed), that a new token was made the app
    /// never showed, so the one before it has stopped working.
    static func tokenNotices(_ scim: TeamSecurityScim, missed: Bool) -> [TeamSecurityLine] {
        var lines: [TeamSecurityLine] = []
        if let refusal = scim.refusal { lines.append(.server(refusal, tone: .wait)) }
        if missed {
            lines.append(.ours(NBLocalization.text("A new token was made but wasn't shown, and the one before it has stopped working. Make a new token to copy one."),
                               tone: .wait))
        }
        return lines
    }

    /// Whether a kept read shows a token made since a token request the app never heard back from
    /// (team_security.js token_made_since): SCIM on with a token hint other than the one the tab showed as that request
    /// went out ("" when SCIM was off). The same hint, none, or SCIM off: no token was made.
    static func tokenMadeSince(_ hintBefore: String, read: TeamSecurityRead) -> Bool {
        guard let scim = read.scim, scim.on, let hint = scim.tokenHint, !hint.isEmpty else { return false }
        return hint != hintBefore
    }

    // MARK: The setup help

    /// Whether a setup help sheet can stay open with this read: the SAML help while a SAML provider is chosen, the SCIM
    /// help while the owner's SCIM group is drawn, neither in the Premium Team preview.
    static func helpOpen(_ provider: String, read: TeamSecurityRead, mode: TeamSecurityMode, role: String) -> Bool {
        if mode.disabled { return false }
        if scimHelpProviders.contains(provider) { return scimShown(read, role: role) }
        return read.provider?.kind == "saml"
    }

    /// The value a help sheet's field takes: NewsBlur's SAML detail, or for SCIM the base URL.
    static func helpValue(_ read: TeamSecurityRead?, sheet: TeamSecurityHelpSheet, key: String) -> String? {
        guard sheet.scim else { return read?.provider?.details[key] }
        return key == "base_url" ? read?.scim?.baseURL : nil
    }

    static func helpCopy(_ sheet: TeamSecurityHelpSheet, key: String) -> TeamSecurityCopy {
        sheet.scim ? .scimBaseURL : .detail(key)
    }

    /// SCIM at Okta and Microsoft Entra ID (contract, SCIM "Setting it up at the provider"; team_security.js scim_okta
    /// and scim_entra): where the base URL goes, where the token goes, what to turn on, that the unique identifier must
    /// be the person's work email, and to turn group provisioning off. Names, paths and values stay as the provider
    /// prints them, as values of the sentences around them.
    static func scimHelpSheet(_ provider: String) -> TeamSecurityHelpSheet? {
        func openApp(_ product: String, _ place: String, _ path: String) -> TeamSecurityLine {
            .ours(NBLocalization.text("In %1$@, open the app you made for NewsBlur under %2$@, then go to %3$@."),
                  [.text(product), .text(place), .text(path)])
        }
        func set(_ field: String, _ value: String) -> TeamSecurityLine {
            .ours(NBLocalization.text("Set %1$@ to %2$@."), [.text(field), .text(value)])
        }
        let workEmail = TeamSecurityLine.ours(NBLocalization.text("Each person's %@ must be their work email, the address they sign in with, since that is how NewsBlur finds their account."),
                                              [.text("userName")])
        typealias Field = TeamSecurityHelpSheet.Field
        switch provider {
        case "scim_okta":
            return TeamSecurityHelpSheet(
                name: "Okta",
                whereLines: [
                    openApp("Okta", "Applications", "General › App Settings"),
                    .ours(NBLocalization.text("Turn on %@, then save."), [.text("Enable SCIM provisioning")]),
                    .ours(NBLocalization.text("Then go to %@."), [.text("Provisioning › Integration")]),
                ],
                fields: [Field(field: "SCIM connector base URL", key: "base_url")],
                settings: [
                    set("Unique identifier field for users", "userName"),
                    .ours(NBLocalization.text("Under %1$@, turn on %2$@ and %3$@, and leave %4$@ off."),
                          [.text("Supported provisioning actions"), .text("Push New Users"), .text("Push Profile Updates"), .text("Push Groups")]),
                    set("Authentication Mode", "HTTP Header"),
                    .ours(NBLocalization.text("Paste your SCIM token into %@, then save."), [.text("Authorization")]),
                    .ours(NBLocalization.text("Then go to %1$@ and turn on %2$@, %3$@ and %4$@."),
                          [.text("Provisioning › To App"), .text("Create Users"), .text("Update User Attributes"), .text("Deactivate Users")]),
                ],
                metadata: [
                    workEmail,
                    .ours(NBLocalization.text("On the %1$@ tab, set %2$@ to %3$@."), [.text("Sign On"), .text("Application username format"), .text("Email")]),
                ],
                scim: true)
        case "scim_entra":
            return TeamSecurityHelpSheet(
                name: "Microsoft Entra ID",
                whereLines: [openApp("Microsoft Entra ID", "Enterprise applications", "Provisioning"), set("Provisioning Mode", "Automatic")],
                fields: [Field(field: "Tenant URL", key: "base_url")],
                settings: [
                    .ours(NBLocalization.text("Paste your SCIM token into %1$@, then press %2$@."), [.text("Secret Token"), .text("Test Connection")]),
                    .ours(NBLocalization.text("Under %1$@, turn off %2$@."), [.text("Mappings"), .text("Provision Microsoft Entra ID Groups")]),
                    set("Provisioning Status", "On"),
                ],
                metadata: [
                    workEmail,
                    .ours(NBLocalization.text("If a person's %1$@ isn't their work email, map %2$@ to %3$@ instead."),
                          [.text("userPrincipalName"), .text("userName"), .text("mail")]),
                ],
                scim: true)
        default:
            return nil
        }
    }
}
