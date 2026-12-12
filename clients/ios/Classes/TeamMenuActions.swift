//
//  TeamMenuActions.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamMenuActions.swift puts the team's menus (TeamMenus.swift) in the feed list's context menu (long press on iPhone
/// and iPad, right click on the Mac, RowActionMenus.swift) and in the story list's Manage menu
/// (FeedDetailObjCViewController.m manageSite), and does what each item says: the team folder endpoints for the
/// team's folders, the reader's own endpoints for what the server already acts on for the team. Every change is made
/// on the team folder as the latest feed list has it, found again by id when the item is chosen, so a folder deleted or
/// taken away elsewhere since the menu opened leaves quietly. An account on no team never reaches any of this.

/// The app a team menu acts in: its delegate, and the feed list whose folders place a site row.
@MainActor struct TeamMenuContext {
    let app: NewsBlurAppDelegate
    let feeds: FeedsViewController?

    static var current: TeamMenuContext? {
        NewsBlurAppDelegate.shared.map { TeamMenuContext(app: $0, feeds: $0.feedsViewController) }
    }
}

@MainActor @objcMembers final class TeamMenuActions: NSObject {

    // MARK: - Where a row sits

    /// The place a feed list row has for the menu rules, or nil on no team and for rows that are no folder or site of
    /// the person's (All Site Stories, saved stories, blurblogs, searches).
    static func place(feedID: String?, folder: String, in context: TeamMenuContext) -> TeamMenuPlace? {
        let team = TeamFeedList.shared
        let app = context.app
        guard let root = team.root else { return nil }
        guard let feedID else {
            guard RowActionMenus.isUserFolder(folder) else { return nil }
            return TeamMenuPlace(kind: .folder, team: root, folder: team.entry(forNativeFolder: folder))
        }
        guard !app.isSocialFeed(feedID), !app.isSavedFeed(feedID), !app.isSavedSearch(feedID),
              let feed = feed(feedID, in: context) else { return nil }
        let placed = placedFolder(feedID: feedID, section: folder, in: context)
        let exception = (feed["has_exception"] as? NSNumber)?.boolValue == true && feed["exception_type"] as? String == "feed"
        return TeamMenuPlace(kind: .site, team: root, folder: placed,
                             teamSite: team.isTeamSite(feedID) || placed != nil, exception: exception)
    }

    /// The team folder that holds a site row: the row's own folder when it holds the site itself, or the folder inside
    /// it that does when the feed list shows a folder's sites in its parent. nil for a row of the person's own folders.
    static func placedFolder(feedID: String, section: String, in context: TeamMenuContext) -> TeamFolderEntry? {
        let team = TeamFeedList.shared
        guard let sectionEntry = team.entry(forNativeFolder: section), let feeds = context.feeds else { return nil }
        if feeds.ownFeedIds(forFolder: section).contains(feedID) { return sectionEntry }
        let inside = section + TeamFeedList.nativeSeparator
        return feeds.teamFolderNames(holding: feedID).first { $0.hasPrefix(inside) }.flatMap { team.entry(forNativeFolder: $0) }
    }

    /// A site's feed list entry, muted sites included.
    static func feed(_ feedID: String, in context: TeamMenuContext) -> [AnyHashable: Any]? {
        let app = context.app
        if let feed = app.getFeed(feedID), !feed.isEmpty { return feed }
        return app.dictInactiveFeeds?[feedID] as? [AnyHashable: Any]
    }

    // MARK: - The feed list's context menu

    /// The team menu for a row, or nil when the row keeps the reader's own menu (RowActionMenus.swift feedActions).
    static func rowGroups(feedID: String?, folder: String, source: UIView, in context: TeamMenuContext) -> [[RowMenuAction]]? {
        guard let place = place(feedID: feedID, folder: folder, in: context),
              case let .items(keys)? = TeamMenus.menu(place) else { return nil }
        return TeamMenus.groups(keys).map { group in
            group.map { action($0, place: place, feedID: feedID, folder: folder, source: source, in: context) }
        }
    }

