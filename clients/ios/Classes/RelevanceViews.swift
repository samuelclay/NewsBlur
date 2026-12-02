//
//  RelevanceViews.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// RelevanceViews.swift: what a list in relevance order draws (RelevanceOrder.swift has the rules): a group's header,
/// as a row of the titles list (FeedDetailObjCViewController.m) and above a group's first card (FeedDetailGridView.swift),
/// the group's Mark as read, and the order's choice in the story list's options with the explanation and offer of
/// Premium Archive for an account without the plan.

enum RelevanceLook {
    static var background: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xF4F4F2, sepiaRGB: 0xF3E2CB, mediumRGB: 0x3A3A3C, darkRGB: 0x1E1E1E)
    }
    static var text: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x404040, sepiaRGB: 0x3C2E22, mediumRGB: 0xE8E8E8, darkRGB: 0xDDDDDD)
    }
    static var detail: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x8F918B, sepiaRGB: 0x8B7B6B, mediumRGB: 0xAEAEB2, darkRGB: 0x98989D)
    }
    /// The bars, one neutral color, as PREMIUM_TEAM.md decided.
    static var bars: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x6F7A86, sepiaRGB: 0x8B7B6B, mediumRGB: 0xB5BCC4, darkRGB: 0xA4ABB3)
    }
    static var action: UIColor { TeamFeedListLook.accentText }
}

/// Four small bars filled by rank.
struct RelevanceBars: View {
    let level: Int

    var body: some View {
        HStack(alignment: .bottom, spacing: 2) {
            ForEach(0..<4, id: \.self) { index in
                RoundedRectangle(cornerRadius: 1)
                    .fill(Color(RelevanceLook.bars).opacity(index < level ? 1 : 0.25))
                    .frame(width: 3, height: CGFloat(5 + index * 3))
            }
        }
        // RelevanceViews.swift: the bars read as a meter, short to tall, in either writing direction.
        .environment(\.layoutDirection, .leftToRight)
        .accessibilityHidden(true)
    }
}

/// A group's header: its bars, name, unread count and the bottom group's hidden count, with a chevron that collapses or
/// opens it and the group's Mark as read.
struct RelevanceGroupHeaderView: View {
    let header: RelevanceGroupHeader
    let toggle: () -> Void
    let markRead: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            Button(action: toggle) {
                HStack(spacing: 8) {
                    Image(systemName: header.collapsed ? "chevron.forward" : "chevron.down")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(Color(RelevanceLook.detail))
                        .frame(width: 12)
                    RelevanceBars(level: header.level)
                    Text(verbatim: header.label.uppercased())
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundColor(Color(RelevanceLook.text))
                    Text(verbatim: NBLocalization.formattedCount(header.count))
                        .font(.system(size: 12, weight: .medium).monospacedDigit())
                        .foregroundColor(Color(RelevanceLook.detail))
                    if let hidden = header.hiddenText {
                        Text(verbatim: hidden)
                            .font(.system(size: 11))
                            .foregroundColor(Color(RelevanceLook.detail))
                            .lineLimit(1)
                    }
                    Spacer(minLength: 4)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text(verbatim: RelevanceGroupText.accessibility(header)))
            .accessibilityHint(Text(verbatim: header.collapsed ? NBLocalization.text("Shows this group") : NBLocalization.text("Hides this group")))
            .accessibilityAddTraits(.isHeader)
            if header.count > 0 {
                Button(NBLocalization.text("Mark as read"), action: markRead)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(Color(RelevanceLook.action))
                    .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, 14)
        .frame(height: RelevanceGroupHeaderCell.height)
        .background(Color(RelevanceLook.background))
    }
}

enum RelevanceGroupText {
    static func accessibility(_ header: RelevanceGroupHeader) -> String {
        var parts = [header.label, TeamReadStatus.plural(NBLocalization.text("%@ unread stories"), [NSNumber(value: header.count)])]
        if let hidden = header.hiddenText { parts.append(hidden) }
        if header.collapsed { parts.append(NBLocalization.text("Collapsed")) }
        return parts.joined(separator: ", ")
    }
}

/// RelevanceViews.swift: the titles list's row for a group's header (FeedDetailObjCViewController.m).
@objcMembers final class RelevanceGroupHeaderCell: UITableViewCell {
    static let reuseIdentifier = "RelevanceGroupHeaderCell"
    static let height: CGFloat = 40

    private var host: UIHostingController<RelevanceGroupHeaderView>?

    override init(style: UITableViewCell.CellStyle, reuseIdentifier: String?) {
        super.init(style: style, reuseIdentifier: reuseIdentifier)
        selectionStyle = .none
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("RelevanceGroupHeaderCell is made in code") }

