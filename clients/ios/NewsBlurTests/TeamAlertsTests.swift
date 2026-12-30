//
//  TeamAlertsTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamAlertsTests.swift verifies Step 19 (Alerts and delivery) on iOS and macOS: 15-minute batching (`min_15`),
/// rule active-hours schedules, quiet hours windows & validation, duplicate/broken-feed alert settings, keyword and
/// spike alert validation/requests/state, all six provider channel types, delivery log & replay, and alert notice copy.
@MainActor final class TeamAlertsTests: XCTestCase {
    private var previousLanguage: Any?
    private var defaults: UserDefaults!
    private let suite = "TeamAlertsTests"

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

    // MARK: - Time, Bitmask & Schedule Formatting

    func test_timeFormattingParsingAndDayBitmaskSummaries() {
        XCTAssertEqual(TeamAlertRules.formatMinute(0), "00:00")
        XCTAssertEqual(TeamAlertRules.formatMinute(540), "09:00")
        XCTAssertEqual(TeamAlertRules.formatMinute(1320), "22:00")
        XCTAssertEqual(TeamAlertRules.formatMinute(1439), "23:59")
        XCTAssertEqual(TeamAlertRules.formatMinute(-10), "00:00")
        XCTAssertEqual(TeamAlertRules.formatMinute(2000), "23:59")

        XCTAssertEqual(TeamAlertRules.parseTime("09:00"), 540)
        XCTAssertEqual(TeamAlertRules.parseTime("9:05"), 545)
        XCTAssertEqual(TeamAlertRules.parseTime("23:59"), 1439)
        XCTAssertEqual(TeamAlertRules.parseTime("00:00"), 0)
        XCTAssertNil(TeamAlertRules.parseTime("24:00"))
        XCTAssertNil(TeamAlertRules.parseTime("12:60"))
        XCTAssertNil(TeamAlertRules.parseTime("9:5"))
        XCTAssertNil(TeamAlertRules.parseTime("-1:00"))
        XCTAssertNil(TeamAlertRules.parseTime("noon"))
        XCTAssertNil(TeamAlertRules.parseTime(""))

        XCTAssertEqual(TeamAlertRules.daysSummary(127), "Every day")
        XCTAssertEqual(TeamAlertRules.daysSummary(31), "Weekdays")
        XCTAssertEqual(TeamAlertRules.daysSummary(96), "Weekends")
        XCTAssertEqual(TeamAlertRules.daysSummary(1 | 4 | 16), "Mon, Wed, Fri")
        XCTAssertEqual(TeamAlertRules.daysSummary(0), "No days")

        XCTAssertEqual(TeamAlertRules.quietHoursSummary(nil), "Off")
        let overnight = TeamQuietHoursWindow(startMinute: 22 * 60, endMinute: 7 * 60, timezone: "America/New_York")
        XCTAssertEqual(TeamAlertRules.quietHoursSummary(overnight), "22:00–07:00 (America/New_York)")

        XCTAssertEqual(TeamAlertRules.activeScheduleSummary(nil), "Always active")
        let workHours = TeamActiveSchedule(days: 31, startMinute: 9 * 60, endMinute: 17 * 60, timezone: "America/New_York")
        XCTAssertEqual(TeamAlertRules.activeScheduleSummary(workHours), "Weekdays, 09:00–17:00 (America/New_York)")
    }

