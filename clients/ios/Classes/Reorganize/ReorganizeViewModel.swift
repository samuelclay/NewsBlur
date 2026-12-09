//
//  ReorganizeViewModel.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import Combine

/// The requests Reorganize with AI makes, so tests can answer them (ReorganizeViewModelTests.swift).
/// Every answer is the JSON object apps/reorganize/views.py returns, refusals included; nil means the
/// request itself failed.
protocol ReorganizeTransport: AnyObject {
    func get(_ path: String, completion: @escaping (ReorganizeFields?) -> Void)
    func post(_ path: String, parameters: [String: String], completion: @escaping (ReorganizeFields?) -> Void)
}

/// An answer with the parts that take long to read already read. A big account's review takes about 90 ms to
/// read into ReorganizeModels.swift's types, long enough to stall the screen on every tap, so
/// ReorganizeAnswerReader reads each answer off the main thread.
struct ReorganizeAnswer {
    let fields: ReorganizeFields
    /// The answer's own `review`, as a locks or decisions answer carries it (refusals included).
    let review: ReorganizeReview?
    /// The `proposal` of a status, propose, revise, apply or undo answer: nil when the answer has no
    /// `proposal`, and .some(nil) when it says there is none.
    let proposal: ReorganizeSummary??
    let setup: ReorganizeSetup?
    let limits: ReorganizeLimits?

    init(_ fields: ReorganizeFields) {
        self.fields = fields
        review = fields.object("review").map(ReorganizeReview.init)
        proposal = fields.raw.keys.contains("proposal") ? .some(fields.object("proposal").map(ReorganizeSummary.init)) : nil
        setup = fields.object("setup").map(ReorganizeSetup.init)
        limits = fields.object("limits").map(ReorganizeLimits.init)
    }
}

/// Reads ReorganizeViewModel.swift's answers on one background queue, in the order they came, and hands
/// each to the main thread in that same order, so an older answer is never shown over a newer one.
enum ReorganizeAnswerReader {
    static let queue = DispatchQueue(label: "com.newsblur.reorganize.read", qos: .userInitiated)

    static func read(_ fields: ReorganizeFields?, then completion: @escaping (ReorganizeAnswer?) -> Void) {
        queue.async {
            let answer = fields.map(ReorganizeAnswer.init)
            DispatchQueue.main.async { completion(answer) }
        }
    }
}

/// ReorganizeViewModel.swift's transport through NewsBlurAppDelegate.m, signed in with the session cookie.
final class ReorganizeAppTransport: ReorganizeTransport {
    private var appDelegate: NewsBlurAppDelegate? { NewsBlurAppDelegate.shared() }

    func get(_ path: String, completion: @escaping (ReorganizeFields?) -> Void) {
        guard let appDelegate, let base = appDelegate.url else {
            completion(nil)
            return
        }
        appDelegate.get("\(base)\(path)", parameters: nil as Any?, success: { _, response in
            completion(Self.fields(response))
        }, failure: { _, _ in
            completion(nil)
        })
    }

    func post(_ path: String, parameters: [String: String], completion: @escaping (ReorganizeFields?) -> Void) {
        guard let appDelegate, let base = appDelegate.url else {
            completion(nil)
            return
        }
        appDelegate.post("\(base)\(path)", parameters: parameters, success: { _, response in
            completion(Self.fields(response))
        }, failure: { _, _ in
            completion(nil)
        })
    }

    private static func fields(_ response: Any?) -> ReorganizeFields? {
        guard let object = response as? [String: Any] else { return nil }
        return ReorganizeFields(object)
    }
}

enum ReorganizeStep: CaseIterable {
    case setup, review, apply
}

enum ReorganizeScreen: Equatable {
    case loading, loadFailed, setup, progress, review, confirm, applied
}

/// The setup screen's choices, as the web dialog's form.
struct ReorganizeForm: Equatable {
    static let levels = ["tidy", "reorganize", "fresh"]
    /// SITES_PER_FOLDER in reader_organizer_ai.js: how many suggested sites each folder gets.
    static let sitesPerFolder: [String: Int] = ["few": 1, "some": 3, "many": 5]
    static let setupSiteAmounts = ["few", "some", "many"]
    static let reviewSiteAmounts = ["none", "few", "some", "many"]
    static let folderSizeMin = 20
    static let folderSizeMax = 200
    static let folderSizeStep = 10
    static let defaultFolderSize = 50
    static let instructionsLimit = 4000

    var level = "reorganize"
    var findDead = true
    var findSites = true
    var siteAmount = "some"
    /// 0 is no limit.
    var maxFolderSites = ReorganizeForm.defaultFolderSize
    var instructions = ""

    /// A proposal's folder size as the slider can show it, or the default for one it can't.
    static func folderSize(from value: Int) -> Int {
        let onAStop = value >= folderSizeMin && value <= folderSizeMax && (value - folderSizeMin) % folderSizeStep == 0
        return value == 0 || onAStop ? value : defaultFolderSize
    }

