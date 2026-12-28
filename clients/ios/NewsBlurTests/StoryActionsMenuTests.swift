//
//  StoryActionsMenuTests.swift
//  NewsBlurTests
//
//  Verifies bottom-of-story actions defaults (Off on iPhone Duo, On on non-Duo),
//  Style -> Story -> Actions row gating, StoryActionsToolbarButton Listen playback
//  icon transitions, StoryActionsMenuModel filtering/states, and popover sizing.
//

import SwiftUI
import UIKit
import XCTest
@testable import NewsBlur

final class Test_StoryActionsMenu: XCTestCase {
    private var isolatedDefaults: UserDefaults!
    private var suiteName: String!
    private var originalBottomActionsValue: Any?
    private var originalThemeStyle: Any?
    private var originalThemeLight: Any?
    private var originalThemeDark: Any?

    override func setUp() {
        super.setUp()
        suiteName = "Test_StoryActionsMenu.\(UUID().uuidString)"
        isolatedDefaults = UserDefaults(suiteName: suiteName)
        isolatedDefaults.removePersistentDomain(forName: suiteName)
        originalBottomActionsValue = UserDefaults.standard.object(forKey: StoryActions.bottomActionsPreferenceKey)
        originalThemeStyle = UserDefaults.standard.object(forKey: "theme_style")
        originalThemeLight = UserDefaults.standard.object(forKey: "theme_light")
        originalThemeDark = UserDefaults.standard.object(forKey: "theme_dark")
    }

    override func tearDown() {
        isolatedDefaults.removePersistentDomain(forName: suiteName)
        if let originalBottomActionsValue {
            UserDefaults.standard.set(originalBottomActionsValue, forKey: StoryActions.bottomActionsPreferenceKey)
        } else {
            UserDefaults.standard.removeObject(forKey: StoryActions.bottomActionsPreferenceKey)
        }
        if let originalThemeStyle {
            UserDefaults.standard.set(originalThemeStyle, forKey: "theme_style")
        } else {
            UserDefaults.standard.removeObject(forKey: "theme_style")
        }
        if let originalThemeLight {
            UserDefaults.standard.set(originalThemeLight, forKey: "theme_light")
        } else {
            UserDefaults.standard.removeObject(forKey: "theme_light")
        }
        if let originalThemeDark {
            UserDefaults.standard.set(originalThemeDark, forKey: "theme_dark")
        } else {
            UserDefaults.standard.removeObject(forKey: "theme_dark")
        }
        ThemeManager.shared?.updateTheme()
        super.tearDown()
    }

    // MARK: - Bottom-of-Story Actions Defaults & Overrides

    func test_bottomActionsDefaultOffOnDuoAndOnElsewhere() {
        XCTAssertFalse(
            StoryActions.showsBottomActions(isDuo: true, defaults: isolatedDefaults),
            "Bottom-of-story actions must default to Off on iPhone Duo so a solo bar does not spill onto page 2."
        )
        XCTAssertTrue(
            StoryActions.showsBottomActions(isDuo: false, defaults: isolatedDefaults),
            "Bottom-of-story actions must remain On by default on non-Duo devices."
        )
    }

    func test_bottomActionsExplicitPreferenceOverridesDeviceDefault() {
        StoryActions.setShowsBottomActions(true, defaults: isolatedDefaults)
        XCTAssertTrue(StoryActions.showsBottomActions(isDuo: true, defaults: isolatedDefaults))
        XCTAssertTrue(StoryActions.showsBottomActions(isDuo: false, defaults: isolatedDefaults))

        StoryActions.setShowsBottomActions(false, defaults: isolatedDefaults)
        XCTAssertFalse(StoryActions.showsBottomActions(isDuo: true, defaults: isolatedDefaults))
        XCTAssertFalse(StoryActions.showsBottomActions(isDuo: false, defaults: isolatedDefaults))
    }