    /// The reader's own menu for a folder or site of the person's own, with Move to team added to its organizing
    /// group for someone who may change the team's folders. Anything else is returned as it is.
    static func addingMoveToTeam(_ groups: [[RowMenuAction]], feedID: String?, folder: String, source: UIView,
                                 in context: TeamMenuContext) -> [[RowMenuAction]] {
        guard let place = place(feedID: feedID, folder: folder, in: context), case let .extra(keys)? = TeamMenus.menu(place),
              keys.contains(.moveToTeam) else { return groups }
        let move = action(.moveToTeam, place: place, feedID: feedID, folder: folder, source: source, in: context)
        var groups = groups
        if let organize = groups.firstIndex(where: { $0.contains { $0.id == "rename" } }) {
            groups[organize].append(move)
        } else {
            groups.append([move])
        }
        return groups
    }

    /// One item, as RowActionMenus.swift draws it.
    static func action(_ key: TeamMenuKey, place: TeamMenuPlace, feedID: String?, folder: String, source: UIView?,
                       in context: TeamMenuContext) -> RowMenuAction {
        let item = describe(key, place: place, feedID: feedID, in: context)
        return RowMenuAction(id: "team-\(key.rawValue)", title: item.title, symbol: item.symbol, destructive: item.destructive,
                             subtitle: item.subtitle, disabled: item.note) {
            perform(key, place: place, feedID: feedID, folder: folder, source: source, in: context)
        }
    }

    static func describe(_ key: TeamMenuKey, place: TeamMenuPlace, feedID: String?, in context: TeamMenuContext) -> TeamMenuItem {
        let team = TeamFeedList.shared
        let shared = place.kind == .folder ? place.folder?.readMode == "shared" : team.readMode(feedID) == "shared"
        let muted = feedID.map { context.app.dictInactiveFeeds?[$0] != nil } ?? false
        let mutedBy = feedID.flatMap { feed($0, in: context)?["team_muted_by"] as? [String: Any] }?["username"] as? String
        return TeamMenus.item(key, place: place, shared: shared, siteActive: !muted, mutedBy: mutedBy)
    }

    // MARK: - The story list's Manage menu