    /// The folder size slider runs from the minimum to one step past the maximum, which is no limit.
    static func sliderValue(for size: Int) -> Double {
        Double(size == 0 ? folderSizeMax + folderSizeStep : size)
    }

    static func size(fromSlider value: Double) -> Int {
        let stepped = Int((value / Double(folderSizeStep)).rounded()) * folderSizeStep
        return stepped > folderSizeMax ? 0 : max(folderSizeMin, stepped)
    }

    /// The lock covering the folder at `path`: a lock covers every folder inside it (lock_for).
    static func lock(for path: [String], in locks: ReorganizeLocks) -> String? {
        guard !path.isEmpty else { return nil }
        let covered = locks.skip.contains { lockedPath in
            lockedPath.count <= path.count && Array(path.prefix(lockedPath.count)) == lockedPath
        }
        return covered ? "skip" : nil
    }

    init() {}

    /// A failed run's settings, so trying again starts from what the reader asked for.
    init(prefilledFrom proposal: ReorganizeSummary) {
        level = Self.levels.contains(proposal.level) ? proposal.level : "reorganize"
        findDead = proposal.findDead
        findSites = proposal.findSites
        siteAmount = Self.sitesPerFolder[proposal.siteAmount] != nil ? proposal.siteAmount : "some"
        maxFolderSites = Self.folderSize(from: proposal.maxFolderSites)
        instructions = proposal.instructions
    }
}

/// A decision sent to POST /reorganize/decisions. The server turns each into decision changes with
/// the rules in apps/reorganize/plan.py; the app only says what was tapped.
enum ReorganizeIntent: Equatable {
    case toggleMove(id: String)
    case route(id: String, value: String)
    case chooseFolder(id: String, key: String)
    case toggleOp(id: String)
    case dead(id: String, value: String)
    case toggleDead(id: String)
    case deadGroup(group: String, value: String)
    case toggleAdd(id: String)
    case toggleIcon(id: String)
    case bulk(folderId: String, section: String, choice: String, filter: String)
    case previewChange(kind: String, id: String)
    case level(value: String)

    var json: [String: String] {
        switch self {
        case .toggleMove(let id): return ["do": "toggle_move", "id": id]
        case .route(let id, let value): return ["do": "route", "id": id, "value": value]
        case .chooseFolder(let id, let key): return ["do": "choose_folder", "id": id, "key": key]
        case .toggleOp(let id): return ["do": "toggle_op", "id": id]
        case .dead(let id, let value): return ["do": "dead", "id": id, "value": value]
        case .toggleDead(let id): return ["do": "toggle_dead", "id": id]
        case .deadGroup(let group, let value): return ["do": "dead_group", "group": group, "value": value]
        case .toggleAdd(let id): return ["do": "toggle_add", "id": id]
        case .toggleIcon(let id): return ["do": "toggle_icon", "id": id]
        case .bulk(let folderId, let section, let choice, let filter):
            return ["do": "bulk", "folder_id": folderId, "section": section, "choice": choice, "filter": filter]
        case .previewChange(let kind, let id): return ["do": "preview_change", "kind": kind, "id": id]
        case .level(let value): return ["do": "level", "value": value]
        }
    }

    static func actions(_ intents: [ReorganizeIntent]) -> String {
        let list = intents.map { $0.json }
        guard let data = try? JSONSerialization.data(withJSONObject: list, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else { return "[]" }
        return text
    }
}

/// What the screen shows of the tapped controls before the server answers. Only the control that was
/// tapped changes: a toggle flips, a choice shows the value picked. The next answer replaces it all.
struct ReorganizeOverlay: Equatable {
    private(set) var flips: Set<String> = []
    private(set) var values: [String: String] = [:]
    private(set) var busy: Set<String> = []

    var isEmpty: Bool { flips.isEmpty && values.isEmpty && busy.isEmpty }

    mutating func apply(_ intent: ReorganizeIntent) {
        switch intent {
        case .toggleMove(let id): toggle("move:\(id)")
        case .route(let id, let value): values["route:\(id)"] = value
        case .chooseFolder(let id, let key): values["choose:\(id)"] = key
        case .toggleOp(let id): toggle("op:\(id)")
        case .dead(let id, let value): values["dead:\(id)"] = value
        case .toggleDead(let id): toggle("preview:dead:\(id)")
        case .deadGroup(let group, let value): values["dead_group:\(group)"] = value
        case .toggleAdd(let id): toggle("add:\(id)")
        case .toggleIcon(let id): toggle("icon:\(id)")
        case .bulk(let folderId, let section, _, _): busy.insert("bulk:\(folderId):\(section)")
        // The Final preview's icon ✗ turns the same icon down as the card's (preview_change in apps/reorganize/intents.py).
        case .previewChange(let kind, let id): toggle(kind == "icon" ? "icon:\(id)" : "preview:\(kind):\(id)")
        case .level(let value): values["level"] = value
        }
    }

