//
//  TeamBilling.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamBilling.swift: the rules of a team's plan in the app, kept apart from drawing and from the App Store so
/// NewsBlurTests/TeamBillingTests.swift can check them: the team dialog's Billing tab from GET /team/
/// (apps/team/models.py Team.billing_canonical, the web's reader_team.js billing_state and make_billing_tab), the premium
/// screen's "For teams" row from the profile's team fields (apps/team/models.py team_plan_fields, the web's
/// common/team_plans.js card), and what each answer to buying a team plan means (apps/team/views.py app_store_purchase,
/// apps/profile/views.py save_ios_receipt). Buying is TeamPurchases.swift's, and the drawing TeamPlansView.swift's.

/// The App Store's team products (apps/profile/apple_subscriptions.py APPLE_PRODUCTS), by plan.
enum TeamPlanProducts {
    static let team = "newsblur_premium_team"
    static let enterprise = "newsblur_premium_team_enterprise"
    /// Lowest first, as apps/team/stripe_billing.py TEAM_PLANS.
    static let plans = ["team", "team_enterprise"]
    static let all = [team, enterprise]

    static func productId(_ plan: String) -> String? {
        switch plan {
        case "team": return team
        case "team_enterprise": return enterprise
        default: return nil
        }
    }

    static func plan(_ productId: String) -> String? {
        switch productId {
        case team: return "team"
        case enterprise: return "team_enterprise"
        default: return nil
        }
    }

    static func isTeamProduct(_ productId: String) -> Bool { plan(productId) != nil }

    /// The other team plan, which an owner switches to.
    static func other(_ plan: String) -> String { plan == "team" ? "team_enterprise" : "team" }

    static func isUp(from plan: String, to target: String) -> Bool {
        (plans.firstIndex(of: target) ?? 0) > (plans.firstIndex(of: plan) ?? 0)
    }
}

/// The team's billing as only its owner reads it in GET /team/ (apps/team/models.py Team.billing_canonical).
struct TeamDialogBilling: Equatable {
    /// "stripe", "paypal", "app_store" or "play", nil before the team is billed.
    let provider: String?
    let comped: Bool
    let paidThrough: Date?
    /// The plan a switch down moves to once the paid month ends: the other team plan, or one of the owner's own.
    let pendingPlan: String?
    /// What the plan costs a month as the server writes it: "0" for a comp, "79" on the web, "79.99" in a store. Nil
    /// for a team on more seats than a plan comes with, which pays a price agreed with NewsBlur.
    let monthlyPrice: String?

    init?(json: Any?) {
        guard let billing = json as? [String: Any] else { return nil }
        self.provider = billing["provider"] as? String
        self.comped = (billing["comped"] as? NSNumber)?.boolValue == true
        self.paidThrough = TeamDialogDates.parse(billing["paid_through"])
        self.pendingPlan = billing["pending_plan"] as? String
        switch billing["monthly_price"] {
        case let text as String: self.monthlyPrice = text
        case let number as NSNumber: self.monthlyPrice = number.stringValue
        default: self.monthlyPrice = nil
        }
    }
}

/// What the Billing tab offers its owner to do.
enum TeamBillingAction: Equatable {
    /// The team's plan ended: buying it again brings the team back, here or wherever it was bought before.
    case renew
    /// The App Store bills it: changed or cancelled in the App Store's subscriptions.
    case manageInStore
    /// The App Store bills it, so the owner switches to the other team plan here.
    case switchInStore(plan: String)
    /// The web bills it, or nothing does yet: its plan, card and invoices are in the team dialog on the web.
    case manageOnWeb
}

/// The Billing tab as one viewer reads it (reader_team.js billing_state).
struct TeamBillingTab: Equatable {
    enum Kind: Equatable { case teammate, owner }