    /// The story list's Manage menu for a team folder or team site: the team's items that change it, in the order the
    /// feed list's menu has them. Returns false, adding nothing, for a folder or site of the person's own and on no
    /// team, which keep the reader's own Manage menu (FeedDetailObjCViewController.m manageSite).
    @objc(addManageItemsTo:feedId:folder:)
    static func addManageItems(to menu: MenuViewController, feedId: String?, folder: String?) -> Bool {
        guard let folder, let context = TeamMenuContext.current, let place = place(feedID: feedId, folder: folder, in: context),
              case let .items(keys)? = TeamMenus.menu(place) else { return false }
        let managing: [TeamMenuKey] = place.kind == .folder ?
            [.teamAddSite, .teamAddFolder, .teamSettings, .teamNotifications, .teamMove, .teamRename, .teamDelete, .managed] :
            [.teamNotifications, .mute, .rename, .teamChangeFolders, .teamRemove, .changeFolders, .delete, .managed]
        for key in managing where keys.contains(key) {
            let item = describe(key, place: place, feedID: feedId, in: context)
            // TeamMenuActions.swift: a template glyph, which MenuViewController.m tints as it tints its own icons.
            let image = UIImage(systemName: item.symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: 15)) ?? UIImage()
            menu.addTitle(item.title, iconImage: image, destructive: item.destructive, selectionShouldDismiss: true) {
                perform(key, place: place, feedID: feedId, folder: folder, source: nil, in: context)
            }
        }
        return true
    }

    /// The story list's settings menu on a site (FeedDetailObjCViewController.m doOpenSettingsMenu): on a team site,
    /// "Notifications for the team" goes above the person's own item, which is then "Your notifications". Returns the
    /// title of the person's own item; a site that is no team's keeps "Notifications" and gets nothing added.
    @objc(addTeamNotificationsTo:feedId:folder:)
    static func addTeamNotifications(to menu: MenuViewController, feedId: String?, folder: String?) -> String {
        guard let feedId, let folder, let context = TeamMenuContext.current,
              let place = place(feedID: feedId, folder: folder, in: context), place.teamSite else {
            return NBLocalization.text("Notifications")
        }
        let item = describe(.teamNotifications, place: place, feedID: feedId, in: context)
        let image = UIImage(systemName: item.symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: 15)) ?? UIImage()
        menu.addTitle(item.title, iconImage: image, destructive: false, selectionShouldDismiss: true) {
            perform(.teamNotifications, place: place, feedID: feedId, folder: folder, source: nil, in: context)
        }
        return describe(.notifications, place: place, feedID: feedId, in: context).title
    }

    // MARK: - What each item does

    static func perform(_ key: TeamMenuKey, place: TeamMenuPlace, feedID: String?, folder: String, source: UIView?,
                        in context: TeamMenuContext) {
        let app = context.app
        let feeds = context.feeds ?? app.feedsViewController
        switch key {
        case .markRead:
            let feedIDs = feedID.map { [$0] } ?? (app.feedIds(forFolderTitle: folder) ?? []).map { String(describing: $0) }
            guard !feedIDs.isEmpty, let source else { return }
            app.showMarkReadMenu(withFeedIds: feedIDs, collectionTitle: feedID == nil ? "entire folder" : "site",
                                 sourceView: source, sourceRect: source.bounds) { _ in
                feeds?.feedTitlesTable.reloadData()
            }
        case .reload:
            guard let feedID, let host = app.url else { return }
            app.get("\(host)/reader/refresh_feed/\(feedID)", parameters: nil, success: { _, _ in
                app.reloadFeedsView(false)
            }, failure: { _, error in feeds?.informError(error) })
        case .stats:
            guard let feedID else { return }
            app.openStatistics(withFeed: feedID, sender: source)
        case .notifications:
            guard let feedID else { return }
            app.openNotifications(withFeed: feedID, sender: source)
        case .teamNotifications:
            let holding = feedID.map { id in
                (feeds?.teamFolderNames(holding: id) ?? []).compactMap { TeamFeedList.shared.entry(forNativeFolder: $0) }
            } ?? []
            guard let target = TeamMenus.teamNotificationsPlace(place, feedId: feedID.flatMap { Int($0) }, holding: holding) else { return }
            TeamDialogPresenter.present(tab: .folders, folderId: target.folderId, siteId: target.siteId, notify: true)
        case .train:
            guard let feedID else { return }
            feeds?.selectFeed(feedID, inFolder: folder)
            app.openTrainSite(withFeedLoaded: true, from: source)
        case .mute:
            guard let feedID else { return }
            let mute = app.dictInactiveFeeds?[feedID] == nil
            let title = describe(.mute, place: place, feedID: feedID, in: context).title
            send(TeamMenus.muteRequest(feedId: feedID, mute: mute), reader: true, in: context) { outcome in
                if case let .refused(message, _) = outcome { tell(title, message) }
            }
        case .rename:
            guard let feedID else { return }
            let current = feed(feedID, in: context)?["feed_title"] as? String ?? ""
            askForTitle(NBLocalization.text("Rename for the team"), message: nil, text: current,
                        placeholder: NBLocalization.text("Site name"), button: NBLocalization.text("Rename")) { title, again in
                send(TeamMenus.renameSiteRequest(feedId: feedID, title: title), reader: true, in: context) { outcome in
                    if case let .refused(message, _) = outcome { again(message) }
                }
            }
        case .changeFolders:
            guard let feedID else { return }
            chooseOwnFolder(feedID: feedID, folder: folder, in: context)
        case .delete:
            guard let feedID else { return }
            let siteTitle = feed(feedID, in: context)?["feed_title"] as? String ?? ""
            confirm(String(format: NBLocalization.text("Delete %@?"), siteTitle),
                    message: NBLocalization.text("This removes the subscription from your feeds."),
                    button: NBLocalization.text("Delete")) {
                let request = TeamMenuRequest(path: "/reader/delete_feed",
                                              parameters: ["feed_id": feedID, "in_folder": app.extractFolderName(folder) ?? ""])
                send(request, reader: true, in: context) { outcome in
                    if case let .refused(message, _) = outcome { tell(siteTitle, message) }
                }
            }
        case .teamAddSite:
            guard let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            openAddSite(into: entry)
        case .teamAddFolder:
            guard let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            askForTitle(NBLocalization.text("Create a new subfolder"),
                        message: String(format: NBLocalization.text("The new folder goes inside %@, for the team."), entry.title),
                        text: "", placeholder: NBLocalization.text("Folder name"),
                        button: NBLocalization.text("Create folder")) { title, again in
                sendChange(.create(parent: entry, title: title), in: context) { outcome in
                    switch outcome {
                    case let .done(folderId):
                        // TeamMenuActions.swift: the feed list shows a folder once it holds a site, so the new
                        // folder opens in Add Site, as the web's add site popover picks a folder it just made.
                        openAddSite(into: TeamFolderEntry(id: folderId, path: entry.path + [title]))
                    case let .refused(message, _):
                        again(message)
                    }
                }
            }
        case .folderSettings:
            openViewSettings(folder: folder, in: context)
        case .teamSettings, .managed:
            showTeamFolderSettings(place.folder.flatMap(TeamFeedList.shared.current) ?? place.folder)
        case .teamMove:
            guard let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            chooseTeamFolder(moving: entry, in: context)
        case .teamRename:
            guard let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            askForTitle(NBLocalization.text("Rename this folder"), message: nil, text: entry.title,
                        placeholder: NBLocalization.text("Folder name"), button: NBLocalization.text("Rename")) { title, again in
                guard let entry = TeamFeedList.shared.current(entry) else { return }
                sendChange(.rename(entry, title: title), in: context) { outcome in
                    if case let .refused(message, _) = outcome { again(message) }
                }
            }
        case .teamDelete:
            guard let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            let question = TeamMenus.deleteQuestion(entry)
            confirm(question.title, message: question.message, button: NBLocalization.text("Delete")) {
                guard let entry = TeamFeedList.shared.current(entry) else { return }
                sendChange(.delete(entry), in: context) { outcome in
                    if case let .refused(message, _) = outcome { tell(question.title, message) }
                }
            }
        case .teamChangeFolders:
            guard let feedID, let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            chooseTeamFolder(forSite: feedID, from: entry, in: context)
        case .teamRemove:
            guard let feedID, let entry = place.folder.flatMap(TeamFeedList.shared.current) else { return }
            let siteTitle = feed(feedID, in: context)?["feed_title"] as? String ?? ""
            let question = TeamMenus.removeQuestion(siteTitle: siteTitle, folder: entry)
            confirm(question.title, message: question.message, button: NBLocalization.text("Remove")) {
                guard let entry = TeamFeedList.shared.current(entry) else { return }
                sendChange(.removeSite(feedId: feedID, from: entry), in: context) { outcome in
                    if case let .refused(message, _) = outcome { tell(question.title, message) }
                }
            }
        case .moveToTeam:
            TeamMoveToTeamSheet.present(feedID: feedID, folder: folder, in: context)
        case .separator, .teamNote, .exception, .siteSettings:
            break
        }
    }

    // MARK: - Requests

    /// Sends a change to the team's folders. The feed list is read again once it is made, and also after a refusal
    /// that says the folder or site is no longer there for this person, so the list catches up with the change made
    /// elsewhere. done hears the outcome; an answer that comes after the account changed is dropped.
    static func sendChange(_ change: TeamFolderChange, in context: TeamMenuContext, done: ((TeamMenuOutcome) -> Void)? = nil) {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        send(TeamMenus.request(change, teamId: teamId), reader: false, in: context, done: done)
    }

    static func send(_ request: TeamMenuRequest, reader: Bool, in context: TeamMenuContext,
                     done: ((TeamMenuOutcome) -> Void)? = nil) {
        let app = context.app
        guard let host = app.url else { return }
        let account = app.activeUsername
        app.post("\(host)\(request.path)", parameters: request.parameters, success: { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                let outcome = reader ? readerOutcome(response) : TeamMenus.outcome(response)
                switch outcome {
                case .done:
                    app.reloadFeedsView(false)
                case let .refused(_, notThere):
                    if notThere { app.reloadFeedsView(false) }
                }
                done?(outcome)
            }
        }, failure: { _, _ in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done?(.refused(message: TeamMenus.failedMessage, notThere: false))
            }
        })
    }

    /// The reader's own endpoints answer a refusal with a negative code and say nothing more on success.
    static func readerOutcome(_ response: Any?) -> TeamMenuOutcome {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]), code < 0 else {
            return .done(folderId: nil)
        }
        return TeamMenus.outcome(answer)
    }

    // MARK: - Questions

    private static func present(_ controller: UIViewController) {
        TeamMarkRead.topPresenter()?.present(controller, animated: true)
    }

    /// A refusal, in the server's own words, under the title of what was asked.
    static func tell(_ title: String, _ message: String) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("OK"), style: .default))
        present(alert)
    }

    static func confirm(_ title: String, message: String, button: String, confirmed: @escaping () -> Void) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: button, style: .destructive) { _ in confirmed() })
        present(alert)
    }

    /// Asks for a title. A refusal asks again with the server's words and what was typed, so the person can change it.
    static func askForTitle(_ title: String, message: String?, text: String, placeholder: String, button: String,
                            entered: @escaping (_ title: String, _ again: @escaping (String) -> Void) -> Void) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addTextField { field in
            field.text = text
            field.placeholder = placeholder
            field.autocapitalizationType = .words
            field.clearButtonMode = .whileEditing
        }
        alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: button, style: .default) { [weak alert] _ in
            let typed = alert?.textFields?.first?.text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            guard !typed.isEmpty else { return }
            entered(typed) { refusal in
                askForTitle(title, message: refusal, text: typed, placeholder: placeholder, button: button, entered: entered)
            }
        })
        present(alert)
    }

    // MARK: - Screens

    /// Add a site to a team folder: the app's own Add Site sheet with the team folder picked, which adds through the
    /// team's endpoint while that folder stays picked (AddSiteViewModel.swift).
    static func openAddSite(into entry: TeamFolderEntry) {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        let controller = AddSiteSheetViewController()
        controller.initialTeamDestination = TeamAddDestination(teamId: teamId, folder: entry)
        let navigation = UINavigationController(rootViewController: controller)
        navigation.modalPresentationStyle = .pageSheet
        navigation.isNavigationBarHidden = true
        controller.setSheetController(navigation.sheetPresentationController)
        present(navigation)
    }

    /// Folder settings: a folder's view settings are kept in its story list's options, so the folder opens there.
    static func openViewSettings(folder: String, in context: TeamMenuContext) {
        let app = context.app
        guard let feeds = context.feeds, let folders = app.dictFoldersArray as? [String], let section = folders.firstIndex(of: folder) else { return }
        feeds.didSelectSectionHeader(withTag: section)
        openOptions(whenShowing: folder, app: app, tries: 12)
    }

    private static func openOptions(whenShowing folder: String, app: NewsBlurAppDelegate, tries: Int) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
            guard let detail = app.feedDetailViewController, tries > 0 else { return }
            let showing = detail.view.window != nil && app.storiesCollection?.activeFolder == folder
            guard showing, detail.presentedViewController == nil else {
                openOptions(whenShowing: folder, app: app, tries: tries - 1)
                return
            }
            detail.doOpenOptionsMenu(nil)
        }
    }

    /// Team folder settings and Managed by your team: the team dialog's Folders tab, for this folder
    /// (TeamDialogView.swift).
    static func showTeamFolderSettings(_ entry: TeamFolderEntry?) {
        TeamDialogPresenter.present(tab: .folders, folderId: entry?.id ?? TeamFeedList.shared.root?.id)
    }

    /// Move to folder: the team's folders, but never the folder itself or one inside it.
    static func chooseTeamFolder(moving entry: TeamFolderEntry, in context: TeamMenuContext) {
        let parentPath = Array(entry.path.dropLast())
        let model = TeamFolderPickerModel(title: NBLocalization.text("Move to folder"), subtitle: entry.title) {
            guard let current = TeamFeedList.shared.current(entry) else { return nil }
            return TeamMenus.folderMoveDestinations(TeamFeedList.shared.allEntries, moving: current).map { destination in
                TeamFolderPickerRow(id: "team:\(destination.entry.id ?? 0)", title: destination.title, depth: destination.depth,
                                    symbol: destination.entry.isRoot ? "person.3.fill" : "folder",
                                    current: destination.entry.path == parentPath, team: destination.entry, own: nil)
            }
        }
        model.chosen = { [weak model] row in
            guard let model, let parent = row.team, let current = TeamFeedList.shared.current(entry) else { return }
            if row.current { return model.close() }
            model.sending = true
            sendChange(.move(current, to: parent), in: context) { outcome in
                model.finished(outcome)
            }
        }
        presentPicker(model)
    }

    /// Change folders for a team site: one team folder, from the team's tree only.
    static func chooseTeamFolder(forSite feedID: String, from entry: TeamFolderEntry, in context: TeamMenuContext) {
        let siteTitle = feed(feedID, in: context)?["feed_title"] as? String ?? ""
        let model = TeamFolderPickerModel(title: NBLocalization.text("Change folders"), subtitle: siteTitle) {
            guard TeamFeedList.shared.current(entry) != nil else { return nil }
            return TeamMenus.destinations(TeamFeedList.shared.allEntries).map { destination in
                TeamFolderPickerRow(id: "team:\(destination.entry.id.map(String.init) ?? "root")", title: destination.title,
                                    depth: destination.depth, symbol: destination.entry.isRoot ? "person.3.fill" : "folder",
                                    current: destination.entry.path == entry.path, team: destination.entry, own: nil)
            }
        }
        model.chosen = { [weak model] row in
            guard let model, let to = row.team, let from = TeamFeedList.shared.current(entry) else { return }
            if row.current { return model.close() }
            model.sending = true
            sendChange(.moveSite(feedId: feedID, from: from, to: to), in: context) { outcome in
                model.finished(outcome)
            }
        }
        presentPicker(model)
    }

    /// Change folders for a private placement of a team site: the person's own folders, as for any site of theirs.
    static func chooseOwnFolder(feedID: String, folder: String, in context: TeamMenuContext) {
        let app = context.app
        let siteTitle = feed(feedID, in: context)?["feed_title"] as? String ?? ""
        let atTopLevel = TeamMenus.ownFolderPath(folder).isEmpty
        let model = TeamFolderPickerModel(title: NBLocalization.text("Change folders"), subtitle: siteTitle) {
            let team = TeamFeedList.shared
            let own = (app.dictFoldersArray as? [String] ?? []).filter { RowActionMenus.isUserFolder($0) && !team.isTeamFolder($0) }
            let top = TeamFolderPickerRow(id: "own:", title: NBLocalization.text("Top Level"), depth: 0, symbol: "tray",
                                          current: atTopLevel, team: nil, own: "")
            return [top] + own.map { name in
                let depth = name.components(separatedBy: TeamFeedList.nativeSeparator).count - 1
                return TeamFolderPickerRow(id: "own:\(name)", title: app.extractFolderName(name) ?? name, depth: depth,
                                           symbol: "folder", current: name == folder, team: nil, own: name)
            }
        }
        model.chosen = { [weak model] row in
            guard let model, let own = row.own else { return }
            if row.current { return model.close() }
            model.sending = true
            let request = TeamMenus.ownChangeFoldersRequest(feedId: feedID, fromFolder: folder, toFolder: own)
            send(request, reader: true, in: context) { outcome in
                model.finished(outcome)
            }
        }
        presentPicker(model)
    }

    private static func presentPicker(_ model: TeamFolderPickerModel) {
        guard model.reload() else { return }
        let controller = TeamSheetHost(rootView: TeamFolderPickerView(model: model))
        model.dismiss = { [weak controller] in controller?.dismiss(animated: true) }
        controller.modalPresentationStyle = .formSheet
        controller.sheetPresentationController?.detents = [.medium(), .large()]
        controller.sheetPresentationController?.prefersGrabberVisible = true
        present(controller)
    }
}

