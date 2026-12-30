import UIKit
import XCTest

@testable import NewsBlur

/// NotificationFrequencyTests.swift checks How often in a site's notification row (NotificationFeedCell.m with
/// NotificationFrequency.swift), through the cell's own controls and the app's own save (NewsBlurAppDelegate.m
/// updateNotifications), with the request caught before it leaves. The ways it can go wrong: the row shows Immediately
/// for a site the feed list says comes every 6 hours; it shows while no channel is on; choosing a frequency sends the
/// channels or filter other than they are, which would turn channels off; a channel change sends a frequency the reader
/// did not choose, which would overwrite one chosen on another device; choosing the frequency already shown sends
/// anything; choosing Unread or Focus alone sends nothing while a channel is on, or sends a setting with no channel on.
@MainActor final class Test_NotificationFrequency: XCTestCase {
    private var app: FrequencyApp!
    private var cell: UITableViewCell!

    override func setUp() {
        super.setUp()
        app = FrequencyApp()
        app.dictFeeds = NSMutableDictionary(dictionary: [
            "42": ["id": 42, "feed_title": "Harbor Dispatch", "notification_types": ["email", "ios"],
                   "notification_filter": "focus", "notification_frequency": "hour_6"],
            "43": ["id": 43, "feed_title": "Quiet Site"],
        ])
        cell = makeCell(feedId: "42")
    }

    private func makeCell(feedId: String) -> UITableViewCell {
        let cellClass = NSClassFromString("NotificationFeedCell") as! UITableViewCell.Type
        let cell = cellClass.init(style: .value1, reuseIdentifier: nil)
        cell.setValue(app, forKey: "appDelegate")
        cell.setValue(feedId, forKey: "feedId")
        cell.frame = CGRect(x: 0, y: 0, width: 390, height: 200)
        cell.layoutIfNeeded()
        return cell
    }

    private func control(_ cell: UITableViewCell) throws -> NotificationFrequencyControl {
        try XCTUnwrap(cell.value(forKey: "frequencyControl") as? NotificationFrequencyControl)
    }

    private func tap(_ buttonKey: String) throws {
        let button = try XCTUnwrap(cell.value(forKey: buttonKey) as? UIButton)
        button.sendActions(for: .touchUpInside)
        cell.layoutIfNeeded()
    }

    private func feed(_ id: String) -> [String: Any] {
        app.dictFeeds[id] as? [String: Any] ?? [:]
    }

    /// Rule: How often shows the frequency the feed list gave the site, Immediately when it gave none, and only while
    /// one of the site's channels is on; the row makes room for it then.
    func test_howOftenShowsTheSitesFrequencyOnlyWhileAChannelIsOn() throws {
        let shown = try control(cell)
        XCTAssertFalse(shown.isHidden)
        XCTAssertEqual(shown.frequency, "hour_6")
        XCTAssertGreaterThan(NotificationFrequencyControl.rowHeight(feed: feed("42"), width: 390), 118)

        var noneStored = feed("42")
        noneStored["notification_frequency"] = nil
        app.dictFeeds["42"] = noneStored
        cell.setNeedsLayout()
        cell.layoutIfNeeded()
        XCTAssertEqual(shown.frequency, "immediately")

        let quiet = try control(makeCell(feedId: "43"))
        XCTAssertTrue(quiet.isHidden, "No channel on, no How often")
        XCTAssertEqual(NotificationFrequencyControl.rowHeight(feed: feed("43"), width: 390), 118)
    }

    /// Rule: choosing a frequency saves it with the site's channels and filter as they are, and choosing the one
    /// already shown sends nothing.
    func test_choosingAFrequencySendsItWithTheChannelsAndFilterAsTheyAre() throws {
        let frequency = try control(cell)
        frequency.choose("hour_6")
        XCTAssertTrue(app.posts.isEmpty, "The frequency already shown is not sent")

        frequency.choose("hour_24")
        let sent = try XCTUnwrap(app.posts.last)
        XCTAssertTrue(sent.url.hasSuffix("/notifications/feed/"))
        XCTAssertEqual(sent.parameters["feed_id"] as? String, "42")
        XCTAssertEqual(sent.parameters["notification_types"] as? [String], ["email", "ios"])
        XCTAssertEqual(sent.parameters["notification_filter"] as? String, "focus")
        XCTAssertEqual(sent.parameters["notification_frequency"] as? String, "hour_24")
        XCTAssertEqual(feed("42")["notification_frequency"] as? String, "hour_24", "The site reads back what was chosen")
        XCTAssertEqual(app.posts.count, 1)
    }