    func test_windowAndActiveScheduleValidation() {
        XCTAssertNil(TeamAlertRules.validateWindow(startMinute: 22 * 60, endMinute: 7 * 60, timezone: "America/New_York"))
        XCTAssertNil(TeamAlertRules.validateWindow(startMinute: 9 * 60, endMinute: 17 * 60, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateWindow(startMinute: 540, endMinute: 540, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateWindow(startMinute: -1, endMinute: 540, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateWindow(startMinute: 0, endMinute: 1440, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateWindow(startMinute: 540, endMinute: 1020, timezone: "Mars/Olympus"))
        XCTAssertNotNil(TeamAlertRules.validateWindow(startMinute: 540, endMinute: 1020, timezone: ""))

        XCTAssertNil(TeamAlertRules.validateActiveSchedule(days: 31, startMinute: 540, endMinute: 1020, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateActiveSchedule(days: 0, startMinute: 540, endMinute: 1020, timezone: "UTC"))
        XCTAssertNotNil(TeamAlertRules.validateActiveSchedule(days: 128, startMinute: 540, endMinute: 1020, timezone: "UTC"))
    }

    // MARK: - 15-Minute Batching & Rule Active Hours

    func test_min15FrequencyAndRuleActiveScheduleParsingSerializationAndSentences() throws {
        XCTAssertEqual(NotificationFrequency(rawValue: "min_15"), .min15)
        XCTAssertEqual(NotificationFrequency.min15.title, "Every 15 minutes")
        XCTAssertEqual(NotificationFrequency.min15.sentence,
                       "The first new story arrives at once, then one summary every 15 minutes.")
        XCTAssertEqual(TeamNotifyRules.limitSentence(TeamNotifyEstimate.Limit(limit: "frequency", value: "min_15")),
                       "Sending a summary every 15 minutes keeps it down.")

        let ruleJSON: [String: Any] = [
            "rule_id": 7,
            "place": ["kind": "folder", "folder_id": 11, "folder_path": ["Alerts"]],
            "trigger": "every",
            "audience": "everyone",
            "user_ids": [Int](),
            "phone": true,
            "browser": false,
            "email": false,
            "frequency": "min_15",
            "active_schedule": [
                "days": 31,
                "start_minute": 540,
                "end_minute": 1020,
                "timezone": "America/New_York",
            ],
            "required": false,
            "channel_ids": [Int](),
        ]
        let rule = try XCTUnwrap(TeamNotifyRule(json: ruleJSON))
        XCTAssertEqual(rule.frequency, "min_15")
        XCTAssertEqual(rule.activeSchedule, TeamActiveSchedule(days: 31, startMinute: 540, endMinute: 1020, timezone: "America/New_York"))

        let sentences = TeamNotifyRules.ruleSentences(rule, names: { _ in "" })
        XCTAssertTrue(sentences.contains("The first story arrives at once, then one summary every 15 minutes."))
        XCTAssertTrue(sentences.contains("Active Weekdays, 09:00–17:00 (America/New_York)."))

        let listing = try XCTUnwrap(TeamNotifyListing(json: ["code": 1, "rules": [ruleJSON], "limits": [String: Any]()]))
        let banner = TeamNotifyRules.bannerLine(listing, checkup: nil, folderIds: [11], title: "Alerts",
                                                top: "Team", names: { _ in "" }, fmt: TeamNotifyFormats())
        XCTAssertTrue(banner.sentences.contains("Team notifications: every new story, in a summary every 15 minutes."))
        XCTAssertTrue(banner.sentences.contains("Active Weekdays, 09:00–17:00 (America/New_York)."))

        let place = TeamRulePlace(folderId: 11, feedId: nil, title: "Alerts")
        let schedule = TeamActiveSchedule(days: 127, startMinute: 480, endMinute: 1080, timezone: "UTC")
        let setReq = try XCTUnwrap(TeamNotifyRules.ruleRequest(teamId: 1, place: place, rule: rule,
                                                               fields: TeamRuleFields(activeSchedule: schedule)))
        XCTAssertEqual(setReq.path, "/team/notifications/rule")
        XCTAssertEqual(setReq.parameters["active_days"], "127")
        XCTAssertEqual(setReq.parameters["active_start_minute"], "480")
        XCTAssertEqual(setReq.parameters["active_end_minute"], "1080")
        XCTAssertEqual(setReq.parameters["active_timezone"], "UTC")

        let clearReq = try XCTUnwrap(TeamNotifyRules.ruleRequest(teamId: 1, place: place, rule: rule,
                                                                 fields: TeamRuleFields(clearActiveSchedule: true)))
        XCTAssertEqual(clearReq.parameters["active_days"], "")
        XCTAssertEqual(clearReq.parameters["active_start_minute"], "")
        XCTAssertEqual(clearReq.parameters["active_end_minute"], "")
        XCTAssertEqual(clearReq.parameters["active_timezone"], "")

        let entry = try XCTUnwrap(TeamNotifyEntry(json: [
            "rule_id": 7,
            "place": ["kind": "folder", "folder_id": 11, "folder_path": ["Alerts"]],
            "trigger": "every",
            "frequency": "min_15",
            "phone": true,
        ]))
        XCTAssertEqual(TeamNotifyYours.entrySentence(entry, place: "Alerts").text,
                       "Every new story in Alerts, every 15 minutes.")
    }

    // MARK: - Keyword & Spike Alerts Validation & Model

    func test_keywordAlertValidationChecksRegexSpikeBoundsAudienceAndSchedule() {
        var draft = TeamKeywordAlertDraft()
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Empty name should fail")

        draft.name = "Outage watch"
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Empty query should fail")

        draft.query = "service outage"
        XCTAssertNil(TeamAlertRules.validateKeywordAlert(draft: draft))

        draft.isRegex = true
        draft.query = "[unclosed"
        XCTAssertEqual(TeamAlertRules.validateKeywordAlert(draft: draft), "That regular expression isn't valid.")

        draft.query = "outage|downtime"
        XCTAssertNil(TeamAlertRules.validateKeywordAlert(draft: draft))

        draft.spikeEnabled = true
        draft.spikeCount = 1
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike count < 2 rejected")
        draft.spikeCount = 501
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike count > 500 rejected")
        draft.spikeCount = 5
        draft.spikeWindowMinutes = 4
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike window < 5 rejected")
        draft.spikeWindowMinutes = 1441
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike window > 1440 rejected")
        draft.spikeWindowMinutes = 60
        draft.spikeCooldownMinutes = 4
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike cooldown < 5 rejected")
        draft.spikeCooldownMinutes = 1441
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Spike cooldown > 1440 rejected")
        draft.spikeCooldownMinutes = 30
        XCTAssertNil(TeamAlertRules.validateKeywordAlert(draft: draft))

        draft.audience = "chosen"
        draft.userIds = []
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Chosen without userIds rejected")
        draft.userIds = [24]
        XCTAssertNil(TeamAlertRules.validateKeywordAlert(draft: draft))

        draft.activeScheduleEnabled = true
        draft.activeDays = 0
        XCTAssertNotNil(TeamAlertRules.validateKeywordAlert(draft: draft), "Active schedule with 0 days rejected")
        draft.activeDays = 31
        draft.activeStartMinute = 540
        draft.activeEndMinute = 1020
        draft.activeTimezone = "UTC"
        XCTAssertNil(TeamAlertRules.validateKeywordAlert(draft: draft))
    }

    func test_alertsModelLoadsAndSavesQuietHoursSettingsAndKeywordAlerts() throws {
        let requests = Requests()
        let model = TeamAlertsModel(requests: requests)
        model.load(teamId: 5)

        requests.last("/team/quiet_hours")?.done([
            "code": 1,
            "team": ["start_minute": 1320, "end_minute": 420, "timezone": "America/New_York"],
            "personal": NSNull(),
            "can_edit_team": true,
        ])
        XCTAssertEqual(model.quietHours?.team, TeamQuietHoursWindow(startMinute: 1320, endMinute: 420, timezone: "America/New_York"))
        XCTAssertNil(model.quietHours?.personal)
        XCTAssertEqual(model.quietHours?.canEditTeam, true)

        requests.last("/team/alerts/settings")?.done([
            "code": 1,
            "dedup_alerts": true,
            "broken_feed_alerts": true,
            "broken_feed_channel_ids": [12, 18],
            "can_edit": true,
            "broken_feeds": [
                [
                    "id": 91,
                    "feed_id": 440,
                    "feed_title": "Harbor Wire",
                    "reason": "exception",
                    "details": ["hours_failing": 36, "exception_code": 503, "folders": ["Breaking"]],
                    "alerted_at": 1765000000,
                ],
                [
                    "id": 92,
                    "feed_id": 441,
                    "feed_title": "Port Digest",
                    "reason": "silent",
                    "details": ["silent_days": 11, "folders": ["Shipping"]],
                    "alerted_at": 1764900000,
                ],
            ],
        ])
        XCTAssertEqual(model.alertSettings?.brokenFeedChannelIds, [12, 18])
        XCTAssertEqual(model.alertSettings?.brokenFeeds.count, 2)
        XCTAssertEqual(TeamAlertRules.brokenFeedSummary(model.alertSettings!.brokenFeeds[0]),
                       "Failing to fetch for 36h (HTTP 503)")
        XCTAssertEqual(TeamAlertRules.brokenFeedSummary(model.alertSettings!.brokenFeeds[1]),
                       "No new stories for 11 days")

        // Clearing broken_feed_channel_ids sends empty parameter so the server clears the list.
        model.saveAlertSettings(brokenFeedChannelIds: [])
        let settingsPost = try XCTUnwrap(requests.last("/team/alerts/settings"))
        XCTAssertEqual(settingsPost.method, "POST")
        XCTAssertEqual(settingsPost.parameters["broken_feed_channel_ids"], "")

        // Save personal quiet hours and clear team quiet hours.
        model.savePersonalQuietHours(TeamQuietHoursWindow(startMinute: 1380, endMinute: 480, timezone: "UTC"))
        let personalPost = try XCTUnwrap(requests.last("/team/quiet_hours/personal"))
        XCTAssertEqual(personalPost.parameters, ["team_id": "5", "start_minute": "1380", "end_minute": "480", "timezone": "UTC"])
        personalPost.done([
            "code": 1,
            "team": ["start_minute": 1320, "end_minute": 420, "timezone": "America/New_York"],
            "personal": ["start_minute": 1380, "end_minute": 480, "timezone": "UTC"],
            "can_edit_team": true,
        ])
        XCTAssertEqual(model.quietHours?.personal?.startMinute, 1380)

        model.saveTeamQuietHours(nil)
        let clearTeamPost = try XCTUnwrap(requests.last("/team/quiet_hours/team"))
        XCTAssertEqual(clearTeamPost.parameters, ["team_id": "5", "start_minute": "", "end_minute": "", "timezone": ""])

        // Save and delete a keyword/spike alert.
        var draft = TeamKeywordAlertDraft()
        draft.name = "Port strike"
        draft.query = "strike|walkout"
        draft.isRegex = true
        draft.matchFields = ["title", "tags"]
        draft.folderId = 9
        draft.spikeEnabled = true
        draft.spikeCount = 4
        draft.spikeWindowMinutes = 30
        draft.spikeCooldownMinutes = 45
        draft.audience = "on_duty"
        draft.channelIds = [31]
        draft.activeScheduleEnabled = true
        draft.activeDays = 31
        draft.activeStartMinute = 540
        draft.activeEndMinute = 1020
        draft.activeTimezone = "America/New_York"

        model.saveKeywordAlert(draft)
        let savePost = try XCTUnwrap(requests.last("/team/keyword_alerts/save"))
        XCTAssertEqual(savePost.parameters["name"], "Port strike")
        XCTAssertEqual(savePost.parameters["is_regex"], "1")
        XCTAssertEqual(savePost.parameters["spike_count"], "4")
        XCTAssertEqual(savePost.parameters["spike_window_minutes"], "30")
        XCTAssertEqual(savePost.parameters["active_days"], "31")
        XCTAssertEqual(savePost.lists["match_fields"], ["title", "tags"])
        XCTAssertEqual(savePost.lists["channel_ids"], ["31"])

        let savedJSON: [String: Any] = [
            "id": 77,
            "name": "Port strike",
            "query": "strike|walkout",
            "is_regex": true,
            "match_fields": ["title", "tags"],
            "folder_id": 9,
            "folder_title": "Labor",
            "enabled": true,
            "spike_count": 4,
            "spike_window_minutes": 30,
            "spike_cooldown_minutes": 45,
            "audience": "on_duty",
            "user_ids": [Int](),
            "phone": true,
            "browser": true,
            "email": false,
            "channel_ids": [31],
            "active_schedule": ["days": 31, "start_minute": 540, "end_minute": 1020, "timezone": "America/New_York"],
        ]
        savePost.done(["code": 1, "alert": savedJSON, "alerts": [savedJSON]])
        XCTAssertEqual(model.keywordAlerts.count, 1)
        let parsed = try XCTUnwrap(model.keywordAlerts.first)
        XCTAssertTrue(parsed.isSpike)
        XCTAssertEqual(TeamAlertRules.keywordAlertSummary(parsed),
                       "Regex in Title, Tags · Spike: 4+ stories in 30 min · Labor · Weekdays, 09:00–17:00 (America/New_York)")

        model.deleteKeywordAlert(alertId: 77)
        let deletePost = try XCTUnwrap(requests.last("/team/keyword_alerts/delete"))
        XCTAssertEqual(deletePost.parameters, ["team_id": "5", "alert_id": "77"])
        deletePost.done(["code": 1, "alerts": [Any]()])
        XCTAssertTrue(model.keywordAlerts.isEmpty)
    }

    // MARK: - Provider Channels

    func test_providerMetadataValidationRequestsAndChannelParsing() throws {
        XCTAssertTrue(TeamAlertRules.providerMetadata(.pagerduty).isCritical)
        XCTAssertTrue(TeamAlertRules.providerMetadata(.opsgenie).isCritical)
        XCTAssertFalse(TeamAlertRules.providerMetadata(.discord).isCritical)
        XCTAssertFalse(TeamAlertRules.providerMetadata(.telegram).isCritical)
        XCTAssertFalse(TeamAlertRules.providerMetadata(.googleChat).isCritical)
        XCTAssertFalse(TeamAlertRules.providerMetadata(.emailList).isCritical)
        XCTAssertNotNil(TeamAlertRules.providerMetadata(.emailList).verificationNote)

        var discord = TeamAlertProviderDraft(kind: .discord)
        discord.name = "Newsroom Discord"
        discord.address = "https://example.com/hook"
        XCTAssertNotNil(TeamAlertRules.validateProvider(draft: discord))
        discord.address = "https://discord.com/api/webhooks/12345/abcdef"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: discord))
        XCTAssertEqual(TeamAlertRules.connectProviderChannelRequest(teamId: 1, draft: discord).parameters,
                       ["team_id": "1", "kind": "discord", "name": "Newsroom Discord", "address": "https://discord.com/api/webhooks/12345/abcdef"])

        var telegram = TeamAlertProviderDraft(kind: .telegram)
        telegram.name = "Desk Telegram"
        telegram.botToken = "invalid-token"
        telegram.chatId = "bad chat"
        XCTAssertNotNil(TeamAlertRules.validateProvider(draft: telegram))
        telegram.botToken = "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"
        telegram.chatId = "-100998877"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: telegram))
        XCTAssertEqual(TeamAlertRules.connectProviderChannelRequest(teamId: 1, draft: telegram).parameters["chat_id"], "-100998877")

        var gchat = TeamAlertProviderDraft(kind: .googleChat)
        gchat.name = "Editorial Space"
        gchat.address = "https://chat.googleapis.com/v1/spaces/AAA/messages?key=k"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: gchat))

