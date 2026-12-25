//
//  ReorganizeTeamFixtures.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-11.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// ReorganizeTeamFixtures.swift: where Reorganize with AI sends its requests: the server, or in a simulator build with
/// the user default reorganize_team_fixture set, ReorganizeTeamFixtureTransport, so the team's screens past Set up can
/// be looked at without starting, applying or undoing a real run. The app target defines no DEBUG for Swift, so the
/// simulator is what keeps the fixtures out of every device and App Store build, as TeamBillingFixtures.swift does.
enum ReorganizeTeamFixtures {
    static let key = "reorganize_team_fixture"

    static func transport() -> ReorganizeTransport {
        #if targetEnvironment(simulator)
        if let state = UserDefaults.standard.string(forKey: key) {
            return ReorganizeTeamFixtureTransport(state: state)
        }
        #endif
        return ReorganizeAppTransport()
    }
}

#if targetEnvironment(simulator)
/// ReorganizeTeamFixtures.swift: simulator builds only. Every status is read from the server as always, and the
/// team's status (scope=team) gets the team's proposal of one fixture state in place of its own, shaped as
/// apps/reorganize/views.py summary() sends it: "review" (a ready proposal devon made and revised, which the reader
/// is a second manager of, with the team's room short of the suggested sites), "refusal" (the same, whose first apply
/// is refused because devon changed the choices since), "running" (devon's run at work), "applied" (devon's apply,
/// which can be undone), "undone" (devon's undo, with what it put back and left) and "expired" (devon's proposal ran out
/// of its days). Nothing is ever sent but those reads: every lock save, choice, start, revision, apply and undo is
/// answered here, so no run is started and no account, lock or folder changes.
final class ReorganizeTeamFixtureTransport: ReorganizeTransport {
    let state: String
    private let server = ReorganizeAppTransport()
    /// The fixture proposal's decisions_version, raised by every choice and by devon's change in "refusal".
    private var version = 3
    /// Whether "refusal" has refused its one apply.
    private var refused = false
    /// The signed in account's id, from the server's answers, so an apply or undo here is the reader's own.
    private var userId: Any = NSNull()

    init(state: String) {
        self.state = state
    }

    func get(_ path: String, completion: @escaping (ReorganizeFields?) -> Void) {
        server.get(path) { [weak self] fields in
            guard let self, let fields else { return completion(fields) }
            if let userId = fields.raw["user_id"] { self.userId = userId }
            guard path.contains("scope=team"), fields.int("code") == 1 else { return completion(fields) }
            completion(ReorganizeFields(self.teamStatus(fields.raw)))
        }
    }

    func post(_ path: String, parameters: [String: String], completion: @escaping (ReorganizeFields?) -> Void) {
        let answer = self.answer(path, parameters)
        DispatchQueue.main.async { completion(ReorganizeFields(answer)) }
    }

    // MARK: Answers

    private func teamStatus(_ raw: [String: Any]) -> [String: Any] {
        var status = raw
        status["proposal"] = proposal(for: state)
        status["superseded_undo"] = isReady ? ["applied_by": Self.devon, "date": Self.iso(days: -5)] : NSNull()
        // The team's room is short of the two suggested sites, so the review and the confirm say so.
        if isReady, var limits = status["limits"] as? [String: Any] {
            limits["sites_left"] = 0
            status["limits"] = limits
        }
        return status
    }

    private var isReady: Bool { state == "review" || state == "refusal" }

