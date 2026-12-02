//
//  TeamPurchases.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import StoreKit
import UIKit

/// TeamPurchases.swift: buying a team plan in the App Store. The app's other plans are bought with the original StoreKit
/// API (PremiumManager.m), which posts a product and transaction id; a team plan is bought with StoreKit 2 and posted as
/// the transaction Apple signed, which the server verifies before any team starts (apps/profile/views.py
/// save_ios_receipt, PREMIUM_TEAM.md "Billing"). TeamStoreFront is the App Store as this flow uses it, so
/// NewsBlurTests/TeamBillingTests.swift drives every branch with a stand-in store.
///
/// A purchase is never lost and never bought twice. Its transaction is finished only once the server has answered for
/// it for good; with no answer it stays unfinished in StoreKit, waits here, and is sent again from Try again, at the
/// next feed list load and at every launch (Transaction.unfinished), so the buy buttons stay off while one waits.

/// A team product as the App Store sells it, with its price in the reader's storefront.
struct TeamStoreProduct: Equatable {
    let id: String
    let displayPrice: String
}

/// A transaction the App Store signed for a product: its id, its product, the JWS the server verifies, and the app
/// account token it was bought with, which names the NewsBlur account it belongs to (nil when it was bought without one).
struct TeamStoreTransaction: Equatable {
    let id: UInt64
    let productId: String
    let signed: String
    var appAccountToken: UUID? = nil
}

/// What asking Apple for a refund of a transaction came to.
enum TeamRefundResult: Equatable {
    case requested
    case cancelled
    /// The refund sheet can't be shown here, so Apple's report a problem page is the way.
    case unavailable
}

enum TeamStorePurchaseResult: Equatable {
    case purchased(TeamStoreTransaction)
    /// Waiting for approval: Ask to Buy, or a payment the App Store checks first. It arrives later as a transaction the
    /// store makes on its own (listen).
    case pending
    case cancelled
    case failed
}

/// The plan this Apple Account pays for on its own in the App Store (Premium, Archive or Pro), and whether it renews.
enum TeamOwnStoreSubscription: Equatable {
    case renews
    case endsAtPeriod
}

/// The App Store as the team plans use it.
@MainActor protocol TeamStoreFront: AnyObject {
    /// done hears the products the store sells of those asked for, or nil when the store couldn't be asked.
    func products(_ ids: [String], done: @escaping ([TeamStoreProduct]?) -> Void)
    func purchase(_ productId: String, appAccountToken: UUID, done: @escaping (TeamStorePurchaseResult) -> Void)
    /// The transactions the app hasn't finished.
    func unfinished(done: @escaping ([TeamStoreTransaction]) -> Void)
    /// The subscriptions this Apple Account holds now, for Restore.
    func entitlements(done: @escaping ([TeamStoreTransaction]) -> Void)
    func finish(_ transaction: TeamStoreTransaction)
    /// heard hears each transaction the store makes outside a purchase the app started: a renewal, a purchase that
    /// waited for approval, a purchase made on another device.
    func listen(_ heard: @escaping (TeamStoreTransaction) -> Void)
    /// How this Apple Account's subscription to a team product stands, or nil when it holds none.
    func renewal(done: @escaping (TeamStoreRenewal?) -> Void)
    /// The plan of its own this Apple Account pays for in the App Store, or nil when it pays for none.
    func ownSubscription(done: @escaping (TeamOwnStoreSubscription?) -> Void)
    /// Apple's refund request sheet for a transaction.
    func requestRefund(_ transactionId: UInt64, done: @escaping (TeamRefundResult) -> Void)
}

/// TeamPurchases.swift: StoreKit 2 as TeamStoreFront. It keeps each transaction it has handed out until it is
/// finished, since only StoreKit's own Transaction can finish it.
@MainActor final class AppStoreTeamFront: TeamStoreFront {
    /// The App Store's products for the plans of one's own (PremiumManager.m), in the same subscription group.
    static let ownProducts = ["newsblur_premium_auto_renew_36", "newsblur_premium_archive", "newsblur_premium_archive_extra",
                              "newsblur_premium_pro"]

