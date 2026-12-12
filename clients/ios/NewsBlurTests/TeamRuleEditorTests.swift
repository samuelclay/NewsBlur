import SwiftUI
import XCTest

@testable import NewsBlur

/// TeamRuleEditorTests.swift checks the team's notification rule editor (TeamRuleEditor.swift): what a change sends and
/// when, what a refusal puts back, when removing asks first, the estimate's asking and sentences, who a rule reaches,
/// a site's rule after its site left the team's folders, the menus' "Notifications for the team", the banner line and
/// how often its summary is asked for, the made optional note, and how a change's notifications_by_feed is laid on
/// the feeds. The rules are the web's (media/js/newsblur/common/team_notifications.js, reader/reader_team.js), whose
/// node tests (node/tests/team_rule_editor.test.js, team_notifications.test.js) say them in words. Payloads have the
/// shapes apps/team/views.py sends (the client contract, section 8).
@MainActor final class Test_TeamRuleEditor: XCTestCase {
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
        func count(_ path: String) -> Int { sent.filter { $0.path == path }.count }
    }

    // MARK: - Payloads

    private let members: [[String: Any]] = [
        ["user_id": 23, "username": "maya", "photo_url": NSNull(), "role": "owner"],
        ["user_id": 24, "username": "devon", "photo_url": NSNull(), "role": "manager"],
        ["user_id": 25, "username": "priya", "photo_url": NSNull(), "role": "member"],
        ["user_id": 26, "username": "jordan", "photo_url": NSNull(), "role": "member"],
        ["user_id": 27, "username": "noor", "photo_url": NSNull(), "role": "member"],
    ]

    private func site(_ feedId: Int, _ title: String, alsoIn: [Int] = []) -> [String: Any] {
        ["feed_id": feedId, "feed_title": title, "stories_per_month": 30, "also_in": alsoIn, "muted": false, "muted_by": NSNull()]
    }

    private func folder(_ id: Int, _ parentId: Int?, _ path: [String], sites: [[String: Any]] = []) -> [String: Any] {
        ["id": id, "parent_id": parentId.map { $0 as Any } ?? NSNull(), "title": path.last ?? "Harbor Dispatch", "path": path,
         "icon": NSNull(), "read_mode": "shared", "audience": "everyone", "effective_audience": "everyone", "assignees": [25],
         "sites": sites]
    }

    /// GET /team/folders for the demo team: MetaFilter is in Courts and in Zz, Labor is inside Port and Shipping.
    private func listingJSON(canEdit: Bool = false, metaFilterIn: [Int] = [3, 9]) -> [String: Any] {
        let metaFilter = { (here: Int) in metaFilterIn.contains(here) ? [self.site(74, "MetaFilter", alsoIn: metaFilterIn.filter { $0 != here })] : [] }
        return ["code": 1, "team_id": 1, "can_edit": canEdit, "members": members, "folders": [
            folder(1, nil, []),
            folder(2, 1, ["City Hall"], sites: [site(41, "LessWrong")]),
            folder(3, 1, ["Courts"], sites: metaFilter(3)),
            folder(4, 1, ["Port and Shipping"]),
            folder(5, 4, ["Port and Shipping", "Labor"]),
            folder(6, 1, ["Transit"]),
            folder(9, 1, ["Zz"], sites: metaFilter(9)),
        ]]
    }

    private func teamJSON(_ role: String) -> [String: Any] {
        ["id": 1, "name": "Harbor Dispatch", "name_needs_confirming": false, "plan": "team", "status": "active", "seat_limit": 10,
         "seats_used": 5, "role": role, "members": [], "transfer": NSNull(), "members_edit_folders": false,
         "can_change_members_edit_folders": role != "member", "can_edit_folders": role != "member"]
    }

    private func who(_ userId: Int, _ username: String) -> [String: Any] { ["user_id": userId, "username": username] }

    private func rule(_ id: Int, folder: Int? = nil, path: [String] = [], site: Int? = nil, trigger: String = "every",
                      audience: String = "everyone", userIds: [Int] = [], phone: Bool = true, browser: Bool = false,
                      email: Bool = false, frequency: String = "immediately", required: Bool = false,
                      changedBy: [String: Any]? = nil, changedDate: String? = nil, choice: [String: Any]? = nil) -> [String: Any] {
        let place: [String: Any] = site.map { ["kind": "site", "feed_id": $0, "feed_title": "MetaFilter", "folder_ids": [3, 9]] } ??
            ["kind": "folder", "folder_id": folder ?? 0, "folder_path": path]
        return ["rule_id": id, "place": place, "trigger": trigger, "audience": audience, "user_ids": userIds, "phone": phone,
                "browser": browser, "email": email, "frequency": frequency, "required": required,
                "required_by": required ? who(24, "devon") : NSNull(), "required_date": required ? "2026-11-28T15:00:00Z" : NSNull(),
                "set_by": who(23, "maya"), "set_date": "2026-11-20T15:00:00Z",
                "changed_by": changedBy ?? NSNull(), "changed_date": changedDate ?? NSNull(),
                "channel_ids": [Int](), "reaches_you": true, "choice": choice ?? NSNull()]
    }

    private func answer(_ rules: [[String: Any]], feeds: [String: Any]? = nil) -> [String: Any] {
        var json: [String: Any] = ["code": 1, "rules": rules, "limits": [String: Any](), "can_set_limits": false]
        if let feeds { json["notifications_by_feed"] = feeds }
        return json
    }

    private func person(_ userId: Int, _ username: String, cells: [String: Any]) -> [String: Any] {
        ["user_id": userId, "username": username, "role": "member", "channels": [String: Any](), "cells": cells]
    }

    private let ok: [String: Any] = ["state": "ok", "reason": NSNull(), "as_of": "2026-12-06T10:00:00Z"]
    private let blocked: [String: Any] = ["state": "problem", "reason": "permission_denied", "as_of": "2026-12-05T10:00:00Z"]

    /// A dialog that read GET /team/ as this role, the folders, and the rules and checkup as given, viewed by priya.
    private func editor(_ role: String = "member", rules: [[String: Any]], people: [[String: Any]] = [],
                        listing: [String: Any]? = nil) -> (dialog: TeamDialogModel, requests: Requests) {
        let requests = Requests()
        let dialog = TeamDialogModel(tab: .folders, viewer: TeamDialogViewer(userId: 25, username: "priya"), requests: requests)
        dialog.reload()
        requests.last("/team/")?.done(["code": 1, "team": teamJSON(role)])
        requests.last("/team/folders")?.done(listing ?? listingJSON())
        dialog.rules.readRules(always: true)
        requests.last("/team/notifications")?.done(answer(rules))
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": people])
        return (dialog, requests)
    }

    private func place(_ folderId: Int, _ title: String, feedId: Int? = nil) -> TeamRulePlace {
        TeamRulePlace(folderId: folderId, feedId: feedId, title: title)
    }

    private var courts: TeamRulePlace { place(3, "Courts") }

    private func date(_ text: String) -> Date { TeamDialogDates.parse(text)! }

    private var fmt: TeamNotifyFormats {
        TeamNotifyFormats(timeZone: TimeZone(identifier: "America/Los_Angeles")!, now: date("2026-12-06T22:00:00Z"))
    }

    // MARK: - Saving

    func test_aChangeSendsThePlaceAndOnlyTheFieldChanged_andANewRuleIsMadeByItsTrigger() {
        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"], trigger: "focus", browser: true)])
        dialog.rules.pickFrequency(courts, "hour_6")
        XCTAssertEqual(requests.last("/team/notifications/rule")?.parameters, ["team_id": "1", "folder_id": "3", "frequency": "hour_6"],
                       "A teammate's change to another field made meanwhile stays")

        let transit = place(6, "Transit")
        let sent = requests.count("/team/notifications/rule")
        dialog.rules.save(transit, TeamRuleFields(frequency: "hour_1"), row: "frequency")
        XCTAssertEqual(requests.count("/team/notifications/rule"), sent, "A place with no rule is made by its trigger, never without it")
        dialog.rules.pickTrigger(transit, "every")
        XCTAssertEqual(requests.last("/team/notifications/rule")?.parameters, ["team_id": "1", "folder_id": "6", "trigger": "every"])
    }

    func test_chosenTeammatesSavesOnceSomeoneIsChosen_andTheLastOneChosenIsNeverCleared() {
        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"])])
        dialog.rules.pickAudience(courts, "chosen")
        XCTAssertNil(requests.last("/team/notifications/rule"), "Nothing changes until someone is chosen")
        XCTAssertEqual(dialog.rules.shown(courts)?.audience, "chosen")
        dialog.rules.togglePerson(courts, 26)
        let sent = requests.last("/team/notifications/rule")
        XCTAssertEqual(sent?.parameters, ["team_id": "1", "folder_id": "3", "audience": "chosen"])
        XCTAssertEqual(sent?.lists, ["user_ids": ["26"]])

        let (chosen, chosenRequests) = editor(rules: [rule(1, folder: 3, path: ["Courts"], audience: "chosen", userIds: [26])])
        chosen.rules.togglePerson(courts, 26)
        XCTAssertNil(chosenRequests.last("/team/notifications/rule"), "Chosen teammates is never saved with nobody")
        XCTAssertEqual(chosen.rules.refusal(courts, row: "audience"), "Keep at least one teammate chosen, or pick who gets them another way.")
    }

    func test_aRefusedChangePutsBackWhatWasSaved_withTheServersWordsUnderItsRow_andAnAnswerIsDrawnAndLaidOnTheFeeds() {
        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"])])
        var taken: [[String: Any]] = []
        var forgotten = 0
        dialog.rules.takeFeedNotifications = { taken.append($0) }
        dialog.rules.rulesChanged = { forgotten += 1 }

        dialog.rules.toggleChannel(courts, "email")
        XCTAssertEqual(dialog.rules.shown(courts)?.email, true, "The control shows the change while it is out")
        requests.last("/team/notifications/rule")?.done(["code": -1, "reason": "notifications_inactive",
                                                         "message": "This team's plan has ended."])
        XCTAssertEqual(dialog.rules.shown(courts)?.email, false)
        XCTAssertEqual(dialog.rules.refusal(courts, row: "channels"), "This team's plan has ended.")
        XCTAssertNil(dialog.rules.refusal(courts, row: "trigger"))
        XCTAssertTrue(taken.isEmpty)

        dialog.rules.pickFrequency(courts, "hour_6")
        XCTAssertNil(dialog.rules.refusal(courts, row: "channels"), "A new change clears the last refusal")
        requests.last("/team/notifications/rule")?.done(answer([rule(1, folder: 3, path: ["Courts"], frequency: "hour_6")],
                                                               feeds: ["74": ["notification_types": ["ios"]]]))
        XCTAssertEqual(dialog.rules.shown(courts)?.frequency, "hour_6", "The group draws from the answer's listing")
        XCTAssertEqual(taken.count, 1)
        XCTAssertEqual(forgotten, 1)
    }

    func test_sameAsAndOffRemoveAtOnceWhenNothingIsLost_andAskFirstWhenItIsRequiredOrTeammatesChose() {
        let plain = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"]))!
        let required = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"], required: true))!
        let chosen = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"], audience: "chosen", userIds: [26]))!
        let mine = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"], choice: ["off": false, "phone_off": true]))!
        let turnedOff = TeamNotifyCheckup(json: ["code": 1, "people": [person(27, "noor", cells: ["1": ["cell": "turned_off"]])]])

        XCTAssertEqual(TeamNotifyRules.triggerPick(plain, value: "off", site: false, above: false, checkup: nil), .remove)
        XCTAssertEqual(TeamNotifyRules.triggerPick(plain, value: "same", site: false, above: true, checkup: nil), .remove)
        XCTAssertEqual(TeamNotifyRules.triggerPick(plain, value: "off", site: false, above: true, checkup: nil),
                       .save(TeamRuleFields(trigger: "off")), "Off inside a covered folder is a rule of its own")
        XCTAssertEqual(TeamNotifyRules.triggerPick(required, value: "off", site: false, above: false, checkup: nil), .confirm)
        XCTAssertEqual(TeamNotifyRules.triggerPick(chosen, value: "same", site: false, above: true, checkup: nil), .confirm)
        XCTAssertEqual(TeamNotifyRules.triggerPick(mine, value: "off", site: false, above: false, checkup: nil), .confirm)
        XCTAssertEqual(TeamNotifyRules.triggerPick(plain, value: "off", site: false, above: false, checkup: turnedOff), .confirm)
        XCTAssertEqual(TeamNotifyRules.triggerPick(nil, value: "same", site: true, above: true, checkup: nil), .none)
        XCTAssertEqual(TeamNotifyRules.triggerPick(plain, value: "every", site: false, above: false, checkup: nil), .none)

        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"])],
                                        people: [person(27, "noor", cells: ["1": ["cell": "turned_off"]])])
        dialog.rules.pickTrigger(courts, "off")
        XCTAssertNil(requests.last("/team/notifications/rule/delete"), "A rule a teammate made a choice on asks first")
        XCTAssertEqual(dialog.rules.confirming, TeamRuleEditorModel.Confirming(key: courts.key, fromFoot: false))
        dialog.rules.confirmRemove(courts)
        XCTAssertEqual(requests.last("/team/notifications/rule/delete")?.parameters, ["team_id": "1", "rule_id": "1"])
    }

    // MARK: - The estimate

    func test_theEstimateIsAskedOnceForWhatShows_oneRequestAtATime_andNeverForOffOrSameAs() {
        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"], trigger: "focus"),
                                                rule(2, folder: 4, path: ["Port and Shipping"], trigger: "off")])
        dialog.rules.wantEstimate(courts)
        dialog.rules.wantEstimate(courts)
        XCTAssertEqual(requests.count("/team/notifications/estimate"), 1)
        XCTAssertEqual(requests.last("/team/notifications/estimate")?.parameters,
                       ["team_id": "1", "folder_id": "3", "trigger": "focus", "frequency": "immediately"])

        dialog.rules.pickFrequency(courts, "hour_1")
        dialog.rules.wantEstimate(courts)
        XCTAssertEqual(requests.count("/team/notifications/estimate"), 1, "One request at a time for a place")
        requests.last("/team/notifications/estimate")?.done(["code": 1, "per_day": 2.0, "days": 30, "site_count": 3])
        XCTAssertEqual(requests.count("/team/notifications/estimate"), 2, "What shows now is asked for once the first answer is in")
        XCTAssertEqual(requests.last("/team/notifications/estimate")?.parameters["frequency"], "hour_1")

        let sent = requests.count("/team/notifications/estimate")
        dialog.rules.wantEstimate(place(4, "Port and Shipping"))
        dialog.rules.wantEstimate(place(5, "Labor"))
        XCTAssertEqual(requests.count("/team/notifications/estimate"), sent, "Off and Same as send nothing, so they ask nothing")
    }

    func test_theEstimateSaysOneNoneAndAboutInWholeSentences_andWhatKeepsItDown() {
        func lines(_ json: [String: Any], trigger: String = "every") -> String {
            var full: [String: Any] = ["code": 1, "days": 30, "site_count": 3, "approximate": false]
            full.merge(json) { $1 }
            return TeamNotifyRules.estimateSentences(TeamNotifyEstimate(json: full)!, trigger: trigger).joined(separator: " ")
        }
        XCTAssertEqual(lines(["per_day": 7.44, "approximate": true, "sites": [["feed_title": "Bayport Ledger"], ["feed_title": "Wire"]]]),
                       "About 7.4 notifications a day for each teammate, going by the stories of the last 30 days. Most come from Bayport Ledger and Wire.")
        XCTAssertEqual(lines(["per_day": 1.0]), "1 notification a day for each teammate, going by the stories of the last 30 days.")
        XCTAssertEqual(lines(["per_day": 0]), "None of the stories of the last 30 days would have sent a notification.")
        XCTAssertEqual(lines(["per_day": 0, "site_count": 0]), "No site here would send these notifications now.")
        XCTAssertEqual(lines(["per_day": 52.4, "limited_by": [["limit": "notify_fetch_limit", "value": 3], ["limit": "frequency", "value": "hour_1"],
                                                               ["limit": "source_hourly_limit", "value": 1]]]),
                       "52 notifications a day for each teammate, going by the stories of the last 30 days. The team's limit of 3 stories from a site each time it's checked keeps it down. Sending a summary every hour keeps it down. The team's limit of 1 story an hour sent at once from each rule keeps it down. The rest of each hour come in a summary for each site.")
        XCTAssertEqual(lines(["per_day": 2.5, "liked_sites": [["feed_title": "Court Wire"]], "liked_site_count": 4], trigger: "focus"),
                       "2.5 notifications a day for each teammate, going by the stories of the last 30 days. Every story from Court Wire and 3 more sites is in Focus, since the team likes those whole sites.")
    }

    // MARK: - Reach and removing

    func test_reachLeavesOutATeammateWhoTurnedItOffOrDroppedEveryChannel_andCountsOneWhoDroppedOneByWhatIsLeft() {
        let rule = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"], browser: true))!
        let checkup = TeamNotifyCheckup(json: ["code": 1, "people": [
            person(25, "priya", cells: ["1": ["cell": "reached", "state": "ok", "channels": ["phone": ok, "browser": ok], "dropped": [String]()]]),
            person(26, "jordan", cells: ["1": ["cell": "reached", "state": "problem", "channels": ["browser": blocked], "dropped": [String]()]]),
            person(27, "noor", cells: ["1": ["cell": "turned_off"]]),
            person(24, "devon", cells: ["1": ["cell": "reached", "state": NSNull(), "channels": [String: Any](), "dropped": ["phone", "browser"]]]),
            person(23, "maya", cells: ["1": ["cell": "reached", "state": "ok", "channels": ["browser": ok], "dropped": ["phone"]]]),
        ]])
        let reach = TeamNotifyRules.ruleReach(checkup, rule: rule, fmt: fmt)!
        XCTAssertEqual(reach.count, 3)
        XCTAssertEqual(reach.reaching, 2)
        XCTAssertEqual(TeamNotifyRules.reachSentence(reach), "Reaching 2 of 3 teammates.")
        XCTAssertEqual(reach.failing.map(\.person.username), ["jordan"])
        XCTAssertEqual(reach.failing.first?.reasons, ["The browser blocks notifications from NewsBlur."])
        XCTAssertEqual(reach.choices.map { TeamNotifyRules.choiceSentence($0).text },
                       ["noor turned it off.", "devon turned off Phone and Browser.", "maya turned off Phone."])
        XCTAssertNil(TeamNotifyRules.ruleReach(TeamNotifyCheckup(json: ["code": 1, "people": [[String: Any]]()]), rule: rule, fmt: fmt),
                     "A checkup without the rule says nothing of it")
    }

    func test_removingSaysHowManyStopGettingThem_neverCountingOneWhoTurnedItOff_andWhenTheRuleAboveCoversItAgain() {
        let rule = TeamNotifyRule(json: rule(1, folder: 3, path: ["Courts"]))!
        let off = TeamNotifyRule(json: self.rule(2, folder: 5, path: ["Port and Shipping", "Labor"], trigger: "off"))!
        XCTAssertEqual(TeamNotifyRules.removeSentences(rule, reach: TeamNotifyReach(count: 4, reaching: 0), aboveName: nil),
                       ["4 teammates stop getting them. Everyone's own notifications stay as they are."])
        XCTAssertEqual(TeamNotifyRules.removeSentences(rule, reach: TeamNotifyReach(count: 1, reaching: 1), aboveName: nil),
                       ["1 teammate stops getting them. Everyone's own notifications stay as they are."])
        XCTAssertEqual(TeamNotifyRules.removeSentences(rule, reach: TeamNotifyReach(), aboveName: nil),
                       ["No teammate gets them now, so nothing changes for anyone."])
        XCTAssertEqual(TeamNotifyRules.removeSentences(rule, reach: TeamNotifyReach(), aboveName: "Port and Shipping"),
                       ["The rule of Port and Shipping covers it again."])
        XCTAssertEqual(TeamNotifyRules.removeSentences(off, reach: nil, aboveName: nil),
                       ["It sends nothing now, so nothing changes for anyone."])
    }

    // MARK: - A site's rule

    func test_aSitesRuleLeavesTheEditorOnceThisDialogTookItsSiteOutOfTheLastTeamFolderHoldingIt() {
        let (dialog, requests) = editor("manager", rules: [rule(7, site: 74, trigger: "focus")], listing: listingJSON(canEdit: true))
        let metaFilter = place(3, "MetaFilter", feedId: 74)
        dialog.folders.open(3, fromCoverage: false, siteId: 74)
        XCTAssertEqual(dialog.folders.opened?.siteId, 74)
        XCTAssertEqual(dialog.rules.savedRule(metaFilter)?.ruleId, 7)

        dialog.folders.send(.removeSite(folderId: 3, isRoot: false, feedId: 74))
        requests.sent.last { $0.method == "POST" }?.done(listingJSON(canEdit: true, metaFilterIn: [9]))
        XCTAssertNotNil(dialog.rules.savedRule(place(9, "MetaFilter", feedId: 74)), "Another team folder still holds it")
        XCTAssertNil(dialog.folders.opened?.siteId, "Its notifications close once it left the folder that was open")

        dialog.folders.send(.removeSite(folderId: 9, isRoot: false, feedId: 74))
        requests.sent.last { $0.method == "POST" }?.done(listingJSON(canEdit: true, metaFilterIn: []))
        XCTAssertNil(dialog.rules.savedRule(place(9, "MetaFilter", feedId: 74)),
                     "Its rule went with it, though the rules haven't been read again yet")
    }

    // MARK: - Who may change it

    func test_aMemberChangesNotificationsInAFolderTheyCanNotOtherwiseChange() {
        let (dialog, requests) = editor("member", rules: [])
        let controls = dialog.folders.controls(dialog.folders.listing?.folder(6))
        XCTAssertFalse(controls.editable || controls.rename || controls.assignees || controls.sites)
        dialog.rules.pickTrigger(place(6, "Transit"), "every")
        XCTAssertEqual(requests.last("/team/notifications/rule")?.parameters, ["team_id": "1", "folder_id": "6", "trigger": "every"])
    }

    func test_whoMadeARuleRequiredIsSaidByTheDialogThatMadeItOptional_untilALaterChange() {
        let (dialog, requests) = editor(rules: [rule(1, folder: 3, path: ["Courts"], required: true)])
        dialog.rules.pickRequired(courts, false)
        XCTAssertEqual(requests.last("/team/notifications/rule")?.parameters, ["team_id": "1", "folder_id": "3", "required": "false"])
        requests.last("/team/notifications/rule")?.done(answer([rule(1, folder: 3, path: ["Courts"], changedBy: who(25, "priya"),
                                                                     changedDate: "2026-12-06T21:00:00Z")]))
        func said() -> String {
            let rule = dialog.notifications.listing!.rules[0]
            return TeamNotifyRules.provenance(rule, fmt: fmt, note: dialog.rules.notes[1]).map(\.text).joined(separator: " ")
        }
        XCTAssertEqual(said(), "Set by maya on November 20. Made optional by you just now. devon had made it required on November 28.")

        requests.last("/team/notifications")?.done(answer([rule(1, folder: 3, path: ["Courts"], frequency: "hour_1",
                                                                changedBy: who(23, "maya"), changedDate: "2026-12-06T21:30:00Z")]))
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [[String: Any]]()])
        XCTAssertEqual(said(), "Set by maya on November 20. Changed by maya today at \(fmt.time(date("2026-12-06T21:30:00Z"))).")
    }

    // MARK: - The menus

    func test_notificationsForTheTeamIsOnEveryTeamPlace_andOpensTheSiteInATeamFolderHoldingIt() {
        let root = TeamFolderEntry(id: 1, path: ["Harbor Dispatch"], canEdit: false, isRoot: true, teamId: 1, teamName: "Harbor Dispatch",
                                   role: "member")
        let courtsEntry = TeamFolderEntry(id: 3, path: ["Harbor Dispatch", "Courts"], readMode: "shared", canEdit: false)
        let teamSite = TeamMenuPlace(kind: .site, team: root, folder: courtsEntry, teamSite: true)
        guard case let .items(keys)? = TeamMenus.menu(teamSite) else { return XCTFail() }
        XCTAssertEqual(keys.firstIndex(of: .teamNotifications).map { $0 + 1 }, keys.firstIndex(of: .notifications),
                       "The team's notifications sit above the person's own")
        XCTAssertEqual(TeamMenus.item(.teamNotifications, place: teamSite).title, "Notifications for the team")
        XCTAssertEqual(TeamMenus.item(.notifications, place: teamSite).title, "Your notifications")
        XCTAssertEqual(TeamMenus.item(.notifications, place: TeamMenuPlace(kind: .site, team: root)).title, "Notifications")
        XCTAssertNil(TeamMenus.menu(TeamMenuPlace(kind: .site, team: root)), "A site that is no team's keeps its own menu")

        XCTAssertEqual(TeamMenus.teamNotificationsPlace(TeamMenuPlace(kind: .folder, team: root, folder: courtsEntry), feedId: nil, holding: [])?.folderId, 3)
        XCTAssertEqual(TeamMenus.teamNotificationsPlace(teamSite, feedId: 74, holding: [])?.siteId, 74)
        let kept = TeamMenus.teamNotificationsPlace(TeamMenuPlace(kind: .site, team: root, teamSite: true), feedId: 74, holding: [courtsEntry])
        XCTAssertEqual(kept?.folderId, 3, "A team site kept in the person's own folder opens in a team folder holding it")
        XCTAssertNil(TeamMenus.teamNotificationsPlace(TeamMenuPlace(kind: .site, team: nil, teamSite: true), feedId: 74, holding: [courtsEntry]))
    }

    // MARK: - The banner

    func test_theBannerSaysWhatTheRuleSendsAndToWhom_namingTheFolderBeingReadForEveryone_andWhoseRuleItIsFromAbove() {
        let names: ([Int]) -> String = { ids in TeamReadStatus.listNames(ids.map { ["24": "devon", "25": "priya"][String($0)] ?? "" }) }
        func line(_ rules: [[String: Any]], _ folderIds: [Int], _ title: String) -> TeamNotifyBannerLine {
            TeamNotifyRules.bannerLine(TeamNotifyListing(json: answer(rules))!, checkup: nil, folderIds: folderIds, title: title,
                                       top: "Harbor Dispatch", names: names, fmt: fmt)
        }
        let port = [rule(4, folder: 4, path: ["Port and Shipping"], frequency: "hour_6")]
        XCTAssertEqual(line(port, [5, 4, 1], "Labor").sentences, ["Team notifications: every new story, in a summary every 6 hours.",
                                                               "For everyone who gets Labor.", "It is the rule of Port and Shipping."])
        XCTAssertEqual(line(port, [4, 1], "Port and Shipping").sentences,
                       ["Team notifications: every new story, in a summary every 6 hours.", "For everyone who gets Port and Shipping."])
        XCTAssertEqual(line([rule(4, folder: 4, path: ["Port and Shipping"], audience: "assigned")], [5, 4, 1], "Labor").sentences[1],
                       "For the teammates assigned to Port and Shipping.")
        XCTAssertEqual(line([rule(3, folder: 3, path: ["Courts"], trigger: "focus", audience: "chosen", userIds: [24, 25])], [3, 1], "Courts").sentences,
                       ["Team notifications: only Focus stories, as they come.", "For devon and priya."])
        XCTAssertEqual(line([rule(4, folder: 4, path: ["Port and Shipping"], trigger: "off")], [5, 4, 1], "Labor").sentences,
                       ["Team notifications are off here, by the rule of Port and Shipping."])
        let none = line(port, [6, 1], "Transit")
        XCTAssertEqual(none.sentences, ["No team notifications."])
        XCTAssertFalse(none.sends)
    }

    func test_theBannersAskForTheRulesOnceForATeamAndKeepThemTenMinutes_andAgainAfterTheDialogChangedARule() {
        let summary = TeamNotifySummary()
        let requests = Requests()
        var now = date("2026-12-06T20:00:00Z")
        var changed = 0
        summary.requests = { requests }
        summary.clock = { now }
        summary.changed = { changed += 1 }

        XCTAssertNil(summary.summary(teamId: 1, account: "priya"), "The first banner draws without the line")
        _ = summary.summary(teamId: 1, account: "priya")
        XCTAssertEqual(requests.sent.map(\.path), ["/team/notifications", "/team/notifications/checkup"])
        requests.sent[0].done(answer([rule(1, folder: 3, path: ["Courts"])]))
        requests.sent[1].done(["code": 1, "people": [[String: Any]]()])
        XCTAssertEqual(changed, 1, "A banner on screen draws its line once it is in")
        XCTAssertNotNil(summary.summary(teamId: 1, account: "priya")?.listing)

        now = now.addingTimeInterval(9 * 60)
        _ = summary.summary(teamId: 1, account: "priya")
        XCTAssertEqual(requests.sent.count, 2, "Another team folder's banner within ten minutes asks nothing")
        now = now.addingTimeInterval(2 * 60)
        _ = summary.summary(teamId: 1, account: "priya")
        XCTAssertEqual(requests.sent.count, 4)
        requests.sent[2].done(answer([]))
        requests.sent[3].done(["code": 1, "people": [[String: Any]]()])

        summary.forget()
        XCTAssertEqual(changed, 3, "A rule changed in the dialog draws a banner on screen again")
        XCTAssertNotNil(summary.summary(teamId: 1, account: "priya"))
        XCTAssertEqual(requests.sent.count, 6, "and it asks again")
    }

    // MARK: - The feeds

    func test_aRuleChangesNotificationsByFeedIsLaidOnTheFeeds_aSiteItLeavesOutLosesItsNotificationFields() {
        let feed: [AnyHashable: Any] = ["id": 74, "feed_title": "MetaFilter", "notification_types": ["email"],
                                        "notification_filter": "focus", "team_notifications": [["rule_id": 1]]]
        let entry: [String: Any] = ["notification_types": ["web", "ios"], "notification_filter": "unread",
                                    "notification_frequency": "hour_1", "team_notifications": [["rule_id": 2]], "notification_own": NSNull()]
        let laid = TeamNotifyRules.laidNotifications(feed, entry: entry)
        XCTAssertEqual(laid?["notification_types"] as? [String], ["web", "ios"])
        XCTAssertEqual(laid?["notification_frequency"] as? String, "hour_1")
        XCTAssertNil(laid?["notification_own"] ?? nil)

        let left = TeamNotifyRules.laidNotifications(feed, entry: nil)
        XCTAssertEqual(left?["feed_title"] as? String, "MetaFilter")
        for field in TeamNotifyRules.feedNotificationFields {
            XCTAssertNil(left?[field] ?? nil, field)
        }
        XCTAssertNil(TeamNotifyRules.laidNotifications(["id": 41, "feed_title": "LessWrong"], entry: nil), "A site with nothing to change hears nothing")
    }

    // MARK: - Where a way in lands

    /// The dialog's vertical scroll view, the tallest one drawn, once its content is taller than it.
    private func dialogScrollView(in view: UIView) -> UIScrollView? {
        var found: [UIScrollView] = []
        func walk(_ view: UIView) {
            if let scroll = view as? UIScrollView, scroll.contentSize.height > scroll.bounds.height + 1 { found.append(scroll) }
            view.subviews.forEach(walk)
        }
        walk(view)
        return found.max { $0.contentSize.height < $1.contentSize.height }
    }

    /// Runs the main loop until the dialog's scroll view has moved down from its top, or the deadline passes.
    private func scrolledDown(_ window: UIWindow) -> Bool {
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            window.layoutIfNeeded()
            if let scroll = dialogScrollView(in: window), scroll.contentOffset.y > -scroll.adjustedContentInset.top + 40 { return true }
        }
        return false
    }

    /// Rule: a rule's row in the Notifications tab opens its folder's settings at their Notifications group, and "Open
    /// the checkup" in a rule's Reach opens the checkup with that rule's group lit and brought into view (reader_team.js
    /// show_notify_opened). Each lands on a tab drawn fresh, which no change seen while a tab shows can reach, so the
    /// dialog is drawn for real in a phone sized window and read by how far its scroll view moved.
    func test_aRulesRowAndOpenTheCheckupLandOnTheRule_notOnTheTopOfTheTab() throws {
        let rules = [rule(11, folder: 2, path: ["City Hall"]), rule(12, folder: 3, path: ["Courts"]), rule(13, folder: 6, path: ["Transit"])]
        let cell: [String: Any] = ["cell": "reached", "state": "ok", "channels": ["phone": ok], "dropped": [String]()]
        let people = members.map { member in
            person(member["user_id"] as! Int, member["username"] as! String, cells: ["11": cell, "12": cell, "13": cell])
        }
        let (dialog, _) = editor("owner", rules: rules, people: people, listing: listingJSON(canEdit: true))
        dialog.select(.notifications)

        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 402, height: 700)
        window.rootViewController = UIHostingController(rootView: TeamDialogView(model: dialog, close: {}))
        window.makeKeyAndVisible()
        defer {
            window.rootViewController = nil
            window.isHidden = true
            previousWindow?.makeKeyAndVisible()
        }
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while dialogScrollView(in: window) == nil && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
        }
        XCTAssertNotNil(dialogScrollView(in: window), "The Notifications tab is drawn taller than the window")

        let transit = try XCTUnwrap(TeamNotifyRule(json: rules[2]))
        dialog.openRule(transit)
        XCTAssertEqual(dialog.tab, .folders)
        XCTAssertTrue(scrolledDown(window), "Transit's settings come up at their Notifications group, below the folder's other groups")

        dialog.openCheckup(ruleId: 13)
        XCTAssertEqual(dialog.tab, .notifications)
        XCTAssertEqual(dialog.notifications.litRule, 13)
        XCTAssertTrue(scrolledDown(window), "The checkup comes up at Transit's group, the third, below the fold")
        XCTAssertNil(dialog.notifications.takeLitScroll(columns: TeamNotifyRules.columns(dialog.notifications.listing?.rules ?? [])),
                     "The lit rule is brought into view once")
    }

    // MARK: - Also post to (contract section 8, channel_ids; section 10)

    private let channelNames = [31: "Newsroom wall", 32: "#courts-alerts", 33: "Lobby screen"]

    /// A rule posting to these channels, as the listing gives it.
    private func posting(_ rule: [String: Any], _ ids: [Int]) -> [String: Any] {
        var rule = rule
        rule["channel_ids"] = ids
        rule["channels"] = ids.map { ["channel_id": $0, "name": channelNames[$0] ?? "", "kind": $0 == 32 ? "slack" : "webhook",
                                      "status": $0 == 33 ? "paused" : "active"] }
        return rule
    }

    /// GET /team/channels with the three channels, oldest first.
    private var channelsJSON: [String: Any] {
        func channel(_ id: Int) -> [String: Any] {
            var json: [String: Any] = ["channel_id": id, "name": channelNames[id] ?? "", "failures": 0, "last_post": NSNull(),
                                       "connected_by": NSNull(), "rules": [Any]()]
            json["kind"] = id == 32 ? "slack" : "webhook"
            json["status"] = id == 33 ? "paused" : "active"
            json["paused_reason"] = id == 33 ? "gone" as Any : NSNull()
            json["workspace_id"] = id == 32 ? 4 as Any : NSNull()
            json["is_private"] = id == 32 ? false as Any : NSNull()
            return json
        }
        return ["code": 1, "channels_limit": 20, "can_change": true, "slack_available": true, "workspaces": [Any](),
                "channels": [channel(31), channel(32), channel(33)]]
    }

    /// "Also post to" sends the rule's whole channel list in the chips' order, none as one empty value (an empty list
    /// would be left out and the rule would keep its channels), and a save of another field sends no channels.
    func test_alsoPostToSendsTheRulesWholeChannelList_noneAsOneEmptyValue_andAnotherFieldsSaveSendsNoChannels() throws {
        let (dialog, requests) = editor(rules: [posting(rule(1, folder: 3, path: ["Courts"]), [33])])
        requests.last("/team/channels")?.done(channelsJSON)
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.channelId), [31, 32, 33])
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.on), [false, false, true])
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.paused), [false, false, true], "A paused channel says so")

        dialog.rules.toggleChannelPost(courts, 31)
        let added = try XCTUnwrap(requests.last("/team/notifications/rule"))
        XCTAssertEqual(added.parameters, ["team_id": "1", "folder_id": "3"])
        XCTAssertEqual(added.lists, ["channel_ids": ["31", "33"]], "The whole list, in the list's order")
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.on), [true, false, true], "The chip shows the change while it is out")
        added.done(answer([posting(rule(1, folder: 3, path: ["Courts"]), [31, 33])]))

        dialog.rules.toggleChannelPost(courts, 33)
        XCTAssertEqual(requests.last("/team/notifications/rule")?.lists, ["channel_ids": ["31"]])
        requests.last("/team/notifications/rule")?.done(answer([posting(rule(1, folder: 3, path: ["Courts"]), [31])]))

        dialog.rules.toggleChannelPost(courts, 31)
        let none = try XCTUnwrap(requests.last("/team/notifications/rule"))
        XCTAssertEqual(none.parameters, ["team_id": "1", "folder_id": "3", "channel_ids": ""], "No channel goes as one empty value")
        XCTAssertEqual(none.lists, [:])
        none.done(answer([rule(1, folder: 3, path: ["Courts"])]))

        dialog.rules.pickFrequency(courts, "hour_6")
        let other = try XCTUnwrap(requests.last("/team/notifications/rule"))
        XCTAssertNil(other.parameters["channel_ids"], "Another field's save keeps the rule's channels")
        XCTAssertNil(other.lists["channel_ids"])
    }

    /// A refused channel change puts every chip back as the rule was saved, with the server's words under "Also post
    /// to" and nowhere else.
    func test_aRefusedChannelChangePutsTheChipsBack_withTheServersWordsUnderAlsoPostTo() {
        let (dialog, requests) = editor(rules: [posting(rule(1, folder: 3, path: ["Courts"]), [31])])
        requests.last("/team/channels")?.done(channelsJSON)
        dialog.rules.toggleChannelPost(courts, 32)
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.on), [true, true, false])
        requests.last("/team/notifications/rule")?.done(["code": -1, "reason": "channel_not_found", "message": "That channel wasn't found."])
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.on), [true, false, false])
        XCTAssertEqual(dialog.rules.refusal(courts, row: "post"), "That channel wasn't found.")
        XCTAssertNil(dialog.rules.refusal(courts, row: "channels"))
    }

    /// On a server that can't list channels now, "Also post to" shows only the channels the rule already names, so
    /// they can be taken off, and isn't drawn for a rule that names none.
    func test_withNoChannelListAlsoPostToShowsOnlyTheRulesOwnChannels_soTheyCanBeTakenOff() {
        let (dialog, requests) = editor(rules: [posting(rule(1, folder: 3, path: ["Courts"]), [31]), rule(2, folder: 2, path: ["City Hall"])])
        requests.last("/team/channels")?.done(["code": -1, "reason": "channels_unavailable", "message": "Team channels aren't available right now."])
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.name), ["Newsroom wall"])
        XCTAssertEqual(dialog.rules.postChips(courts).map(\.on), [true])
        XCTAssertTrue(dialog.rules.postChips(place(2, "City Hall")).isEmpty)
        dialog.rules.toggleChannelPost(courts, 31)
        XCTAssertEqual(requests.last("/team/notifications/rule")?.parameters["channel_ids"], "", "The rule's channel comes off")
    }

    /// A rule that sends to no teammate and posts to a channel is a rule for channels alone (contract section 8): its
    /// sentences say where it posts, never "Sent nowhere", and name nobody it is for; one that sends to teammates too
    /// adds where it also posts. A listing from before team channels reads as it did.
    func test_aRuleForChannelsAloneSaysWhereItPosts_neverSentNowhere_andOneThatAlsoPostsSaysSo() {
        let names: ([Int]) -> String = { _ in "" }
        let only = TeamNotifyRule(json: posting(rule(1, folder: 3, path: ["Courts"], phone: false), [31]))!
        XCTAssertEqual(TeamNotifyRules.ruleSentences(only, names: names),
                       ["Every new story.", "Posted only to the channel Newsroom wall, and sent to no teammate.", "Each story arrives as it comes."])
        let both = TeamNotifyRule(json: posting(rule(1, folder: 3, path: ["Courts"], frequency: "hour_1"), [31, 32]))!
        XCTAssertEqual(TeamNotifyRules.ruleSentences(both, names: names),
                       ["Every new story.", "Sent to phones.", "Also posted to the channels Newsroom wall and #courts-alerts.",
                        "The first story arrives at once, then one summary an hour.", "For everyone who gets this folder."])

        func banner(_ rules: [[String: Any]]) -> [String] {
            TeamNotifyRules.bannerLine(TeamNotifyListing(json: answer(rules))!, checkup: nil, folderIds: [3, 1], title: "Courts",
                                       top: "Harbor Dispatch", names: names, fmt: fmt).sentences
        }
        XCTAssertEqual(banner([posting(rule(1, folder: 3, path: ["Courts"], phone: false), [31, 32])]),
                       ["Team notifications: every new story, as it comes.",
                        "Posted only to the channels Newsroom wall and #courts-alerts, and sent to no teammate."])
        XCTAssertEqual(banner([posting(rule(1, folder: 3, path: ["Courts"]), [31])]),
                       ["Team notifications: every new story, as it comes.", "For everyone who gets Courts.", "Also posted to the channel Newsroom wall."])

        var older = rule(1, folder: 3, path: ["Courts"], phone: false)
        older["channel_ids"] = nil
        XCTAssertEqual(TeamNotifyRules.ruleSentences(TeamNotifyRule(json: older)!, names: names),
                       ["Every new story.", "Sent nowhere until a way to send it is chosen.", "Each story arrives as it comes.",
                        "For everyone who gets this folder."])
    }
}