// MARK: - Sheets

/// TeamMenuActions.swift: the look the team's sheets take in each of the app's four themes.
enum TeamSheetLook {
    static var background: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFAF5ED, mediumRGB: 0x333333, darkRGB: 0x111111))
    }
    static var rowBackground: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xF4F4F4, sepiaRGB: 0xF3E2CB, mediumRGB: 0x3D3D3D, darkRGB: 0x222222))
    }
    static var text: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x202020, sepiaRGB: 0x3C2E22, mediumRGB: 0xEEEEEE, darkRGB: 0xE6E6E6))
    }
    static var detail: Color { Color(TeamBannerView.detailColor) }
    static var accent: Color { Color(TeamFeedListLook.accentText) }
    /// Text on an accent fill: white on the light themes' blue, near black on the dark themes' light blue.
    static var onAccent: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFFFFFF, mediumRGB: 0x1C1C1C, darkRGB: 0x111111))
    }
    static var refusal: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80))
    }
    static var separator: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xE9E8E4, sepiaRGB: 0xD4C8B8, mediumRGB: 0x4A4A4A, darkRGB: 0x2E2E2E))
    }

    static func font(_ name: String, _ size: CGFloat, _ style: Font.TextStyle) -> Font {
        .custom(name, size: size, relativeTo: style)
    }
}