    private var held: [UInt64: Transaction] = [:]
    private var listener: Task<Void, Never>?

    func products(_ ids: [String], done: @escaping ([TeamStoreProduct]?) -> Void) {
        Task { @MainActor in
            do {
                let products = try await Product.products(for: ids)
                done(products.map { TeamStoreProduct(id: $0.id, displayPrice: $0.displayPrice) })
            } catch {
                done(nil)
            }
        }
    }

    func purchase(_ productId: String, appAccountToken: UUID, done: @escaping (TeamStorePurchaseResult) -> Void) {
        Task { @MainActor in
            guard let product = try? await Product.products(for: [productId]).first else { return done(.failed) }
            do {
                let options: Set<Product.PurchaseOption> = [.appAccountToken(appAccountToken)]
                let result: Product.PurchaseResult
                if let scene = Self.activeScene {
                    result = try await product.purchase(confirmIn: scene, options: options)
                } else {
                    result = try await product.purchase(options: options)
                }
                switch result {
                case let .success(verification): done(.purchased(keep(verification)))
                case .pending: done(.pending)
                case .userCancelled: done(.cancelled)
                @unknown default: done(.failed)
                }
            } catch {
                done(.failed)
            }
        }
    }

    func unfinished(done: @escaping ([TeamStoreTransaction]) -> Void) {
        Task { @MainActor in
            var found: [TeamStoreTransaction] = []
            for await verification in Transaction.unfinished { found.append(keep(verification)) }
            done(found)
        }
    }

    func entitlements(done: @escaping ([TeamStoreTransaction]) -> Void) {
        Task { @MainActor in
            var found: [TeamStoreTransaction] = []
            for await verification in Transaction.currentEntitlements { found.append(keep(verification)) }
            done(found)
        }
    }

    func finish(_ transaction: TeamStoreTransaction) {
        let kept = held.removeValue(forKey: transaction.id)
        Task { @MainActor in
            if let kept {
                await kept.finish()
                return
            }
            for await verification in Transaction.unfinished where verification.unsafePayloadValue.id == transaction.id {
                await verification.unsafePayloadValue.finish()
            }
        }
    }

    func listen(_ heard: @escaping (TeamStoreTransaction) -> Void) {
        guard listener == nil else { return }
        listener = Task { @MainActor [weak self] in
            for await verification in Transaction.updates {
                guard let self else { return }
                heard(self.keep(verification))
            }
        }
    }

    func renewal(done: @escaping (TeamStoreRenewal?) -> Void) {
        Task { @MainActor in
            let statuses = await Self.groupStatuses(TeamPlanProducts.all + Self.ownProducts)
            for status in statuses {
                guard case let .verified(transaction) = status.transaction, TeamPlanProducts.isTeamProduct(transaction.productID) else {
                    continue
                }
                switch status.state {
                case .inBillingRetryPeriod, .inGracePeriod: return done(.billingRetry)
                case .subscribed:
                    if case let .verified(renewal) = status.renewalInfo { return done(renewal.willAutoRenew ? .renews : .endsAtPeriod) }
                default: continue
                }
            }
            done(nil)
        }
    }

    func ownSubscription(done: @escaping (TeamOwnStoreSubscription?) -> Void) {
        Task { @MainActor in
            let statuses = await Self.groupStatuses(Self.ownProducts)
            for status in statuses where status.state == .subscribed || status.state == .inGracePeriod {
                guard case let .verified(transaction) = status.transaction, Self.ownProducts.contains(transaction.productID) else {
                    continue
                }
                if case let .verified(renewal) = status.renewalInfo { return done(renewal.willAutoRenew ? .renews : .endsAtPeriod) }
            }
            done(nil)
        }
    }

    func requestRefund(_ transactionId: UInt64, done: @escaping (TeamRefundResult) -> Void) {
        Task { @MainActor in
            guard let scene = Self.activeScene as? UIWindowScene else { return done(.unavailable) }
            do {
                switch try await Transaction.beginRefundRequest(for: transactionId, in: scene) {
                case .success: done(.requested)
                case .userCancelled: done(.cancelled)
                @unknown default: done(.unavailable)
                }
            } catch {
                done(.unavailable)
            }
        }
    }