    var kind: Kind
    var plan: String
    var ended: Bool
    var owner: String?
    /// The owner's only: who bills the team, "comp" for a team NewsBlur comps.
    var provider: String?
    var paidThrough: Date?
    var pendingPlan: String?
    /// Whether the switch down waiting for the end of the month ends the team, as one to a plan of the owner's own does.
    var pendingEndsTeam = false
    var monthlyPrice: String?
    var seatLimit = 10
    var actions: [TeamBillingAction] = []

    var isStore: Bool { provider == "app_store" || provider == "play" }
}

/// How the App Store says the subscription that bills a team stands, for the subscription this Apple Account holds
/// (TeamPurchases.swift asks StoreKit). Nil whenever the App Store can't say, for a team billed elsewhere or bought with
/// another Apple Account.
enum TeamStoreRenewal: Equatable {
    case renews
    case endsAtPeriod
    case billingRetry
}

enum TeamBillingRules {
    /// What the Billing tab shows the viewer. The owner sees who bills the team and changes the plan where the app can
    /// change it: a plan the App Store bills is switched or cancelled in the App Store, one the web bills on the web, a
    /// comp has nothing to pay, and a team whose plan ended is bought again from the premium screen, whoever billed it
    /// before (apps/team/stripe_billing.py team_purchase_refusal). Everyone else sees who owns the team and its plan.
    static func tab(_ team: TeamDialogTeam) -> TeamBillingTab {
        var tab = TeamBillingTab(kind: .teammate, plan: team.plan, ended: !team.isActive, owner: team.owner?.username,
                                 seatLimit: team.seatLimit)
        guard team.role == "owner", let billing = team.billing else { return tab }
        tab.kind = .owner
        tab.provider = billing.comped ? "comp" : billing.provider
        tab.paidThrough = billing.comped ? nil : billing.paidThrough
        tab.monthlyPrice = billing.monthlyPrice
        if let pending = billing.pendingPlan, !tab.ended {
            tab.pendingPlan = pending
            tab.pendingEndsTeam = !TeamPlanProducts.plans.contains(pending)
        }
        if tab.ended {
            tab.actions = [.renew]
        } else if tab.provider == "app_store" {
            tab.actions = [.manageInStore]
            let other = TeamPlanProducts.other(team.plan)
            if tab.pendingPlan != other { tab.actions.append(.switchInStore(plan: other)) }
        } else if tab.provider == "play" || tab.provider == "comp" {
            tab.actions = []
        } else {
            tab.actions = [.manageOnWeb]
        }
        return tab
    }
}

/// TeamBilling.swift: the Billing tab's sentences, the web's where the web has one (reader_team.js make_billing_tab).
enum TeamBillingText {
    static func teammateLine(_ tab: TeamBillingTab) -> String {
        let owner = tab.owner ?? NBLocalization.text("The owner")
        if tab.ended {
            return String(format: NBLocalization.text("The team's plan has ended. When %@ pays for it again, the team comes straight back."), owner)
        }
        return String(format: NBLocalization.text("%@ owns this team and pays for its plan."), owner)
    }

    /// What the plan costs: the store's own price for a team this App Store bills when the app has it, otherwise the
    /// server's.
    static func price(_ tab: TeamBillingTab, storePrice: String?) -> String {
        if tab.provider == "comp" { return NBLocalization.text("NewsBlur comps this team, so there's nothing to pay.") }
        guard let monthlyPrice = tab.monthlyPrice else {
            return TeamReadStatus.plural(NBLocalization.text("%@ seats, at the price agreed with NewsBlur"),
                                         [NSNumber(value: tab.seatLimit)])
        }
        if tab.provider == "app_store", let storePrice {
            return String(format: NBLocalization.text("%@ per month"), storePrice)
        }
        return String(format: NBLocalization.text("$%@ a month"), monthlyPrice)
    }

    static func providerName(_ provider: String?) -> String {
        switch provider {
        case "stripe": return NBLocalization.text("Card, through Stripe")
        case "paypal": return NBLocalization.text("PayPal")
        case "app_store": return NBLocalization.text("The App Store")
        case "play": return NBLocalization.text("Google Play")
        default: return NBLocalization.text("Not billed yet")
        }
    }

