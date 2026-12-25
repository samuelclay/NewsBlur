//
//  TeamNotificationsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamNotificationsView.swift: the team dialog's Notifications tab (reader_team.js make_notifications_tab), after
/// Coverage, for anyone holding a seat: the callout naming whoever won't get some of the team's notifications, the
/// checkup by folder or by channel with each cell's reasons and each teammate's details, the rules read only, the owner's
/// limits, and test notifications to teammates. On a phone the checkup by folder is a group for each rule with a line for
/// each teammate, since a column for each rule would scroll out of reach; where the sheet is wide (an iPad, the Mac) it
/// is the web's grid, a column for each rule and a row for each teammate. By channel is a card for each teammate with
/// their phone, browser and email side by side at every width. What each part says is TeamNotifications.swift's;
/// TeamNotifyModel reads and sends for it.

@MainActor final class TeamNotifyModel: ObservableObject {
    /// What is open under the checkup: a teammate's details, a cell's, or one channel's.
    enum Detail: Equatable {
        /// A teammate's details, opened from their line in one rule's group on a phone (from), or from their row.
        case person(userId: Int, from: Int? = nil)
        case cell(userId: Int, ruleId: Int)
        case channel(userId: Int, channel: String)

        var userId: Int {
            switch self {
            case let .person(userId, _), let .cell(userId, _), let .channel(userId, _): return userId
            }
        }
    }

    enum TestTo: String { case me, choose, everyone }

    /// The test sheet: composed, then the results of the test sent.
    struct TestSheet: Equatable {
        var results = false
        var to: TestTo
        var chosen: [Int]
        var refusal: TeamNotifyRefusal?
        var busy = false
        var answer: TeamNotifyTestAnswer?
        var sentAt: Date?
        var result: TeamNotifyTestResult?
        /// How far the server's clock was from this device's when the test was made, from the first result read.
        var skew: TimeInterval?
        var error: String?
        var loading = false
        var again = false
        /// Which sheet an answer belongs to: one that comes once the sheet was closed or opened again shows nowhere.
        let token = UUID()
    }

    @Published private(set) var listing: TeamNotifyListing?
    @Published private(set) var checkup: TeamNotifyCheckup?
    /// GET /team/channels, or nil while the server has none to give (TeamChannels.swift).
    @Published private(set) var channels: TeamChannelList?
    @Published private(set) var error: String?
    @Published private(set) var checkupError: String?
    @Published private(set) var paused: String?
    @Published private(set) var asOf: Date?
    @Published private(set) var loading = false
    @Published private(set) var layout: TeamNotifyLayout
    @Published var detail: Detail?
    /// The rule a folder's settings opened the checkup on, drawn lit.
    @Published private(set) var litRule: Int?
    /// The lit rule until the checkup has drawn it and brought it into view once (reader_team.js show_notify_opened).
    private(set) var litScrollPending: Int?
    /// A limit as the owner is typing it, by its name, until it is saved or put back.
    @Published var drafts: [String: String] = [:]
    @Published private(set) var limitErrors: [String: String] = [:]
    @Published private(set) var limitsBusy: Set<String> = []
    @Published private(set) var test: TestSheet?
    /// The test sheet opened from "Send yourself a test" and is still to be brought into view.
    @Published private(set) var testScrollPending = false

    let requests: TeamRequesting
    let viewerId: Int?
    let defaults: UserDefaults
    /// The time now, which tests set.
    var clock: () -> Date = Date.init
    /// Runs work after a delay, which tests run themselves.
    var schedule: (TimeInterval, @escaping @MainActor () -> Void) -> Void = { delay, work in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { MainActor.assumeIsolated { work() } }
    }
    /// A test went out, so the dialog reads Activity again when it is next shown.
    var testSent: (() -> Void)?

    private(set) var teamId: Int?
    private var again = false
    /// Counts the owner's limit changes, so a read sent before one never draws the limits from before it.
    private var changes = 0
    private var savesOut = 0
    private var limitAgain: Set<String> = []
    private var testOnceLoaded = false
    /// Moves on whenever the results' reading again is stopped or scheduled anew, so a stale one does nothing.
    private var pollGeneration = 0
    /// Counts the channel changes sent and those still out, so a read of the list from before one is never drawn.
    private(set) var channelChanges = 0
    private(set) var channelSavesOut = 0
    /// A channel list was drawn, so a test post on its way checks whether it shows (TeamChannelsModel).
    var channelsTaken: (() -> Void)?

    init(requests: TeamRequesting, viewerId: Int?, defaults: UserDefaults = .standard) {
        self.requests = requests
        self.viewerId = viewerId
        self.defaults = defaults
        layout = TeamNotifyRules.layout(defaults)
    }

    // MARK: Reading

    /// Reads the rules and limits and the checkup, the two requests at once, and draws the tab once both are in. While
    /// one of the owner's limit changes is out, or one went out after the read did, the listing read may be from before
    /// that change, so the listing the change answered with is kept instead.
    func load(teamId: Int) {
        if self.teamId != teamId { reset(teamId) }
        if loading {
            again = true
            return
        }
        loading = true
        again = false
        let sentChanges = changes
        var answers: [String: Any] = [:]
        var left = 2
        let take: (String) -> (Any?) -> Void = { [weak self] name in
            { response in
                answers[name] = response ?? NSNull()
                left -= 1
                if left == 0 { self?.loaded(teamId: teamId, answers: answers, sentChanges: sentChanges) }
            }
        }
        let listing = TeamNotifyRules.listingRequest(teamId: teamId)
        let checkup = TeamNotifyRules.checkupRequest(teamId: teamId)
        requests.get(listing.path, listing.parameters, done: take("listing"))
        requests.get(checkup.path, checkup.parameters, done: take("checkup"))
        // TeamNotificationsView.swift: the team's channels are read with the tab, on their own, so the tab never
        // waits on them: channels_unavailable, a 404 or no answer leaves them nil, and the tab draws no Channels group
        // and no error of its own for it (contract section 10).
        // A read sent before a channel change, or while one is out, may be from before it, so the list that change
        // answered with is kept instead.
        let channelList = TeamChannelRules.listRequest(teamId: teamId)
        let sentChannelChanges = channelChanges
        requests.get(channelList.path, channelList.parameters) { [weak self] response in
            guard let self, teamId == self.teamId else { return }
            guard sentChannelChanges == self.channelChanges, self.channelSavesOut == 0 else { return }
            self.channels = TeamChannelList(json: response)
            self.channelsTaken?()
        }
    }

    // MARK: Channel changes (TeamChannelActions.swift)

    /// A channel change went out: a read of the list sent before it never draws the list from before it.
    func channelChangeSent() {
        channelChanges += 1
        channelSavesOut += 1
    }

    /// A channel change answered: the list it answered with is drawn. A refusal changes nothing.
    func channelChangeAnswered(_ list: TeamChannelList?) {
        channelSavesOut -= 1
        if let list { takeChannels(list) }
    }

