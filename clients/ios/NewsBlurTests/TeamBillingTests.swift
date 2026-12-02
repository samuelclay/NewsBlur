import XCTest

@testable import NewsBlur

/// TeamBillingTests.swift checks a team's plan in the app (TeamBilling.swift, TeamPurchases.swift): what each viewer's
/// Billing tab offers from GET /team/, what each team card in the premium screen offers from the profile's team fields,
/// and every step of buying a team plan in the App Store with a stand-in store and server, so nothing is lost and
/// nothing is bought twice. The rules are the web's (media/js/newsblur/reader/reader_team.js billing_state,
/// common/team_plans.js), whose node tests (node/tests/team_dialog.test.js, team_plans.test.js) say them in words, and
/// the answers are the ones apps/team/views.py app_store_purchase and apps/profile/views.py save_ios_receipt give.
@MainActor final class Test_TeamBilling: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let path: String
            let parameters: [String: String]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(path: path, parameters: parameters, done: done))
        }

        func all(_ path: String) -> [Sent] { sent.filter { $0.path == path } }
        func last(_ path: String) -> Sent? { sent.last { $0.path == path } }
    }

    /// The App Store as TeamPurchases.swift uses it, answered by the test.
    @MainActor private final class Store: TeamStoreFront {
        struct Purchase {
            let productId: String
            let token: UUID
            let done: (TeamStorePurchaseResult) -> Void
        }

        var productsAsked: [([String], ([TeamStoreProduct]?) -> Void)] = []
        var purchases: [Purchase] = []
        var unfinishedHeld: [TeamStoreTransaction] = []
        var entitlementsHeld: [TeamStoreTransaction] = []
        var finished: [UInt64] = []
        var listeners = 0
        var heard: ((TeamStoreTransaction) -> Void)?

        func products(_ ids: [String], done: @escaping ([TeamStoreProduct]?) -> Void) { productsAsked.append((ids, done)) }
        func purchase(_ productId: String, appAccountToken: UUID, done: @escaping (TeamStorePurchaseResult) -> Void) {
            purchases.append(Purchase(productId: productId, token: appAccountToken, done: done))
        }
        func unfinished(done: @escaping ([TeamStoreTransaction]) -> Void) { done(unfinishedHeld) }
        func entitlements(done: @escaping ([TeamStoreTransaction]) -> Void) { done(entitlementsHeld) }
        func finish(_ transaction: TeamStoreTransaction) { finished.append(transaction.id) }
        func listen(_ heard: @escaping (TeamStoreTransaction) -> Void) {
            listeners += 1
            self.heard = heard
        }
        func renewal(done: @escaping (TeamStoreRenewal?) -> Void) { done(nil) }
        func ownSubscription(done: @escaping (TeamOwnStoreSubscription?) -> Void) { done(nil) }
    }

    // MARK: - Payloads

    private let members: [[String: Any]] = [
        ["user_id": 23, "username": "maya", "role": "owner", "joined_date": "2026-11-20 10:00:00"],
        ["user_id": 24, "username": "devon", "role": "manager", "joined_date": "2026-11-21 10:00:00"],
    ]

    /// GET /team/ as apps/team/models.py Team.canonical answers it; billing only in the owner's.
    private func team(_ role: String, status: String = "active", plan: String = "team", billing: [String: Any]? = nil,
                      seatLimit: Int = 10) -> TeamDialogTeam {
        var json: [String: Any] = ["id": 1, "name": "Harbor Dispatch", "plan": plan, "status": status, "seat_limit": seatLimit,
                                   "seats_used": 5, "role": role, "members": members, "transfer": NSNull()]
        if role == "owner" {
            var full: [String: Any] = ["provider": "stripe", "comped": false, "paid_through": "2026-12-27 10:00:00",
                                       "pending_plan": NSNull(), "monthly_price": 79]
            for (key, value) in billing ?? [:] { full[key] = value }
            json["billing"] = full
        }
        return TeamDialogTeam(json: json)!
    }

    private let team79 = TeamStoreTransaction(id: 9001, productId: TeamPlanProducts.team, signed: "eyJ.team.79")
    private let token = UUID(uuidString: "3F2504E0-4F89-41D3-9A0C-0305E82C3301")!

    private func profile(_ fields: [String: Any]) -> [String: Any] {
        ["code": 1, "is_premium": true, "is_pro": true, "team_plan": NSNull(), "team_role": NSNull()].merging(fields) { $1 }
    }

    /// A purchase screen with both products named by the store, for an account on no team unless viewer says otherwise.
    private func purchasing(_ viewer: TeamPlanViewer = TeamPlanViewer()) -> (TeamPurchases, Store, Requests) {
        let store = Store(), requests = Requests()
        let purchases = TeamPurchases(store: store, requests: requests)
        purchases.viewer = { viewer }
        purchases.loadProducts()
        store.productsAsked.last?.1([TeamStoreProduct(id: TeamPlanProducts.team, displayPrice: "$79.99"),
                                     TeamStoreProduct(id: TeamPlanProducts.enterprise, displayPrice: "$129.99")])
        return (purchases, store, requests)
    }

    // MARK: - The Billing tab

    /// Rule: the owner changes the plan where the app can change it. A plan the App Store bills is managed in the App
    /// Store and switched here; one Google Play bills is changed there with nothing to press here; one the web bills is a
    /// link to the web; a comp has nothing to pay; a team whose plan ended is bought again, whoever billed it.
    func test_theOwnersBillingTabOffersAChangeOnlyWhereItsPlanIsSold() {
        XCTAssertEqual(TeamBillingRules.tab(team("owner", billing: ["provider": "app_store", "monthly_price": "79.99"])).actions,
                       [.manageInStore, .switchInStore(plan: "team_enterprise")])
        XCTAssertEqual(TeamBillingRules.tab(team("owner", billing: ["provider": "play", "monthly_price": "79.99"])).actions, [],
                       "Google Play changes its own subscription")
        XCTAssertEqual(TeamBillingRules.tab(team("owner", billing: ["provider": "stripe"])).actions, [.manageOnWeb])
        XCTAssertEqual(TeamBillingRules.tab(team("owner", billing: ["provider": "paypal"])).actions, [.manageOnWeb])
        let comped = TeamBillingRules.tab(team("owner", billing: ["provider": "comp", "comped": true, "paid_through": NSNull(),
                                                                  "monthly_price": 0]))
        XCTAssertEqual([comped.provider, comped.paidThrough.map { "\($0)" }], ["comp", nil])
        XCTAssertEqual(comped.actions, [])
        XCTAssertEqual(TeamBillingText.price(comped, storePrice: nil), "NewsBlur comps this team, so there's nothing to pay.")
        XCTAssertEqual(TeamBillingRules.tab(team("owner", status: "inactive", billing: ["provider": "app_store"])).actions, [.renew],
                       "A team whose plan ended is renewed, wherever it was bought")

        let switching = TeamBillingRules.tab(team("owner", billing: ["provider": "app_store", "pending_plan": "team_enterprise"]))
        XCTAssertEqual(switching.actions, [.manageInStore], "A switch already coming isn't offered again")
        XCTAssertFalse(switching.pendingEndsTeam)
        XCTAssertTrue(TeamBillingRules.tab(team("owner", billing: ["pending_plan": "pro"])).pendingEndsTeam,
                      "Moving to a plan of one's own ends the team")
        XCTAssertEqual(TeamBillingText.pending(switching)?.title, "Moves to Premium Team Enterprise on December 27, 2026")
    }

    /// Rule: everyone but the owner reads who owns the team and its plan, and nothing they could press.
    func test_aTeammatesBillingTabNamesTheOwnerAndThePlanWithNothingToChange() {
        let manager = TeamBillingRules.tab(team("manager", plan: "team_enterprise"))
        XCTAssertEqual(manager.kind, .teammate)
        XCTAssertEqual(manager.actions, [])
        XCTAssertEqual(TeamBillingText.teammateLine(manager), "maya owns this team and pays for its plan.")
        let ended = TeamBillingRules.tab(team("member", status: "inactive"))
        XCTAssertEqual(TeamBillingText.teammateLine(ended),
                       "The team's plan has ended. When maya pays for it again, the team comes straight back.")
    }

    /// Rule: the price is the store's own for a team this App Store bills, the server's otherwise, and a team on more
    /// seats than a plan comes with pays a price agreed with NewsBlur.
    func test_thePriceIsTheStoresForATeamItBills_andTheServersOtherwise() {
        let store = TeamBillingRules.tab(team("owner", billing: ["provider": "app_store", "monthly_price": "79.99"]))
        XCTAssertEqual(TeamBillingText.price(store, storePrice: "€89.99"), "€89.99 per month")
        XCTAssertEqual(TeamBillingText.price(store, storePrice: nil), "$79.99 a month", "Before the store names its price")
        XCTAssertEqual(TeamBillingText.price(TeamBillingRules.tab(team("owner")), storePrice: "€89.99"), "$79 a month",
                       "A plan the web bills is the web's price")
        let agreed = TeamBillingRules.tab(team("owner", billing: ["monthly_price": NSNull()], seatLimit: 25))
        XCTAssertEqual(TeamBillingText.price(agreed, storePrice: nil), "25 seats, at the price agreed with NewsBlur")
    }

    // MARK: - The premium screen's team cards

    /// Rule: each account sees the team cards it can use. An account on no team starts one, or renews the team it owns
    /// whose plan ended; the owner sees its plan as current and switches in the store that sold it; a manager or member
    /// is told the owner manages it and is offered nothing to buy.
    func test_eachAccountSeesTheTeamCardsItCanUse() {
        func kinds(_ viewer: TeamPlanViewer) -> [TeamPlanCard.Kind] {
            TeamPlanProducts.plans.map { TeamPlanRules.card($0, viewer: viewer).kind }
        }
        XCTAssertEqual(kinds(TeamPlanViewer()), [.start, .start], "casey, on no team")
        XCTAssertEqual(kinds(TeamPlanViewer(ownedInactivePlan: "team")), [.renew, .renewOn])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "owner", billingProvider: "comp")), [.current, .comped],
                       "maya, whose team NewsBlur comps")
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "owner", billingProvider: "app_store")), [.current, .switchUp])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team_enterprise", teamRole: "owner", billingProvider: "app_store")),
                       [.switchDown, .current])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "owner", billingProvider: "stripe")), [.current, .web])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "owner", billingProvider: "play")), [.current, .play])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team_enterprise", teamRole: "owner", billingProvider: "app_store",
                                            pendingPlan: "team")), [.switchScheduled, .current])
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "manager")), [.teammate, .teammateOther], "devon")
        XCTAssertEqual(kinds(TeamPlanViewer(teamPlan: "team", teamRole: "member")), [.teammate, .teammateOther], "priya")
        XCTAssertFalse(TeamPlanRules.card("team", viewer: TeamPlanViewer(teamPlan: "team", teamRole: "manager")).buys)

        let maya = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "owner", "team_billing_provider": "comp",
                                                    "team_paid_through": NSNull()]))
        XCTAssertEqual(TeamPlanText.status(TeamPlanRules.card("team", viewer: maya)).detail, "NewsBlur comps your team")
        XCTAssertEqual(TeamPlanText.status(TeamPlanRules.card("team_enterprise", viewer: maya)).title,
                       "NewsBlur comps your team, so its plan is changed by NewsBlur.")
        XCTAssertEqual(TeamPlanViewer(profile: [:]), TeamPlanViewer(), "An older server's profile reads as on no team")
    }

    /// Rule: the teammate the owner asked to take the team over buys its plan to accept, with the store's price, while a
    /// comp has nothing to pay and is accepted in the team dialog.
    func test_takingOverATeamThatIsPaidForIsBuyingItsPlan_aCompIsAcceptedInTheDialog() {
        let paid = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "manager", "team_is_pending_owner": true,
                                                    "team_transfer_monthly_price": 79]))
        let card = TeamPlanRules.card("team", viewer: paid)
        XCTAssertEqual(card.kind, .takeOver)
        XCTAssertTrue(card.buys)
        XCTAssertEqual(TeamPlanText.buyTitle(card), "Take over the team")
        XCTAssertEqual(TeamPlanText.buyNote(card, viewer: paid, storePrice: "$79.99"), "From then on you pay for the team, $79.99 a month.")
        XCTAssertEqual(TeamPlanRules.card("team_enterprise", viewer: paid).kind, .teammateOther, "Only the team's own plan takes it over")

        let comped = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "manager", "team_is_pending_owner": true,
                                                      "team_transfer_monthly_price": 0]))
        XCTAssertEqual(TeamPlanRules.card("team", viewer: comped).kind, .takeOverComped)
        XCTAssertFalse(TeamPlanRules.card("team", viewer: comped).buys)
    }

    // MARK: - The products

    /// Rule: without the products the row says the plans aren't sold here and offers the web, and a store that doesn't
    /// answer gives way to that too, never a spinner that stays.
    func test_withoutTheProductsTheRowSaysSo_andAStoreThatDoesntAnswerNeverLeavesItLoading() {
        XCTAssertEqual(TeamPurchases.catalog([]), .unavailable, "The store answers that it sells no such product")
        XCTAssertEqual(TeamPurchases.catalog(nil), .unreachable)
        let one = TeamPurchases.catalog([TeamStoreProduct(id: TeamPlanProducts.enterprise, displayPrice: "$129.99"),
                                         TeamStoreProduct(id: "newsblur_premium_pro", displayPrice: "$29.99")])
        XCTAssertEqual(one, .loaded([TeamPlanProducts.enterprise: TeamStoreProduct(id: TeamPlanProducts.enterprise, displayPrice: "$129.99")]))

        let store = Store()
        let purchases = TeamPurchases(store: store, requests: Requests())
        purchases.productsTimeout = 0.2
        purchases.loadProducts()
        XCTAssertEqual(purchases.catalog, .loading)
        XCTAssertEqual(store.productsAsked.first?.0, [TeamPlanProducts.team, TeamPlanProducts.enterprise])
        let gaveUp = expectation(description: "the row stops loading")
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { gaveUp.fulfill() }
        wait(for: [gaveUp], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertEqual(purchases.catalog, .unreachable)
        XCTAssertNil(purchases.product("team"))
        purchases.buy("team")
        XCTAssertNil(purchases.buying, "Nothing is bought without a product")
    }

    // MARK: - Buying

    /// Rule: the server says first whether this account may buy a team plan here, and gives the app account token to buy
    /// with. A refusal or no answer buys nothing, and pressing again while it is asked sends nothing more.
    func test_theServerIsAskedBeforeTheStore_andARefusalBuysNothing() throws {
        let (purchases, store, requests) = purchasing()
        purchases.buy("team")
        purchases.buy("team")
        purchases.buy("team_enterprise")
        XCTAssertEqual(requests.all("/team/app_store_purchase").count, 1, "One purchase at a time")
        XCTAssertTrue(store.purchases.isEmpty, "Nothing is bought before the server answers")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(
            ["code": -1, "reason": "on_team", "message": "You can only be on one team at a time. Leave your current team first."])
        XCTAssertTrue(store.purchases.isEmpty)
        XCTAssertNil(purchases.buying)
        XCTAssertEqual(purchases.notice, TeamPurchaseNotice(plan: "team", kind: .error,
                                                           text: "You can only be on one team at a time. Leave your current team first."))

        purchases.buy("team")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(nil)
        XCTAssertTrue(store.purchases.isEmpty)
        XCTAssertEqual(purchases.notice?.text, "That didn't go through. Check your connection and try again.")

        purchases.buy("team_enterprise")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
        XCTAssertEqual(store.purchases.map(\.productId), [TeamPlanProducts.enterprise])
        XCTAssertEqual(store.purchases.first?.token, token, "Bought with the token that ties it to this account")
        XCTAssertEqual(purchases.stage, .inStore)
    }

    /// Rule: what the store says of a purchase is said here: a cancel says nothing, a purchase waiting for approval says
    /// it goes through once approved, a failure says so, and none of them sends anything to the server.
    func test_aCancelledPendingOrFailedPurchaseSendsNothing() throws {
        let (purchases, store, requests) = purchasing()
        func press(_ result: TeamStorePurchaseResult) throws {
            purchases.buy("team")
            try XCTUnwrap(requests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
            try XCTUnwrap(store.purchases.last).done(result)
        }
        try press(.cancelled)
        XCTAssertNil(purchases.notice, "Cancelling in the store's sheet is no error")
        XCTAssertNil(purchases.buying)
        try press(.pending)
        XCTAssertEqual(purchases.notice?.kind, .info)
        XCTAssertEqual(purchases.notice?.text, TeamPurchaseRules.pendingText)
        try press(.failed)
        XCTAssertEqual(purchases.notice, TeamPurchaseNotice(plan: "team", kind: .error, text: TeamPurchaseRules.storeFailedText))
        XCTAssertTrue(requests.all("/profile/save_ios_receipt").isEmpty)
        XCTAssertTrue(store.finished.isEmpty)
    }

    /// Rule: the signed transaction goes to the server, and only an answer that would be the same if it were sent again
    /// finishes it: applied, or refused for good. With no answer, or while the server can't reach Apple, it waits and
    /// is kept, and one that belongs to another NewsBlur account is kept for that account.
    func test_aPurchaseIsFinishedOnlyOnceTheServerHasAnsweredForGood() throws {
        let (purchases, store, requests) = purchasing()
        var applied: [(NSDictionary, TeamPurchaseFollow)] = []
        purchases.applied = { applied.append(($0, $1)) }
        purchases.buy("team")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
        try XCTUnwrap(store.purchases.last).done(.purchased(team79))
        XCTAssertEqual(purchases.stage, .confirming)
        let sent = try XCTUnwrap(requests.last("/profile/save_ios_receipt"))
        XCTAssertEqual(sent.parameters, ["signed_transaction": "eyJ.team.79"])
        sent.done(["code": -1, "reason": "verify_later", "message": "The App Store couldn't be reached to confirm this purchase. Try again shortly."])
        XCTAssertTrue(store.finished.isEmpty, "Apple couldn't be reached, so it is sent again")
        XCTAssertEqual(purchases.waiting, [team79])

        purchases.retryWaiting()
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(nil)
        XCTAssertTrue(store.finished.isEmpty, "No answer keeps it")
        XCTAssertEqual(purchases.waiting, [team79])

        purchases.retryWaiting()
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(
            ["code": -1, "reason": "other_account", "message": "This purchase belongs to another NewsBlur account."])
        XCTAssertTrue(store.finished.isEmpty, "Kept for the account it belongs to")
        XCTAssertEqual(purchases.waiting, [])
        XCTAssertEqual(purchases.notice?.text, "This purchase belongs to another NewsBlur account.")

        let ended = TeamStoreTransaction(id: 9002, productId: TeamPlanProducts.team, signed: "eyJ.ended")
        purchases.confirm(ended)
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(
            ["code": -1, "reason": "ended", "message": "This purchase has ended or was refunded, so your plan hasn't changed."])
        XCTAssertEqual(store.finished, [9002], "Refused for good")
        XCTAssertTrue(applied.isEmpty)
    }

    /// Rule: a purchase the server applied is finished once, and the account that now owns a team it didn't own goes to
    /// the team dialog, which asks for its name. A switch between the team plans stays on the screen.
    func test_anAppliedPurchaseIsFinishedAndOpensTheTeamItStarted() throws {
        let (purchases, store, requests) = purchasing()
        var applied: [(NSDictionary, TeamPurchaseFollow)] = []
        purchases.applied = { applied.append(($0, $1)) }
        purchases.buy("team")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
        try XCTUnwrap(store.purchases.last).done(.purchased(team79))
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(profile(["team_plan": "team", "team_role": "owner",
                                                                                 "team_billing_provider": "app_store"]))
        XCTAssertEqual(store.finished, [9001])
        XCTAssertEqual(applied.map { $0.1 }, [.openTeam])
        XCTAssertEqual(applied.first?.0["team_role"] as? String, "owner")
        XCTAssertNil(purchases.buying)

        let owner = TeamPlanViewer(teamPlan: "team", teamRole: "owner", billingProvider: "app_store")
        let (switching, switchStore, switchRequests) = purchasing(owner)
        var follows: [TeamPurchaseFollow] = []
        switching.applied = { follows.append($1) }
        switching.buy("team_enterprise")
        try XCTUnwrap(switchRequests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
        try XCTUnwrap(switchStore.purchases.last).done(.purchased(TeamStoreTransaction(id: 9003, productId: TeamPlanProducts.enterprise,
                                                                                       signed: "eyJ.enterprise")))
        try XCTUnwrap(switchRequests.last("/profile/save_ios_receipt")).done(profile(["team_plan": "team_enterprise",
                                                                                       "team_role": "owner"]))
        XCTAssertEqual(follows, [.stay])
    }

    /// Rule: while a purchase waits to be confirmed nothing more is bought, and Try again sends the same signed
    /// transaction, so a team is never paid for twice.
    func test_aPurchaseWaitingToBeConfirmedIsNeverBoughtAgain() throws {
        let (purchases, store, requests) = purchasing()
        purchases.buy("team")
        try XCTUnwrap(requests.last("/team/app_store_purchase")).done(["code": 1, "app_account_token": token.uuidString])
        try XCTUnwrap(store.purchases.last).done(.purchased(team79))
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(nil)
        XCTAssertEqual(purchases.waiting, [team79])

        purchases.buy("team")
        purchases.buy("team_enterprise")
        XCTAssertEqual(requests.all("/team/app_store_purchase").count, 1, "No second purchase while one waits")
        XCTAssertEqual(store.purchases.count, 1)

        purchases.retryWaiting()
        purchases.retryWaiting()
        let resent = requests.all("/profile/save_ios_receipt")
        XCTAssertEqual(resent.count, 2, "Sent again once, however often Try again is pressed while it is out")
        XCTAssertEqual(resent.last?.parameters, ["signed_transaction": "eyJ.team.79"])
        resent.last?.done(profile(["team_plan": "team", "team_role": "owner"]))
        XCTAssertEqual(store.finished, [9001])
        XCTAssertEqual(purchases.waiting, [])
    }

    /// Rule: at the feed list's load the store's unfinished team purchases are sent, and so is every team transaction
    /// the store makes on its own (a renewal, an approval that waited), heard once however often the feed list loads.
    /// None of them opens the team dialog; only a purchase pressed on the screen does.
    func test_purchasesTheServerHasntConfirmedAreSentAtTheNextStart_withoutOpeningAnything() throws {
        let store = Store(), requests = Requests()
        let purchases = TeamPurchases(store: store, requests: requests)
        var follows: [TeamPurchaseFollow] = []
        purchases.applied = { follows.append($1) }
        store.unfinishedHeld = [team79, TeamStoreTransaction(id: 77, productId: "newsblur_premium_pro", signed: "eyJ.pro")]
        purchases.resume()
        purchases.resume()
        XCTAssertEqual(store.listeners, 1)
        XCTAssertEqual(requests.all("/profile/save_ios_receipt").map(\.parameters), [["signed_transaction": "eyJ.team.79"]],
                       "A team purchase once while it is out, and nothing for the plans PremiumManager.m buys")
        XCTAssertEqual(purchases.waiting, [team79])
        try XCTUnwrap(requests.last("/profile/save_ios_receipt")).done(profile(["team_plan": "team", "team_role": "owner"]))
        XCTAssertEqual(follows, [.stay])
        XCTAssertEqual(store.finished, [9001])

        store.heard?(TeamStoreTransaction(id: 9010, productId: TeamPlanProducts.team, signed: "eyJ.renewal"))
        XCTAssertEqual(requests.last("/profile/save_ios_receipt")?.parameters, ["signed_transaction": "eyJ.renewal"])
    }

    /// Rule: Restore sends the team subscriptions this Apple Account holds, so a team plan bought here is found again.
    func test_restoreFindsATeamPlan() {
        let store = Store(), requests = Requests()
        let purchases = TeamPurchases(store: store, requests: requests)
        store.entitlementsHeld = [TeamStoreTransaction(id: 5, productId: TeamPlanProducts.enterprise, signed: "eyJ.restored"),
                                  TeamStoreTransaction(id: 6, productId: "newsblur_premium_archive", signed: "eyJ.archive")]
        purchases.restore()
        XCTAssertEqual(requests.all("/profile/save_ios_receipt").map(\.parameters), [["signed_transaction": "eyJ.restored"]])
    }

    /// Rule: an answer for one account never arrives once another signs in (AppTeamRequests), so a purchase still out
    /// then is sent again for the account now signed in rather than waiting on an answer that never comes.
    func test_aPurchaseStillOutWhenTheAccountChangesIsSentAgain() {
        let store = Store(), requests = Requests()
        let purchases = TeamPurchases(store: store, requests: requests)
        var account = "maya"
        purchases.account = { account }
        store.unfinishedHeld = [team79]
        purchases.resume()
        account = "casey"
        purchases.resume()
        XCTAssertEqual(requests.all("/profile/save_ios_receipt").count, 2)
    }

    /// Rule: each answer of the two purchase endpoints means what the server says it means.
    func test_eachAnswerOfThePurchaseEndpointsIsReadAsTheServerMeansIt() {
        XCTAssertEqual(TeamPurchaseRules.check(["code": 1, "app_account_token": token.uuidString]), .token(token))
        XCTAssertEqual(TeamPurchaseRules.check(["code": 1, "app_account_token": "not a token"]), .failed)
        XCTAssertEqual(TeamPurchaseRules.check(["code": -1, "reason": "team_billed_elsewhere",
                                                "message": "Your team is already paid for another way, so it can't be bought here."]),
                       .refused(message: "Your team is already paid for another way, so it can't be bought here."))
        XCTAssertEqual(TeamPurchaseRules.check(nil), .failed)
        XCTAssertEqual(TeamPurchaseRules.confirmation(["code": -1, "reason": "on_team", "message": "You're on another team."]),
                       .refused(reason: "on_team", message: "You're on another team."))
        XCTAssertEqual(TeamPurchaseRules.confirmation(["code": -1, "reason": "not_verified", "message": ""]),
                       .refused(reason: "not_verified", message: "That didn't go through. Check your connection and try again."))
        XCTAssertEqual(TeamPurchaseRules.confirmation(["is_premium": true]), .notConfirmed, "An answer without a code isn't one")
        XCTAssertEqual(TeamPurchaseRules.follow(before: TeamPlanViewer(teamPlan: "team", teamRole: "manager", isPendingOwner: true),
                                                after: TeamPlanViewer(teamPlan: "team", teamRole: "owner")), .openTeam,
                       "Taking a team over opens it")
    }
}
