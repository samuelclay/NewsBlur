import SwiftUI
import XCTest

@testable import NewsBlur

/// TeamBillingTests.swift checks a team's plan in the app (TeamBilling.swift): the owner's read only Billing tab from
/// the billing GET /team/ carries (apps/team/client_billing.py owner_billing), and the premium screen's team cards from
/// the profile's team fields, team_rates and team_plans_url (apps/team/models.py team_plan_fields). Team plans are
/// bought and managed on the web only, so nothing here buys anything. The rules are the web's
/// (media/js/newsblur/reader/reader_team.js make_billing_tab, common/team_plans.js), and the payloads have the shapes
/// of the contract's example (billing piece 11).
@MainActor final class Test_TeamBilling: XCTestCase {
    private var previousLanguage: Any?
    private var previousZone: TimeZone!

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        previousZone = NSTimeZone.default
        NSTimeZone.default = TimeZone(identifier: "UTC")!
    }

    override func tearDown() {
        NSTimeZone.default = previousZone
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    // MARK: - Payloads

    private let rates: [String: Any] = [
        "version": 1, "currency": "usd",
        "team": ["base_cents": 4900, "teammate_cents": 600,
                 "message": "It's $49 a month, plus $6 for each other teammate who reads a story that month."],
        "team_enterprise": ["base_cents": 7900, "teammate_cents": 900,
                            "message": "It's $79 a month, plus $9 for each other teammate who reads a story that month."],
    ]

    /// The owner's billing at 12:00 UTC on October 15, 2027, as the contract's example has it: the team was bought on
    /// September 20, devon read on October 5 and priya, who joined later, on October 12.
    private func billing(_ overrides: [String: Any] = [:]) -> [String: Any] {
        [
            "currency": "usd", "provider": "stripe", "comped": false,
            "month": "2027-10", "month_start": 1822348800, "month_end": 1825027200,
            "billed_since": 1821441600, "span_start": 1822348800, "paid_through": 1825027200,
            "last_payment": ["payment_id": 34627, "date": 1822352400, "cents": 5100],
            "pending_plan": NSNull(), "rates": rates, "offered_rates": rates, "base_cents": 4900, "teammate_cents": 600,
            "most_a_month_cents": 7300, "most_a_month_message": "At its maximum size of 5 people, the team costs at most $73 a month.",
            "active_teammates": [["user_id": 24, "username": "devon", "first_read_date": 1822694400, "cents": 600],
                                 ["user_id": 25, "username": "priya", "first_read_date": 1823299200, "cents": 425]],
            "teammates_so_far_cents": 1025, "teammates_so_far_rounded_cents": 1000,
            "so_far_message": "So far this month, 2 teammates have read a story: $10 if they stay on the team until the month ends.",
            "last_month": ["month": "2027-09", "span_start": 1821441600, "span_end": 1822348800, "status": "billed", "teammates": 1,
                           "teammates_cents": 200, "billed_cents": 200, "billed_date": 1822349100,
                           "message": "In September, 1 teammate read a story, and $2 was billed for them."],
            "agreed": ["username": "maya", "date": 1821442000, "plan": "team", "rate_version": 1, "seat_limit": 5],
            "next_rates": NSNull(),
        ].merging(overrides) { $1 }
    }

    private func member(_ userId: Int, _ username: String, _ role: String) -> [String: Any] {
        ["user_id": userId, "username": username, "role": role, "joined_date": "2026-11-27 21:25:43.823725", "photo_url": NSNull()]
    }

    /// GET /team/ as the owner reads it, with billing; a manager's or member's answer has none.
    private func team(_ role: String = "owner", status: String = "active", billing: [String: Any]? = nil) -> TeamDialogTeam {
        var json: [String: Any] = [
            "id": 1, "name": "Harbor Dispatch", "plan": "team", "status": status, "seat_limit": 5, "seats_used": 4,
            "can_change_seat_limit": role == "owner", "role": role, "transfer": NSNull(),
            "members": [member(23, "maya", "owner"), member(24, "devon", "manager"), member(25, "priya", "member"),
                        member(26, "jordan", "member")],
        ]
        if role == "owner" { json["billing"] = billing ?? self.billing() }
        return TeamDialogTeam(json: json)!
    }

    private func tab(_ team: TeamDialogTeam) throws -> TeamBillingTab {
        try XCTUnwrap(TeamBillingRules.tab(team))
    }

    // MARK: - The Billing tab

    /// Rule: the owner's Billing tab shows the server's billing as the web does: this month's rates in the server's
    /// words, money from cents, times from Unix seconds, each teammate who read with what they cost, the total the 1st
    /// bills rounded down to whole dollars, last month's bill, who agreed to the rates, and the team's maximum size with
    /// the most a month can cost at it.
    func test_theOwnersBillingTabShowsTheServersBillingRowByRow() throws {
        let tab = try tab(team())
        XCTAssertEqual(tab.planLine, TeamBillingLine(title: "Premium Team",
                                                     detail: "It's $49 a month, plus $6 for each other teammate who reads a story that month."))
        XCTAssertEqual(tab.lastPayment?.title, "$51 on October 1, 2027")
        XCTAssertEqual(tab.invoicePath, "/profile/invoice/34627/")
        XCTAssertEqual(tab.paidThrough, "November 1, 2027", "paid_through is Unix seconds")
        let month = try XCTUnwrap(tab.month)
        XCTAssertEqual(month.title, "October 2027")
        XCTAssertEqual(month.sentence, "So far this month, 2 teammates have read a story: $10 if they stay on the team until the month ends.")
        XCTAssertEqual(month.readers, [
            TeamBillingReaderLine(id: 24, name: "devon", detail: "First read on Oct 5", amount: "$6"),
            TeamBillingReaderLine(id: 25, name: "priya", detail: "First read on Oct 12", amount: "$4.25"),
        ])
        XCTAssertEqual(month.total, TeamBillingLine(title: "$10", detail: "$10.25 before rounding down to whole dollars"))
        XCTAssertEqual(tab.lastMonthTitle, "September 2027")
        XCTAssertEqual(tab.lastMonth, TeamBillingLine(title: "$2, billed on October 1, 2027",
                                                      detail: "In September, 1 teammate read a story, and $2 was billed for them."))
        XCTAssertEqual(tab.agreed, TeamBillingLine(title: "maya agreed on September 20, 2027",
                                                   detail: "For Premium Team, at a maximum size of 5 people"))
        XCTAssertEqual(tab.maximumSize, TeamBillingLine(title: "5 people", detail: "4 people are on the team now."))
        XCTAssertEqual(tab.mostAMonth, "At its maximum size of 5 people, the team costs at most $73 a month.")
        XCTAssertNil(tab.comingUp)
        XCTAssertNil(tab.newRates)

        let rounded = try self.tab(team(billing: billing(["teammates_so_far_cents": 1000])))
        XCTAssertEqual(rounded.month?.total, TeamBillingLine(title: "$10", detail: nil), "A whole dollar total says nothing about rounding")
    }

    /// Rule: last month's bill reads as the server's status says: billed with its date, being billed now, nothing
    /// billed, or not charged for a month Stripe never billed or whose payment was taken back.
    func test_lastMonthsBillReadsAsBilledBilledNothingOrNotCharged() throws {
        func status(_ status: String, _ fields: [String: Any] = [:]) throws -> String? {
            var last = (billing()["last_month"] as? [String: Any] ?? [:]).merging(fields) { $1 }
            last["status"] = status
            return try tab(team(billing: billing(["last_month": last]))).lastMonth?.title
        }
        XCTAssertEqual(try status("open", ["billed_cents": 0, "billed_date": NSNull()]), "$2, being billed now")
        XCTAssertEqual(try status("billed_nothing", ["teammates": 0, "teammates_cents": 0, "billed_cents": 0, "billed_date": NSNull()]),
                       "Nothing billed")
        XCTAssertEqual(try status("failed", ["billed_cents": 0, "billed_date": NSNull()]), "Not charged")
        XCTAssertEqual(try status("waived", ["billed_cents": 0, "billed_date": NSNull()]), "Not charged")
        XCTAssertNil(try tab(team(billing: billing(["last_month": NSNull()]))).lastMonth, "No span paid last month, no row")
    }

    /// Rule: a switch to a plan of the owner's own waits for the end of the period paid for and ends the team, and
    /// newer rates the owner was told of show from the month they start in.
    func test_aWaitingSwitchAndNewerRatesSayWhen() throws {
        var next = rates
        next["from_month"] = 1827619200
        next["month"] = "2027-12"
        next["message"] = "From December 1, 2027, your team's plan costs $55 a month, plus $7 for each other teammate who reads a story that month."
        let tab = try tab(team(billing: billing(["pending_plan": "pro", "next_rates": next])))
        XCTAssertEqual(tab.comingUp, TeamBillingLine(title: "Moves to Premium Pro on November 1, 2027",
                                                     detail: "The team ends that day, and everyone on it goes back to their own plan."))
        XCTAssertEqual(tab.newRates, TeamBillingLine(title: "From December 2027", detail: next["message"] as? String))
    }

    /// Rule: a comp shows that it is free and none of the money: no payment, no date paid through, no amounts, no total,
    /// no last month's bill and no most a month, though who read is still listed.
    func test_aCompShowsItIsFreeAndNoMoney() throws {
        let comp = try tab(team(billing: billing([
            "provider": "comp", "comped": true, "billed_since": NSNull(), "span_start": NSNull(), "paid_through": NSNull(),
            "last_payment": NSNull(), "base_cents": 0, "teammate_cents": 0, "most_a_month_cents": 0, "most_a_month_message": NSNull(),
            "active_teammates": [["user_id": 24, "username": "devon", "first_read_date": 1822694400, "cents": 0]],
            "teammates_so_far_cents": 0, "teammates_so_far_rounded_cents": 0, "agreed": NSNull(),
            "so_far_message": "So far this month, 1 teammate has read a story.",
        ])))
        XCTAssertTrue(comp.comped)
        XCTAssertEqual(comp.planLine.detail, "NewsBlur comps this team, so there's nothing to pay.")
        XCTAssertNil(comp.lastPayment)
        XCTAssertNil(comp.paidThrough)
        XCTAssertEqual(comp.month?.readers.map(\.amount), [nil])
        XCTAssertNil(comp.month?.total)
        XCTAssertNil(comp.lastMonth, "A team paid for last month and comped now shows no bill")
        XCTAssertNil(comp.mostAMonth)
        XCTAssertEqual(comp.maximumSize.title, "5 people")
    }

    /// Rule: a team whose plan ended shows when, and no month in progress.
    func test_aTeamWhosePlanEndedShowsWhen() throws {
        let ended = try tab(team(status: "inactive", billing: billing(["paid_through": 1822348800])))
        XCTAssertTrue(ended.ended)
        XCTAssertEqual(ended.planLine.detail, "Ended on October 1, 2027")
        XCTAssertNil(ended.month)
        XCTAssertNil(ended.lastPayment)
    }

    /// Rule: a billing month is named on the UTC calendar team billing runs on, so a reader west of UTC sees the month
    /// the server means, while times are shown in the reader's own zone.
    func test_aMonthIsNamedOnTheUTCCalendarWhereverTheReaderIs() throws {
        NSTimeZone.default = TimeZone(identifier: "America/Los_Angeles")!
        XCTAssertEqual(TeamMonth.name("2027-11"), "November 2027")
        XCTAssertEqual(TeamMonth.name("2027-01"), "January 2027")
        let tab = try tab(team())
        XCTAssertEqual(tab.month?.title, "October 2027")
        XCTAssertEqual(tab.lastMonthTitle, "September 2027")
        XCTAssertEqual(tab.paidThrough, "October 31, 2027", "00:00 UTC on November 1 is still October 31 in California")
        XCTAssertEqual(TeamMonth.name("2027-13"), "")
        XCTAssertEqual(TeamMonth.name(nil), "")
    }

    // MARK: - The premium screen's team cards

    private func profile(_ fields: [String: Any]) -> [String: Any] {
        ["code": 1, "is_premium": true, "team_plan": NSNull(), "team_role": NSNull(), "team_rates": rates,
         "team_plans_url": "https://localhost/?next=premium&plan=teams"].merging(fields) { $1 }
    }

    /// Rule: the team cards show each plan's rates from team_rates, formatted from cents, and whoever has something to
    /// do on the web (start a team, bring one back, take a paid one over, change a plan Stripe bills) is sent there, as
    /// team plans are bought and managed on the web only. A teammate, or a comp's owner, has nothing to do there.
    func test_theTeamCardsShowTheServersRatesAndSendEveryPurchaseToTheWeb() throws {
        let casey = TeamPlanViewer(profile: profile([:]))
        XCTAssertEqual(TeamPlanRules.rates("team", viewer: casey)?.base, "$49")
        XCTAssertEqual(TeamPlanRules.rates("team", viewer: casey)?.teammate, "$6")
        XCTAssertEqual(TeamPlanRules.rates("team_enterprise", viewer: casey)?.base, "$79")
        XCTAssertEqual(TeamPlanRules.rates("team_enterprise", viewer: casey)?.teammate, "$9")
        XCTAssertEqual(TeamPlanText.teammateRate("$6"), "plus $6 for each other teammate who reads a story that month")
        XCTAssertEqual(casey.plansURL, URL(string: "https://localhost/?next=premium&plan=teams"))
        XCTAssertNil(TeamPlanRules.rates("team", viewer: TeamPlanViewer(profile: profile(["team_rates": NSNull()]))),
                     "Without the server's rates a card shows no price")

        func kinds(_ viewer: TeamPlanViewer) -> [TeamPlanCard.Kind] { TeamPlans.all.map { TeamPlanRules.card($0, viewer: viewer).kind } }
        XCTAssertEqual(kinds(casey), [.start, .start])
        XCTAssertTrue(TeamPlanRules.offersWeb(casey), "Starting a team is on the web")
        let lapsed = TeamPlanViewer(profile: profile(["team_owned_inactive_plan": "team"]))
        XCTAssertEqual(kinds(lapsed), [.renew, .renewOn])
        XCTAssertTrue(TeamPlanRules.offersWeb(lapsed), "Bringing a team back is on the web")
        XCTAssertEqual(TeamPlanText.note(TeamPlanRules.card("team_enterprise", viewer: lapsed), viewer: lapsed),
                       "Your team comes straight back, with everyone on it, on Premium Team Enterprise.")

        let stripeOwner = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "owner", "team_billing_provider": "stripe",
                                                           "team_paid_through": 1825027200]))
        XCTAssertEqual(kinds(stripeOwner), [.current, .otherOnWeb])
        XCTAssertTrue(TeamPlanRules.offersWeb(stripeOwner))
        XCTAssertEqual(TeamPlanText.status(TeamPlanRules.card("team", viewer: stripeOwner))?.detail, "Paid through November 1, 2027")
        XCTAssertEqual(TeamPlanRules.card("team", viewer: stripeOwner).teamTab, .billing)

        let maya = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "owner", "team_billing_provider": "comp",
                                                    "team_paid_through": NSNull()]))
        XCTAssertEqual(kinds(maya), [.current, .comped], "maya, whose team NewsBlur comps")
        XCTAssertFalse(TeamPlanRules.offersWeb(maya))
        XCTAssertEqual(TeamPlanText.status(TeamPlanRules.card("team", viewer: maya))?.detail, "NewsBlur comps your team")

        for role in ["manager", "member"] {
            let teammate = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": role, "team_billing_provider": "stripe"]))
            XCTAssertEqual(kinds(teammate), [.current, .otherOnWeb], role)
            XCTAssertTrue(TeamPlanRules.offersWeb(teammate), role)
            XCTAssertEqual(TeamPlanRules.card("team", viewer: teammate).teamTab, .billing, "\(role) sees team billing")
            let compTeammate = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": role, "team_billing_provider": "comp"]))
            XCTAssertEqual(kinds(compTeammate), [.current, .comped], role)
            XCTAssertFalse(TeamPlanRules.offersWeb(compTeammate), role)
        }
        XCTAssertEqual(TeamPlanViewer(profile: [:]).plansURL, nil)
        XCTAssertNil(TeamPlanViewer(profile: profile(["team_plans_url": "javascript:alert(1)"])).plansURL, "Only a web page is opened")
    }

    /// Rule: the premium screen's team cards end with the line that team plans are managed on the web for whoever has
    /// something to do there, with the button only where the storefront allows a link out; before the storefront
    /// answers neither shows, so nothing appears and then goes. The section is drawn for real in a window and read
    /// through what its views say they draw (TeamDrawn): the line and the button.
    func test_thePremiumScreensTeamCardsHaveTheWebButtonOnlyWhereTheStorefrontAllowsIt() throws {
        let address = try XCTUnwrap(URL(string: "https://teamplans.example/?next=premium&plan=teams"))
        let casey = TeamPlanViewer(profile: profile(["team_plans_url": address.absoluteString]))
        let palette = TeamPlansPalette(card: .white, secondary: .gray, text: .black, detail: .gray, border: .gray, green: .green)
        for (allows, button, line) in [(true, true, true), (false, false, true), (nil, false, false)] as [(Bool?, Bool, Bool)] {
            let section = TeamPlansSection(viewer: casey, palette: palette, ownSubscription: nil, storefrontAllowsLinkOut: allows)
            let drawn = try TeamDrawn.elements(section)
            let state = "storefront allows: \(allows.map(String.init(describing:)) ?? "not answered")"
            XCTAssertEqual(drawn.filter(\.leadsToTheWebsPlans).count, button ? 1 : 0, state)
            XCTAssertEqual(drawn.filter { $0.label == TeamPlanText.managedOnWeb }.count, line ? 1 : 0, state)
        }
    }

    /// Rule: the button to the web's team plans shows only in a storefront whose rules allow a link to a purchase
    /// outside the app, the United States today. Anywhere else, or where the storefront can't be read, the line that
    /// team plans are managed on the web shows alone, and until the storefront answers nothing shows.
    func test_theButtonToTheWebsTeamPlansShowsOnlyWhereTheStorefrontAllowsALinkOut() throws {
        XCTAssertTrue(TeamStorefronts.allowLinkOut("USA"))
        for code in ["GBR", "FRA", "DEU", "NLD", "CAN", "MEX", "BRA", "JPN", "KOR", "AUS", "IND"] {
            XCTAssertFalse(TeamStorefronts.allowLinkOut(code), code)
        }
        XCTAssertFalse(TeamStorefronts.allowLinkOut(nil), "A storefront that can't be read allows no link")
        XCTAssertFalse(TeamStorefronts.allowLinkOut(""))

        let url = try XCTUnwrap(TeamPlanViewer(profile: profile([:])).plansURL)
        XCTAssertEqual(TeamPlanRules.webPlans(url, storefrontAllows: true), .button(url))
        XCTAssertEqual(TeamPlanRules.webPlans(url, storefrontAllows: false), .lineOnly)
        XCTAssertEqual(TeamPlanRules.webPlans(url, storefrontAllows: nil), .asking, "Nothing shows before the storefront answers")
        XCTAssertEqual(TeamPlanRules.webPlans(nil, storefrontAllows: true), .lineOnly, "A profile with no address gets the line alone")
    }

    /// Rule: taking a team over is free only when the profile says both its prices are 0. A paid one says what it costs
    /// and goes to the web; one whose prices are missing is not read as free.
    func test_takingOverIsFreeOnlyWhenTheProfileSaysBothPricesAre0() {
        let paid = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "manager", "team_is_pending_owner": true,
                                                    "team_transfer_base_cents": 5500, "team_transfer_teammate_cents": 700,
                                                    "team_transfer_seat_limit": 10, "team_transfer_rate_version": 2]))
        let card = TeamPlanRules.card("team", viewer: paid)
        XCTAssertEqual(card.kind, .takeOver)
        XCTAssertNil(card.teamTab)
        XCTAssertTrue(TeamPlanRules.offersWeb(paid))
        XCTAssertEqual(TeamPlanText.note(card, viewer: paid),
                       "From the day you pay, the team is yours, at $55 a month plus $7 for each other teammate who reads a story that month.")
        XCTAssertEqual(TeamPlanRules.card("team_enterprise", viewer: paid).kind, .comped, "Only the team's own plan takes it over")

        let comped = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "manager", "team_is_pending_owner": true,
                                                      "team_transfer_base_cents": 0, "team_transfer_teammate_cents": 0,
                                                      "team_transfer_rate_version": NSNull()]))
        XCTAssertEqual(TeamPlanRules.card("team", viewer: comped).kind, .takeOverComped)
        XCTAssertEqual(TeamPlanRules.card("team", viewer: comped).teamTab, .members, "A comp is accepted in the team dialog")
        XCTAssertFalse(TeamPlanRules.offersWeb(comped))

        let unpriced = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "manager", "team_is_pending_owner": true]))
        XCTAssertEqual(TeamPlanRules.card("team", viewer: unpriced).kind, .takeOver, "A missing price is not a comp")
    }

    /// Rule: someone whose own plan the App Store bills is told it keeps renewing when they start or bring back a team
    /// on the web, and a teammate is told the team covers it, since NewsBlur can't cancel it.
    func test_aPlanOfOnesOwnInTheAppStoreIsNamedWhereItMatters() {
        let casey = TeamPlanViewer(profile: profile([:]))
        XCTAssertEqual(TeamPlanText.ownPlanNote(casey, ownSubscription: .renews),
                       "You pay for your own plan through the App Store. Starting a team doesn't cancel it: it keeps renewing until you cancel it in the App Store, and you're back on it if the team ever ends.")
        XCTAssertNil(TeamPlanText.ownPlanNote(casey, ownSubscription: .endsAtPeriod), "One that won't renew needs no warning")
        XCTAssertNil(TeamPlanText.ownPlanNote(casey, ownSubscription: nil))
        let priya = TeamPlanViewer(profile: profile(["team_plan": "team", "team_role": "member"]))
        XCTAssertEqual(TeamPlanText.ownPlanNote(priya, ownSubscription: .renews),
                       "The team covers Premium Pro, so you can cancel your App Store subscription to NewsBlur. NewsBlur can't cancel it for you.")
    }
}
