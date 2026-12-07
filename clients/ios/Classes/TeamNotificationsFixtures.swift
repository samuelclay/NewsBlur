//
//  TeamNotificationsFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

#if targetEnvironment(simulator)
/// TeamNotificationsFixtures.swift: simulator builds only, with the user default team_notify_fixture set
/// (TeamBillingFixtures.requests). GET /team/ is read from the server as always; the Notifications tab's listing and
/// checkup are answers in the contract's shapes made from the team's own members, so every kind of teammate can be looked
/// at without changing any account: one reached everywhere, one with nothing sent lately, one whose browser is blocked and
/// who turned a rule off and dropped a channel, one with phone notifications off in the device's settings and today's
/// emails used, and one away 90 days with a reason this app doesn't know. Devices come on every row for the owner and
/// managers, and on a member's own row alone. A test is never sent: POST /team/notifications/test answers in the
/// fixture's state, "compose" or "coming" (results arriving), "done" (settled, with every kind of line), "skipped" (done,
/// with a teammate skipped at their limit) or "refused" (too soon, with when to try again), and GET
/// /team/notifications/test answers to match. Every other change the dialog would send gets no answer, so nothing is sent.
@MainActor final class TeamNotifyFixtureRequests: TeamRequesting {
    let state: String
    private let server = AppTeamRequests()
    private var members: [[String: Any]] = []
    private var role = "member"
    private var sent: [[String: Any]] = []
    private var sentAt = Date()

