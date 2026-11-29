//
//  HiddenTextTraining.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// A Hide Text pattern trained for the site in the trainer (forum #13982). The server removes its matches from story
/// bodies (apps/analyzer/hidden_text.py) and never changes a story's score, so a pattern is only ever on or off.
struct HiddenTextPattern: Identifiable, Hashable {
    let text: String
    let isRegex: Bool
    /// False once the reader turns it off in this trainer. It stays listed, off, until the classifiers reload.
    let isOn: Bool
    let scope: ClassifierScope
    let folderName: String

    var id: String { "\(classifierType):\(text)" }

    /// The classifier type NewsBlurAppDelegate.m and apps/analyzer/views.py save_classifier name it by.
    var classifierType: String { HiddenTextTraining.classifierType(isRegex: isRegex) }

    /// The site's patterns from apps/analyzer/models.py get_classifiers_for_user: hidden_texts and hidden_text_regex,
    /// with the scopes of both under hidden_texts_scope.
    static func saved(in classifiers: AnyDictionary?) -> [HiddenTextPattern] {
        var patterns: [HiddenTextPattern] = []
        for isRegex in [false, true] {
            let key = HiddenTextTraining.classifierKey(isRegex: isRegex)
            guard let saved = classifiers?[key] as? AnyDictionary else { continue }
            for (name, score) in saved {
                guard let text = name as? String else { continue }
                let scope = ClassifierScopeResolver.resolveInfo(from: classifiers, classifierKey: key, name: text)
                patterns.append(HiddenTextPattern(text: text, isRegex: isRegex, isOn: (score as? Int ?? 0) > 0,
                                                  scope: scope.scope, folderName: scope.folderName))
            }
        }
        return patterns.sorted { ($0.isRegex ? 1 : 0, $0.text) < ($1.isRegex ? 1 : 0, $1.text) }
    }
}

/// HiddenTextTraining.swift saves Hide Text patterns from TrainerHiddenTextSection.swift. The save keys follow
/// apps/analyzer/views.py HIDDEN_TEXT_KEYS: like_hidden_text to add a pattern and remove_like_hidden_text to remove it,
/// with _regex for a regex, plus the scope and folder like any other classifier.
@MainActor enum HiddenTextTraining {
    nonisolated static func classifierType(isRegex: Bool) -> String {
        isRegex ? "hidden_text_regex" : "hidden_text"
    }

    /// The key of the site's classifiers in NewsBlurAppDelegate.m's activeClassifiers.
    nonisolated static func classifierKey(isRegex: Bool) -> String {
        isRegex ? "hidden_text_regex" : "hidden_texts"
    }

    static func parameters(pattern: String, isRegex: Bool, on: Bool, feedId: String, scope: ClassifierScope,
                           folderName: String) -> [String: Any] {
        var parameters: [String: Any] = [(on ? "like_" : "remove_like_") + classifierType(isRegex: isRegex): pattern,
                                         "feed_id": feedId]
        if scope != .feed {
            parameters["scope"] = scope.rawValue
            if scope == .folder && !folderName.isEmpty {
                parameters["folder_name"] = folderName
            }
        }
        return parameters
    }

    /// Turns a pattern on or off at its scope. The trainer shows the change at once, and puts it back if the server
    /// refuses it, like a pattern added without Premium Archive.
    static func save(_ pattern: String, isRegex: Bool, on: Bool, feedId: String, scope: ClassifierScope,
                     folderName: String) {
        guard let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else { return }
        let previous = setLocally(pattern, isRegex: isRegex, on: on, feedId: feedId)
        let parameters = parameters(pattern: pattern, isRegex: isRegex, on: on, feedId: feedId, scope: scope,
                                    folderName: folderName)
        appDelegate.post("\(host)/classifier/save", parameters: parameters, success: { _, response in
            MainActor.assumeIsolated {
                if let refusal = refusal(in: response) {
                    restoreLocally(pattern, isRegex: isRegex, previous: previous, feedId: feedId)
                    showError(refusal)
                    return
                }
                HiddenTextRefresher.shared.refreshLoadedStories()
            }
        }, failure: { _, _ in
            MainActor.assumeIsolated {
                restoreLocally(pattern, isRegex: isRegex, previous: previous, feedId: feedId)
                showError(NBLocalization.text("Couldn't reach NewsBlur. Check your connection and try again."))
            }
        })
    }

