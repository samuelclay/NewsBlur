//
//  RelevanceLearnedModel.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// RelevanceLearnedModel.swift: the state of "What relevance has learned" (RelevanceLearnedView.swift) and every request
/// it makes, by the rules of RelevanceLearned.swift. Each list is kept apart by what it lists and whose side, so
/// switching between Yours and the team never mixes their rows, and an answer for one lands only in its own list. A
/// side's header and its interests are asked once when the side is first shown, whichever tab is open, since the
/// header's rule needs the interests (RelevanceLearned.swift header).

/// What is typed and chosen on a side's Interests tab, and the one edit that waits for its answer.
struct RelevanceInterestState: Equatable {
    /// An interest edited in place: what its fields hold, and the label and description they opened with, which Save
    /// compares them to so only what the reader changed is sent (RelevanceLearned.swift editorEdit).
    struct Draft: Equatable {
        var label: String
        var description: String
        var openedLabel: String
        var openedDescription: String

        init(opening row: RelevanceInterestRow) {
            label = row.label
            description = row.description
            openedLabel = row.label
            openedDescription = row.description
        }
    }

    var pending: RelevanceInterestEdit?
    var addText = ""
    var addDirection = 1
    var addStrength = RelevanceLearnedRules.defaultStrength
    var editing: [String: Draft] = [:]
    var evidenceOpen: Set<String> = []
    var removedOpen = false
}

/// The line under a row that says what its change did, or why it wasn't made, with its action.
struct RelevanceRowNote {
    var failed: Bool
    var text: String
    var actionTitle: String?
    var action: (() -> Void)?
}

/// Reset's confirmation for a side.
struct RelevanceResetState: Equatable {
    var asking = false
    var word = ""
    var busy = false
    var error: String?
    var done: String?
}

@MainActor final class RelevanceLearnedModel: ObservableObject {
    typealias Rules = RelevanceLearnedRules

    let requests: TeamRequesting
    let viewerId: Int?
    let teamName: String?
    let isTeamSite: (String) -> Bool
    let titleOf: (String) -> String?
    /// How a press is sent: the one presser the story rows use (RelevancePress.swift), which tests replace.
    var sendPress: (RelevancePress, @escaping (Any?, Bool) -> Void) -> Void = { press, answered in
        RelevancePressBridge.sendFromLearned(press, answered: answered)
    }

    @Published var scope: String
    @Published var tab: String
    @Published var lists: [String: RelevanceLearnedList] = [:]
    @Published var profiles: [String: RelevanceLearnedProfile] = [:]
    @Published var interestStates: [String: RelevanceInterestState] = [:]
    @Published var notes: [String: RelevanceRowNote] = [:]
    @Published var resets: [String: RelevanceResetState] = [:]
    /// What the server holds of each press the screen lists (scope:story_hash), as last heard, which a failed press
    /// goes back to and the next press counts from; and the reader's latest choice while a press waits.
    private var confirmed: [String: (value: Int, userId: Int?, username: String?)] = [:]
    private var pressesChosen: [String: Int] = [:]
    /// A saved press as each press list of the side holds it (pressRecordKey): what the server confirmed, with the
    /// answer's stamp (see pageAskedBefore). More and less and, on the team's side, the person's own presses are asked
    /// apart, so each list judges its own pages against its own record and a newer page of one never forgets the
    /// other's (reader_relevance.js press_records).
    private var pressRecords: [String: (value: Int, userId: Int?, username: String?, stamp: Int)] = [:]
    /// Whether a press of a story waits for its answer, here or from the story list: the one store both share
    /// (RelevancePress.swift), which tests replace with their own presser's.
    var pressWaits: (String) -> Bool = { RelevancePresser.shared.waits($0) }
    /// The last request number of each side, for its lists and its header. It only grows, through a reset too, so an
    /// answer asked before the reset can never match a list or header asked after it.
    private var sequences: [String: Int] = [:]
    /// Each contribution's removal (scope:contribution:key): whether the server holds it removed, as last heard; what
    /// the reader chose last; whether a request for it waits; and the stamp of its last answer (see pageAskedBefore).
    /// One request per contribution at a time. The team's totals the last answer brought keep a stamp the same way.
    private var contributionsConfirmed: [String: Bool] = [:]
    private var contributionsChosen: [String: Bool] = [:]
    private var contributionsWaiting: Set<String> = []
    private var contributionStamps: [String: Int] = [:]
    private var contributionTotals: [String: (stamp: Int, totals: [String: Int])] = [:]