    /// A list read by the channels' own reading again (a test post on its way).
    func takeChannels(_ list: TeamChannelList) {
        channels = list
        channelsTaken?()
    }

    /// Pull to refresh: reads the tab again and returns once it is drawn.
    func refresh() async {
        guard let teamId else { return }
        load(teamId: teamId)
        while loading { try? await Task.sleep(nanoseconds: 100_000_000) }
    }

    private func reset(_ teamId: Int) {
        self.teamId = teamId
        listing = nil
        checkup = nil
        channels = nil
        detail = nil
        litRule = nil
        litScrollPending = nil
        drafts = [:]
        limitErrors = [:]
        stopTest()
        test = nil
        testScrollPending = false
    }

    private func loaded(teamId: Int, answers: [String: Any], sentChanges: Int) {
        loading = false
        guard teamId == self.teamId else { return }
        if again {
            load(teamId: teamId)
            return
        }
        let current = sentChanges == changes && savesOut == 0
        if let fresh = TeamNotifyListing(json: answers["listing"]) {
            if current || listing == nil { listing = fresh }
            error = nil
        } else {
            error = TeamDialogRules.refusalMessage(answers["listing"] as? [String: Any] ?? [:])
        }
        paused = nil
        checkupError = nil
        let answer = answers["checkup"] as? [String: Any]
        if let fresh = TeamNotifyCheckup(json: answer) {
            checkup = fresh
        } else if answer?["reason"] as? String == "notifications_paused" {
            checkup = nil
            paused = TeamDialogRules.refusalMessage(answer ?? [:])
        } else {
            checkupError = TeamDialogRules.refusalMessage(answer ?? [:])
        }
        asOf = clock()
        if testOnceLoaded {
            testOnceLoaded = false
            openTestInView()
        }
    }

    /// The test sheet opens addressed to the reader alone once the tab has been read, since the first read starts the
    /// tab afresh ("Send yourself a test", TeamNotifyYoursView.swift).
    func openTestOnceLoaded() {
        testOnceLoaded = true
    }

    /// The test sheet addressed to the reader alone, brought into view: it sits under the callout, which can fill the
    /// screen ("Send yourself a test", TeamNotifyYoursView.swift).
    func openTestInView() {
        openTest()
        testScrollPending = true
    }

    /// Whether the test sheet is to be brought into view now: once, while it is open.
    func takeTestScroll() -> Bool {
        guard testScrollPending, test != nil else { return false }
        testScrollPending = false
        return true
    }

    // MARK: The checkup

    /// The person's own layout, kept on this device so the tab opens their way again.
    func setLayout(_ layout: TeamNotifyLayout) {
        guard layout != self.layout else { return }
        self.layout = layout
        defaults.set(layout.rawValue, forKey: TeamNotifyRules.layoutKey)
        detail = nil
    }

    func toggle(_ detail: Detail) {
        self.detail = self.detail == detail ? nil : detail
    }

    /// "Open the checkup" in a rule's Reach (TeamRuleEditorView.swift): the checkup by folder with that rule lit. The
    /// person's own choice of layout stays theirs, so this one isn't kept on the device.
    func showCheckup(ruleId: Int) {
        layout = .folders
        detail = nil
        litRule = ruleId
        litScrollPending = ruleId
    }

    /// The lit rule to bring into view now: once, and only when the checkup by folder draws it, as its group on a phone
    /// and its column in the wide grid. Until then it waits for the checkup to come in.
    func takeLitScroll(columns: [TeamNotifyRule]) -> Int? {
        guard let ruleId = litScrollPending, checkup != nil, layout == .folders,
              columns.contains(where: { $0.ruleId == ruleId }) else { return nil }
        litScrollPending = nil
        return ruleId
    }

    // MARK: Rule changes

    /// A rule change went out from a folder's settings (TeamRuleEditor.swift): a read of the tab sent before it never
    /// draws the rules from before it, as for the owner's limits.
    func ruleChangeSent() {
        changes += 1
        savesOut += 1
    }

    /// A rule change answered: the listing it answered with is drawn, and the tab is read again for who the rule
    /// reaches now. A refusal changes nothing.
    func ruleChangeAnswered(_ response: Any?) {
        savesOut -= 1
        guard let fresh = TeamNotifyListing(json: response) else { return }
        listing = fresh
        if let teamId { load(teamId: teamId) }
    }

    // MARK: Limits

    /// The owner's limit saves as it changes (apps/team/views.py notification_limits), which answers with the listing.
    /// A value out of its range is refused under its field, which goes back to the saved value.
    func saveLimit(_ name: String) {
        guard let teamId, let listing, listing.canSetLimits,
              let row = TeamNotifyRules.limitRows(listing).first(where: { $0.name == name }) else { return }
        let typed = (drafts[name] ?? String(row.value)).trimmingCharacters(in: .whitespaces)
        if typed == String(row.value) {
            drafts[name] = nil
            return
        }
        if limitsBusy.contains(name) {
            limitAgain.insert(name)
            return
        }
        changes += 1
        savesOut += 1
        limitsBusy.insert(name)
        limitErrors[name] = nil
        let request = TeamNotifyRules.limitsRequest(teamId: teamId, values: [name: typed])
        requests.post(request.path, request.parameters) { [weak self] response in
            guard let self, teamId == self.teamId else { return }
            self.savesOut -= 1
            self.limitsBusy.remove(name)
            if let fresh = TeamNotifyListing(json: response) {
                self.listing = fresh
            } else {
                self.limitErrors[name] = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
            }
            if self.drafts[name] == typed { self.drafts[name] = nil }
            if self.limitAgain.remove(name) != nil { self.saveLimit(name) }
        }
    }

    /// "Back to NewsBlur's defaults" sends the five limits drawn empty, which the server reads as NewsBlur's defaults.
    func resetLimits() {
        guard let teamId, listing?.canSetLimits == true, !limitsBusy.contains("defaults") else { return }
        changes += 1
        savesOut += 1
        limitsBusy.insert("defaults")
        limitErrors["defaults"] = nil
        let values = Dictionary(uniqueKeysWithValues: TeamNotifyRules.shownLimits.map { ($0, "") })
        let request = TeamNotifyRules.limitsRequest(teamId: teamId, values: values)
        requests.post(request.path, request.parameters) { [weak self] response in
            guard let self, teamId == self.teamId else { return }
            self.savesOut -= 1
            self.limitsBusy.remove("defaults")
            if let fresh = TeamNotifyListing(json: response) {
                self.listing = fresh
                for name in TeamNotifyRules.shownLimits {
                    self.drafts[name] = nil
                    self.limitErrors[name] = nil
                }
            } else {
                self.limitErrors["defaults"] = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
            }
        }
    }

    // MARK: Test notifications

