//
//  RelevancePress.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit

/// RelevancePress.swift: More like this and Less like this, the presses that teach relevance which stories a person
/// wants more or less of (POST /relevance/feedback, apps/relevance/views.py save_feedback). The rules are the web's
/// (media/js/newsblur/common/relevance_press.js): one press, a press of the other switches in one request, a press of
/// the same one clears, each with Undo. A press is the account's own on a site of its own and the team's on a team site.
/// The story list's row menu (RowActionMenus.swift) and the open story's buttons (StoryDetailObjCViewController.m) make
/// them; RelevancePresser sends them, shows the press at once and moves similar stories as the server says.
/// An account without the plan gets none of it.

/// A press: the story, the value it had and the value it leaves, and for a press made in a list in relevance order,
/// that list's snapshot and the story the reader is on.
struct RelevancePress: Equatable {
    let storyHash: String
    let before: Int
    let after: Int
    var snapshot: String?
    var afterStoryHash: String?
    var undo = false
    var undoMoved: String?
    /// Who made the team press the story had before, shown again if this press isn't saved.
    var beforeVotedBy: String?
    /// The side a press made from a list of presses changes, personal or team (RelevanceLearnedModel.swift), as the
    /// web's press_request sends it; nil for a press on a story, which goes to whoever's taste ranks its site.
    var scope: String?
    /// Whether the open story list's copy of the story shows this press: a press made from a list of presses shows
    /// there only when its side ranks the story's site (RelevanceLearned.swift showsOnLoadedStory).
    var showsOnList = true
}

/// What one of the two buttons says (relevance_press.js button).
struct RelevanceButton: Equatable {
    let value: Int
    let pressed: Bool
    let title: String
    /// What pressing it now does: its name, or for the current choice that pressing clears it.
    let label: String
    /// What the row menu says under it once chosen.
    let subtitle: String?
}

enum RelevancePressRules {
    static let more = 1
    static let less = -1
    static let none = 0
    static let undoSeconds: TimeInterval = 8
    static let undoneSeconds: TimeInterval = 3

    /// Pressing the other choice switches to it; pressing the current choice clears it.
    static func nextValue(current: Int, pressed: Int) -> Int { current == pressed ? none : pressed }

    /// The press a story shows: the story payload's relevance_vote (1, -1, or none).
    static func value(of story: [AnyHashable: Any]) -> Int {
        let value = TeamReadStatus.intValue(story["relevance_vote"]) ?? 0
        return [more, less].contains(value) ? value : none
    }

    /// What a button says. On a team site the press is the team's, and the chosen one says who chose it: a teammate by
    /// username, the viewer as "you". A person's own site names no one.
    static func button(_ value: Int, current: Int, onTeam: Bool, votedBy: String?, viewer: String?) -> RelevanceButton {
        let pressed = current == value
        let isMore = value > 0
        let title: String
        var label: String
        if onTeam {
            title = isMore ? NBLocalization.text("More like this for the team") : NBLocalization.text("Less like this for the team")
            label = isMore ? NBLocalization.text("Clear More like this for the team") : NBLocalization.text("Clear Less like this for the team")
        } else {
            title = isMore ? NBLocalization.text("More like this") : NBLocalization.text("Less like this")
            label = isMore ? NBLocalization.text("Clear More like this") : NBLocalization.text("Clear Less like this")
        }
        if !pressed { label = title }
        var subtitle: String?
        if pressed {
            if onTeam, let votedBy, !votedBy.isEmpty, votedBy != viewer {
                subtitle = String(format: NBLocalization.text("%@ chose it for the team. Choose it again to clear"), votedBy)
            } else if onTeam, votedBy != nil {
                subtitle = NBLocalization.text("You chose it for the team. Choose it again to clear")
            } else {
                subtitle = NBLocalization.text("Chosen. Choose it again to clear")
            }
        }
        return RelevanceButton(value: value, pressed: pressed, title: title, label: label, subtitle: subtitle)
    }

    /// What a press sends.
    static func parameters(_ press: RelevancePress) -> [String: String] {
        var parameters = ["story_hash": press.storyHash, "value": String(press.after)]
        if let snapshot = press.snapshot {
            parameters["snapshot"] = snapshot
            if let after = press.afterStoryHash { parameters["after_story_hash"] = after }
        }
        if let undoMoved = press.undoMoved { parameters["undo_moved"] = undoMoved }
        if let scope = press.scope { parameters["scope"] = scope }
        return parameters
    }