    static func providerDetail(_ provider: String?) -> String? {
        switch provider {
        case "app_store": return NBLocalization.text("Change or cancel it in the App Store, in your Apple Account's subscriptions.")
        case "play": return NBLocalization.text("Change or cancel it in Google Play, under Payments and subscriptions.")
        case "stripe", "paypal": return NBLocalization.text("Change the plan or the card, or see invoices, in the team dialog on the web.")
        default: return nil
        }
    }

    static func renewal(_ renewal: TeamStoreRenewal?) -> String? {
        switch renewal {
        case .renews: return NBLocalization.text("The App Store renews it then.")
        case .endsAtPeriod: return NBLocalization.text("It doesn't renew, so the team ends that day, and everyone on it goes back to their own plan.")
        case .billingRetry: return NBLocalization.text("The App Store couldn't take the latest payment and is trying again. If no payment goes through, the team ends once its paid period runs out, and comes straight back when one does.")
        case nil: return nil
        }
    }

    static func pending(_ tab: TeamBillingTab) -> (title: String, detail: String)? {
        guard let pendingPlan = tab.pendingPlan else { return nil }
        let title = tab.paidThrough.map {
            String(format: NBLocalization.text("Moves to %1$@ on %2$@"), TeamDialogText.planName(pendingPlan), TeamDialogDates.day($0))
        } ?? String(format: NBLocalization.text("Moves to %@ when this month ends"), TeamDialogText.planName(pendingPlan))
        let detail = tab.pendingEndsTeam ?
            NBLocalization.text("The team ends that day, and everyone on it goes back to their own plan.") :
            NBLocalization.text("The team keeps its current plan until then.")
        return (title, detail)
    }

    /// What switching to the other team plan in the App Store does: up starts at once, prorated, and down waits for
    /// the end of the month paid for, which is how the App Store moves between plans of one subscription group.
    static func switchNote(from plan: String, to target: String, paidThrough: Date?) -> String {
        if TeamPlanProducts.isUp(from: plan, to: target) {
            return NBLocalization.text("It starts right away, and the rest of this month is prorated.")
        }
        if let paidThrough {
            return String(format: NBLocalization.text("Your team stays on %1$@ until %2$@, then moves to %3$@."),
                          TeamDialogText.planName(plan), TeamDialogDates.day(paidThrough), TeamDialogText.planName(target))
        }
        return String(format: NBLocalization.text("Your team stays on %1$@ until the month you've paid for ends, then moves to %2$@."),
                      TeamDialogText.planName(plan), TeamDialogText.planName(target))
    }

    static func endedLine(_ tab: TeamBillingTab) -> String {
        tab.paidThrough.map { String(format: NBLocalization.text("Ended on %@"), TeamDialogDates.day($0)) } ?? NBLocalization.text("Ended")
    }
}

// MARK: - The premium screen's "For teams" row

/// The account as the premium screen's team row reads it: the team fields of the profile the feed list and a purchase
/// answer with (apps/team/models.py team_plan_fields). Each is nil for an account on no team, and on an older server.
struct TeamPlanViewer: Equatable {
    var teamPlan: String?
    var teamRole: String?
    var billingProvider: String?
    var paidThrough: Date?
    var pendingPlan: String?
    var isPendingOwner = false
    var transferMonthlyPrice: Int?
    /// The plan of a team this account owns whose plan has ended, which buying again brings back.
    var ownedInactivePlan: String?

    init(teamPlan: String? = nil, teamRole: String? = nil, billingProvider: String? = nil, paidThrough: Date? = nil,
         pendingPlan: String? = nil, isPendingOwner: Bool = false, transferMonthlyPrice: Int? = nil,
         ownedInactivePlan: String? = nil) {
        self.teamPlan = teamPlan
        self.teamRole = teamRole
        self.billingProvider = billingProvider
        self.paidThrough = paidThrough
        self.pendingPlan = pendingPlan
        self.isPendingOwner = isPendingOwner
        self.transferMonthlyPrice = transferMonthlyPrice
        self.ownedInactivePlan = ownedInactivePlan
    }

