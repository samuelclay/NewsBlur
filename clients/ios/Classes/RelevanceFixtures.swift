//
//  RelevanceFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// RelevanceFixtures.swift: where "Why it's here" and "What relevance has learned" send their requests: the server,
/// or in a simulator build with relevance_fixture set, the fixtures below. The app target defines no DEBUG for Swift,
/// so the simulator is what keeps the fixtures out of every device and App Store build.
enum RelevanceRequests {
    @MainActor static func make(viewerId: Int?) -> TeamRequesting {
        #if targetEnvironment(simulator)
        if RelevanceFixtureRequests.enabled { return RelevanceFixtureRequests(viewerId: viewerId) }
        #endif
        return AppTeamRequests()
    }
}

#if targetEnvironment(simulator)
/// RelevanceFixtures.swift: simulator builds only. With the user default relevance_fixture set, "What relevance has learned"
/// (RelevanceLearnedView.swift) and "Why it's here" (RelevanceWhy.swift) answer from the fixtures below instead of the
/// server, so states an account rarely shows (AI matching resting on the month's credits, an interest learned from
/// presses with its stories, a story placed by an interest) can be looked at without changing any account. Every save
/// gets no answer, so nothing is sent anywhere.
@MainActor final class RelevanceFixtureRequests: TeamRequesting {
    static var enabled: Bool { UserDefaults.standard.string(forKey: "relevance_fixture") != nil }

    let viewerId: Int