    /// The statuses of this Apple Account's subscriptions in the group of the first of these products the store sells.
    private static func groupStatuses(_ ids: [String]) async -> [Product.SubscriptionInfo.Status] {
        guard let product = try? await Product.products(for: ids).first(where: { $0.subscription != nil }),
              let statuses = try? await product.subscription?.status else { return [] }
        return statuses
    }

    private func keep(_ verification: VerificationResult<Transaction>) -> TeamStoreTransaction {
        // TeamPurchases.swift: the server verifies Apple's signature itself (apps/profile/apple_notifications.py
        // process_apple_purchase), so whatever StoreKit signed is sent, and the server's answer decides.
        let transaction = verification.unsafePayloadValue
        held[transaction.id] = transaction
        return TeamStoreTransaction(id: transaction.id, productId: transaction.productID, signed: verification.jwsRepresentation,
                                    appAccountToken: transaction.appAccountToken)
    }

    private static var activeScene: UIScene? {
        UIApplication.shared.connectedScenes.first { $0.activationState == .foregroundActive }
    }
}

/// What the team row says under a card, or above the cards.
struct TeamPurchaseNotice: Equatable {
    enum Kind: Equatable { case info, error }

    /// The plan whose card it is under, nil for every card.
    let plan: String?
    let kind: Kind
    let text: String
    /// A purchase the server refused for good, which Apple can refund: the notice offers the refund request for it.
    var refundTransaction: UInt64? = nil
}

/// The NewsBlur server and account an app account token was given for (/team/app_store_purchase). The account is its
/// user id, which a change of username leaves as it is, as the server's token is (apps/team/stripe_billing.py).
struct TeamPurchaseOwner: Codable, Equatable {
    let server: String
    let userId: Int

    /// The server the app uses and the account signed in to it, from the social profile the feed list loaded
    /// (FeedsObjCViewController.m). None before that profile is known.
    static func current(server: String?, profile: [AnyHashable: Any]?) -> TeamPurchaseOwner? {
        guard let server, let userId = TeamReadStatus.intValue(profile?["user_id"]) else { return nil }
        return TeamPurchaseOwner(server: server, userId: userId)
    }
}

/// TeamPurchases.swift: the app account tokens this app was given, each with the server and account it names, kept
/// across launches. Apple signs the token into every transaction of a subscription, so a transaction StoreKit holds is
/// sent only to the server and for the account its token was given for.
final class TeamPurchaseTokenBook {
    private(set) var owners: [String: TeamPurchaseOwner]
    private let save: ([String: TeamPurchaseOwner]) -> Void

    init(owners: [String: TeamPurchaseOwner] = [:], save: @escaping ([String: TeamPurchaseOwner]) -> Void = { _ in }) {
        self.owners = owners
        self.save = save
    }

    static let defaultsKey = "team_purchase_account_tokens"

    static func standard() -> TeamPurchaseTokenBook {
        TeamPurchaseTokenBook(owners: stored(UserDefaults.standard.data(forKey: defaultsKey))) { owners in
            UserDefaults.standard.set(try? JSONEncoder().encode(owners), forKey: defaultsKey)
        }
    }

    /// The tokens kept on this device. A record kept by an earlier version, which named the account by username, reads
    /// as none, so those tokens are asked about again (TeamPurchases.ask).
    static func stored(_ data: Data?) -> [String: TeamPurchaseOwner] {
        data.flatMap { try? JSONDecoder().decode([String: TeamPurchaseOwner].self, from: $0) } ?? [:]
    }

    func record(_ token: UUID, for owner: TeamPurchaseOwner) {
        guard owners[Self.key(token)] != owner else { return }
        owners[Self.key(token)] = owner
        save(owners)
    }

    func owner(of token: UUID) -> TeamPurchaseOwner? {
        owners[Self.key(token)]
    }

