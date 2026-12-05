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

// MARK: - Above the list

enum RelevanceIntroLook {
    static var cardFill: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFAF5ED, mediumRGB: 0x2C2C2E, darkRGB: 0x161616)
    }
    static var cardBorder: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xD9DBD6, sepiaRGB: 0xD4C8B8, mediumRGB: 0x4A4A4C, darkRGB: 0x333333)
    }
}

/// The first run card and the line under it, above the first group of a list in relevance order
/// (relevance_groups_view.js draw_intro): the card's header with its close, what Relevance does or that there is
/// nothing to go on yet, "Got it" and the link to what relevance has learned; then a quiet line, or the out of date line
/// with Refresh.
struct RelevanceIntroView: View {
    let intro: RelevanceIntro
    let dismiss: () -> Void
    let learned: () -> Void
    let refresh: () -> Void
    /// RelevanceViews.swift: the theme the card is drawn in. The card's wording alone can stay the same across a theme
    /// change, and SwiftUI keeps a view whose values didn't change, so without it the card kept the old theme's colors.
    let theme = ThemeManager.shared.effectiveTheme

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let text = intro.cardText, let link = intro.linkTitle {
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 8) {
                        Image(systemName: "arrow.up.arrow.down")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(Color(RelevanceLook.detail))
                            .accessibilityHidden(true)
                        Text(verbatim: NBLocalization.text("Relevance").uppercased())
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(Color(RelevanceLook.detail))
                            .accessibilityAddTraits(.isHeader)
                        Rectangle()
                            .fill(Color(RelevanceIntroLook.cardBorder))
                            .frame(height: 1)
                            .accessibilityHidden(true)
                        Button(action: dismiss) {
                            Image(systemName: "xmark")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(Color(RelevanceLook.detail))
                                .frame(width: 28, height: 22)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(Text(verbatim: NBLocalization.text("Dismiss")))
                        .accessibilityIdentifier("relevance-intro-close")
                    }
                    Text(verbatim: text)
                        .font(.system(size: 13))
                        .foregroundColor(Color(RelevanceLook.text))
                        .fixedSize(horizontal: false, vertical: true)
                    HStack(spacing: 20) {
                        Button(action: dismiss) {
                            Text(verbatim: NBLocalization.text("Got it"))
                                .font(.system(size: 13, weight: .semibold))
                                .foregroundColor(Color(RelevanceLook.action))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("relevance-intro-got-it")
                        Button(action: learned) {
                            Text(verbatim: link)
                                .font(.system(size: 13, weight: .semibold))
                                .foregroundColor(Color(RelevanceLook.action))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("relevance-intro-learned")
                    }
                }
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 8).fill(Color(RelevanceIntroLook.cardFill)))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color(RelevanceIntroLook.cardBorder), lineWidth: 1))
            }
            if let line = intro.lineText {
                HStack(spacing: 10) {
                    Text(verbatim: line)
                        .font(.system(size: 12))
                        .foregroundColor(Color(RelevanceLook.detail))
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 4)
                    if let action = intro.lineAction {
                        Button(action: refresh) {
                            Text(verbatim: action)
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundColor(Color(RelevanceLook.action))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("relevance-intro-refresh")
                    }
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(RelevanceLook.background))
    }
}

/// RelevanceViews.swift: what the card and its line do, in the titles list and above the cards.
@MainActor enum RelevanceIntroActions {
    static func view(_ intro: RelevanceIntro, controller: FeedDetailObjCViewController) -> RelevanceIntroView {
        RelevanceIntroView(intro: intro, dismiss: { [weak controller] in
            RelevanceList.shared.dismissIntro()
            controller?.reload()
        }, learned: { [weak controller] in
            guard let collection = controller?.storiesCollection else { return }
            RelevanceLearnedPresenter.show(scope: isTeamList(collection) ? "team" : "personal", tab: nil)
        }, refresh: { [weak controller] in
            refresh(controller)
        })
    }

    /// Refresh on a list whose order is out of date opens it again from its very top, in the new order. It is a fresh
    /// selection of the list (FeedDetailObjCViewController.m beginExplicitFeedSelection), as choosing the folder again
    /// is: otherwise the first page saved from the old order shows first, and when the new one comes the story that was
    /// on top keeps its place, leaving the new stories above it scrolled off.
    static func refresh(_ controller: FeedDetailObjCViewController?) {
        guard let controller else { return }
        controller.beginExplicitFeedSelection()
        controller.reloadStories()
        guard let feedDetail = controller as? FeedDetailViewController,
              let scrollView = feedDetail.isLegacyTable ? feedDetail.storyTitlesTable : feedDetail.gridScrollView else { return }
        feedDetail.newStoriesListScrollsItself()
        scrollView.setContentOffset(CGPoint(x: scrollView.contentOffset.x, y: -scrollView.adjustedContentInset.top), animated: false)
    }

