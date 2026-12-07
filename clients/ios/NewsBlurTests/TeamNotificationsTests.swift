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

    /// The two channel limits act now that teams have channels (contract section 10, "The team's channel limits"): the
    /// owner sets them beside the three, "Back to NewsBlur's defaults" puts all five back, and everyone else reads them.
    func test_theFiveLimitsAreDrawn_theOwnerSavesAChannelLimit_andBackToDefaultsSendsAllFive() throws {
        XCTAssertEqual(TeamNotifyRules.limitRows(listing()).map(\.name),
                       ["notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit", "channel_hourly_limit", "channel_fetch_limit"])
        XCTAssertEqual(TeamNotifyRules.limitHint(TeamNotifyRules.limitRows(listing())[2]),
                       "The rest of that hour come in a summary for each site. From 3 to 24. NewsBlur's default is 12.")
        XCTAssertEqual(TeamNotifyRules.limitTitle("channel_fetch_limit"), "Posts to each channel each time a site is checked")
        XCTAssertEqual(TeamNotifyRules.limitHint(TeamNotifyRules.limitRows(listing())[4]),
                       "The rest come in the channel's summary when the hour ends. From 1 to 20. NewsBlur's default is 10.")
        let line = TeamNotifyRules.limitsLine(listing(), rows: TeamNotifyRules.limitRows(listing()), owner: "maya", fmt: fmt)
        XCTAssertEqual(line.text, "These are NewsBlur's defaults. Only maya, the owner, can change them.")

        let requests = Requests()
        let owner = loaded(requests, canSet: true)
        owner.drafts["channel_fetch_limit"] = "99"
        owner.saveLimit("channel_fetch_limit")
        let refused = try XCTUnwrap(requests.last("/team/notifications/limits"), "The owner saves a channel limit")
        XCTAssertEqual(refused.parameters, ["team_id": "1", "channel_fetch_limit": "99"])
        refused.done(["code": -1, "reason": "invalid_limit", "limit": "channel_fetch_limit", "least": 1, "most": 20,
                      "message": "Choose a number from 1 to 20."])
        XCTAssertEqual(owner.limitErrors["channel_fetch_limit"], "Choose a number from 1 to 20.")
        XCTAssertNil(owner.drafts["channel_fetch_limit"], "The field shows the saved value again")
        owner.resetLimits()
        XCTAssertEqual(requests.last("/team/notifications/limits")?.parameters,
                       ["team_id": "1", "notify_hourly_limit": "", "notify_fetch_limit": "", "source_hourly_limit": "",
                        "channel_hourly_limit": "", "channel_fetch_limit": ""])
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

    // MARK: - Channels (TeamChannels.swift, contract section 10)

    private func channelJSON(_ id: Int, kind: String = "webhook", name: String = "Newsroom wall", status: String = "active",
                             reason: String? = nil, lastPost: [String: Any]? = nil, failures: Int = 0,
                             by: [String: Any]? = ["user_id": 25, "username": "priya"], rules: [[String: Any]] = []) -> [String: Any] {
        ["channel_id": id, "kind": kind, "name": name, "address_hint": "hooks.example.com …9wPa", "status": status,
         "paused_reason": reason ?? NSNull(), "paused_date": status == "paused" ? "2026-12-06T18:02:11Z" : NSNull(),
         "failures": failures, "failing_since": failures > 0 ? "2026-12-04T17:00:00Z" : NSNull(),
         "last_post": lastPost ?? NSNull(), "last_accepted_date": "2026-12-06T21:10:40Z",
         "connected_by": by ?? NSNull(), "connected_date": "2026-11-28T18:00:00Z", "changed_by": NSNull(), "changed_date": NSNull(),
         "rules": rules, "workspace_id": kind == "slack" ? 4 : NSNull(), "is_private": kind == "slack" ? false : NSNull()]
    }

    private func channelList(_ channels: [[String: Any]], workspaces: [[String: Any]] = []) -> TeamChannelList {
        TeamChannelList(json: ["code": 1, "channels": channels, "channels_limit": 20, "can_change": true, "slack_available": true,
                               "workspaces": workspaces])!
    }

    private func post(_ outcome: String, event: String = "story") -> [String: Any] {
        ["event": event, "outcome": outcome, "date": "2026-12-06T21:00:00Z"]
    }

    /// The list is read with the tab but never holds it up, and a server with no channel key, a 404 or no answer
    /// leaves it nil, so the tab draws no Channels group and no error of its own for it.
    func test_theChannelsAreReadWithTheTab_andNoGroupIsDrawnWhenTheServerHasNoneToGive() throws {
        let requests = Requests()
        let model = model(requests)
        model.load(teamId: 1)
        let read = try XCTUnwrap(requests.last("/team/channels"))
        XCTAssertEqual(read.parameters, ["team_id": "1"])
        requests.last("/team/notifications")?.done(listingJSON(canSet: false))
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
        XCTAssertNotNil(model.listing, "The tab draws without waiting for its channels")
        read.done(["code": -1, "reason": "channels_unavailable", "message": "Team channels aren't available right now."])
        XCTAssertNil(model.channels)
        XCTAssertNil(model.error)

        for answer in [nil, ["code": -1, "reason": "not_found", "message": "That team wasn't found."]] as [Any?] {
            model.load(teamId: 1)
            requests.last("/team/notifications")?.done(listingJSON(canSet: false))
            requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
            requests.last("/team/channels")?.done(answer)
            XCTAssertNil(model.channels, "No group for \(String(describing: answer))")
        }
        model.load(teamId: 1)
        requests.last("/team/channels")?.done(["code": 1, "channels": [channelJSON(31)], "channels_limit": 20, "can_change": true,
                                               "slack_available": false, "workspaces": [Any]()])
        XCTAssertEqual(model.channels?.channels.map(\.name), ["Newsroom wall"])
    }

    /// Each state in the web's words and colour (team_channels.js channel_state), every outcome and reason of the
    /// contract as a sentence, and an outcome or reason this app doesn't know as a plain one, never its word. No
    /// sentence carries the address hint.
    func test_aChannelsStateReadsTheServersWords_andAnOutcomeOrReasonThisAppDoesntKnowNeverShowsItsWord() {
        func state(_ json: [String: Any]) -> TeamChannelState {
            TeamChannelRules.state(TeamChannel(json: json)!, workspace: nil, fmt: fmt)
        }
        XCTAssertEqual(state(channelJSON(31, lastPost: post("accepted"))),
                       TeamChannelState(tone: .good, lines: ["Working. Last post went through today at \(fmt.time(date("2026-12-06T21:10:40Z")))."]))
        XCTAssertEqual(state(channelJSON(31, lastPost: post("http_404"), failures: 2)),
                       TeamChannelState(tone: .wait, lines: ["Failing since December 4. NewsBlur keeps trying.",
                                                             "The last story post didn't go through.", "The address refused it with status 404."]))
        XCTAssertEqual(state(channelJSON(31, status: "paused", reason: "gone", lastPost: post("gone"))),
                       TeamChannelState(tone: .bad, lines: ["Paused today at \(fmt.time(date("2026-12-06T18:02:11Z"))).",
                                                            "Its address answered that it is gone. Give it a new address with Reconnect."]))
        XCTAssertEqual(state(channelJSON(31)), TeamChannelState(tone: .none, lines: ["Nothing posted yet."]))
        XCTAssertEqual(state(channelJSON(32, kind: "slack", name: "#legal-desk", status: "paused", reason: "not_in_channel")).lines.last,
                       "NewsBlur was removed from the private channel #legal-desk. Invite @NewsBlur back in Slack, then press Try again.")
        XCTAssertEqual(state(channelJSON(31, status: "paused", reason: "a_reason_from_a_newer_server")).lines.last,
                       "Press Try again to post here again.")
        XCTAssertEqual(state(channelJSON(31, lastPost: post("an_outcome_from_a_newer_server"), failures: 1)).lines.last,
                       "It didn't go through.")

        let outcomes = ["accepted", "gone", "unreachable", "redirect", "http_500", "error", "too_large", "unreadable", "rejected",
                        "rate_limited", "slack_error", "not_in_channel", "missing", "archived", "restricted", "missing_scope", "revoked",
                        "an_outcome_from_a_newer_server", "http_99x"]
        for kind in ["webhook", "slack"] {
            let channel = TeamChannel(json: channelJSON(32, kind: kind, name: "#courts-alerts"))!
            for outcome in outcomes {
                let sentence = TeamChannelRules.outcomeSentence(outcome, channel: channel, workspace: nil)
                XCTAssertFalse(sentence.contains("_") || sentence.isEmpty, "\(kind) \(outcome): \(sentence)")
                XCTAssertTrue(sentence.hasSuffix("."), "\(kind) \(outcome): \(sentence)")
            }
            for reason in ["gone", "failing", "not_in_channel", "missing", "archived", "restricted", "missing_scope", "revoked", "new_reason"] {
                let sentence = TeamChannelRules.pausedSentence(reason, channel: channel, workspace: nil)
                XCTAssertFalse(sentence.contains("_"), "\(kind) \(reason): \(sentence)")
            }
        }
        let shown = TeamChannelRules.state(TeamChannel(json: channelJSON(31, lastPost: post("http_404"), failures: 2))!, workspace: nil, fmt: fmt)
        XCTAssertFalse(shown.lines.joined().contains("hooks.example.com"), "The address is never shown")
    }

    /// Who added a channel (team_channels.js added_sentence): a teammate by name, someone who left the team saying so,
    /// and an account deleted since as a former teammate, never "null".
    func test_whoAddedAChannelIsNamed_someoneWhoLeftSaysSo_andADeletedAccountIsAFormerTeammate() {
        let added = date("2026-11-28T18:00:00Z")
        func say(_ person: [String: Any]?, connected: Bool = false) -> String? {
            TeamChannelRules.addedSentence(TeamNotifyWho(json: person), added, memberIds: [23, 24, 25], fmt: fmt, connected: connected)?.text
        }
        XCTAssertEqual(say(["user_id": 25, "username": "priya"]), "Added by priya on November 28.")
        XCTAssertEqual(say(["user_id": 31, "username": "lee"]), "Added by lee, who has left the team, on November 28.")
        XCTAssertEqual(say(nil), "Added by a former teammate on November 28.")
        XCTAssertEqual(say(["user_id": 24, "username": "devon"], connected: true), "Connected by devon on November 28.")
        let revoked = TeamChannelWorkspace(json: ["workspace_id": 4, "name": "Harbor Dispatch", "status": "revoked", "connected_by": NSNull(),
                                                  "connected_date": NSNull(), "revoked_date": "2026-12-06T19:00:00Z", "channel_ids": [32]])!
        XCTAssertEqual(TeamChannelRules.workspaceSentences(revoked, memberIds: [], fmt: fmt).map(\.text),
                       ["NewsBlur was removed from this Slack today at \(fmt.time(date("2026-12-06T19:00:00Z"))).",
                        "Reconnect Slack to post to its channels again."])
        XCTAssertTrue(fmt.time(date("2026-12-06T19:00:00Z")).hasPrefix("11:00"), "19:00 UTC is 11 in the morning in Los Angeles")
    }

    /// Counts in their own plural forms: the places posting to a channel that the reader doesn't get, and the paused
    /// notice naming one channel or several.
    func test_aChannelCountOfOneReadsSingular() {
        let courts: [String: Any] = ["rule_id": 12, "place": ["kind": "folder", "folder_id": 31, "folder_path": ["Courts"]], "goes_with_channel": false]
        let hidden: [String: Any] = ["rule_id": 15, "place": NSNull(), "goes_with_channel": true]
        XCTAssertEqual(TeamChannelRules.placesSentence(TeamChannel(json: channelJSON(31, rules: [courts, hidden]))!, top: "Harbor Dispatch"),
                       "Posts from Courts and 1 place you don't get.")
        XCTAssertEqual(TeamChannelRules.placesSentence(TeamChannel(json: channelJSON(31, rules: [hidden, hidden]))!, top: "Harbor Dispatch"),
                       "Posts from 2 places you don't get.")
        XCTAssertEqual(TeamChannelRules.placesSentence(TeamChannel(json: channelJSON(31))!, top: "Harbor Dispatch"), "No folder posts here yet.")
        XCTAssertEqual(TeamChannelRules.pausedNotice(channelList([channelJSON(31, status: "paused", reason: "gone"), channelJSON(32)])),
                       "Newsroom wall is paused and gets no posts until someone mends it. Its row says how.")
        XCTAssertEqual(TeamChannelRules.pausedNotice(channelList([channelJSON(31, status: "paused", reason: "gone"),
                                                                  channelJSON(32, name: "Lobby screen", status: "paused", reason: "failing")])),
                       "Newsroom wall and Lobby screen are paused and get no posts until someone mends them. Their rows say how.")
        XCTAssertNil(TeamChannelRules.pausedNotice(channelList([channelJSON(31)])))
    }

    /// Channels are managed on the web: the button opens the team's Notifications tab on the site the app is signed in
    /// to, and shows nowhere when the app has no site.
    func test_theWayToTheWebIsTheTeamsNotificationsTabOnTheAppsOwnSite() {
        XCTAssertEqual(TeamChannelRules.webAddress(host: "https://localhost:8586")?.absoluteString,
                       "https://localhost:8586/?next=team&team_tab=notifications")
        XCTAssertEqual(TeamChannelRules.webAddress(host: "https://reader.example/")?.absoluteString,
                       "https://reader.example/?next=team&team_tab=notifications")
        XCTAssertNil(TeamChannelRules.webAddress(host: nil))
        XCTAssertNil(TeamChannelRules.webAddress(host: ""))
    }
}

private extension TeamNotifyCheckup {
    /// The checkup with the people a test makes.
    init(copying checkup: TeamNotifyCheckup, people: [TeamNotifyPerson]) {
        self = checkup
        self.people = people
    }
}
