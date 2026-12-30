import UserNotifications
import XCTest

@testable import NewsBlur

/// TeamNotifyYoursTests.swift checks what a teammate sees of the team's notification rules in their own Notifications
/// screen (TeamNotifyYours.swift, TeamNotifyYoursView.swift): the blocks' chips and switch and what they send, a
/// refusal, one choice at a time, the own setting and own=1, the result line, "From your team", the screen's rows,
/// "Your checkup" and this device's line, and when the app asks for the notification permission. The rules are the
/// web's (media/js/newsblur/common/team_notifications.js, views/team_notify_checkup_view.js), whose node test
/// (node/tests/team_notify_yours.test.js) says them in words. Payloads have the shapes the feed list and
/// apps/team/views.py send (the client contract, sections 3 and 8). Nothing here needs a signed in app.
///
/// The ways this can fail, listed before the code: a required rule's control sends a choice; the last chip off loses
/// the chips; a refusal leaves the control showing what was not saved; two quick changes on one rule cross and the
/// older answer wins; a choice on a folder's rule shows on one site only; the own row shows a channel only a rule
/// sends, or saves the effective list back as the person's own; a save on a site that is no team's goes without own=1,
/// or changes what it sends in any other way; the result line misses a channel; "From your team" lists a folder's rule
/// once per site; a team site with no own setting is listed among the person's own sites; a rule's sentence glues
/// "from" or "in" from parts, or reads a frequency the server did not send; a deleted account reads "null"; the
/// checkup shows another teammate's row, or draws a section for an account on no team, or asks the server for one; an
/// older server's 404 shows a failure; the device line offers to ask after the system was already answered; an unknown
/// channel, trigger or permission crashes or shows a raw word; a feed list without the new keys changes the screen; a
/// rule turned off, or with Phone dropped, brings the permission prompt; an own save's earlier answer is laid over a
/// later one.
@MainActor final class Test_TeamNotifyYours: XCTestCase {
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