    private func answer(_ path: String, _ parameters: [String: String]) -> [String: Any] {
        switch path {
        case "/reorganize/locks":
            return ["code": 1, "locks": ["keep": Self.paths(parameters["keep"]), "skip": Self.paths(parameters["skip"])], "review": NSNull()]
        case "/reorganize/decisions":
            version += 1
            return ["code": 1, "decisions": [String: Any](), "decisions_version": version, "review": Self.review()]
        case "/reorganize/propose", "/reorganize/revise":
            return ["code": -1, "reason": "already_running", "running_by": Self.devon, "next_date": NSNull(), "limit": NSNull()]
        case "/reorganize/apply":
            // "refusal": devon changed a choice before the reader's first apply, which is refused with the proposal as
            // it is now; the next apply goes through.
            if state == "refusal" && !refused {
                refused = true
                version += 1
                return ["code": -1, "reason": "decisions_changed", "proposal": readyProposal()]
            }
            return ["code": 1, "proposal": appliedProposal(by: me), "folders": [Any](), "setup": NSNull()]
        case "/reorganize/undo":
            var answer = Self.undoOutcome
            answer["code"] = 1
            answer["proposal"] = undoneProposal(by: me)
            answer["folders"] = [Any]()
            return answer
        default:
            return ["code": 1]
        }
    }

    private var me: [String: Any] { ["user_id": userId, "username": "you"] }

    // MARK: Proposals

    private func proposal(for state: String) -> Any {
        switch state {
        case "review", "refusal": return readyProposal()
        case "running": return workingProposal()
        case "applied": return appliedProposal(by: Self.devon)
        case "undone": return undoneProposal(by: Self.devon)
        case "expired": return expiredProposal()
        default: return NSNull()
        }
    }

    private static let devon: [String: Any] = ["user_id": 0, "username": "devon"]

    private func summary(_ status: String) -> [String: Any] {
        ["id": "fixture-team-proposal", "status": status, "scope": "team", "team_id": 0, "level": "reorganize",
         "find_dead": true, "find_sites": true, "site_amount": "some", "max_folder_sites": 50, "instructions": "",
         "progress": ["step": "proposal", "done": 9, "total": 9], "error": NSNull(), "sites": 11,
         "created_date": Self.iso(days: 0), "request_id": "fixture", "revises": "fixture-first-proposal",
         "revision_request": "Put the harbor with the city.", "can_undo": false, "undo_until": NSNull(),
         "failed_revision": NSNull(), "made_by": Self.devon, "made_date": Self.iso(days: -1),
         "revised_by": Self.devon, "revised_date": Self.iso(days: 0), "decided_by": Self.devon,
         "decisions_version": version, "applied_by": NSNull(), "reorganization_id": NSNull(),
         "undone_by": NSNull(), "undone_date": NSNull(), "undo_outcome": NSNull(),
         "decisions": [String: Any](), "proposal": [String: Any](), "suggested_feeds": Self.suggestedFeeds]
    }

    private func readyProposal() -> [String: Any] {
        var proposal = summary("ready")
        proposal["review"] = Self.review()
        return proposal
    }

    private func workingProposal() -> [String: Any] {
        var proposal = summary("working")
        proposal["revises"] = NSNull()
        proposal["revision_request"] = NSNull()
        proposal["revised_by"] = NSNull()
        proposal["revised_date"] = NSNull()
        proposal["made_date"] = Self.iso(days: 0)
        proposal["sites"] = NSNull()
        proposal["progress"] = ["step": "assign", "done": 3, "total": 9]
        proposal["progress_steps"] = [["step": "reading", "count": 11, "state": "done"], ["step": "sketching", "state": "done"],
                                      ["step": "sorting", "state": "current"], ["step": "dead", "state": "pending"],
                                      ["step": "choosing_sites", "state": "pending"], ["step": "assembling", "state": "pending"]]
        return proposal
    }

    private func appliedProposal(by applier: [String: Any]) -> [String: Any] {
        var proposal = summary("applied")
        proposal["applied_by"] = applier
        proposal["applied_date"] = Self.iso(days: 0)
        proposal["reorganization_id"] = 1
        proposal["can_undo"] = true
        proposal["undo_until"] = Self.iso(days: 7)
        proposal["result"] = ["moved": 2, "copied": 0, "folders_created": 0, "folders_changed": 1, "folders_merged": 0,
                              "folders_removed": 0, "muted": 1, "unsubscribed": 0, "added": 1, "icons": 1, "skipped": [Any](),
                              "suggested": 2, "suggested_rejected": 0, "redirected": 0]
        proposal["applied"] = ["lines": ["moved": 2, "folders_changed": 1, "muted": 1, "added": 1, "icons": 1],
                               "skipped_adds": ["site_limit": 1],
                               "skipped": [["id": "m3", "what": "move", "names": ["site": NSNull(), "folder": "City Hall"],
                                            "reason": "folder_changed"]]]
        return proposal
    }

