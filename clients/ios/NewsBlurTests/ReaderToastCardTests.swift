//
//  ReaderToastCardTests.swift
//  NewsBlurTests
//
//  Verifies the 6F Top Band-Strip toast card, Cancel-only loading behavior,
//  stale text-fetch suppression, host subtitle formatting, and theme coverage.
//

import XCTest
@testable import NewsBlur

@MainActor
final class Test_ReaderToastCard: XCTestCase {

    private var savedThemeStyle: Any?
    private var savedThemeLight: Any?
    private var savedThemeDark: Any?

    override func setUp() {
        super.setUp()
        savedThemeStyle = UserDefaults.standard.object(forKey: "theme_style")
        savedThemeLight = UserDefaults.standard.object(forKey: "theme_light")
        savedThemeDark = UserDefaults.standard.object(forKey: "theme_dark")
    }

    override func tearDown() {
        for (key, value) in [
            ("theme_style", savedThemeStyle),
            ("theme_light", savedThemeLight),
            ("theme_dark", savedThemeDark),
        ] {
            if let value {
                UserDefaults.standard.set(value, forKey: key)
            } else {
                UserDefaults.standard.removeObject(forKey: key)
            }
        }
        ThemeManager.shared?.updateTheme()
        super.tearDown()
    }

    func test_topBandColorRespectsSiteAccentAndSemanticStyles() throws {
        let host = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
        let siteOrange = UIColor(red: 0xD9 / 255.0, green: 0x62 / 255.0, blue: 0x1F / 255.0, alpha: 1)

        UIView.performWithoutAnimation {
            let loading = ReaderToastCardView.show(
                in: host,
                title: "Fetching text...",
                subtitle: "theverge.com · Text View",
                style: .loading,
                accentColor: siteOrange,
                cancelHandler: {},
                showsDismissButton: false,
                autoDismissAfter: 0,
                bottomOffset: 64
            )
            XCTAssertEqual(loading.topBandBackgroundColor, siteOrange, "Loading toast should carry the feed's Band site color")
            XCTAssertTrue(loading.isCancelButtonVisible, "Cancelable loading toast must expose Cancel")
            XCTAssertFalse(loading.isDismissButtonVisible)

            let saved = ReaderToastCardView.show(
                in: host,
                title: "Saved",
                subtitle: nil,
                style: .saved,
                accentColor: siteOrange,
                cancelHandler: nil,
                showsDismissButton: false,
                autoDismissAfter: 0,
                bottomOffset: 64
            )
            XCTAssertTrue(saved === loading, "Showing a second toast in the same host must update in place instead of stacking")
            XCTAssertEqual(host.subviews.compactMap { $0 as? ReaderToastCardView }.count, 1)
            XCTAssertNotEqual(saved.topBandBackgroundColor, siteOrange, "Saved toast must use semantic Sunrise Gold, not the feed accent")
            XCTAssertFalse(saved.isCancelButtonVisible)
            XCTAssertFalse(saved.isDismissButtonVisible)

            let error = ReaderToastCardView.show(
                in: host,
                title: "Could not fetch text",
                subtitle: "theverge.com",
                style: .error,
                accentColor: siteOrange,
                cancelHandler: {},
                showsDismissButton: true,
                autoDismissAfter: 0,
                bottomOffset: 64
            )
            XCTAssertNotEqual(error.topBandBackgroundColor, siteOrange, "Error toast must use semantic Crimson")
            XCTAssertFalse(error.isCancelButtonVisible, "Error toast must never show Cancel or Retry")
            XCTAssertTrue(error.isDismissButtonVisible, "Error toast should show the × dismiss control")
        }
    }

    func test_cancelButtonInvokesHandlerOnceAndDismissesCard() {
        let host = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
        var cancelCount = 0

        UIView.performWithoutAnimation {
            let toast = ReaderToastCardView.show(
                in: host,
                title: "Fetching text...",
                subtitle: "daringfireball.net · Text View",
                style: .loading,
                accentColor: nil,
                cancelHandler: { cancelCount += 1 },
                showsDismissButton: false,
                autoDismissAfter: 0,
                bottomOffset: 64
            )
            let cancelButton = allButtons(in: toast).first { $0.accessibilityIdentifier == "reader-toast-cancel" }
            XCTAssertNotNil(cancelButton)
            cancelButton?.sendActions(for: .touchUpInside)
            XCTAssertEqual(cancelCount, 1)
            XCTAssertNil(toast.superview, "Tapping Cancel must dismiss the toast card")
        }
    }

    func test_hostSubtitleStripsWwwAndHandlesMissingPermalink() {
        XCTAssertEqual(
            ReaderToastCardView.hostSubtitle(
                forStory: ["story_permalink": "https://www.theverge.com/2026/example"],
                suffix: "Text View"
            ),
            "theverge.com · Text View"
        )
        XCTAssertEqual(
            ReaderToastCardView.hostSubtitle(
                forStory: ["story_permalink": "https://daringfireball.net/linked/2026"],
                suffix: nil
            ),
            "daringfireball.net"
        )
        XCTAssertEqual(
            ReaderToastCardView.hostSubtitle(forStory: [:], suffix: "Text View"),
            "Text View"
        )
        XCTAssertNil(ReaderToastCardView.hostSubtitle(forStory: nil, suffix: nil))
    }

    func test_allFourThemesApplyCleanlyToToastAndSyncNotifier() {
        let host = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
        let toast = ReaderToastCardView.show(
            in: host,
            title: "Fetching text...",
            subtitle: "arstechnica.com · Text View",
            style: .loading,
            accentColor: nil,
            cancelHandler: {},
            showsDismissButton: false,
            autoDismissAfter: 0,
            bottomOffset: 64
        )
        let syncNotifier = SyncNotifierView()
        syncNotifier.frame = CGRect(x: 0, y: 0, width: 180, height: 30)

        for theme in [ThemeStyleLight, ThemeStyleSepia, ThemeStyleMedium, ThemeStyleDark] {
            ThemeManager.shared?.theme = theme
            toast.applyThemeAndStyle()
            syncNotifier.style = .syncing
            syncNotifier.title = "Syncing stories..."
            syncNotifier.style = .done
            syncNotifier.title = "All done"
            syncNotifier.style = .offline
            syncNotifier.title = "Offline"
            XCTAssertNotNil(toast.topBandBackgroundColor)
        }
    }

    func test_cancelActiveTextFetchInvalidatesInFlightGenerationAndRevertsInTextView() {
        let detail = StoryDetailObjCViewController()
        detail.appDelegate = NewsBlurAppDelegate.shared()
        detail.activeStory = [
            "id": "story-1",
            "story_hash": "42:abc",
            "story_feed_id": "42",
            "story_permalink": "https://www.theverge.com/story",
        ]
        detail.inTextView = true
        let beforeGeneration = detail.textFetchGeneration

        detail.cancelActiveTextFetch()

        XCTAssertGreaterThan(detail.textFetchGeneration, beforeGeneration, "Cancel must bump textFetchGeneration so stale callbacks are ignored")
        XCTAssertFalse(detail.inTextView, "Cancel must revert inTextView back to Story View")
    }

    private func allButtons(in view: UIView) -> [UIButton] {
        var result: [UIButton] = []
        if let button = view as? UIButton {
            result.append(button)
        }
        for subview in view.subviews {
            result.append(contentsOf: allButtons(in: subview))
        }
        return result
    }
}
