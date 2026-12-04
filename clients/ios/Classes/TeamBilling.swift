//
//  TeamBilling.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamBilling.swift: the rules of a team's plan in the app, kept apart from drawing so NewsBlurTests/TeamBillingTests.swift
/// can check them. A team plan is billed by use, a base a month and an amount for each other teammate who reads a story
/// that month, and is bought and managed on the web only (PREMIUM_TEAM.md, decided on 2026-12-02). So the app reads what
/// the server says and links to the web: the team dialog's Billing tab from the owner's billing in GET /team/
/// (apps/team/client_billing.py owner_billing, the web's reader_team.js make_billing_tab), and the premium screen's
/// "For teams" row from the profile's team fields, team_rates and team_plans_url (apps/team/models.py team_plan_fields,
/// the web's common/team_plans.js card). The app holds no price, rate, limit or sentence of the server's. The drawing
/// is TeamPlansView.swift's.

/// The two team plans, lowest first (apps/team/stripe_billing.py TEAM_PLANS).
enum TeamPlans {
    static let all = ["team", "team_enterprise"]

    static func isTeamPlan(_ plan: String?) -> Bool {
        guard let plan else { return false }
        return all.contains(plan)
    }
}

/// TeamBilling.swift: a sentence the server sends, or nil when it sends none.
private func serverText(_ value: Any?) -> String? {
    (value as? String).flatMap { $0.isEmpty ? nil : $0 }
}

/// TeamBilling.swift: the server's money is a whole number of cents with its currency beside it, written with the
/// platform's currency formatter in the interface language and Latin digits, without cents when there are none, as the
/// web writes it (common/team_plans.js format_money): "$49", "$10.25".
enum TeamMoney {
    static func text(_ cents: Int, currency: String?) -> String {
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.locale = Locale(identifier: TeamReadStatus.language + "@numbers=latn")
        formatter.currencyCode = (currency ?? "usd").uppercased()
        let whole = cents % 100 == 0
        formatter.minimumFractionDigits = whole ? 0 : 2
        formatter.maximumFractionDigits = whole ? 0 : 2
        let amount = NSDecimalNumber(mantissa: UInt64(abs(cents)), exponent: -2, isNegative: cents < 0)
        return formatter.string(from: amount) ?? ""
    }
}

/// TeamBilling.swift: a team billing month, "2027-10", named "October 2027". Team months are calendar months in UTC,
/// so the name comes from the month's own numbers on the UTC calendar, never from a time in the reader's zone, where
/// 00:00 UTC on the 1st is still the month before west of UTC (common/team_plans.js format_month).
enum TeamMonth {
    static func name(_ month: String?) -> String {
        let parts = (month ?? "").split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0].count == 4, parts[1].count == 2, let year = Int(parts[0]), let number = Int(parts[1]),
              (1...12).contains(number), let utc = TimeZone(identifier: "UTC") else { return "" }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = utc
        guard let first = calendar.date(from: DateComponents(year: year, month: number, day: 1)) else { return "" }
        let formatter = DateFormatter()
        formatter.calendar = calendar
        formatter.timeZone = utc
        formatter.locale = Locale(identifier: TeamReadStatus.language + "@numbers=latn")
        formatter.setLocalizedDateFormatFromTemplate("yMMMM")
        return formatter.string(from: first)
    }
}

/// TeamBilling.swift: billing's times are Unix seconds (apps/team/client_billing.py), shown in the reader's own zone.
enum TeamUnixTime {
    static func date(_ value: Any?) -> Date? {
        guard let number = value as? NSNumber else { return nil }
        return Date(timeIntervalSince1970: number.doubleValue)
    }
}

/// A rates object (team_rates, billing.rates, billing.next_rates; apps/team/client_billing.py rates_canonical): each
/// plan's base a month and its amount for each other teammate who reads a story that month, in cents, with the
/// server's sentence saying them.
struct TeamRates: Equatable {
    struct Plan: Equatable {
        let baseCents: Int
        let teammateCents: Int
        let message: String?
    }

    /// The version a checkout on the web agrees to.
    let version: Int?
    let currency: String
    let plans: [String: Plan]