    private func undoneProposal(by undoer: [String: Any]) -> [String: Any] {
        var proposal = appliedProposal(by: Self.devon)
        proposal["status"] = "undone"
        proposal["can_undo"] = false
        proposal["undo_until"] = NSNull()
        proposal["undone_by"] = undoer
        proposal["undone_date"] = Self.iso(days: 0)
        proposal["undo_outcome"] = Self.undoOutcome
        return proposal
    }

    private func expiredProposal() -> [String: Any] {
        var proposal = summary("failed")
        proposal["error"] = "proposal_expired"
        proposal["revises"] = NSNull()
        proposal["revised_by"] = NSNull()
        proposal["created_date"] = Self.iso(days: -8)
        return proposal
    }

    private static let undoOutcome: [String: Any] = [
        "put_back": 6, "replaced": 1, "left": 2,
        "left_items": [["kind": "site", "feed_id": 993009520, "reason": "left_team"],
                       ["kind": "folder", "folder_id": 2, "reason": "kept_for_teammates"]],
        "renamed": [["folder_id": 3, "title": "Wire (2)"]],
    ]

    private static let suggestedFeeds: [String: Any] = [
        "993009511": ["id": 993009511, "feed_title": "Brisk Transit", "feed_link": "https://brisk.example/", "address": "brisk.example",
                      "tagline": "Buses and trains, daily", "num_subscribers": 20, "average_stories_per_month": 12,
                      "favicon_url": NSNull(), "favicon_color": "1e88e5"],
        "993009512": ["id": 993009512, "feed_title": "Ferry Times", "feed_link": "https://ferry.example/", "address": "ferry.example",
                      "tagline": "", "num_subscribers": 8, "average_stories_per_month": 6, "favicon_url": NSNull(), "favicon_color": "43a047"],
    ]

    // MARK: The review

    private static let root = "[]"
    private static let cityHall = "[\"City Hall\"]"
    private static let metro = "[\"Metro\"]"

    private static func side(_ label: String, folder: String) -> [String: Any] {
        ["label": label, "folder_id": folder, "jump": true, "folder_locked": false, "chooser": label == "to",
         "pill": NSNull(), "choices": true, "pressed": false, "declined": false]
    }

    private static func move(_ id: String, feedId: Int, to folder: String, reason: String) -> [String: Any] {
        ["id": id, "feed_id": feedId, "source_id": root, "proposed_id": folder, "destination_id": folder,
         "redirected": false, "removes_copy": false, "outcome": "move", "offered": true, "happens": true, "turned_down": false,
         "filters": ["all"], "reason": reason, "merge_from": NSNull(), "kept_in": NSNull(), "merge_governs": false,
         "fate": NSNull(), "stale": NSNull(), "in": side("from", folder: root), "out": side("to", folder: folder),
         "route": ["buttons": ["move", "both", "stay"], "pressed": "move", "move_disabled": false]]
    }

    private static func folder(_ id: String, name: String, before: Int, after: Int, arrivals: Int = 0, added: Int = 0,
                               departures: Int = 0, nameBefore: String? = nil, icon: [String: Any]? = nil) -> [String: Any] {
        ["id": id, "key": NSNull(), "is_new": false, "name": name, "name_before": nameBefore ?? NSNull(), "parent_name": "",
         "place": [String](), "before": before, "after": after, "arrivals": arrivals, "added": added, "departures": departures,
         "exists": true, "fate": NSNull(), "lock": NSNull(), "own_lock": false, "icon": icon ?? NSNull()]
    }

