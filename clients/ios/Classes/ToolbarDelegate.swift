//
//  ToolbarDelegate.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-01-05.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import UIKit

#if targetEnvironment(macCatalyst)
class ToolbarDelegate: NSObject {
    private var expandedForReader = false
    var fullScreenToolbarItem: NSToolbarItem?
    var listenToolbarItem: NSToolbarItem?
    private var listenObserver: NSObjectProtocol?

    deinit {
        if let listenObserver {
            NotificationCenter.default.removeObserver(listenObserver)
        }
    }
}

extension NSToolbarItem.Identifier {
    static let backToStoryTitles = NSToolbarItem.Identifier("com.newsblur.backToStoryTitles")
    static let reloadFeeds = NSToolbarItem.Identifier("com.newsblur.reloadFeeds")
    static let toggleFullScreen = NSToolbarItem.Identifier("com.newsblur.toggleFullScreen")
    static let feedDetailUnread = NSToolbarItem.Identifier("com.newsblur.feedDetailUnread")
    static let feedDetailSettings = NSToolbarItem.Identifier("com.newsblur.feedDetailSettings")
    static let feedDetailStyle = NSToolbarItem.Identifier("com.newsblur.feedDetailStyle")
    static let storyPagesStyle = NSToolbarItem.Identifier("com.newsblur.storyPagesStyle")
    static let storyPagesSettings = NSToolbarItem.Identifier("com.newsblur.storyPagesSettings")
    static let storyPagesBrowser = NSToolbarItem.Identifier("com.newsblur.storyPagesBrowser")
    static let listenPlayPause = NSToolbarItem.Identifier("com.newsblur.listenPlayPause")
}