    init?(json: Any?) {
        guard let rates = json as? [String: Any] else { return nil }
        var plans: [String: Plan] = [:]
        for plan in TeamPlans.all {
            guard let entry = rates[plan] as? [String: Any], let base = TeamReadStatus.intValue(entry["base_cents"]),
                  let teammate = TeamReadStatus.intValue(entry["teammate_cents"]) else { continue }
            plans[plan] = Plan(baseCents: base, teammateCents: teammate, message: serverText(entry["message"]))
        }
        guard !plans.isEmpty else { return nil }
        self.version = TeamReadStatus.intValue(rates["version"])
        self.currency = rates["currency"] as? String ?? "usd"
        self.plans = plans
    }

    subscript(plan: String) -> Plan? { plans[plan] }
}

// MARK: - The owner's billing

/// A teammate other than the owner who read a story in the part of this month the owner pays for, with what they cost
/// if they stay on the team until the month ends (billing.active_teammates).
struct TeamBillingReader: Equatable, Identifiable {
    let userId: Int
    let username: String
    let firstReadDate: Date?
    let cents: Int

    var id: Int { userId }
}

/// The bill for last month's teammates (billing.last_month).
struct TeamLastMonth: Equatable {
    enum Status: Equatable {
        /// The month ended and its teammates are being put on the 1st's bill now.
        case open
        case billed
        /// No teammate read, or they came to under a dollar.
        case billedNothing
        /// Stripe never billed it ("failed"), or its payment was taken back ("waived"): it wasn't charged.
        case notCharged
    }

    let month: String
    let status: Status
    let teammatesCents: Int
    let billedCents: Int
    let billedDate: Date?
    let message: String?

    init?(json: Any?) {
        guard let last = json as? [String: Any] else { return nil }
        self.month = last["month"] as? String ?? ""
        switch last["status"] as? String {
        case "open": self.status = .open
        case "billed": self.status = .billed
        case "billed_nothing": self.status = .billedNothing
        default: self.status = .notCharged
        }
        self.teammatesCents = TeamReadStatus.intValue(last["teammates_cents"]) ?? 0
        self.billedCents = TeamReadStatus.intValue(last["billed_cents"]) ?? 0
        self.billedDate = TeamUnixTime.date(last["billed_date"])
        self.message = serverText(last["message"])
    }
}

/// The team's billing, which only its owner's answers carry (apps/team/client_billing.py owner_billing). Managers and
/// members get none.
struct TeamDialogBilling: Equatable {
    let currency: String
    /// NewsBlur gives the team its plan: nothing to pay, and no money to show.
    let comped: Bool
    /// This month on the UTC calendar, "2027-10".
    let month: String?
    let paidThrough: Date?
    let lastPaymentId: Int?
    let lastPaymentDate: Date?
    let lastPaymentCents: Int?
    /// A switch to a plan of the owner's own, waiting for the end of the period paid for.
    let pendingPlan: String?
    /// Both plans' rates in force for this team this month.
    let rates: TeamRates?
    let mostAMonthMessage: String?
    let readers: [TeamBillingReader]
    let soFarCents: Int
    let soFarRoundedCents: Int
    let soFarMessage: String?
    let lastMonth: TeamLastMonth?
    let agreedUsername: String?
    let agreedDate: Date?
    let agreedPlan: String?
    let agreedSeatLimit: Int?
    /// Newer rates the owner was emailed about, from the month they start in, "2027-08", with the server's sentence.
    let nextRatesMonth: String?
    let nextRatesMessage: String?

