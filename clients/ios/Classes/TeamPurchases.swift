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

/// A transaction the App Store signed for a product: its id, its product, and the JWS the server verifies.
struct TeamStoreTransaction: Equatable {
    let id: UInt64
    let productId: String
    let signed: String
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
        return TeamStoreTransaction(id: transaction.id, productId: transaction.productID, signed: verification.jwsRepresentation)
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
}

/// TeamPurchases.swift: the team plans in the App Store, for the premium screen's team row (TeamPlansView.swift) and the
/// Billing tab: the products and their prices, a purchase from the server's check to its confirmation, purchases the
/// server hasn't confirmed, and Restore.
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

    static let shared: TeamPurchases = {
        let purchases = TeamPurchases(store: AppStoreTeamFront(), requests: AppTeamRequests())
        purchases.viewer = { TeamPlanViewer(profile: NewsBlurAppDelegate.shared?.dictUserProfile) }
        purchases.account = { NewsBlurAppDelegate.shared?.activeUsername }
        purchases.applied = { profile, follow in TeamPlansPresenter.applied(profile, follow: follow) }
        return purchases
    }()

    /// Posted after a purchase applied, so the premium screen and the Billing tab show the plan the server answered with.
    static let didApplyNotification = Notification.Name("TeamPurchasesDidApply")

    @Published private(set) var catalog: Catalog = .idle
    /// The plan being bought, and where its purchase is.
    @Published private(set) var buying: String?
    @Published private(set) var stage: Stage?
    @Published private(set) var notice: TeamPurchaseNotice?
    /// Purchases the App Store made that the server hasn't confirmed yet. While one waits nothing more is bought.
    @Published private(set) var waiting: [TeamStoreTransaction] = []

    let store: TeamStoreFront
    let requests: TeamRequesting
    /// The account's team fields as the app read them last (the feed list's user_profile).
    var viewer: () -> TeamPlanViewer = { TeamPlanViewer() }
    var account: () -> String? = { nil }
    /// What the app does once the server applied a purchase: the profile it answered with, and where to go.
    var applied: ((NSDictionary, TeamPurchaseFollow) -> Void)?
    /// How long the store gets to name the products before the row says it couldn't be reached.
    var productsTimeout: TimeInterval = 20

    private var productsAsked = 0
    private var confirming: Set<UInt64> = []
    private var listening = false
    private var resumedFor: String?

    init(store: TeamStoreFront, requests: TeamRequesting) {
        self.store = store
        self.requests = requests
    }

    func product(_ plan: String) -> TeamStoreProduct? {
        guard case let .loaded(products) = catalog, let id = TeamPlanProducts.productId(plan) else { return nil }
        return products[id]
    }

    // MARK: - The products

    /// Asks the App Store for the team products as the premium screen opens, unless it already named them. A notice left
    /// from an earlier visit goes.
    func loadProducts() {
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
        guard buying == nil, waiting.isEmpty, let product = product(plan) else { return }
        buying = plan
        stage = .checking
        notice = nil
        requests.post("/team/app_store_purchase", [:]) { [weak self] response in
            guard let self, self.buying == plan, self.stage == .checking else { return }
            switch TeamPurchaseRules.check(response) {
            case .failed:
                self.stop(plan, .error, TeamDialogRules.failedMessage)
            case let .refused(message):
                self.stop(plan, .error, message)
            case let .token(token):
                self.stage = .inStore
                self.store.purchase(product.id, appAccountToken: token) { [weak self] result in
                    self?.bought(plan, result)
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
            confirm(transaction, bought: true)
        }
    }

    private func stop(_ plan: String?, _ kind: TeamPurchaseNotice.Kind?, _ text: String?) {
        buying = nil
        stage = nil
        if let kind, let text { notice = TeamPurchaseNotice(plan: plan, kind: kind, text: text) }
    }

    /// Sends a signed transaction to the server. Only an answer that would be the same if it were sent again finishes
    /// it; with no answer, or while the server can't reach Apple, it waits and is sent again.
    func confirm(_ transaction: TeamStoreTransaction, bought: Bool = false) {
        guard TeamPlanProducts.isTeamProduct(transaction.productId), !confirming.contains(transaction.id) else { return }
        confirming.insert(transaction.id)
        let before = viewer()
        let plan = TeamPlanProducts.plan(transaction.productId)
        requests.post("/profile/save_ios_receipt", ["signed_transaction": transaction.signed]) { [weak self] response in
            guard let self else { return }
            self.confirming.remove(transaction.id)
            let ours = bought && self.buying == plan
            switch TeamPurchaseRules.confirmation(response) {
            case let .applied(profile):
                self.store.finish(transaction)
                self.waiting.removeAll { $0.id == transaction.id }
                if ours { self.stop(plan, nil, nil) }
                // TeamPurchases.swift: only the purchase pressed here opens the team; a renewal or a purchase sent again
                // at launch updates the plan where it is shown.
                let follow = ours ? TeamPurchaseRules.follow(before: before, after: TeamPlanViewer(profile: profile as? [AnyHashable: Any])) : .stay
                self.applied?(profile, follow)
            case let .refused(_, message):
                self.store.finish(transaction)
                self.waiting.removeAll { $0.id == transaction.id }
                self.say(message, plan: plan, ours: ours)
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
    private func say(_ message: String, plan: String?, ours: Bool) {
        if ours {
            stop(plan, .error, message)
        } else {
            notice = TeamPurchaseNotice(plan: nil, kind: .error, text: message)
        }
    }

    /// Try again, for the purchases waiting to be confirmed.
    func retryWaiting() {
        for transaction in waiting { confirm(transaction) }
    }

    // MARK: - Purchases made elsewhere, and Restore

    /// After every feed list load (FeedsObjCViewController.m): starts hearing the store's own transactions, once, and
    /// sends each team purchase StoreKit holds unfinished. A request still out for another account never answers
    /// (AppTeamRequests), so a change of account sends them again.
    func resume() {
        if resumedFor != account() {
            resumedFor = account()
            confirming.removeAll()
        }
        if !listening {
            listening = true
            store.listen { [weak self] transaction in self?.heard(transaction) }
        }
        store.unfinished { [weak self] transactions in
            for transaction in transactions { self?.heard(transaction) }
        }
    }

    private func heard(_ transaction: TeamStoreTransaction) {
        guard TeamPlanProducts.isTeamProduct(transaction.productId) else { return }
        if !waiting.contains(where: { $0.id == transaction.id }) { waiting.append(transaction) }
        confirm(transaction)
    }

    /// Restore: the team subscriptions this Apple Account holds go to the server as purchases do, so a team plan bought
    /// on this Apple Account is found again for the account it was bought for.
    func restore() {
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