    func flipped(_ key: String) -> Bool { flips.contains(key) }
    func value(_ key: String) -> String? { values[key] }
    func isBusy(_ key: String) -> Bool { busy.contains(key) }

    private mutating func toggle(_ key: String) {
        if flips.contains(key) { flips.remove(key) } else { flips.insert(key) }
    }
}

/// A line above the screen: why an apply or undo was refused, or that the folders were restored.
struct ReorganizeNotice: Equatable {
    var text: String
    var isError: Bool
}

/// ReorganizeViewModel.swift holds Reorganize with AI's state on iOS, as reader_organizer_ai.js does on the
/// web. It holds no decision rules: the review comes from the server, a tap flips only its own control
/// (ReorganizeOverlay), intents wait in a queue sent one request at a time, and an answer is shown once
/// nothing newer is waiting.
@MainActor
final class ReorganizeViewModel: ObservableObject {
    static let pollInterval: TimeInterval = 4
    static let recentFailureMinutes: Double = 10

    @Published private(set) var phase: ReorganizeScreen = .loading
    @Published private(set) var limits: ReorganizeLimits?
    @Published private(set) var locks = ReorganizeLocks()
    @Published private(set) var setup: ReorganizeSetup?
    @Published private(set) var proposal: ReorganizeSummary?
    @Published private(set) var review: ReorganizeReview? {
        didSet {
            if review?.previewLoaded == true { previewTried = false }
            loadPreviewIfMissing()
        }
    }
    @Published private(set) var overlay = ReorganizeOverlay()
    @Published private(set) var progress: ReorganizeProgress?

    @Published var form = ReorganizeForm()
    @Published private(set) var errorCode: String?
    @Published private(set) var notice: ReorganizeNotice?
    @Published private(set) var reviewError: String?

    @Published private(set) var proposing = false
    @Published private(set) var revising = false
    @Published private(set) var applying = false
    @Published private(set) var undoing = false
    @Published private(set) var revisitingSetup = false
    @Published private(set) var confirming = false
    @Published var askingUndo = false
    @Published var showingSkipped = false

    @Published var reviewView = "folders"
    @Published var reviewFilter = "all"
    @Published var reviseText = ""
    @Published private(set) var reviseError: String?
    @Published private(set) var reviseRefusalLimit: Int?
    @Published private(set) var reviseRefusalNextDate: String?

    /// A move row the review scrolls to and flashes, after a jump from its other side
    /// (reorganizeMoveRowId in ReorganizeReviewRows.swift).
    @Published var flashRowId: String?
    /// A card the review scrolls to, from Folders after.
    @Published var scrollToFolderId: String?

    private let transport: ReorganizeTransport
    private let now: () -> Date
    private let subscribesToSocket: Bool
    /// Runs after an apply or an undo changed the reader's folders, so the feed list loads again.
    var onFoldersChanged: (() -> Void)?
    /// Counts the feed list loads that followed an apply or undo (readerFoldersLoaded), so Set up's
    /// folder rows, drawn with the reader's own folder icons, are drawn again with the new ones.
    @Published private(set) var readerFoldersVersion = 0

    func readerFoldersLoaded() {
        readerFoldersVersion += 1
    }

    private var pendingIntents: [ReorganizeIntent] = []
    private(set) var savingDecisions = false
    private var saveWaiters: [(done: () -> Void, cancelled: () -> Void)] = []
    private var reviseFailed = false
    private var decisionsFor: String?

    private var lockSaveInFlight = false
    private var lockSaveQueued = false

    private var statusLoading = false
    private var pollTimer: Timer?
    private var closed = false

    init(transport: ReorganizeTransport = ReorganizeAppTransport(), now: @escaping () -> Date = Date.init,
         subscribesToSocket: Bool = true) {
        self.transport = transport
        self.now = now
        self.subscribesToSocket = subscribesToSocket
        if subscribesToSocket { subscribeToSocket() }
    }

    deinit {
        pollTimer?.invalidate()
    }

    /// Stops polling and socket events once the screen goes away.
    func close() {
        closed = true
        pollTimer?.invalidate()
        pollTimer = nil
        if subscribesToSocket {
            for event in Self.socketEvents { NewsBlurSocketClient.shared.unsubscribe(event: event) }
        }
    }

    // MARK: - Screens

    /// The screen the state calls for (current_screen in reader_organizer_ai.js).
    var screen: ReorganizeScreen {
        if phase == .loading || phase == .loadFailed { return phase }
        let status = proposal?.status
        if status == "working" { return .progress }
        if status == "ready" && !revisitingSetup { return confirming ? .confirm : .review }
        if (status == "applying" || status == "applied") && !revisitingSetup { return .applied }
        return .setup
    }

    var currentStep: ReorganizeStep? {
        switch screen {
        case .setup, .progress: return .setup
        case .review: return .review
        case .confirm, .applied: return .apply
        default: return nil
        }
    }