    /// The learned screen opens on the team's side for a team folder or site, as the web's card link does
    /// (relevance_groups_view.js on_team), and on the person's own otherwise.
    static func isTeamList(_ collection: StoriesCollection) -> Bool {
        collection.isRiverView ? TeamFeedList.shared.isTeamFolder(collection.activeFolder)
            : TeamFeedList.shared.isTeamSite(collection.activeFeedIdStr)
    }
}

/// RelevanceViews.swift: the titles list's first row in relevance order, holding the card and its line
/// (FeedDetailObjCViewController.m).
@objcMembers final class RelevanceIntroCell: UITableViewCell {
    static let reuseIdentifier = "RelevanceIntroCell"

    private var host: UIHostingController<RelevanceIntroView>?
    private static var heights: [String: CGFloat] = [:]

    override init(style: UITableViewCell.CellStyle, reuseIdentifier: String?) {
        super.init(style: style, reuseIdentifier: reuseIdentifier)
        selectionStyle = .none
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("RelevanceIntroCell is made in code") }

    @objc(configureWithController:)
    func configure(controller: FeedDetailObjCViewController) {
        guard let collection = controller.storiesCollection, let intro = RelevanceList.shared.intro(collection) else { return }
        let view = RelevanceIntroActions.view(intro, controller: controller)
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
        accessibilityIdentifier = "relevance-intro"
    }

