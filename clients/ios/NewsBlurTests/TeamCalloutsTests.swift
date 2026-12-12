import SwiftUI
import UIKit
import XCTest

@testable import NewsBlur

/// TeamCalloutsTests.swift checks the callouts that lead an account on no team to the premium screen's "For teams" row
/// (TeamCallouts.swift): who sees them, the line under the Premium Pro card (PremiumView.swift), and the premium screen
/// opening with that row in view. The folder menus' item is checked with the menus (RowActionMenuTests.swift). The ways
/// it can go wrong: an owner, a manager or a member sees a callout; an account whose feed list hasn't said yet, or whose
/// server has no team plans, sees one; the profile says no team while the feed list names one, so a callout shows beside
/// Move to team; the line shows where the rule says no; the screen opens without the row in view.
@MainActor final class Test_TeamCallouts: XCTestCase {
    private let plans = "https://localhost:8586/?next=premium&plan=teams"

    private func viewer(_ fields: [String: Any]) -> TeamPlanViewer {
        TeamPlanViewer(profile: fields)
    }

    /// Rule: the callouts are for an account the last feed list described as on no team, by its profile's team plan
    /// and by its team keys alike, from a server with team plans; the owner of a team whose plan ended is on no team
    /// plan and sees them. Before a feed list has said, nothing shows.
    func test_onlyAnAccountTheFeedListSaysIsOnNoTeamSeesTheCallouts() {
        XCTAssertTrue(TeamCallouts.shown(viewer: viewer(["team_plans_url": plans]), teamInFeedList: false))
        XCTAssertTrue(TeamCallouts.shown(viewer: viewer(["team_plans_url": plans, "team_owned_inactive_plan": "team"]),
                                         teamInFeedList: false), "The owner of an ended team brings it back from the row")
        for plan in TeamPlans.all {
            for role in ["owner", "manager", "member"] {
                let teammate = viewer(["team_plans_url": plans, "team_plan": plan, "team_role": role])
                XCTAssertFalse(TeamCallouts.shown(viewer: teammate, teamInFeedList: false), "\(plan) \(role)")
            }
        }
        XCTAssertFalse(TeamCallouts.shown(viewer: TeamPlanViewer(profile: nil), teamInFeedList: false),
                       "Nothing before a feed list says")
        XCTAssertFalse(TeamCallouts.shown(viewer: viewer([:]), teamInFeedList: false), "A server without team plans")
        XCTAssertFalse(TeamCallouts.shown(viewer: viewer(["team_plans_url": plans]), teamInFeedList: true),
                       "A feed list that names a team")
    }

    /// Rule: the premium screen draws "Reading with coworkers? See Premium Team" under the Premium Pro card, as a
    /// button, only for an account the rule allows.
    func test_theLineUnderThePremiumProCardShowsOnlyForAnAccountOnNoTeam() throws {
        let line = "Reading with coworkers? See Premium Team"
        let cases: [(String, [String: Any]?, Bool, Bool)] = [
            ("on no team", ["team_plans_url": plans], false, true),
            ("an owner", ["team_plans_url": plans, "team_plan": "team", "team_role": "owner"], false, false),
            ("a member", ["team_plans_url": plans, "team_plan": "team_enterprise", "team_role": "member"], false, false),
            ("no feed list yet", nil, false, false),
            ("a feed list naming a team", ["team_plans_url": plans], true, false),
        ]
        for (label, profile, teamInFeedList, shows) in cases {
            let model = PremiumViewModel()
            model.teamViewer = TeamPlanViewer(profile: profile)
            model.teamInFeedList = teamInFeedList
            let drawn = try TeamDrawn.elements(PremiumView(viewModel: model, onDismiss: {}, onRestore: {}))
            XCTAssertEqual(drawn.filter { $0.isButton && $0.label == line }.count, shows ? 1 : 0, label)
        }
    }

    /// Rule: opened for a team callout, the premium screen brings its "For teams" row into view, which sits below the
    /// Premium Pro card: it scrolls further than opening at that card does.
    func test_openingForATeamCalloutBringsTheForTeamsRowIntoView() throws {
        let pro = try settledOffset(scrollToPro: true, scrollToTeams: false)
        let teams = try settledOffset(scrollToPro: false, scrollToTeams: true)
        XCTAssertGreaterThan(pro, 0, "Opening at the Premium Pro card scrolls to it")
        XCTAssertGreaterThan(teams, pro + 100, "Opening for the team plans scrolls past the Premium Pro card to them")
    }

    /// The premium screen in a phone sized window, and where it rests once it has scrolled where it opens.
    private func settledOffset(scrollToPro: Bool, scrollToTeams: Bool) throws -> CGFloat {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let model = PremiumViewModel()
        model.teamViewer = viewer(["team_plans_url": plans])
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 390, height: 844)
        window.rootViewController = UIHostingController(rootView: PremiumView(
            viewModel: model, onDismiss: {}, onRestore: {}, scrollToPro: scrollToPro, scrollToTeams: scrollToTeams))
        window.makeKeyAndVisible()
        defer {
            window.rootViewController = nil
            window.isHidden = true
            previousWindow?.makeKeyAndVisible()
        }
        // TeamCalloutsTests.swift waits for the scroll itself: moved, then still for a few frames, with
        // SimulatorTestTiming's bound only as a safety net.
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        var last: CGFloat = 0
        var stillSince: Date?
        while Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            guard let offset = Self.scrollView(in: window)?.contentOffset.y else { continue }
            if offset > 0, abs(offset - last) < 0.5 {
                if let since = stillSince, Date().timeIntervalSince(since) > 0.4 { return offset }
                stillSince = stillSince ?? Date()
            } else {
                stillSince = nil
            }
            last = offset
        }
        XCTFail("The premium screen came to rest after scrolling where it opens; it rests at \(last)")
        return last
    }

    private static func scrollView(in view: UIView) -> UIScrollView? {
        if let scroll = view as? UIScrollView, scroll.contentSize.height > scroll.bounds.height { return scroll }
        for subview in view.subviews {
            if let found = scrollView(in: subview) { return found }
        }
        return nil
    }
}