    init?(json: Any?) {
        guard let billing = json as? [String: Any] else { return nil }
        self.currency = billing["currency"] as? String ?? "usd"
        self.comped = (billing["comped"] as? NSNumber)?.boolValue == true || billing["provider"] as? String == "comp"
        self.month = billing["month"] as? String
        self.paidThrough = TeamUnixTime.date(billing["paid_through"])
        let payment = billing["last_payment"] as? [String: Any]
        self.lastPaymentId = TeamReadStatus.intValue(payment?["payment_id"])
        self.lastPaymentDate = TeamUnixTime.date(payment?["date"])
        self.lastPaymentCents = TeamReadStatus.intValue(payment?["cents"])
        self.pendingPlan = serverText(billing["pending_plan"])
        self.rates = TeamRates(json: billing["rates"])
        self.mostAMonthMessage = serverText(billing["most_a_month_message"])
        self.readers = (billing["active_teammates"] as? [[String: Any]] ?? []).compactMap { reader in
            guard let userId = TeamReadStatus.intValue(reader["user_id"]) else { return nil }
            return TeamBillingReader(userId: userId, username: reader["username"] as? String ?? "",
                                     firstReadDate: TeamUnixTime.date(reader["first_read_date"]),
                                     cents: TeamReadStatus.intValue(reader["cents"]) ?? 0)
        }
        self.soFarCents = TeamReadStatus.intValue(billing["teammates_so_far_cents"]) ?? 0
        self.soFarRoundedCents = TeamReadStatus.intValue(billing["teammates_so_far_rounded_cents"]) ?? 0
        self.soFarMessage = serverText(billing["so_far_message"])
        self.lastMonth = TeamLastMonth(json: billing["last_month"])
        let agreed = billing["agreed"] as? [String: Any]
        self.agreedUsername = agreed?["username"] as? String
        self.agreedDate = TeamUnixTime.date(agreed?["date"])
        self.agreedPlan = agreed?["plan"] as? String
        self.agreedSeatLimit = TeamReadStatus.intValue(agreed?["seat_limit"])
        let next = billing["next_rates"] as? [String: Any]
        self.nextRatesMonth = next?["month"] as? String
        self.nextRatesMessage = serverText(next?["message"])
    }
}

/// One row's value in the Billing tab: what it says, and the line under it.
struct TeamBillingLine: Equatable {
    let title: String
    var detail: String?
}

/// A teammate who read this month, as the Billing tab lists them.
struct TeamBillingReaderLine: Equatable, Identifiable {
    let id: Int
    let name: String
    let detail: String
    /// What they cost, or nil for a comp, which lists who read with no money.
    let amount: String?
}

/// This month's teammates who read: the month's name, the server's sentence, each reader, and the total so far.
struct TeamBillingMonth: Equatable {
    let title: String
    let sentence: String?
    let readers: [TeamBillingReaderLine]
    /// The total the 1st's bill charges if nobody leaves, rounded down to whole dollars, and the sum before rounding
    /// when it differs. Nil for a comp, or with nobody to add up.
    let total: TeamBillingLine?
}

/// The Billing tab as the owner reads it (reader_team.js make_billing_tab). Every row is read only: the plan, its size
/// and its card are changed on the web.
struct TeamBillingTab: Equatable {
    let plan: String
    let ended: Bool
    let comped: Bool
    /// The plan and its rates this month, that NewsBlur comps it, or when it ended.
    var planLine: TeamBillingLine
    var lastPayment: TeamBillingLine?
    /// The invoice of the last payment on the web (/profile/invoice/<payment_id>/).
    var invoicePath: String?
    var paidThrough: String?
    var comingUp: TeamBillingLine?
    var newRates: TeamBillingLine?
    var agreed: TeamBillingLine?
    var month: TeamBillingMonth?
    var lastMonth: TeamBillingLine?
    var lastMonthTitle: String?
    /// The team's maximum size, and how many people are on it now.
    var maximumSize: TeamBillingLine
    /// The most a month can cost at that size, in the server's words; nil for a comp.
    var mostAMonth: String?
}

enum TeamBillingRules {
    /// Whether the viewer gets the Billing tab: the owner, whose answers alone carry billing (reader_team.js tabs). It
    /// reads the role and the payload and formats nothing, so the tab bar can ask on every redraw.
    static func isShown(_ team: TeamDialogTeam?) -> Bool {
        guard let team else { return false }
        return team.role == "owner" && team.billing != nil
    }