    init(viewerId: Int?) {
        self.viewerId = viewerId ?? 1
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let answer = Self.answer(path, team: parameters["scope"] == "team", viewerId: viewerId)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(answer) }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(nil) }
    }

    static func day(_ daysAgo: Double) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.string(from: Date().addingTimeInterval(-daysAgo * 86400))
    }

    static func answer(_ path: String, team: Bool, viewerId: Int) -> [String: Any] {
        let scope = team ? "team" : "personal"
        switch path {
        case "/relevance/profile":
            return ["code": 1, "scope": scope, "exists": true, "learned": !team, "rebuilding": !team, "state": "built",
                    "reset_date": team ? NSNull() : day(12) as Any, "presses": 6, "examples": ["total": 9], "sites": 2,
                    "totals": ["stories_read": 41, "saves_and_shares": 3, "presses": 6, "people": team ? 5 : 1]]
        case "/relevance/interests":
            let learned: [String: Any] = [
                "id": "fx1", "label": "Harbor cranes", "description": "Port automation and the cranes that load container ships.",
                "direction": 1, "strength": 3, "source": "learned", "set_by_hand": false, "paused": false, "removed": false,
                "counts": true, "added_by": NSNull(), "added_by_username": NSNull(), "edited_by": NSNull(),
                "edited_by_username": NSNull(),
                "evidence": [
                    ["story_hash": "134:fx0001", "story_feed_id": 134, "story_title": "New cranes arrive at the north terminal",
                     "story_permalink": "https://example.com/cranes", "value": 1, "supports": true, "user_id": viewerId,
                     "username": "you"],
                    ["story_hash": "134:fx0002", "story_feed_id": 134, "story_title": "Automated berths open next spring",
                     "story_permalink": "https://example.com/berths", "value": 1, "supports": true, "user_id": 25,
                     "username": "priya"],
                    ["story_hash": "9:fx0003", "story_feed_id": 9, "story_title": "Crane operators vote on a new contract",
                     "story_permalink": "https://example.com/vote", "value": -1, "supports": false, "user_id": 24,
                     "username": "devon"]]]
            let added: [String: Any] = [
                "id": "fx2", "label": "City council votes", "description": "Votes and meetings of the city council.",
                "direction": 1, "strength": 2, "source": "added", "set_by_hand": true, "paused": true, "removed": false,
                "counts": false, "added_by": team ? 25 : viewerId, "added_by_username": team ? "priya" : "you",
                "edited_by": team ? 24 : NSNull() as Any, "edited_by_username": team ? "devon" : NSNull() as Any, "evidence": []]
            let less: [String: Any] = [
                "id": "fx3", "label": "Crypto prices", "description": "Daily moves in cryptocurrency prices.",
                "direction": -1, "strength": 1, "source": "added", "set_by_hand": true, "paused": false, "removed": true,
                "counts": false, "added_by": viewerId, "added_by_username": "you", "edited_by": NSNull(),
                "edited_by_username": NSNull(), "evidence": []]
            // RelevanceFixtures.swift: matching's credits as apps/analyzer/ai_credits.py included_only_state sends them, a
            // figure that moves in steps of 0.05, so one side reads whole credits and the other "Less than 1 credit".
            return ["code": 1, "scope": scope, "revision": 7, "interests": [learned, added, less],
                    "learning": ["available": true, "learned_date": day(2), "presses_since": 1, "learns_after": 3],
                    "matching": ["resting": !team, "reason": team ? NSNull() as Any : "credits", "until": "2027-01-01",
                                 "used": ["relevance_matching": team ? 0.35 : 12.35], "available": true]]
        case "/relevance/history":
            return ["code": 1, "scope": scope, "next_cursor": NSNull(), "press_count": 2, "own_press_count": 1,
                    "presses": [
                        ["story_hash": "134:fx0001", "story_feed_id": 134, "story_title": "New cranes arrive at the north terminal",
                         "story_permalink": "https://example.com/cranes", "date": day(1), "value": 1, "user_id": viewerId,
                         "username": "maya"],
                        ["story_hash": "9:fx0003", "story_feed_id": 9, "story_title": "Crane operators vote on a new contract",
                         "story_permalink": "https://example.com/vote", "date": day(9), "value": -1, "user_id": team ? 24 : viewerId,
                         "username": team ? "devon" : "maya"]]]
        case "/relevance/contributions":
            return ["code": 1, "scope": scope, "next_cursor": NSNull(), "team_total": 12,
                    "team_totals": ["read": 9, "saves_and_shares": 1, "presses": 2],
                    "contributions": [
                        ["story_hash": "134:fx0004", "story_feed_id": 134, "story_title": "Harbor dredging resumes",
                         "story_permalink": "https://example.com/dredging", "date": day(0.1), "kind": "read", "seconds": 95,
                         "excluded": false],
                        ["story_hash": "9:fx0005", "story_feed_id": 9, "story_title": "Ferry schedules for the holidays",
                         "story_permalink": "https://example.com/ferry", "date": day(3), "kind": "save", "excluded": false]]]
        case "/relevance/sites":
            return ["code": 1, "scope": scope, "next_cursor": NSNull(),
                    "sites": [["feed_id": 134, "affinity": 0.31, "direction": 1, "stories": 18, "read": 14, "measured": true,
                               "long_reads": 4, "saves": 1, "shares": 0, "trained": 1],
                              ["feed_id": 9, "affinity": -0.12, "direction": -1, "stories": 22, "read": 3, "measured": true,
                               "long_reads": 0, "saves": 0, "shares": 0, "trained": 0]]]
        case "/relevance/why":
            return ["code": 1, "story_hash": "134:fx0009", "story_feed_id": 134, "tier": 1, "score": 0.42,
                    "ranked_by": ["scope": "team", "team_name": TeamFeedList.shared.teamName],
                    "reasons": [
                        ["kind": "interest", "label": "Harbor cranes", "direction": 1,
                         "description": "Port automation and the cranes that load container ships."],
                        ["kind": "interest", "label": NSNull(), "direction": 1],
                        ["kind": "similar", "sign": 1, "decided": false, "examples": [
                            ["story_hash": "134:fx0001", "story_feed_id": 134, "story_title": "New cranes arrive at the north terminal",
                             "story_permalink": "https://example.com/cranes", "example": "more", "expired": false,
                             "user_id": 25, "username": "priya"],
                            ["story_hash": "9:fx0005", "story_feed_id": 9, "story_title": "Ferry schedules for the holidays",
                             "story_permalink": "https://example.com/ferry", "example": "save", "expired": true]]]],
                    "feeds": [:]]
        default:
            return ["code": -1, "reason": "invalid", "message": ""]
        }
    }

    /// With relevance_fixture set to "stale", new stories fetched for a list in relevance order (RealtimeUpdates.swift)
    /// are answered as the server answers a list whose order has run out (apps/relevance/order.py respond), which
    /// otherwise takes an hour of the list sitting unused.
    nonisolated static func arrivalAnswer(_ answer: [String: Any]) -> [String: Any] {
        guard UserDefaults.standard.string(forKey: "relevance_fixture") == "stale" else { return answer }
        var refused = answer
        refused["code"] = -1
        refused["relevance_reason"] = "snapshot_expired"
        refused["message"] = "Refresh to see the latest order."
        ["relevance_snapshot", "relevance_counts", "relevance_hidden", "relevance_newest"].forEach { refused[$0] = nil }
        refused["stories"] = (answer["stories"] as? [[String: Any]] ?? []).map { story in
            story.filter { $0.key != "relevance_tier" && $0.key != "relevance_rank" }
        }
        return refused
    }
}
#endif
