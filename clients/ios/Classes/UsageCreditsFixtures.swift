//
//  UsageCreditsFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// UsageCreditsFixtures.swift: where the usage credits screen (AICreditsView.swift) reads its month: the server, or in
/// a simulator build with the user default usage_credits_fixture set, the server's month with the X feeds of one
/// fixture state laid over it. The app target defines no DEBUG for Swift, so the simulator is what keeps the fixtures
/// out of every device and App Store build, as RelevanceFixtures.swift does.
enum UsageCreditsFixtures {
    static let key = "usage_credits_fixture"

    @MainActor static func model() -> AICreditsModel {
        #if targetEnvironment(simulator)
        if let state = UserDefaults.standard.string(forKey: key) { return UsageCreditsFixtureMonth.model(state: state) }
        #endif
        return AICreditsModel()
    }
}

#if targetEnvironment(simulator)
/// UsageCreditsFixtures.swift: simulator builds only. The signed in account's month, as the server sends it, gets X
/// feeds turned on and this month's X spending in the shape apps/profile/models.py credits_payloads sends it, so a
/// team's X feeds can be looked at on a dev server where X is off, without changing any account:
/// - "teammates": the team's owner (the profile's team role) gets two sites of their own and three teammates' shares,
///   one of them a deleted account's; a teammate gets the team's total alone, with no sites and no shares, as the
///   server sends a teammate; an account on no team gets two sites of its own. Usage billing stays as the server says.
/// - "billed": the same, with usage billing on and 37 credits past the plan's, so the month says who pays for them.
/// Only /analyzer/ai_classifier_usage is asked of the server. /profile/usage_billing_history is answered here with no
/// charges, and every other request (a limit, Stripe, turning usage billing off) gets no answer and is never sent.
/// Nothing is kept in the profile, so the trainer and the settings menu still read the server's month.
@MainActor enum UsageCreditsFixtureMonth {
    static func model(state: String) -> AICreditsModel {
        AICreditsModel(api: AIClassifierAPI(transport: UsageCreditsFixtureTransport(state: state)),
                       readCredits: {
                           let profile = NewsBlurAppDelegate.shared?.dictUserProfile as? [AnyHashable: Any] ?? [:]
                           return AICredits(payload: dressed(profile, state: state))
                       },
                       storeCredits: { _ in })
    }

    /// A response or the profile with its usage_credits month dressed; an older server's ai_credits is left as sent.
    static func dressed(_ response: [AnyHashable: Any], state: String) -> [AnyHashable: Any] {
        guard let usage = response["usage_credits"] as? [String: Any] else { return response }
        var response = response
        response["usage_credits"] = month(usage, state: state)
        return response
    }

    static func month(_ usage: [String: Any], state: String) -> [String: Any] {
        var month = usage
        let isTeammate = AIClassifierValue.bool(month["is_managed_by_team_owner"])
        let isOwner = !isTeammate && TeamPlanViewer.current.isOwner
        let ownSites = [site(910201, "Harbor Pilot", posts: 4, credits: 4),
                        site(910202, "Port Authority", posts: 1, credits: 0.75)]
        // UsageCreditsFixtures.swift: the demo team's members, and a share whose account was deleted (no username).
        let shares = [share(25, "priya", posts: 2, credits: 2), share(931001, nil, posts: 1, credits: 1.5),
                      share(27, "noor", posts: 1, credits: 0.75)]
        let teamShares = isOwner ? shares : []
        // A teammate is sent the team's total, the owner's sites and the shares, and neither list.
        let total = (ownSites + shares).reduce(0) { $0 + ($1["credits"] as? Double ?? 0) }
        let xUsed = isTeammate || isOwner ? total : ownSites.reduce(0) { $0 + ($1["credits"] as? Double ?? 0) }
        let posts = (isTeammate || isOwner ? ownSites + shares : ownSites).reduce(0) { $0 + ($1["posts"] as? Int ?? 0) }

        var x = month["x_feeds"] as? [String: Any] ?? [:]
        x["enabled"] = true
        x["used"] = xUsed
        x["used_usd"] = xUsed / 100
        x["posts"] = posts
        x["feeds"] = isTeammate ? [] : ownSites
        if !teamShares.isEmpty { x["teammates"] = teamShares }

        let used = AIClassifierValue.double(month["used"]) ?? 0
        let oldXUsed = AIClassifierValue.double(month["x_used"]) ?? 0
        let relevance = AIClassifierValue.double(month["relevance_used"]) ?? 0
        var others = max(0, used - oldXUsed)
        if state == "billed" {
            let billed = 37.0
            let included = AIClassifierValue.double(month["included"]) ?? 0
            others = max(others, included + billed - xUsed)
            month["is_usage_billing"] = true
            month["overage_credits"] = billed
            month["overage_usd"] = billed / 100
            month["unbilled_credits"] = billed
            month["unbilled_usd"] = billed / 100
            month["is_paused"] = false
            month["pause_reason"] = NSNull()
            month["is_warning"] = false
            month["forecast"] = NSNull()
            month["monthly_limit"] = NSNull()
            x["can_use"] = true
            x["pause_reason"] = NSNull()
        }
        month["x_used"] = xUsed
        month["used"] = others + xUsed
        month["ai_used"] = others
        if month["classifier_used"] != nil { month["classifier_used"] = max(0, others - relevance) }
        month["x_feeds"] = x
        return month
    }

    private static func site(_ feedId: Int, _ title: String, posts: Int, credits: Double) -> [String: Any] {
        ["feed_id": feedId, "feed_title": title, "feed_address": "", "posts": posts, "credits": credits, "usd": credits / 100]
    }

    private static func share(_ userId: Int, _ username: String?, posts: Int, credits: Double) -> [String: Any] {
        ["user_id": userId, "username": username.map { $0 as Any } ?? NSNull(), "posts": posts, "credits": credits,
         "usd": credits / 100]
    }
}

/// UsageCreditsFixtures.swift: asks the server for the month alone and dresses it; answers the charges itself; sends
/// nothing else.
@MainActor final class UsageCreditsFixtureTransport: AIClassifierTransport {
    let state: String
    private let server = AppDelegateAIClassifierTransport()

    init(state: String) {
        self.state = state
    }

    func get(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void) {
        switch path {
        case "/analyzer/ai_classifier_usage":
            let state = state
            server.get(path, parameters: parameters) { result in
                completion(result.map { response in
                    UsageCreditsFixtureMonth.dressed(response, state: state) as? [String: Any] ?? response
                })
            }
        case "/profile/usage_billing_history":
            DispatchQueue.main.async {
                completion(.success(["code": 0, "invoices": [] as [Any], "upcoming_invoice": NSNull()]))
            }
        default:
            DispatchQueue.main.async { completion(.failure(URLError(.cancelled))) }
        }
    }

    func post(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void) {
        DispatchQueue.main.async { completion(.failure(URLError(.cancelled))) }
    }
}
#endif