    var onTeam: Bool { teamName != nil }

    init(requests: TeamRequesting, viewerId: Int?, teamName: String?, tab: String?, scope: String?,
         isTeamSite: @escaping (String) -> Bool, titleOf: @escaping (String) -> String?) {
        self.requests = requests
        self.viewerId = viewerId
        self.teamName = teamName.flatMap { $0.isEmpty ? nil : $0 }
        self.isTeamSite = isTeamSite
        self.titleOf = titleOf
        let opening = Rules.opening(tab: tab, scope: scope, onTeam: self.teamName != nil)
        self.tab = opening.tab
        self.scope = opening.scope
    }

    // MARK: - Showing

    func list(_ kind: String, _ scope: String? = nil) -> RelevanceLearnedList {
        lists[Rules.listKey(kind, scope ?? self.scope)] ?? RelevanceLearnedList()
    }

    func profile(_ scope: String? = nil) -> RelevanceLearnedProfile { profiles[scope ?? self.scope] ?? RelevanceLearnedProfile() }

    func interestState(_ scope: String? = nil) -> RelevanceInterestState { interestStates[scope ?? self.scope] ?? RelevanceInterestState() }

    func resetState(_ scope: String? = nil) -> RelevanceResetState { resets[scope ?? self.scope] ?? RelevanceResetState() }

    /// Asks what the shown tab and side need and haven't asked yet: the side's header and interests, and the tab's lists.
    func show() {
        if profiles[scope] == nil { loadProfile(scope) }
        var kinds = Rules.tabLists(tab, scope: scope)
        if !kinds.contains(Rules.interestsList) { kinds.insert(Rules.interestsList, at: 0) }
        for kind in kinds where lists[Rules.listKey(kind, scope)] == nil {
            load(kind, more: false, scope: scope)
        }
    }

    func choose(tab: String) {
        guard Rules.tabs().map(\.name).contains(tab) else { return }
        self.tab = tab
        show()
    }

    func choose(scope: String) {
        guard scope == Rules.personal || (scope == Rules.team && onTeam) else { return }
        self.scope = scope
        show()
    }

    private func nextSequence(_ scope: String) -> Int {
        let next = (sequences[scope] ?? 0) + 1
        sequences[scope] = next
        return next
    }

    /// A write's stamp: the side's request number when the write's answer came. Every page of the side takes the next
    /// number when it is asked, so a page whose number is at or below the stamp was asked before the answer and is
    /// older than the write; one above it was asked after and is newer (the same rule as reader_relevance.js
    /// apply_states and RelevanceLearnedModel.kt applyStates).
    private func stamp(_ scope: String) -> Int { sequences[scope] ?? 0 }

    private static func pageAskedBefore(_ page: Int, stamp: Int?) -> Bool {
        guard let stamp else { return false }
        return page <= stamp
    }

