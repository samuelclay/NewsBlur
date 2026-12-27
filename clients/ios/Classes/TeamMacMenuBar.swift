//
//  TeamMacMenuBar.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import UIKit

/// One visible team folder row in the Mac top menu bar and macOS NSStatusBar dropdown.
struct TeamMacMenuFolderItem: Equatable, Identifiable {
    let id: String
    let path: String
    let title: String
    let depth: Int
    let unreadCount: Int
    let readMode: String

    var displayTitle: String {
        unreadCount > 0 ? "\(title) (\(NBLocalization.formattedCount(unreadCount)))" : title
    }

    var payloadDictionary: [String: Any] {
        [
            "path": path,
            "title": title,
            "depth": depth,
            "unreadCount": unreadCount,
            "readMode": readMode,
        ]
    }
}

/// Pure, testable snapshot of the viewer's team folders and unread counts for the Mac menu bar and status bar extra.
struct TeamMacMenuSnapshot: Equatable {
    let teamName: String
    let totalUnread: Int
    let folders: [TeamMacMenuFolderItem]
    let showInStatusBar: Bool

    static let empty = TeamMacMenuSnapshot(teamName: "", totalUnread: 0, folders: [], showInStatusBar: false)

    var isEmpty: Bool { teamName.isEmpty || folders.isEmpty }

    /// Extracts every visible team folder and its unread count from team folder entries and feed counts, keeping
    /// the root team folder first and nested folders in tree order without double-counting shared feeds.
    static func build(
        entries: [TeamFolderEntry],
        folderFeeds: [String: [String]],
        feedUnreadCounts: [String: Int],
        showInStatusBar: Bool
    ) -> TeamMacMenuSnapshot {
        guard !entries.isEmpty else {
            return TeamMacMenuSnapshot(teamName: "", totalUnread: 0, folders: [], showInStatusBar: showInStatusBar)
        }

        let root = entries.first(where: \.isRoot) ?? entries.min(by: { $0.path.count < $1.path.count })
        let resolvedTeamName: String = {
            if let name = root?.teamName?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty {
                return name
            }
            if let title = root?.title.trimmingCharacters(in: .whitespacesAndNewlines), !title.isEmpty {
                return title
            }
            return entries.compactMap { $0.teamName?.trimmingCharacters(in: .whitespacesAndNewlines) }
                .first { !$0.isEmpty } ?? ""
        }()
        guard !resolvedTeamName.isEmpty else {
            return TeamMacMenuSnapshot(teamName: "", totalUnread: 0, folders: [], showInStatusBar: showInStatusBar)
        }

        // TeamMacMenuBar.swift accepts either native (" ▸ ") or server flat (" - ") folder keys.
        var normalizedFolderFeeds: [String: [String]] = [:]
        for (rawKey, ids) in folderFeeds {
            let flatKey = rawKey.replacingOccurrences(of: TeamFeedList.nativeSeparator, with: TeamFeedList.flatSeparator)
            normalizedFolderFeeds[flatKey, default: []].append(contentsOf: ids)
        }

        let sortedEntries = entries.sorted { lhs, rhs in
            if lhs.isRoot != rhs.isRoot { return lhs.isRoot }
            return comparePaths(lhs.path, rhs.path)
        }

        var allTeamFeedIds = Set<String>()
        var items: [TeamMacMenuFolderItem] = []
        items.reserveCapacity(sortedEntries.count)

        for entry in sortedEntries {
            let flatPath = entry.path.joined(separator: TeamFeedList.flatSeparator)
            guard !flatPath.isEmpty else { continue }
            let prefix = flatPath + TeamFeedList.flatSeparator
            var folderFeedIds = Set<String>()
            for (folderKey, ids) in normalizedFolderFeeds where folderKey == flatPath || folderKey.hasPrefix(prefix) {
                folderFeedIds.formUnion(ids)
            }
            allTeamFeedIds.formUnion(folderFeedIds)

            let unread = folderFeedIds.reduce(0) { $0 + max(0, feedUnreadCounts[$1] ?? 0) }
            let itemId = entry.id.map(String.init) ?? flatPath
            items.append(TeamMacMenuFolderItem(
                id: itemId,
                path: flatPath,
                title: entry.title,
                depth: max(0, entry.path.count - 1),
                unreadCount: unread,
                readMode: entry.readMode
            ))
        }

        let totalUnread = allTeamFeedIds.reduce(0) { $0 + max(0, feedUnreadCounts[$1] ?? 0) }
        return TeamMacMenuSnapshot(
            teamName: resolvedTeamName,
            totalUnread: totalUnread,
            folders: items,
            showInStatusBar: showInStatusBar
        )
    }