    /// The Billing tab, the owner's alone: nil for anyone else, whose answers carry no billing (reader_team.js tabs,
    /// billing_state). A comp shows that it is free and none of the money; a team whose plan ended shows when. It
    /// formats every reader's amount and date, so the dialog builds it only to draw the tab, once for each payload
    /// (TeamDialogModel.billingTab in TeamDialogView.swift).
    static func tab(_ team: TeamDialogTeam) -> TeamBillingTab? {
        guard isShown(team), let billing = team.billing else { return nil }
        let ended = !team.isActive
        let money = { (cents: Int) in TeamMoney.text(cents, currency: billing.currency) }
        var tab = TeamBillingTab(plan: team.plan, ended: ended, comped: billing.comped,
                                 planLine: TeamBillingLine(title: TeamDialogText.planName(team.plan)),
                                 maximumSize: TeamBillingText.maximumSize(team))
        if ended {
            tab.planLine.detail = billing.paidThrough.map { String(format: NBLocalization.text("Ended on %@"), TeamDialogDates.day($0)) } ??
                NBLocalization.text("Ended")
        } else if billing.comped {
            tab.planLine.detail = NBLocalization.text("NewsBlur comps this team, so there's nothing to pay.")
        } else {
            tab.planLine.detail = billing.rates?[team.plan]?.message
            if let cents = billing.lastPaymentCents {
                tab.lastPayment = TeamBillingLine(title: String(format: NBLocalization.text("%1$@ on %2$@"), money(cents),
                                                                TeamDialogDates.day(billing.lastPaymentDate)))
                tab.invoicePath = billing.lastPaymentId.map { "/profile/invoice/\($0)/" }
            }
            tab.paidThrough = billing.paidThrough.map { TeamDialogDates.day($0) }
            if let pending = billing.pendingPlan {
                let title = billing.paidThrough.map {
                    String(format: NBLocalization.text("Moves to %1$@ on %2$@"), TeamDialogText.planName(pending), TeamDialogDates.day($0))
                } ?? String(format: NBLocalization.text("Moves to %@ when this month ends"), TeamDialogText.planName(pending))
                tab.comingUp = TeamBillingLine(title: title, detail: TeamPlans.isTeamPlan(pending) ?
                    NBLocalization.text("The team keeps its current plan until then.") :
                    NBLocalization.text("The team ends that day, and everyone on it goes back to their own plan."))
            }
            if let month = billing.nextRatesMonth {
                tab.newRates = TeamBillingLine(title: String(format: NBLocalization.text("From %@"), TeamMonth.name(month)),
                                               detail: billing.nextRatesMessage)
            }
            if let username = billing.agreedUsername {
                tab.agreed = TeamBillingLine(
                    title: String(format: NBLocalization.text("%1$@ agreed on %2$@"), username, TeamDialogDates.day(billing.agreedDate)),
                    detail: billing.agreedSeatLimit.map {
                        TeamReadStatus.plural(NBLocalization.text("For %2$@, at a maximum size of %1$@ people"),
                                              [NSNumber(value: $0), TeamDialogText.planName(billing.agreedPlan ?? team.plan) as NSString])
                    })
            }
        }
        if !ended, billing.soFarMessage != nil || !billing.readers.isEmpty {
            let readers = billing.readers.map {
                TeamBillingReaderLine(id: $0.userId, name: $0.username,
                                      detail: String(format: NBLocalization.text("First read on %@"), TeamDialogDates.shortDay($0.firstReadDate)),
                                      amount: billing.comped ? nil : money($0.cents))
            }
            var total: TeamBillingLine?
            if !billing.comped, !readers.isEmpty {
                total = TeamBillingLine(title: money(billing.soFarRoundedCents), detail: billing.soFarRoundedCents == billing.soFarCents ? nil :
                    String(format: NBLocalization.text("%@ before rounding down to whole dollars"), money(billing.soFarCents)))
            }
            tab.month = TeamBillingMonth(title: TeamMonth.name(billing.month), sentence: billing.soFarMessage, readers: readers, total: total)
        }
        if !billing.comped, let last = billing.lastMonth {
            let status: String
            switch last.status {
            case .billed:
                status = String(format: NBLocalization.text("%1$@, billed on %2$@"), money(last.billedCents), TeamDialogDates.day(last.billedDate))
            case .open:
                status = String(format: NBLocalization.text("%@, being billed now"), money(last.teammatesCents))
            case .billedNothing:
                status = NBLocalization.text("Nothing billed")
            case .notCharged:
                status = NBLocalization.text("Not charged")
            }
            tab.lastMonthTitle = TeamMonth.name(last.month)
            tab.lastMonth = TeamBillingLine(title: status, detail: last.message)
        }
        tab.mostAMonth = billing.comped ? nil : billing.mostAMonthMessage
        return tab
    }
}