    init(profile: [AnyHashable: Any]?) {
        let profile = profile ?? [:]
        self.teamPlan = profile["team_plan"] as? String
        self.teamRole = profile["team_role"] as? String
        self.billingProvider = profile["team_billing_provider"] as? String
        self.paidThrough = TeamReadStatus.intValue(profile["team_paid_through"]).map { Date(timeIntervalSince1970: TimeInterval($0)) }
        self.pendingPlan = profile["team_pending_plan"] as? String
        self.isPendingOwner = (profile["team_is_pending_owner"] as? NSNumber)?.boolValue == true
        self.transferMonthlyPrice = TeamReadStatus.intValue(profile["team_transfer_monthly_price"])
        self.ownedInactivePlan = profile["team_owned_inactive_plan"] as? String
    }

    var isOwner: Bool { teamPlan != nil && teamRole == "owner" }
}

/// What one team card says and does for this account (common/team_plans.js card).
struct TeamPlanCard: Equatable {
    enum Kind: Equatable {
        /// On no team: buying starts one, which makes this account its owner.
        case start
        /// The owner of a team whose plan ended buys it again, on the plan it had, or on the other one.
        case renew, renewOn
        /// The teammate the owner asked to take the team over buys its plan, which is how they accept; a comp is
        /// accepted in the team dialog.
        case takeOver, takeOverComped
        /// The owner's team plan, with a way to the Billing tab, and the other plan a switch down already moves to.
        case current, switchScheduled
        /// The owner of a team the App Store bills switches to the other team plan here.
        case switchUp, switchDown
        /// The owner of a team Google Play bills changes it there, one the web bills on the web, and a comp is changed
        /// by NewsBlur.
        case play, web, comped
        /// A manager or member: their team's plan, which the owner manages, and the plan they aren't on.
        case teammate, teammateOther
    }

    let plan: String
    var kind: Kind
    var date: Date?
    var pendingPlan: String?
    var provider: String?
    /// What taking the team over costs a month on the web, which the card says beside the store's price.
    var transferPrice: Int?

    /// Whether the card's button buys its plan in the App Store.
    var buys: Bool { [.start, .renew, .renewOn, .takeOver, .switchUp, .switchDown].contains(kind) }

    /// Whether the card's button opens the team dialog: Billing, or Members to accept a comp.
    var opensTeam: Bool { [.current, .switchScheduled, .play, .web, .comped, .teammate, .takeOverComped].contains(kind) }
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
                card.kind = (viewer.transferMonthlyPrice ?? 0) == 0 ? .takeOverComped : .takeOver
                card.transferPrice = viewer.transferMonthlyPrice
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
        if viewer.pendingPlan == plan {
            card.kind = .switchScheduled
            return card
        }
        switch viewer.billingProvider {
        case "app_store": card.kind = TeamPlanProducts.isUp(from: teamPlan, to: plan) ? .switchUp : .switchDown
        case "play": card.kind = .play
        case "stripe", "paypal": card.kind = .web
        default: card.kind = .comped
        }
        return card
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
    static func buyTitle(_ card: TeamPlanCard) -> String {
        switch card.kind {
        case .renew: return NBLocalization.text("Renew your team")
        case .renewOn: return String(format: NBLocalization.text("Renew your team on %@"), TeamDialogText.planName(card.plan))
        case .takeOver: return NBLocalization.text("Take over the team")
        case .switchUp, .switchDown: return String(format: NBLocalization.text("Switch to %@"), TeamDialogText.planName(card.plan))
        default: return NBLocalization.text("Start a team")
        }
    }