    /// A ready proposal can be set aside to start again, and returned to from setup. So can an
    /// applied one, from its applied screen. Nothing moves while an apply or undo is answering.
    func canVisit(_ step: ReorganizeStep) -> Bool {
        let status = proposal?.status
        if applying || undoing { return false }
        switch step {
        case .setup:
            return (status == "ready" && (screen == .review || screen == .confirm)) || (status == "applied" && screen == .applied)
        case .review:
            return status == "ready" && (screen == .setup || screen == .confirm)
        case .apply:
            return status == "applied" && screen == .setup
        }
    }

    func visit(_ step: ReorganizeStep) {
        guard canVisit(step) else { return }
        revisitingSetup = step == .setup
        confirming = false
        askingUndo = false
        notice = nil
    }

    // MARK: - Status

    /// Sends a request and hands back its answer read off the main thread (ReorganizeAnswerReader).
    private func get(_ path: String, completion: @escaping (ReorganizeAnswer?) -> Void) {
        transport.get(path) { fields in ReorganizeAnswerReader.read(fields, then: completion) }
    }

    private func post(_ path: String, parameters: [String: String], completion: @escaping (ReorganizeAnswer?) -> Void) {
        transport.post(path, parameters: parameters) { fields in ReorganizeAnswerReader.read(fields, then: completion) }
    }

    func start() {
        loadStatus()
    }

    func retryLoad() {
        phase = .loading
        loadStatus()
    }

    func loadStatus(quiet: Bool = false) {
        guard !closed else { return }
        statusLoading = true
        get(statusPath) { [weak self] answer in
            guard let self, !self.closed else { return }
            self.statusLoading = false
            guard let answer, answer.fields.int("code") == 1 else {
                if self.phase == .loading { self.phase = .loadFailed }
                self.updatePolling()
                return
            }
            self.update(answer)
        }
    }

    /// Takes the answer of status, propose, revise, apply or undo, using whichever of limits, locks,
    /// setup and proposal it carries.
    func update(_ answer: ReorganizeAnswer) {
        if let limits = answer.limits { self.limits = limits }
        if let setup = answer.setup {
            self.setup = setup
            // The locks are read from the setup rows locked on their own, never from `locks`, so a
            // legacy "keep" lock is saved back as "skip" with the next lock change (contract: Locks).
            if !lockSaveInFlight { self.locks = ReorganizeLocks(skip: setup.ownLockPaths) }
        }
        if let proposal = answer.proposal {
            setProposal(proposal)
        }
        phase = .setup
        updatePolling()
    }

    private func setProposal(_ incoming: ReorganizeSummary?) {
        let previous = proposal
        let changed = previous == nil || incoming == nil || previous?.id != incoming?.id || previous?.status != incoming?.status
        var incoming = incoming
        if !changed, var working = incoming, working.status == "working" {
            working.progress = Self.newerProgress(previous?.progress, working.progress)
            incoming = working
        }
        if changed {
            revisitingSetup = false
            confirming = false
            askingUndo = false
            showingSkipped = false
            if let incoming, incoming.status == "failed" {
                form = ReorganizeForm(prefilledFrom: incoming)
            } else if previous == nil, let incoming {
                // How big a folder can get is a standing preference, so setup opens on the size the
                // reader's last proposal used.
                form.maxFolderSites = ReorganizeForm.folderSize(from: incoming.maxFolderSites)
            }
            // A revision that fails leaves the proposal it revised as the current one, so its error
            // belongs beside the revise box.
            if let previous, let incoming, previous.revises != nil, previous.status == "working",
               incoming.id == previous.revises, incoming.status == "ready" {
                let failed = incoming.failedRevision
                let failedCode = failed?.id == previous.id ? failed?.error : nil
                setReviseError(failedCode ?? errorCode ?? "run_failed", failed: true)
                errorCode = nil
            }
        }
        proposal = incoming
        progress = incoming?.status == "working" ? Self.newerProgress(changed ? nil : progress, incoming?.progress) : nil
        adoptReview(from: incoming)
    }

    /// The review on a ready proposal becomes the one on screen, unless decisions are still being
    /// saved, whose answer brings a newer one.
    private func adoptReview(from summary: ReorganizeSummary?) {
        guard let summary, summary.status == "ready", let incoming = summary.review else {
            if summary?.status != "ready" {
                review = nil
                overlay = ReorganizeOverlay()
            }
            return
        }
        if decisionsFor != summary.id {
            decisionsFor = summary.id
            pendingIntents = []
            reviewView = "folders"
            reviewFilter = "all"
            reviewError = nil
            if summary.revises != nil { reviseText = "" }
            restoreFailedRevision(summary)
            review = incoming
            overlay = ReorganizeOverlay()
            return
        }
        if !savingDecisions && pendingIntents.isEmpty {
            review = incoming
            overlay = ReorganizeOverlay()
        }
    }