    /// The test sheet opens to the reader alone, or to one teammate when it was opened from their line in the callout
    /// or their details.
    func openTest(userId: Int? = nil) {
        stopTest()
        let toSomeone = userId != nil && userId != viewerId
        test = TestSheet(to: toSomeone ? .choose : .me, chosen: toSomeone ? [userId!] : [])
    }

    func closeTest() {
        stopTest()
        test = nil
    }

    func chooseTest(_ to: TestTo) {
        guard var sheet = test, !sheet.results else { return }
        sheet.to = to
        test = sheet
    }

    func toggleChosen(_ userId: Int) {
        guard var sheet = test, !sheet.results else { return }
        if let index = sheet.chosen.firstIndex(of: userId) { sheet.chosen.remove(at: index) } else { sheet.chosen.append(userId) }
        test = sheet
    }

    var canSendTest: Bool {
        guard let sheet = test, !sheet.results, !sheet.busy else { return false }
        return sheet.to != .choose || !sheet.chosen.isEmpty
    }

    /// Sends the test (apps/team/views.py notification_test), to the reader, the teammates chosen or everyone. A refusal
    /// stays on the sheet with when to try again; a test that went out shows its results and reads them as they come.
    func sendTest() {
        guard let teamId, var sheet = test, canSendTest else { return }
        let userIds: [Int]
        switch sheet.to {
        case .everyone: userIds = []
        case .choose: userIds = sheet.chosen
        case .me:
            guard let viewerId else { return }
            userIds = [viewerId]
        }
        let request = TeamNotifyRules.testRequest(teamId: teamId, everyone: sheet.to == .everyone, userIds: userIds)
        sheet.busy = true
        sheet.refusal = nil
        test = sheet
        let token = sheet.token
        requests.post(request) { [weak self] response in
            guard let self, var sheet = self.test, sheet.token == token else { return }
            sheet.busy = false
            let answer = response as? [String: Any]
            guard let sent = TeamNotifyTestAnswer(json: answer), (TeamReadStatus.intValue(answer?["code"]) ?? 1) >= 0 else {
                sheet.refusal = TeamNotifyRefusal(message: TeamDialogRules.refusalMessage(answer ?? [:]),
                                                  retryDate: TeamDialogDates.parse(answer?["retry_date"]))
                self.test = sheet
                return
            }
            sheet.results = true
            sheet.answer = sent
            sheet.sentAt = self.clock()
            sheet.result = nil
            self.test = sheet
            self.testSent?()
            self.loadTest()
        }
    }

    /// The time now as the server counts it, by this device's clock and how far it was from the server's when the test
    /// was made, so a test's two minutes are counted as the server counts them.
    func testNow() -> Date {
        clock().addingTimeInterval(test?.skew ?? 0)
    }

    /// Reads a sent test's results, then asks again in a moment while they can still change (scheduleTest).
    func loadTest() {
        guard let teamId, var sheet = test, sheet.results, let testId = sheet.answer?.testId else { return }
        if sheet.loading {
            sheet.again = true
            test = sheet
            return
        }
        sheet.loading = true
        sheet.again = false
        test = sheet
        pollGeneration += 1
        let token = sheet.token
        let request = TeamNotifyRules.testResultRequest(teamId: teamId, testId: testId)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self, var sheet = self.test, sheet.token == token else { return }
            sheet.loading = false
            let answer = response as? [String: Any]
            if TeamReadStatus.intValue(answer?["code"]) == 1, let result = TeamNotifyTestResult(json: answer?["test"]) {
                sheet.result = result
                sheet.error = nil
                if sheet.skew == nil, let created = result.createdDate, let sentAt = sheet.sentAt {
                    sheet.skew = created.timeIntervalSince(sentAt)
                }
            } else {
                sheet.error = TeamDialogRules.refusalMessage(answer ?? [:])
            }
            let again = sheet.again
            self.test = sheet
            if again {
                self.loadTest()
            } else {
                self.scheduleTest()
            }
        }
    }

    /// The results are asked for again every 5 seconds for 2 minutes from when the test went out, while anything in
    /// them can still change. After that, the sheet is drawn once more when a line turns "not received" on its own.
    func scheduleTest() {
        pollGeneration += 1
        let generation = pollGeneration
        guard let sheet = test, sheet.results, let sentAt = sheet.sentAt else { return }
        let now = testNow()
        let fmt = TeamNotifyFormats(now: now)
        if TeamNotifyRules.testSettled(sheet.result, now: now, fmt: fmt) { return }
        if clock().timeIntervalSince(sentAt) < TeamNotifyRules.waitSeconds {
            schedule(TeamNotifyRules.pollSeconds) { [weak self] in
                guard let self, generation == self.pollGeneration else { return }
                self.loadTest()
            }
            return
        }
        guard let left = TeamNotifyRules.nextChangeSeconds(sheet.result, now: now) else { return }
        schedule(left + 0.05) { [weak self] in
            guard let self, generation == self.pollGeneration else { return }
            self.objectWillChange.send()
            self.scheduleTest()
        }
    }

    private func stopTest() {
        pollGeneration += 1
    }

    /// The dialog closed: nothing scheduled reads again.
    func close() {
        stopTest()
    }
}

// MARK: - The tab