    private static func key(_ token: UUID) -> String { token.uuidString.lowercased() }
}

/// TeamPurchases.swift: the team plans in the App Store, for the premium screen's team row (TeamPlansView.swift) and the
/// Billing tab: the products and their prices, a purchase from the server's check to its confirmation, purchases the
/// server hasn't confirmed, and Restore.
///
/// Everything a purchase leaves on screen belongs to one server and account. When either changes, the screen starts
/// again from what StoreKit and the server say for the new one, and answers for the one that left change nothing.
@MainActor final class TeamPurchases: ObservableObject {
    enum Catalog: Equatable {
        case idle
        case loading
        case loaded([String: TeamStoreProduct])
        /// The App Store sells neither team product (they aren't made yet, or not in this storefront).
        case unavailable
        /// The App Store couldn't be asked, or didn't answer in time.
        case unreachable
    }

    enum Stage: Equatable {
        /// Asking the server whether this account may buy one here (/team/app_store_purchase).
        case checking
        /// The App Store's purchase sheet.
        case inStore
        /// Sending the signed transaction to the server (/profile/save_ios_receipt).
        case confirming
    }

    /// A transaction on its way to the server, and the plan of the purchase pressed here that waits on its answer, if
    /// one does. Whoever sends a transaction first owns it; a purchase whose transaction is already out joins it.
    private struct Flight {
        var boughtPlan: String?
        let session: Int
    }

    static let shared: TeamPurchases = {
        let purchases = TeamPurchases(store: AppStoreTeamFront(), requests: AppTeamRequests(), tokens: .standard())
        purchases.viewer = { TeamPlanViewer(profile: NewsBlurAppDelegate.shared?.dictUserProfile) }
        purchases.profile = { NewsBlurAppDelegate.shared?.dictSocialProfile }
        purchases.server = { NewsBlurAppDelegate.shared?.url }
        purchases.applied = { profile, follow in TeamPlansPresenter.applied(profile, follow: follow) }
        purchases.openReportProblem = { TeamPlansPresenter.openReportProblem() }
        return purchases
    }()

    /// Posted after a purchase applied, so the premium screen and the Billing tab show the plan the server answered with.
    static let didApplyNotification = Notification.Name("TeamPurchasesDidApply")

    @Published private(set) var catalog: Catalog = .idle
    /// The plan being bought, and where its purchase is.
    @Published private(set) var buying: String?
    @Published private(set) var stage: Stage?
    @Published private(set) var notice: TeamPurchaseNotice?
    /// Purchases the App Store made for this account that the server hasn't confirmed yet. While one waits nothing more
    /// is bought.
    @Published private(set) var waiting: [TeamStoreTransaction] = []

    let store: TeamStoreFront
    let requests: TeamRequesting
    let tokens: TeamPurchaseTokenBook
    /// The account's team fields as the app read them last (the feed list's user_profile).
    var viewer: () -> TeamPlanViewer = { TeamPlanViewer() }
    /// The signed in account's social profile, whose user_id names the account.
    var profile: () -> [AnyHashable: Any]? = { nil }
    /// The server the app uses (NewsBlurAppDelegate.m url), which requests go to.
    var server: () -> String? = { nil }
    /// What the app does once the server applied a purchase: the profile it answered with, and where to go.
    var applied: ((NSDictionary, TeamPurchaseFollow) -> Void)?
    /// Apple's report a problem page, where the refund sheet can't be shown.
    var openReportProblem: (() -> Void)?
    /// How long the store gets to name the products before the row says it couldn't be reached.
    var productsTimeout: TimeInterval = 20

    private var productsAsked = 0
    private var flights: [UInt64: Flight] = [:]
    private var listening = false
    /// The server and account what is on screen belongs to, and a count that moves on with every change of them, so an
    /// answer or a StoreKit callback for the one that left is let go.
    private var owner: TeamPurchaseOwner?
    private var session = 0

    init(store: TeamStoreFront, requests: TeamRequesting, tokens: TeamPurchaseTokenBook = TeamPurchaseTokenBook()) {
        self.store = store
        self.requests = requests
        self.tokens = tokens
    }