    func test_storyDetailGetSideOptionsOmitsBottomBarInDuoPagedModeByDefault() {
        UserDefaults.standard.removeObject(forKey: StoryActions.bottomActionsPreferenceKey)

        let controller = StoryDetailViewController()
        controller.appDelegate = NewsBlurAppDelegate.shared()
        controller.activeStory = NSMutableDictionary(dictionary: [
            "story_hash": "123:abc",
            "story_title": "Short article",
            "story_permalink": "https://example.com/short",
            "starred": false,
            "shared": false,
        ])

        controller.duoPagedMode = true
        let defaultDuoHTML = controller.perform(Selector(("getSideOptions")))?.takeUnretainedValue() as? String
        XCTAssertEqual(
            defaultDuoHTML,
            "",
            "Duo 2-up stories must omit #NB-sideoptions-container markup when bottom actions default to Off."
        )

        StoryActions.setShowsBottomActions(true)
        let optedInHTML = controller.perform(Selector(("getSideOptions")))?.takeUnretainedValue() as? String ?? ""
        XCTAssertTrue(
            optedInHTML.contains("NB-sideoptions"),
            "Opting into bottom actions must restore #NB-sideoptions markup even in Duo 2-up mode."
        )

        StoryActions.setShowsBottomActions(false)
        controller.duoPagedMode = false
        let optedOutNonDuoHTML = controller.perform(Selector(("getSideOptions")))?.takeUnretainedValue() as? String
        XCTAssertEqual(
            optedOutNonDuoHTML,
            "",
            "Explicitly turning off bottom actions must also hide them on non-Duo stories."
        )
    }

    // MARK: - Style -> Story -> Actions Group Gating

    func test_styleActionsGroupHidesBottomBarStyleRowsWhenBottomActionsOff() {
        StoryActions.setShowsBottomActions(false)
        let offGroups = ReaderAppearance.groups(for: .detail)
        let offKeys = offGroups.last?.settings.map(\.key) ?? []

        XCTAssertEqual(offKeys.first, ReaderAppearance.bottomActionsKey)
        XCTAssertFalse(offKeys.contains("sd_actions"))
        XCTAssertFalse(offKeys.contains("sd_actionrest"))
        XCTAssertFalse(offKeys.contains("sd_labels"))
        XCTAssertTrue(offKeys.contains("story_buttons"), "Buttons toggles must stay available for the header menu.")
        XCTAssertTrue(offKeys.contains("story_sharing"), "Sharing toggles must stay available for the header menu.")

        StoryActions.setShowsBottomActions(true)
        let onGroups = ReaderAppearance.groups(for: .detail)
        let onKeys = onGroups.last?.settings.map(\.key) ?? []

        XCTAssertEqual(onKeys.first, ReaderAppearance.bottomActionsKey)
        XCTAssertEqual(onGroups.last?.scrollAnchorKey, ReaderAppearance.bottomActionsKey,
                       "Style Actions group must keep a stable scroll anchor key when bottom actions are On.")
        XCTAssertEqual(offGroups.last?.scrollAnchorKey, ReaderAppearance.bottomActionsKey,
                       "Style Actions group must keep a stable scroll anchor key when bottom actions are Off.")
        XCTAssertTrue(onKeys.contains("sd_actions"))
        XCTAssertTrue(onKeys.contains("sd_actionrest"))
        XCTAssertTrue(onKeys.contains("sd_labels"))
        XCTAssertTrue(onKeys.contains("story_buttons"))
        XCTAssertTrue(onKeys.contains("story_sharing"))
    }

    // MARK: - Header Button & Listen Playback Indicator