    /// Moves a pattern that's on to another scope: removed where it was, then saved where it goes, so a move that
    /// fails halfway leaves it off rather than in two places.
    static func changeScope(_ pattern: HiddenTextPattern, from oldScope: ClassifierScope, oldFolderName: String,
                            to newScope: ClassifierScope, folderName: String, feedId: String) {
        guard let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else { return }
        let url = "\(host)/classifier/save"
        let remove = parameters(pattern: pattern.text, isRegex: pattern.isRegex, on: false, feedId: feedId,
                                scope: oldScope, folderName: oldFolderName)
        let add = parameters(pattern: pattern.text, isRegex: pattern.isRegex, on: true, feedId: feedId,
                             scope: newScope, folderName: folderName)
        setScopeLocally(pattern, scope: newScope, folderName: folderName, feedId: feedId)
        appDelegate.post(url, parameters: remove, success: { _, _ in
            appDelegate.post(url, parameters: add, success: { _, response in
                MainActor.assumeIsolated {
                    if let refusal = refusal(in: response) {
                        showError(refusal)
                    }
                    HiddenTextRefresher.shared.refreshLoadedStories()
                }
            }, failure: { _, _ in
                MainActor.assumeIsolated {
                    showError(NBLocalization.text("Couldn't reach NewsBlur. Check your connection and try again."))
                    HiddenTextRefresher.shared.refreshLoadedStories()
                }
            })
        }, failure: { _, _ in
            MainActor.assumeIsolated {
                showError(NBLocalization.text("Couldn't reach NewsBlur. Check your connection and try again."))
            }
        })
    }

    /// The story with the text the reader's patterns removed put back, marked, from /rss_feeds/story_changes
    /// (apps/rss_feeds/views.py), or nil if it couldn't be fetched.
    static func fetchRevealedStory(hash: String) async -> String? {
        guard let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else { return nil }
        let parameters: [String: Any] = ["story_hash": hash, "show_changes": "false", "show_hidden_text": "true"]
        return await withCheckedContinuation { continuation in
            appDelegate.get("\(host)/rss_feeds/story_changes", parameters: parameters, success: { _, response in
                let story = (response as? [String: Any])?["story"] as? [String: Any]
                continuation.resume(returning: story?["story_content"] as? String)
            }, failure: { _, _ in
                continuation.resume(returning: nil)
            })
        }
    }

    /// apps/analyzer/views.py save_classifier answers code -1 and a message for a pattern it won't save.
    private static func refusal(in response: Any?) -> String? {
        guard let response = response as? [String: Any], (response["code"] as? Int) == -1 else { return nil }
        return response["message"] as? String ?? NBLocalization.text("Couldn't reach NewsBlur. Check your connection and try again.")
    }

    private static func showError(_ message: String) {
        guard let appDelegate = NewsBlurAppDelegate.shared else { return }
        let trainer = appDelegate.trainerViewController
        if let trainer, trainer.isViewLoaded, trainer.view.window != nil {
            trainer.informError(message)
        } else {
            appDelegate.storyPagesViewController?.currentPage?.informError(message)
        }
    }

    // MARK: Local classifiers

    /// Sets the pattern in the site's classifiers and redraws the trainer. Returns what it replaced.
    @discardableResult
    private static func setLocally(_ pattern: String, isRegex: Bool, on: Bool, feedId: String) -> Any? {
        updateClassifiers(feedId: feedId) { classifiers in
            let key = classifierKey(isRegex: isRegex)
            var patterns = classifiers[key] as? AnyDictionary ?? [:]
            let previous = patterns[pattern]
            patterns[pattern] = on ? 1 : 0
            classifiers[key] = patterns
            return previous
        }
    }

