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
/// The states "channels", "channels-revoked" and "channels-empty" answer GET /team/channels too (channelList), and
/// "channels" answers GET /team/activity with an entry of every kind the team's channels log.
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
        case "/team/channels":
            if channelAnswer() != nil {
                landTests()
                return answer(done, channelAnswer() ?? [:])
            }
        case "/team/folders": if let folders = channelFolders(parameters) { return answer(done, folders) }
        case "/team/channels/slack/channels":
            if channelAnswer() != nil {
                return answer(done, ["code": 1, "workspace_id": Int(parameters["workspace_id"] ?? "") ?? 0, "more": true,
                                     "channels": slackChannels(refresh: parameters["refresh"] == "true")])
            }
        case "/team/activity": if state == "channels" { return answer(done, channelActivity()) }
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
        let trimmed = path.hasSuffix("/") ? String(path.dropLast()) : path
        if channelAnswer() != nil, let response = channelPost(trimmed, parameters, lists: lists) { return answer(done, response) }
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
        // TeamNotificationsFixtures.swift: with channels, Courts also posts to two of them and Bayport Ledger's rule posts
        // only to one, sending to no teammate.
        let channels = state.hasPrefix("channels") && state != "channels-empty"
        var courts = rule(901, ["kind": "folder", "folder_id": 31, "folder_path": ["Courts"]], "focus", phone: true, browser: true,
                          email: false, frequency: "immediately", required: false, by: 0, changedBy: 1)
        var bayport = rule(904, ["kind": "site", "feed_id": 4512, "feed_title": "Bayport Ledger", "folder_ids": [33]], "every",
                           audience: "assigned", phone: false, browser: false, email: !channels, frequency: "hour_24", required: false, by: 1)
        if channels {
            courts = posting(courts, [31, 32])
            bayport = posting(bayport, [41])
        }
        var rules = [
            courts,
            rule(902, ["kind": "folder", "folder_id": 32, "folder_path": ["City Hall"]], "every", phone: true, browser: false, email: false,
                 frequency: "hour_1", required: true, by: 0),
            rule(903, ["kind": "folder", "folder_id": 33, "folder_path": ["Port and Shipping"]], "every", phone: false, browser: true,
                 email: false, frequency: "hour_6", required: false, by: 0),
            bayport,
        ]
        // TeamNotificationsFixtures.swift: while channels are managed, Schools' rule is Off, and the rules follow what the
        // fixture's channel changes and "Which folders post here?" did to them.
        if channelAnswer() != nil {
            rules.append(rule(907, ["kind": "folder", "folder_id": 34, "folder_path": ["Schools"]], "off", phone: false, browser: false,
                              email: false, frequency: "immediately", required: false, by: 1))
            rules = keptRules(rules) { id, place in
                rule(id, place, "every", phone: false, browser: false, email: false, frequency: "immediately", required: false, by: 1)
            }
        }
        return ["code": 1, "rules": rules, "limits": limits, "limits_changed_by": who(0), "limits_changed_date": ago(2 * 86400),
                "can_set_limits": role == "owner"]
    }

    // MARK: Channels (TeamChannelsView.swift)

    /// GET /team/channels in the contract's shape for the states that draw channels: "channels" has a row of every
    /// kind (working, failing with a refusal and an outcome this app doesn't know, nothing posted yet, and paused for
    /// each reason, one this app doesn't know included) with a Slack workspace; "channels-revoked" a workspace Slack
    /// removed NewsBlur from; "channels-empty" and "editor-channels-none" no channel; the "editor-channels" states the
    /// four channels "Also post to" offers. Any other state reads the server's, which answers channels_unavailable on a
    /// server with no channel key. No address, hint, secret or token of any real service is in it.
    private func channelList() -> [String: Any]? {
        let empty: [String: Any] = ["code": 1, "channels": [Any](), "channels_limit": 20, "can_change": true, "slack_available": true,
                                    "workspaces": [Any]()]
        switch state {
        case "channels-empty", "editor-channels-none": return empty
        case "channels", "channels-revoked", "channels-slack", "channels-no-slack", "editor-channels", "editor-channels-refused": break
        default: return nil
        }
        let revoked = state == "channels-revoked"
        let editor = state.hasPrefix("editor")
        let place = { (id: Int, path: String) -> [String: Any] in ["kind": "folder", "folder_id": id, "folder_path": [path]] }
        let link = { (ruleId: Int, place: [String: Any]?) -> [String: Any] in
            ["rule_id": ruleId, "place": place ?? NSNull(), "goes_with_channel": false]
        }
        let leftTeam: [String: Any] = ["user_id": 999_001, "username": "lee"]
        var channels: [[String: Any]] = [
            fixtureChannel(31, "webhook", "Newsroom wall", lastPost: ("story", "accepted", 40 * 60), by: who(1), byAgo: 9 * 86400,
                           rules: [link(901, place(31, "Courts")), link(902, place(32, "City Hall"))]),
            fixtureChannel(32, "slack", "#courts-alerts", status: revoked ? "paused" : "active", reason: revoked ? "revoked" : nil,
                           lastPost: ("connected", revoked ? "revoked" : "accepted", 2 * 86400), by: who(2), byAgo: 2 * 86400,
                           rules: [link(901, place(31, "Courts"))]),
        ]
        if editor || !revoked {
            channels.append(fixtureChannel(33, "webhook", "Lobby screen", status: "paused", reason: "gone", lastPost: ("story", "gone", 3 * 3600),
                                           failures: 1, by: NSNull(), byAgo: 20 * 86400,
                                           rules: [link(903, place(33, "Port and Shipping")), link(905, nil)]))
        }
        channels.append(fixtureChannel(36, "slack", "#legal-desk", isPrivate: true, status: "paused", reason: revoked ? "revoked" : "not_in_channel",
                                       lastPost: ("story", revoked ? "revoked" : "not_in_channel", 5 * 3600), by: who(3), byAgo: 6 * 86400,
                                       rules: [link(901, place(31, "Courts"))]))
        if !editor && !revoked {
            channels += [
                fixtureChannel(34, "webhook", "Archive feed", lastPost: ("story", "http_404", 3600), failures: 2, failingSince: 5 * 3600,
                               by: leftTeam, byAgo: 30 * 86400, rules: []),
                fixtureChannel(35, "webhook", "Wire test", lastPost: nil, by: who(0), byAgo: 600, rules: []),
                fixtureChannel(41, "webhook", "Night desk", status: "paused", reason: "failing", lastPost: ("story", "unreachable", 86400),
                               failures: 40, failingSince: 4 * 86400, by: who(4), byAgo: 12 * 86400,
                               rules: [["rule_id": 904, "place": ["kind": "site", "feed_id": 4512, "feed_title": "Bayport Ledger", "folder_ids": [33]],
                                        "goes_with_channel": true]]),
                fixtureChannel(42, "slack", "#bulletins", lastPost: ("story", "an_outcome_from_a_newer_server", 1800), failures: 1,
                               failingSince: 1800, by: who(2), byAgo: 2 * 86400, rules: [link(902, place(32, "City Hall"))]),
                fixtureChannel(37, "slack", "#transit-desk", status: "paused", reason: "missing", lastPost: ("story", "missing", 7 * 3600),
                               by: who(2), byAgo: 2 * 86400, rules: []),
                fixtureChannel(38, "slack", "#old-desk", status: "paused", reason: "archived", lastPost: ("story", "archived", 26 * 3600),
                               by: who(2), byAgo: 2 * 86400, rules: []),
                fixtureChannel(39, "slack", "#general", status: "paused", reason: "restricted", lastPost: ("connected", "restricted", 2 * 86400),
                               by: who(2), byAgo: 2 * 86400, rules: []),
                fixtureChannel(40, "slack", "#metro", status: "paused", reason: "missing_scope", lastPost: ("test", "missing_scope", 9 * 3600),
                               by: who(1), byAgo: 3 * 86400, rules: []),
                fixtureChannel(43, "slack", "#sports", status: "paused", reason: "a_reason_from_a_newer_server",
                               lastPost: ("story", "a_reason_from_a_newer_server", 4 * 3600), by: who(1), byAgo: 3 * 86400, rules: []),
            ]
        }
        let slackIds = channels.filter { $0["kind"] as? String == "slack" }.compactMap { $0["channel_id"] }
        let workspace: [String: Any] = ["workspace_id": 4, "name": "Harbor Dispatch", "status": revoked ? "revoked" : "working",
                                        "connected_by": who(2), "connected_date": ago(2 * 86400 + 60),
                                        "revoked_date": value(revoked ? ago(26 * 3600) : nil), "channel_ids": slackIds]
        return ["code": 1, "channels": channels, "channels_limit": 20, "can_change": true, "slack_available": state != "channels-no-slack",
                "workspaces": [workspace]]
    }

    private func fixtureChannel(_ id: Int, _ kind: String, _ name: String, isPrivate: Bool = false, status: String = "active",
                                reason: String? = nil, lastPost: (event: String, outcome: String, ago: TimeInterval)?, failures: Int = 0,
                                failingSince: TimeInterval? = nil, by: Any, byAgo: TimeInterval, rules: [[String: Any]]) -> [String: Any] {
        let accepted = lastPost.map { $0.outcome == "accepted" ? $0.ago : $0.ago + 86400 }
        return ["channel_id": id, "kind": kind, "name": name, "address_hint": "", "status": status, "paused_reason": value(reason),
                "paused_date": value(status == "paused" ? lastPost.map { ago($0.ago) } : nil), "failures": failures,
                "failing_since": value(failingSince.map(ago)),
                "last_post": value(lastPost.map { ["event": $0.event, "outcome": $0.outcome, "date": ago($0.ago)] }),
                "last_accepted_date": value(accepted.map(ago)), "connected_by": by, "connected_date": ago(byAgo),
                "changed_by": by, "changed_date": ago(byAgo), "rules": rules,
                "workspace_id": value(kind == "slack" ? 4 : nil), "is_private": value(kind == "slack" ? isPrivate : nil)]
    }

    /// A rule of the listing posting to these channels, each named as the channel list names it.
    private func posting(_ rule: [String: Any], _ ids: [Int]) -> [String: Any] {
        var rule = rule
        let list = (channelAnswer()?["channels"] as? [[String: Any]]) ?? []
        rule["channel_ids"] = ids
        rule["channels"] = ids.compactMap { id in
            list.first { TeamReadStatus.intValue($0["channel_id"]) == id }.map { channel in
                ["channel_id": id, "name": channel["name"] ?? "", "kind": channel["kind"] ?? "webhook", "status": channel["status"] ?? "active"]
            }
        }
        return rule
    }

    // MARK: Managing channels (TeamChannelActions.swift)

    /// What the fixture's channel changes did, kept for the state they were made in until the app starts again: the
    /// channels, the rules' changes by place ("folder:34"), the rules removed, the tests sent and those still on their
    /// way. Nothing here is sent anywhere.
    private struct Kept {
        var state: String
        var channels: [[String: Any]]
        var workspaces: [[String: Any]]
        var ruleChanges: [String: [String: Any]] = [:]
        var goneRules: Set<Int> = []
        var testsSent: [Int: Date] = [:]
        var testsOut: [Int: Int] = [:]
        var nextId = 60
        var secrets = 0
    }

    private static var kept: Kept?

    /// GET /team/channels as the fixture's changes left it, for the states that draw channels; nil for any other.
    private func channelAnswer() -> [String: Any]? {
        guard var list = channelList() else { return nil }
        guard !state.hasPrefix("editor") else { return list }
        // TeamNotificationsFixtures.swift: the channels are kept once the team's members are known, so each names who
        // added it.
        if Self.kept?.state != state {
            guard !members.isEmpty else { return list }
            Self.kept = Kept(state: state, channels: list["channels"] as? [[String: Any]] ?? [],
                             workspaces: list["workspaces"] as? [[String: Any]] ?? [])
        }
        list["channels"] = Self.kept?.channels ?? []
        list["workspaces"] = Self.kept?.workspaces ?? []
        return list
    }

    /// A test post shows on the second read after it was sent: Newsroom wall and the Slack channels take it, Archive
    /// feed's address refuses it with a 404, and Wire test's never shows, so the row says it hasn't shown up yet.
    private func landTests() {
        guard var kept = Self.kept else { return }
        for (channelId, reads) in kept.testsOut {
            guard reads >= 1, let index = kept.channels.firstIndex(where: { TeamReadStatus.intValue($0["channel_id"]) == channelId }) else {
                kept.testsOut[channelId] = reads + 1
                continue
            }
            kept.testsOut[channelId] = nil
            if channelId == 35 { continue }
            let outcome = channelId == 34 ? "http_404" : "accepted"
            kept.channels[index]["last_post"] = ["event": "test", "outcome": outcome, "date": Self.date(Date())]
            if outcome == "accepted" { kept.channels[index]["last_accepted_date"] = Self.date(Date()) }
        }
        Self.kept = kept
    }

    /// The folders the fixture's rules name, as GET /team/folders gives them, so "Which folders post here?" offers
    /// folders with and without a rule and one whose rule is Off.
    private func channelFolders(_ parameters: [String: String]) -> [String: Any]? {
        guard channelAnswer() != nil, !state.hasPrefix("editor") else { return nil }
        let folder = { (id: Int, parent: Int?, title: String) -> [String: Any] in
            ["id": id, "parent_id": self.value(parent), "title": title, "path": parent == nil ? [String]() : [title], "read_mode": "shared",
             "audience": NSNull(), "effective_audience": NSNull(), "assignees": [Int](), "sites": [Any]()]
        }
        let team = members.map { ["user_id": $0["user_id"] ?? NSNull(), "username": $0["username"] ?? NSNull(), "role": $0["role"] ?? "member"] }
        return ["code": 1, "team_id": Int(parameters["team_id"] ?? "") ?? 0, "can_edit": role != "member", "members": team,
                "folders": [folder(30, nil, "Harbor Dispatch"), folder(31, 30, "Courts"), folder(32, 30, "City Hall"),
                            folder(33, 30, "Port and Shipping"), folder(34, 30, "Schools"), folder(36, 30, "Transit")]]
    }

    /// The listing's rules with what the fixture's changes did: removed rules gone, a change laid on its rule, and a
    /// rule made for a folder that had none.
    private func keptRules(_ rules: [[String: Any]], made: (Int, [String: Any]) -> [String: Any]) -> [[String: Any]] {
        guard let kept = Self.kept, kept.state == state else { return rules }
        var result = rules.filter { !kept.goneRules.contains(TeamReadStatus.intValue($0["rule_id"]) ?? 0) }.map { rule -> [String: Any] in
            guard let change = kept.ruleChanges[editorKey(rule["place"] as? [String: Any])] else { return rule }
            return rule.merging(change) { $1 }
        }
        let names = [31: "Courts", 32: "City Hall", 33: "Port and Shipping", 34: "Schools", 36: "Transit"]
        for (key, change) in kept.ruleChanges.sorted(by: { $0.key < $1.key }) where key.hasPrefix("folder:") {
            guard let folderId = Int(key.dropFirst(7)), let id = TeamReadStatus.intValue(change["rule_id"]), !kept.goneRules.contains(id),
                  !result.contains(where: { editorKey($0["place"] as? [String: Any]) == key }) else { continue }
            let place: [String: Any] = ["kind": "folder", "folder_id": folderId, "folder_path": [names[folderId] ?? "Harbor Dispatch"]]
            result.append(made(id, place).merging(change) { $1 })
        }
        return result
    }

    /// The webhook checks the server makes (contract section 10), in its words: the refusal's reason and message, or
    /// nil for an address it takes.
    private func addressRefusal(_ address: String) -> (String, String)? {
        let parts = URLComponents(string: address.trimmingCharacters(in: .whitespaces))
        guard let parts, parts.scheme == "https", let host = parts.host, !host.isEmpty, parts.user == nil, parts.password == nil,
              parts.port == nil || parts.port == 443, !address.contains(" ") else {
            return ("invalid_address", "Paste the webhook's full https address, with no username, password or port of its own.")
        }
        if host == "newsblur.com" || host.hasSuffix(".newsblur.com") || host == "localhost" {
            return ("address_newsblur", "A webhook can't post to NewsBlur itself.")
        }
        if host.hasSuffix(".local") || host.hasPrefix("10.") || host.hasPrefix("192.168.") || host.hasPrefix("127.") || !host.contains(".") {
            return ("address_not_public", "NewsBlur can't reach that address on the public internet.")
        }
        return nil
    }

    /// A channel's name as the server tidies it, or nil when it is empty or longer than 80 characters.
    private func channelName(_ name: String?) -> String? {
        let tidied = (name ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return tidied.isEmpty || tidied.count > 80 ? nil : tidied
    }

    private func refusal(_ reason: String, _ message: String) -> [String: Any] {
        ["code": -1, "reason": reason, "message": message]
    }

    /// The fixture's answer to a channel change, or to a rule change "Which folders post here?" sends, kept in memory:
    /// a webhook made with a made up signing secret, each field's refusal, a rename, a new address, a new secret, a
    /// test post that shows a moment later (and too soon a second time within a minute), Try again, and removing a
    /// channel with the rules that go with it. City Hall's and Port and Shipping's rules refuse every change of their
    /// channels. nil for anything else, which is sent nowhere either.
    private func channelPost(_ path: String, _ parameters: [String: String], lists: [String: [String]]) -> [String: Any]? {
        guard var kept = Self.kept, kept.state == state else { return nil }
        let channelId = Int(parameters["channel_id"] ?? "")
        let index = channelId.flatMap { id in kept.channels.firstIndex { TeamReadStatus.intValue($0["channel_id"]) == id } }
        let me = members.first { $0["username"] as? String == NewsBlurAppDelegate.shared?.activeUsername }
        let viewer: [String: Any] = ["user_id": me?["user_id"] ?? NSNull(), "username": me?["username"] ?? NSNull()]
        var extra: [String: Any] = [:]
        let words = ["one", "two", "three", "four", "five", "six"]
        func secret() -> String {
            kept.secrets += 1
            return "example-signing-secret-" + words[(kept.secrets - 1) % words.count]
        }
        let byChannel = ["rename", "reconnect", "roll_secret", "test", "try_again", "remove"].map { "/team/channels/" + $0 }
        if byChannel.contains(path) && index == nil {
            return refusal("channel_not_found", "That channel wasn't found.")
        }
        let workspaceId = Int(parameters["workspace_id"] ?? "")
        switch path {
        case "/team/channels/webhook":
            guard let name = channelName(parameters["name"]) else { return refusal("invalid_channel_name", "Give the channel a name of up to 80 characters.") }
            if let (reason, message) = addressRefusal(parameters["address"] ?? "") { return refusal(reason, message) }
            if kept.channels.count >= 20 { return refusal("too_many_channels", "A team can connect up to 20 channels. Remove one to connect another.") }
            let id = kept.nextId
            kept.nextId += 1
            kept.channels.append(["channel_id": id, "kind": "webhook", "name": name, "address_hint": "", "status": "active", "paused_reason": NSNull(),
                                  "paused_date": NSNull(), "failures": 0, "failing_since": NSNull(), "last_post": NSNull(), "last_accepted_date": NSNull(),
                                  "connected_by": viewer, "connected_date": Self.date(Date()), "changed_by": viewer, "changed_date": Self.date(Date()),
                                  "rules": [Any](), "workspace_id": NSNull(), "is_private": NSNull()])
            extra = ["channel_id": id, "secret": secret()]
        case "/team/channels/rename":
            guard let name = channelName(parameters["name"]) else { return refusal("invalid_channel_name", "Give the channel a name of up to 80 characters.") }
            kept.channels[index!]["name"] = name
        case "/team/channels/reconnect", "/team/channels/roll_secret":
            guard kept.channels[index!]["kind"] as? String == "webhook" else {
                return refusal("invalid_kind", "That can't be changed on this kind of channel.")
            }
            if path.hasSuffix("reconnect") {
                if let (reason, message) = addressRefusal(parameters["address"] ?? "") { return refusal(reason, message) }
                kept.channels[index!].merge(["status": "active", "paused_reason": NSNull(), "paused_date": NSNull(), "failures": 0,
                                             "failing_since": NSNull()]) { $1 }
            } else {
                extra = ["secret": secret()]
            }
        case "/team/channels/test":
            if let sent = kept.testsSent[channelId!], Date().timeIntervalSince(sent) < 60 {
                return ["code": -1, "reason": "channel_test_too_soon", "message": "A test post went to this channel less than a minute ago.",
                        "retry_date": Self.date(sent.addingTimeInterval(60))]
            }
            kept.testsSent[channelId!] = Date()
            kept.testsOut[channelId!] = 0
        case "/team/channels/try_again":
            kept.channels[index!].merge(["status": "active", "paused_reason": NSNull(), "paused_date": NSNull(), "failures": 0,
                                         "failing_since": NSNull()]) { $1 }
        case "/team/channels/remove":
            for link in kept.channels[index!]["rules"] as? [[String: Any]] ?? [] where (link["goes_with_channel"] as? Bool) == true {
                if let ruleId = TeamReadStatus.intValue(link["rule_id"]) { kept.goneRules.insert(ruleId) }
            }
            kept.channels.remove(at: index!)
        case "/team/channels/slack/app/start":
            // TeamNotificationsFixtures.swift: an address that is never opened; the fixture's browser sheet comes back
            // on the app's scheme by itself (TeamSlackFixtureBrowser).
            return ["code": 1, "url": "https://slack.example/oauth/v2/authorize?state=fixture"]
        case "/team/channels/slack/app/finish":
            guard parameters["verifier"]?.count == 43 else {
                return refusal("invalid_verifier", "This Add to Slack wasn't started in this app. Start it again.")
            }
            for index in kept.workspaces.indices where TeamReadStatus.intValue(kept.workspaces[index]["workspace_id"]) == 4 {
                kept.workspaces[index].merge(["status": "working", "revoked_date": NSNull(), "connected_by": viewer,
                                              "connected_date": Self.date(Date())]) { $1 }
            }
            extra = ["workspace_id": 4]
        case "/team/channels/slack/pick":
            guard let slackChannelId = parameters["slack_channel_id"],
                  let picked = slackChannels(refresh: true).first(where: { $0["slack_channel_id"] as? String == slackChannelId }) else {
                return refusal("slack_channel_not_found",
                               "Slack doesn't list that channel. A private channel shows once someone invites @NewsBlur to it in Slack.")
            }
            if !(picked["channel_id"] is NSNull) {
                return refusal("slack_channel_picked", "That Slack channel is already one of the team's channels.")
            }
            let id = kept.nextId
            kept.nextId += 1
            kept.channels.append(["channel_id": id, "kind": "slack", "name": picked["name"] ?? "", "address_hint": "", "status": "active",
                                  "paused_reason": NSNull(), "paused_date": NSNull(), "failures": 0, "failing_since": NSNull(),
                                  "last_post": ["event": "connected", "outcome": "accepted", "date": Self.date(Date())],
                                  "last_accepted_date": Self.date(Date()), "connected_by": viewer, "connected_date": Self.date(Date()),
                                  "changed_by": viewer, "changed_date": Self.date(Date()), "rules": [Any](),
                                  "workspace_id": workspaceId ?? 4, "is_private": picked["is_private"] ?? false])
            extra = ["channel_id": id]
        case "/team/channels/slack/disconnect":
            guard kept.workspaces.contains(where: { TeamReadStatus.intValue($0["workspace_id"]) == workspaceId }) else {
                return refusal("workspace_not_found", "That Slack workspace wasn't found.")
            }
            for channel in kept.channels where TeamReadStatus.intValue(channel["workspace_id"]) == workspaceId {
                for link in channel["rules"] as? [[String: Any]] ?? [] where (link["goes_with_channel"] as? Bool) == true {
                    if let ruleId = TeamReadStatus.intValue(link["rule_id"]) { kept.goneRules.insert(ruleId) }
                }
            }
            kept.channels.removeAll { TeamReadStatus.intValue($0["workspace_id"]) == workspaceId }
            kept.workspaces.removeAll { TeamReadStatus.intValue($0["workspace_id"]) == workspaceId }
        case "/team/notifications/rule", "/team/notifications/rule/delete":
            Self.kept = kept
            return ruleAnswer(path, parameters, lists: lists)
        default:
            return nil
        }
        Self.kept = kept
        return (channelAnswer() ?? [:]).merging(extra) { $1 }
    }

    /// The picker's channels (GET /team/channels/slack/channels): public ones and the private ones NewsBlur was invited
    /// to, each the team has already naming its channel; Refresh the list adds a private channel invited since.
    private func slackChannels(refresh: Bool) -> [[String: Any]] {
        var listed: [(String, Bool, Int?)] = [("#bulletins", false, 15), ("#courts-alerts", false, 12), ("#general", false, 240),
                                              ("#harbor-news", false, 31), ("#legal-desk", true, 3), ("#metro", false, 22),
                                              ("#newsroom", false, 18), ("#old-desk", false, 5), ("#ops-private", true, 4),
                                              ("#photo-desk", false, nil), ("#sports", false, 40), ("#transit-desk", false, 9)]
        if refresh { listed.append(("#night-editors", true, 2)) }
        let kept = Self.kept?.channels ?? []
        return listed.enumerated().map { index, channel in
            let mine = kept.first { $0["kind"] as? String == "slack" && $0["name"] as? String == channel.0 }
            return ["slack_channel_id": "C0FIXTURE\(index)", "name": channel.0, "is_private": channel.1, "members": value(channel.2),
                    "channel_id": value(mine?["channel_id"])]
        }
    }

    /// A rule change from "Which folders post here?" laid on the fixture's rules, answered with the listing.
    private func ruleAnswer(_ path: String, _ parameters: [String: String], lists: [String: [String]]) -> [String: Any] {
        guard var kept = Self.kept else { return refusal("not_found", "That team or teammate wasn't found.") }
        if path.hasSuffix("delete") {
            if let ruleId = Int(parameters["rule_id"] ?? "") { kept.goneRules.insert(ruleId) }
        } else {
            let key = "folder:\(parameters["folder_id"] ?? "0")"
            if key == "folder:32" { return refusal("channel_not_found", "That channel wasn't found.") }
            // TeamNotificationsFixtures.swift: Port and Shipping refuses with a longer sentence, which wraps under its chip.
            if key == "folder:33" {
                return refusal("notifications_inactive", "This team's plan has ended, so its notifications can't be changed right now.")
            }
            var change = kept.ruleChanges[key] ?? [:]
            if change["rule_id"] == nil {
                let existing = (listing()["rules"] as? [[String: Any]] ?? []).first { editorKey($0["place"] as? [String: Any]) == key }
                change["rule_id"] = existing?["rule_id"] ?? kept.nextId
                if existing == nil { kept.nextId += 1 }
            }
            for name in ["trigger", "phone", "browser", "email"] {
                guard let value = parameters[name] else { continue }
                if value == "true" || value == "false" {
                    change[name] = value == "true"
                } else {
                    change[name] = value
                }
            }
            if parameters["channel_ids"] != nil || lists["channel_ids"] != nil {
                let named = posting([:], (lists["channel_ids"] ?? []).compactMap { Int($0) })
                change["channel_ids"] = named["channel_ids"]
                change["channels"] = named["channels"]
            }
            kept.ruleChanges[key] = change
        }
        Self.kept = kept
        return listing()
    }

    /// GET /team/activity with an entry of every kind the team's channels log (contract section 10, "Activity
    /// entries"), and a rule whose channels changed.
    private func channelActivity() -> [String: Any] {
        let courts: [String: Any] = ["rule_id": 901, "folder_id": 31, "folder_path": ["Courts"]]
        let transit: [String: Any] = ["rule_id": 906, "folder_id": 36, "folder_path": ["Transit"], "rule_deleted": true]
        let entries: [(String, String?, [String: Any])] = [
            ("slack_removed", nil, ["workspace_id": 4, "name": "Harbor Dispatch", "channels": ["#courts-alerts", "#transit-desk"]]),
            ("slack_disconnected", "jordan", ["workspace_id": 5, "name": "Night Shift", "channels": ["#late-desk", "#wire"],
                                              "places": [courts, transit]]),
            ("slack_reconnected", "devon", ["workspace_id": 4, "name": "Harbor Dispatch"]),
            ("slack_connected", "priya", ["workspace_id": 4, "name": "Harbor Dispatch"]),
            ("channel_broken", nil, ["channel_id": 33, "name": "Lobby screen", "kind": "webhook", "reason": "gone"]),
            ("channel_broken", nil, ["channel_id": 41, "name": "Night desk", "kind": "webhook", "reason": "failing", "days": 3]),
            ("channel_broken", nil, ["channel_id": 36, "name": "#legal-desk", "kind": "slack", "reason": "not_in_channel"]),
            ("channel_broken", nil, ["channel_id": 40, "name": "#metro", "kind": "slack", "reason": "missing_scope"]),
            ("channel_removed", "jordan", ["channel_id": 44, "name": "Old wall", "kind": "webhook", "places": [courts, transit]]),
            ("channel_resumed", "devon", ["channel_id": 41, "name": "Night desk", "kind": "webhook"]),
            ("channel_test_sent", "priya", ["channel_id": 31, "name": "Newsroom wall", "kind": "webhook"]),
            ("channel_secret_rolled", "priya", ["channel_id": 31, "name": "Newsroom wall", "kind": "webhook"]),
            ("channel_reconnected", "priya", ["channel_id": 31, "name": "Newsroom wall", "kind": "webhook"]),
            ("channel_renamed", "priya", ["channel_id": 31, "name": "Newsroom wall", "old_name": "Wall", "kind": "webhook"]),
            ("notification_rule_changed", "maya", courts.merging(["changes": ["channel_ids": [[31], [31, 32]]],
                                                                  "channels_added": ["#courts-alerts"]]) { $1 }),
            ("notification_rule_created", "maya", ["rule_id": 905, "folder_id": 34, "folder_path": ["Schools"], "trigger": "every",
                                                   "channels_added": ["Newsroom wall", "#courts-alerts"]]),
            ("channel_added", "priya", ["channel_id": 32, "name": "#courts-alerts", "kind": "slack", "workspace_id": 4]),
            ("channel_added", "priya", ["channel_id": 31, "name": "Newsroom wall", "kind": "webhook"]),
        ]
        let activities: [[String: Any]] = entries.enumerated().map { index, entry in
            ["id": 9000 - index, "action": entry.0, "actor": value(entry.1), "actor_id": NSNull(), "details": entry.2,
             "date": ago(TimeInterval(index + 1) * 1800)]
        }
        return ["code": 1, "activities": activities, "has_more": false]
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
    /// "editor-read-only" reads the Folders listing as a member of a team whose members don't edit folders;
    /// "editor-channels" lists four team channels, one paused, with Courts posting to two and Port and Shipping only
    /// to one; "editor-channels-none" lists no channel; "editor-channels-refused" refuses every change of a rule's
    /// channels with the server's words; "editor-liked" lays liked rules on every "Only Focus stories" estimate
    /// and lists a site's rule made in the editor (editorRules).
    private func editorGet(_ trimmed: String, _ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        if trimmed == "/team/channels", let list = channelList() { return answer(done, list) }
        server.get(path, parameters) { [weak self] response in
            guard let self, var answer = response as? [String: Any] else { return done(response) }
            if trimmed == "/team" {
                self.members = (answer["team"] as? [String: Any])?["members"] as? [[String: Any]] ?? []
            } else if trimmed == "/team/folders" {
                if self.state == "editor-two-folders" { answer = self.editorTwoFolders(answer) }
                if self.state == "editor-read-only" { answer["can_edit"] = false }
            } else if trimmed == "/team/notifications" {
                answer["rules"] = self.editorRules(answer["rules"] as? [[String: Any]] ?? [])
            } else if trimmed == "/team/notifications/estimate", self.state == "editor-liked", parameters["trigger"] == "focus" {
                // TeamNotificationsFixtures.swift: "editor-liked" names five of the team's eight liked rules, one of
                // each kind of words (TeamTraining.swift likedSentences).
                answer["liked"] = [["kind": "prompt", "value": "zoning decisions", "is_regex": false],
                                   ["kind": "tag", "value": "zoning", "is_regex": false],
                                   ["kind": "author", "value": "Ana Ruiz", "is_regex": false],
                                   ["kind": "title", "value": "port expansion", "is_regex": false],
                                   ["kind": "title", "value": "^Budget", "is_regex": true]]
                answer["liked_rule_count"] = 8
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

    /// The server's rules with this fixture's changes laid on them. In "editor-liked" a site's rule made in the editor
    /// is listed too, made from Courts' rule, so the site's own "Only Focus stories" estimate and its link to the
    /// trainer can be seen without saving a rule.
    private func editorRules(_ rules: [[String: Any]]) -> [[String: Any]] {
        var listed = rules.map(editorRule)
        guard state == "editor-liked",
              let courts = rules.first(where: { (($0["place"] as? [String: Any])?["folder_path"] as? [String]) == ["Courts"] }) else {
            return listed
        }
        let keys = Set(rules.map { editorKey($0["place"] as? [String: Any]) })
        for (key, change) in editorChanges where key.hasPrefix("site:") && !keys.contains(key) {
            guard let feedId = Int(key.dropFirst("site:".count)) else { continue }
            var rule = courts
            rule["rule_id"] = 900_000 + feedId
            let title = NewsBlurAppDelegate.shared?.getFeed(String(feedId))?["feed_title"] as? String ?? ""
            rule["place"] = ["kind": "site", "feed_id": feedId, "feed_title": title,
                             "folder_ids": [(courts["place"] as? [String: Any])?["folder_id"] ?? NSNull()]]
            for (name, value) in change { rule[name] = value }
            listed.append(rule)
        }
        return listed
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
            // TeamNotificationsFixtures.swift: in "editor-channels" Courts also posts to two channels, one of them paused.
            if state == "editor-channels" || state == "editor-channels-refused" { rule = posting(rule, [31, 33]) }
        }
        // TeamNotificationsFixtures.swift: and Port and Shipping only posts to one, sending to no teammate.
        if (place?["folder_path"] as? [String]) == ["Port and Shipping"], state == "editor-channels" {
            rule["phone"] = false
            rule["browser"] = false
            rule["email"] = false
            rule = posting(rule, [32])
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
        // TeamNotificationsFixtures.swift: the rule's channels, sent as a whole list or as one empty value for none.
        let channelIds = parameters["channel_ids"] != nil || lists["channel_ids"] != nil ? (lists["channel_ids"] ?? []).compactMap { Int($0) } : nil
        if channelIds != nil, state == "editor-channels-refused" {
            return answer(done, ["code": -1, "reason": "channel_not_found", "message": "That channel wasn't found."])
        }
        let key = parameters["feed_id"].map { "site:\($0)" } ?? "folder:\(parameters["folder_id"] ?? "0")"
        var change = editorChanges[key] ?? [:]
        if let channelIds {
            let named = posting([:], channelIds)
            change["channel_ids"] = named["channel_ids"]
            change["channels"] = named["channels"]
        }
        for (name, value) in parameters where !["team_id", "folder_id", "feed_id", "channel_ids"].contains(name) {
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
            listing["rules"] = self.editorRules(listing["rules"] as? [[String: Any]] ?? [])
            done(listing)
        }
    }
}

/// TeamNotificationsFixtures.swift: the browser sheet "Add to Slack" opens while the app draws from fixtures. It never
/// loads the address it is given and opens nothing: a moment later it comes back on the app's scheme as Slack's screen
/// would, with a handoff in the state "channels-slack" (connecting the fixture's workspace) and with Cancel pressed in
/// any other.
@MainActor final class TeamSlackFixtureBrowser: UsageBillingBrowser {
    let state: String

    init(state: String) {
        self.state = state
    }

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        let back = state == "channels-slack" ? "newsblur-auth://team-slack?handoff=example-handoff-one" : "newsblur-auth://team-slack?reason=cancelled"
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { completion(URL(string: back), nil) }
        return true
    }
}
#endif
