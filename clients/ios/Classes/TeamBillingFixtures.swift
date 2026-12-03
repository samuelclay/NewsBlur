//
//  TeamBillingFixtures.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamBillingFixtures.swift: where the team dialog sends its requests: the server, or in a simulator build with the
/// user default team_billing_fixture set, the server with the owner's billing taken from the fixtures below. The app
/// target defines no DEBUG for Swift, so the simulator is what keeps the fixtures out of every device and App Store
/// build, as RelevanceFixtures.swift does.
enum TeamBillingFixtures {
    @MainActor static func requests() -> TeamRequesting {
        #if targetEnvironment(simulator)
        if let state = UserDefaults.standard.string(forKey: "team_billing_fixture") {
            return TeamBillingFixtureRequests(state: state)
        }
        #endif
        return AppTeamRequests()
    }
}

#if targetEnvironment(simulator)
/// TeamBillingFixtures.swift: simulator builds only. GET /team/ is read from the server as always, and an owner's
/// answer gets the billing of one fixture state in place of the team's own, so the Billing tab's states a demo team
/// is not in can be looked at without changing any account: "paid" (teammates this month, last month billed, the rates
/// agreed and newer rates to come), "open" (last month being billed now), "nothing" (nobody read, last month billed
/// nothing, a move to a plan of the owner's own waiting), "failed" (last month not charged), "ended" (the team's plan
/// ended) and "comp". The rates are the server's own, from the profile's team_rates; the sentences are the server's
/// English ones (apps/team/client_billing.py). Every change the dialog would send gets no answer, so nothing is sent.
@MainActor final class TeamBillingFixtureRequests: TeamRequesting {
    let state: String
    private let server = AppTeamRequests()

    init(state: String) {
        self.state = state
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let state = self.state
        server.get(path, parameters) { response in
            guard path == "/team/", var answer = response as? [String: Any], var team = answer["team"] as? [String: Any],
                  team["role"] as? String == "owner" else { return done(response) }
            let rates = NewsBlurAppDelegate.shared?.dictUserProfile?["team_rates"] as? [String: Any] ?? [:]
            team["billing"] = Self.billing(state, team: team, rates: rates, now: Date())
            if state == "ended" { team["status"] = "inactive" }
            answer["team"] = team
            done(answer)
        }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { done(nil) }
    }

    private static func dollars(_ cents: Int) -> String {
        cents % 100 == 0 ? String(cents / 100) : String(format: "%d.%02d", cents / 100, cents % 100)
    }