    /// The line under a card's buy button, with the store's price where it names one.
    static func buyNote(_ card: TeamPlanCard, viewer: TeamPlanViewer, storePrice: String?) -> String? {
        switch card.kind {
        case .renew: return NBLocalization.text("Your team's plan has ended. Paying for it again brings your team straight back, with everyone on it.")
        case .renewOn:
            return String(format: NBLocalization.text("Your team comes straight back, with everyone on it, on %@."), TeamDialogText.planName(card.plan))
        case .takeOver:
            guard let storePrice else { return nil }
            return String(format: NBLocalization.text("From then on you pay for the team, %@ a month."), storePrice)
        case .switchUp, .switchDown:
            return TeamBillingText.switchNote(from: viewer.teamPlan ?? "team", to: card.plan, paidThrough: card.date)
        default:
            return nil
        }
    }

    /// What a card that doesn't buy says (title, detail), and the title of its button, if any.
    static func status(_ card: TeamPlanCard) -> (title: String, detail: String?, button: String?) {
        switch card.kind {
        case .current:
            let detail: String?
            if let pending = card.pendingPlan {
                detail = card.date.map {
                    String(format: NBLocalization.text("Moves to %1$@ on %2$@"), TeamDialogText.planName(pending), TeamDialogDates.day($0))
                } ?? String(format: NBLocalization.text("Moves to %@ when this month ends"), TeamDialogText.planName(pending))
            } else if card.provider == "app_store" {
                detail = NBLocalization.text("Billed through the App Store")
            } else if card.provider == "play" {
                detail = NBLocalization.text("Billed through Google Play")
            } else if card.provider != "stripe" && card.provider != "paypal" {
                detail = NBLocalization.text("NewsBlur comps your team")
            } else {
                detail = card.date.map { String(format: NBLocalization.text("Paid through %@"), TeamDialogDates.day($0)) }
            }
            return (NBLocalization.text("Your team's plan"), detail, NBLocalization.text("Billing"))
        case .switchScheduled:
            let title = card.date.map {
                String(format: NBLocalization.text("Your team moves to %1$@ on %2$@"), TeamDialogText.planName(card.plan), TeamDialogDates.day($0))
            } ?? String(format: NBLocalization.text("Your team moves to %@ when this month ends"), TeamDialogText.planName(card.plan))
            return (title, nil, NBLocalization.text("Billing"))
        case .play:
            return (NBLocalization.text("Your team's plan is billed through Google Play, so change it there."), nil, NBLocalization.text("Billing"))
        case .web:
            return (NBLocalization.text("Your team's plan is paid for on the web, so change it there."), nil, NBLocalization.text("Billing"))
        case .comped:
            return (NBLocalization.text("NewsBlur comps your team, so its plan is changed by NewsBlur."), nil, NBLocalization.text("Billing"))
        case .teammate:
            return (NBLocalization.text("Your team's plan"), NBLocalization.text("The team's owner manages it."), NBLocalization.text("See your team"))
        case .teammateOther:
            return (NBLocalization.text("Only your team's owner can change its plan."), nil, nil)
        case .takeOverComped:
            return (NBLocalization.text("NewsBlur comps this team, so taking it over costs nothing."), nil, NBLocalization.text("Accept in the team dialog"))
        default:
            return ("", nil, nil)
        }
    }

    static var unavailable: String {
        NBLocalization.text("Team plans aren't for sale in the App Store yet. Buy one on the web, and it works in this app too.")
    }

    static var unreachable: String {
        NBLocalization.text("The App Store couldn't be reached to show the team plans.")
    }
}

// MARK: - Buying

/// What /team/app_store_purchase answered before a team plan is bought: the app account token to buy with, which ties
/// Apple's signed transactions to this account, or why this account can't buy one here.
enum TeamPurchaseCheck: Equatable {
    case token(UUID)
    case refused(message: String)
    case failed
}

/// What /profile/save_ios_receipt answered for a signed transaction.
enum TeamPurchaseConfirmation: Equatable {
    /// The account's plan follows the purchase. profile is the account's profile as it is now (Profile.canonical).
    case applied(profile: NSDictionary)
    /// The server read the purchase and won't apply it, whatever is sent again: the transaction is finished.
    case refused(reason: String, message: String)
    /// The purchase belongs to another NewsBlur account (its app account token is that account's). It is kept
    /// unfinished for that account, which sends it once it signs in here.
    case otherAccount(message: String)
    /// No answer, or the server couldn't reach Apple to verify it: the transaction is kept and sent again.
    case notConfirmed
}