    /// Draws the header of a group of the open list, whose chevron collapses it and whose Mark as read marks it.
    @objc(configureWithTier:controller:)
    func configure(tier: Int, controller: FeedDetailObjCViewController) {
        guard let collection = controller.storiesCollection,
              let header = RelevanceList.shared.header(tier: tier, all: RelevanceList.stories(collection)) else { return }
        let view = RelevanceGroupHeaderView(header: header, toggle: { [weak controller] in
            guard let controller else { return }
            RelevanceGroupActions.toggle(tier: tier, controller: controller)
        }, markRead: { [weak controller] in
            guard let controller else { return }
            RelevanceGroupActions.markRead(tier: tier, controller: controller)
        })
        if let host {
            host.rootView = view
        } else {
            let host = UIHostingController(rootView: view)
            host.view.backgroundColor = .clear
            host.view.translatesAutoresizingMaskIntoConstraints = false
            contentView.addSubview(host.view)
            NSLayoutConstraint.activate([
                host.view.leadingAnchor.constraint(equalTo: contentView.leadingAnchor),
                host.view.trailingAnchor.constraint(equalTo: contentView.trailingAnchor),
                host.view.topAnchor.constraint(equalTo: contentView.topAnchor),
                host.view.bottomAnchor.constraint(equalTo: contentView.bottomAnchor),
            ])
            self.host = host
        }
        backgroundColor = RelevanceLook.background
        accessibilityIdentifier = "relevance-group-\(tier)"
    }
}

/// RelevanceViews.swift: what a group's header does.
@MainActor @objcMembers final class RelevanceGroupActions: NSObject {
    /// Collapses or opens a group, remembered for the list. Paging walks the open groups only, so the list loads again
    /// in its new groups.
    static func toggle(tier: Int, controller: FeedDetailObjCViewController) {
        RelevanceList.shared.toggle(tier: tier)
        controller.reloadStories()
    }

    /// Marks the group's unread stories loaded in the open list read, asking first where that reaches teammates, as
    /// every such mark does (TeamMarkRead.swift).
    static func markRead(tier: Int, controller: FeedDetailObjCViewController) {
        guard let app = NewsBlurAppDelegate.shared, let collection = controller.storiesCollection else { return }
        let stories = RelevanceRules.groupMarks(tier: tier, stories: RelevanceList.stories(collection))
        guard !stories.isEmpty else { return }
        let feedIds = Array(Set(stories.compactMap { $0["story_feed_id"].map { String(describing: $0) } }))
        let mark = { RelevanceGroupMark.mark(stories, app: app, collection: collection, controller: controller) }
        if !TeamMarkRead.ask(storiesOfFeedIds: feedIds, confirmed: mark) { mark() }
    }
}

/// RelevanceViews.swift: the stories a group's Mark as read changes on the device, as the open list holds them.
/// RelevanceGroupMark works through this, so the rules are the same in the app and in its tests.
@MainActor struct RelevanceGroupMarkStore {
    /// The story as the open list holds it now, or nil when it has left the list.
    var story: (String) -> [AnyHashable: Any]?
    var isUnread: ([AnyHashable: Any]) -> Bool
    /// The app's own marks of one story on the device, which also move its site's unread counts by one.
    var markRead: ([AnyHashable: Any]) -> Void
    var markUnread: ([AnyHashable: Any]) -> Void
    /// Puts a story's clustered copies back as they were, read or unread, in the list and in the first page cache.
    var restoreCluster: (String, [Any]) -> Void
    /// Draws the list again after a change.
    var redraw: () -> Void

    /// The open list's stories in the app (StoriesCollection.m).
    static func live(app: NewsBlurAppDelegate, collection: StoriesCollection,
                     controller: FeedDetailObjCViewController) -> RelevanceGroupMarkStore {
        RelevanceGroupMarkStore(story: { collection.activeFeedStory(withHash: $0) },
                                isUnread: { collection.isStoryUnread($0) },
                                markRead: { collection.markStoryRead($0) },
                                markUnread: { collection.markStoryUnread($0) },
                                restoreCluster: { hash, children in
            guard var story = collection.activeFeedStory(withHash: hash) else { return }
            story["cluster_stories"] = children
            collection.replaceStory(story, withId: hash)
            if (app.activeStory?["story_hash"] as? String) == hash { app.activeStory = story }
            guard let account = app.activeUsername, !account.isEmpty else { return }
            for case let child as NSDictionary in children {
                StoryFirstPageCache.shared.record(story: child, fields: ["read_status"], account: account, host: app.url)
            }
        }, redraw: {
            collection.calculateStoryLocations()
            controller.reload()
        })
    }
}

/// RelevanceViews.swift: what a group's Mark as read sends: always one bulk read, the first time and on every retry.
/// Each try marks on the device only the group's stories unread at that moment, so a site's count moves once per story
/// that changed. A try the server doesn't take puts back exactly what that try changed, clustered copies included, and
/// offers Retry. The app's queue of unsent reads isn't used: it keeps single reads and sends them without team_bulk
/// (NewsBlurAppDelegate.m queueReadStories:, syncQueuedReadStories:), which on team sites would change the team's read
/// state with no undo kept.
@MainActor enum RelevanceGroupMark {
    static func mark(_ stories: [[AnyHashable: Any]], app: NewsBlurAppDelegate, collection: StoriesCollection,
                     controller: FeedDetailObjCViewController) {
        guard let server = app.url else { return }
        let store = RelevanceGroupMarkStore.live(app: app, collection: collection, controller: controller)
        attempt(stories.compactMap { $0["story_hash"] as? String }, store: store, post: { parameters, done in
            app.post("\(server)/reader/mark_story_hashes_as_read", parameters: parameters,
                     success: { _, _ in done(true) }, failure: { _, _ in done(false) })
        }, offerRetry: { retry in
            RelevanceToast.show(text: failedText, action: (NBLocalization.text("Retry"), retry))
        }, sent: {
            app.feedsViewController?.reloadFeedTitlesTable()
        })
    }