    /// The stories a press, or its Undo, moved (apps/relevance/moves.py moved), the pressed story never.
    static func moved(_ answer: [String: Any]?, storyHash: String) -> [[String: Any]] {
        ((answer?["moved"] as? [[String: Any]]) ?? []).filter { ($0["story_hash"] as? String).map { $0 != storyHash } ?? false }
    }

    /// Undo is a press of the value the story had before. In a list in relevance order it also says it is an Undo,
    /// with what the press moved, so the server puts those stories back.
    static func undo(_ press: RelevancePress, answer: [String: Any]?) -> RelevancePress {
        var undo = RelevancePress(storyHash: press.storyHash, before: press.after, after: press.before)
        undo.undo = true
        undo.scope = press.scope
        undo.showsOnList = press.showsOnList
        let moved = moved(answer, storyHash: press.storyHash)
        if press.snapshot != nil || !moved.isEmpty {
            undo.snapshot = press.snapshot
            let data = (try? JSONSerialization.data(withJSONObject: moved)) ?? Data("[]".utf8)
            undo.undoMoved = String(data: data, encoding: .utf8) ?? "[]"
        }
        return undo
    }

    /// What the notice says once the server has a press.
    static func savedText(_ press: RelevancePress, answer: [String: Any]?) -> String {
        let count = moved(answer, storyHash: press.storyHash).count
        if press.undo { return NBLocalization.text("Undone.") }
        if press.after == none {
            if count > 0 {
                return TeamReadStatus.plural(NBLocalization.text("Cleared. %@ stories went back to their groups."), [NSNumber(value: count)])
            }
            return press.before > 0 ? NBLocalization.text("Cleared More like this.") : NBLocalization.text("Cleared Less like this.")
        }
        if press.after > 0 {
            return count > 0 ? TeamReadStatus.plural(NBLocalization.text("Got it. %@ similar stories moved up."), [NSNumber(value: count)]) :
                NBLocalization.text("Got it. We'll show more like this.")
        }
        return count > 0 ? TeamReadStatus.plural(NBLocalization.text("Got it. %@ similar stories moved down."), [NSNumber(value: count)]) :
            NBLocalization.text("Got it. We'll show less like this.")
    }

    /// A press on a team story heard live: "relevance:vote:<story hash>:<value>:<user id>:<username>". The story hash
    /// holds a colon of its own and the username comes last, so a colon in it breaks nothing (relevance_press.js
    /// vote_message).
    static func voteMessage(_ message: String) -> (storyHash: String, value: Int, userId: Int, username: String)? {
        let prefix = "relevance:vote:"
        guard message.hasPrefix(prefix) else { return nil }
        let parts = message.dropFirst(prefix.count).split(separator: ":", omittingEmptySubsequences: false).map(String.init)
        guard parts.count >= 5, !parts[0].isEmpty, !parts[1].isEmpty, let value = Int(parts[2]),
              [more, less, none].contains(value), let userId = Int(parts[3]) else { return nil }
        return ("\(parts[0]):\(parts[1])", value, userId, parts[4...].joined(separator: ":"))
    }

    /// What the notice says when a press wasn't saved: the server's own message for its refusal, or Retry.
    static func failedText(_ response: Any?) -> (text: String, retry: Bool) {
        if let answer = response as? [String: Any], (TeamReadStatus.intValue(answer["code"]) ?? 0) < 0,
           let message = answer["message"] as? String, !message.isEmpty {
            return (message, false)
        }
        return (NBLocalization.text("Couldn't save. Try again."), true)
    }
}

/// RelevancePress.swift: sends the presses for the open story list and shows what they did.
@MainActor @objcMembers final class RelevancePresser: NSObject {
    static let shared = RelevancePresser(requests: AppTeamRequests())

