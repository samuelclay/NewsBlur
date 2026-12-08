import XCTest

@testable import NewsBlur

/// TeamChannelsTests.swift checks what anyone on a team does to the team's channels from the Notifications tab
/// (TeamChannelActions.swift TeamChannelRules and TeamChannelsModel): which actions a row offers, a webhook's signing
/// secret held only by its sheet, refusals kept where the web keeps them, the question before a channel goes, what a
/// removal reads again, a test post read again until it shows and never after the tab is left, and "Which folders post
/// here?". The rules are the web's (media/js/newsblur/common/team_channels.js, node/tests/team_channels.test.js).
/// Payloads have the shapes apps/team/views.py sends (the client contract, section 10). No request leaves the test.
@MainActor final class Test_TeamChannels: XCTestCase {
    private var previousLanguage: Any?
    private var defaults: UserDefaults!
    private let suite = "Test_TeamChannels"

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

        /// The HTTP status the next answer with no JSON comes with, as the app's connection tells it.
        var status: Int?

        func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, lists: [:]) { [unowned self] response in
                done(response, response == nil ? self.status : nil)
            })
        }

        func last(_ path: String) -> Sent? { sent.last { $0.path == path } }
        func count(_ path: String) -> Int { sent.filter { $0.path == path }.count }
    }

    // MARK: - Answers

    private func folderPlace(_ id: Int, _ title: String) -> [String: Any] {
        ["kind": "folder", "folder_id": id, "folder_path": [title]]
    }

    private let bayport: [String: Any] = ["kind": "site", "feed_id": 4512, "feed_title": "Bayport Ledger", "folder_ids": [33]]

    private func channelJSON(_ id: Int, _ kind: String, _ name: String, status: String = "active", reason: String? = nil,
                             lastPost: [String: Any]? = nil, rules: [[String: Any]] = [], workspaceId: Int? = nil) -> [String: Any] {
        ["channel_id": id, "kind": kind, "name": name, "address_hint": "", "status": status, "paused_reason": reason ?? NSNull(),
         "paused_date": NSNull(), "failures": 0, "failing_since": NSNull(), "last_post": lastPost ?? NSNull(),
         "last_accepted_date": NSNull(), "connected_by": ["user_id": 24, "username": "devon"], "connected_date": "2026-11-28T10:00:00Z",
         "changed_by": NSNull(), "changed_date": NSNull(), "rules": rules, "workspace_id": workspaceId ?? NSNull(),
         "is_private": kind == "slack" ? false : NSNull()]
    }

    /// The team's channels: a working webhook Courts and City Hall post to, a paused one Bayport Ledger's rule posts
    /// only to, a working Slack channel and one of a workspace Slack removed NewsBlur from.
    private func listJSON(canChange: Bool = true, newsroomLastPost: [String: Any]? = nil, extra: [String: Any] = [:]) -> [String: Any] {
        let newsroom = channelJSON(31, "webhook", "Newsroom wall",
                                   lastPost: newsroomLastPost ?? ["event": "story", "outcome": "accepted", "date": "2026-12-06T20:00:00Z"],
                                   rules: [["rule_id": 12, "place": folderPlace(31, "Courts"), "goes_with_channel": false],
                                           ["rule_id": 15, "place": folderPlace(32, "City Hall"), "goes_with_channel": false]])
        let lobby = channelJSON(33, "webhook", "Lobby screen", status: "paused", reason: "gone",
                                rules: [["rule_id": 19, "place": bayport, "goes_with_channel": true],
                                        ["rule_id": 21, "place": NSNull(), "goes_with_channel": false]])
        let courts = channelJSON(32, "slack", "#courts-alerts", rules: [], workspaceId: 4)
        let legal = channelJSON(36, "slack", "#legal-desk", status: "paused", reason: "revoked", workspaceId: 5)
        return ["code": 1, "channels": [newsroom, lobby, courts, legal], "channels_limit": 20, "can_change": canChange,
                "slack_available": true,
                "workspaces": [["workspace_id": 4, "name": "Harbor Dispatch", "status": "working", "connected_by": NSNull(),
                                "connected_date": NSNull(), "revoked_date": NSNull(), "channel_ids": [32]],
                               ["workspace_id": 5, "name": "Night Shift", "status": "revoked", "connected_by": NSNull(),
                                "connected_date": NSNull(), "revoked_date": NSNull(), "channel_ids": [36]]]]
            .merging(extra) { $1 }
    }

    private func ruleJSON(_ id: Int, _ place: [String: Any], trigger: String = "every", phone: Bool = false, browser: Bool = false,
                          email: Bool = false, channelIds: [Int] = []) -> [String: Any] {
        ["rule_id": id, "place": place, "trigger": trigger, "audience": "everyone", "user_ids": [Int](), "phone": phone,
         "browser": browser, "email": email, "frequency": "immediately", "required": false, "required_by": NSNull(),
         "required_date": NSNull(), "set_by": NSNull(), "set_date": NSNull(), "changed_by": NSNull(), "changed_date": NSNull(),
         "channel_ids": channelIds, "reaches_you": true, "choice": NSNull()]
    }

    /// Courts reaches teammates and posts to Newsroom wall; City Hall too; Bayport Ledger only posts to Lobby screen;
    /// Schools is Off.
    private func listingJSON() -> [String: Any] {
        ["code": 1, "rules": [ruleJSON(12, folderPlace(31, "Courts"), phone: true, channelIds: [31]),
                              ruleJSON(15, folderPlace(32, "City Hall"), email: true, channelIds: [31]),
                              ruleJSON(19, bayport, channelIds: [33]),
                              ruleJSON(23, folderPlace(34, "Schools"), trigger: "off")],
         "limits": [String: Any](), "limits_changed_by": NSNull(), "limits_changed_date": NSNull(), "can_set_limits": false]
    }

    /// The Notifications tab read for team 1, with the channel list, and the channels' model whose delayed work the
    /// test runs itself.
    private func loaded(_ list: [String: Any]? = nil) -> (Requests, TeamNotifyModel, TeamChannelsModel, Box) {
        let requests = Requests()
        let notify = TeamNotifyModel(requests: requests, viewerId: 23, defaults: defaults)
        notify.clock = { TeamDialogDates.parse("2026-12-06T12:00:00Z")! }
        let model = TeamChannelsModel(notify: notify, requests: requests)
        let box = Box()
        model.schedule = { _, work in box.work.append(work) }
        model.copy = { _ in }
        notify.load(teamId: 1)
        requests.last("/team/notifications")?.done(listingJSON())
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
        requests.last("/team/channels")?.done(list ?? listJSON())
        return (requests, notify, model, box)
    }

    /// The delayed work the model asked for, run by the test.
    private final class Box {
        var work: [() -> Void] = []

        @MainActor func runAll() {
            let now = work
            work = []
            for item in now { item() }
        }
    }

    private func channel(_ model: TeamChannelsModel, _ id: Int) -> TeamChannel { model.list!.channel(id)! }

    // MARK: - A row's actions

    /// Failures: a teammate lacks an action, or a lapsed team gets more than Remove. Every role sees the same actions
    /// (the list carries no role); a webhook is tested, renamed, reconnected, rolled and has folders chosen; a paused
    /// one offers Try again instead of a test; a Slack channel is never reconnected or rolled; a channel of a revoked
    /// workspace is mended by Reconnect Slack alone; a lapsed team offers only Remove.
    func test_eachRowOffersTheWebsActionsForItsKindAndState_andALapsedTeamOnlyRemove() {
        let list = TeamChannelList(json: listJSON())!
        let working = TeamChannelRules.actions(list.channel(31)!, list: list)
        XCTAssertEqual(working, TeamChannelActionSet(test: true, tryAgain: false, rename: true, reconnect: true, roll: true,
                                                     chooseFolders: true, remove: true, blocked: false))
        let paused = TeamChannelRules.actions(list.channel(33)!, list: list)
        XCTAssertFalse(paused.test)
        XCTAssertTrue(paused.tryAgain)
        XCTAssertEqual(TeamChannelRules.mends(list.channel(33)!, workspace: nil), .tryAgain)
        let slack = TeamChannelRules.actions(list.channel(32)!, list: list)
        XCTAssertTrue(slack.test && slack.rename && slack.chooseFolders && slack.remove)
        XCTAssertFalse(slack.reconnect || slack.roll)
        let revoked = list.channel(36)!
        XCTAssertTrue(TeamChannelRules.actions(revoked, list: list).blocked)
        XCTAssertEqual(TeamChannelRules.mends(revoked, workspace: list.workspace(of: revoked)), .reconnectSlack)

        let lapsed = TeamChannelList(json: listJSON(canChange: false))!
        for channel in lapsed.channels {
            XCTAssertEqual(TeamChannelRules.actions(channel, list: lapsed), TeamChannelActionSet(), channel.name)
        }
    }

    // MARK: - A webhook and its secret

    /// Failures: the secret is kept after its sheet closes or the tab is left, or read from a list; a refusal shows
    /// under the wrong field or loses what was typed. The secret is shown by the sheet that follows the connect, and only
    /// there; Done and leaving the tab take it away; a rolled secret is shown the same way, once its question is
    /// answered.
    func test_aWebhooksSecretIsHeldOnlyByItsSheet_andEachRefusalShowsUnderItsFieldWithWhatWasTypedKept() {
        let (requests, notify, model, _) = loaded()
        model.openAdd()
        XCTAssertEqual(model.sheet, .add)
        model.openWebhook()
        XCTAssertEqual(model.sheet, .webhook)
        model.nameDraft = "Ops"
        model.addressDraft = "https://hooks.example.org/ops"
        model.createWebhook()
        let connect = requests.last("/team/channels/webhook")!
        XCTAssertEqual(connect.parameters, ["team_id": "1", "name": "Ops", "address": "https://hooks.example.org/ops"])
        connect.done(["code": -1, "reason": "address_not_public", "message": "NewsBlur can't reach that address on the public internet."])
        XCTAssertEqual(model.error("webhook:address"), "NewsBlur can't reach that address on the public internet.")
        XCTAssertNil(model.error("webhook:name"))
        XCTAssertEqual(model.addressDraft, "https://hooks.example.org/ops")
        XCTAssertEqual(model.nameDraft, "Ops")

        model.createWebhook()
        requests.last("/team/channels/webhook")!.done(["code": -1, "reason": "invalid_channel_name", "message": "Give the channel a name of up to 80 characters."])
        XCTAssertEqual(model.error("webhook:name"), "Give the channel a name of up to 80 characters.")
        XCTAssertNil(model.error("webhook:address"), "a field's refusal goes when the form is sent again")
        model.createWebhook()
        requests.last("/team/channels/webhook")!.done(["code": -1, "reason": "too_many_channels", "message": "A team can connect up to 20 channels."])
        XCTAssertEqual(model.error("webhook"), "A team can connect up to 20 channels.")

        var made = listJSON()
        made["channels"] = (made["channels"] as! [Any]) + [channelJSON(60, "webhook", "Ops")]
        model.createWebhook()
        requests.last("/team/channels/webhook")!.done(made.merging(["channel_id": 60, "secret": "example-signing-secret-one"]) { $1 })
        XCTAssertEqual(model.sheet, .secret(TeamChannelSecret(channelId: 60, name: "Ops", secret: "example-signing-secret-one", rolled: false)))
        XCTAssertEqual(model.nameDraft, "")
        XCTAssertNotNil(notify.channels?.channel(60))
        model.closeSheet()
        XCTAssertNil(model.sheet)

        model.askRoll(31)
        XCTAssertNil(requests.last("/team/channels/roll_secret"), "nothing is rolled before its question is answered")
        model.roll(31)
        requests.last("/team/channels/roll_secret")!.done(listJSON().merging(["secret": "example-signing-secret-two"]) { $1 })
        XCTAssertEqual(model.sheet, .secret(TeamChannelSecret(channelId: 31, name: "Newsroom wall", secret: "example-signing-secret-two", rolled: true)))
        model.tabLeft()
        XCTAssertNil(model.sheet, "leaving the tab takes the secret away")

        // A list read meanwhile that carried a secret would never show one.
        notify.takeChannels(TeamChannelList(json: listJSON(extra: ["secret": "example-signing-secret-three"]))!)
        XCTAssertNil(model.sheet)
    }

    /// Failures: a refused rename leaves a name that wasn't saved in its field; a refused address loses what was typed.
    func test_aRefusedRenamePutsTheSavedNameBack_andARefusedAddressKeepsWhatWasTyped() {
        let (requests, _, model, _) = loaded()
        model.startRename(31)
        XCTAssertEqual(model.editDraft, "Newsroom wall")
        model.editDraft = "   "
        model.saveEdit()
        XCTAssertEqual(requests.last("/team/channels/rename")?.parameters, ["team_id": "1", "channel_id": "31", "name": "   "])
        requests.last("/team/channels/rename")!.done(["code": -1, "reason": "invalid_channel_name", "message": "Give the channel a name of up to 80 characters."])
        XCTAssertEqual(model.editing, .rename(31))
        XCTAssertEqual(model.editDraft, "Newsroom wall")
        XCTAssertEqual(model.error(TeamChannelsModel.key(31)), "Give the channel a name of up to 80 characters.")

        model.startReconnect(31)
        XCTAssertEqual(model.editDraft, "", "no address is ever shown back")
        model.editDraft = "http://hooks.example.org/new"
        model.saveEdit()
        requests.last("/team/channels/reconnect")!.done(["code": -1, "reason": "invalid_address", "message": "Paste the webhook's full https address."])
        XCTAssertEqual(model.editing, .reconnect(31))
        XCTAssertEqual(model.editDraft, "http://hooks.example.org/new")
        XCTAssertEqual(model.error(TeamChannelsModel.key(31)), "Paste the webhook's full https address.")
    }

    // MARK: - Removing

    /// Failures: the question sends before Remove, names nothing, or misses a rule that goes; a removal leaves the tab's
    /// rules, the feeds' settings or the banners stale. The question names the places posting there and the rule that
    /// only posted there; Remove sends; its answer reads the rules and the feeds' settings again and drops the banners'.
    func test_theRemoveQuestionNamesWhatStopsAndWhatGoes_andTheAnswerReadsTheRulesAndTheFeedsSettingsAgain() {
        let (requests, notify, model, _) = loaded()
        var laid: [String: Any]?
        var dropped = 0
        model.takeFeedNotifications = { laid = $0 }
        model.rulesChanged = { dropped += 1 }

        model.askRemove(33)
        XCTAssertNil(requests.last("/team/channels/remove"), "nothing is sent before Remove is pressed")
        let question = model.removeQuestion(channel(model, 33), top: "Harbor Dispatch")!
        XCTAssertEqual(question.question, "Remove Lobby screen?")
        XCTAssertEqual(question.detail, "Bayport Ledger and 1 place you don't get post their stories there, and stop. "
                       + "Bayport Ledger's rule only posted to Lobby screen, so it goes too. Anyone on the team can add the channel again.")
        XCTAssertEqual(question.button, "Remove Lobby screen")
        let none = model.removeQuestion(channel(model, 32), top: "Harbor Dispatch")!
        XCTAssertEqual(none.detail, "No folder posts there. Anyone on the team can add the channel again.")

        model.remove(32)
        XCTAssertNil(requests.last("/team/channels/remove"), "only the channel asked about is removed")
        let readsBefore = requests.count("/team/notifications")
        model.remove(33)
        let remove = requests.last("/team/channels/remove")!
        XCTAssertEqual(remove.parameters, ["team_id": "1", "channel_id": "33"])
        var after = listJSON()
        after["channels"] = (after["channels"] as! [[String: Any]]).filter { ($0["channel_id"] as? Int) != 33 }
        remove.done(after)
        XCTAssertNil(model.asking)
        XCTAssertNil(notify.channels?.channel(33))
        XCTAssertEqual(requests.count("/team/notifications"), readsBefore + 1, "the tab's rules are read again")
        XCTAssertEqual(dropped, 1, "the banners read the rules again")
        let feeds = requests.last(TeamChannelRules.feedNotificationsPath)!
        XCTAssertEqual(feeds.method, "GET")
        feeds.done(["4512": ["notification_own": false, "team_notifications": [Any]()]])
        XCTAssertNotNil(laid?["4512"])
    }

    // MARK: - A test post

    /// Failures: reading again never stops, stops before the outcome shows, or goes on once the tab is left; too soon
    /// doesn't say when to try again. The list is read every 2 seconds until the channel's last post is a test newer
    /// than the one the row showed, then the outcome shows; after 15 reads the row says it hasn't shown up yet.
    func test_aTestPostIsReadAgainUntilItShows_atMost15Times_andNeverOnceTheTabIsLeft() {
        let before: [String: Any] = ["event": "test", "outcome": "accepted", "date": "2026-12-06T11:00:00Z"]
        let (requests, _, model, box) = loaded(listJSON(newsroomLastPost: before))
        model.sendTest(31)
        requests.last("/team/channels/test")!.done(listJSON(newsroomLastPost: before))
        XCTAssertEqual(model.tests[31]?.state, .sending, "the test the row already showed is not this one")
        let reads = requests.count("/team/channels")
        box.runAll()
        requests.last("/team/channels")!.done(listJSON(newsroomLastPost: before))
        XCTAssertEqual(model.tests[31]?.state, .sending)
        box.runAll()
        let landed: [String: Any] = ["event": "test", "outcome": "http_404", "date": "2026-12-06T12:00:04Z"]
        requests.last("/team/channels")!.done(listJSON(newsroomLastPost: landed))
        XCTAssertEqual(requests.count("/team/channels"), reads + 2)
        XCTAssertEqual(model.tests[31]?.state, .landed)
        let sentences = TeamChannelRules.testSentences(channel(model, 31), workspace: nil,
                                                       fmt: TeamNotifyFormats(timeZone: TimeZone(identifier: "UTC")!,
                                                                              now: TeamDialogDates.parse("2026-12-06T12:01:00Z")!))
        XCTAssertTrue(sentences.first?.hasPrefix("Test post sent today at ") == true)
        XCTAssertEqual(sentences.last, "The address refused it with status 404.")
        XCTAssertTrue(box.work.isEmpty, "nothing is read once it showed")

        // Too soon says when to try again.
        model.sendTest(31)
        requests.last("/team/channels/test")!.done(["code": -1, "reason": "channel_test_too_soon",
                                                    "message": "A test post went to this channel less than a minute ago.",
                                                    "retry_date": "2026-12-06T12:01:00Z"])
        XCTAssertTrue(model.error(TeamChannelsModel.key(31))?.hasPrefix("A test post went to this channel less than a minute ago. Try again at ") == true)

        // A test that never shows is read 15 times, then says so.
        let (requests2, _, model2, box2) = loaded()
        model2.sendTest(31)
        requests2.last("/team/channels/test")!.done(listJSON())
        for _ in 0..<15 {
            box2.runAll()
            requests2.last("/team/channels")!.done(listJSON())
        }
        XCTAssertEqual(model2.tests[31]?.state, .waited)
        XCTAssertTrue(box2.work.isEmpty)

        // Leaving the tab stops reading: work scheduled before reads nothing.
        let (requests3, _, model3, box3) = loaded()
        model3.sendTest(31)
        requests3.last("/team/channels/test")!.done(listJSON())
        let reads3 = requests3.count("/team/channels")
        model3.tabLeft()
        box3.runAll()
        XCTAssertEqual(requests3.count("/team/channels"), reads3)
    }

    // MARK: - Which folders post here

    /// Failures: a folder's chip makes a rule with a way of sending nobody asked for, lets an Off rule's folder be
    /// chosen, or leaves behind a rule that sends to nobody and posts nowhere. A folder with no rule gets "Every new
    /// story" sent to no teammate and posted only here; a folder with a rule gains or loses the channel in its whole
    /// list; clearing the last channel of a rule that sends to nobody removes it; an Off rule changes nothing.
    func test_choosingAFolderMakesARuleThatOnlyPostsThere_andClearingOneThatPostsNowhereElseRemovesIt() {
        let list = TeamChannelList(json: listJSON())!
        let rules = TeamNotifyListing(json: listingJSON())!.rules
        let courts = rules.first { $0.ruleId == 12 }!
        let bayport = rules.first { $0.ruleId == 19 }!
        let schools = rules.first { $0.ruleId == 23 }!
        XCTAssertEqual(TeamChannelRules.folderPostChange(nil, channelId: 33, on: true, list: list),
                       .save(TeamRuleFields(trigger: "every", phone: false, browser: false, email: false, channelIds: [33])))
        XCTAssertEqual(TeamChannelRules.folderPostChange(nil, channelId: 33, on: false, list: list), .none)
        XCTAssertEqual(TeamChannelRules.folderPostChange(courts, channelId: 33, on: true, list: list), .save(TeamRuleFields(channelIds: [31, 33])))
        XCTAssertEqual(TeamChannelRules.folderPostChange(courts, channelId: 31, on: false, list: list), .save(TeamRuleFields(channelIds: [])),
                       "a rule that reaches teammates stays")
        XCTAssertEqual(TeamChannelRules.folderPostChange(bayport, channelId: 33, on: false, list: list), .remove)
        XCTAssertEqual(TeamChannelRules.folderPostChange(schools, channelId: 31, on: true, list: list), .none)

        let folders = TeamFolderListing(json: ["team_id": 1, "folders": [
            ["id": 30, "parent_id": NSNull(), "title": "", "path": [String]()],
            ["id": 31, "parent_id": 30, "title": "Courts", "path": ["Courts"]],
            ["id": 34, "parent_id": 30, "title": "Schools", "path": ["Schools"]],
        ]])!
        let chips = TeamChannelRules.folderChips(folders.folders, channelId: 31, top: "Harbor Dispatch") { folderId in
            rules.first { $0.place.folderId == folderId && !$0.place.isSite }.map { ($0.channelIds, $0.trigger) }
        }
        XCTAssertEqual(chips.map(\.title), ["Harbor Dispatch", "Courts", "Schools"])
        XCTAssertEqual(chips.map(\.on), [false, true, false])
        XCTAssertEqual(chips.map(\.offRule), [false, false, true])
    }

    // MARK: - Add to Slack

    /// The browser sheet, standing in for ASWebAuthenticationSession: it opens nothing and keeps each completion.
    @MainActor private final class Browser: UsageBillingBrowser {
        var opened: [(url: URL, scheme: String, completion: (URL?, Error?) -> Void)] = []

        func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
            opened.append((url, callbackScheme, completion))
            return true
        }
    }

    private func slackModel() -> (Requests, TeamNotifyModel, TeamChannelsModel, Browser) {
        let (requests, notify, model, _) = loaded()
        let browser = Browser()
        model.browser = browser
        return (requests, notify, model, browser)
    }

    private let authorize = "https://slack.example/oauth/v2/authorize?state=stand-in"

    /// Failures: the verifier is reused for a second start, sent at the start, or kept once the install ends; the
    /// challenge is not the SHA-256 of the verifier in base64url without padding. The start sends the team, the platform
    /// and the challenge alone; each start makes its own verifier.
    func test_eachStartMakesANewVerifier_sendsOnlyItsChallenge_andTheChallengeIsItsSHA256InBase64url() {
        XCTAssertEqual(TeamChannelRules.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
                       "RFC 7636's example")
        let (requests, _, model, _) = slackModel()
        model.addToSlack()
        let first = requests.last("/team/channels/slack/app/start")!
        XCTAssertEqual(Set(first.parameters.keys), ["team_id", "platform", "challenge"])
        XCTAssertEqual(first.parameters["platform"], "ios")
        let verifier = model.slackVerifier!
        XCTAssertEqual(verifier.count, 43)
        XCTAssertEqual(first.parameters["challenge"], TeamChannelRules.challenge(verifier))
        XCTAssertEqual(first.parameters["challenge"]?.count, 43)
        XCTAssertNil(first.parameters["challenge"]?.first { !($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") })
        first.done(["code": -1, "reason": "notifications_inactive", "message": "This team's plan has ended, so its notifications can't be changed right now."])
        XCTAssertNil(model.slackVerifier)
        XCTAssertEqual(model.slackLanding, "This team's plan has ended, so its notifications can't be changed right now.")

        model.addToSlack()
        let second = requests.last("/team/channels/slack/app/start")!
        XCTAssertNotEqual(second.parameters["challenge"], first.parameters["challenge"])
    }

    /// Failures: a handoff from a sheet the app did not just open is finished; the finish waits, or doesn't send the
    /// verifier the challenge was made from; a connected workspace doesn't open its picker. The answer's address opens
    /// as it is on the newsblur-auth scheme; the handoff of the sheet just opened finishes at once and forgets the
    /// verifier; a sheet of an install that ended is let go.
    func test_onlyTheSheetJustOpenedFinishes_atOnceWithTheVerifier_andTheWorkspaceConnectedOpensItsPicker() {
        let (requests, notify, model, browser) = slackModel()
        model.addToSlack()
        requests.last("/team/channels/slack/app/start")!.done(["code": 1, "url": authorize])
        XCTAssertEqual(browser.opened.first?.url.absoluteString, authorize)
        XCTAssertEqual(browser.opened.first?.scheme, "newsblur-auth")
        let stale = browser.opened[0].completion
        stale(URL(string: "newsblur-auth://team-slack?reason=cancelled"), nil)

        model.addToSlack()
        let start = requests.last("/team/channels/slack/app/start")!
        start.done(["code": 1, "url": authorize])
        stale(URL(string: "newsblur-auth://team-slack?handoff=stand-in-handoff-old"), nil)
        XCTAssertNil(requests.last("/team/channels/slack/app/finish"), "a sheet of an install that ended finishes nothing")

        browser.opened[1].completion(URL(string: "newsblur-auth://team-slack?handoff=stand-in-handoff-new"), nil)
        let finish = requests.last("/team/channels/slack/app/finish")!
        XCTAssertEqual(finish.parameters["handoff"], "stand-in-handoff-new")
        XCTAssertEqual(TeamChannelRules.challenge(finish.parameters["verifier"]!), start.parameters["challenge"])
        XCTAssertEqual(finish.parameters["team_id"], "1")
        XCTAssertNil(model.slackVerifier, "the install is used up by the finish")
        finish.done(listJSON().merging(["workspace_id": 4]) { $1 })
        XCTAssertNotNil(notify.channels)
        XCTAssertEqual(model.sheet, .picker(workspaceId: 4))
        XCTAssertEqual(requests.last("/team/channels/slack/channels")?.parameters, ["team_id": "1", "workspace_id": "4"])
    }

    /// Failures: a cancelled sheet, a reason or a refused finish leaves the verifier or shows nothing. Each says the
    /// contract's sentence in the Channels group and forgets the verifier.
    func test_aCancelAReasonOrARefusedFinishSaysWhy_andForgetsTheVerifier() {
        let (requests, _, model, browser) = slackModel()
        func start() {
            model.addToSlack()
            requests.last("/team/channels/slack/app/start")!.done(["code": 1, "url": authorize])
        }
        start()
        browser.opened.last!.completion(nil, NSError(domain: "com.apple.AuthenticationServices.WebAuthenticationSession", code: 1))
        XCTAssertEqual(model.slackLanding, "Slack wasn't connected.")
        XCTAssertNil(model.slackVerifier)
        start()
        browser.opened.last!.completion(URL(string: "newsblur-auth://team-slack?reason=cancelled"), nil)
        XCTAssertEqual(model.slackLanding, "Slack wasn't connected. You pressed Cancel in Slack.")
        XCTAssertNil(model.slackVerifier)
        start()
        browser.opened.last!.completion(URL(string: "newsblur-auth://team-slack?reason=slack_error"), nil)
        XCTAssertEqual(model.slackLanding, "Slack didn't connect: Slack didn't answer. Try again.")
        start()
        browser.opened.last!.completion(URL(string: "newsblur-auth://team-slack?handoff=stand-in-handoff"), nil)
        requests.last("/team/channels/slack/app/finish")!.done(["code": -1, "reason": "invalid_handoff",
                                                                "message": "This Add to Slack was finished already or took more than 10 minutes. Start it again."])
        XCTAssertEqual(model.slackLanding, "This Add to Slack was finished already or took more than 10 minutes. Start it again.")
        XCTAssertNil(model.slackVerifier)
        XCTAssertFalse(model.busy.contains("slack"))
        XCTAssertNil(model.sheet)
    }

    /// Failures: "Add to Slack" shows on a server without Slack, for a lapsed team, or on a server without the app's
    /// flow. It shows while the list says Slack is available and the plan hasn't ended, and goes once the start answers
    /// 404, leaving the webhook's form.
    func test_addToSlackShowsOnlyWhileTheServerOffersIt_andGoesOnceTheStartAnswers404() {
        let (_, _, unavailable, _) = loaded(listJSON(extra: ["slack_available": false]))
        XCTAssertFalse(unavailable.slackOffered)
        unavailable.openAdd()
        XCTAssertEqual(unavailable.sheet, .webhook)
        let (_, _, lapsed, _) = loaded(listJSON(canChange: false))
        XCTAssertFalse(lapsed.slackOffered)

        let (requests, _, model, browser) = slackModel()
        XCTAssertTrue(model.slackOffered)
        model.openAdd()
        XCTAssertEqual(model.sheet, .add)
        model.addToSlack()
        requests.status = 404
        requests.last("/team/channels/slack/app/start")!.done(nil)
        XCTAssertFalse(model.slackOffered)
        XCTAssertEqual(model.sheet, .webhook)
        XCTAssertTrue(browser.opened.isEmpty)
        XCTAssertNil(model.slackVerifier)
        model.addToSlack()
        XCTAssertEqual(requests.count("/team/channels/slack/app/start"), 1)
    }

    // MARK: - The picker and disconnecting

    /// Failures: the picker offers a channel Slack did not list, loses a channel in the search, or lets a picked one be
    /// picked again. Search matches a part of the name with or without its #, in any case.
    func test_thePickerListsExactlyWhatSlackListed_searchKeepsEveryMatch_andAPickedChannelIsNeverPickedAgain() {
        let (requests, _, model, _) = slackModel()
        model.openPicker(4)
        requests.last("/team/channels/slack/channels")!.done(["code": 1, "workspace_id": 4, "more": true, "channels": [
            ["slack_channel_id": "C1", "name": "#courts-alerts", "is_private": false, "members": 12, "channel_id": 32],
            ["slack_channel_id": "C2", "name": "#Courtroom", "is_private": false, "members": NSNull(), "channel_id": NSNull()],
            ["slack_channel_id": "G1", "name": "#legal-desk", "is_private": true, "members": 3, "channel_id": NSNull()],
        ]])
        XCTAssertEqual(model.picker?.more, true)
        XCTAssertEqual(model.pickerRows.map(\.slackChannelId), ["C1", "C2", "G1"])
        XCTAssertEqual(model.pickerRows.map(\.isPrivate), [false, false, true])
        model.pickerQuery = "#COURT"
        XCTAssertEqual(model.pickerRows.map(\.slackChannelId), ["C1", "C2"])
        model.pickerQuery = "desk"
        XCTAssertEqual(model.pickerRows.map(\.slackChannelId), ["G1"])
        model.pickerQuery = ""

        model.pick(model.pickerRows[0])
        XCTAssertNil(requests.last("/team/channels/slack/pick"), "a channel the team has is never picked again")
        model.pick(model.pickerRows[2])
        let pick = requests.last("/team/channels/slack/pick")!
        XCTAssertEqual(pick.parameters, ["team_id": "1", "workspace_id": "4", "slack_channel_id": "G1"])
        var picked = listJSON()
        picked["channels"] = (picked["channels"] as! [Any]) + [channelJSON(61, "slack", "#legal-desk", workspaceId: 4)]
        pick.done(picked.merging(["channel_id": 61]) { $1 })
        XCTAssertEqual(model.sheet, .picked(channelId: 61))
    }

    /// Failures: the disconnect question sends before Disconnect, names nothing, or misses a rule that goes because it
    /// posted only to this workspace's channels (neither channel alone takes it, so goes_with_channel is false on both).
    func test_theDisconnectQuestionNamesEachChannelAndItsPlaces_andARuleOnlyPostingToTheWorkspaceGoes() {
        let transit: [String: Any] = ["kind": "folder", "folder_id": 36, "folder_path": ["Transit"]]
        var list = listJSON()
        list["channels"] = [
            channelJSON(32, "slack", "#courts-alerts", rules: [["rule_id": 12, "place": folderPlace(31, "Courts"), "goes_with_channel": false],
                                                               ["rule_id": 27, "place": transit, "goes_with_channel": false]], workspaceId: 4),
            channelJSON(37, "slack", "#transit-desk", rules: [["rule_id": 27, "place": transit, "goes_with_channel": false]], workspaceId: 4),
        ]
        var listing = listingJSON()
        listing["rules"] = (listing["rules"] as! [Any]) + [ruleJSON(27, transit, channelIds: [32, 37])]
        let requests = Requests()
        let notify = TeamNotifyModel(requests: requests, viewerId: 23, defaults: defaults)
        let model = TeamChannelsModel(notify: notify, requests: requests)
        notify.load(teamId: 1)
        requests.last("/team/notifications")?.done(listing)
        requests.last("/team/notifications/checkup")?.done(["code": 1, "people": [Any]()])
        requests.last("/team/channels")?.done(list)

        model.askDisconnect(4)
        XCTAssertNil(requests.last("/team/channels/slack/disconnect"), "nothing is sent before Disconnect is pressed")
        let workspace = notify.channels!.workspaces.first { $0.workspaceId == 4 }!
        let question = model.disconnectQuestion(workspace, top: "Harbor Dispatch")!
        XCTAssertEqual(question.question, "Disconnect the Harbor Dispatch Slack?")
        XCTAssertEqual(question.detail, "Its 2 channels stop getting posts: #courts-alerts (Courts, Transit) and #transit-desk (Transit). "
                       + "Transit's rule only posted to Slack, so it goes too. Anyone on the team can add it again.")
        let reads = requests.count("/team/notifications")
        model.disconnect(4)
        let disconnect = requests.last("/team/channels/slack/disconnect")!
        XCTAssertEqual(disconnect.parameters, ["team_id": "1", "workspace_id": "4"])
        disconnect.done(listJSON())
        XCTAssertNil(model.asking)
        XCTAssertEqual(requests.count("/team/notifications"), reads + 1, "the tab's rules are read again")
        XCTAssertNotNil(requests.last(TeamChannelRules.feedNotificationsPath))
    }

    /// Failure: the post preview says why a story is in Focus for a rule that isn't a Focus rule, or not for one that is.
    func test_aPostPreviewSaysWhyAStoryIsInFocusOnlyForAFocusRule() {
        var listing = listingJSON()
        listing["rules"] = [ruleJSON(12, folderPlace(31, "Courts"), trigger: "focus", phone: true), ruleJSON(15, folderPlace(32, "City Hall"), email: true)]
        let rules = TeamNotifyListing(json: listing)!.rules
        let courts = TeamChannel(json: channelJSON(32, "slack", "#courts-alerts", rules: [["rule_id": 12, "place": folderPlace(31, "Courts"), "goes_with_channel": false]], workspaceId: 4))!
        let cityHall = TeamChannel(json: channelJSON(42, "slack", "#bulletins", rules: [["rule_id": 15, "place": folderPlace(32, "City Hall"), "goes_with_channel": false]], workspaceId: 4))!
        let focus = TeamChannelRules.slackPost(courts, rules: rules, top: "Harbor Dispatch")
        XCTAssertEqual(focus.focus, "In Focus for the team: a phrase the team liked in its title")
        XCTAssertEqual(focus.context.last, "Courts")
        XCTAssertNil(TeamChannelRules.slackPost(cityHall, rules: rules, top: "Harbor Dispatch").focus)
    }
}