/// TeamBilling.swift: the team's sentences about its plan and size, the web's where the web has one (reader_team.js).
enum TeamBillingText {
    /// What a manager or member reads about the team's plan, in the Members tab, since billing is the owner's alone.
    static func teammateLine(_ team: TeamDialogTeam) -> String {
        let owner = team.owner?.username ?? NBLocalization.text("The owner")
        if !team.isActive {
            return String(format: NBLocalization.text("The team's plan has ended. When %@ pays for it again, the team comes straight back."), owner)
        }
        return String(format: NBLocalization.text("%@ owns this team and pays for its plan."), owner)
    }

    /// The team's maximum size, owner included, and how many people are on it now.
    static func maximumSize(_ team: TeamDialogTeam) -> TeamBillingLine {
        TeamBillingLine(title: team.seatLimit.map { TeamReadStatus.plural(NBLocalization.text("%@ people"), [NSNumber(value: $0)]) } ?? "",
                        detail: TeamReadStatus.plural(NBLocalization.text("%@ people are on the team now."), [NSNumber(value: team.seatsUsed)]))
    }
}

// MARK: - The premium screen's "For teams" row

/// The account as the premium screen's team row reads it: the team fields of the profile the feed list loads
/// (apps/team/models.py team_plan_fields), the rates sold now (team_rates) and where team plans are bought and managed
/// on the web (team_plans_url). Each team field is nil for an account on no team.
struct TeamPlanViewer: Equatable {
    var teamPlan: String?
    var teamRole: String?
    /// The owner's only: "stripe", or "comp" for a team NewsBlur comps.
    var billingProvider: String?
    var paidThrough: Date?
    var pendingPlan: String?
    var isPendingOwner = false
    /// What the teammate asked to take the team over pays from the day they pay, nil when the profile doesn't say.
    var transferBaseCents: Int?
    var transferTeammateCents: Int?
    /// The plan of a team this account owns whose plan has ended, which paying for again brings back.
    var ownedInactivePlan: String?
    var rates: TeamRates?
    /// The web page where this account buys or manages a team plan: the team dialog's Billing tab for the owner of an
    /// active team, the upgrade dialog's "For teams" row for everyone else.
    var plansURL: URL?

    init(teamPlan: String? = nil, teamRole: String? = nil, billingProvider: String? = nil, paidThrough: Date? = nil,
         pendingPlan: String? = nil, isPendingOwner: Bool = false, transferBaseCents: Int? = nil, transferTeammateCents: Int? = nil,
         ownedInactivePlan: String? = nil, rates: TeamRates? = nil, plansURL: URL? = nil) {
        self.teamPlan = teamPlan
        self.teamRole = teamRole
        self.billingProvider = billingProvider
        self.paidThrough = paidThrough
        self.pendingPlan = pendingPlan
        self.isPendingOwner = isPendingOwner
        self.transferBaseCents = transferBaseCents
        self.transferTeammateCents = transferTeammateCents
        self.ownedInactivePlan = ownedInactivePlan
        self.rates = rates
        self.plansURL = plansURL
    }

    init(profile: [AnyHashable: Any]?) {
        let profile = profile ?? [:]
        self.teamPlan = profile["team_plan"] as? String
        self.teamRole = profile["team_role"] as? String
        self.billingProvider = profile["team_billing_provider"] as? String
        self.paidThrough = TeamUnixTime.date(profile["team_paid_through"])
        self.pendingPlan = profile["team_pending_plan"] as? String
        self.isPendingOwner = (profile["team_is_pending_owner"] as? NSNumber)?.boolValue == true
        self.transferBaseCents = TeamReadStatus.intValue(profile["team_transfer_base_cents"])
        self.transferTeammateCents = TeamReadStatus.intValue(profile["team_transfer_teammate_cents"])
        self.ownedInactivePlan = profile["team_owned_inactive_plan"] as? String
        self.rates = TeamRates(json: profile["team_rates"])
        self.plansURL = (profile["team_plans_url"] as? String).flatMap(URL.init(string:)).flatMap {
            ["https", "http"].contains($0.scheme?.lowercased() ?? "") ? $0 : nil
        }
    }