/// Whether a transaction StoreKit holds is sent to the server the app uses now, for the account signed in.
enum TeamPurchaseDelivery: Equatable {
    /// Its app account token was given by this server for this account.
    case send
    /// Its token names another server or account, or it has none: it is left unfinished for the one it belongs to.
    case elsewhere
    /// This app was never given its token: the server is asked for this account's, and it is sent only if they match.
    case ask
}

/// Where the app goes once a purchase applied.
enum TeamPurchaseFollow: Equatable {
    /// The account owns an active team it didn't own before (it started one, renewed one or took one over): the team
    /// dialog opens, asking for its name while it has the default one.
    case openTeam
    /// The owner's team changed plan, or a switch down is set: the screen shows it.
    case stay
}

enum TeamPurchaseRules {
    /// The answer of /team/app_store_purchase (apps/team/views.py app_store_purchase).
    static func check(_ response: Any?) -> TeamPurchaseCheck {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]) else { return .failed }
        if code < 0 { return .refused(message: TeamDialogRules.refusalMessage(answer)) }
        guard let token = (answer["app_account_token"] as? String).flatMap(UUID.init(uuidString:)) else { return .failed }
        return .token(token)
    }

    /// The answer of /profile/save_ios_receipt with a signed transaction (apps/profile/views.py _save_signed_ios_purchase).
    /// Only an answer that can't change when the same transaction is sent again finishes it.
    static func confirmation(_ response: Any?) -> TeamPurchaseConfirmation {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]) else { return .notConfirmed }
        if code >= 0 { return .applied(profile: answer as NSDictionary) }
        let reason = answer["reason"] as? String ?? ""
        let message = (answer["message"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? TeamDialogRules.failedMessage
        switch reason {
        case "verify_later", "": return .notConfirmed
        case "other_account": return .otherAccount(message: message)
        default: return .refused(reason: reason, message: message)
        }
    }

    static func follow(before: TeamPlanViewer, after: TeamPlanViewer) -> TeamPurchaseFollow {
        after.isOwner && !before.isOwner ? .openTeam : .stay
    }

    /// Where a transaction goes: the server and account its app account token was given for (tokenOwner, nil when this
    /// app wasn't given it), against the ones the app uses now. A signed transaction carries its id and its token, so
    /// it goes nowhere else.
    static func delivery(_ transaction: TeamStoreTransaction, tokenOwner: TeamPurchaseOwner?,
                         current: TeamPurchaseOwner) -> TeamPurchaseDelivery {
        guard transaction.appAccountToken != nil else { return .elsewhere }
        guard let tokenOwner else { return .ask }
        return tokenOwner == current ? .send : .elsewhere
    }

    /// The refusals for good of a purchase Apple took a payment for that started or changed no team
    /// (apps/profile/views.py IOS_PURCHASE_MESSAGES): a buyer on another team, a team already covered, a transaction the
    /// App Store couldn't confirm and a product that isn't NewsBlur's. "ended" is a purchase already ended or refunded.
    static func refundable(_ reason: String) -> Bool {
        ["on_team", "comped", "not_verified", "unknown_product"].contains(reason)
    }

    static var refundText: String {
        NBLocalization.text("This purchase didn't start a team. Only Apple can refund an App Store purchase, so ask Apple for a refund.")
    }

    static var refundRequestedText: String {
        NBLocalization.text("Your refund request went to Apple.")
    }

    static var pendingText: String {
        NBLocalization.text("The App Store is holding this purchase until it is approved. It goes through on its own once it is.")
    }

    static var storeFailedText: String {
        NBLocalization.text("The App Store couldn't complete this purchase. Try again.")
    }

    static var waitingText: String {
        NBLocalization.text("Your purchase went through in the App Store, and NewsBlur hasn't confirmed it yet. The app sends it again until it does, so there's nothing to buy again.")
    }
}
