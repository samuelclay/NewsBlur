import XCTest

@testable import NewsBlur

/// TeamNotificationsTests.swift checks the team dialog's Notifications tab (TeamNotifications.swift,
/// TeamNotificationsView.swift TeamNotifyModel): what each checkup cell and reason says, who sees whose devices, the
/// layout kept on the device, the owner's limits, and test notifications to teammates. The rules are the web's
/// (media/js/newsblur/common/team_notifications.js), whose node tests (node/tests/team_notifications.test.js) say them
/// in words. Payloads have the shapes apps/team/views.py sends (the client contract, section 8).
@MainActor final class Test_TeamNotifications: XCTestCase {
    private var previousLanguage: Any?
    private var defaults: UserDefaults!
    private let suite = "Test_TeamNotifications"

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        UserDefaults().removePersistentDomain(forName: suite)
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        UserDefaults().removePersistentDomain(forName: suite)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: String]
            let lists: [String: [String]]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, lists: [:], done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, lists: [:], done: done))
        }

        func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, lists: lists, done: done))
        }

        func last(_ path: String) -> Sent? { sent.last { $0.path == path } }
    }

    private func date(_ text: String) -> Date { TeamDialogDates.parse(text)! }

    /// The reader in Los Angeles on the afternoon of December 6, 2026 (UTC).
    private var fmt: TeamNotifyFormats {
        TeamNotifyFormats(timeZone: TimeZone(identifier: "America/Los_Angeles")!, now: date("2026-12-06T22:00:00Z"))
    }

    private func ruleJSON(_ id: Int, _ title: String, phone: Bool = true, browser: Bool = false, email: Bool = false) -> [String: Any] {
        ["rule_id": id, "place": ["kind": "folder", "folder_id": id + 30, "folder_path": [title]], "trigger": "every",
         "audience": "everyone", "user_ids": [Int](), "phone": phone, "browser": browser, "email": email, "frequency": "immediately",
         "required": false, "required_by": NSNull(), "required_date": NSNull(), "set_by": ["user_id": 24, "username": "devon"],
         "set_date": "2026-11-28T15:02:11Z", "changed_by": NSNull(), "changed_date": NSNull(), "channel_ids": [Int](),
         "reaches_you": true, "choice": NSNull()]
    }

    private func listingJSON(canSet: Bool, hourly: Int = 20) -> [String: Any] {
        ["code": 1, "rules": [ruleJSON(12, "Courts", phone: true, browser: true), ruleJSON(15, "City Hall", email: true)],
         "limits": ["notify_hourly_limit": ["value": hourly, "default": 20, "least": 5, "most": 40],
                    "notify_fetch_limit": ["value": 3, "default": 3, "least": 1, "most": 6],
                    "channel_hourly_limit": ["value": 60, "default": 60, "least": 10, "most": 120],
                    "channel_fetch_limit": ["value": 10, "default": 10, "least": 1, "most": 20],
                    "source_hourly_limit": ["value": 12, "default": 12, "least": 3, "most": 24]],
         "limits_changed_by": NSNull(), "limits_changed_date": NSNull(), "can_set_limits": canSet]
    }

    private func listing(canSet: Bool = false) -> TeamNotifyListing { TeamNotifyListing(json: listingJSON(canSet: canSet))! }

    private func health(_ state: String, _ reason: String? = nil) -> [String: Any] {
        ["state": state, "reason": reason ?? NSNull(), "as_of": NSNull()]
    }

    private func person(_ userId: Int, _ username: String, channels: [String: Any], cells: [String: Any],
                        devices: [[String: Any]]? = nil) -> TeamNotifyPerson {
        var json: [String: Any] = ["user_id": userId, "username": username, "role": "member", "channels": channels, "cells": cells]
        if let devices { json["devices"] = devices }
        return TeamNotifyPerson(json: json)!
    }

    private func model(_ requests: Requests, viewerId: Int = 23) -> TeamNotifyModel {
        TeamNotifyModel(requests: requests, viewerId: viewerId, defaults: defaults)
    }

    /// A model that has read the tab once, as the owner or as someone else.
    private func loaded(_ requests: Requests, canSet: Bool) -> TeamNotifyModel {
        let model = model(requests)
        model.load(teamId: 1)
        requests.last("/team/notifications")?.done(listingJSON(canSet: canSet))
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
        return model
    }

    // MARK: - The checkup

    func test_aCellTakesItsStateFromTheServer_andATeammatesOwnChoiceIsGreyAndNeverAProblem() {
        let rules = listing().rules
        // TeamNotificationsTests.swift: priya turned Courts off and dropped email from City Hall, its only channel. Her
        // browser is blocked and her email is used up, but she chose not to get them there, so nothing is a problem.
        let priya = person(25, "priya", channels: ["phone": health("ok"), "browser": health("problem", "permission_denied"),
                                                   "email": health("problem", "email_limit_reached")],
                           cells: ["12": ["cell": "turned_off"], "15": ["cell": "reached", "state": NSNull(), "channels": [:], "dropped": ["email"]]])
        // TeamNotificationsTests.swift: jordan's phone works and his browser doesn't, so Courts still reaches him.
        let jordan = person(26, "jordan", channels: ["phone": health("ok"), "browser": health("problem", "no_device"), "email": health("ok")],
                            cells: ["12": ["cell": "reached", "state": "ok", "channels": ["phone": health("ok"),
                                                                                          "browser": health("problem", "no_device")], "dropped": []],
                                    "15": ["cell": "reached", "state": "problem", "channels": ["email": health("problem", "no_email_address")],
                                           "dropped": []]])
        XCTAssertEqual(TeamNotifyRules.cellView(priya.cell(rules[0])).tone, .off)
        XCTAssertEqual(TeamNotifyRules.cellView(priya.cell(rules[0])).word, "Turned off by them")
        XCTAssertEqual(TeamNotifyRules.cellView(priya.cell(rules[1])).tone, .off, "Dropping every channel a rule names is their choice")
        XCTAssertEqual(TeamNotifyRules.cellView(jordan.cell(rules[0])).tone, .good, "One working channel makes the cell work")
        XCTAssertEqual(TeamNotifyRules.cellView(jordan.cell(rules[1])).word, "No address")
        for channel in ["browser", "email"] {
            let cell = TeamNotifyRules.channelCell(priya, channel: channel, rules: rules)
            XCTAssertEqual(cell.tone, .off, "priya's \(channel) is off for every rule that would use it, by her choice")
            XCTAssertEqual(cell.word, "Turned off by them")
        }
        let checkup = TeamNotifyCheckup(json: ["code": 1, "people": [Any]()])!
        let problems = TeamNotifyRules.callout(TeamNotifyCheckup(copying: checkup, people: [priya, jordan]), rules: rules, fmt: fmt)
        XCTAssertEqual(problems.map(\.person.username), ["jordan"], "The callout names only what someone didn't choose")
        XCTAssertEqual(problems.first?.reasons, ["The account has no email address."])
    }

    func test_everyReasonStateAndOutcomeReadsAsASentence_andOneThisDoesntKnowReadsNotWorking() {
        let reasons = ["no_device", "permission_denied", "app_off", "push_unregistered", "push_unavailable", "permission_not_asked",
                       "nothing_delivered_yet", "not_reported_since", "not_seen_90_days", "no_email_address", "email_limit_reached"]
        for reason in reasons {
            for channel in TeamNotifyRules.channels {
                let health = TeamNotifyHealth(state: "problem", reason: reason, asOf: date("2026-12-01T08:00:00Z"))
                XCTAssertNotEqual(TeamNotifyRules.reasonSentence(channel, health, fmt: fmt), "Not working.", "\(reason) on \(channel)")
                XCTAssertNotEqual(TeamNotifyRules.shortReason(channel, health), "Not working", "\(reason) on \(channel)")
            }
        }
        let unknown = TeamNotifyHealth(state: "a_newer_state", reason: "a_newer_reason", asOf: nil)
        XCTAssertEqual(TeamNotifyRules.reasonSentence("phone", unknown, fmt: fmt), "Not working.")
        XCTAssertEqual(TeamNotifyRules.tone(unknown.state), .bad)
        XCTAssertEqual(TeamNotifyRules.platformName("a_newer_platform"), "Device")
        let cell = TeamNotifyCell(json: ["cell": "a_newer_cell"])
        XCTAssertEqual(TeamNotifyRules.cellSentence(cell, username: "noor", place: "Courts"), "There is nothing to show for noor and Courts.")
        let outcomes = ["accepted", "pending", "sending", "refused:unregistered", "refused:500", "skipped:no_push", "skipped:push_unavailable",
                        "skipped:web_push_unavailable", "skipped:no_address", "skipped:limit"]
        let now = date("2026-12-06T15:00:30Z")
        for outcome in outcomes {
            let line = TeamNotifyTestLine(outcome: outcome, sentDate: date("2026-12-06T15:00:01Z"))
            for channel in TeamNotifyRules.channels {
                let words = TeamNotifyRules.testLine(channel, line, started: true, created: date("2026-12-06T15:00:00Z"), now: now, fmt: fmt).words
                XCTAssertNotEqual(words, "Not working.", "\(outcome) on \(channel)")
            }
        }
        XCTAssertEqual(TeamNotifyRules.testLine("phone", TeamNotifyTestLine(outcome: "a_newer_outcome"), started: true,
                                                created: nil, now: now, fmt: fmt).words, "Not working.")
    }

    func test_devicesShowOnlyWhereTheServerSentThem_aMemberOnlyTheirOwn() {
        let device: [String: Any] = ["platform": "ios", "name": "iPhone 17", "state": "warning", "reason": "permission_not_asked",
                                     "reported_date": "2026-12-05T09:58:00Z", "reached_date": NSNull()]
        // TeamNotificationsTests.swift: the server gives a member devices on their own row alone, and none on noor's.
        let own = person(25, "priya", channels: [:], cells: [:], devices: [device])
        let other = person(27, "noor", channels: [:], cells: [:])
        let noneReported = person(26, "jordan", channels: [:], cells: [:], devices: [])
        XCTAssertNil(TeamNotifyRules.devices(other, channel: nil), "No devices key means no devices list at all")
        XCTAssertNil(TeamNotifyRules.devices(other, channel: "phone"))
        XCTAssertEqual(TeamNotifyRules.devices(own, channel: nil)?.map(\.name), ["iPhone 17"])
        XCTAssertEqual(TeamNotifyRules.devices(own, channel: "browser")?.count, 0)
        XCTAssertNil(TeamNotifyRules.devices(own, channel: "email"))
        XCTAssertEqual(TeamNotifyRules.devices(noneReported, channel: nil)?.count, 0, "The owner sees that nothing reported in")
        let view = TeamNotifyRules.deviceView(own.devices![0], fmt: fmt)
        XCTAssertEqual(view.reason, "The NewsBlur app hasn't asked for permission to send notifications yet.")
        XCTAssertEqual(view.dates, ["Last checked in on December 5.", "Nothing has reached it yet."])
    }

    func test_theCheckupOpensByFolderUntilByChannelIsChosen_andOpensThatWayAgainOnThisDevice() {
        let requests = Requests()
        let first = model(requests)
        XCTAssertEqual(first.layout, .folders)
        first.setLayout(.channels)
        XCTAssertEqual(model(requests).layout, .channels, "The next dialog opens by channel")
        XCTAssertTrue(requests.sent.isEmpty, "The layout is the device's own, not sent anywhere")
    }

    // MARK: - Limits

    func test_onlyTheThreeLimitsThatActNowAreDrawn_neverTheChannelLimits() {
        XCTAssertEqual(TeamNotifyRules.limitRows(listing()).map(\.name), ["notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit"])
        XCTAssertEqual(TeamNotifyRules.limitHint(TeamNotifyRules.limitRows(listing())[2]),
                       "The rest of that hour come in a summary for each site. From 3 to 24. NewsBlur's default is 12.")
        let line = TeamNotifyRules.limitsLine(listing(), rows: TeamNotifyRules.limitRows(listing()), owner: "maya", fmt: fmt)
        XCTAssertEqual(line.text, "These are NewsBlur's defaults. Only maya, the owner, can change them.")
    }

    func test_anOutOfRangeLimitIsRefusedUnderItsFieldAndPutBack_oneInRangeSaves_andOnlyTheOwnerSends() throws {
        let requests = Requests()
        let owner = loaded(requests, canSet: true)
        owner.drafts["notify_hourly_limit"] = "99"
        owner.saveLimit("notify_hourly_limit")
        let refused = try XCTUnwrap(requests.last("/team/notifications/limits"))
        XCTAssertEqual(refused.parameters, ["team_id": "1", "notify_hourly_limit": "99"])
        refused.done(["code": -1, "reason": "invalid_limit", "limit": "notify_hourly_limit", "least": 5, "most": 40,
                      "message": "Choose a number from 5 to 40."])
        XCTAssertEqual(owner.limitErrors["notify_hourly_limit"], "Choose a number from 5 to 40.")
        XCTAssertNil(owner.drafts["notify_hourly_limit"], "The field shows the saved value again")
        XCTAssertEqual(owner.listing?.limits["notify_hourly_limit"]?.value, 20)

        owner.drafts["notify_hourly_limit"] = "30"
        owner.saveLimit("notify_hourly_limit")
        requests.last("/team/notifications/limits")?.done(listingJSON(canSet: true, hourly: 30))
        XCTAssertEqual(owner.listing?.limits["notify_hourly_limit"]?.value, 30)
        XCTAssertNil(owner.limitErrors["notify_hourly_limit"])

        let others = Requests()
        let manager = loaded(others, canSet: false)
        manager.drafts["notify_hourly_limit"] = "30"
        manager.saveLimit("notify_hourly_limit")
        manager.resetLimits()
        XCTAssertNil(others.last("/team/notifications/limits"), "Only the owner sets the limits")
    }

    func test_aReadOfTheTabSentBeforeALimitChangeNeverDrawsTheLimitsFromBeforeIt() {
        let requests = Requests()
        let owner = loaded(requests, canSet: true)
        owner.load(teamId: 1)
        let listingRead = requests.last("/team/notifications")
        let checkupRead = requests.last("/team/notifications/checkup")
        owner.drafts["notify_hourly_limit"] = "30"
        owner.saveLimit("notify_hourly_limit")
        requests.last("/team/notifications/limits")?.done(listingJSON(canSet: true, hourly: 30))
        listingRead?.done(listingJSON(canSet: true, hourly: 20))
        checkupRead?.done(["code": 1, "people": [Any]()])
        XCTAssertEqual(owner.listing?.limits["notify_hourly_limit"]?.value, 30)
    }

    // MARK: - Test notifications

    func test_notReceivedOnlyOnceAPushWentTwoMinutesUnanswered_andNeverForAnEmail() {
        let created = date("2026-12-06T15:00:00Z")
        let phone = TeamNotifyTestLine(outcome: "accepted", sentDate: date("2026-12-06T15:01:00Z"))
        let at = { (time: String) in TeamNotifyRules.testLine("phone", phone, started: true, created: created, now: self.date(time), fmt: self.fmt) }
        XCTAssertEqual(at("2026-12-06T15:02:30Z").words, "Sent. Waiting for the phone to confirm it.",
                       "90 seconds after it was sent, though 150 after the test was made")
        XCTAssertFalse(at("2026-12-06T15:02:30Z").settled)
        XCTAssertEqual(at("2026-12-06T15:03:00Z").words, "Not received.")
        let email = TeamNotifyTestLine(outcome: "accepted", sentDate: date("2026-12-06T15:00:02Z"))
        XCTAssertEqual(TeamNotifyRules.testLine("email", email, started: true, created: created, now: date("2026-12-06T16:00:00Z"), fmt: fmt).words,
                       "Email sent.")
        XCTAssertEqual(TeamNotifyRules.testLine("browser", TeamNotifyTestLine(outcome: "pending"), started: true, created: created,
                                                now: date("2026-12-06T15:02:01Z"), fmt: fmt).words, "Not received.")
    }

    private func testJSON(phone: [String: Any]) -> [String: Any] {
        ["code": 1, "test": ["test_id": 41, "sender": ["user_id": 23, "username": "maya"], "everyone": false,
                             "created_date": "2026-12-06T15:00:00Z",
                             "recipients": [["user_id": 23, "username": "maya", "started": true,
                                             "channels": ["phone": phone,
                                                          "browser": ["outcome": NSNull(), "sent_date": NSNull(), "acked_date": NSNull(), "shown": NSNull()],
                                                          "email": ["outcome": "accepted", "sent_date": "2026-12-06T15:00:02Z", "acked_date": NSNull(),
                                                                    "shown": NSNull()]]]]]]
    }

    func test_aSentTestsResultsAreReadEvery5SecondsWhileTheyCanChange_andNoMoreOnceSettled() throws {
        let requests = Requests()
        let model = loaded(requests, canSet: true)
        var now = date("2026-12-06T15:00:00Z")
        model.clock = { now }
        var scheduled: [(delay: TimeInterval, work: @MainActor () -> Void)] = []
        model.schedule = { delay, work in scheduled.append((delay, work)) }
        func reads() -> [Requests.Sent] { requests.sent.filter { $0.method == "GET" && $0.path == "/team/notifications/test" } }
        func run() { scheduled.removeFirst().work() }

        model.openTest()
        model.sendTest()
        let post = try XCTUnwrap(requests.last("/team/notifications/test"))
        XCTAssertEqual(post.lists["user_ids"], ["23"], "Me sends the test to the reader alone")
        post.done(["code": 1, "test_id": 41, "everyone": false, "sent": [["user_id": 23, "username": "maya"]], "skipped": []])
        XCTAssertEqual(reads().last?.parameters, ["team_id": "1", "test_id": "41"])
        let waiting: [String: Any] = ["outcome": "accepted", "sent_date": "2026-12-06T15:00:10Z", "acked_date": NSNull(), "shown": NSNull()]
        reads().last?.done(testJSON(phone: waiting))
        XCTAssertEqual(scheduled.map(\.delay), [5], "The phone may still confirm it")

        now = date("2026-12-06T15:00:05Z")
        run()
        XCTAssertEqual(reads().count, 2)
        reads().last?.done(testJSON(phone: waiting))
        XCTAssertEqual(scheduled.map(\.delay), [5])

        // TeamNotificationsTests.swift: two minutes after the test went out it is no longer read; the sheet is drawn
        // again when the phone's own two minutes end, 5 seconds later.
        now = date("2026-12-06T15:02:05Z")
        run()
        reads().last?.done(testJSON(phone: waiting))
        XCTAssertEqual(reads().count, 3)
        XCTAssertEqual(scheduled.count, 1)
        XCTAssertEqual(scheduled[0].delay, 5.05, accuracy: 0.01)
        now = date("2026-12-06T15:02:11Z")
        run()
        XCTAssertEqual(reads().count, 3)
        XCTAssertTrue(scheduled.isEmpty, "Every line has settled")
        XCTAssertEqual(TeamNotifyRules.testSummary(model.test?.result, now: model.testNow(), viewerId: 23, fmt: fmt),
                       "Not confirmed on any of your phones or browsers.")
    }

    func test_aRefusedTestStaysOnTheSheetSayingWhyAndWhenToTryAgain_inTheReadersTime() throws {
        let requests = Requests()
        let model = loaded(requests, canSet: false)
        model.openTest(userId: 25)
        XCTAssertEqual(model.test?.to, .choose)
        model.sendTest()
        let post = try XCTUnwrap(requests.last("/team/notifications/test"))
        XCTAssertEqual(post.lists["user_ids"], ["25"])
        post.done(["code": -1, "reason": "test_too_soon", "message": "You sent a test notification less than 5 minutes ago.",
                   "retry_date": "2026-12-06T15:05:00Z"])
        let refusal = try XCTUnwrap(model.test?.refusal)
        XCTAssertEqual(model.test?.results, false)
        let retry = date("2026-12-06T15:05:00Z")
        let reader = TeamNotifyFormats(timeZone: TimeZone(identifier: "America/Los_Angeles")!, now: date("2026-12-06T15:01:00Z"))
        XCTAssertTrue(reader.time(retry).hasPrefix("7:05"), "15:05 UTC is 7:05 in the morning in Los Angeles")
        XCTAssertEqual(TeamNotifyRules.refusalSentences(refusal, fmt: reader),
                       "You sent a test notification less than 5 minutes ago. Try again at \(reader.time(retry)).")
    }

    // MARK: - Words

    func test_aCountOfOneReadsSingular() {
        XCTAssertEqual(TeamNotifyRules.calloutTitle(1), "1 teammate won't get some team notifications")
        XCTAssertEqual(TeamNotifyRules.calloutTitle(3), "3 teammates won't get some team notifications")
    }

    func test_aDateIsReadAsUTCAndSaidInTheReadersOwnZone() {
        // TeamNotificationsTests.swift: 15:02 UTC on November 28 is already November 29 on Kiritimati.
        let rule = listing().rules[0]
        let kiritimati = TeamNotifyFormats(timeZone: TimeZone(identifier: "Pacific/Kiritimati")!, now: date("2026-12-06T22:00:00Z"))
        XCTAssertEqual(TeamNotifyRules.provenance(rule, fmt: kiritimati).map(\.text), ["Set by devon on November 29."])
        XCTAssertEqual(TeamNotifyRules.provenance(rule, fmt: fmt).map(\.text), ["Set by devon on November 28."])
    }
}

private extension TeamNotifyCheckup {
    /// The checkup with the people a test makes.
    init(copying checkup: TeamNotifyCheckup, people: [TeamNotifyPerson]) {
        self = checkup
        self.people = people
    }
}