extension ToolbarDelegate: NSToolbarDelegate {
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        let identifiers: [NSToolbarItem.Identifier] = [
            .toggleSidebar,
            .toggleFullScreen,
            .space,
            .reloadFeeds,
            .space,
            .feedDetailUnread,
            .feedDetailSettings,
            .feedDetailStyle,
            .flexibleSpace,
            .listenPlayPause,
            .storyPagesStyle,
            .storyPagesSettings,
            .storyPagesBrowser
        ]
        return identifiers
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        return toolbarDefaultItemIdentifiers(toolbar) + [.backToStoryTitles]
    }

    func toolbar(_ toolbar: NSToolbar,
                 itemForItemIdentifier itemIdentifier: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        switch itemIdentifier {
            case .backToStoryTitles:
                return makeToolbarItem(itemIdentifier,
                                       image: UIImage(systemName: "chevron.backward"),
                                       label: NBLocalization.text("Back to story titles"),
                                       action: #selector(BaseViewController.showStoryTitlesSidebar(_:)))

            case .toggleFullScreen:
                let item = makeToolbarItem(itemIdentifier,
                                           image: UIImage(systemName: "arrow.up.left.and.arrow.down.right"),
                                           label: NBLocalization.text("Full Screen"),
                                           action: #selector(BaseViewController.toggleTemporaryFullScreen(_:)))
                fullScreenToolbarItem = item
                return item

            case .reloadFeeds:
                return makeToolbarItem(itemIdentifier,
                                       image: UIImage(systemName: "arrow.clockwise"),
                                       label: NBLocalization.text("Reload Sites"),
                                       action: #selector(BaseViewController.reloadFeeds(_:)))

            case .feedDetailUnread:
                return makeToolbarItem(itemIdentifier,
                                       image: Utilities.imageNamed("mark-read", sized: 24),
                                       label: NBLocalization.text("Mark as Read"),
                                       action: #selector(BaseViewController.openMarkReadMenu(_:)))

            case .feedDetailSettings:
                return makeToolbarItem(itemIdentifier,
                                       image: Utilities.imageNamed("settings", sized: 24),
                                       label: NBLocalization.text("Site Settings"),
                                       action: #selector(BaseViewController.openSettingsMenu(_:)))

            // ToolbarDelegate.swift: the Mac window toolbar holds Style (ReaderAppearanceView.swift) for
            // story titles and the open story; the feed list's Style button sits in the feeds top header
            // (FeedsObjCViewController.m) so two identical icons never appear side by side in the toolbar.
            case .feedDetailStyle:
                return makeToolbarItem(itemIdentifier,
                                       image: UIImage(systemName: "slider.horizontal.3"),
                                       label: NBLocalization.text("Story Titles Style"),
                                       action: #selector(BaseViewController.showStoryTitlesStyle(_:)))

            case .storyPagesStyle:
                return makeToolbarItem(itemIdentifier,
                                       image: UIImage(systemName: "slider.horizontal.3"),
                                       label: NBLocalization.text("Story Style"),
                                       action: #selector(BaseViewController.showStoryStyle(_:)))

            case .storyPagesSettings:
                return makeToolbarItem(itemIdentifier,
                                       image: Utilities.imageNamed("settings", sized: 24),
                                       label: NBLocalization.text("Story Settings"),
                                       action: #selector(StoryPagesViewController.toggleFontSize(_:)))

            case .listenPlayPause:
                // ToolbarDelegate.swift plays and pauses Listen (Listen/ListenPlayer.swift); media keys work too.
                let item = makeToolbarItem(itemIdentifier,
                                           image: UIImage(systemName: "headphones"),
                                           label: NBLocalization.text("Listen"),
                                           action: #selector(BaseViewController.toggleListenPlayback(_:)))
                listenToolbarItem = item
                if listenObserver == nil {
                    listenObserver = NotificationCenter.default.addObserver(forName: ListenPlayer.stateDidChange,
                                                                            object: nil, queue: .main) { [weak self] _ in
                        MainActor.assumeIsolated {
                            self?.updateListenItem()
                        }
                    }
                }
                updateListenItem()
                return item

            case .storyPagesBrowser:
                return makeToolbarItem(itemIdentifier,
                                       image: Utilities.imageNamed("original_button.png", sized: 24),
                                       label: NBLocalization.text("Show Original Story"),
                                       action: #selector(StoryPagesViewController.showOriginalSubview(_:)))

            default:
                return nil
        }
    }

    @MainActor func makeToolbarItem(_ identifier: NSToolbarItem.Identifier,
                         image: UIImage?,
                         label: String,
                         action: Selector,
                         target: AnyObject? = nil) -> NSToolbarItem {
        let item = NSToolbarItem(itemIdentifier: identifier)

        item.image = image
        item.label = label
        item.action = action
        item.target = target

        return item
    }

    @MainActor func updateListenItem() {
        // ToolbarDelegate.swift: the item also plays and pauses a podcast (Listen/ListenMediaPlayer.swift).
        let player = ListenPlayer.shared
        let media = ListenMediaPlayer.shared
        if media.isActive {
            listenToolbarItem?.image = UIImage(systemName: media.wantsToPlay ? "pause.fill" : "play.fill")
            listenToolbarItem?.label = media.wantsToPlay ? NBLocalization.text("Pause") : NBLocalization.text("Play")
        } else if player.wantsToPlay {
            listenToolbarItem?.image = UIImage(systemName: "pause.fill")
            listenToolbarItem?.label = NBLocalization.text("Pause Listening")
        } else if player.isActive {
            listenToolbarItem?.image = UIImage(systemName: "play.fill")
            listenToolbarItem?.label = NBLocalization.text("Resume Listening")
        } else {
            listenToolbarItem?.image = UIImage(systemName: "headphones")
            listenToolbarItem?.label = NBLocalization.text("Listen")
        }
    }

    @MainActor func updateReaderToolbar(_ titlebar: UITitlebar, narrow: Bool, showsBack: Bool) {
        guard let toolbar = titlebar.toolbar else { return }
        let index = toolbar.items.firstIndex { $0.itemIdentifier == .backToStoryTitles }
        if showsBack && index == nil {
            toolbar.insertItem(withItemIdentifier: .backToStoryTitles, at: min(1, toolbar.items.count))
        } else if !showsBack, let index {
            toolbar.removeItem(at: index)
        }

        // SceneDelegate.swift uses a unified toolbar. A narrow sidebar can push every button into overflow,
        // particularly in right-to-left layouts. Give navigation a separate row only while it needs one.
        if narrow && titlebar.toolbarStyle == .unified &&
            (NBLocalization.isRightToLeft || toolbar.visibleItems?.isEmpty == true) {
            expandedForReader = true
            titlebar.toolbarStyle = .expanded
        } else if !narrow && expandedForReader {
            expandedForReader = false
            titlebar.toolbarStyle = .unified
        }
    }

    @MainActor func updateFullScreenIcon(isFullScreen: Bool) {
        let iconName = isFullScreen
            ? "arrow.down.right.and.arrow.up.left"
            : "arrow.up.left.and.arrow.down.right"
        fullScreenToolbarItem?.image = UIImage(systemName: iconName)
        fullScreenToolbarItem?.label = isFullScreen ? NBLocalization.text("Exit Full Screen") : NBLocalization.text("Full Screen")
    }
}
#endif