    private static func restoreLocally(_ pattern: String, isRegex: Bool, previous: Any?, feedId: String) {
        updateClassifiers(feedId: feedId) { classifiers in
            let key = classifierKey(isRegex: isRegex)
            var patterns = classifiers[key] as? AnyDictionary ?? [:]
            patterns[pattern] = previous
            classifiers[key] = patterns
            return nil
        }
    }

    /// Records the new scope in hidden_texts_scope, where a trainer opened again reads it.
    private static func setScopeLocally(_ pattern: HiddenTextPattern, scope: ClassifierScope, folderName: String,
                                        feedId: String) {
        updateClassifiers(feedId: feedId) { classifiers in
            let key = ClassifierScopeResolver.metadataKey(for: classifierKey(isRegex: pattern.isRegex))
            var scopes = classifiers[key] as? AnyDictionary ?? [:]
            scopes[pattern.text] = scope == .feed ? nil : ["scope": scope.rawValue, "folder_name": folderName]
            classifiers[key] = scopes
            return nil
        }
    }

    @discardableResult
    private static func updateClassifiers(feedId: String, _ update: (inout AnyDictionary) -> Any?) -> Any? {
        guard let appDelegate = NewsBlurAppDelegate.shared, let collection = appDelegate.storiesCollection else {
            return nil
        }
        // TrainerViewController.swift keeps a story trainer's site classifiers while another list is browsed.
        appDelegate.trainerViewController?.restoreRetainedStoryClassifiers()
        var classifiers = collection.activeClassifiers?[feedId] as? AnyDictionary ?? [:]
        let result = update(&classifiers)
        collection.activeClassifiers?[feedId] = classifiers
        appDelegate.trainerViewController?.captureRetainedStoryContext()
        appDelegate.trainerViewController?.reload()
        return result
    }
}

/// HiddenTextRefresher.swift fetches the loaded stories again after a Hide Text save, since the server removes the
/// text and the stories in memory still have the old patterns' text. Like refresh_hidden_text in
/// media/js/newsblur/common/assetmodel.js, it asks apps/reader/views.py for up to 100 of them, the open story first,
/// and swaps in their story_content and has_hidden_text. The story pages showing them redraw, and a page in the Text
/// view fetches its article text again.
@MainActor @objcMembers final class HiddenTextRefresher: NSObject {
    static let shared = HiddenTextRefresher()

    /// Saves this close together, like tapping through several pills, share one refresh.
    static let debounce: TimeInterval = 1
    /// apps/reader/views.py load_river_stories__redis reads at most 100 story hashes per request.
    static let batchSize = 100

    private var generation = 0