struct TeamNotificationsTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    @Environment(\.horizontalSizeClass) private var sizeClass

    private var wide: Bool { sizeClass == .regular }
    private var fmt: TeamNotifyFormats { TeamNotifyFormats(now: model.clock()) }

    var body: some View {
        ScrollViewReader { proxy in
            VStack(alignment: .leading, spacing: 20) {
                if let listing = model.listing {
                    content(listing)
                } else if let error = model.error {
                    TeamNotice(kind: .error, title: nil, text: error)
                    TeamButton(title: NBLocalization.text("Try again"), style: .primary) { model.load(teamId: team.id) }
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
                }
            }
            // TeamNotificationsView.swift: "Open the checkup" in a rule's Reach lands here with the rule lit; once the
            // checkup draws it, its group (or the wide grid's column) comes into view.
            .task(id: "\(model.litScrollPending ?? 0) \(model.checkup != nil) \(model.listing != nil) \(wide)") {
                let columns = TeamNotifyRules.columns(model.listing?.rules ?? [])
                guard let ruleId = model.takeLitScroll(columns: columns) else { return }
                let target = wide ? TeamNotifyGrid.columnAnchor(ruleId) : TeamNotifyByFolder.groupAnchor(ruleId)
                DispatchQueue.main.async { proxy.scrollTo(target, anchor: wide ? .center : .top) }
            }
            // TeamNotificationsView.swift: "Send yourself a test" lands on the test sheet, under a callout that can
            // fill the screen, so the sheet comes into view once it is drawn.
            .task(id: "\(model.testScrollPending) \(model.test != nil)") {
                guard model.takeTestScroll() else { return }
                DispatchQueue.main.async { proxy.scrollTo(TeamNotifyTestSheet.anchor, anchor: .top) }
            }
        }
    }

    @ViewBuilder private func content(_ listing: TeamNotifyListing) -> some View {
        let columns = TeamNotifyRules.columns(listing.rules)
        top
        callout(columns)
        TeamNotifyCheckupGroup(dialog: dialog, model: model, team: team, columns: columns, wide: wide)
        if !columns.isEmpty {
            TeamNotifyRulesGroup(model: model, team: team, columns: columns) { rule in dialog.openRule(rule) }
        }
        TeamKeywordAlertsSectionView(alerts: dialog.alerts, folders: dialog.folders, channels: model.channels?.channels ?? [], team: team)
        TeamQuietHoursSectionView(alerts: dialog.alerts, team: team)
        TeamAlertSettingsSectionView(alerts: dialog.alerts, channels: model.channels?.channels ?? [], team: team)
        if let channels = model.channels {
            TeamChannelsGroup(model: dialog.channels, list: channels, team: team, fmt: fmt)
        }
        TeamNotifyLimitsGroup(model: model, team: team, listing: listing)
    }

    private var top: some View {
        VStack(alignment: .leading, spacing: 10) {
            TeamChoice(options: [TeamNotifyLayout.folders, .channels].map { ($0.rawValue, TeamNotifyRules.layoutTitle($0)) },
                       selected: model.layout.rawValue, disabled: false) { value in
                model.setLayout(TeamNotifyLayout(rawValue: value) ?? .folders)
            }
            .accessibilityIdentifier("team-notify-layout")
            if let asOf = model.asOf {
                TeamDetailLine(text: String(format: NBLocalization.text("As of %@"), TeamDialogDates.moment(asOf)))
            }
        }
    }

    /// The callout over the checkup: each teammate a rule can't reach right now, which rules and why, with a test to
    /// send them; or the all clear; or, with no rules, one quiet line.
    @ViewBuilder private func callout(_ columns: [TeamNotifyRule]) -> some View {
        if columns.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                quietLine("bell", NBLocalization.text("No team notifications are set up yet. Anyone on the team can set them for a folder in its settings."))
                // TeamNotificationsView.swift: the way to the folders, where each folder's settings set them.
                TeamButton(title: NBLocalization.text("Choose a folder"), style: .plain) { dialog.select(.folders) }
                    .padding(.leading, 20)
                    .accessibilityIdentifier("team-notify-choose-folder")
            }
        } else if let paused = model.paused {
            TeamNotice(kind: .info, title: nil, text: paused)
        } else if let error = model.checkupError {
            TeamNotice(kind: .error, title: nil, text: error)
            TeamButton(title: NBLocalization.text("Try again"), style: .primary) { model.load(teamId: team.id) }
        } else if let checkup = model.checkup {
            let problems = TeamNotifyRules.callout(checkup, rules: columns, fmt: fmt)
            if problems.isEmpty {
                quietLine("checkmark.circle.fill", NBLocalization.text("Every teammate who should get team notifications can get them."))
            } else {
                TeamNotice(kind: .warning, title: TeamNotifyRules.calloutTitle(problems.count), text: nil) {
                    VStack(alignment: .leading, spacing: 12) {
                        ForEach(problems, id: \.person.userId) { problem in
                            calloutLine(problem)
                        }
                    }
                }
            }
        }
    }

    private func calloutLine(_ problem: TeamNotifyProblem) -> some View {
        let own = problem.person.userId == dialog.viewer.userId
        let sentence = TeamNotifyRules.calloutLine(problem, own: own, top: team.name)
        return VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top, spacing: 8) {
                TeamNotifyFace(team: team, userId: problem.person.userId, username: problem.person.username, size: 24)
                Text(sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 14, .callout),
                                         bold: TeamSheetLook.font("WhitneySSm-Medium", 14, .callout)))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            TeamButton(title: TeamNotifyRules.testButton(own: own, username: problem.person.username), style: .plain) {
                model.openTest(userId: problem.person.userId)
            }
            .padding(.leading, 28)
        }
    }

    private func quietLine(_ symbol: String, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: symbol).foregroundColor(TeamSheetLook.accent).accessibilityHidden(true)
            TeamDetailLine(text: text, color: TeamSheetLook.text)
        }
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Marks and faces

/// A state's mark, a circle with a glyph of its own for each state, so colour is never alone.
struct TeamNotifyMark: View {
    let tone: TeamNotifyTone
    var size: CGFloat = 18

    var body: some View {
        Group {
            switch tone {
            case .sending:
                ProgressView().controlSize(.small)
            case .blank:
                Rectangle().fill(TeamSheetLook.detail.opacity(0.6)).frame(width: size * 0.6, height: 2)
            default:
                Image(systemName: Self.symbol(tone))
                    .resizable()
                    .scaledToFit()
                    .foregroundColor(Self.color(tone))
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }

    static func symbol(_ tone: TeamNotifyTone) -> String {
        switch tone {
        case .good: return "checkmark.circle.fill"
        case .wait: return "clock.fill"
        case .bad: return "xmark.circle.fill"
        case .off: return "nosign"
        default: return "circle.dashed"
        }
    }

    static func color(_ tone: TeamNotifyTone) -> Color {
        switch tone {
        case .good: return Color(ThemeManager.shared.color(fromLightRGB: 0x2E7D32, sepiaRGB: 0x3D7A35, mediumRGB: 0x81C784, darkRGB: 0x7BC47F))
        case .wait: return TeamFolderLook.amber
        case .bad: return TeamSheetLook.refusal
        default: return TeamSheetLook.detail
        }
    }
}

/// A teammate's face as the team's members list has it, or their initial for someone no longer on the team.
struct TeamNotifyFace: View {
    let team: TeamDialogTeam
    let userId: Int?
    let username: String
    var size: CGFloat = 28

    var body: some View {
        let member = team.members.first { $0.userId == userId }
        TeamAvatar(username: member?.username ?? username, photoURL: member?.photoURL)
            .scaleEffect(size / 34)
            .frame(width: size, height: size)
    }
}

// MARK: - The checkup

struct TeamNotifyCheckupGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let columns: [TeamNotifyRule]
    let wide: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(verbatim: NBLocalization.text("Checkup").uppercased())
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .accessibilityAddTraits(.isHeader)
                Spacer()
                if model.test == nil {
                    TeamButton(title: NBLocalization.text("Send a test"), style: .secondary) { model.openTest() }
                        .accessibilityIdentifier("team-notify-test-open")
                }
            }
            .padding(.horizontal, 4)
            if let sheet = model.test {
                TeamNotifyTestSheet(model: model, team: team, sheet: sheet)
                    .id(TeamNotifyTestSheet.anchor)
            }
            if let checkup = model.checkup, !columns.isEmpty {
                if model.layout == .folders {
                    if wide {
                        TeamNotifyGrid(dialog: dialog, model: model, team: team, checkup: checkup, columns: columns)
                    } else {
                        TeamNotifyByFolder(dialog: dialog, model: model, team: team, checkup: checkup, columns: columns)
                    }
                } else {
                    TeamNotifyByChannel(dialog: dialog, model: model, team: team, checkup: checkup, columns: columns)
                }
                TeamNotifyLegend(byFolder: model.layout == .folders)
            }
        }
    }
}