    let requests: TeamRequesting
    /// What the story list does after a press: the story with its new press, and the server's answer to move stories by.
    var showPress: ((String, Int, String?) -> Void)?
    var moved: (([String: Any], RelevancePress) -> Void)?
    var notify: ((String, (title: String, action: () -> Void)?) -> Void)?
    /// The snapshot of the list open now, in relevance order, or nil.
    var listSnapshot: () -> String? = { nil }
    /// The latest press of each story while one waits, so a late answer to an earlier press changes nothing. Each
    /// story's press is its own: a press of another story never changes it.
    private var latest: [String: Int] = [:]
    /// In the open list's snapshot, the newest press whose answer moved each row, and the newest whose counts the list
    /// shows. An answer moves a row only if no newer press has moved it, and sets the counts only if no newer press's
    /// answer has, so presses answered out of order, or a newer one that failed, leave every row where the newest
    /// saved press put it.
    private var movesSnapshot: String?
    private var rowMoves: [String: Int] = [:]
    private var countsPress = 0
    private var sequence = 0

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    /// What of a press's answer the list takes: the moved rows no newer press has moved, and the counts unless a
    /// newer press's answer set them.
    private func applicable(_ answer: [String: Any], press: Int, snapshot: String) -> [String: Any] {
        if movesSnapshot != snapshot {
            movesSnapshot = snapshot
            rowMoves = [:]
            countsPress = 0
        }
        var taken = answer
        let moved = (answer["moved"] as? [[String: Any]]) ?? []
        taken["moved"] = moved.filter { entry in
            guard let hash = entry["story_hash"] as? String, (rowMoves[hash] ?? 0) < press else { return false }
            rowMoves[hash] = press
            return true
        }
        if press > countsPress {
            countsPress = press
        } else {
            taken["relevance_counts"] = nil
            taken["relevance_hidden"] = nil
        }
        return taken
    }

    /// A press heard live on a team story. While a press of this person's on the story waits for its answer, that
    /// press is what the story shows; otherwise the story shows the press heard and who made it. The list doesn't
    /// move; its next opening ranks with the press (reader.js heard_relevance_vote).
    func heard(_ message: String) {
        guard let heard = RelevancePressRules.voteMessage(message), latest[heard.storyHash] == nil else { return }
        showPress?(heard.storyHash, heard.value, heard.username)
    }

    /// The press of one of the two buttons on a story: its value after the press, sent at once and shown at once.
    func press(storyHash: String, current: Int, pressed: Int, snapshot: String?, afterStoryHash: String?,
               votedBy: String? = nil) {
        var press = RelevancePress(storyHash: storyHash, before: current,
                                   after: RelevancePressRules.nextValue(current: current, pressed: pressed))
        press.beforeVotedBy = votedBy
        press.snapshot = snapshot
        press.afterStoryHash = snapshot == nil ? nil : afterStoryHash
        send(press)
    }

    /// Whether a press of this story waits for its answer, here or in the learned screen: the one store of waiting
    /// presses both share.
    func waits(_ storyHash: String) -> Bool { latest[storyHash] != nil }

    /// Sends a press. answered, given by the learned screen, hears the answer (nil when none came) with whether this
    /// press is still the story's latest, and says what the press did in its own row instead of the notice.
    func send(_ press: RelevancePress, answered: ((_ response: Any?, _ isLatest: Bool) -> Void)? = nil) {
        sequence += 1
        let mine = sequence
        latest[press.storyHash] = mine
        if press.showsOnList { showPress?(press.storyHash, press.after, nil) }
        requests.post("/relevance/feedback", RelevancePressRules.parameters(press)) { [weak self] response in
            guard let self else { return }
            let isLatest = self.latest[press.storyHash] == mine
            if isLatest { self.latest[press.storyHash] = nil }
            guard let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 else {
                let failure = RelevancePressRules.failedText(response)
                // RelevancePress.swift: the story goes back to what it was before this press, unless a later one decides.
                if isLatest && press.showsOnList { self.showPress?(press.storyHash, press.before, press.beforeVotedBy) }
                if let answered {
                    answered(response, isLatest)
                } else {
                    self.notify?(failure.text, failure.retry ? (NBLocalization.text("Retry"), { [weak self] in self?.send(press) }) : nil)
                }
                return
            }
            if isLatest, press.showsOnList, let value = TeamReadStatus.intValue(answer["value"]) {
                self.showPress?(press.storyHash, value, nil)
            }
            if let answered {
                answered(answer, isLatest)
                return
            }
            // RelevancePress.swift: moves only into the list and snapshot the press was made in, and only what no newer
            // press has decided.
            if let snapshot = press.snapshot, snapshot == self.listSnapshot() {
                self.moved?(self.applicable(answer, press: mine, snapshot: snapshot), press)
            }
            let text = RelevancePressRules.savedText(press, answer: answer)
            if press.undo {
                self.notify?(text, nil)
            } else {
                let undo = RelevancePressRules.undo(press, answer: answer)
                self.notify?(text, (NBLocalization.text("Undo"), { [weak self] in self?.send(undo) }))
            }
        }
    }
}