    @MainActor private final class Requests: TeamNotifyYoursRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: Any]
            let done: (TeamNotifyYoursAnswer) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, done: done))
        }
    }

    /// Courts as the feed list gives it to priya (contract section 3): Focus stories, Phone and Browser, set by maya.
    private func courts(_ changes: [String: Any] = [:]) -> [String: Any] {
        var entry: [String: Any] = [
            "rule_id": 1, "place": ["kind": "folder", "folder_id": 3, "folder_path": ["Courts"]], "trigger": "focus",
            "frequency": "immediately", "channels": ["phone", "browser"], "dropped": [String](), "off": false, "required": false,
            "set_by": ["user_id": 23, "username": "maya"], "changed_by": NSNull(), "required_by": NSNull(),
        ]
        entry.merge(changes) { _, new in new }
        return entry
    }

    private func entry(_ changes: [String: Any] = [:]) -> TeamNotifyEntry {
        TeamNotifyEntry(json: courts(changes))!
    }

    /// A model with no app behind it: its feeds in memory, laid as the app lays an answer (TeamRuleEditor.swift
    /// laidNotifications), and a team unless teamId says otherwise.
    private func model(_ requests: Requests, feeds: [String: [AnyHashable: Any]], teamId: Int? = 1) -> (TeamNotifyYoursModel, () -> [String: [AnyHashable: Any]]) {
        let model = TeamNotifyYoursModel(requests: requests)
        var held = feeds
        model.teamId = { teamId }
        model.viewerId = { 25 }
        model.top = { "Harbor Dispatch" }
        model.feeds = { held }
        model.setFeed = { held[$0] = $1 }
        model.takeFeedNotifications = { map in
            for (feedId, feed) in held {
                if let laid = TeamNotifyRules.laidNotifications(feed, entry: map[feedId] as? [String: Any]) { held[feedId] = laid }
            }
        }
        model.readPermission = { done in done(.authorized) }
        model.schedule = { _, _ in }
        return (model, { held })
    }

    // MARK: Blocks and choices

    func test_requiredRuleIsLockedAndNothingItsControlsDoReachesTheServer() {
        let required = entry(["required": true, "dropped": ["phone"], "off": true, "required_by": ["user_id": 24, "username": "devon"]])
        let block = TeamNotifyYours.block(required)
        XCTAssertEqual(block.chips, [TeamNotifyChip(channel: "phone", on: true, locked: true), TeamNotifyChip(channel: "browser", on: true, locked: true)])
        XCTAssertTrue(block.switchOn)
        let requests = Requests()
        let (model, _) = model(requests, feeds: ["69": ["team_notifications": [courts(["required": true])]]])
        model.press(required, .toggle)
        model.press(required, .chip("phone"))
        XCTAssertTrue(requests.sent.isEmpty)
    }

    func test_lastChipTurnsTheRuleOffAndKeepsItsChipsForTurningItOnAgain() {
        let phoneDropped = entry(["dropped": ["phone"]])
        XCTAssertEqual(TeamNotifyYours.choiceChange(phoneDropped, .chip("browser")), ["off": true])
        let turnedOff = TeamNotifyYours.choiceApplied(phoneDropped, ["off": true])
        XCTAssertEqual(turnedOff.dropped, ["phone"])
        XCTAssertTrue(TeamNotifyYours.block(turnedOff).off)
        // Turning it on again brings back Browser as it was, with Phone still dropped.
        XCTAssertEqual(TeamNotifyYours.choiceChange(turnedOff, .toggle), ["off": false])
        let back = TeamNotifyYours.choiceApplied(turnedOff, ["off": false])
        XCTAssertEqual(TeamNotifyYours.block(back).chips.map(\.on), [false, true])
        // A rule whose every channel was dropped takes them all back when turned on, so something arrives.
        XCTAssertEqual(TeamNotifyYours.choiceChange(entry(["dropped": ["phone", "browser"]]), .toggle),
                       ["off": false, "phone_off": false, "browser_off": false])
        let request = TeamNotifyYours.choiceRequest(teamId: 1, ruleId: 1, change: ["phone_off": false])
        XCTAssertEqual(request.parameters, ["team_id": "1", "rule_id": "1", "phone_off": "false"])
    }

    func test_aRefusalShowsItsSentenceAndPutsTheControlBack() {
        let requests = Requests()
        let (model, _) = model(requests, feeds: ["69": ["team_notifications": [courts()]]])
        let courts = entry()
        model.press(courts, .chip("phone"))
        XCTAssertEqual(model.shown(courts).dropped, ["phone"])
        requests.sent[0].done(.answered(["code": -1, "reason": "rule_required", "message": "devon made these notifications required."]))
        XCTAssertEqual(model.errors[1], "devon made these notifications required.")
        XCTAssertEqual(model.shown(courts), courts)
        // A request that got no answer says so and puts the control back too.
        model.press(courts, .chip("phone"))
        requests.sent[1].done(.failed)
        XCTAssertEqual(model.errors[1], "That change could not be saved")
        XCTAssertEqual(model.shown(courts), courts)
    }

    func test_oneChoiceAtATimeSoALaterAnswerAlwaysHoldsTheEarlierChoice() {
        let requests = Requests()
        let (model, _) = model(requests, feeds: ["69": ["team_notifications": [courts()]]])
        model.press(entry(), .chip("phone"))
        model.press(entry(), .chip("browser"))
        XCTAssertEqual(requests.sent.count, 1)
        XCTAssertEqual(requests.sent[0].path, "/team/notifications/choice")
        XCTAssertEqual(requests.sent[0].parameters as? [String: String], ["team_id": "1", "rule_id": "1", "phone_off": "true"])
    }

    func test_aChoiceOnAFoldersRuleShowsOnEverySiteItReaches() {
        let requests = Requests()
        let sites: [String: [AnyHashable: Any]] = [
            "69": ["id": 69, "notification_types": ["web", "ios", "android"], "team_notifications": [courts()]],
            "70": ["id": 70, "notification_types": ["web", "ios", "android"], "team_notifications": [courts()]],
        ]
        let (model, feeds) = model(requests, feeds: sites)
        let onFirst = TeamNotifyYours.entries(feeds()["69"])[0]
        model.press(onFirst, .chip("phone"))
        // While it is out, the other site's block shows it too.
        XCTAssertEqual(model.shown(TeamNotifyYours.entries(feeds()["70"])[0]).dropped, ["phone"])
        let after: [String: Any] = ["notification_types": ["web"], "notification_filter": "focus", "notification_frequency": "immediately",
                                    "team_notifications": [courts(["dropped": ["phone"]])], "notification_own": NSNull()]
        requests.sent[0].done(.answered(["code": 1, "rule_id": 1, "notifications_by_feed": ["69": after, "70": after]]))
        XCTAssertEqual(TeamNotifyYours.entries(feeds()["70"])[0].dropped, ["phone"])
        XCTAssertEqual(feeds()["70"]?["notification_types"] as? [String], ["web"])
        XCTAssertEqual(model.saved, 1)
    }

    // MARK: The own setting

    func test_theOwnRowShowsAndSavesTheOwnSettingNeverWhatTheRulesSend() {
        let team: [AnyHashable: Any] = ["notification_types": ["web", "ios", "android"], "notification_filter": "focus",
                                        "team_notifications": [courts()],
                                        "notification_own": ["notification_types": ["email"], "notification_filter": "unread",
                                                             "notification_frequency": "hour_6"]]
        XCTAssertEqual(TeamNotifyYours.ownSetting(team)?["notification_types"] as? [String], ["email"])
        // With no own setting the row shows nothing on, whatever the rules send.
        let rulesOnly: [AnyHashable: Any] = ["notification_types": ["web"], "team_notifications": [courts()], "notification_own": NSNull()]
        XCTAssertNil(TeamNotifyYours.ownSetting(rulesOnly)?["notification_types"])
        // Saving shows the own setting at once and leaves what reaches them to the answer.
        let saved = TeamNotifyYours.withOwn(team, saving: ["feed_id": "69", "notification_types": ["email", "web"], "notification_filter": "unread"])
        XCTAssertEqual((saved["notification_own"] as? [AnyHashable: Any])?["notification_types"] as? [String], ["email", "web"])
        XCTAssertEqual((saved["notification_own"] as? [AnyHashable: Any])?["notification_frequency"] as? String, "hour_6")
        XCTAssertEqual(saved["notification_types"] as? [String], ["web", "ios", "android"])
    }

    func test_everySaveSendsOwnAndASiteThatIsNoTeamsReadsAsBefore() {
        let sent: [String: Any] = ["feed_id": "255", "notification_types": ["email", "web"], "notification_filter": "unread"]
        let own = TeamNotifyYours.ownParameters(sent)
        XCTAssertEqual(own["own"] as? String, "1")
        XCTAssertEqual(own.count, sent.count + 1)
        XCTAssertEqual(own["notification_types"] as? [String], ["email", "web"])
        let plain: [AnyHashable: Any] = ["notification_types": ["email"], "notification_filter": "unread"]
        XCTAssertFalse(TeamNotifyYours.isTeamSite(plain))
        XCTAssertEqual(TeamNotifyYours.ownSetting(plain)?["notification_types"] as? [String], ["email"])
    }

    func test_onlyTheLastOwnSaveOutIsLaidAndOneNotTakenPutsTheOwnSettingBack() {
        let requests = Requests()
        let site: [AnyHashable: Any] = ["notification_types": ["web"], "team_notifications": [courts()], "notification_own": NSNull()]
        let (model, feeds) = model(requests, feeds: ["69": site])
        model.saveOwn(["feed_id": "69", "notification_types": ["email"], "notification_filter": "unread", "own": "1"], feedId: "69")
        model.saveOwn(["feed_id": "69", "notification_types": ["email", "ios"], "notification_filter": "unread", "own": "1"], feedId: "69")
        XCTAssertEqual(requests.sent.map(\.path), ["/notifications/feed/", "/notifications/feed/"])
        func answer(_ types: [String]) -> TeamNotifyYoursAnswer {
            .answered(["notifications_by_feed": ["69": ["notification_types": ["web"] + types, "team_notifications": [courts()],
                                                        "notification_own": ["notification_types": types]]]])
        }
        requests.sent[0].done(answer(["email"]))
        XCTAssertEqual((feeds()["69"]?["notification_own"] as? [AnyHashable: Any])?["notification_types"] as? [String], ["email", "ios"])
        requests.sent[1].done(answer(["email", "ios"]))
        XCTAssertEqual(feeds()["69"]?["notification_types"] as? [String], ["web", "email", "ios"])
        model.saveOwn(["feed_id": "69", "notification_types": ["web"], "notification_filter": "unread", "own": "1"], feedId: "69")
        requests.sent[2].done(.failed)
        XCTAssertEqual((feeds()["69"]?["notification_own"] as? [AnyHashable: Any])?["notification_types"] as? [String], ["email", "ios"])
    }

    /// Rule: an own save the server refuses puts the person's own setting back and says why in the server's words,
    /// where a save with no answer says the connection line; neither leaves the row showing what was not saved.
    func test_aRefusedOwnSavePutsTheSettingBackAndSaysWhy() {
        let requests = Requests()
        let site: [AnyHashable: Any] = ["notification_types": ["web"], "team_notifications": [courts()], "notification_own": NSNull()]
        let (model, feeds) = model(requests, feeds: ["69": site])
        var said: [String] = []
        model.saveOwn(["feed_id": "69", "notification_types": ["ios"], "notification_filter": "unread",
                       "notification_frequency": "minute_5", "own": "1"], feedId: "69") { said.append($0) }
        XCTAssertEqual((feeds()["69"]?["notification_own"] as? [AnyHashable: Any])?["notification_types"] as? [String], ["ios"])
        requests.sent[0].done(.answered(["code": -1, "reason": "invalid_frequency", "message": "Choose how often from the list."]))
        XCTAssertNil(TeamNotifyYours.ownSetting(feeds()["69"])?["notification_types"], "The refused setting is not left showing")
        XCTAssertEqual(said, ["Choose how often from the list."])

        model.saveOwn(["feed_id": "69", "notification_types": ["web"], "notification_filter": "unread", "own": "1"], feedId: "69") { said.append($0) }
        requests.sent[1].done(.failed)
        XCTAssertNil(TeamNotifyYours.ownSetting(feeds()["69"])?["notification_types"])
        XCTAssertEqual(said.last, TeamDialogRules.failedMessage)
        XCTAssertEqual(said.count, 2)
    }

    // MARK: Sentences

    func test_theResultLineSaysEverySourceTogetherAsTheServerJoinedThem() {
        XCTAssertEqual(TeamNotifyYours.resultSentence(["android"], site: "Bayport").sentence.text, "You get Bayport on your phone.")
        XCTAssertEqual(TeamNotifyYours.resultSentence(["email", "web", "pager"], site: "Bayport").sentence.text,
                       "You get Bayport in your browser and by email.")
        let none = TeamNotifyYours.resultSentence(nil, site: "Bayport")
        XCTAssertFalse(none.reaches)
        XCTAssertEqual(none.sentence.text, "No notifications from Bayport reach you.")
    }

    func test_aRulesSentenceIsWholeForASiteOrAFolderAndSaysNoFrequencyItWasntSent() {
        XCTAssertEqual(TeamNotifyYours.entrySentence(entry(), place: "Courts").text, "Only Focus stories in Courts, as they come.")
        let site = entry(["place": ["kind": "site", "feed_id": 69], "trigger": "every", "frequency": "hour_1"])
        XCTAssertEqual(TeamNotifyYours.entrySentence(site, place: "Bayport").text, "Every new story from Bayport, every hour.")
        XCTAssertEqual(TeamNotifyYours.entrySentence(entry(["frequency": "hour_48"]), place: "Courts").text, "Only Focus stories in Courts.")
        XCTAssertEqual(TeamNotifyYours.entrySentence(entry(["trigger": "sometimes"]), place: "Courts").text, "Team notifications in Courts.")
    }

    func test_aDeletedAccountIsNeverNamed() {
        let required = entry(["required": true, "required_by": NSNull(), "set_by": NSNull()])
        XCTAssertEqual(TeamNotifyYours.entryBy(required, place: "City Hall").map(\.text),
                       ["Required for City Hall.", "You can change the rule in the settings of City Hall. Everyone sees who changed it."])
        XCTAssertEqual(TeamNotifyYours.entryBy(entry(["set_by": NSNull()]), place: "Courts").map(\.text), [])
        XCTAssertEqual(TeamNotifyYours.entryBy(entry(), place: "Courts").map(\.text), ["Set by maya."])
    }

    func test_aChannelOrTriggerThisAppDoesntKnowIsLeftOut() {
        let unknown = entry(["channels": ["pager", "phone"], "trigger": "sometimes"])
        XCTAssertEqual(TeamNotifyYours.block(unknown).chips.map(\.channel), ["phone"])
        XCTAssertEqual(TeamNotifyYours.choiceChange(unknown, .chip("pager")), nil)
    }

    // MARK: The screen

    func test_fromYourTeamListsEachRuleOnceInTheTeamsOrder() {
        let cityHall = courts(["rule_id": 2, "place": ["kind": "folder", "folder_id": 2, "folder_path": ["City Hall"]], "required": true])
        let siteRule = courts(["rule_id": 15, "place": ["kind": "site", "feed_id": 71]])
        let reaching = TeamNotifyYours.reachingMe([
            "69": ["team_notifications": [courts()]], "70": ["team_notifications": [courts()]],
            "71": ["team_notifications": [siteRule]], "72": ["team_notifications": [cityHall]], "255": ["notification_types": ["email"]],
        ])
        XCTAssertEqual(reaching.map(\.entry.ruleId), [2, 1, 15])
        XCTAssertEqual(reaching[1].feedIds, ["69", "70"])
    }

    func test_theScreensRowsListATeamSiteAmongTheOwnOnlyForAnOwnSetting() {
        let feeds: [String: [AnyHashable: Any]] = [
            "69": ["notification_types": ["web"], "team_notifications": [courts()], "notification_own": NSNull()],
            "70": ["notification_types": ["web", "email"], "team_notifications": [courts()], "notification_own": ["notification_types": ["email"]]],
            "255": ["notification_types": ["email"]],
        ]
        let sections = TeamNotifyYoursRows.layout(feedId: "69", feedIds: ["69", "70", "255"], feeds: feeds, onTeam: true, checkup: .loading)
        XCTAssertEqual(sections.map(\.rows), [[.blocks, .own("69"), .result], [.fromTeam, .own("70"), .own("255")], [.checkup]])
    }

    func test_anAccountOnNoTeamGetsTheRowsItAlwaysHadAndAsksNothing() {
        let feeds: [String: [AnyHashable: Any]] = ["255": ["notification_types": ["email"]], "256": ["feed_title": "Quiet"]]
        XCTAssertEqual(TeamNotifyYoursRows.layout(feedId: "256", feedIds: ["255"], feeds: feeds, onTeam: false, checkup: .hidden).map(\.rows),
                       [[.own("256")], [.own("255")]])
        XCTAssertEqual(TeamNotifyYoursRows.layout(feedId: nil, feedIds: [], feeds: feeds, onTeam: false, checkup: .hidden).map(\.rows), [[.empty]])
        let requests = Requests()
        let (model, _) = model(requests, feeds: feeds, teamId: nil)
        model.screenOpened()
        XCTAssertTrue(requests.sent.isEmpty)
        XCTAssertEqual(model.checkup, .hidden)
    }

    // MARK: Your checkup

    private func checkupAnswer() -> [String: Any] {
        let ok: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": NSNull()]
        let noBrowser: [String: Any] = ["state": "problem", "reason": "no_device", "as_of": NSNull()]
        return ["code": 1, "rules": [
            ["rule_id": 1, "place": ["kind": "folder", "folder_id": 3, "folder_path": ["Courts"]], "trigger": "focus", "audience": "everyone",
             "phone": true, "browser": true, "email": false, "required": false],
            ["rule_id": 2, "place": ["kind": "folder", "folder_id": 2, "folder_path": ["City Hall"]], "trigger": "every", "audience": "everyone",
             "phone": true, "browser": false, "email": false, "required": true],
        ], "people": [
            ["user_id": 23, "username": "maya", "channels": ["phone": ok, "browser": ok, "email": ok],
             "cells": ["1": ["cell": "reached", "state": "ok", "channels": ["phone": ok, "browser": ok], "dropped": []]]],
            ["user_id": 25, "username": "priya", "channels": ["phone": ok, "browser": noBrowser, "email": ok],
             "cells": ["1": ["cell": "reached", "state": "problem", "channels": ["browser": noBrowser], "dropped": ["phone"]],
                       "2": ["cell": "reached", "state": "ok", "channels": ["phone": ok], "dropped": []]],
             "devices": [["platform": "android", "name": "Pixel 8", "state": "ok", "reason": NSNull()]]],
        ]]
    }

    func test_yourCheckupIsAskedOnceWithOwnAndDrawsTheReadersRowAlone() {
        let requests = Requests()
        let (model, _) = model(requests, feeds: [:])
        model.screenOpened()
        XCTAssertEqual(requests.sent.map(\.path), ["/team/notifications/checkup"])
        XCTAssertEqual(requests.sent[0].parameters as? [String: String], ["team_id": "1", "own": "1"])
        XCTAssertEqual(model.checkup, .loading)
        requests.sent[0].done(.answered(checkupAnswer()))
        guard case let .shown(cells, devices) = model.checkup else { return XCTFail("\(model.checkup)") }
        XCTAssertEqual(cells.map(\.tone), [.good, .bad, .good])
        XCTAssertEqual(cells[1].reason, "No browser has notifications from NewsBlur turned on.")
        XCTAssertEqual(cells[0].dropped, "Off for Courts, by your choice.")
        XCTAssertEqual(cells[2].used, false)
        XCTAssertEqual(devices?.map(\.name), ["Pixel 8"])
        XCTAssertEqual(requests.sent.count, 1)
    }

    func test_yourCheckupShowsARefusalAloneTheConnectionLineOrNothingForAnOlderServer() {
        let fmt = TeamNotifyFormats()
        let paused = TeamNotifyYours.ownCheckup(.answered(["code": -1, "reason": "notifications_paused", "message": "Paused for now."]),
                                                viewerId: 25, top: nil, fmt: fmt)
        XCTAssertEqual(paused, .quiet("Paused for now."))
        XCTAssertEqual(TeamNotifyYours.ownCheckup(.missing, viewerId: 25, top: nil, fmt: fmt), .hidden)
        XCTAssertEqual(TeamNotifyYours.ownCheckup(.answered(["code": -1, "reason": "not_found", "message": "No seat."]), viewerId: 25, top: nil, fmt: fmt),
                       .hidden)
        XCTAssertEqual(TeamNotifyYours.ownCheckup(.failed, viewerId: 25, top: nil, fmt: fmt),
                       .quiet("That didn't go through. Check your connection and try again."))
    }

    func test_theDeviceLineAsksOnlyWhileTheSystemWasNeverAnswered() {
        XCTAssertEqual(TeamNotifyYours.deviceLine(.notDetermined, idiom: .phone, mac: false).action, .ask)
        XCTAssertEqual(TeamNotifyYours.deviceLine(.denied, idiom: .phone, mac: false).action, .settings)
        XCTAssertEqual(TeamNotifyYours.deviceLine(.authorized, idiom: .pad, mac: false).action, .none)
        let unknown = TeamNotifyYours.deviceLine(UNAuthorizationStatus(rawValue: 99), idiom: .mac, mac: true)
        XCTAssertEqual(unknown.action, .none)
        XCTAssertEqual(unknown.title, "This Mac")
    }

    // MARK: Asking for the permission

    func test_aRuleTurnedOffOrWithPhoneDroppedDoesntBringThePermissionPrompt() {
        let dropped: [AnyHashable: Any] = ["notification_types": ["web"], "team_notifications": [courts(["dropped": ["phone"]])]]
        let off: [AnyHashable: Any] = ["team_notifications": [courts(["off": true])], "notification_own": NSNull()]
        XCTAssertFalse(TeamNotifyYours.wantsPhonePermission([dropped, off]))
        let sending: [AnyHashable: Any] = ["notification_types": ["web", "ios", "android"], "team_notifications": [courts()]]
        XCTAssertTrue(TeamNotifyYours.wantsPhonePermission([dropped, sending]))
    }
}