    /// A reopened screen says why the last revision of the proposal on screen failed, with its request
    /// back in the box to try again, while that failure is recent.
    private func restoreFailedRevision(_ summary: ReorganizeSummary) {
        guard let failed = summary.failedRevision, let finished = ReorganizeWords.parseDate(failed.finishedDate),
              now().timeIntervalSince(finished) <= Self.recentFailureMinutes * 60 else { return }
        if reviseError == nil { setReviseError(failed.error ?? "run_failed", failed: true) }
        if reviseText.isEmpty { reviseText = failed.request }
    }

    static func newerProgress(_ current: ReorganizeProgress?, _ incoming: ReorganizeProgress?) -> ReorganizeProgress? {
        guard let current else { return incoming }
        guard let incoming else { return current }
        return incoming.done >= current.done ? incoming : current
    }

    // MARK: - Polling and socket

    private static let socketEvents = ["reorganize:start", "reorganize:progress", "reorganize:ready", "reorganize:error"]

    private func subscribeToSocket() {
        let socket = NewsBlurSocketClient.shared
        socket.subscribe(event: "reorganize:progress") { [weak self] data in
            Task { @MainActor in self?.handleSocket("progress", data) }
        }
        socket.subscribe(event: "reorganize:ready") { [weak self] data in
            Task { @MainActor in self?.handleSocket("ready", data) }
        }
        socket.subscribe(event: "reorganize:error") { [weak self] data in
            Task { @MainActor in self?.handleSocket("error", data) }
        }
    }

    /// Events for the proposal on screen; events for any other proposal are ignored.
    func handleSocket(_ type: String, _ data: Any) {
        let fields = ReorganizeFields((data as? [Any])?.first ?? data)
        guard !closed, let proposal, fields.string("proposal_id") == proposal.id else { return }
        switch type {
        case "progress":
            progress = Self.newerProgress(progress, ReorganizeProgress(fields))
            // The checklist's step states come from the server, worked out from the same progress.
            if !statusLoading { loadStatus(quiet: true) }
        case "ready":
            loadStatus()
        case "error":
            errorCode = fields.string("code").flatMap { $0.isEmpty ? nil : $0 } ?? "run_failed"
            loadStatus()
        default:
            break
        }
    }

    private func updatePolling() {
        if !closed && proposal?.status == "working" {
            guard pollTimer == nil else { return }
            pollTimer = Timer.scheduledTimer(withTimeInterval: Self.pollInterval, repeats: false) { [weak self] _ in
                Task { @MainActor in
                    guard let self else { return }
                    self.pollTimer = nil
                    self.loadStatus(quiet: true)
                }
            }
        } else {
            pollTimer?.invalidate()
            pollTimer = nil
        }
    }

    // MARK: - Setup

    var sitesSent: Int { setup?.sitesSent ?? 0 }

    var proposeRefusal: String? {
        ReorganizeWords.proposeRefusal(limits: limits, sites: sitesSent)
    }

    /// The error shown over setup: one this screen met, or why the last run failed.
    var setupErrorCode: String? {
        if let errorCode { return errorCode }
        if proposal?.status == "failed" { return proposal?.error ?? "run_failed" }
        return nil
    }

    func propose() {
        guard !proposing, proposeRefusal == nil else { return }
        proposing = true
        errorCode = nil
        notice = nil
        let form = self.form
        post("/reorganize/propose", parameters: [
            "level": form.level,
            "find_dead": form.findDead ? "true" : "false",
            "instructions": form.instructions,
            "find_sites": form.findSites ? "true" : "false",
            "site_amount": form.siteAmount,
            "max_folder_sites": String(form.maxFolderSites),
        ]) { [weak self] answer in
            guard let self, !self.closed else { return }
            self.proposing = false
            if let answer, answer.fields.int("code") == 1 {
                self.update(answer)
                return
            }
            if let limits = answer?.limits { self.limits = limits }
            let reason = answer?.fields.string("reason")
            if reason == "already_running" {
                self.loadStatus()
                return
            }
            // A refusal the fresh limits already explain shows once, in the refusal line.
            self.errorCode = self.proposeRefusal != nil ? nil : (reason ?? "request_failed")
        }
    }

    func setLevel(_ level: String) {
        form.level = level
    }

    // MARK: - Locks

    func isLocked(_ path: [String]) -> Bool {
        ReorganizeForm.lock(for: path, in: locks) != nil
    }

    func isOwnLock(_ path: [String]) -> Bool {
        locks.isOwnLock(path)
    }

    /// Locked with its parent: covered by a lock on a folder it sits in.
    func isLockedWithParent(_ path: [String]) -> Bool {
        path.count > 1 && ReorganizeForm.lock(for: Array(path.dropLast()), in: locks) != nil
    }

    var lockedFolderCount: Int {
        locks.skip.count
    }

    func toggleLock(_ path: [String]) {
        guard !path.isEmpty, !isLockedWithParent(path) else { return }
        locks = locks.with(path, locked: !locks.isOwnLock(path))
        notice = nil
        if errorCode == "locks_failed" { errorCode = nil }
        saveLocks()
    }