    /// Reads the live team folder tree and feed unread counts from TeamFeedList and NewsBlurAppDelegate.
    @MainActor static func current(
        team: TeamFeedList = .shared,
        appDelegate: NewsBlurAppDelegate? = nil,
        defaults: UserDefaults = .standard
    ) -> TeamMacMenuSnapshot {
        let show = TeamMacMenuBar.showStatusBarItem(defaults: defaults)
        guard team.isOnTeam,
              let resolvedAppDelegate = appDelegate ?? NewsBlurAppDelegate.shared,
              resolvedAppDelegate.activeUsername?.isEmpty == false else {
            return TeamMacMenuSnapshot(teamName: "", totalUnread: 0, folders: [], showInStatusBar: show)
        }

        var folderFeeds: [String: [String]] = [:]
        if let dictFolders = resolvedAppDelegate.dictFolders as? [String: [Any]] {
            for (folderName, rawIds) in dictFolders {
                folderFeeds[folderName] = rawIds.map { "\($0)" }
            }
        }

        var feedUnreadCounts: [String: Int] = [:]
        if let dictUnreadCounts = resolvedAppDelegate.dictUnreadCounts as? [String: [AnyHashable: Any]] {
            for (feedId, counts) in dictUnreadCounts {
                let ps = max(0, TeamReadStatus.intValue(counts["ps"]) ?? 0)
                let nt = max(0, TeamReadStatus.intValue(counts["nt"]) ?? 0)
                feedUnreadCounts[feedId] = ps + nt
            }
        }

        return build(
            entries: team.allEntries,
            folderFeeds: folderFeeds,
            feedUnreadCounts: feedUnreadCounts,
            showInStatusBar: show
        )
    }

    /// Plain NSDictionary payload forwarded across the MacWindowChrome AppKit bundle boundary.
    func statusBarPayload() -> NSDictionary {
        let enabled = showInStatusBar && !isEmpty
        let folderPayloads: [[String: Any]] = enabled ? folders.map(\.payloadDictionary) : []
        let toolTip: String
        if !enabled {
            toolTip = ""
        } else if totalUnread > 0 {
            toolTip = String(format: NBLocalization.text("%1$@, %2$@ unread"),
                             teamName, NBLocalization.formattedCount(totalUnread))
        } else {
            toolTip = teamName
        }
        return [
            "enabled": enabled,
            "teamName": enabled ? teamName : "",
            "totalUnread": enabled ? totalUnread : 0,
            "folders": folderPayloads,
            "toolTip": toolTip,
            "openTeamSettingsTitle": NBLocalization.text("Open Team Settings…"),
            "openNewsBlurTitle": NBLocalization.text("Open NewsBlur"),
        ] as NSDictionary
    }

    private static func comparePaths(_ lhs: [String], _ rhs: [String]) -> Bool {
        for (a, b) in zip(lhs, rhs) {
            let order = a.localizedStandardCompare(b)
            if order != .orderedSame { return order == .orderedAscending }
        }
        return lhs.count < rhs.count
    }
}