/// A sheet hosting one of the team's SwiftUI views, in the app's theme: dark system controls on the Gray and Dark
/// themes, light ones on Light and Warm.
final class TeamSheetHost<Content: View>: UIHostingController<Content> {
    override init(rootView: Content) {
        super.init(rootView: rootView)
        overrideUserInterfaceStyle = ThemeManager.shared.isDarkTheme ? .dark : .light
        view.backgroundColor = UIColor(TeamSheetLook.background)
    }

    @MainActor required dynamic init?(coder: NSCoder) {
        fatalError("TeamSheetHost is made in code")
    }
}

/// One folder a picker offers.
struct TeamFolderPickerRow: Identifiable, Equatable {
    let id: String
    let title: String
    let depth: Int
    let symbol: String
    /// Where the folder or site is now, which choosing changes nothing.
    let current: Bool
    let team: TeamFolderEntry?
    /// The native name of one of the person's own folders, "" for their top level.
    let own: String?
}

/// A picker of folders for Move to folder and Change folders. Its rows are read again whenever the feed list's team
/// keys change, and it closes quietly once what it moves is no longer there.
@MainActor final class TeamFolderPickerModel: ObservableObject {
    let title: String
    let subtitle: String
    @Published private(set) var rows: [TeamFolderPickerRow] = []
    @Published var sending = false
    @Published private(set) var refusal: String?
    var chosen: ((TeamFolderPickerRow) -> Void)?
    var dismiss: (() -> Void)?
    private let makeRows: () -> [TeamFolderPickerRow]?
    private var observer: NSObjectProtocol?