    /// Rule: turning a channel on or off sends no frequency, so the server keeps the one it holds. With every channel
    /// off the server deletes the setting, so How often goes, and a channel turned on again starts at Immediately.
    func test_aChannelChangeNeverSendsAFrequency() throws {
        try tap("iOSNotificationTypeButton")
        var sent = try XCTUnwrap(app.posts.last)
        XCTAssertEqual(sent.parameters["notification_types"] as? [String], ["email"])
        XCTAssertNil(sent.parameters["notification_frequency"], "A channel change leaves the frequency to the server")
        XCTAssertFalse(try control(cell).isHidden)

        try tap("emailNotificationTypeButton")
        sent = try XCTUnwrap(app.posts.last)
        XCTAssertEqual(sent.parameters["notification_types"] as? [String], [])
        XCTAssertNil(sent.parameters["notification_frequency"])
        XCTAssertTrue(try control(cell).isHidden, "No channel on, no How often")

        try tap("iOSNotificationTypeButton")
        sent = try XCTUnwrap(app.posts.last)
        XCTAssertNil(sent.parameters["notification_frequency"])
        XCTAssertEqual(try control(cell).frequency, "immediately", "The server deleted the setting with its frequency")
        XCTAssertEqual(app.posts.count, 3)
    }

    /// Rule: Unread or Focus saves at once while one of the row's channels is on, with own=1 and the channels as the
    /// row shows them (on a team site the person's own setting, never what the rules send), and no frequency. With no
    /// channel on there is no setting to save, so nothing is sent.
    func test_unreadOrFocusSavesAtOnceWhileAChannelIsOn() throws {
        func choose(_ index: Int, on row: UITableViewCell) throws {
            let filter = try XCTUnwrap(row.value(forKey: "filterControl") as? UISegmentedControl)
            filter.selectedSegmentIndex = index
            filter.sendActions(for: .valueChanged)
        }
        try choose(0, on: cell)
        var sent = try XCTUnwrap(app.posts.last)
        XCTAssertEqual(sent.parameters["notification_filter"] as? String, "unread")
        XCTAssertEqual(sent.parameters["notification_types"] as? [String], ["email", "ios"])
        XCTAssertEqual(sent.parameters["own"] as? String, "1")
        XCTAssertNil(sent.parameters["notification_frequency"], "A filter change leaves the frequency to the server")

        app.dictFeeds["987654321"] = ["id": 987654321, "feed_title": "Team Site", "notification_types": ["ios", "web"],
                                      "notification_filter": "focus", "team_notifications": [[String: Any]](),
                                      "notification_own": ["notification_types": ["android"], "notification_filter": "unread"]]
        try choose(1, on: makeCell(feedId: "987654321"))
        sent = try XCTUnwrap(app.posts.last)
        XCTAssertEqual(sent.parameters["feed_id"] as? String, "987654321")
        XCTAssertEqual(sent.parameters["notification_filter"] as? String, "focus")
        XCTAssertEqual(sent.parameters["notification_types"] as? [String], ["android"], "The own setting, not what the rules send")
        XCTAssertEqual(sent.parameters["own"] as? String, "1")
        XCTAssertEqual(app.posts.count, 2)

        try choose(1, on: makeCell(feedId: "43"))
        XCTAssertEqual(app.posts.count, 2, "No channel on, nothing to save")
    }

    /// Rule: personal site notification menus offer only the five personal frequencies (no `.min15`), while
    /// `NotificationFrequency.allCases` keeps `.min15` available for team rules (`TeamRuleEditorView.swift`).
    func test_personalFrequencyMenuExcludesMin15WhileTeamAllCasesKeepsIt() throws {
        XCTAssertFalse(NotificationFrequency.personalCases.contains(.min15))
        XCTAssertTrue(NotificationFrequency.allCases.contains(.min15))

        let frequency = try control(cell)
        let menuButton = try XCTUnwrap(frequency.subviews.compactMap { $0 as? UIButton }.first)
        let titles = (menuButton.menu?.children ?? []).map(\.title)
        XCTAssertEqual(titles, NotificationFrequency.personalCases.map(\.title))
        XCTAssertFalse(titles.contains(NotificationFrequency.min15.title))

        frequency.choose(NotificationFrequency.min15.rawValue)
        XCTAssertEqual(frequency.frequency, "hour_6")
        XCTAssertTrue(app.posts.isEmpty, "Personal site control must ignore team-only min_15")
    }
}

/// The app with its save requests caught before they leave.
@MainActor private final class FrequencyApp: NewsBlurAppDelegate {
    struct Post {
        let url: String
        let parameters: [String: Any]
    }

    var posts: [Post] = []

    override func post(_ urlString: String!, parameters: Any!, success: ((URLSessionDataTask, Any?) -> Void)!,
                       failure: ((URLSessionDataTask?, Error) -> Void)!) {
        posts.append(Post(url: urlString ?? "", parameters: parameters as? [String: Any] ?? [:]))
    }
}