    var isOwner: Bool { teamPlan != nil && teamRole == "owner" }

    /// Taking the team over costs nothing only when the server says both its prices are 0 (common/team_plans.js
    /// take_over_is_free). A price missing from the profile is not a comp: the button goes to the web, where the
    /// server answers.
    var takeOverIsFree: Bool { transferBaseCents == 0 && transferTeammateCents == 0 }

    /// The currency of the rates sold now, which a take over pays in too.
    var currency: String { rates?.currency ?? "usd" }
}

/// What one team card says and does for this account (common/team_plans.js card). Nothing is bought here: a card that
/// would buy says what buying does, and the row's link opens the web.
struct TeamPlanCard: Equatable {
    enum Kind: Equatable {
        /// On no team: starting one on the web makes this account its owner.
        case start
        /// The owner of a team whose plan ended pays for it again on the web, on the plan it had or on the other one.
        case renew, renewOn
        /// The teammate the owner asked to take the team over pays for its plan on the web; a comp is accepted in the
        /// team dialog.
        case takeOver, takeOverComped
        /// The owner's team plan, with a way to the Billing tab.
        case current
        /// The owner's other team plan: a team Stripe bills switches on the web, and a comp is changed by NewsBlur.
        case otherOnWeb, comped
        /// A manager or member: their team's plan, which the owner manages, and the plan they aren't on.
        case teammate, teammateOther
    }

    let plan: String
    var kind: Kind
    var date: Date?
    var pendingPlan: String?
    var provider: String?

    /// The tab of the team dialog the card's button opens, or nil when it has none: Billing is the owner's, and a
    /// teammate sees the team, or accepts a comp, in Members.
    var teamTab: TeamDialogTab? {
        switch kind {
        case .current, .comped: return .billing
        case .teammate, .takeOverComped: return .members
        default: return nil
        }
    }
}

/// TeamBilling.swift: the App Store storefronts whose rules let an app link to a purchase outside it, which the "Open on
/// the web" button under team plans is (PREMIUM_TEAM.md, decided on 2026-12-03). Everywhere else the apps say that team
/// plans are managed on the web, with no button. A storefront is named by the three letter country code StoreKit gives
/// it (Storefront.countryCode, ISO 3166-1 alpha-3), so allowing another country is one more entry here.
enum TeamStorefronts {
    static let linkingOut: Set<String> = ["USA"]

    /// Whether a storefront allows the link. One that can't be read doesn't.
    static func allowLinkOut(_ countryCode: String?) -> Bool {
        guard let code = countryCode?.trimmingCharacters(in: .whitespaces).uppercased(), !code.isEmpty else { return false }
        return linkingOut.contains(code)
    }
}

/// TeamBilling.swift: reads this device's App Store storefront, StoreKit 2's Storefront.current in the app
/// (TeamPlansView.swift TeamStorefrontReader.app) and a stand-in in NewsBlurTests. It keeps no answer: every team
/// screen asks as it opens and keeps what it heard while it is open, so a storefront changed while the app runs counts
/// from the next team screen opened.
struct TeamStorefrontReader {
    /// The storefront's three letter country code, or nil when it can't be read.
    let countryCode: () async -> String?

    func allowsLinkOut() async -> Bool {
        TeamStorefronts.allowLinkOut(await countryCode())
    }
}

/// What a team screen draws where team plans are bought and managed on the web (TeamPlanRules.webPlans).
enum TeamWebPlans: Equatable {
    /// The storefront hasn't answered yet, so nothing is drawn: the button never shows and then goes, or the other way.
    case asking
    /// The line that team plans are managed on the web, with no button, address or link.
    case lineOnly
    /// The line, and the button that opens the web's team plans in the browser.
    case button(URL)
}