        var pagerduty = TeamAlertProviderDraft(kind: .pagerduty)
        pagerduty.name = "On-Call PD"
        pagerduty.routingKey = "short"
        XCTAssertNotNil(TeamAlertRules.validateProvider(draft: pagerduty))
        pagerduty.routingKey = "0123456789abcdef0123456789abcdef"
        pagerduty.severity = "critical"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: pagerduty))
        let pdReq = TeamAlertRules.connectProviderChannelRequest(teamId: 1, draft: pagerduty)
        XCTAssertEqual(pdReq.parameters["severity"], "critical")
        XCTAssertEqual(pdReq.parameters["routing_key"], "0123456789abcdef0123456789abcdef")

        var opsgenie = TeamAlertProviderDraft(kind: .opsgenie)
        opsgenie.name = "EU Ops"
        opsgenie.apiKey = "abcdef0123456789abcdef0123456789"
        opsgenie.region = "eu"
        opsgenie.priority = "P1"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: opsgenie))
        let ogReq = TeamAlertRules.connectProviderChannelRequest(teamId: 1, draft: opsgenie)
        XCTAssertEqual(ogReq.parameters["region"], "eu")
        XCTAssertEqual(ogReq.parameters["priority"], "P1")

        var emailList = TeamAlertProviderDraft(kind: .emailList)
        emailList.name = "Editors list"
        emailList.email = "not-an-email"
        XCTAssertNotNil(TeamAlertRules.validateProvider(draft: emailList))
        emailList.email = "editors@newsroom.example.com"
        XCTAssertNil(TeamAlertRules.validateProvider(draft: emailList))
        XCTAssertEqual(TeamAlertRules.connectProviderChannelRequest(teamId: 1, draft: emailList).parameters["email"],
                       "editors@newsroom.example.com")

        // Verify TeamChannel parsing of is_critical, verified, extra_config and action set.
        let listJSON: [String: Any] = [
            "code": 1,
            "can_change": true,
            "slack_available": false,
            "workspaces": [Any](),
            "channels": [
                [
                    "channel_id": 50,
                    "kind": "pagerduty",
                    "name": "On-Call PD",
                    "status": "active",
                    "is_critical": true,
                    "verified": true,
                    "extra_config": ["severity": "critical"],
                    "rules": [Any](),
                ],
                [
                    "channel_id": 51,
                    "kind": "email_list",
                    "name": "Editors",
                    "status": "active",
                    "is_critical": false,
                    "verified": false,
                    "extra_config": ["verified": false, "unsubscribed": false],
                    "rules": [Any](),
                ],
            ],
        ]
        let list = try XCTUnwrap(TeamChannelList(json: listJSON))
        let pd = try XCTUnwrap(list.channel(50))
        XCTAssertTrue(pd.isCritical)
        XCTAssertTrue(pd.verified)
        XCTAssertEqual(pd.providerSeverity, "critical")
        XCTAssertEqual(TeamAlertRules.providerConfigSummary(pd), "PagerDuty · Critical")
        let pdActions = TeamChannelRules.actions(pd, list: list)
        XCTAssertTrue(pdActions.test && pdActions.rename && pdActions.chooseFolders && pdActions.remove)
        XCTAssertFalse(pdActions.reconnect || pdActions.roll, "Non-webhook provider channels do not offer webhook reconnect/roll")

        let el = try XCTUnwrap(list.channel(51))
        XCTAssertFalse(el.isCritical)
        XCTAssertTrue(el.isUnverifiedEmailList)
    }

    func test_ruleEditorPickActiveScheduleAndChannelsModelConnectProvider() throws {
        let requests = Requests()
        let notify = TeamNotifyModel(requests: requests, viewerId: 24, defaults: defaults)
        let rules = TeamRuleEditorModel(notify: notify, requests: requests)
        let dialog = TeamDialogModel(tab: .notifications, viewer: TeamDialogViewer(userId: 24, username: "devon"), requests: requests)
        dialog.reload()
        requests.last("/team/")?.done([
            "code": 1,
            "team": [
                "id": 1,
                "name": "Harbor Dispatch",
                "plan": "team",
                "status": "active",
                "role": "owner",
                "members": [["user_id": 24, "username": "devon", "role": "owner"]],
            ],
        ])
        rules.dialog = dialog
        let place = TeamRulePlace(folderId: 11, feedId: nil, title: "Alerts")
        let initialRule: [String: Any] = [
            "rule_id": 7,
            "place": ["kind": "folder", "folder_id": 11, "folder_path": ["Alerts"]],
            "trigger": "every",
            "audience": "everyone",
            "user_ids": [Int](),
            "phone": true,
            "browser": false,
            "email": false,
            "frequency": "immediately",
            "required": false,
            "channel_ids": [Int](),
        ]
        notify.load(teamId: 1)
        requests.last("/team/notifications")?.done(["code": 1, "rules": [initialRule], "limits": [String: Any]()])
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
        requests.last("/team/channels")?.done(["code": 1, "channels": [Any](), "can_change": true, "slack_available": false, "workspaces": [Any]()])

        let schedule = TeamActiveSchedule(days: 31, startMinute: 540, endMinute: 1020, timezone: "America/New_York")
        rules.pickActiveSchedule(place, schedule)
        XCTAssertEqual(rules.shown(place)?.activeSchedule, schedule, "Optimistically shows pending active schedule")
        let saveReq = try XCTUnwrap(requests.last("/team/notifications/rule"))
        XCTAssertEqual(saveReq.parameters["active_days"], "31")
        XCTAssertEqual(saveReq.parameters["active_start_minute"], "540")
        XCTAssertEqual(saveReq.parameters["active_end_minute"], "1020")
        XCTAssertEqual(saveReq.parameters["active_timezone"], "America/New_York")
        var withSchedule = initialRule
        withSchedule["active_schedule"] = ["days": 31, "start_minute": 540, "end_minute": 1020, "timezone": "America/New_York"]
        saveReq.done(["code": 1, "rule_id": 7, "rules": [withSchedule], "limits": [String: Any]()])
        XCTAssertEqual(rules.savedRule(place)?.activeSchedule, schedule)

        rules.pickActiveSchedule(place, nil)
        let clearReq = try XCTUnwrap(requests.last("/team/notifications/rule"))
        XCTAssertEqual(clearReq.parameters["active_start_minute"], "")
        XCTAssertEqual(clearReq.parameters["active_end_minute"], "")
        clearReq.done(["code": 1, "rule_id": 7, "rules": [initialRule], "limits": [String: Any]()])
        XCTAssertNil(rules.savedRule(place)?.activeSchedule)

        // Connect provider channel through TeamChannelsModel
        let channels = TeamChannelsModel(notify: notify, requests: requests)
        var pdDraft = TeamAlertProviderDraft(kind: .pagerduty)
        pdDraft.name = "Incident PD"
        pdDraft.routingKey = "0123456789abcdef0123456789abcdef"
        pdDraft.severity = "critical"
        var connectErr: String? = "unset"
        channels.connectProvider(pdDraft) { err in connectErr = err }
        let providerReq = try XCTUnwrap(requests.last("/team/channels/provider"))
        XCTAssertEqual(providerReq.parameters["kind"], "pagerduty")
        XCTAssertEqual(providerReq.parameters["name"], "Incident PD")
        XCTAssertEqual(providerReq.parameters["severity"], "critical")
        providerReq.done([
            "code": 1,
            "channel_id": 88,
            "can_change": true,
            "slack_available": false,
            "workspaces": [Any](),
            "channels": [[
                "channel_id": 88,
                "kind": "pagerduty",
                "name": "Incident PD",
                "status": "active",
                "is_critical": true,
                "verified": true,
                "extra_config": ["severity": "critical"],
                "rules": [Any](),
            ]],
        ])
        XCTAssertNil(connectErr)
        XCTAssertEqual(notify.channels?.channel(88)?.isCritical, true)
    }

    // MARK: - Delivery Log & Replay

    func test_deliveryLogParsingStatusMappingAndReplayModel() throws {
        let requests = Requests()
        let model = TeamChannelDeliveriesModel(requests: requests)

        model.load(teamId: 1, channelId: 50)
        let getReq = try XCTUnwrap(requests.last("/team/channels/deliveries"))
        XCTAssertEqual(getReq.parameters, ["team_id": "1", "channel_id": "50"])

        let row1: [String: Any] = [
            "id": 101,
            "delivery_id": "msg_aaa",
            "event": "story",
            "outcome": "http_502",
            "http_status": 502,
            "attempt": 3,
            "duration_ms": 420,
            "story_hash": "12:abc",
            "rule_id": 7,
            "summary": "Harbor bridge closes overnight",
            "can_replay": true,
            "at": 1765001000,
        ]
        let row2: [String: Any] = [
            "id": 100,
            "delivery_id": "msg_bbb",
            "event": "test",
            "outcome": "accepted",
            "http_status": 200,
            "attempt": 1,
            "duration_ms": 88,
            "story_hash": "",
            "summary": "Test post",
            "can_replay": false,
            "at": 1765000000,
        ]
        getReq.done(["code": 1, "deliveries": [row1, row2]])
        XCTAssertEqual(model.deliveries.count, 2)
        XCTAssertEqual(TeamAlertRules.deliveryStatus(model.deliveries[0]), TeamDeliveryStatusInfo(label: "HTTP 502", tone: .bad))
        XCTAssertEqual(TeamAlertRules.deliveryStatus(model.deliveries[1]), TeamDeliveryStatusInfo(label: "Delivered", tone: .good))
        XCTAssertEqual(TeamAlertRules.deliveryStatus(TeamChannelDelivery(id: 1, deliveryId: "x", event: "story", outcome: "unverified")).tone, .wait)
        XCTAssertEqual(TeamAlertRules.deliveryStatus(TeamChannelDelivery(id: 2, deliveryId: "y", event: "story", outcome: "unreachable")).tone, .bad)

        model.replay(teamId: 1, channelId: 50, deliveryId: 101)
        let replayReq = try XCTUnwrap(requests.last("/team/channels/deliveries/replay"))
        XCTAssertEqual(replayReq.parameters, ["team_id": "1", "channel_id": "50", "delivery_id": "101"])
        let replayed: [String: Any] = [
            "id": 102,
            "delivery_id": "msg_ccc",
            "event": "replay",
            "outcome": "accepted",
            "http_status": 200,
            "attempt": 1,
            "duration_ms": 95,
            "summary": "Replay: Harbor bridge closes overnight",
            "can_replay": true,
            "at": 1765002000,
        ]
        replayReq.done(["code": 1, "delivery": replayed, "deliveries": [replayed, row1, row2]])
        XCTAssertEqual(model.deliveries.count, 3)
        XCTAssertEqual(model.deliveries.first?.id, 102)
        XCTAssertEqual(model.deliveries.first?.event, "replay")
        XCTAssertEqual(model.replayStatus, "Replayed: Delivered")
    }

    // MARK: - Notice Copy

    func test_noticeCopyHandlesKeywordSpikeAndBrokenFeedKinds() throws {
        let kw = try XCTUnwrap(TeamAlertRules.noticeCopy(
            kind: "keyword_alert",
            text: nil,
            extra: ["alert_name": "Grid outage"],
            storyTitle: "Substation offline in north district",
            hasStory: true
        ))
        XCTAssertEqual(kw.title, "Keyword alert: Grid outage")
        XCTAssertEqual(kw.body, "Substation offline in north district")
        XCTAssertEqual(kw.actionLabel, "Open story")

        let spike = try XCTUnwrap(TeamAlertRules.noticeCopy(
            kind: "spike_alert",
            text: nil,
            extra: ["alert_name": "Port strike", "count": 8, "window_minutes": 30],
            storyTitle: "Dockworkers walk out",
            hasStory: true
        ))
        XCTAssertEqual(spike.title, "Spike on Port strike (8 stories in 30 min)")
        XCTAssertEqual(spike.body, "Dockworkers walk out")

        let failing = try XCTUnwrap(TeamAlertRules.noticeCopy(
            kind: "broken_feed",
            text: "Harbor Wire has been failing to fetch for 24h",
            extra: ["feed_title": "Harbor Wire", "reason": "exception"],
            storyTitle: nil,
            hasStory: false
        ))
        XCTAssertEqual(failing.title, "Harbor Wire is failing to fetch")
        XCTAssertEqual(failing.body, "Harbor Wire has been failing to fetch for 24h")
        XCTAssertEqual(failing.actionLabel, "Open folder")

        let silent = try XCTUnwrap(TeamAlertRules.noticeCopy(
            kind: "broken_feed",
            text: nil,
            extra: ["feed_title": "Port Digest", "reason": "silent"],
            storyTitle: nil,
            hasStory: false
        ))
        XCTAssertEqual(silent.title, "Port Digest has gone quiet")
        XCTAssertEqual(silent.body, "Check this feed in your team folders.")

        XCTAssertNil(TeamAlertRules.noticeCopy(kind: "mention", text: nil, extra: [:], storyTitle: nil, hasStory: true))
    }
}