/// A teammate at the start of their row, with how each of phone, browser and email reaches them. It opens their
/// details: their channels, and their devices where the server gives them.
struct TeamNotifyWhoButton: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let person: TeamNotifyPerson
    /// The rule whose group the line is in, on a phone's checkup by folder.
    var from: Int? = nil

    var body: some View {
        Button { model.toggle(.person(userId: person.userId, from: from)) } label: {
            HStack(spacing: 8) {
                TeamNotifyFace(team: team, userId: person.userId, username: person.username, size: 26)
                Text(verbatim: person.username)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(1)
                if person.userId == dialog.viewer.userId {
                    Text(NBLocalization.text("You"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                        .foregroundColor(TeamSheetLook.accent)
                }
                HStack(spacing: 2) {
                    ForEach(TeamNotifyRules.channels, id: \.self) { channel in
                        Image(systemName: TeamNotifyChannelSymbol.of(channel))
                            .font(.system(size: 10))
                            .foregroundColor(TeamNotifyMark.color(TeamNotifyRules.tone(person.channels[channel]?.state)))
                    }
                }
                .accessibilityHidden(true)
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: TeamNotifyRules.personTitle(person, own: false)))
    }
}

enum TeamNotifyChannelSymbol {
    static func of(_ channel: String) -> String {
        switch channel {
        case "browser": return "globe"
        case "email": return "envelope.fill"
        default: return "iphone"
        }
    }
}

/// One teammate's cell for one rule: its mark, and the word under it for a red or grey cell. A rule that isn't for them
/// is a dash; any other cell opens its details.
struct TeamNotifyCellButton: View {
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let person: TeamNotifyPerson
    let rule: TeamNotifyRule
    var compact = false

    var body: some View {
        let cell = person.cell(rule)
        let view = TeamNotifyRules.cellView(cell)
        let sentence = TeamNotifyRules.cellSentence(cell, username: person.username,
                                                    place: TeamNotifyRules.placeName(rule.place, top: team.name))
        let open = model.detail == .cell(userId: person.userId, ruleId: rule.ruleId)
        Button { model.toggle(.cell(userId: person.userId, ruleId: rule.ruleId)) } label: {
            let mark = TeamNotifyMark(tone: view.tone)
            let word = view.word.map {
                Text(verbatim: $0)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                    .foregroundColor(TeamNotifyMark.color(view.tone))
                    .multilineTextAlignment(compact ? .center : .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Group {
                if compact {
                    VStack(spacing: 3) { mark; word }
                } else {
                    HStack(spacing: 6) { word; mark }
                }
            }
            .padding(4)
            .background(RoundedRectangle(cornerRadius: 6).fill(open ? TeamSheetLook.accent.opacity(0.12) : Color.clear))
        }
        .buttonStyle(.plain)
        .disabled(view.tone == .blank)
        .accessibilityLabel(Text(verbatim: sentence))
    }
}

/// The checkup by folder on a phone: a group for each rule, a line for each teammate with their cell.
struct TeamNotifyByFolder: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let checkup: TeamNotifyCheckup
    let columns: [TeamNotifyRule]

    var body: some View {
        ForEach(columns) { rule in
            VStack(alignment: .leading, spacing: 0) {
                TeamNotifyPlaceTitle(rule: rule, team: team)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                ForEach(checkup.people) { person in
                    TeamRowDivider()
                    HStack(spacing: 8) {
                        TeamNotifyWhoButton(dialog: dialog, model: model, team: team, person: person, from: rule.ruleId)
                        Spacer(minLength: 8)
                        TeamNotifyCellButton(model: model, team: team, person: person, rule: rule)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 6)
                    if let detail = model.detail, detail == .person(userId: person.userId, from: rule.ruleId) ||
                        detail == .cell(userId: person.userId, ruleId: rule.ruleId) {
                        TeamNotifyDetailView(dialog: dialog, model: model, team: team, person: person, columns: columns)
                            .padding(.horizontal, 10)
                            .padding(.bottom, 10)
                    }
                }
            }
            .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
            // TeamNotificationsView.swift: the rule a folder's settings opened the checkup on is lit.
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(TeamSheetLook.accent, lineWidth: model.litRule == rule.ruleId ? 2 : 0))
            .id(Self.groupAnchor(rule.ruleId))
        }
    }

    static func groupAnchor(_ ruleId: Int) -> String { "team-notify-rule-group-\(ruleId)" }
}

/// A rule's place with what starts it, as a column's or a group's title.
struct TeamNotifyPlaceTitle: View {
    let rule: TeamNotifyRule
    let team: TeamDialogTeam

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: rule.trigger == "off" ? "bell.slash" : rule.trigger == "focus" ? "scope" : "bell")
                .font(.system(size: 12))
                .foregroundColor(TeamSheetLook.detail)
                .accessibilityHidden(true)
            Text(verbatim: TeamNotifyRules.placeName(rule.place, top: team.name))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            if rule.required {
                Image(systemName: "lock.fill").font(.system(size: 10)).foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
            }
        }
    }
}

/// The checkup by folder where the sheet is wide: the web's grid, a column for each rule and a row for each teammate,
/// scrolling sideways when the rules outgrow the sheet.
struct TeamNotifyGrid: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let checkup: TeamNotifyCheckup
    let columns: [TeamNotifyRule]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ScrollView(.horizontal, showsIndicators: true) {
                Grid(alignment: .center, horizontalSpacing: 10, verticalSpacing: 8) {
                    GridRow {
                        Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                        ForEach(columns) { rule in
                            // TeamNotificationsView.swift: the rule a folder's settings opened the checkup on is lit,
                            // its column's title outlined as the web's lit column head is (reader_team.js, reader.css).
                            TeamNotifyPlaceTitle(rule: rule, team: team)
                                .frame(width: 110)
                                .padding(.vertical, 4)
                                .overlay(RoundedRectangle(cornerRadius: 8)
                                    .stroke(TeamSheetLook.accent, lineWidth: model.litRule == rule.ruleId ? 2 : 0))
                                .id(Self.columnAnchor(rule.ruleId))
                        }
                    }
                    ForEach(checkup.people) { person in
                        Divider()
                        GridRow {
                            TeamNotifyWhoButton(dialog: dialog, model: model, team: team, person: person)
                                .gridColumnAlignment(.leading)
                            ForEach(columns) { rule in
                                TeamNotifyCellButton(model: model, team: team, person: person, rule: rule, compact: true)
                                    .frame(width: 110)
                            }
                        }
                    }
                }
                .padding(14)
            }
            if let detail = model.detail, let person = checkup.person(detail.userId) {
                TeamNotifyDetailView(dialog: dialog, model: model, team: team, person: person, columns: columns)
                    .padding(.horizontal, 10)
                    .padding(.bottom, 10)
            }
        }
        .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
    }

    static func columnAnchor(_ ruleId: Int) -> String { "team-notify-rule-column-\(ruleId)" }
}