    static var failedText: String { NBLocalization.text("Couldn't mark these stories read.") }

    /// One bulk read, which on team sites the team keeps to undo as it keeps a site's mark (apps/reader/views.py
    /// mark_story_hashes_as_read team_bulk, as the web's mark_relevance_stories sends). Every try names the whole group;
    /// the server leaves a story already read as it is.
    static func parameters(_ hashes: [String]) -> [String: Any] {
        ["story_hash": hashes, "team_bulk": "1"]
    }

    /// Marks read on the device the group's stories unread now, and returns them as they were before, their clustered
    /// copies included.
    static func markLocally(_ hashes: [String], store: RelevanceGroupMarkStore) -> [(hash: String, before: [AnyHashable: Any])] {
        var changed: [(hash: String, before: [AnyHashable: Any])] = []
        for hash in hashes {
            guard let story = store.story(hash), store.isUnread(story) else { continue }
            changed.append((hash, story))
            store.markRead(story)
        }
        if !changed.isEmpty { store.redraw() }
        return changed
    }

    /// Puts back what one try changed: each story it marked that is still read goes back to unread, and its clustered
    /// copies go back to what they were.
    static func putBack(_ changed: [(hash: String, before: [AnyHashable: Any])], store: RelevanceGroupMarkStore) {
        for (hash, before) in changed {
            guard let story = store.story(hash), !store.isUnread(story) else { continue }
            store.markUnread(story)
            if let children = before["cluster_stories"] as? [Any] { store.restoreCluster(hash, children) }
        }
        if !changed.isEmpty { store.redraw() }
    }

    /// One try: marks on the device, sends the bulk read, and if the server doesn't take it puts back what this try
    /// changed and offers Retry, which is another try.
    static func attempt(_ hashes: [String], store: RelevanceGroupMarkStore,
                        post: @escaping ([String: Any], @escaping (Bool) -> Void) -> Void,
                        offerRetry: @escaping (@escaping () -> Void) -> Void, sent: @escaping () -> Void) {
        let changed = markLocally(hashes, store: store)
        post(parameters(hashes)) { ok in
            if ok {
                sent()
                return
            }
            putBack(changed, store: store)
            offerRetry { attempt(hashes, store: store, post: post, offerRetry: offerRetry, sent: sent) }
        }
    }
}

/// RelevanceViews.swift: the order's choice in the story list's options (FeedDetailObjCViewController.m).
@MainActor @objcMembers final class RelevanceOrderChoice: NSObject {
    static var titles: [String] {
        [NBLocalization.text("Newest first"), NBLocalization.text("Oldest"), NBLocalization.text("Relevance")]
    }

    static func selectedIndex(_ order: String) -> Int {
        switch order {
        case RelevanceRules.oldest: return 1
        case RelevanceRules.relevance: return 2
        default: return 0
        }
    }

    /// The order chosen by its index, saved for the list; Relevance without the plan saves nothing and explains it.
    /// Returns whether the list should load again.
    @objc(chooseIndex:collection:)
    static func choose(index: Int, collection: StoriesCollection) -> Bool {
        let chosen = [RelevanceRules.newest, RelevanceRules.oldest, RelevanceRules.relevance][max(0, min(index, 2))]
        let choice = RelevanceRules.choose(chosen, hasPlan: RelevanceList.hasPlan)
        if choice.upsell {
            offerPlan()
            return false
        }
        guard let key = collection.orderKey else { return false }
        UserDefaults.standard.set(choice.save, forKey: key)
        return true
    }

    /// The explanation of Relevance and the offer of Premium Archive, through the app's premium screen.
    static func offerPlan() {
        // RelevanceViews.swift: the web's offer, word for word (views/feed_options_popover.js draw_relevance_line).
        let alert = UIAlertController(title: NBLocalization.text("Relevance"),
                                      message: NBLocalization.text("Relevance sorts this list into five groups, from highly relevant to not at all, learning from what you read, save and train."),
                                      preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: NBLocalization.text("Get Premium Archive"), style: .default) { _ in
            NewsBlurAppDelegate.shared?.showPremiumDialogForArchive()
        })
        TeamMarkRead.topPresenter()?.present(alert, animated: true)
    }

    /// The segment's title for an account without the plan carries the plan's mark.
    @objc static func segmentTitles() -> [String] {
        var titles = Self.titles
        if !RelevanceList.hasPlan { titles[2] = String(format: NBLocalization.text("%@ (Archive)"), titles[2]) }
        return titles
    }
}