    func product(_ plan: String) -> TeamStoreProduct? {
        guard case let .loaded(products) = catalog, let id = TeamPlanProducts.productId(plan) else { return nil }
        return products[id]
    }

    private var currentOwner: TeamPurchaseOwner? {
        TeamPurchaseOwner.current(server: server(), profile: profile())
    }

    /// A new server or account starts from nothing: no purchase under way, nothing waiting, no notice, and every answer
    /// still out for the one that left is let go. What StoreKit holds is heard again for the new one (resume).
    private func followOwner() {
        let current = currentOwner
        guard current != owner else { return }
        owner = current
        session += 1
        flights.removeAll()
        waiting.removeAll()
        buying = nil
        stage = nil
        notice = nil
    }

    // MARK: - The products

    /// Asks the App Store for the team products as the premium screen opens, unless it already named them. A notice left
    /// from an earlier visit goes.
    func loadProducts() {
        followOwner()
        notice = nil
        if case .loaded = catalog { return }
        if catalog == .loading { return }
        catalog = .loading
        productsAsked += 1
        let asked = productsAsked
        store.products(TeamPlanProducts.all) { [weak self] products in
            guard let self, asked == self.productsAsked else { return }
            self.catalog = Self.catalog(products)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + productsTimeout) { [weak self] in
            guard let self, asked == self.productsAsked, self.catalog == .loading else { return }
            self.catalog = .unreachable
        }
    }

    func retryProducts() {
        catalog = .idle
        loadProducts()
    }

    static func catalog(_ products: [TeamStoreProduct]?) -> Catalog {
        guard let products else { return .unreachable }
        var found: [String: TeamStoreProduct] = [:]
        for product in products where TeamPlanProducts.isTeamProduct(product.id) { found[product.id] = product }
        return found.isEmpty ? .unavailable : .loaded(found)
    }

    // MARK: - Buying

    /// Buys a team plan: the server says whether this account may buy one in the App Store and gives the app account
    /// token to buy with; the App Store sells it; the server verifies the signed transaction and starts, renews, switches
    /// or hands over the team. Nothing is bought while another purchase is under way or waits to be confirmed.
    func buy(_ plan: String) {
        followOwner()
        guard buying == nil, waiting.isEmpty, let owner, let product = product(plan) else { return }
        let session = self.session
        buying = plan
        stage = .checking
        notice = nil
        requests.post("/team/app_store_purchase", [:]) { [weak self] response in
            guard let self, session == self.session, self.buying == plan, self.stage == .checking else { return }
            switch TeamPurchaseRules.check(response) {
            case .failed:
                self.stop(plan, .error, TeamDialogRules.failedMessage)
            case let .refused(message):
                self.stop(plan, .error, message)
            case let .token(token):
                self.tokens.record(token, for: owner)
                self.stage = .inStore
                self.store.purchase(product.id, appAccountToken: token) { [weak self] result in
                    // TeamPurchases.swift: a sheet answered after the account changed is let go; its transaction stays
                    // unfinished in StoreKit for the account its token names.
                    guard let self, session == self.session else { return }
                    self.bought(plan, result)
                }
            }
        }
    }

    private func bought(_ plan: String, _ result: TeamStorePurchaseResult) {
        switch result {
        case .cancelled:
            stop(plan, nil, nil)
        case .pending:
            stop(plan, .info, TeamPurchaseRules.pendingText)
        case .failed:
            stop(plan, .error, TeamPurchaseRules.storeFailedText)
        case let .purchased(transaction):
            stage = .confirming
            deliver(transaction, boughtPlan: plan)
        }
    }

    private func stop(_ plan: String?, _ kind: TeamPurchaseNotice.Kind?, _ text: String?, refund: UInt64? = nil) {
        buying = nil
        stage = nil
        if let kind, let text { notice = TeamPurchaseNotice(plan: plan, kind: kind, text: text, refundTransaction: refund) }
    }