    init(state: String) {
        self.state = state
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        if state.hasPrefix("editor") { return editorGet(trimmed, path, parameters, done: done) }
        switch trimmed {
        case "/team/notifications": return answer(done, listing())
        case "/team/notifications/checkup": return answer(done, checkup())
        case "/team/notifications/test": return answer(done, result())
        default: break
        }
        server.get(path, parameters) { [weak self] response in
            if trimmed == "/team", let team = (response as? [String: Any])?["team"] as? [String: Any] {
                self?.members = team["members"] as? [[String: Any]] ?? []
                self?.role = team["role"] as? String ?? "member"
            }
            done(response)
        }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        post(path, parameters, lists: [:], done: done)
    }

    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        if state.hasPrefix("editor") { return editorPost(path, parameters, lists: lists, done: done) }
        guard path.hasPrefix("/team/notifications/test") else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(nil) }
            return
        }
        if state == "refused" {
            return answer(done, ["code": -1, "reason": "test_too_soon", "message": "You sent a test notification less than 5 minutes ago.",
                                 "retry_date": Self.date(Date().addingTimeInterval(4 * 60))])
        }
        let ids = Set((lists["user_ids"] ?? []).compactMap { Int($0) })
        let everyone = parameters["everyone"] != nil
        var chosen = members.filter { everyone || ids.contains(TeamReadStatus.intValue($0["user_id"]) ?? -1) }
        var skipped: [[String: Any]] = []
        if state == "skipped", chosen.count > 1, let last = chosen.popLast() {
            skipped = [["user_id": last["user_id"] ?? NSNull(), "username": last["username"] ?? NSNull(), "reason": "test_recipient_limit",
                        "retry_date": Self.date(Date().addingTimeInterval(50 * 60)),
                        "message": "\(last["username"] as? String ?? "") has had 5 test notifications in the last hour."]]
        }
        sent = chosen
        sentAt = Date()
        answer(done, ["code": 1, "test_id": 9001, "everyone": everyone,
                      "sent": chosen.map { ["user_id": $0["user_id"] ?? NSNull(), "username": $0["username"] ?? NSNull()] },
                      "skipped": skipped])
    }

    private func answer(_ done: @escaping (Any?) -> Void, _ response: [String: Any]) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { done(response) }
    }

    static func date(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss'Z'"
        return formatter.string(from: date)
    }

    private func ago(_ seconds: TimeInterval) -> String { Self.date(Date().addingTimeInterval(-seconds)) }

    /// A value, or JSON's null.
    private func value(_ value: Any?) -> Any { value ?? NSNull() }

    private func who(_ index: Int) -> Any {
        guard members.indices.contains(index) else { return NSNull() }
        return ["user_id": members[index]["user_id"] ?? NSNull(), "username": members[index]["username"] ?? NSNull()]
    }

    // MARK: The listing

    private func listing() -> [String: Any] {
        func rule(_ id: Int, _ place: [String: Any], _ trigger: String, audience: String = "everyone", phone: Bool, browser: Bool,
                  email: Bool, frequency: String, required: Bool, by: Int, changedBy: Int? = nil) -> [String: Any] {
            ["rule_id": id, "place": place, "trigger": trigger, "audience": audience, "user_ids": [Int](), "phone": phone,
             "browser": browser, "email": email, "frequency": frequency, "required": required,
             "required_by": value(required ? who(by) : nil), "required_date": value(required ? ago(3 * 3600) : nil),
             "set_by": who(by), "set_date": ago(9 * 86400), "changed_by": value(changedBy.map(who)),
             "changed_date": value(changedBy == nil ? nil : ago(2 * 3600)), "channel_ids": [Int](), "reaches_you": true, "choice": NSNull()]
        }
        let limits: [String: Any] = [
            "notify_hourly_limit": ["value": 30, "default": 20, "least": 5, "most": 40],
            "notify_fetch_limit": ["value": 3, "default": 3, "least": 1, "most": 6],
            "channel_hourly_limit": ["value": 60, "default": 60, "least": 10, "most": 120],
            "channel_fetch_limit": ["value": 10, "default": 10, "least": 1, "most": 20],
            "source_hourly_limit": ["value": 12, "default": 12, "least": 3, "most": 24],
        ]
        return ["code": 1, "rules": [
            rule(901, ["kind": "folder", "folder_id": 31, "folder_path": ["Courts"]], "focus", phone: true, browser: true, email: false,
                 frequency: "immediately", required: false, by: 0, changedBy: 1),
            rule(902, ["kind": "folder", "folder_id": 32, "folder_path": ["City Hall"]], "every", phone: true, browser: false, email: false,
                 frequency: "hour_1", required: true, by: 0),
            rule(903, ["kind": "folder", "folder_id": 33, "folder_path": ["Port and Shipping"]], "every", phone: false, browser: true,
                 email: false, frequency: "hour_6", required: false, by: 0),
            rule(904, ["kind": "site", "feed_id": 4512, "feed_title": "Bayport Ledger", "folder_ids": [33]], "every",
                 audience: "assigned", phone: false, browser: false, email: true, frequency: "hour_24", required: false, by: 1),
        ], "limits": limits, "limits_changed_by": who(0), "limits_changed_date": ago(2 * 86400), "can_set_limits": role == "owner"]
    }

    // MARK: The checkup

    private func checkup() -> [String: Any] {
        let ok: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": ago(3600)]
        let emailOk: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": NSNull()]
        func health(_ state: String, _ reason: String, _ asOf: String? = nil) -> [String: Any] {
            ["state": state, "reason": reason, "as_of": value(asOf)]
        }
        func reached(_ channels: [String: Any], dropped: [String] = []) -> [String: Any] {
            let states = channels.values.compactMap { ($0 as? [String: Any])?["state"] as? String }
            let state = states.contains("ok") ? "ok" : states.contains("warning") ? "warning" : states.isEmpty ? nil : "problem"
            return ["cell": "reached", "state": value(state), "channels": channels, "dropped": dropped]
        }
        let kinds: [(channels: [String: Any], cells: [String: Any], devices: [[String: Any]])] = [
            (["phone": ok, "browser": ok, "email": emailOk],
             ["901": reached(["phone": ok, "browser": ok]), "902": reached(["phone": ok]), "903": reached(["browser": ok]),
              "904": reached(["email": emailOk])],
             [["platform": "ios", "name": "iPhone 17", "state": "ok", "reason": NSNull(), "reported_date": ago(7200), "reached_date": ago(3600)],
              ["platform": "web", "name": "Safari", "state": "ok", "reason": NSNull(), "reported_date": ago(86400), "reached_date": ago(5000)]]),
            (["phone": health("warning", "nothing_delivered_yet", ago(6 * 86400)), "browser": ok, "email": emailOk],
             ["901": reached(["phone": health("warning", "nothing_delivered_yet", ago(6 * 86400)), "browser": ok]),
              "902": reached(["phone": health("warning", "nothing_delivered_yet", ago(6 * 86400))]), "903": reached(["browser": ok]),
              "904": ["cell": "not_included"]],
             [["platform": "android", "name": "Pixel 8", "state": "warning", "reason": "nothing_delivered_yet",
               "reported_date": ago(6 * 86400), "reached_date": NSNull()]]),
            (["phone": ok, "browser": health("problem", "permission_denied", ago(86400)), "email": emailOk],
             ["901": ["cell": "turned_off"], "902": reached(["phone": ok]),
              "903": reached(["browser": health("problem", "permission_denied", ago(86400))]),
              "904": reached([:], dropped: ["email"])],
             [["platform": "ios", "name": "iPad", "state": "ok", "reason": NSNull(), "reported_date": ago(3 * 86400), "reached_date": ago(86400)],
              ["platform": "web", "name": "Firefox", "state": "problem", "reason": "permission_denied", "reported_date": ago(86400),
               "reached_date": NSNull()]]),
            (["phone": health("problem", "permission_denied", ago(2 * 86400)), "browser": ok, "email": health("problem", "email_limit_reached")],
             ["901": reached(["phone": health("problem", "permission_denied", ago(2 * 86400)), "browser": ok]),
              "902": reached(["phone": health("problem", "permission_denied", ago(2 * 86400))]), "903": ["cell": "not_seeing"],
              "904": reached(["email": health("problem", "email_limit_reached")])],
             [["platform": "ios", "name": "iPhone 16e", "state": "problem", "reason": "permission_denied", "reported_date": ago(2 * 86400),
               "reached_date": ago(20 * 86400)]]),
            (["phone": health("problem", "not_seen_90_days", ago(120 * 86400)), "browser": health("problem", "no_device"),
              "email": health("problem", "a_reason_from_a_newer_server")],
             ["901": ["cell": "not_covered"], "902": reached(["phone": health("problem", "not_seen_90_days", ago(120 * 86400))]),
              "903": reached(["browser": health("problem", "no_device")]), "904": ["cell": "a_cell_from_a_newer_server"]],
             []),
        ]
        let viewer = NewsBlurAppDelegate.shared?.activeUsername
        let people: [[String: Any]] = members.enumerated().map { index, member in
            let kind = kinds[index % kinds.count]
            var person: [String: Any] = ["user_id": member["user_id"] ?? NSNull(), "username": member["username"] ?? NSNull(),
                                         "role": member["role"] ?? "member", "channels": kind.channels, "cells": kind.cells]
            if role != "member" || member["username"] as? String == viewer { person["devices"] = kind.devices }
            return person
        }
        return ["code": 1, "people": people]
    }

    // MARK: A test's results

    private func result() -> [String: Any] {
        let created = Self.date(sentAt)
        func line(_ outcome: String?, sent: TimeInterval? = nil, acked: TimeInterval? = nil, shown: Bool? = nil) -> [String: Any] {
            ["outcome": value(outcome), "sent_date": value(sent.map { Self.date(sentAt.addingTimeInterval($0)) }),
             "acked_date": value(acked.map { Self.date(sentAt.addingTimeInterval($0)) }), "shown": value(shown)]
        }
        let settled = state != "coming" && state != "compose"
        if settled { sentAt = Date().addingTimeInterval(-3 * 60) }
        let recipients: [[String: Any]] = sent.enumerated().map { index, member in
            var recipient: [String: Any] = ["user_id": member["user_id"] ?? NSNull(), "username": member["username"] ?? NSNull(),
                                            "started": !(index == 0 && !settled)]
            let phone: [String: Any]
            let browser: [String: Any]
            let email: [String: Any]
            switch index % 4 {
            case 0:
                phone = line("accepted", sent: 1, acked: settled ? 4 : nil, shown: settled ? true : nil)
                browser = line(nil)
                email = line("accepted", sent: 2)
            case 1:
                phone = line("accepted", sent: 1)
                browser = line("refused:500", sent: 1)
                email = line("skipped:limit")
            case 2:
                phone = line("accepted", sent: 1, acked: settled ? 6 : nil, shown: settled ? false : nil)
                browser = line(settled ? "refused:410" : "sending")
                email = line("accepted", sent: 2, acked: settled ? 40 : nil, shown: settled ? true : nil)
            default:
                phone = line("skipped:no_push")
                browser = line("accepted", sent: 1)
                email = line("skipped:no_address")
            }
            recipient["channels"] = ["phone": phone, "browser": browser, "email": email]
            if role != "member" {
                let device: [String: Any] = ["channel": "phone", "platform": index % 2 == 0 ? "ios" : "android",
                                             "name": index % 2 == 0 ? "iPhone 17" : "Pixel 8"]
                recipient["devices"] = [device.merging(phone) { $1 }]
            }
            return recipient
        }
        return ["code": 1, "test": ["test_id": 9001, "sender": who(0), "everyone": false, "created_date": created,
                                    "recipients": recipients]]
    }

    // MARK: The rule editor (TeamRuleEditorView.swift)

    /// With team_notify_fixture "editor..." every read is the server's, and the rules and checkup are the server's
    /// with this fixture's changes laid on them; no change to a rule is ever sent. "editor" answers a rule change by
    /// laying it on the listing here; "editor-email" shows Courts with Email on; "editor-chosen" shows Courts for two
    /// chosen teammates; "editor-refused" refuses every change with the server's words; "editor-reach" shows a
    /// checkup where Courts misses teammates, one turned it off and one dropped a channel; "editor-two-folders" puts
    /// Courts' first site in City Hall too, so its own level says a rule there replaces both folders' rules for it;
    /// "editor-read-only" reads the Folders listing as a member of a team whose members don't edit folders.
    private func editorGet(_ trimmed: String, _ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        server.get(path, parameters) { [weak self] response in
            guard let self, var answer = response as? [String: Any] else { return done(response) }
            if trimmed == "/team" {
                self.members = (answer["team"] as? [String: Any])?["members"] as? [[String: Any]] ?? []
            } else if trimmed == "/team/folders" {
                if self.state == "editor-two-folders" { answer = self.editorTwoFolders(answer) }
                if self.state == "editor-read-only" { answer["can_edit"] = false }
            } else if trimmed == "/team/notifications" {
                answer["rules"] = (answer["rules"] as? [[String: Any]] ?? []).map(self.editorRule)
            } else if trimmed == "/team/notifications/checkup", self.state == "editor-reach" {
                // TeamNotificationsFixtures.swift: Courts' rule id is the server's, read from its listing.
                return self.server.get("/team/notifications", parameters) { listing in
                    let rules = (listing as? [String: Any])?["rules"] as? [[String: Any]] ?? []
                    let courts = rules.first { (($0["place"] as? [String: Any])?["folder_path"] as? [String]) == ["Courts"] }
                    done(self.editorReach(answer, courts: TeamReadStatus.intValue(courts?["rule_id"])))
                }
            }
            done(answer)
        }
    }

    /// The Folders listing with Courts' first site in City Hall as well, each folder's row naming the other in also_in.
    private func editorTwoFolders(_ answer: [String: Any]) -> [String: Any] {
        var answer = answer
        var folders = answer["folders"] as? [[String: Any]] ?? []
        guard let courts = folders.firstIndex(where: { ($0["path"] as? [String]) == ["Courts"] }),
              let cityHall = folders.firstIndex(where: { ($0["path"] as? [String]) == ["City Hall"] }),
              var courtsSites = folders[courts]["sites"] as? [[String: Any]], !courtsSites.isEmpty else { return answer }
        courtsSites[0]["also_in"] = [folders[cityHall]["id"] ?? NSNull()]
        var elsewhere = courtsSites[0]
        elsewhere["also_in"] = [folders[courts]["id"] ?? NSNull()]
        folders[courts]["sites"] = courtsSites
        folders[cityHall]["sites"] = (folders[cityHall]["sites"] as? [[String: Any]] ?? []) + [elsewhere]
        answer["folders"] = folders
        return answer
    }

    /// Changes laid on the server's rules, by the place's key ("folder:3", "site:12").
    private var editorChanges: [String: [String: Any]] {
        get { Self.editorKept }
        set { Self.editorKept = newValue }
    }

    private static var editorKept: [String: [String: Any]] = [:]

    private func editorKey(_ place: [String: Any]?) -> String {
        if let feedId = TeamReadStatus.intValue(place?["feed_id"]) { return "site:\(feedId)" }
        return "folder:\(TeamReadStatus.intValue(place?["folder_id"]) ?? 0)"
    }

    private func editorRule(_ rule: [String: Any]) -> [String: Any] {
        var rule = rule
        let place = rule["place"] as? [String: Any]
        if (place?["folder_path"] as? [String]) == ["Courts"] {
            if state == "editor-email" { rule["email"] = true }
            if state == "editor-chosen" {
                rule["audience"] = "chosen"
                rule["user_ids"] = members.prefix(3).compactMap { TeamReadStatus.intValue($0["user_id"]) }.dropFirst().map { $0 }
            }
        }
        for (name, value) in editorChanges[editorKey(place)] ?? [:] { rule[name] = value }
        return rule
    }

    private func editorReach(_ answer: [String: Any], courts: Int?) -> [String: Any] {
        var answer = answer
        let ok: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": ago(3600)]
        let blocked: [String: Any] = ["state": "problem", "reason": "permission_denied", "as_of": ago(86400)]
        let none: [String: Any] = ["state": "problem", "reason": "no_device", "as_of": NSNull()]
        let cells: [[String: Any]] = [
            ["cell": "reached", "state": "ok", "channels": ["phone": ok, "browser": ok], "dropped": [String]()],
            ["cell": "reached", "state": "problem", "channels": ["phone": none, "browser": blocked], "dropped": [String]()],
            ["cell": "reached", "state": "ok", "channels": ["browser": ok], "dropped": ["phone"]],
            ["cell": "turned_off"],
            ["cell": "reached", "state": "problem", "channels": ["phone": blocked, "browser": none], "dropped": [String]()],
        ]
        answer["people"] = (answer["people"] as? [[String: Any]] ?? []).enumerated().map { index, person in
            var person = person
            var personCells = person["cells"] as? [String: Any] ?? [:]
            if let courts { personCells[String(courts)] = cells[index % cells.count] }
            person["cells"] = personCells
            return person
        }
        return answer
    }

    private func editorPost(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        guard trimmed == "/team/notifications/rule" else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { done(nil) }
            return
        }
        if state == "editor-refused" {
            return answer(done, ["code": -1, "reason": "rule_people", "message": "Choose one or more teammates who get this folder or site."])
        }
        let key = parameters["feed_id"].map { "site:\($0)" } ?? "folder:\(parameters["folder_id"] ?? "0")"
        var change = editorChanges[key] ?? [:]
        for (name, value) in parameters where !["team_id", "folder_id", "feed_id"].contains(name) {
            if value == "true" || value == "false" {
                change[name] = value == "true"
            } else {
                change[name] = value
            }
        }
        if let userIds = lists["user_ids"] { change["user_ids"] = userIds.compactMap { Int($0) } }
        change["changed_by"] = ["user_id": NSNull(), "username": NewsBlurAppDelegate.shared?.activeUsername ?? ""]
        change["changed_date"] = Self.date(Date())
        if change["required"] as? Bool == false {
            change["required_by"] = NSNull()
            change["required_date"] = NSNull()
        }
        editorChanges[key] = change
        server.get("/team/notifications", ["team_id": parameters["team_id"] ?? ""]) { [weak self] response in
            guard let self, var listing = response as? [String: Any] else { return done(nil) }
            listing["rules"] = (listing["rules"] as? [[String: Any]] ?? []).map(self.editorRule)
            done(listing)
        }
    }
}
#endif