    private static func card(_ id: String, before: Int, after: Int, ops: [String] = [], arriving: [String] = [],
                             suggested: [String] = [], leaving: [String] = []) -> [String: Any] {
        ["folder_id": id, "filters": ["all"], "count": ["before": before, "after": after], "gone": false, "note": NSNull(),
         "ops": ops, "arriving": arriving, "suggested": suggested, "leaving": leaving, "leaving_mode": "leaving",
         "bulk_by_filter": [String: Any](), "lock_tool": "lock", "locked": false]
    }

    private static func add(_ id: String, feedId: Int, rank: Int) -> [String: Any] {
        ["id": id, "feed_id": feedId, "destination_id": metro, "rank": rank, "in_play": true, "approved": true, "offered": true,
         "happens": true, "filters": ["all", "suggested"], "reason": "Covers the same routes", "rejected": false,
         "can_approve": true, "can_reject": true]
    }

    static func review() -> [String: Any] {
        ["level": "some",
         "titles": ["993009501": "Harbor Watch", "993009508": "Transit Daily", "993009520": "Old Pier Notes",
                    "993009511": "Brisk Transit", "993009512": "Ferry Times"],
         "folders": [root: folder(root, name: "", before: 3, after: 1, departures: 2),
                     cityHall: folder(cityHall, name: "City Hall", before: 1, after: 2, arrivals: 1,
                                      icon: ["id": "i1", "set": "lucide", "icon": "landmark", "color": "#1e88e5", "state": "new"]),
                     metro: folder(metro, name: "Transit", before: 4, after: 7, arrivals: 1, added: 2, nameBefore: "Metro")],
         "moves": [move("m1", feedId: 993009501, to: cityHall, reason: "Covers the city council"),
                   move("m2", feedId: 993009508, to: metro, reason: "Fits with the other transit sites")],
         "ops": [["id": "op2", "type": "rename", "folder_id": metro, "approved": true, "offered": true, "happens": true,
                  "filters": ["all"], "reason": "Says what the folder holds",
                  "detail": ["code": "rename", "old": "Metro", "new": "Transit"]]],
         "dead": [["id": "d1", "feed_id": 993009520, "group": "quiet", "suggest": "mute", "action": "mute", "offered": true,
                   "since": "2024-09", "filters": ["all"], "suggested_choice": true, "kept_by_hand": false]],
         "adds": [add("a1", feedId: 993009511, rank: 1), add("a2", feedId: 993009512, rank: 2)],
         "cards": [card(cityHall, before: 1, after: 2, arriving: ["m1"]),
                   card(metro, before: 4, after: 7, ops: ["op2"], arriving: ["m2"], suggested: ["a1", "a2"]),
                   card(root, before: 3, after: 1, leaving: ["m1", "m2"])],
         "unchanged": [String](),
         "tally": ["approved": 6, "rejected": 0, "open": 0, "moved": 2, "renamed": 1, "muted": 1, "added": 2, "icons": 1,
                   "suggested": 2, "two_folders": 0],
         "dead_groups": [["group": "quiet", "total": 1, "counts": ["mute": 1], "pressed": "mute"]],
         "suggest": ["shown": true, "total": 2, "counts": ["add": 2, "skip": 0], "level": "some", "room": NSNull(), "adding": 2,
                     "frees": 1],
         "outline": [["folder_id": cityHall, "depth": 0, "arrivals": 1, "departures": 0, "after": 2, "gone": false, "locked": false],
                     ["folder_id": metro, "depth": 0, "arrivals": 3, "departures": 0, "after": 7, "gone": false, "locked": false],
                     ["folder_id": root, "depth": 0, "arrivals": 0, "departures": 2, "after": 1, "gone": false, "locked": false]],
         "chooser": [Any](), "can_apply": true]
    }

    // MARK: Helpers

    private static func paths(_ json: String?) -> Any {
        guard let data = json?.data(using: .utf8), let paths = try? JSONSerialization.jsonObject(with: data) else { return [Any]() }
        return paths
    }

    /// An ISO date `days` from now, as the server writes one.
    private static func iso(days: Int) -> String {
        let formatter = ISO8601DateFormatter()
        return formatter.string(from: Date().addingTimeInterval(TimeInterval(days) * 86_400))
    }
}
#endif
