//
//  TeamNotifyYoursFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import UserNotifications

#if targetEnvironment(simulator)
/// TeamNotifyYoursFixtures.swift: simulator builds only, with the user default team_notify_fixture set to one of the
/// states below (for one launch: the launch argument `-team_notify_fixture <state>`). They draw what the dev data can't
/// show in the person's own Notifications screen (TeamNotifyYours.swift), with the feed list read from the server as
/// always and changed only in memory. No choice and no own setting is ever sent in these states: each is answered here.
///
/// - yours-email: every optional rule reaching the person names Email as well.
/// - yours-deleted: every rule's set_by, changed_by and required_by is an account deleted since.
/// - yours-refused: every choice is refused with the server's sentence.
/// - yours-paused: the checkup says the team's notifications are paused.
/// - yours-full: the checkup holds a full row: a channel dropped, a rule turned off, a blocked browser, two devices.
/// - yours-failed: the checkup gets no answer. yours-older: the checkup answers 404, as an older server does.
/// - yours-never-asked: this device was never asked for the permission; "Allow notifications" answers Allow here.
/// - yours-turned-off: notifications are turned off for the app in the system's settings.
enum TeamNotifyYoursFixtures {
    static var state: String? {
        UserDefaults.standard.string(forKey: "team_notify_fixture").flatMap { $0.hasPrefix("yours") ? $0 : nil }
    }

    /// The feed list as the state shows it.
    static func dress(_ feeds: [String: [AnyHashable: Any]]) -> [String: [AnyHashable: Any]] {
        guard let state = state, state == "yours-email" || state == "yours-deleted" else { return feeds }
        return feeds.mapValues { feed in
            guard let entries = feed[TeamNotifyYours.teamField] as? [[String: Any]] else { return feed }
            var dressed = feed
            var types = feed["notification_types"] as? [String] ?? []
            dressed[TeamNotifyYours.teamField] = entries.map { entry -> [String: Any] in
                var entry = entry
                if state == "yours-deleted" {
                    for key in ["set_by", "changed_by", "required_by"] where !(entry[key] is NSNull) && entry[key] != nil {
                        entry[key] = NSNull()
                    }
                } else if (entry["required"] as? NSNumber)?.boolValue != true {
                    var channels = entry["channels"] as? [String] ?? []
                    if !channels.contains("email") { channels.append("email") }
                    entry["channels"] = channels
                    let off = (entry["off"] as? NSNumber)?.boolValue == true
                    let dropped = entry["dropped"] as? [String] ?? []
                    if !off, !dropped.contains("email"), !types.contains("email") { types.insert("email", at: 0) }
                }
                return entry
            }
            if state == "yours-email", !types.isEmpty { dressed["notification_types"] = types }
            return dressed
        }
    }

    /// The device's permission as the state has it, read and asked here instead of the system.
    @MainActor static func prepare(_ model: TeamNotifyYoursModel) {
        guard let state = state, state == "yours-never-asked" || state == "yours-turned-off" else { return }
        var status: UNAuthorizationStatus = state == "yours-never-asked" ? .notDetermined : .denied
        model.readPermission = { done in done(status) }
        model.askPermission = { done in
            if status == .notDetermined { status = .authorized }
            done()
        }
    }
}

/// The state's answers: the checkup in the state's shape, and every choice and own setting answered here, laid on the
/// feed list in memory only. Any other read goes to the server.
@MainActor final class TeamNotifyYoursFixtureRequests: TeamNotifyYoursRequesting {
    let state: String
    private let server = AppTeamNotifyYoursRequests()

    init(state: String) {
        self.state = state
    }