/// Coordinates the Mac top menu bar's Team menu (AppMenuHelper.swift) and the optional macOS NSStatusBar dropdown
/// (MacWindowChrome/WindowChrome.swift).
@MainActor @objc(TeamMacMenuBar) final class TeamMacMenuBar: NSObject {
    static let preferenceKey = "team_mac_menu_bar_enabled"
    static let menuIdentifier = UIMenu.Identifier("com.newsblur.team.folders")
    static let openFolderNotification = Notification.Name("NewsBlurMacOpenTeamFolder")
    static let openTeamSettingsNotification = Notification.Name("NewsBlurMacOpenTeamSettings")
    static let openAppNotification = Notification.Name("NewsBlurMacOpenApp")

    #if targetEnvironment(macCatalyst)
    nonisolated static let isMacCatalystEnvironment = true
    #else
    nonisolated static let isMacCatalystEnvironment = false
    #endif

    private static var observerTokens: [NSObjectProtocol] = []
    private static var lastSyncedSnapshot: TeamMacMenuSnapshot?

    /// Test seam allowing unit tests to intercept folder navigation from notifications or menu actions.
    static var openFolderHandler: ((String) -> Void)?

    // MARK: - Preference

    /// Defaults to true on Mac Catalyst when unset in UserDefaults.
    static func showStatusBarItem(defaults: UserDefaults) -> Bool {
        if let stored = defaults.object(forKey: preferenceKey) as? NSNumber {
            return stored.boolValue
        }
        return true
    }

    @objc static var showStatusBarItem: Bool {
        get { showStatusBarItem(defaults: .standard) }
        set { setShowStatusBarItem(newValue, defaults: .standard) }
    }

    static func setShowStatusBarItem(_ enabled: Bool, defaults: UserDefaults = .standard) {
        defaults.set(enabled, forKey: preferenceKey)
        syncStatusBar(defaults: defaults, force: true)
        UIMenuSystem.main.setNeedsRebuild()
    }

    // MARK: - Top Menu Bar (UIMenu)

    /// Returns the top-level "Team" menu for AppMenuHelper.swift, evaluating folder unread counts when opened.
    static func menuBarElement() -> UIMenu {
        UIMenu(title: NBLocalization.text("Team"), identifier: menuIdentifier, children: [
            UIDeferredMenuElement.uncached { completion in
                MainActor.assumeIsolated {
                    completion(menuElements(for: TeamMacMenuSnapshot.current()))
                }
            }
        ])
    }

    static func teamMenu() -> UIMenu {
        menuBarElement()
    }

    /// Builds the UIMenuElement children for a given snapshot, kept pure-testable for NewsBlurTests.
    static func menuElements(
        for snapshot: TeamMacMenuSnapshot,
        includeStatusBarToggle: Bool = isMacCatalystEnvironment,
        onSelectFolder: (@MainActor (String) -> Void)? = nil,
        onOpenSettings: (@MainActor () -> Void)? = nil,
        onToggleStatusBar: (@MainActor (Bool) -> Void)? = nil
    ) -> [UIMenuElement] {
        guard !snapshot.isEmpty else { return [] }

        let selectFolder = onSelectFolder ?? { openTeamFolder(path: $0) }
        let openSettings = onOpenSettings ?? { openTeamSettings() }
        let toggleStatusBar = onToggleStatusBar ?? { setShowStatusBarItem($0) }

        let folderActions: [UIMenuElement] = snapshot.folders.map { folder in
            let symbolName = folder.depth == 0 ? "person.2.fill" : "folder"
            return UIAction(title: folder.displayTitle, image: UIImage(systemName: symbolName)) { _ in
                selectFolder(folder.path)
            }
        }

        var footerActions: [UIMenuElement] = [
            UIAction(title: NBLocalization.text("Team Settings…"), image: UIImage(systemName: "gearshape")) { _ in
                openSettings()
            }
        ]
        if includeStatusBarToggle {
            footerActions.append(
                UIAction(
                    title: NBLocalization.text("Show Team Folders in Menu Bar"),
                    state: snapshot.showInStatusBar ? .on : .off
                ) { _ in
                    toggleStatusBar(!snapshot.showInStatusBar)
                }
            )
        }

        return folderActions + [UIMenu(title: "", options: .displayInline, children: footerActions)]
    }