    /// The row's height for the list's width: the card and line as SwiftUI lays them out, worked out once per wording,
    /// width and language.
    @objc(heightForWidth:controller:)
    static func height(width: CGFloat, controller: FeedDetailObjCViewController) -> CGFloat {
        guard width > 0, let collection = controller.storiesCollection,
              let intro = RelevanceList.shared.intro(collection) else { return 0 }
        let key = [intro.cardText ?? "", intro.linkTitle ?? "", intro.lineText ?? "", intro.lineAction ?? "",
                   "\(width)"].joined(separator: "|")
        if let height = heights[key] { return height }
        let host = UIHostingController(rootView: RelevanceIntroView(intro: intro, dismiss: {}, learned: {}, refresh: {}))
        let height = ceil(host.sizeThatFits(in: CGSize(width: width, height: .greatestFiniteMagnitude)).height)
        heights[key] = height
        return height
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
    /// Whether a story that has left the open list is still read on the device. The app remembers each story it marks
    /// read until it is marked unread again, in whatever list, or the feed list loads the server's counts.
    var isReadOffList: (String) -> Bool
    /// A story that has left the open list as the device holds it now: the story the app still has open when it is
    /// this one, else its offline copy, or nil when the device keeps neither.
    var heldOffList: (String) -> [AnyHashable: Any]?
    /// The app's own marks of one story on the device, which also move its site's unread counts by one and write its
    /// offline copy. The list's copy of the story is the one marked; a story that has left the list is marked as given.
    var markRead: ([AnyHashable: Any]) -> Void
    var markUnread: ([AnyHashable: Any]) -> Void
    /// Puts the story in the open list in place of the list's copy, when the list has it.
    var putInList: ([AnyHashable: Any]) -> Void
    /// Records clustered copies' read states in the first page cache by hash, whether or not their story's cluster
    /// still has them.
    var recordCopies: ([[AnyHashable: Any]]) -> Void
    /// Draws the list again after a change.
    var redraw: () -> Void

    /// The open list's stories in the app (StoriesCollection.m).
    static func live(app: NewsBlurAppDelegate, collection: StoriesCollection,
                     controller: FeedDetailObjCViewController) -> RelevanceGroupMarkStore {
        RelevanceGroupMarkStore(story: { collection.activeFeedStory(withHash: $0) },
                                isUnread: { collection.isStoryUnread($0) },
                                isReadOffList: { (app.recentlyReadStories?[$0] as? Bool) == true },
                                heldOffList: { hash in
            if let open = app.activeStory, (open["story_hash"] as? String) == hash { return open }
            return offlineStory(hash, database: app.database)
        }, markRead: { collection.markStoryRead($0) },
                                markUnread: { collection.markStoryUnread($0) },
                                putInList: { story in
            guard let hash = story["story_hash"] as? String, collection.activeFeedStory(withHash: hash) != nil else { return }
            collection.replaceStory(story, withId: hash)
        }, recordCopies: { copies in
            guard let account = app.activeUsername, !account.isEmpty else { return }
            for copy in copies {
                StoryFirstPageCache.shared.record(story: copy as NSDictionary, fields: ["read_status"], account: account, host: app.url)
            }
        }, redraw: {
            collection.calculateStoryLocations()
            controller.reload()
        })
    }

    /// A story's offline copy as StoriesCollection.m last wrote it to the stories table, or nil when there is none.
    static func offlineStory(_ hash: String, database: FMDatabaseQueue?) -> [AnyHashable: Any]? {
        var story: [AnyHashable: Any]?
        database?.inDatabase { db in
            guard let rows = db?.executeQuery("SELECT story_json FROM stories WHERE story_hash = ?", withArgumentsIn: [hash]) else { return }
            if rows.next(), let data = rows.string(forColumn: "story_json")?.data(using: .utf8) {
                story = (try? JSONSerialization.jsonObject(with: data)) as? [AnyHashable: Any]
            }
            rows.close()
        }
        return story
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

    /// What one try changed of one story on the device.
    struct Change {
        let hash: String
        /// The story as it was before the try marked it.
        let before: [AnyHashable: Any]
        /// The clustered copies the try marked with it, by hash, each as it was before.
        let copies: [String: [AnyHashable: Any]]
    }

    /// A story's clustered copies.
    static func copies(_ story: [AnyHashable: Any]) -> [Any] {
        (story["cluster_stories"] as? [Any]) ?? []
    }

    /// The clustered copies whose read state differs between a story before and after a mark, by hash, each as it was
    /// before.
    static func changedCopies(before: [AnyHashable: Any], after: [AnyHashable: Any]) -> [String: [AnyHashable: Any]] {
        var earlier: [String: [AnyHashable: Any]] = [:]
        for case let copy as [AnyHashable: Any] in copies(before) {
            if let hash = copy["story_hash"] as? String { earlier[hash] = copy }
        }
        var changed: [String: [AnyHashable: Any]] = [:]
        for case let copy as [AnyHashable: Any] in copies(after) {
            guard let hash = copy["story_hash"] as? String, let was = earlier[hash],
                  TeamReadStatus.intValue(was["read_status"]) != TeamReadStatus.intValue(copy["read_status"]) else { continue }
            changed[hash] = was
        }
        return changed
    }

    /// The story with the named clustered copies' read states put back, and every other copy as the story has it now.
    /// A named copy the story no longer has stays out.
    static func restoring(_ copiesBefore: [String: [AnyHashable: Any]], in story: [AnyHashable: Any]) -> [AnyHashable: Any] {
        guard !copiesBefore.isEmpty, story["cluster_stories"] is [Any] else { return story }
        var restored = story
        restored["cluster_stories"] = copies(story).map { item -> Any in
            guard var copy = item as? [AnyHashable: Any], let hash = copy["story_hash"] as? String,
                  let was = copiesBefore[hash] else { return item }
            copy["read_status"] = was["read_status"] ?? 0
            return copy
        }
        return restored
    }

    /// Marks read on the device the group's stories unread now, and returns what that changed of each.
    static func markLocally(_ hashes: [String], store: RelevanceGroupMarkStore) -> [Change] {
        var changed: [Change] = []
        for hash in hashes {
            guard let story = store.story(hash), store.isUnread(story) else { continue }
            store.markRead(story)
            let after = store.story(hash) ?? story
            changed.append(Change(hash: hash, before: story, copies: changedCopies(before: story, after: after)))
        }
        if !changed.isEmpty { store.redraw() }
        return changed
    }

    /// Puts back what one try changed: each story it marked that is still read on the device goes back to unread,
    /// whether or not it is still in the open list, and the clustered copies the try marked go back to their read
    /// states from before. Only those read states change, in the story as the device holds it now: the list's copy;
    /// for a story that has left the list, the story the app still has open when it is this one, else its offline
    /// copy, and the copy saved before the try only when the device keeps neither. Every other field and copy stays as
    /// it is now, and a copy the story no longer has stays out of it, while the first page cache gets back the read
    /// state of every copy the try marked. The copies are put in the list first, so the unread mark writes the story's
    /// offline copy with them.
    static func putBack(_ changed: [Change], store: RelevanceGroupMarkStore) {
        for change in changed {
            let listed = store.story(change.hash)
            let stillRead = listed.map { !store.isUnread($0) } ?? store.isReadOffList(change.hash)
            guard stillRead else { continue }
            let story = restoring(change.copies, in: listed ?? store.heldOffList(change.hash) ?? change.before)
            if !change.copies.isEmpty {
                store.putInList(story)
                store.recordCopies(Array(change.copies.values))
            }
            store.markUnread(story)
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