/// The checkup by channel: a card for each teammate with their phone, browser and email side by side, each that
/// channel's state and its reason in a few words, and the rules reaching them under it.
struct TeamNotifyByChannel: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let checkup: TeamNotifyCheckup
    let columns: [TeamNotifyRule]
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        ForEach(checkup.people) { person in
            VStack(alignment: .leading, spacing: 10) {
                TeamNotifyWhoButton(dialog: dialog, model: model, team: team, person: person)
                // TeamNotificationsView.swift: the three channels side by side, or one under another once the reader's
                // text size leaves a third of the card too narrow for their words.
                let cells = ForEach(TeamNotifyRules.channels, id: \.self) { channel in channelCell(person, channel) }
                if typeSize >= .xxLarge {
                    VStack(alignment: .leading, spacing: 8) { cells }
                } else {
                    HStack(alignment: .top, spacing: 8) { cells }
                }
                chips(person)
                if let detail = model.detail, detail.userId == person.userId {
                    TeamNotifyDetailView(dialog: dialog, model: model, team: team, person: person, columns: columns)
                }
            }
            .padding(14)
            .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
        }
    }

    private func channelCell(_ person: TeamNotifyPerson, _ channel: String) -> some View {
        let cell = TeamNotifyRules.channelCell(person, channel: channel, rules: columns)
        let open = model.detail == .channel(userId: person.userId, channel: channel)
        return Button { model.toggle(.channel(userId: person.userId, channel: channel)) } label: {
            VStack(alignment: .leading, spacing: 4) {
                TeamNotifyMark(tone: cell.tone)
                Label {
                    Text(verbatim: TeamNotifyRules.channelName(channel))
                } icon: {
                    Image(systemName: TeamNotifyChannelSymbol.of(channel))
                }
                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
                Text(verbatim: cell.used ? cell.word : NBLocalization.text("No rule sends here."))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(cell.tone == .good || !cell.used ? TeamSheetLook.text : TeamNotifyMark.color(cell.tone))
                    .fixedSize(horizontal: false, vertical: true)
                if !cell.dropped.isEmpty, !cell.turnedOff {
                    Text(verbatim: String(format: NBLocalization.text("Off for %@, by their choice."),
                                          TeamReadStatus.listNames(cell.dropped.map { TeamNotifyRules.placeName($0.place, top: team.name) })))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 11, .caption2))
                        .foregroundColor(TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 8).fill(open ? TeamSheetLook.accent.opacity(0.12) :
                cell.tone == .bad ? TeamSheetLook.refusal.opacity(0.08) : Color.clear))
            .opacity(cell.used ? 1 : 0.55)
        }
        .buttonStyle(.plain)
    }

    private func chips(_ person: TeamNotifyPerson) -> some View {
        let reaching = TeamNotifyRules.reaching(person, rules: columns)
        return TeamNotifyFlow(spacing: 6) {
            if reaching.isEmpty {
                Text(NBLocalization.text("None"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            }
            ForEach(reaching) { rule in
                let view = TeamNotifyRules.cellView(person.cell(rule))
                HStack(spacing: 4) {
                    TeamNotifyMark(tone: view.tone, size: 13)
                    Text(verbatim: TeamNotifyRules.placeName(rule.place, top: team.name))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(view.tone == .bad ? TeamSheetLook.refusal : TeamSheetLook.text)
                    if rule.required {
                        Image(systemName: "lock.fill").font(.system(size: 9)).foregroundColor(TeamSheetLook.detail)
                    }
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Capsule().stroke(TeamSheetLook.separator, lineWidth: 1))
            }
        }
    }
}

/// A row of chips that wraps onto as many lines as it needs.
struct TeamNotifyFlow: Layout {
    var spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(proposal.width ?? .infinity, subviews)
        return CGSize(width: rows.map(\.width).max() ?? 0, height: rows.reduce(0) { $0 + $1.height } + spacing * CGFloat(max(0, rows.count - 1)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in arrange(bounds.width, subviews) {
            var x = bounds.minX
            for index in row.indices {
                let size = subviews[index].sizeThatFits(.unspecified)
                subviews[index].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
            y += row.height + spacing
        }
    }

    private func arrange(_ width: CGFloat, _ subviews: Subviews) -> [(indices: [Int], width: CGFloat, height: CGFloat)] {
        var rows: [(indices: [Int], width: CGFloat, height: CGFloat)] = []
        var current: (indices: [Int], width: CGFloat, height: CGFloat) = ([], 0, 0)
        for index in subviews.indices {
            let size = subviews[index].sizeThatFits(.unspecified)
            let next = current.indices.isEmpty ? size.width : current.width + spacing + size.width
            if next > width, !current.indices.isEmpty {
                rows.append(current)
                current = ([index], size.width, size.height)
            } else {
                current = (current.indices + [index], next, max(current.height, size.height))
            }
        }
        if !current.indices.isEmpty { rows.append(current) }
        return rows
    }
}

/// The details of what was opened: a teammate's channels and devices, a cell's channels for its rule, or one channel
/// with the rules on it and its devices. Devices show only where the server gave them (TeamNotifyRules.devices).
struct TeamNotifyDetailView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let person: TeamNotifyPerson
    let columns: [TeamNotifyRule]

    private var fmt: TeamNotifyFormats { TeamNotifyFormats(now: model.clock()) }

    var body: some View {
        let own = person.userId == dialog.viewer.userId
        let parts = self.parts(own: own)
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 8) {
                TeamNotifyFace(team: team, userId: person.userId, username: person.username, size: 22)
                Text(verbatim: parts.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(Array(parts.lines.enumerated()), id: \.offset) { _, line in
                lineView(line)
            }
            ForEach(parts.notes, id: \.self) { note in
                TeamDetailLine(text: note)
            }
            if let devices = parts.devices {
                TeamFieldLabel(text: NBLocalization.text("Devices"))
                if devices.isEmpty {
                    TeamDetailLine(text: NBLocalization.text("No phone, tablet or browser has reported in."))
                }
                ForEach(Array(devices.enumerated()), id: \.offset) { _, device in
                    let view = TeamNotifyRules.deviceView(device, fmt: fmt)
                    HStack(alignment: .top, spacing: 8) {
                        TeamNotifyMark(tone: view.tone)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: view.name + "  " + view.platform)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                            TeamDetailLine(text: view.reason, color: TeamSheetLook.text)
                            TeamDetailLine(text: view.dates.joined(separator: " "))
                        }
                    }
                }
            }
            HStack(spacing: 8) {
                TeamButton(title: TeamNotifyRules.testButton(own: own, username: person.username), style: .secondary) {
                    model.openTest(userId: person.userId)
                }
                TeamButton(title: NBLocalization.text("Close"), style: .plain) { model.detail = nil }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
    }

    private func lineView(_ line: TeamNotifyDetailLine) -> some View {
        HStack(alignment: .top, spacing: 8) {
            TeamNotifyMark(tone: line.tone)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: line.label)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                TeamDetailLine(text: line.sentence, color: TeamSheetLook.text)
            }
        }
    }

    private func parts(own: Bool) -> (title: String, lines: [TeamNotifyDetailLine], notes: [String], devices: [TeamNotifyDevice]?) {
        switch model.detail {
        case let .cell(_, ruleId):
            guard let rule = columns.first(where: { $0.ruleId == ruleId }) else { break }
            let place = TeamNotifyRules.placeName(rule.place, top: team.name)
            let cell = person.cell(rule)
            return (TeamNotifyRules.cellSentence(cell, username: person.username, place: place),
                    TeamNotifyRules.cellLines(rule, cell, username: person.username, place: place, fmt: fmt), [], nil)
        case let .channel(_, channel):
            let cell = TeamNotifyRules.channelCell(person, channel: channel, rules: columns)
            let lines = TeamNotifyRules.channelLines(cell, username: person.username, top: team.name, fmt: fmt)
            return (TeamNotifyRules.channelTitle(channel, username: person.username, own: own), [lines.line], lines.notes,
                    TeamNotifyRules.devices(person, channel: channel))
        default:
            break
        }
        return (TeamNotifyRules.personTitle(person, own: own), TeamNotifyRules.personLines(person, fmt: fmt), [],
                TeamNotifyRules.devices(person, channel: nil))
    }
}