    static func billing(_ state: String, team: [String: Any], rates: [String: Any], now: Date) -> [String: Any] {
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC") ?? utc.timeZone
        let monthStart = utc.date(from: utc.dateComponents([.year, .month], from: now)) ?? now
        let nextStart = utc.date(byAdding: .month, value: 1, to: monthStart) ?? now
        let lastStart = utc.date(byAdding: .month, value: -1, to: monthStart) ?? now
        let laterStart = utc.date(byAdding: .month, value: 2, to: monthStart) ?? now
        func month(_ date: Date) -> String {
            String(format: "%04d-%02d", utc.component(.year, from: date), utc.component(.month, from: date))
        }
        func unix(_ date: Date) -> Int { Int(date.timeIntervalSince1970) }
        let englishMonth = DateFormatter()
        englishMonth.locale = Locale(identifier: "en_US_POSIX")
        englishMonth.timeZone = utc.timeZone
        englishMonth.dateFormat = "MMMM"
        let lastName = englishMonth.string(from: lastStart)

        let plan = team["plan"] as? String ?? "team"
        let seatLimit = TeamReadStatus.intValue(team["seat_limit"]) ?? 1
        let members = team["members"] as? [[String: Any]] ?? []
        let owner = members.first { $0["role"] as? String == "owner" }?["username"] as? String ?? ""
        let teammates = members.filter { $0["role"] as? String != "owner" }
        let planRates = rates[plan] as? [String: Any] ?? [:]
        let base = TeamReadStatus.intValue(planRates["base_cents"]) ?? 0
        let teammateRate = TeamReadStatus.intValue(planRates["teammate_cents"]) ?? 0
        let comped = state == "comp"
        let most = base + max(0, seatLimit - 1) * teammateRate

        // TeamBillingFixtures.swift: the first two teammates read this month, the second for part of it.
        let readerCount = state == "nothing" ? 0 : min(2, teammates.count)
        let readers: [[String: Any]] = teammates.prefix(readerCount).enumerated().map { index, member in
            ["user_id": member["user_id"] ?? 0, "username": member["username"] ?? "",
             "first_read_date": unix(monthStart) + (index + 1) * 3 * 86400 + 4 * 3600,
             "cents": comped ? 0 : (index == 0 ? teammateRate : teammateRate * 3 / 4)]
        }
        let sum = readers.reduce(0) { $0 + (TeamReadStatus.intValue($1["cents"]) ?? 0) }
        let rounded = sum / 100 * 100
        let soFar: String
        if readers.isEmpty {
            soFar = "So far this month, no teammate has read a story."
        } else if comped {
            soFar = readers.count == 1 ? "So far this month, 1 teammate has read a story." :
                "So far this month, \(readers.count) teammates have read a story."
        } else {
            soFar = "So far this month, \(readers.count) \(readers.count == 1 ? "teammate has" : "teammates have") read a story: " +
                "$\(dollars(rounded)) if they stay on the team until the month ends."
        }

        var billing: [String: Any] = [
            "currency": "usd", "provider": comped ? "comp" : "stripe", "comped": comped,
            "month": month(monthStart), "month_start": unix(monthStart), "month_end": unix(nextStart),
            "billed_since": comped ? NSNull() : unix(lastStart) as Any, "span_start": comped ? NSNull() : unix(monthStart) as Any,
            "paid_through": comped ? NSNull() : unix(state == "ended" ? monthStart : nextStart) as Any,
            "last_payment": comped ? NSNull() : ["payment_id": 4242, "date": unix(monthStart) + 3600, "cents": base + teammateRate] as Any,
            "pending_plan": state == "nothing" ? "pro" : NSNull(),
            "rates": rates, "offered_rates": rates,
            "base_cents": comped ? 0 : base, "teammate_cents": comped ? 0 : teammateRate,
            "most_a_month_cents": comped ? 0 : most,
            "most_a_month_message": comped ? NSNull() : "At its maximum size of \(seatLimit) \(seatLimit == 1 ? "person" : "people"), " +
                "the team costs at most $\(dollars(most)) a month." as Any,
            "active_teammates": readers, "teammates_so_far_cents": sum, "teammates_so_far_rounded_cents": rounded,
            "so_far_message": soFar,
            "last_month": NSNull(), "agreed": NSNull(), "next_rates": NSNull(),
        ]
        guard !comped else { return billing }

        let lastCents = teammateRate
        var last: [String: Any] = ["month": month(lastStart), "span_start": unix(lastStart), "span_end": unix(monthStart),
                                   "teammates": 1, "teammates_cents": lastCents, "billed_cents": 0, "billed_date": NSNull()]
        switch state {
        case "open":
            last["status"] = "open"
            last["message"] = "In \(lastName), 1 teammate read a story, and $\(dollars(lastCents)) for them is being billed now."
        case "nothing":
            last["status"] = "billed_nothing"
            last["teammates"] = 0
            last["teammates_cents"] = 0
            last["message"] = "No teammate read a story in \(lastName), so nothing is billed for teammates."
        case "failed":
            last["status"] = "failed"
            last["message"] = "In \(lastName), 1 teammate read a story, which came to $\(dollars(lastCents)). It wasn't charged, " +
                "and NewsBlur will settle it with you."
        default:
            last["status"] = "billed"
            last["billed_cents"] = lastCents
            last["billed_date"] = unix(monthStart) + 300
            last["message"] = "In \(lastName), 1 teammate read a story, and $\(dollars(lastCents)) was billed for them."
        }
        billing["last_month"] = last
        billing["agreed"] = ["username": owner, "date": unix(lastStart) + 9 * 86400, "plan": plan,
                             "rate_version": rates["version"] ?? 1, "seat_limit": seatLimit]
        if state == "paid" {
            var next = rates
            next["from_month"] = unix(laterStart)
            next["month"] = month(laterStart)
            next["base_cents"] = base
            next["teammate_cents"] = teammateRate
            next["message"] = "From \(englishMonth.string(from: laterStart)) 1, \(utc.component(.year, from: laterStart)), your team's plan " +
                "costs $\(dollars(base)) a month, plus $\(dollars(teammateRate)) for each other teammate who reads a story that month."
            billing["next_rates"] = next
        }
        return billing
    }
}
#endif