    func test_storyActionsToolbarButtonSwapsIconForActiveListenAndStaysVisibleWhenListenHidden() {
        let idle = StoryActionsToolbarButton.state(
            forStoryHash: "1:story-a",
            loadedStoryHash: nil,
            wantsToPlay: false
        )
        XCTAssertEqual(idle.symbol, "square.grid.2x2")
        XCTAssertFalse(idle.isListeningActive)

        let otherStoryPlaying = StoryActionsToolbarButton.state(
            forStoryHash: "1:story-a",
            loadedStoryHash: "1:story-b",
            wantsToPlay: true
        )
        XCTAssertEqual(otherStoryPlaying.symbol, "square.grid.2x2")
        XCTAssertFalse(otherStoryPlaying.isListeningActive)

        let playing = StoryActionsToolbarButton.state(
            forStoryHash: "1:story-a",
            loadedStoryHash: "1:story-a",
            wantsToPlay: true
        )
        XCTAssertEqual(playing.symbol, "waveform")
        XCTAssertTrue(playing.isListeningActive)

        let paused = StoryActionsToolbarButton.state(
            forStoryHash: "1:story-a",
            loadedStoryHash: "1:story-a",
            wantsToPlay: false
        )
        XCTAssertEqual(paused.symbol, "pause.circle")
        XCTAssertTrue(paused.isListeningActive)

        // Even when show_sideoption_listen is off, the Story Actions toolbar item remains visible.
        let originalListenPref = UserDefaults.standard.object(forKey: "show_sideoption_listen")
        defer {
            if let originalListenPref {
                UserDefaults.standard.set(originalListenPref, forKey: "show_sideoption_listen")
            } else {
                UserDefaults.standard.removeObject(forKey: "show_sideoption_listen")
            }
        }
        UserDefaults.standard.set(false, forKey: "show_sideoption_listen")

        let coordinator = StoryActionsToolbarButton { ["story_hash": "1:story-a"] }
        let barItem = coordinator.makeBarItem(target: nil, action: #selector(UIResponder.resignFirstResponder), identifier: "reader-story-actions")
        let button = UIButton(type: .system)
        coordinator.attach(button: button)

        XCTAssertFalse(barItem.isHidden)
        XCTAssertFalse(button.isHidden)
    }

    // MARK: - Story Actions Menu Model

    func test_menuModelRespectsEnabledPreferencesAndReflectsLiveStoryStates() {
        let enabledKeys: Set<String> = [
            "show_sideoption_listen",
            "show_sideoption_save",
            "show_sideoption_share",
            "show_sideoption_train",
            "show_ask_ai",
            "story_share_copyurl",
            "story_share_twitter",
        ]

        let model = StoryActionsMenuModel.build(
            isSaved: true,
            isShared: true,
            canMarkRead: true,
            isUnread: false,
            listenState: .playing,
            offersQueue: true,
            isQueued: true,
            isArchiveTier: false,
            previewSeconds: 30,
            isActionEnabled: { enabledKeys.contains($0) }
        )

        XCTAssertEqual(model.listenRow?.state, .playing)
        XCTAssertEqual(model.listenRow?.title, NBLocalization.text("Pause Listening"))
        XCTAssertEqual(model.listenRow?.badgeText, NBLocalization.text("Playing"))
        XCTAssertEqual(model.listenRow?.showsQueueButton, true)
        XCTAssertEqual(model.listenRow?.isQueued, true)

        XCTAssertEqual(model.coreActions.map(\.kind), [.save, .share, .train, .askAI, .markRead])
        XCTAssertEqual(model.coreActions.first?.title, NBLocalization.text("Saved"))
        XCTAssertEqual(model.coreActions.first?.isActive, true)
        XCTAssertEqual(model.coreActions[1].title, NBLocalization.text("Shared"))
        XCTAssertEqual(model.coreActions[1].isActive, true)
        XCTAssertEqual(model.coreActions.last?.title, NBLocalization.text("Mark Unread"))

        // Send to… always appears first, followed by enabled sharing services in web order.
        XCTAssertEqual(model.shareItems.map(\.serviceKey), [nil, "copyurl", "twitter"])
    }

    func test_menuModelHidesListenRowWhenListenDisabledAndShowsPreviewBadgeForNonArchive() {
        let withoutListen = StoryActionsMenuModel.build(
            isSaved: false,
            isShared: false,
            canMarkRead: false,
            isUnread: false,
            listenState: .idle,
            offersQueue: false,
            isQueued: false,
            isArchiveTier: false,
            previewSeconds: 45,
            isActionEnabled: { $0 == "show_sideoption_save" }
        )
        XCTAssertNil(withoutListen.listenRow)
        XCTAssertEqual(withoutListen.coreActions.map(\.kind), [.save])
        XCTAssertEqual(withoutListen.shareItems.map(\.serviceKey), [nil])

        let withPreview = StoryActionsMenuModel.build(
            isSaved: false,
            isShared: false,
            canMarkRead: false,
            isUnread: true,
            listenState: .idle,
            offersQueue: false,
            isQueued: false,
            isArchiveTier: false,
            previewSeconds: 45,
            isActionEnabled: { $0 == "show_sideoption_listen" }
        )
        XCTAssertEqual(withPreview.listenRow?.badgeText, "45s preview")
    }

    // MARK: - StoryToolbar & Popover Sizing Across Themes

    func test_storyToolbarInvokesStoryActionsDelegateOnTap() {
        final class SpyDelegate: NSObject, StoryToolbarDelegate {
            var tappedActions = 0
            func toolbarDidTapBack() {}
            func toolbarDidTapStoryActions() { tappedActions += 1 }
            func toolbarDidTapSettings() {}
            func toolbarDidTapStyle() {}
            func toolbarDidTapBrowser() {}
        }

        let host = UIView(frame: CGRect(x: 0, y: 0, width: 393, height: 852))
        let toolbar = StoryToolbar()
        let spy = SpyDelegate()
        toolbar.delegate = spy
        toolbar.setup(in: host)

        XCTAssertEqual(toolbar.storyActionsButton.accessibilityIdentifier, "story-reader-actions")
        XCTAssertFalse(toolbar.storyActionsButton.isHidden)

        toolbar.storyActionsButton.sendActions(for: .touchUpInside)
        XCTAssertEqual(spy.tappedActions, 1)
    }

    func test_popoverMenuComputesValidPreferredSizeAcrossAllFourThemes() {
        let pages = StoryPagesViewController()
        let themes: [(style: String, light: String, dark: String)] = [
            ("light", ThemeStyleLight, ThemeStyleDark),
            ("light", ThemeStyleSepia, ThemeStyleDark),
            ("dark", ThemeStyleLight, ThemeStyleMedium),
            ("dark", ThemeStyleLight, ThemeStyleDark),
        ]

        var distinctBackgrounds: [UIColor] = []
        for entry in themes {
            UserDefaults.standard.set(entry.style, forKey: "theme_style")
            UserDefaults.standard.set(entry.light, forKey: "theme_light")
            UserDefaults.standard.set(entry.dark, forKey: "theme_dark")
            ThemeManager.shared?.updateTheme()

            let menuVC = StoryActionsMenuViewController(
                storyPagesViewController: pages,
                barButtonItem: nil,
                sourceView: nil
            )
            let size = menuVC.computePreferredPopoverSize(availableSize: CGSize(width: 393, height: 852))
            XCTAssertGreaterThanOrEqual(size.width, 260)
            XCTAssertLessThanOrEqual(size.width, 312)
            XCTAssertGreaterThan(size.height, 140)
            XCTAssertLessThanOrEqual(size.height, 742)
            distinctBackgrounds.append(menuVC.popoverBackgroundColor)
        }

        XCTAssertEqual(Set(distinctBackgrounds.map(\.description)).count, 4, "Each of the 4 NewsBlur themes must resolve a distinct popover palette.")
    }

    @MainActor
    @available(iOS 16.0, *)
    func test_customizeActionsScrollsStyleSheetDownToActionsSection() throws {
        // StoryActionsMenuTests.swift mounts the real SwiftUI ReaderAppearanceView inside a popover-sized
        // window to verify that opening Style via "Customize actions…" actually scrolls its UIScrollView
        // down to the Actions section instead of staying pinned at the top.
        let model = ReaderAppearanceModel(area: .detail)
        let host = UIHostingController(
            rootView: ReaderAppearanceView(
                model: model,
                dismiss: {},
                initialScrollAnchorKey: ReaderAppearance.bottomActionsKey
            )
        )

        let window: UIWindow
        if let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first {
            window = UIWindow(windowScene: scene)
            window.frame = CGRect(x: 0, y: 0, width: 440, height: 360)
        } else {
            window = UIWindow(frame: CGRect(x: 0, y: 0, width: 440, height: 360))
        }
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            window.rootViewController = nil
        }

        host.view.frame = window.bounds
        host.view.layoutIfNeeded()

        let deadline = Date().addingTimeInterval(2.0)
        var scrolledY: CGFloat = 0
        while Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
            if let scrollView = Self.findFirstScrollView(in: host.view) {
                scrolledY = scrollView.contentOffset.y + scrollView.adjustedContentInset.top
                if scrolledY > 40 {
                    break
                }
            }
        }

        XCTAssertGreaterThan(
            scrolledY,
            40,
            "Opening Style with scrollToAnchorKey == bottomActionsKey must scroll down to the Actions section (got offset \(scrolledY))."
        )
    }

    private static func findFirstScrollView(in view: UIView) -> UIScrollView? {
        if let scrollView = view as? UIScrollView {
            return scrollView
        }
        for subview in view.subviews {
            if let found = findFirstScrollView(in: subview) {
                return found
            }
        }
        return nil
    }
}