/// The key under the checkup.
struct TeamNotifyLegend: View {
    let byFolder: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(TeamNotifyRules.legend(byFolder: byFolder).enumerated()), id: \.offset) { _, item in
                HStack(alignment: .top, spacing: 8) {
                    TeamNotifyMark(tone: item.tone, size: 14)
                    TeamDetailLine(text: item.text)
                }
            }
        }
        .padding(.horizontal, 4)
    }
}

// MARK: - The rules

/// The rules the viewer sees, read only here: each with its place, what it sends, whether it is required and who set
/// it. Each row keeps its rule's id and place, for the rule editor to open from it.
struct TeamNotifyRulesGroup: View {
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let columns: [TeamNotifyRule]
    /// Opens a rule's place in its editor (TeamRuleEditorView.swift).
    var open: ((TeamNotifyRule) -> Void)? = nil

    private var fmt: TeamNotifyFormats { TeamNotifyFormats(now: model.clock()) }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Rules")) {
            ForEach(Array(columns.enumerated()), id: \.element.id) { index, rule in
                if index > 0 { TeamRowDivider() }
                if let open {
                    Button { open(rule) } label: {
                        HStack(alignment: .center, spacing: 4) {
                            row(rule)
                            Spacer(minLength: 0)
                            Image(systemName: "chevron.forward")
                                .font(.system(size: 13, weight: .semibold))
                                .foregroundColor(TeamSheetLook.detail)
                                .padding(.trailing, 14)
                                .accessibilityHidden(true)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint(String(format: NBLocalization.text("Change the team notifications for %@"),
                                              TeamNotifyRules.placeName(rule.place, top: team.name)))
                } else {
                    row(rule)
                }
            }
        }
    }

    private func row(_ rule: TeamNotifyRule) -> some View {
        let names: ([Int]) -> String = { ids in
            TeamReadStatus.listNames(ids.compactMap { id in team.members.first { $0.userId == id }?.username })
        }
        let titleOf: (Int) -> String? = { folderId in
            model.listing?.rules.first { $0.place.folderId == folderId && !$0.place.isSite }.map { TeamNotifyRules.placeName($0.place, top: team.name) }
        }
        let provenance = TeamNotifyRules.provenance(rule, fmt: fmt)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: rule.place.isSite ? "dot.radiowaves.up.forward" : "folder.fill")
                    .foregroundColor(TeamSheetLook.detail)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: TeamNotifyRules.placeName(rule.place, top: team.name))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    if let place = TeamNotifyRules.ruleWhere(rule, titleOf: titleOf) {
                        TeamDetailLine(text: place)
                    }
                }
            }
            Text(verbatim: TeamNotifyRules.ruleSentences(rule, names: names).joined(separator: " "))
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 4) {
                if rule.required { Image(systemName: "lock.fill").font(.system(size: 10)).accessibilityHidden(true) }
                Text(rule.required ? NBLocalization.text("Required") : NBLocalization.text("Optional"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
            }
            .foregroundColor(TeamSheetLook.detail)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(TeamSheetLook.background))
            if !provenance.isEmpty {
                Text(provenance.dropFirst().reduce(provenance[0].attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 13, .caption),
                                                                            bold: TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))) { text, line in
                    text + AttributedString(" ") + line.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 13, .caption),
                                                                   bold: TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                })
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("team-notify-rule-\(rule.ruleId)")
    }
}

// MARK: - Limits

/// The Limits group (design 2, 7.2). The owner sets the five limits, the three of notifications to teammates and the
/// two of posts to team channels, each saving as it changes; a value
/// out of its range shows the server's refusal under its field and the field goes back to the saved value. Everyone
/// else reads the numbers with who set them. The day's 20 emails are NewsBlur's, for every account.
struct TeamNotifyLimitsGroup: View {
    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let listing: TeamNotifyListing
    @FocusState private var focused: String?