enum TeamPlanRules {
    static func card(_ plan: String, viewer: TeamPlanViewer) -> TeamPlanCard {
        var card = TeamPlanCard(plan: plan, kind: .start)
        guard let teamPlan = viewer.teamPlan else {
            if let ended = viewer.ownedInactivePlan { card.kind = plan == ended ? .renew : .renewOn }
            return card
        }
        if viewer.teamRole != "owner" {
            if viewer.isPendingOwner, plan == teamPlan {
                card.kind = viewer.takeOverIsFree ? .takeOverComped : .takeOver
            } else {
                card.kind = plan == teamPlan ? .teammate : .teammateOther
            }
            return card
        }
        card.provider = viewer.billingProvider
        card.date = viewer.paidThrough
        if plan == teamPlan {
            card.kind = .current
            if let pending = viewer.pendingPlan, pending != plan { card.pendingPlan = pending }
            return card
        }
        // TeamBilling.swift: a comp, or a team staff set up with nothing billing it, has nothing the web can switch.
        card.kind = ["stripe", "paypal"].contains(viewer.billingProvider ?? "") ? .otherOnWeb : .comped
        return card
    }

    /// Whether the row ends in the line that team plans are managed on the web and its button: for whoever has
    /// something to do there (start a team, bring one back, take one over that is paid for, or change a plan Stripe
    /// bills), and not for a teammate, who has nothing to change, or a comp's owner, whose plan NewsBlur changes.
    static func offersWeb(_ viewer: TeamPlanViewer) -> Bool {
        guard viewer.teamPlan != nil else { return true }
        if viewer.teamRole == "owner" { return ["stripe", "paypal"].contains(viewer.billingProvider ?? "") }
        return viewer.isPendingOwner && !viewer.takeOverIsFree
    }

    /// What a team screen shows where team plans are bought and managed on the web: nothing until the storefront has
    /// answered (TeamStorefrontReader), then the line that team plans are managed on the web, with the button to
    /// team_plans_url only where the storefront allows a link to a purchase outside the app (TeamStorefronts).
    static func webPlans(_ url: URL?, storefrontAllows: Bool?) -> TeamWebPlans {
        guard let storefrontAllows else { return .asking }
        guard storefrontAllows, let url else { return .lineOnly }
        return .button(url)
    }

    /// A card's prices from the rates sold now: the base a month, and the amount for each other teammate who reads a
    /// story that month. Nil when the profile has no rates.
    static func rates(_ plan: String, viewer: TeamPlanViewer) -> (base: String, teammate: String)? {
        guard let rates = viewer.rates, let entry = rates[plan] else { return nil }
        return (TeamMoney.text(entry.baseCents, currency: rates.currency), TeamMoney.text(entry.teammateCents, currency: rates.currency))
    }

    /// What the three personal cards say to someone on a team, who carries Premium Pro with the team's plan
    /// (common/team_plans.js personal_card): nil for an account on no team, which sees them as always.
    static func personalLine(_ plan: String, viewer: TeamPlanViewer) -> String? {
        guard let teamPlan = viewer.teamPlan else { return nil }
        let name = TeamDialogText.planName(teamPlan)
        if plan == "pro" {
            return String(format: NBLocalization.text("Premium Pro comes with your team's %@ plan"), name)
        }
        return String(format: NBLocalization.text("Your team's %@ plan includes everything above"), name)
    }
}

/// TeamBilling.swift: what the team cards say, the web's words where the web has them (reader_premium_upgrade.js
/// make_team_card_actions).
enum TeamPlanText {
    static var managedOnWeb: String { NBLocalization.text("Team plans are managed on the web") }

    static var openOnWeb: String { NBLocalization.text("Open on the web") }

    static var header: String {
        NBLocalization.text("Your team's NewsBlur accounts on one bill, at a size you choose. Everyone keeps their own account with their own sites, every teammate gets Premium Pro, and a teammate who reads nothing in a month costs nothing that month.")
    }

    static func teammateRate(_ amount: String) -> String {
        String(format: NBLocalization.text("plus %@ for each other teammate who reads a story that month"), amount)
    }