/// RelevancePress.swift: the story list's side of a press: the open list's snapshot, the story with its press shown at
/// once, the stories the press moved, and the notice with Undo.
@MainActor @objcMembers final class RelevancePressBridge: NSObject {
    /// Whether the open list gets More and Less: an account with the plan, on a list of its own sites.
    static func listGetsPresses(_ collection: StoriesCollection?) -> Bool {
        listGetsPresses(collection, app: NewsBlurAppDelegate.shared)
    }

    /// The same for the app delegate a story list works with (RowActionMenus.swift passes its controller's).
    static func listGetsPresses(_ collection: StoriesCollection?, app: NewsBlurAppDelegate?) -> Bool {
        guard let collection, RelevanceRules.hasPlan(isArchive: app?.isPremiumArchive ?? false) else { return false }
        return RelevanceList.offersRelevance(collection)
    }

    static func onTeam(_ story: [AnyHashable: Any]) -> Bool {
        let feedId = story["story_feed_id"].map { String(describing: $0) }
        return TeamFeedList.shared.isTeamSite(feedId)
    }

    static func buttons(for story: [AnyHashable: Any]) -> [RelevanceButton] {
        let current = RelevancePressRules.value(of: story)
        let onTeam = onTeam(story)
        let votedBy = story["relevance_voted_by"] as? String
        let viewer = NewsBlurAppDelegate.shared?.activeUsername
        return [RelevancePressRules.more, RelevancePressRules.less].map {
            RelevancePressRules.button($0, current: current, onTeam: onTeam, votedBy: votedBy, viewer: viewer)
        }
    }

    /// The two buttons for the open story's buttons (StoryDetailObjCViewController.m).
    @objc(buttonBoxesForStory:)
    static func buttonBoxes(for story: [AnyHashable: Any]) -> [RelevanceButtonBox] {
        buttons(for: story).map {
            RelevanceButtonBox(more: $0.value > 0, pressed: $0.pressed, label: $0.label,
                               shortTitle: $0.value > 0 ? NBLocalization.text("More") : NBLocalization.text("Less"))
        }
    }

    /// A press on a team story heard live (RealtimeUpdates.swift), for an account with relevance.
    static func heard(_ message: String) {
        guard RelevanceList.hasPlan, let app = NewsBlurAppDelegate.shared, let collection = app.storiesCollection else { return }
        prepare(app: app, collection: collection)
        RelevancePresser.shared.heard(message)
    }

    /// A press of More (1) or Less (-1) on a story of the open list.
    @objc(pressStory:value:)
    static func press(_ story: [AnyHashable: Any], value: Int) {
        guard let app = NewsBlurAppDelegate.shared, let collection = app.storiesCollection,
              let hash = story["story_hash"] as? String, listGetsPresses(collection) else { return }
        prepare(app: app, collection: collection)
        let snapshot = RelevanceList.shared.snapshot(collection)
        RelevancePresser.shared.press(storyHash: hash, current: RelevancePressRules.value(of: story), pressed: value,
                                      snapshot: snapshot, afterStoryHash: hash,
                                      votedBy: story["relevance_voted_by"] as? String)
    }

    /// A press made from the learned screen (RelevanceLearnedModel.swift): its side, shown on the open list's copy
    /// only when that side ranks the story's site there.
    static func sendFromLearned(_ press: RelevancePress, answered: @escaping (Any?, Bool) -> Void) {
        if let app = NewsBlurAppDelegate.shared, let collection = app.storiesCollection {
            prepare(app: app, collection: collection)
        }
        RelevancePresser.shared.send(press, answered: answered)
    }

    /// RelevancePress.swift: the presser's hooks into the app, set once.
    private static var prepared = false