    var body: some View {
        let rows = TeamNotifyRules.limitRows(listing)
        TeamGroup(title: NBLocalization.text("Limits")) {
            if listing.canSetLimits {
                ForEach(rows, id: \.name) { row in
                    TeamRow(title: TeamNotifyRules.limitTitle(row.name), text: TeamNotifyRules.limitHint(row)) {
                        field(row)
                        TeamErrorText(text: model.limitErrors[row.name])
                    }
                    TeamRowDivider()
                }
                VStack(alignment: .leading, spacing: 6) {
                    if TeamNotifyRules.limitsAtDefault(rows) {
                        TeamDetailLine(text: NBLocalization.text("These are NewsBlur's defaults."))
                    } else {
                        TeamButton(title: NBLocalization.text("Back to NewsBlur's defaults"), style: .plain,
                                   disabled: model.limitsBusy.contains("defaults")) { model.resetLimits() }
                    }
                    TeamDetailLine(text: NBLocalization.text("Only you, the owner, can change these."))
                    TeamErrorText(text: model.limitErrors["defaults"])
                }
                .padding(14)
            } else {
                let owner = team.members.first { $0.role == "owner" }
                let line = TeamNotifyRules.limitsLine(listing, rows: rows, owner: owner?.username, fmt: TeamNotifyFormats(now: model.clock()))
                HStack(alignment: .top, spacing: 8) {
                    if let owner { TeamNotifyFace(team: team, userId: owner.userId, username: owner.username, size: 22) }
                    Text(line.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 14, .callout),
                                         bold: TeamSheetLook.font("WhitneySSm-Medium", 14, .callout)))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(14)
                ForEach(rows, id: \.name) { row in
                    TeamRowDivider()
                    TeamRow(title: TeamNotifyRules.limitTitle(row.name)) {
                        TeamValue(title: String(row.value), detail: TeamNotifyRules.limitDefaultNote(row))
                    }
                }
            }
            TeamRowDivider()
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "envelope").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                TeamDetailLine(text: TeamNotifyRules.emailLimitLine)
            }
            .padding(14)
        }
        .onChange(of: focused) { previous, _ in
            if let previous { model.saveLimit(previous) }
        }
    }

    private func field(_ row: TeamNotifyLimit) -> some View {
        TextField(String(row.value), text: Binding(get: { model.drafts[row.name] ?? String(row.value) },
                                                   set: { model.drafts[row.name] = $0 }))
            .keyboardType(.numberPad)
            .focused($focused, equals: row.name)
            .onSubmit { model.saveLimit(row.name) }
            .disabled(model.limitsBusy.contains("defaults"))
            .frame(maxWidth: 120)
            .teamField()
            .accessibilityLabel(Text(verbatim: TeamNotifyRules.limitTitle(row.name)))
            .accessibilityIdentifier("team-notify-limit-\(row.name)")
    }
}

// MARK: - The test sheet

/// The test sheet: who it goes to and the server's refusal with when to try again before it is sent, then its results
/// as they come.
struct TeamNotifyTestSheet: View {
    /// Where "Send yourself a test" scrolls the tab to.
    static let anchor = "team-notify-test-sheet"

    @ObservedObject var model: TeamNotifyModel
    let team: TeamDialogTeam
    let sheet: TeamNotifyModel.TestSheet

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if sheet.results { results } else { compose }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 12).stroke(TeamSheetLook.accent.opacity(0.5), lineWidth: 1))
    }

    @ViewBuilder private var compose: some View {
        let fmt = TeamNotifyFormats(now: model.clock())
        Text(NBLocalization.text("Send a test notification"))
            .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
            .foregroundColor(TeamSheetLook.text)
        TeamFieldLabel(text: NBLocalization.text("To"))
        TeamChoice(options: [(TeamNotifyModel.TestTo.me.rawValue, NBLocalization.text("Me")),
                             (TeamNotifyModel.TestTo.choose.rawValue, NBLocalization.text("Choose teammates")),
                             (TeamNotifyModel.TestTo.everyone.rawValue, NBLocalization.text("Everyone"))],
                   selected: sheet.to.rawValue, disabled: sheet.busy) { value in
            model.chooseTest(TeamNotifyModel.TestTo(rawValue: value) ?? .me)
        }
        if sheet.to == .choose {
            TeamNotifyFlow(spacing: 6) {
                ForEach(team.members) { member in
                    let chosen = sheet.chosen.contains(member.userId)
                    Button { model.toggleChosen(member.userId) } label: {
                        HStack(spacing: 6) {
                            Image(systemName: chosen ? "checkmark.circle.fill" : "circle")
                                .foregroundColor(chosen ? TeamSheetLook.accent : TeamSheetLook.detail)
                            Text(verbatim: member.username)
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().stroke(chosen ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(chosen ? [.isSelected, .isButton] : .isButton)
                }
            }
        }
        TeamDetailLine(text: TeamNotifyRules.testNote(toMe: sheet.to == .me))
        if let refusal = sheet.refusal {
            TeamErrorText(text: TeamNotifyRules.refusalSentences(refusal, fmt: fmt))
        }
        HStack(spacing: 8) {
            TeamButton(title: sheet.busy ? NBLocalization.text("Sending...") : NBLocalization.text("Send test"), style: .primary,
                       disabled: !model.canSendTest) { model.sendTest() }
                .accessibilityIdentifier("team-notify-test-send")
            TeamButton(title: NBLocalization.text("Cancel"), style: .plain) { model.closeTest() }
        }
        TeamDetailLine(text: TeamNotifyRules.testLimitsLine)
    }

    @ViewBuilder private var results: some View {
        let now = model.testNow()
        let fmt = TeamNotifyFormats(now: now)
        let result = sheet.result
        let settled = TeamNotifyRules.testSettled(result, now: now, fmt: fmt)
        let recipients = result?.recipients ?? (sheet.answer?.sent ?? []).map(TeamNotifyTestRecipient.init(waiting:))
        HStack(alignment: .top, spacing: 8) {
            TeamNotifyMark(tone: settled ? .good : .sending)
            Text(verbatim: TeamNotifyRules.testSummary(result, now: now, viewerId: model.viewerId, fmt: fmt))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.updatesFrequently)
        ForEach(Array(recipients.enumerated()), id: \.offset) { _, recipient in
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    TeamNotifyFace(team: team, userId: recipient.userId, username: recipient.username ?? "?", size: 22)
                    Text(verbatim: recipient.username ?? NBLocalization.text("A former teammate"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                    if recipient.userId == model.viewerId, model.viewerId != nil {
                        Text(NBLocalization.text("You"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                            .foregroundColor(TeamSheetLook.accent)
                    }
                }
                ForEach(Array(TeamNotifyRules.recipientLines(recipient, created: result?.createdDate, now: now, fmt: fmt).enumerated()),
                        id: \.offset) { _, line in
                    testLine(TeamNotifyRules.channelName(line.channel), line.view)
                }
                ForEach(Array(recipient.devices.enumerated()), id: \.offset) { _, device in
                    testLine(device.name ?? TeamNotifyRules.platformName(device.platform),
                             TeamNotifyRules.testLine(device.channel, device.line, started: recipient.started,
                                                      created: result?.createdDate, now: now, fmt: fmt))
                        .padding(.leading, 20)
                }
            }
        }
        ForEach(Array((sheet.answer?.skipped ?? []).enumerated()), id: \.offset) { _, skipped in
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "clock").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                TeamDetailLine(text: TeamNotifyRules.refusalSentences(skipped, fmt: fmt), color: TeamSheetLook.text)
            }
        }
        TeamErrorText(text: sheet.error)
        TeamButton(title: NBLocalization.text("Done"), style: .secondary) { model.closeTest() }
    }

    private func testLine(_ label: String, _ view: TeamNotifyTestLineView) -> some View {
        HStack(alignment: .top, spacing: 8) {
            TeamNotifyMark(tone: view.tone, size: 15)
            (Text(verbatim: label + "  ").font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote)) +
                Text(verbatim: view.words).font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote)))
                .foregroundColor(view.tone == .bad ? TeamSheetLook.refusal : TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}