    /// Saves the locks, one request at a time; a toggle made while one is answering is sent after it,
    /// and only the answer to the latest is shown.
    private func saveLocks() {
        if lockSaveInFlight {
            lockSaveQueued = true
            return
        }
        lockSaveInFlight = true
        lockSaveQueued = false
        var parameters = ["keep": "[]", "skip": Self.json(locks.skip)]
        if let proposal, proposal.status == "ready" { parameters["proposal_id"] = proposal.id }
        post("/reorganize/locks", parameters: withPreview(parameters)) { [weak self] answer in
            guard let self, !self.closed else { return }
            self.lockSaveInFlight = false
            if self.lockSaveQueued {
                self.saveLocks()
                return
            }
            guard let answer, answer.fields.int("code") == 1 else {
                self.errorCode = "locks_failed"
                self.loadStatus()
                return
            }
            if let setup = answer.setup { self.setup = setup }
            if let review = answer.review, !self.savingDecisions, self.pendingIntents.isEmpty {
                self.review = review
                self.overlay = ReorganizeOverlay()
            }
        }
    }

    private static func json(_ value: Any) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: value),
              let text = String(data: data, encoding: .utf8) else { return "[]" }
        return text
    }

    // MARK: - Decisions

    /// Flips the tapped control at once, queues the intent, and sends it unless a save is answering.
    func decide(_ intent: ReorganizeIntent) {
        guard let proposal, proposal.status == "ready", review != nil else { return }
        overlay.apply(intent)
        pendingIntents.append(intent)
        dismissReviseFailure()
        if reviewError != nil { reviewError = nil }
        sendDecisions()
    }

    var hasUnsavedDecisions: Bool { savingDecisions || !pendingIntents.isEmpty }

    private func sendDecisions() {
        guard !savingDecisions, !pendingIntents.isEmpty, let proposalId = decisionsFor else { return }
        let batch = pendingIntents
        pendingIntents = []
        savingDecisions = true
        post("/reorganize/decisions", parameters: withPreview([
            "proposal_id": proposalId,
            "actions": ReorganizeIntent.actions(batch),
        ])) { [weak self] answer in
            guard let self, !self.closed else { return }
            self.savingDecisions = false
            guard proposalId == self.decisionsFor else { return }
            if let answer, answer.fields.int("code") == 1 {
                if !self.pendingIntents.isEmpty {
                    self.sendDecisions()
                    return
                }
                if let review = answer.review {
                    self.review = review
                }
                self.overlay = ReorganizeOverlay()
                self.runSaveWaiters()
                return
            }
            // A refusal drops every choice not yet saved and shows what the server has.
            self.pendingIntents = []
            self.overlay = ReorganizeOverlay()
            if let review = answer?.review { self.review = review }
            self.cancelSaveWaiters()
            let reason = answer?.fields.string("reason")
            self.reviewError = ["replaced", "already_applied", "not_ready", "not_found"].contains(reason ?? "")
                ? reason
                : "decisions_failed"
            self.loadStatus(quiet: true)
        }
    }

    /// Runs `done` once every decision is saved, or `cancelled` if a save fails first.
    private func afterSaves(_ done: @escaping () -> Void, cancelled: @escaping () -> Void) {
        if !hasUnsavedDecisions {
            done()
            return
        }
        saveWaiters.append((done, cancelled))
    }

    private func runSaveWaiters() {
        let waiters = saveWaiters
        saveWaiters = []
        waiters.forEach { $0.done() }
    }

    private func cancelSaveWaiters() {
        let waiters = saveWaiters
        saveWaiters = []
        waiters.forEach { $0.cancelled() }
    }

    // MARK: - Review state with the tapped controls

    /// The view shown: the "In two folders" filter only reads in All moves (effective_review_view).
    var effectiveReviewView: String {
        if reviewView == "preview" { return "preview" }
        return reviewFilter == "both" ? "list" : reviewView
    }

    func setReviewView(_ view: String) {
        reviewView = view
        if view != "preview" && reviewFilter == "both" { reviewFilter = "all" }
        previewTried = false
        loadPreviewIfMissing()
    }

    // MARK: - Final preview

    /// Requests ask for the Final preview only while it shows: it names every site the reader follows,
    /// the largest part of the review after the moves (apps/reorganize/views.py _wants_preview).
    private var wantsPreview: Bool { effectiveReviewView == "preview" }

    private var statusPath: String { wantsPreview ? "/reorganize/status?preview=1" : "/reorganize/status" }

    private func withPreview(_ parameters: [String: String]) -> [String: String] {
        var parameters = parameters
        if wantsPreview { parameters["preview"] = "1" }
        return parameters
    }

    private var previewLoading = false
    /// Set once a request for the preview was answered or failed, so an answer without one isn't asked
    /// again until the reader switches views, and the spinner gives way.
    @Published private var previewTried = false

    /// Fetches the Final preview when it shows and the review in hand was worked out without it, as
    /// one from before the switch to Final preview was.
    private func loadPreviewIfMissing() {
        guard wantsPreview, let review, !review.previewLoaded, !previewLoading, !previewTried, !closed else { return }
        previewLoading = true
        get(statusPath) { [weak self] answer in
            guard let self, !self.closed else { return }
            self.previewLoading = false
            self.previewTried = true
            guard let answer, answer.fields.int("code") == 1 else { return }
            self.update(answer)
        }
    }

    /// The Final preview is on its way: the review in hand has none and the request for it hasn't
    /// been answered yet.
    var previewPending: Bool { (review.map { !$0.previewLoaded } ?? false) && !previewTried }

    func setReviewFilter(_ filter: String) {
        guard effectiveReviewView != "preview" else { return }
        reviewFilter = filter
    }

    var availableFilters: [String] {
        (review?.adds.isEmpty ?? true) ? ["all", "open", "no", "both"] : ["all", "open", "no", "both", "suggested"]
    }

    func filterCount(_ filter: String) -> Int? {
        guard let tally = review?.tally else { return nil }
        switch filter {
        case "open": return tally["open"]
        case "no": return tally["rejected"]
        case "both": return tally["two_folders"]
        case "suggested": return tally["suggested"]
        default: return nil
        }
    }

    func sidePressed(_ move: ReorganizeMove, _ side: ReorganizeSide) -> Bool {
        side.pressed != overlay.flipped("move:\(move.id)")
    }

    func routePressed(_ move: ReorganizeMove) -> String {
        overlay.value("route:\(move.id)") ?? move.route.pressed
    }

    func opApproved(_ op: ReorganizeOp) -> Bool {
        op.approved != overlay.flipped("op:\(op.id)")
    }

    func deadAction(_ dead: ReorganizeDead) -> String {
        overlay.value("dead:\(dead.id)") ?? dead.action
    }

    func deadGroupPressed(_ group: ReorganizeDeadGroup) -> String? {
        overlay.value("dead_group:\(group.group)") ?? group.pressed
    }

    func addRejected(_ add: ReorganizeAdd) -> Bool {
        add.rejected != overlay.flipped("add:\(add.id)")
    }

    func iconSkipped(_ icon: ReorganizeFolderIcon) -> Bool {
        (icon.state == "skipped") != overlay.flipped("icon:\(icon.id)")
    }

    func previewIconSkipped(_ node: ReorganizePreviewNode) -> Bool {
        guard let id = node.iconId else { return node.icon == "skipped" }
        return (node.icon == "skipped") != overlay.flipped("icon:\(id)")
    }

    func previewDeclined(_ site: ReorganizePreviewSite) -> Bool {
        guard let kind = site.changeKind, let id = site.changeId else { return site.declined != nil }
        return (site.declined != nil) != overlay.flipped("preview:\(kind):\(id)")
    }

    func suggestLevel() -> String {
        overlay.value("level") ?? review?.suggest.level ?? "none"
    }

    func chosenKey(_ move: ReorganizeMove) -> String? {
        overlay.value("choose:\(move.id)")
    }

    func isBulkBusy(folderId: String, section: String) -> Bool {
        overlay.isBusy("bulk:\(folderId):\(section)")
    }

    func folder(_ id: String?) -> ReorganizeFolder? {
        guard let id else { return nil }
        return review?.folders[id]
    }

    func folderName(_ id: String?) -> String {
        guard let id else { return ReorganizeWords.topLevel() }
        if let folder = folder(id) { return ReorganizeWords.folderName(folder) }
        return id == "[]" ? ReorganizeWords.topLevel() : ""
    }

    func siteTitle(_ feedId: String) -> String {
        if let title = review?.titles[feedId] { return title }
        if let suggested = proposal?.suggestedFeeds[feedId] { return suggested.title }
        return feedId
    }

    /// Jumps from one side of a move to its other row, in By folder.
    func jump(to move: ReorganizeMove, from side: String) {
        if reviewView != "folders" || reviewFilter != "all" {
            reviewView = "folders"
            reviewFilter = "all"
        }
        flashRowId = reorganizeMoveRowId(move.id, side: side == "in" ? "out" : "in")
    }

    func goToFolder(_ folderId: String) {
        if reviewView == "preview" { reviewView = "folders" }
        if reviewFilter != "all" { reviewFilter = "all" }
        scrollToFolderId = folderId
    }

    // MARK: - Revise

    private func setReviseError(_ code: String?, limit: Int? = nil, nextDate: String? = nil, failed: Bool = false) {
        reviseError = code
        reviseRefusalLimit = code == nil ? nil : limit
        reviseRefusalNextDate = code == nil ? nil : nextDate
        reviseFailed = code != nil && failed
    }

    /// A revision's failure goes once the reader edits the box or changes a decision.
    func dismissReviseFailure() {
        guard reviseFailed else { return }
        setReviseError(nil)
    }

    var reviseErrorText: String? {
        guard let reviseError else { return nil }
        return ReorganizeWords.reviseError(reviseError, limit: reviseRefusalLimit, nextDate: reviseRefusalNextDate)
    }

    func revise() {
        guard !revising, let proposal else { return }
        let request = reviseText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !request.isEmpty else {
            setReviseError("empty_request")
            return
        }
        revising = true
        setReviseError(nil)
        afterSaves({ [weak self] in
            guard let self else { return }
            self.post("/reorganize/revise", parameters: ["proposal_id": proposal.id, "request": request]) { [weak self] answer in
                guard let self, !self.closed else { return }
                self.revising = false
                if let answer, answer.fields.int("code") == 1 {
                    self.update(answer)
                    return
                }
                if let limits = answer?.limits { self.limits = limits }
                let reason = answer?.fields.string("reason")
                if reason == "already_running" {
                    self.loadStatus()
                    return
                }
                self.setReviseError(reason ?? "request_failed", limit: answer?.fields.int("limit"), nextDate: answer?.fields.string("next_date"))
            }
        }, cancelled: { [weak self] in
            self?.revising = false
        })
    }

    // MARK: - Apply

    var canApply: Bool { limits?.canApply ?? review?.canApply ?? true }

    func askToApply() {
        guard let review, review.tally["approved"] > 0, proposal?.status == "ready" else { return }
        notice = nil
        afterSaves({ [weak self] in
            self?.confirming = true
        }, cancelled: {})
    }

    func backToReview() {
        guard !applying else { return }
        confirming = false
    }

    func apply() {
        guard !applying, let proposal, proposal.status == "ready" else { return }
        applying = true
        notice = nil
        afterSaves({ [weak self] in
            guard let self else { return }
            self.post("/reorganize/apply", parameters: ["proposal_id": proposal.id]) { [weak self] answer in
                guard let self else { return }
                self.applying = false
                let reason = answer?.fields.int("code") == -1 ? answer?.fields.string("reason") : nil
                if let answer, answer.fields.int("code") == 1 {
                    self.onFoldersChanged?()
                    guard !self.closed else { return }
                    self.update(answer)
                    return
                }
                // A failed request may have applied some or all of it; already_applied may be another client's.
                if reason == nil || reason == "already_applied" { self.onFoldersChanged?() }
                guard !self.closed else { return }
                if let limits = answer?.limits { self.limits = limits }
                if reason == "archive_required" { return }
                self.showServerState(proposalId: proposal.id, code: reason == "not_ready" ? "apply_not_ready" : (reason ?? "apply_failed"))
            }
        }, cancelled: { [weak self] in
            self?.applying = false
        })
    }

    /// After a refusal or a failed request, shows the proposal as the server has it now, with `code`
    /// explained above it, unless the request went through after all.
    private func showServerState(proposalId: String, code: String) {
        get(statusPath) { [weak self] answer in
            guard let self, !self.closed else { return }
            guard let answer, answer.fields.int("code") == 1 else {
                self.notice = ReorganizeNotice(text: ReorganizeWords.errorMessage(code), isError: true)
                return
            }
            var code: String? = code
            let incoming = answer.proposal ?? nil
            let same = incoming?.id == proposalId
            if same && code == "apply_failed" && incoming?.status != "ready" { code = nil }
            if same && code == "undo_failed" && incoming?.status == "undone" {
                self.notice = ReorganizeNotice(text: NBLocalization.text("Your folders are back to how they were before the reorganization."), isError: false)
                code = nil
            }
            if let code { self.notice = ReorganizeNotice(text: ReorganizeWords.errorMessage(code), isError: true) }
            self.update(answer)
        }
    }

    // MARK: - Undo

    func undo() {
        guard !undoing, let proposal, proposal.canUndo else { return }
        undoing = true
        notice = nil
        post("/reorganize/undo", parameters: ["proposal_id": proposal.id]) { [weak self] answer in
            guard let self else { return }
            let reason = answer?.fields.int("code") == -1 ? answer?.fields.string("reason") : nil
            self.undoing = false
            if let answer, answer.fields.int("code") == 1 {
                self.onFoldersChanged?()
                guard !self.closed else { return }
                self.notice = ReorganizeNotice(text: NBLocalization.text("Your folders are back to how they were before the reorganization."), isError: false)
                self.update(answer)
                return
            }
            if reason == nil || reason == "not_applied" { self.onFoldersChanged?() }
            guard !self.closed else { return }
            self.askingUndo = false
            self.showServerState(proposalId: proposal.id, code: reason ?? "undo_failed")
        }
    }

    func askUndo() {
        guard let proposal, proposal.canUndo, !undoing else { return }
        notice = nil
        askingUndo = true
    }

    func reorganizeAgain() {
        visit(.setup)
    }

    // MARK: - Growth prompt

    /// Counts what became of the organize invitation (POST /reorganize/prompt).
    static func recordPromptEvent(_ event: String, transport: ReorganizeTransport = ReorganizeAppTransport()) {
        transport.post("/reorganize/prompt", parameters: ["event": event]) { _ in }
    }
}