    // MARK: - Status Bar Synchronization & Observers

    @objc static func syncStatusBar() {
        syncStatusBar(defaults: .standard, force: false)
    }

    static func syncStatusBar(defaults: UserDefaults = .standard, force: Bool = false) {
        installObserversIfNeeded()
        let snapshot = TeamMacMenuSnapshot.current(defaults: defaults)
        if !force, snapshot == lastSyncedSnapshot { return }
        lastSyncedSnapshot = snapshot
        #if targetEnvironment(macCatalyst)
        MacReaderChrome.updateTeamMenuBar(snapshot.statusBarPayload())
        #endif
    }

    @objc static func handleTeamStateChanged() {
        installObserversIfNeeded()
        UIMenuSystem.main.setNeedsRebuild()
        syncStatusBar(defaults: .standard, force: true)
    }

    @objc static func installObserversIfNeeded() {
        guard observerTokens.isEmpty else { return }

        let center = NotificationCenter.default
        observerTokens.append(
            center.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil, queue: .main) { _ in
                MainActor.assumeIsolated {
                    handleTeamStateChanged()
                }
            }
        )
        observerTokens.append(
            center.addObserver(forName: Notification.Name("FinishedLoadingFeedsNotification"), object: nil, queue: .main) { _ in
                MainActor.assumeIsolated {
                    syncStatusBar()
                }
            }
        )
        observerTokens.append(
            center.addObserver(forName: openFolderNotification, object: nil, queue: .main) { notification in
                let path = notification.userInfo?["path"] as? String
                MainActor.assumeIsolated {
                    if let path, !path.isEmpty {
                        openTeamFolder(path: path)
                    }
                }
            }
        )
        observerTokens.append(
            center.addObserver(forName: openTeamSettingsNotification, object: nil, queue: .main) { _ in
                MainActor.assumeIsolated {
                    openTeamSettings()
                }
            }
        )
        observerTokens.append(
            center.addObserver(forName: openAppNotification, object: nil, queue: .main) { _ in
                MainActor.assumeIsolated {
                    activateReaderWindowIfNeeded()
                }
            }
        )
        observerTokens.append(
            center.addObserver(forName: NBLocalization.changed, object: nil, queue: .main) { _ in
                MainActor.assumeIsolated {
                    syncStatusBar(defaults: .standard, force: true)
                }
            }
        )
    }

    // MARK: - Navigation

    @objc static func openTeamFolder(path: String) {
        let trimmed = path.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        if let openFolderHandler {
            openFolderHandler(trimmed)
            return
        }
        let flatPath = trimmed.replacingOccurrences(of: TeamFeedList.nativeSeparator, with: TeamFeedList.flatSeparator)
        activateReaderWindowIfNeeded()
        guard let app = NewsBlurAppDelegate.shared else { return }
        if let feedsViewController = app.feedsViewController,
           feedsViewController.selectWidgetSource("folder:" + flatPath) {
            return
        }
        // TeamMacMenuBar.swift queues folder selection if the reader window or feed list is still connecting.
        var components = URLComponents(string: "newsblurwidget://open")
        components?.queryItems = [URLQueryItem(name: "source", value: "folder:" + flatPath)]
        if let url = components?.url {
            _ = app.open(url)
        }
    }

    static func openTeamSettings() {
        activateReaderWindowIfNeeded()
        TeamDialogPresenter.present()
    }

    private static func activateReaderWindowIfNeeded() {
        #if targetEnvironment(macCatalyst)
        if NewsBlurAppDelegate.shared?.window == nil {
            UIApplication.shared.requestSceneSessionActivation(nil, userActivity: nil, options: nil, errorHandler: nil)
        }
        #endif
    }
}