    /// What paying for a plan on the web does, under a card that would have bought it.
    static func note(_ card: TeamPlanCard, viewer: TeamPlanViewer) -> String? {
        switch card.kind {
        case .renew:
            return NBLocalization.text("Your team's plan has ended. Paying for it again brings your team straight back, with everyone on it.")
        case .renewOn:
            return String(format: NBLocalization.text("Your team comes straight back, with everyone on it, on %@."), TeamDialogText.planName(card.plan))
        case .takeOver:
            guard let base = viewer.transferBaseCents, let teammate = viewer.transferTeammateCents else { return nil }
            return String(format: NBLocalization.text("From the day you pay, the team is yours, at %1$@ a month plus %2$@ for each other teammate who reads a story that month."),
                          TeamMoney.text(base, currency: viewer.currency), TeamMoney.text(teammate, currency: viewer.currency))
        default:
            return nil
        }
    }

    /// What a card that is no purchase says (title, detail), and the title of its button, if any.
    static func status(_ card: TeamPlanCard) -> (title: String, detail: String?, button: String?)? {
        switch card.kind {
        case .current:
            let detail: String?
            if let pending = card.pendingPlan {
                detail = card.date.map {
                    String(format: NBLocalization.text("Moves to %1$@ on %2$@"), TeamDialogText.planName(pending), TeamDialogDates.day($0))
                } ?? String(format: NBLocalization.text("Moves to %@ when this month ends"), TeamDialogText.planName(pending))
            } else if !["stripe", "paypal"].contains(card.provider ?? "") {
                detail = NBLocalization.text("NewsBlur comps your team")
            } else {
                detail = card.date.map { String(format: NBLocalization.text("Paid through %@"), TeamDialogDates.day($0)) }
            }
            return (NBLocalization.text("Your team's plan"), detail, NBLocalization.text("Billing"))
        case .otherOnWeb:
            return (NBLocalization.text("Your team's plan is paid for on the web, so change it there."), nil, nil)
        case .comped:
            return (NBLocalization.text("NewsBlur comps your team, so its plan is changed by NewsBlur."), nil, NBLocalization.text("Billing"))
        case .teammate:
            return (NBLocalization.text("Your team's plan"), NBLocalization.text("The team's owner manages it."), NBLocalization.text("See your team"))
        case .teammateOther:
            return (NBLocalization.text("Only your team's owner can change its plan."), nil, nil)
        case .takeOverComped:
            return (NBLocalization.text("NewsBlur comps this team, so taking it over costs nothing."), nil, NBLocalization.text("Accept in the team dialog"))
        case .start, .renew, .renewOn, .takeOver:
            return nil
        }
    }

    /// The note under the row about the plan of one's own this Apple Account pays for in the App Store, which the
    /// server can't cancel: before starting or bringing back a team on the web, in the web's words
    /// (reader_premium_upgrade.js own_plan_note_text), and once on a team that covers Premium Pro.
    static func ownPlanNote(_ viewer: TeamPlanViewer, ownSubscription: TeamOwnStoreSubscription?) -> String? {
        guard ownSubscription == .renews else { return nil }
        guard viewer.teamPlan != nil else {
            return viewer.ownedInactivePlan != nil ?
                NBLocalization.text("You pay for your own plan through the App Store. Renewing your team doesn't cancel it: it keeps renewing until you cancel it in the App Store, and you're back on it if the team ends again.") :
                NBLocalization.text("You pay for your own plan through the App Store. Starting a team doesn't cancel it: it keeps renewing until you cancel it in the App Store, and you're back on it if the team ever ends.")
        }
        guard viewer.teamRole != "owner" else { return nil }
        return NBLocalization.text("The team covers Premium Pro, so you can cancel your App Store subscription to NewsBlur. NewsBlur can't cancel it for you.")
    }

    /// The no team tab of the team dialog, in the web's words (reader_team.js make_none_tab).
    static var whatATeamIs: String {
        NBLocalization.text("Your team's NewsBlur accounts on one bill, at a size you choose. Everyone keeps their own account, with their own sites and folders.")
    }

    static var whatItCosts: String {
        NBLocalization.text("A teammate who reads nothing in a month costs nothing that month. The person who starts the team pays, and nobody else does.")
    }
}