    private static func prepare(app: NewsBlurAppDelegate, collection: StoriesCollection) {
        guard !prepared else { return }
        prepared = true
        let presser = RelevancePresser.shared
        presser.showPress = { hash, value, votedBy in
            guard let app = NewsBlurAppDelegate.shared, let collection = app.storiesCollection else { return }
            if let story = collection.activeFeedStory(withHash: hash) {
                var updated = story
                // RelevancePress.swift: a More or Less on a team story is the presser's; a clear keeps who pressed
                // before, as the server does (relevance_press.js held_after_saved).
                if value == RelevancePressRules.none {
                    updated["relevance_vote"] = nil
                } else {
                    updated["relevance_vote"] = value
                    updated["relevance_voted_by"] = onTeam(story) ? (votedBy ?? app.activeUsername) : nil
                }
                collection.replaceStory(updated, withId: hash)
                if (app.activeStory?["story_hash"] as? String) == hash { app.activeStory = updated }
                // RelevancePress.swift: the open story draws its buttons from its own copy of the story.
                if let page = app.storyPagesViewController?.currentPage, (page.activeStory?["story_hash"] as? String) == hash {
                    page.activeStory = NSMutableDictionary(dictionary: updated)
                    page.refreshSideOptions()
                }
            }
            app.feedDetailViewController?.reload()
        }
        presser.listSnapshot = {
            NewsBlurAppDelegate.shared?.storiesCollection.flatMap { RelevanceList.shared.snapshot($0) }
        }
        presser.moved = { answer, press in
            guard let app = NewsBlurAppDelegate.shared, let collection = app.storiesCollection else { return }
            RelevanceList.shared.takeMoves(answer, collection: collection, snapshot: press.snapshot,
                                           afterHash: press.afterStoryHash ?? press.storyHash)
            collection.calculateStoryLocations()
            app.feedDetailViewController?.reload()
        }
        presser.notify = { text, action in
            RelevanceToast.show(text: text, action: action)
        }
    }
}

/// RelevancePress.swift: one of the two buttons, for Objective-C.
@objcMembers final class RelevanceButtonBox: NSObject {
    let more: Bool
    let pressed: Bool
    let label: String
    let shortTitle: String

    init(more: Bool, pressed: Bool, label: String, shortTitle: String) {
        self.more = more
        self.pressed = pressed
        self.label = label
        self.shortTitle = shortTitle
    }
}

/// RelevancePress.swift: the notice after a press, along the bottom of the window, with Undo or Retry.
@MainActor final class RelevanceToast: UIView {
    private static weak var current: RelevanceToast?
    private let label = UILabel()
    private let button = UIButton(type: .system)
    private var action: (() -> Void)?

    static func show(text: String, action: (title: String, action: () -> Void)?) {
        current?.removeFromSuperview()
        guard let window = TeamMarkRead.topPresenter()?.view.window else { return }
        let toast = RelevanceToast()
        toast.configure(text: text, action: action)
        window.addSubview(toast)
        toast.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            toast.centerXAnchor.constraint(equalTo: window.centerXAnchor),
            toast.widthAnchor.constraint(lessThanOrEqualToConstant: 520),
            toast.leadingAnchor.constraint(greaterThanOrEqualTo: window.leadingAnchor, constant: 12),
            toast.trailingAnchor.constraint(lessThanOrEqualTo: window.trailingAnchor, constant: -12),
            toast.bottomAnchor.constraint(equalTo: window.safeAreaLayoutGuide.bottomAnchor, constant: -16),
        ])
        current = toast
        UIAccessibility.post(notification: .announcement, argument: text)
        let seconds = action == nil ? RelevancePressRules.undoneSeconds : RelevancePressRules.undoSeconds
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { [weak toast] in toast?.removeFromSuperview() }
    }

    private func configure(text: String, action: (title: String, action: () -> Void)?) {
        backgroundColor = UIColor(white: 0.12, alpha: 0.94)
        layer.cornerRadius = 12
        label.text = text
        label.textColor = .white
        label.numberOfLines = 0
        label.font = UIFontMetrics(forTextStyle: .callout).scaledFont(for: .systemFont(ofSize: 15))
        label.adjustsFontForContentSizeCategory = true
        let stack = UIStackView(arrangedSubviews: [label])
        stack.axis = .horizontal
        stack.spacing = 12
        stack.alignment = .center
        if let action {
            self.action = action.action
            button.setTitle(action.title, for: .normal)
            button.setTitleColor(UIColor(red: 0.56, green: 0.8, blue: 1, alpha: 1), for: .normal)
            button.titleLabel?.font = .systemFont(ofSize: 15, weight: .semibold)
            button.addTarget(self, action: #selector(tapped), for: .touchUpInside)
            button.setContentHuggingPriority(.required, for: .horizontal)
            stack.addArrangedSubview(button)
        }
        addSubview(stack)
        stack.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 16),
            stack.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -16),
            stack.topAnchor.constraint(equalTo: topAnchor, constant: 12),
            stack.bottomAnchor.constraint(equalTo: bottomAnchor, constant: -12),
        ])
    }

    @objc private func tapped() {
        removeFromSuperview()
        action?()
    }
}