    /// Sends a transaction StoreKit signed to the server, if it belongs there: only to the server and for the account
    /// its app account token was given for, and when this app doesn't know the token, only once the server says it is
    /// this account's. Anything else is left unfinished, for the account it belongs to. A transaction already on its way
    /// is joined, never sent twice.
    private func deliver(_ transaction: TeamStoreTransaction, boughtPlan: String?) {
        guard TeamPlanProducts.isTeamProduct(transaction.productId), let owner else { return }
        if var flight = flights[transaction.id] {
            if let boughtPlan {
                flight.boughtPlan = boughtPlan
                flights[transaction.id] = flight
            }
            return
        }
        switch TeamPurchaseRules.delivery(transaction, tokenOwner: transaction.appAccountToken.flatMap(tokens.owner(of:)), current: owner) {
        case .send:
            send(transaction, boughtPlan: boughtPlan)
        case .elsewhere:
            waiting.removeAll { $0.id == transaction.id }
            if let boughtPlan { stop(boughtPlan, nil, nil) }
        case .ask:
            ask(transaction, boughtPlan: boughtPlan, owner: owner)
        }
    }

    /// A transaction whose token this app was never given (bought on another device, or before the app kept tokens):
    /// the server gives this account's token, and the transaction is sent only if it is the same.
    private func ask(_ transaction: TeamStoreTransaction, boughtPlan: String?, owner: TeamPurchaseOwner) {
        let session = self.session
        flights[transaction.id] = Flight(boughtPlan: boughtPlan, session: session)
        requests.post("/team/app_store_purchase", [:]) { [weak self] response in
            guard let self, session == self.session, let flight = self.flights[transaction.id] else { return }
            self.flights[transaction.id] = nil
            switch TeamPurchaseRules.check(response) {
            case let .token(token) where token == transaction.appAccountToken:
                self.tokens.record(token, for: owner)
                self.send(transaction, boughtPlan: flight.boughtPlan)
            case .failed:
                // TeamPurchases.swift: no answer says nothing about whose it is, so it waits here and is asked about again
                // with Try again and at the next feed list load.
                if !self.waiting.contains(where: { $0.id == transaction.id }) { self.waiting.append(transaction) }
                if let plan = flight.boughtPlan, self.buying == plan { self.stop(plan, nil, nil) }
            case .token, .refused:
                // TeamPurchases.swift: the server named another token, or gave this account none: it isn't shown as this
                // account's, and stays unfinished in the App Store for the account it belongs to.
                self.waiting.removeAll { $0.id == transaction.id }
                if let plan = flight.boughtPlan, self.buying == plan { self.stop(plan, nil, nil) }
            }
        }
    }

    /// Only an answer that would be the same if it were sent again finishes the transaction; with no answer, or while
    /// the server can't reach Apple, it waits and is sent again.
    private func send(_ transaction: TeamStoreTransaction, boughtPlan: String?) {
        let session = self.session
        flights[transaction.id] = Flight(boughtPlan: boughtPlan, session: session)
        if boughtPlan == nil, !waiting.contains(where: { $0.id == transaction.id }) { waiting.append(transaction) }
        let before = viewer()
        let plan = TeamPlanProducts.plan(transaction.productId)
        requests.post("/profile/save_ios_receipt", ["signed_transaction": transaction.signed]) { [weak self] response in
            guard let self, session == self.session, let flight = self.flights.removeValue(forKey: transaction.id) else { return }
            // TeamPurchases.swift: the purchase pressed here is the transaction's, whichever call sent it first.
            let ours = flight.boughtPlan != nil && self.buying == flight.boughtPlan
            switch TeamPurchaseRules.confirmation(response) {
            case let .applied(profile):
                self.store.finish(transaction)
                self.waiting.removeAll { $0.id == transaction.id }
                if ours { self.stop(plan, nil, nil) }
                // TeamPurchases.swift: only the purchase pressed here opens the team; a renewal or a purchase sent again
                // at launch updates the plan where it is shown.
                let follow = ours ? TeamPurchaseRules.follow(before: before, after: TeamPlanViewer(profile: profile as? [AnyHashable: Any])) : .stay
                self.applied?(profile, follow)
            case let .refused(reason, message):
                // TeamPurchases.swift: finished so it isn't sent again; Apple, not NewsBlur, refunds an App Store purchase,
                // so one that paid for nothing offers Apple's refund request.
                self.store.finish(transaction)
                self.waiting.removeAll { $0.id == transaction.id }
                self.say(message, plan: plan, ours: ours, refund: TeamPurchaseRules.refundable(reason) ? transaction.id : nil)
            case let .otherAccount(message):
                // TeamPurchases.swift: left unfinished for the account it belongs to, which sends it once it signs in here.
                self.waiting.removeAll { $0.id == transaction.id }
                self.say(message, plan: plan, ours: ours)
            case .notConfirmed:
                if !self.waiting.contains(where: { $0.id == transaction.id }) { self.waiting.append(transaction) }
                if ours { self.stop(plan, nil, nil) }
            }
        }
    }