    func refreshLoadedStories() {
        generation += 1
        let requested = generation
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.debounce) { [weak self] in
            self?.refresh(generation: requested)
        }
    }

    private func refresh(generation requested: Int) {
        guard requested == generation, let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else {
            return
        }
        let hashes = storyHashesToRefresh(appDelegate: appDelegate)
        guard !hashes.isEmpty else { return }
        let parameters: [String: Any] = ["h": hashes, "include_hidden": "true", "page": "0"]
        appDelegate.get("\(host)/reader/river_stories", parameters: parameters, success: { [weak self] _, response in
            MainActor.assumeIsolated {
                guard requested == self?.generation else { return }
                self?.apply(response, requestedHashes: hashes, appDelegate: appDelegate)
            }
        }, failure: { _, _ in
            // A failed refresh leaves the stories as they were; reopening the site loads them with the new patterns.
        })
    }

    /// The open story and its neighbors in the pager, then the rest of the list in order.
    private func storyHashesToRefresh(appDelegate: NewsBlurAppDelegate) -> [String] {
        var hashes: [String] = []
        func add(_ story: Any?) {
            guard let hash = (story as? NSDictionary)?["story_hash"] as? String, !hash.isEmpty,
                  !hashes.contains(hash) else { return }
            hashes.append(hash)
        }
        add(appDelegate.activeStory)
        if let pages = appDelegate.storyPagesViewController {
            for page in [pages.currentPage, pages.nextPage, pages.previousPage] {
                add(page?.activeStory)
            }
        }
        for story in appDelegate.storiesCollection?.activeFeedStories ?? [] where hashes.count < Self.batchSize {
            add(story)
        }
        return Array(hashes.prefix(Self.batchSize))
    }

    private func apply(_ response: Any?, requestedHashes: [String], appDelegate: NewsBlurAppDelegate) {
        guard let stories = (response as? [String: Any])?["stories"] as? [[String: Any]] else { return }
        var fresh: [String: [String: Any]] = [:]
        for story in stories {
            if let hash = story["story_hash"] as? String, story["story_content"] is String {
                fresh[hash] = story
            }
        }

        var changedHashes = Set<String>()
        func updated(_ item: Any) -> Any {
            guard let story = item as? NSDictionary, let hash = story["story_hash"] as? String,
                  let freshStory = fresh[hash], let content = freshStory["story_content"] as? String else { return item }
            let hasHiddenText = freshStory["has_hidden_text"] as? Bool ?? false
            guard story["story_content"] as? String != content ||
                    (story["has_hidden_text"] as? Bool ?? false) != hasHiddenText,
                  let copy = story.mutableCopy() as? NSMutableDictionary else { return item }
            copy["story_content"] = content
            copy["has_hidden_text"] = hasHiddenText ? true : nil
            changedHashes.insert(hash)
            return copy
        }

        if let collection = appDelegate.storiesCollection, let loaded = collection.activeFeedStories {
            let stories = loaded.map(updated)
            if !changedHashes.isEmpty {
                appDelegate.showRescoredStories(stories)
                appDelegate.feedDetailViewController?.reload()
            }
        }
        if let active = appDelegate.activeStory, let story = updated(active) as? [AnyHashable: Any] {
            appDelegate.activeStory = story
        }

        // The Text view's article text went through the old patterns too, so any copy kept for offline reading is
        // fetched again (OfflineFetchText.m), and an open Text view asks for it now.
        forgetCachedText(for: requestedHashes, appDelegate: appDelegate)
        if let pages = appDelegate.storyPagesViewController {
            for page in [pages.currentPage, pages.nextPage, pages.previousPage] {
                guard let page, let hash = page.activeStory?["story_hash"] as? String,
                      requestedHashes.contains(hash) else { continue }
                page.reloadHiddenText(contentChanged: changedHashes.contains(hash))
            }
        }
    }

    private func forgetCachedText(for hashes: [String], appDelegate: NewsBlurAppDelegate) {
        guard !hashes.isEmpty, let database = appDelegate.database else { return }
        let placeholders = Array(repeating: "?", count: hashes.count).joined(separator: ",")
        database.inDatabase { db in
            _ = db?.executeUpdate("UPDATE cached_text SET text_json = NULL WHERE story_hash IN (\(placeholders))",
                             withArgumentsIn: hashes)
        }
    }
}

/// StoryHiddenTextState.swift holds one story page's "Show hidden text" state for StoryDetailObjCViewController.m,
/// kept apart from the page's story, which NewsBlurAppDelegate.m replaces whenever the story list changes.
@objcMembers final class StoryHiddenTextState: NSObject {
    private(set) var storyHash = ""
    /// The Story view's link was tapped to show the text the reader's patterns removed.
    var showsHiddenText = false
    /// The story with that text marked, from /rss_feeds/story_changes without story changes.
    var revealedContent: String?
    /// The Text view's article text lost some text to the reader's patterns (apps/rss_feeds/views.py original_text).
    var originalTextHasHiddenText = false
    /// The Text view shows that text, marked.
    var showsHiddenOriginalText = false

    /// A page showing another story starts over.
    func prepare(forStoryHash hash: String?) {
        guard let hash, hash != storyHash else { return }
        reset()
        storyHash = hash
    }

    func reset() {
        showsHiddenText = false
        revealedContent = nil
        originalTextHasHiddenText = false
        showsHiddenOriginalText = false
    }
}