    init(title: String, subtitle: String, rows: @escaping () -> [TeamFolderPickerRow]?) {
        self.title = title
        self.subtitle = subtitle
        self.makeRows = rows
        observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil,
                                                          queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, !self.reload() else { return }
                self.close()
            }
        }
    }

    deinit {
        if let observer { NotificationCenter.default.removeObserver(observer) }
    }

    /// Reads the rows again. false when what the picker moves is gone.
    @discardableResult func reload() -> Bool {
        guard let rows = makeRows() else { return false }
        self.rows = rows
        return true
    }

    func choose(_ row: TeamFolderPickerRow) {
        guard !sending else { return }
        refusal = nil
        chosen?(row)
    }

    func finished(_ outcome: TeamMenuOutcome) {
        sending = false
        switch outcome {
        case .done:
            close()
        case let .refused(message, _):
            refusal = message
        }
    }

    func close() {
        dismiss?()
        dismiss = nil
    }
}

struct TeamFolderPickerView: View {
    @ObservedObject var model: TeamFolderPickerModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: model.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 18, .headline))
                        .foregroundColor(TeamSheetLook.text)
                    Text(verbatim: model.subtitle)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .subheadline))
                        .foregroundColor(TeamSheetLook.detail)
                        .lineLimit(2)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isHeader)
                Spacer()
                if model.sending { ProgressView() }
                Button(NBLocalization.text("Cancel")) { model.close() }
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.accent)
            }
            .padding(.horizontal, 20)
            .padding(.top, 20)
            .padding(.bottom, 12)
            if let refusal = model.refusal {
                Text(verbatim: refusal)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.refusal)
                    .padding(.horizontal, 20)
                    .padding(.bottom, 10)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.updatesFrequently)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    ForEach(model.rows) { row in
                        Button { model.choose(row) } label: {
                            HStack(spacing: 10) {
                                Image(systemName: row.symbol)
                                    .foregroundColor(row.team?.isRoot == true ? TeamSheetLook.accent : TeamSheetLook.detail)
                                    .frame(width: 22)
                                    .accessibilityHidden(true)
                                Text(verbatim: row.title)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 16, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                    .lineLimit(2)
                                Spacer(minLength: 8)
                                if row.current {
                                    Image(systemName: "checkmark")
                                        .foregroundColor(TeamSheetLook.accent)
                                        .accessibilityHidden(true)
                                }
                            }
                            .padding(.leading, 20 + CGFloat(min(row.depth, 6)) * 18)
                            .padding(.trailing, 20)
                            .padding(.vertical, 12)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(model.sending)
                        .accessibilityAddTraits(row.current ? .isSelected : [])
                        Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5).padding(.leading, 20)
                    }
                }
            }
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
    }
}