    private func later(_ done: @escaping (TeamNotifyYoursAnswer) -> Void, _ answer: TeamNotifyYoursAnswer) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { done(answer) }
    }

    func get(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
        guard path.hasPrefix("/team/notifications/checkup") else { return server.get(path, parameters, done: done) }
        switch state {
        case "yours-paused":
            later(done, .answered(["code": -1, "reason": "notifications_paused",
                                   "message": "This team's plan has ended, so its notifications aren't sent right now."]))
        case "yours-failed": later(done, .failed)
        case "yours-older": later(done, .missing)
        case "yours-full": later(done, .answered(fullCheckup()))
        default: server.get(path, parameters, done: done)
        }
    }

    func post(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
        if path == TeamNotifyYours.choicePath, state == "yours-refused" {
            return later(done, .answered(["code": -1, "reason": "rule_required", "message": "devon made these notifications required."]))
        }
        let ruleId = (parameters["rule_id"] as? String).flatMap { Int($0) }
        var answer: [String: Any] = ["code": 1, "notifications_by_feed": map(applying: parameters, ruleId: path == TeamNotifyYours.choicePath ? ruleId : nil)]
        if let ruleId { answer["rule_id"] = ruleId }
        later(done, .answered(answer))
    }

    /// The person's notifications_by_feed as the app holds it now, with a choice laid on the rule's entries.
    private func map(applying parameters: [String: Any], ruleId: Int?) -> [String: Any] {
        var map: [String: Any] = [:]
        for (feedId, feed) in TeamNotifyYoursModel.appFeeds() {
            var fields: [String: Any] = [:]
            for field in ["notification_types", "notification_filter", "notification_frequency", TeamNotifyYours.ownField] {
                if let value = feed[field], !(value is NSNull) { fields[field] = value }
            }
            if var entries = feed[TeamNotifyYours.teamField] as? [[String: Any]] {
                for index in entries.indices where TeamReadStatus.intValue(entries[index]["rule_id"]) == ruleId {
                    for (key, value) in parameters where key.hasSuffix("_off") || key == "off" {
                        let on = value as? String == "true"
                        if key == "off" {
                            entries[index]["off"] = on
                        } else {
                            let channel = String(key.dropLast("_off".count))
                            var dropped = (entries[index]["dropped"] as? [String] ?? []).filter { $0 != channel }
                            if on { dropped.append(channel) }
                            entries[index]["dropped"] = dropped
                        }
                    }
                }
                fields[TeamNotifyYours.teamField] = entries
            }
            if !fields.isEmpty { map[feedId] = fields }
        }
        return map
    }

    /// A full row for the person: phone works but they dropped it from Courts, the browser is blocked, they turned off
    /// a rule that is the only one sending email, and two devices.
    private func fullCheckup() -> [String: Any] {
        let viewer = TeamFeedList.shared.viewerId ?? 0
        let day: (Double) -> String = { TeamNotifyFixtureRequests.date(Date().addingTimeInterval(-$0 * 86400)) }
        let ok: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": day(0.2)]
        let blocked: [String: Any] = ["state": "problem", "reason": "permission_denied", "as_of": day(1)]
        let emailOk: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": NSNull()]
        func rule(_ id: Int, _ path: String, _ trigger: String, phone: Bool, browser: Bool, email: Bool, required: Bool) -> [String: Any] {
            ["rule_id": id, "place": ["kind": "folder", "folder_id": 9000 + id, "folder_path": [path]], "trigger": trigger,
             "audience": "everyone", "phone": phone, "browser": browser, "email": email, "required": required]
        }
        return ["code": 1, "rules": [
            rule(1, "Courts", "focus", phone: true, browser: true, email: false, required: false),
            rule(2, "City Hall", "every", phone: true, browser: false, email: false, required: true),
            rule(4, "Labor", "every", phone: false, browser: false, email: true, required: false),
        ], "people": [[
            "user_id": viewer, "username": NewsBlurAppDelegate.shared?.activeUsername ?? "", "role": "member",
            "channels": ["phone": ok, "browser": blocked, "email": emailOk],
            "cells": ["1": ["cell": "reached", "state": "problem", "channels": ["browser": blocked], "dropped": ["phone"]],
                      "2": ["cell": "reached", "state": "ok", "channels": ["phone": ok], "dropped": []],
                      "4": ["cell": "turned_off"]],
            "devices": [["platform": "ios", "name": "iPhone 17", "state": "ok", "reason": NSNull(), "reported_date": day(0.1), "reached_date": day(0.2)],
                        ["platform": "web", "name": "Chrome on Mac", "state": "problem", "reason": "permission_denied",
                         "reported_date": day(1), "reached_date": NSNull()]],
        ]]]
    }
}
#endif