    /// A refusal under the card that was pressed, or above the cards for a purchase sent again, leaving any purchase
    /// under way where it is.
    private func say(_ message: String, plan: String?, ours: Bool, refund: UInt64? = nil) {
        if ours {
            stop(plan, .error, message, refund: refund)
        } else {
            notice = TeamPurchaseNotice(plan: nil, kind: .error, text: message, refundTransaction: refund)
        }
    }

    /// Try again, for the purchases waiting to be confirmed.
    func retryWaiting() {
        followOwner()
        for transaction in waiting { deliver(transaction, boughtPlan: nil) }
    }

    /// "Request a refund": Apple's refund request sheet for a purchase the server refused for good, or Apple's report a
    /// problem page where the sheet can't be shown.
    func requestRefund(_ transactionId: UInt64) {
        let session = self.session
        store.requestRefund(transactionId) { [weak self] result in
            guard let self, session == self.session else { return }
            switch result {
            case .requested:
                if let notice = self.notice, notice.refundTransaction == transactionId {
                    self.notice = TeamPurchaseNotice(plan: notice.plan, kind: .info, text: TeamPurchaseRules.refundRequestedText)
                }
            case .cancelled:
                break
            case .unavailable:
                self.openReportProblem?()
            }
        }
    }

    // MARK: - Purchases made elsewhere, and Restore

    /// After every feed list load (FeedsObjCViewController.m): starts hearing the store's own transactions, once, and
    /// sends each team purchase StoreKit holds unfinished that belongs to this server and account.
    func resume() {
        followOwner()
        if !listening {
            listening = true
            store.listen { [weak self] transaction in self?.heard(transaction) }
        }
        store.unfinished { [weak self] transactions in
            for transaction in transactions { self?.heard(transaction) }
        }
    }

    private func heard(_ transaction: TeamStoreTransaction) {
        followOwner()
        deliver(transaction, boughtPlan: nil)
    }

    /// Restore: the team subscriptions this Apple Account holds go to the server as purchases do, each only to the server
    /// and for the account it was bought for.
    func restore() {
        followOwner()
        store.entitlements { [weak self] transactions in
            for transaction in transactions { self?.heard(transaction) }
        }
    }

    // MARK: - The Billing tab

    func renewal(done: @escaping (TeamStoreRenewal?) -> Void) {
        store.renewal(done: done)
    }

    func ownSubscription(done: @escaping (TeamOwnStoreSubscription?) -> Void) {
        store.ownSubscription(done: done)
    }
}

/// TeamPurchases.swift: what the Objective-C side asks of the team purchases (FeedsObjCViewController.m,
/// PremiumManager.m).
@MainActor @objcMembers final class TeamPurchasesBridge: NSObject {
    /// Whether a product is a team plan's, which this file buys and confirms, so the original StoreKit observer
    /// (PremiumManager.m) leaves its transactions alone.
    nonisolated static func isTeamProduct(_ productId: String?) -> Bool {
        productId.map(TeamPlanProducts.isTeamProduct) ?? false
    }

    static func resume() {
        TeamPurchases.shared.resume()
    }

    static func restore() {
        TeamPurchases.shared.restore()
    }
}