    func load(_ kind: String, more: Bool, scope: String) {
        let key = Rules.listKey(kind, scope)
        let current = lists[key] ?? RelevanceLearnedList()
        if current.loading { return }
        var started = Rules.pageStarted(current, more: more)
        started.sequence = nextSequence(scope)
        lists[key] = started
        requests.get(Rules.path(kind), Rules.pageParameters(current, scope: scope, more: more, kind: kind)) { [weak self] response in
            guard let self, let list = self.lists[key], list.sequence == started.sequence else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                self.lists[key] = Rules.pageLoaded(list, kind: kind, answer: answer)
                self.keepPressChoices(kind: kind, scope: scope, page: started.sequence)
                if kind == Rules.interestsList { self.followEditors(scope) }
                if kind == Rules.contributions { self.keepContributionChoices(scope, page: started.sequence) }
            } else {
                let failed = Rules.pageFailed(list, response: response)
                self.lists[key] = failed
                if failed.reload { self.load(kind, more: false, scope: scope) }
            }
        }
    }

    func loadProfile(_ scope: String) {
        var profile = profiles[scope] ?? RelevanceLearnedProfile()
        profile.loading = true
        profile.error = nil
        profile.sequence = nextSequence(scope)
        profile.deltaAsked = profile.pressDelta
        let sequence = profile.sequence
        profiles[scope] = profile
        requests.get("/relevance/profile", ["scope": scope]) { [weak self] response in
            guard let self, var profile = self.profiles[scope], profile.sequence == sequence else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                profile.answer = answer
                profile.loaded = true
                profile.loading = false
                profile.error = nil
                // RelevanceLearnedModel.swift: the answer holds the presses saved before it was asked.
                profile.pressDelta -= profile.deltaAsked
                profile.deltaAsked = 0
                self.profiles[scope] = profile
            } else {
                self.profiles[scope] = Rules.profileFailed(profile, response: response)
            }
        }
    }

    func header() -> RelevanceLearnedHeader? {
        let profile = profile()
        guard profile.loaded else { return nil }
        return Rules.header(profile, scope: scope, now: Date(), rankedByInterests: Rules.interestsRank(lists[Rules.listKey(Rules.interestsList, scope)]))
    }

    // MARK: - Interests

    private func setInterestState(_ scope: String, _ change: (inout RelevanceInterestState) -> Void) {
        var state = interestState(scope)
        change(&state)
        interestStates[scope] = state
    }

    static func noteKey(_ scope: String, interest id: String?) -> String { scope + ":interest:" + (id ?? "add") }

    /// One edit of a side's interests, naming the revision the list holds. It shows at once and the next waits for its
    /// answer. The answer is the side's interests as they are now. A refusal says the server's words at the edit and
    /// keeps what was typed: interests_changed brings the interests as they are now, which the list takes, and offers
    /// Save again; not_found asks for the list again. No answer offers Try again.
    func sendInterest(_ edit: RelevanceInterestEdit, scope: String) {
        let key = Rules.listKey(Rules.interestsList, scope)
        guard let list = lists[key], list.loaded, interestState(scope).pending == nil else { return }
        let place = Self.noteKey(scope, interest: edit.interestId)
        let before = list.interests.map(\.id)
        let sequence = list.sequence
        setInterestState(scope) { $0.pending = edit }
        notes[place] = nil
        requests.post("/relevance/interest", Rules.interestRequest(edit, scope: scope, revision: list.revision)) { [weak self] response in
            guard let self else { return }
            self.setInterestState(scope) { $0.pending = nil }
            guard let current = self.lists[key], current.sequence == sequence else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                var taken = current
                taken.more = false
                self.lists[key] = Rules.pageLoaded(taken, kind: Rules.interestsList, answer: answer)
                self.followEditors(scope)
                let rows = self.lists[key]?.interests ?? []
                if edit.action == "add" {
                    self.setInterestState(scope) { $0.addText = ""; $0.addDirection = 1; $0.addStrength = Rules.defaultStrength }
                    if let added = Rules.addedRow(rows, before: before, viewerId: self.viewerId),
                       let note = Rules.addedNote(added, typed: edit.text ?? "") {
                        self.notes[Self.noteKey(scope, interest: added.id)] = RelevanceRowNote(failed: false, text: note)
                    }
                } else if edit.label != nil || edit.description != nil {
                    self.setInterestState(scope) { $0.editing[edit.interestId ?? ""] = nil }
                    if let typed = edit.description,
                       let note = Rules.editedNote(rows.first { $0.id == edit.interestId }, typed: typed) {
                        self.notes[place] = RelevanceRowNote(failed: false, text: note)
                    }
                }
            } else {
                let failed = Rules.interestRefusal(response)
                if failed.takes, let answer = response as? [String: Any] {
                    var taken = current
                    taken.more = false
                    self.lists[key] = Rules.pageLoaded(taken, kind: Rules.interestsList, answer: answer)
                    self.followEditors(scope)
                } else if failed.reload {
                    self.load(Rules.interestsList, more: false, scope: scope)
                }
                self.notes[place] = RelevanceRowNote(failed: true, text: failed.text, actionTitle: failed.actionTitle,
                                                     action: failed.action == nil ? nil : { [weak self] in self?.resend(edit, scope: scope) })
            }
        }
    }

    /// Save again or Try again: an add, or a label or description edited in place whose editor is still open, sends
    /// what its fields hold now; any other edit (More or Less, a strength, Pause and the rest) is sent again as it was.
    /// Each names the revision the list holds now.
    func resend(_ edit: RelevanceInterestEdit, scope: String) {
        if edit.action == "add" {
            add(scope: scope)
        } else if edit.action == "edit", edit.label != nil || edit.description != nil, let id = edit.interestId,
                  interestState(scope).editing[id] != nil {
            saveEditor(id, scope: scope)
        } else {
            sendInterest(edit, scope: scope)
        }
    }

    /// Every open editor of a side after its list took the interests as they are now (RelevanceLearned.swift followed).
    private func followEditors(_ scope: String) {
        let rows = list(Rules.interestsList, scope).interests
        setInterestState(scope) { state in
            for (id, draft) in state.editing {
                if let row = rows.first(where: { $0.id == id }) { state.editing[id] = Rules.followed(draft, row: row) }
            }
        }
    }

    func interestRow(_ id: String, scope: String) -> RelevanceInterestRow? {
        list(Rules.interestsList, scope).interests.first { $0.id == id }
    }

    /// More or Less, or a strength, chosen on an interest: one request each.
    func editInterest(_ id: String, direction: Int? = nil, strength: Int? = nil) {
        guard let row = interestRow(id, scope: scope) else { return }
        if let direction, direction != row.direction {
            sendInterest(RelevanceInterestEdit(action: "edit", interestId: id, direction: direction), scope: scope)
        } else if let strength, strength != row.strength {
            sendInterest(RelevanceInterestEdit(action: "edit", interestId: id, strength: strength), scope: scope)
        }
    }

    /// Pause, Resume, Remove or Restore.
    func changeInterest(_ id: String, action: String) {
        guard interestRow(id, scope: scope) != nil else { return }
        sendInterest(RelevanceInterestEdit(action: action, interestId: id), scope: scope)
    }

    func openEditor(_ id: String) {
        guard let row = interestRow(id, scope: scope), interestState().pending == nil else { return }
        setInterestState(scope) { $0.editing[id] = .init(opening: row) }
    }

    func updateEditor(_ id: String, label: String? = nil, description: String? = nil) {
        setInterestState(scope) { state in
            guard var draft = state.editing[id] else { return }
            if let label { draft.label = String(label.prefix(Rules.labelChars)) }
            if let description { draft.description = String(description.prefix(Rules.descriptionChars)) }
            state.editing[id] = draft
        }
    }

    func closeEditor(_ id: String) {
        if let pending = interestState().pending, pending.interestId == id, pending.label != nil || pending.description != nil { return }
        setInterestState(scope) { $0.editing[id] = nil }
        notes[Self.noteKey(scope, interest: id)] = nil
    }

    /// Save on an interest edited in place sends what changed; with nothing changed it closes.
    func saveEditor(_ id: String, scope: String? = nil) {
        let scope = scope ?? self.scope
        guard let draft = interestState(scope).editing[id], interestRow(id, scope: scope) != nil else { return }
        guard let edit = Rules.editorEdit(id, draft: draft) else {
            setInterestState(scope) { $0.editing[id] = nil }
            return
        }
        sendInterest(edit, scope: scope)
    }

    func updateAdd(text: String? = nil, direction: Int? = nil, strength: Int? = nil) {
        setInterestState(scope) { state in
            if let text { state.addText = String(text.prefix(Rules.descriptionChars)) }
            if let direction { state.addDirection = direction }
            if let strength { state.addStrength = strength }
        }
    }

    /// Add with what is typed; with nothing typed it sends nothing.
    func add(scope: String? = nil) {
        let scope = scope ?? self.scope
        let state = interestState(scope)
        guard let edit = Rules.addEdit(text: state.addText, direction: state.addDirection, strength: state.addStrength) else { return }
        sendInterest(edit, scope: scope)
    }

    func toggleEvidence(_ id: String) {
        setInterestState(scope) { state in
            if state.evidenceOpen.contains(id) { state.evidenceOpen.remove(id) } else { state.evidenceOpen.insert(id) }
        }
    }

    func toggleRemoved() { setInterestState(scope) { $0.removedOpen.toggle() } }

    // MARK: - Presses

    static let pressKinds = [Rules.history, Rules.mine]

    private static func pressRecordKey(_ kind: String, _ scope: String, _ storyHash: String) -> String {
        Rules.listKey(kind, scope) + ":" + storyHash
    }

    /// A saved press, recorded for each press list the side has asked for, all with the answer's stamp.
    private func recordPress(scope: String, storyHash: String, held: (value: Int, userId: Int?, username: String?)) {
        let answered = stamp(scope)
        for kind in Self.pressKinds where lists[Rules.listKey(kind, scope)] != nil {
            pressRecords[Self.pressRecordKey(kind, scope, storyHash)] = (held.value, held.userId, held.username, answered)
        }
    }

    /// A page of presses (More and less, or the person's own on What you taught) by the rule of pageAskedBefore, against
    /// this list's own records. While a press of a story waits, its row shows the reader's latest choice, or the page
    /// when the press was made in the story list. A page asked before the last saved press's answer shows what the
    /// server confirmed, and the record stays. A newer page is what the server holds: the record of this list is
    /// forgotten, the other list's is kept, and the page becomes what the next press counts from. Only a newer page
    /// changes that shared value, so while the two lists disagree for a moment it holds the newest the screen has heard.
    private func keepPressChoices(kind: String, scope: String, page: Int) {
        let key = Rules.listKey(kind, scope)
        guard Self.pressKinds.contains(kind), var list = lists[key] else { return }
        for index in list.presses.indices {
            let storyHash = list.presses[index].storyHash
            let confirmedKey = scope + ":" + storyHash
            let recordKey = Self.pressRecordKey(kind, scope, storyHash)
            if pressWaits(storyHash) {
                guard let chosen = pressesChosen[confirmedKey] else { continue }
                list.presses[index].value = chosen
                if chosen != 0 { list.presses[index].lastValue = chosen }
            } else if let record = pressRecords[recordKey], Self.pageAskedBefore(page, stamp: record.stamp) {
                list.presses[index].value = record.value
                if record.value != 0 {
                    list.presses[index].lastValue = record.value
                    list.presses[index].userId = record.userId
                    list.presses[index].username = record.username
                }
            } else {
                let row = list.presses[index]
                confirmed[confirmedKey] = (row.value, row.userId, row.username)
                pressRecords[recordKey] = nil
            }
        }
        lists[key] = list
    }

    private func updatePressRows(_ scope: String, _ storyHash: String, _ change: (inout RelevancePressRow) -> Void) {
        for kind in [Rules.history, Rules.mine] {
            let key = Rules.listKey(kind, scope)
            guard var list = lists[key] else { continue }
            for index in list.presses.indices where list.presses[index].storyHash == storyHash { change(&list.presses[index]) }
            lists[key] = list
        }
    }

    func pressRow(_ storyHash: String, scope: String) -> RelevancePressRow? {
        (list(Rules.history, scope).presses + list(Rules.mine, scope).presses).first { $0.storyHash == storyHash }
    }

    static func pressNoteKey(_ scope: String, _ storyHash: String) -> String { scope + ":press:" + storyHash }

    /// More or Less pressed on a row of More and less: the other choice switches, the chosen one clears.
    func press(_ storyHash: String, pressed: Int) {
        guard let row = pressRow(storyHash, scope: scope) else { return }
        let after = RelevancePressRules.nextValue(current: row.value, pressed: pressed)
        send(storyHash: storyHash, before: row.value, after: after, from: "votes")
    }

    func clearPress(_ storyHash: String) {
        guard let row = pressRow(storyHash, scope: scope), row.value != 0 else { return }
        send(storyHash: storyHash, before: row.value, after: 0, from: "votes")
    }

    /// Remove on one of the person's own presses in What you taught clears it, and Undo presses it again as it was.
    func removePress(_ storyHash: String, restore: Bool) {
        guard let row = pressRow(storyHash, scope: scope) else { return }
        if restore && row.value == 0 {
            send(storyHash: storyHash, before: 0, after: row.lastValue, from: "taught")
        } else if !restore && row.value != 0 {
            send(storyHash: storyHash, before: row.value, after: 0, from: "taught")
        }
    }

    /// A press shows at once and goes out on the one presser in the side of the list it was made in. A saved More or
    /// Less on the team's side is the person's own from then on; a refused or failed one puts the row back to what
    /// the server last confirmed.
    func send(storyHash: String, before: Int, after: Int, from: String, undo: Bool = false) {
        let scope = self.scope
        var press = RelevancePress(storyHash: storyHash, before: before, after: after)
        press.scope = scope
        press.undo = undo
        press.showsOnList = Rules.showsOnLoadedStory(scope: scope, isTeamSite: isTeamSite(String(storyHash.split(separator: ":").first ?? "")))
        let confirmedKey = scope + ":" + storyHash
        if confirmed[confirmedKey] == nil, let row = pressRow(storyHash, scope: scope) {
            confirmed[confirmedKey] = (row.value, row.userId, row.username)
        }
        updatePressRows(scope, storyHash) { row in
            row.value = after
            if after != 0 { row.lastValue = after }
        }
        pressesChosen[confirmedKey] = after
        let noteKey = Self.pressNoteKey(scope, storyHash)
        notes[noteKey] = nil
        sendPress(press) { [weak self] response, isLatest in
            guard let self else { return }
            if isLatest { self.pressesChosen[confirmedKey] = nil }
            let answer = response as? [String: Any]
            let saved = answer.map { TeamReadStatus.intValue($0["code"]) == 1 } ?? false
            if saved {
                let before = self.confirmed[confirmedKey] ?? (0, nil, nil)
                let held: (value: Int, userId: Int?, username: String?) = after == 0 ? (0, before.userId, before.username) :
                    (after, self.viewerId, NewsBlurAppDelegate.shared?.activeUsername)
                self.confirmed[confirmedKey] = held
                self.recordPress(scope: scope, storyHash: storyHash, held: held)
                self.countPress(scope: scope, before: before, after: held)
                if isLatest {
                    self.updatePressRows(scope, storyHash) { row in
                        row.value = held.value
                        if held.value != 0 {
                            row.userId = held.userId
                            row.username = held.username
                            row.date = ISO8601DateFormatter().string(from: Date())
                        }
                    }
                }
                if from == "votes" {
                    let text = RelevancePressRules.savedText(press, answer: answer)
                    let undoPress = RelevancePressRules.undo(press, answer: answer)
                    self.notes[noteKey] = RelevanceRowNote(failed: false, text: text,
                                                           actionTitle: press.undo ? nil : NBLocalization.text("Undo"),
                                                           action: press.undo ? nil : { [weak self] in
                        self?.send(storyHash: storyHash, before: undoPress.before, after: undoPress.after, from: from, undo: true)
                    })
                }
            } else if isLatest {
                let back = self.confirmed[confirmedKey] ?? (before, nil, nil)
                self.updatePressRows(scope, storyHash) { row in
                    row.value = back.value
                    if back.value != 0 { row.lastValue = back.value }
                }
                let failure = RelevancePressRules.failedText(response)
                self.notes[noteKey] = RelevanceRowNote(failed: true, text: failure.text,
                                                       actionTitle: failure.retry ? NBLocalization.text("Retry") : nil,
                                                       action: failure.retry ? { [weak self] in
                    self?.send(storyHash: storyHash, before: back.value, after: after, from: from, undo: undo)
                } : nil)
            }
        }
    }

    /// How a saved press moves the counts: the person's own presses the lists keep, and every press on the side, which
    /// the header counts.
    private func countPress(scope: String, before: (value: Int, userId: Int?, username: String?),
                            after: (value: Int, userId: Int?, username: String?)) {
        let standing = (after.value != 0 ? 1 : 0) - (before.value != 0 ? 1 : 0)
        let own = (after.value != 0 && after.userId == viewerId ? 1 : 0) - (before.value != 0 && before.userId == viewerId ? 1 : 0)
        for kind in [Rules.history, Rules.mine] {
            let key = Rules.listKey(kind, scope)
            lists[key]?.ownDelta += own
        }
        profiles[scope]?.pressDelta += standing
    }

    // MARK: - Contributions

    static func contributionNoteKey(_ scope: String, _ key: String) -> String { scope + ":contribution:" + key }

    /// Remove (restore false) or Undo (restore true) on one of the person's own contributions. The row shows the
    /// choice at once. One request per contribution is out at a time: a choice made while one waits is sent after
    /// its answer, and only when it differs from what the server then holds, so the server never takes Remove and
    /// Undo out of order. A failed request puts the row back to what the server holds and says why, unless the
    /// reader has since chosen that anyway. On the team's side an answer brings the team's totals, and the header
    /// is asked again to follow them.
    func removeContribution(_ row: RelevanceContributionRow, restore: Bool) {
        let scope = self.scope
        let choiceKey = Self.contributionNoteKey(scope, row.key)
        if !contributionsWaiting.contains(choiceKey) {
            contributionsConfirmed[choiceKey] = contributionExcluded(scope, row.key) ?? row.excluded
        }
        contributionsChosen[choiceKey] = !restore
        setContributionExcluded(scope, row.key, !restore)
        notes[choiceKey] = nil
        if !contributionsWaiting.contains(choiceKey) { sendContribution(row, scope: scope) }
    }

    private func contributionExcluded(_ scope: String, _ rowKey: String) -> Bool? {
        list(Rules.contributions, scope).contributions.first { $0.key == rowKey }?.excluded
    }

    private func setContributionExcluded(_ scope: String, _ rowKey: String, _ excluded: Bool) {
        let key = Rules.listKey(Rules.contributions, scope)
        guard var list = lists[key] else { return }
        for index in list.contributions.indices where list.contributions[index].key == rowKey {
            list.contributions[index].excluded = excluded
        }
        lists[key] = list
    }

    /// Sends the reader's latest choice for a contribution and, after its answer, the next one if it differs.
    private func sendContribution(_ row: RelevanceContributionRow, scope: String) {
        let choiceKey = Self.contributionNoteKey(scope, row.key)
        guard let excluded = contributionsChosen[choiceKey] else { return }
        contributionsWaiting.insert(choiceKey)
        let key = Rules.listKey(Rules.contributions, scope)
        requests.post("/relevance/remove_contribution", Rules.removeRequest(row, scope: scope, restore: !excluded)) { [weak self] response in
            guard let self else { return }
            self.contributionsWaiting.remove(choiceKey)
            // RelevanceLearnedModel.swift: a reset since this was sent forgot the choice; nothing more to do.
            guard let chosen = self.contributionsChosen[choiceKey] else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                self.contributionsConfirmed[choiceKey] = excluded
                self.contributionStamps[choiceKey] = self.stamp(scope)
                if let totals = (answer["team_totals"] as? [String: Any])?.compactMapValues({ TeamReadStatus.intValue($0) }) {
                    self.lists[key]?.teamTotals = totals
                    self.contributionTotals[scope] = (self.stamp(scope), totals)
                }
                if scope == Rules.team { self.loadProfile(scope) }
                if chosen != excluded { self.sendContribution(row, scope: scope) }
                return
            }
            let held = self.contributionsConfirmed[choiceKey] ?? !excluded
            self.contributionsChosen[choiceKey] = held
            self.setContributionExcluded(scope, row.key, held)
            guard chosen == excluded else { return }
            let failure = RelevancePressRules.failedText(response)
            self.notes[choiceKey] = RelevanceRowNote(failed: true, text: failure.text,
                                                     actionTitle: failure.retry ? NBLocalization.text("Retry") : nil,
                                                     action: failure.retry ? { [weak self] in self?.removeContribution(row, restore: !excluded) } : nil)
        }
    }

    /// A page of What you taught by the rule of pageAskedBefore. While a contribution's request waits, its row shows
    /// the reader's latest choice. A page asked before the contribution's last answer shows what the server confirmed,
    /// and the state stays. A newer page is what the server holds, and the state is forgotten; so is the state a failed
    /// request left with no answer before it, which has no stamp. The team's totals follow the same rule.
    private func keepContributionChoices(_ scope: String, page: Int) {
        let prefix = Self.contributionNoteKey(scope, "")
        for row in list(Rules.contributions, scope).contributions {
            let choiceKey = prefix + row.key
            if contributionsWaiting.contains(choiceKey), let chosen = contributionsChosen[choiceKey] {
                setContributionExcluded(scope, row.key, chosen)
            } else if Self.pageAskedBefore(page, stamp: contributionStamps[choiceKey]),
                      let held = contributionsConfirmed[choiceKey] {
                setContributionExcluded(scope, row.key, held)
            } else {
                contributionsChosen[choiceKey] = nil
                contributionsConfirmed[choiceKey] = nil
                contributionStamps[choiceKey] = nil
            }
        }
        if let kept = contributionTotals[scope], Self.pageAskedBefore(page, stamp: kept.stamp) {
            lists[Rules.listKey(Rules.contributions, scope)]?.teamTotals = kept.totals
        } else {
            contributionTotals[scope] = nil
        }
    }

    // MARK: - Reset

    func askReset() {
        resets[scope] = RelevanceResetState(asking: true)
    }

    func cancelReset() {
        guard !resetState().busy else { return }
        resets[scope] = RelevanceResetState()
    }

    func typeReset(_ word: String) { resets[scope]?.word = word }

    /// Reset with a word that isn't the one sends nothing and says so; with it, Reset is sent once and can't be pressed
    /// again while it waits. Once done, every list of the side is asked again from the top, and the header with them.
    func confirmReset() {
        let scope = self.scope
        let state = resetState(scope)
        guard state.asking, !state.busy else { return }
        guard Rules.resetMatches(state.word) else {
            resets[scope]?.error = Rules.resetMistyped()
            return
        }
        resets[scope]?.busy = true
        resets[scope]?.error = nil
        requests.post("/relevance/reset", Rules.resetRequest(scope: scope, typed: state.word)) { [weak self] response in
            guard let self else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                self.resets[scope] = RelevanceResetState(done: Rules.resetDone(scope))
                for key in Rules.resetLists(scope) { self.lists[key] = nil }
                self.confirmed = self.confirmed.filter { !$0.key.hasPrefix(scope + ":") }
                self.pressesChosen = self.pressesChosen.filter { !$0.key.hasPrefix(scope + ":") }
                let recordPrefixes = Self.pressKinds.map { Rules.listKey($0, scope) + ":" }
                self.pressRecords = self.pressRecords.filter { record in !recordPrefixes.contains { record.key.hasPrefix($0) } }
                let contributionPrefix = Self.contributionNoteKey(scope, "")
                self.contributionsChosen = self.contributionsChosen.filter { !$0.key.hasPrefix(contributionPrefix) }
                self.contributionsConfirmed = self.contributionsConfirmed.filter { !$0.key.hasPrefix(contributionPrefix) }
                self.contributionStamps = self.contributionStamps.filter { !$0.key.hasPrefix(contributionPrefix) }
                self.contributionTotals[scope] = nil
                self.profiles[scope] = nil
                if self.scope == scope { self.show() }
            } else {
                self.resets[scope]?.busy = false
                self.resets[scope]?.error = Rules.resetFailed(response).text
            }
        }
    }
}
