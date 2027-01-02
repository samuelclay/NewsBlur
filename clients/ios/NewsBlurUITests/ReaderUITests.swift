import XCTest
import UIKit

final class ReaderUITests: XCTestCase {
    private var app: XCUIApplication!
    // ReaderUITests.swift waits for cold fixture navigation and WebKit on busy CI simulators.
    private let fixtureLoadTimeout: TimeInterval = 60

    func test_liveAlphaNarrowAutoSidebarPreservesStoryWidth() throws {
        try requireLiveSession()
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launchArguments = ["-split_behavior", "auto"]
        app.launch()
        let story = app.webViews.firstMatch
        XCTAssertTrue(story.waitForExistence(timeout: 20))
        let feeds = app.tables["feeds-list"].firstMatch
        if feeds.isHittable {
            try XCTUnwrap(app.buttons.matching(identifier: "Sidebar").allElementsBoundByIndex.first(where: { $0.isHittable })).tap()
        }
        let originalWidth = story.frame.width
        attachScreenshot(named: "claypad-auto-reader-before-sidebar")
        try XCTUnwrap(app.buttons.matching(identifier: "Sidebar").allElementsBoundByIndex.first(where: { $0.isHittable })).tap()
        XCTAssertTrue(feeds.waitForExistence(timeout: 5))
        XCTAssertEqual(story.frame.width, originalWidth, accuracy: 2)
        attachScreenshot(named: "claypad-auto-reader-with-overlay")
        let feed = try XCTUnwrap(feeds.cells.matching(NSPredicate(format: "identifier MATCHES %@", "feed-row-[0-9]+")).allElementsBoundByIndex.first(where: { $0.isHittable }))
        feed.tap()
        XCTAssertFalse(feeds.isHittable)
        attachScreenshot(named: "claypad-auto-reader-after-feed-selection")
    }

    func test_iPadListKeepsTiledFeedsWhenSwitchingFeeds() throws {
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("iPad reader layout") }
        XCUIDevice.shared.orientation = .landscapeLeft
        app.launchArguments = ["-split_behavior", "tile", "-story_titles_position", "titles_in_list"]
        launch(on: "reader-feed-swift")
        let rows = app.descendants(matching: .any)
        XCTAssertTrue(rows["story-row-ui-story-swift-1"].firstMatch.waitForExistence(timeout: fixtureLoadTimeout))
        let arc = feedCell("910001")
        if !arc.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        _ = try XCTUnwrap(waitForStableVisibleFrame(of: arc, timeout: 10))
        arc.tap()
        let story = rows["story-row-ui-story-arc-1"].firstMatch
        XCTAssertTrue(story.waitForExistence(timeout: fixtureLoadTimeout))
        attachScreenshot(named: "ipad-list-feed-switch")
        XCTAssertTrue(feedCell("910002").isHittable, "Switching feeds should leave the other feeds available.")
    }

    func test_iPadAutoSidebarKeepsStoryWidthAndHidesAfterFeedSelection() throws {
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("iPad reader layout") }
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-split_behavior", "auto", "-newsblur-ui-test-animations"]
        launch(on: "reader-story-swift-1")
        let story = app.webViews.firstMatch
        XCTAssertTrue(story.waitForExistence(timeout: 15))
        let feeds = app.tables["feeds-list"].firstMatch
        let sidebar = app.buttons["Sidebar"].firstMatch
        if feeds.isHittable { sidebar.tap() }
        let originalWidth = story.frame.width
        attachScreenshot(named: "ipad-auto-story-before-sidebar")
        sidebar.tap()
        XCTAssertTrue(feeds.waitForExistence(timeout: 5))
        attachScreenshot(named: "ipad-auto-story-with-sidebar")
        XCTAssertEqual(story.frame.width, originalWidth, accuracy: 2, "Opening the feed overlay must preserve the article width.")
        feedCell("910001").tap()
        XCTAssertFalse(feeds.isHittable, "Selecting a feed must dismiss the temporary overlay.")
        app.terminate()
    }

    func test_iPadSyncStatusDoesNotCoverSidebarButton() throws {
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("iPad header layout") }
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-newsblur-ui-test-sync-status", "-newsblur-ui-test-theme", "sepia"]
        launch(on: "reader")
        let feeds = app.tables["feeds-list"].firstMatch
        let sidebar = app.buttons["Sidebar"].firstMatch
        if !feeds.isHittable, sidebar.exists { sidebar.tap() }
        let status = app.staticTexts["feed-list-sync-status"].firstMatch
        XCTAssertTrue(status.waitForExistence(timeout: 15))
        attachScreenshot(named: "ipad-sync-status-header")
        // ReaderUITests.swift checks the overlay's button, not the obscured reader button behind it.
        let visibleSidebar = try XCTUnwrap(app.buttons.matching(identifier: "Sidebar").allElementsBoundByIndex.first(where: { $0.isHittable }))
        XCTAssertFalse(status.frame.intersects(visibleSidebar.frame), "Sync status must not run underneath the hide-sidebar control.")
        visibleSidebar.tap()
        XCTAssertFalse(feeds.isHittable)
        app.terminate()
    }

    func test_feedContextDialogDestinationsStayOpen() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Dialog matrix uses isolated simulator fixtures")
        #else
        let cases: [(String, () -> XCUIElement)] = [
            ("Train intelligence…", { self.app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'What do you'")).firstMatch }),
            ("Notifications", { self.app.staticTexts["Site Notifications"].firstMatch }),
            ("Statistics", { self.app.webViews.firstMatch }),
            ("Related sites", { self.app.buttons["related-sites-close-button"].firstMatch }),
            ("Mark as read…", { self.app.staticTexts["Mark site as read"].firstMatch }),
            ("Rename site…", { self.app.alerts["Rename Arc News"] }),
            ("Delete site…", { self.app.alerts["Delete Arc News?"] })
        ]
        for (title, destination) in cases {
            app.launchArguments = ["-long_press_feed_title", "show_actions", "-newsblur-ui-test-animations"]
            launch(on: "reader")
            let feed = feedCell("910001")
            XCTAssertTrue(feed.waitForExistence(timeout: 15))
            feed.press(forDuration: 1.2)
            let action = app.buttons[title].firstMatch
            XCTAssertTrue(action.waitForExistence(timeout: 5), title)
            action.tap()
            verifyDialogPersists(destination(), named: "feed-" + title)
            app.terminate()
        }
        #endif
    }

    func test_feedSettingsDialogDestinationsStayOpen() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Dialog matrix uses isolated simulator fixtures")
        #else
        let cases: [(String, () -> XCUIElement)] = [
            ("Preferences", { self.app.staticTexts["Preferences"].firstMatch }),
            ("Mute Sites", { self.app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Mute'")).firstMatch }),
            ("Organize Sites", { self.app.segmentedControls.buttons["Manually Organize"].firstMatch }),
            ("Notifications", { self.app.staticTexts["All Notifications"].firstMatch }),
            ("Find Friends", { self.app.textFields["find-friends-search-field"].firstMatch })
        ]
        for (title, destination) in cases {
            app.launchArguments = ["-newsblur-ui-test-animations"]
            launch(on: "reader")
            let settings = app.buttons["feed-list-settings"]
            XCTAssertTrue(settings.waitForExistence(timeout: 15))
            settings.tap()
            let menu = app.tables["grouped-action-menu"].firstMatch
            XCTAssertTrue(menu.waitForExistence(timeout: 5))
            let action = menu.staticTexts[title].firstMatch
            if !action.isHittable { menu.swipeUp() }
            XCTAssertTrue(action.isHittable, title)
            action.tap()
            XCTAssertTrue(menu.waitForNonExistence(timeout: 5), "The settings menu should finish closing before its destination opens")
            verifyDialogPersists(destination(), named: "settings-" + title)
            app.terminate()
        }
        #endif
    }

    func test_storyContextDialogDestinationsStayOpen() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Dialog matrix uses isolated simulator fixtures")
        #else
        let cases: [(String, () -> XCUIElement)] = [
            ("Train intelligence…", { self.app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'What do you'")).firstMatch }),
            ("Share link…", { self.app.otherElements["ActivityListView"].firstMatch }),
            ("Share story…", { self.app.otherElements["ActivityListView"].firstMatch }),
            ("Share on NewsBlur…", { self.app.buttons["share-submit-button"].firstMatch }),
            ("Ask AI…", { self.app.buttons["ask-ai-close-button"].firstMatch })
        ]
        for (title, destination) in cases {
            app.launchArguments = ["-long_press_story_title", "show_actions", "-show_ask_ai", "YES", "-newsblur-ui-test-animations"]
            launch(on: "reader-feed-swift")
            XCTAssertTrue(waitForFixtureStoryTitles())
            app.cells["story-row-ui-story-swift-1"].firstMatch.press(forDuration: 1.2)
            let action = app.buttons[title].firstMatch
            XCTAssertTrue(action.waitForExistence(timeout: 5), title)
            action.tap()
            verifyDialogPersists(destination(), named: "story-" + title)
            app.terminate()
        }
        #endif
    }

    func test_readerSettingsDialogDestinationsStayOpen() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Dialog matrix uses isolated simulator fixtures")
        #else
        let cases: [(String, () -> XCUIElement)] = [
            ("Train this story", { self.app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'What do you'")).firstMatch }),
            ("Send to...", { self.app.otherElements["ActivityListView"].firstMatch }),
            ("Share on NewsBlur…", { self.app.buttons["share-submit-button"].firstMatch }),
            ("Ask AI", { self.app.buttons["ask-ai-close-button"].firstMatch })
        ]
        for (title, destination) in cases {
            app.launchArguments = ["-show_ask_ai", "YES", "-newsblur-ui-test-animations"]
            launch(on: "reader-story-swift-1")
            let settings = app.buttons["Story settings"]
            XCTAssertTrue(settings.waitForExistence(timeout: 15))
            settings.tap()
            let action = app.staticTexts[title].firstMatch
            XCTAssertTrue(action.waitForExistence(timeout: 5), title)
            action.tap()
            verifyDialogPersists(destination(), named: "reader-" + title)
            app.terminate()
        }
        #endif
    }

    private func verifyDialogPersists(_ destination: XCUIElement, named name: String) {
        XCTAssertTrue(destination.waitForExistence(timeout: 10), name)
        attachScreenshot(named: name + "-opened")
        // ReaderUITests.swift observes the transition window without submitting any dialog action.
        let vanished = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in !destination.exists }, object: nil)
        vanished.isInverted = true
        XCTAssertEqual(XCTWaiter.wait(for: [vanished], timeout: 2), .completed, name)
        attachScreenshot(named: name + "-settled")
    }

    func test_groupedSettingsMenusAcrossThemesAndLandscape() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Settings use isolated simulator fixtures")
        #else
        for theme in ["light", "sepia", "medium", "dark"] {
            app.launchArguments = ["-newsblur-ui-test-theme", theme]
            launch(on: "reader")
            let settings = app.buttons["feed-list-settings"]
            XCTAssertTrue(settings.waitForExistence(timeout: 15))
            settings.tap()
            let menu = app.tables["grouped-action-menu"]
            XCTAssertTrue(menu.waitForExistence(timeout: 5))
            XCTAssertTrue(menu.staticTexts["Preferences"].exists)
            attachScreenshot(named: "settings-groups-\(theme)")
            menu.swipeUp()
            XCTAssertTrue(menu.segmentedControls.firstMatch.exists)
            attachScreenshot(named: "settings-appearance-\(theme)")
            XCUIDevice.shared.orientation = .landscapeLeft
            XCTAssertTrue(menu.waitForExistence(timeout: 5))
            menu.swipeDown()
            attachScreenshot(named: "settings-landscape-\(theme)")
            XCUIDevice.shared.orientation = .portrait
            app.terminate()
        }
        #endif
    }

    func test_groupedStoryListAndReaderSettings() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Story settings use isolated simulator fixtures")
        #else
        app.launchArguments = ["-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        XCTAssertTrue(storyRow("ui-story-swift-1").waitForExistence(timeout: 10),
                      "ReaderUITests.swift requires the selected fixture feed, not the empty iPad story list")
        app.buttons["Settings"].firstMatch.tap()
        XCTAssertTrue(app.tables["grouped-action-menu"].waitForExistence(timeout: 5))
        attachScreenshot(named: "story-list-settings-grouped")
        app.terminate()
        app.launchArguments = ["-newsblur-ui-test-theme", "sepia"]
        launch(on: "reader-story-swift-1")
        let selectedStory = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == true AND value == %@", "ui-story-swift-1"),
            object: currentStoryProbe())
        XCTAssertEqual(XCTWaiter.wait(for: [selectedStory], timeout: fixtureLoadTimeout), .completed,
                       "ReaderUITests.swift waits for the requested article before opening its settings")
        let settings = app.buttons["Story settings"]
        let enabledSettings = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == true AND enabled == true AND hittable == true"),
            object: settings)
        XCTAssertEqual(XCTWaiter.wait(for: [enabledSettings], timeout: 5), .completed)
        settings.tap()
        XCTAssertTrue(app.staticTexts["Share on NewsBlur…"].waitForExistence(timeout: 5))
        attachScreenshot(named: "reader-settings-grouped")
        #endif
    }

    func test_imageLongPressShowsHoverTextAndActions() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image long press uses isolated simulator fixtures")
        #else
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 20))
        articleImage.press(forDuration: 1.2)
        attachScreenshot(named: "image-long-press")
        XCTAssertTrue(app.buttons["Close image"].waitForExistence(timeout: 5))
        let hoverText = app.staticTexts["The mountain looks smaller from the summit. This is the hover text, not the image description."]
        XCTAssertTrue(hoverText.waitForExistence(timeout: 5))
        XCTAssertLessThanOrEqual(hoverText.frame.maxY, app.images["fullscreen-story-image"].frame.minY)
        for title in ["Copy Image", "Save Image", "Share Image…"] {
            XCTAssertTrue(app.buttons[title].waitForExistence(timeout: 5), title)
            XCTAssertTrue(app.buttons[title].isEnabled, title)
        }
        app.buttons["Copy Image"].tap()
        XCTAssertTrue(app.staticTexts["Image copied"].waitForExistence(timeout: 5))
        app.buttons["Close image"].tap()
        XCTAssertTrue(app.buttons["Close image"].waitForNonExistence(timeout: 5))
        articleImage.tap()
        XCTAssertTrue(app.buttons["Close image"].waitForExistence(timeout: 5))
        XCTAssertFalse(hoverText.exists)
        app.images["fullscreen-story-image"].press(forDuration: 1.2)
        XCTAssertTrue(hoverText.waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Copy Image"].exists)
        attachScreenshot(named: "preview-long-press-hover-and-actions")
        app.buttons["Share Image…"].tap()
        XCTAssertTrue(app.otherElements["ActivityListView"].firstMatch.waitForExistence(timeout: 5))
        attachScreenshot(named: "image-disclosure-share-sheet")
        #endif
    }

    private func swipeFittedImageRight(_ image: XCUIElement) {
        // StoryImageViewerController.swift ignores pans during the opening transition.
        // Wait for a fitted frame and cross the dismissal distance even on a slow simulator.
        guard let frame = waitForStableVisibleFrame(of: image) else { return }
        let start = image.coordinate(withNormalizedOffset: CGVector(dx: 0.2, dy: 0.5))
        start.press(forDuration: 0.05, thenDragTo: start.withOffset(CGVector(dx: frame.width * 0.6, dy: 0)),
                    withVelocity: .slow, thenHoldForDuration: 0.2)
    }

    func test_storyImageViewerZoomMenuAndReturn() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image viewer uses isolated simulator fixtures")
        #else
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations", "-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 20))
        attachScreenshot(named: "image-viewer-before")
        articleImage.tap()
        let close = app.buttons["Close image"]
        XCTAssertTrue(close.waitForExistence(timeout: 8))
        let image = app.images["fullscreen-story-image"]
        XCTAssertTrue(image.waitForExistence(timeout: 5))
        let zoom = app.scrollViews["story-image-zoom"]
        let statusBar = XCUIApplication(bundleIdentifier: "com.apple.springboard").statusBars.firstMatch
        XCTAssertEqual(zoom.frame.width, app.frame.width, accuracy: 2)
        XCTAssertGreaterThanOrEqual(zoom.frame.minY, statusBar.frame.maxY)
        XCTAssertLessThan(zoom.frame.height, app.frame.height)
        XCTAssertLessThanOrEqual(zoom.frame.maxY, app.frame.maxY)
        attachScreenshot(named: "image-viewer-fitted")
        image.doubleTap()
        expectation(for: NSPredicate(format: "value == 'Zoomed'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        image.doubleTap()
        expectation(for: NSPredicate(format: "value == 'Fitted'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        app.buttons["Image actions"].tap()
        let copy = app.buttons["Copy Image"]
        XCTAssertTrue(copy.waitForExistence(timeout: 5))
        XCTAssertTrue(copy.isEnabled)
        XCTAssertTrue(app.buttons["Save Image"].exists)
        XCTAssertTrue(app.buttons["Open Image in Browser"].exists)
        XCTAssertTrue(app.buttons["Open Link"].exists)
        attachScreenshot(named: "image-viewer-actions")
        copy.tap()
        XCTAssertTrue(app.staticTexts["Image copied"].waitForExistence(timeout: 5))
        XCUIDevice.shared.orientation = .landscapeLeft
        expectation(for: NSPredicate { _, _ in zoom.frame.width > zoom.frame.height }, evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        attachScreenshot(named: "image-viewer-landscape")
        swipeFittedImageRight(image)
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        XCTAssertTrue(articleImage.waitForExistence(timeout: 5))
        XCUIDevice.shared.orientation = .portrait
        articleImage.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        close.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        attachScreenshot(named: "image-viewer-returned")
        #endif
    }

    func test_slowArticleImageScrollDoesNotOpenViewerThenSingleTapDoes() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image scroll regression uses isolated simulator fixtures")
        #else
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations", "-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 60))
        guard waitForStableVisibleFrame(of: articleImage) != nil else { return }
        let initialY = articleImage.frame.minY
        let close = app.buttons["Close image"]
        attachScreenshot(named: "image-scroll-before")
        // ReaderUITests.swift exercises slow, short drags ending on the photo rather than a separate text area.
        for distance: CGFloat in [12, 24, 48] {
            let previousY = articleImage.frame.minY
            let start = articleImage.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.7))
            start.press(forDuration: 0.05, thenDragTo: start.withOffset(CGVector(dx: 0, dy: -distance)),
                        withVelocity: XCUIGestureVelocity(rawValue: 40), thenHoldForDuration: 0.2)
            XCTAssertFalse(close.waitForExistence(timeout: 1), "A slow upward drag must only scroll the article")
            XCTAssertLessThan(articleImage.frame.minY, previousY, "Each gesture must move the article, not count as tap jitter")
        }
        XCTAssertLessThan(articleImage.frame.minY, initialY, "The gestures must actually scroll the article")
        attachScreenshot(named: "image-scroll-stays-in-reader")
        articleImage.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5), "A stationary single tap must still open the image")
        attachScreenshot(named: "image-scroll-single-tap-opens")
        close.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        #endif
    }

    func test_articleImageDoubleTapAndPinchDoNotOpenViewer() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image tap regression uses isolated simulator fixtures")
        #else
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations", "-double_tap_story", "nothing"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 20))
        articleImage.doubleTap()
        XCTAssertFalse(app.buttons["Close image"].waitForExistence(timeout: 1),
                       "Only a single tap should open an article photo")
        articleImage.pinch(withScale: 1.5, velocity: 1)
        XCTAssertFalse(app.buttons["Close image"].waitForExistence(timeout: 1),
                       "Pinching the article must not open the photo viewer")
        attachScreenshot(named: "image-double-tap-stays-in-reader")
        articleImage.tap()
        XCTAssertTrue(app.buttons["Close image"].waitForExistence(timeout: 5))
        app.buttons["Close image"].tap()
        #endif
    }

    func test_storyImageKeepsStatusBarAndReaderGeometry() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image viewer uses isolated simulator fixtures")
        #else
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations", "-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 20))
        let statusBar = XCUIApplication(bundleIdentifier: "com.apple.springboard").statusBars.firstMatch
        attachScreenshot(named: "reader-status-bar-before-image")
        XCTAssertTrue(statusBar.exists)
        let originalStatusFrame = statusBar.frame
        let originalReaderFrame = app.webViews.firstMatch.frame
        articleImage.tap()
        let close = app.buttons["Close image"]
        XCTAssertTrue(close.waitForExistence(timeout: 8))
        attachScreenshot(named: "image-viewer-status-bar")
        XCTAssertTrue(statusBar.exists, "Opening an image must not hide the status bar or resize the reader")
        XCTAssertEqual(statusBar.frame, originalStatusFrame)
        let zoom = app.scrollViews["story-image-zoom"]
        XCTAssertGreaterThanOrEqual(zoom.frame.minY, originalStatusFrame.maxY,
                                  "The image viewport must stay below the status bar, including while zooming")
        close.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        XCTAssertEqual(statusBar.frame, originalStatusFrame)
        XCTAssertEqual(app.webViews.firstMatch.frame, originalReaderFrame)
        #endif
    }

    func test_storyImageSingleTapFitsThenDismissesWithoutStealingDoubleTap() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Image viewer uses isolated simulator fixtures")
        #else
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-animations", "-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-story-swift-1")
        let articleImage = app.webViews.images["Image viewer landscape fixture"].firstMatch
        XCTAssertTrue(articleImage.waitForExistence(timeout: 20))
        articleImage.tap()
        let close = app.buttons["Close image"]
        XCTAssertTrue(close.waitForExistence(timeout: 8))
        let image = app.images["fullscreen-story-image"]
        let zoom = app.scrollViews["story-image-zoom"]
        image.doubleTap()
        expectation(for: NSPredicate(format: "value == 'Zoomed'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        image.swipeLeft()
        XCTAssertTrue(close.exists, "Dragging while zoomed pans rather than dismissing")
        XCTAssertEqual(zoom.value as? String, "Zoomed")
        image.tap()
        expectation(for: NSPredicate(format: "value == 'Fitted'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        XCTAssertTrue(close.exists, "The first single tap zooms out before another tap dismisses")
        attachScreenshot(named: "image-viewer-single-tap-fitted")
        image.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        XCTAssertTrue(articleImage.waitForExistence(timeout: 5))
        articleImage.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        swipeFittedImageRight(image)
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        attachScreenshot(named: "image-viewer-single-tap-returned")
        #endif
    }

    func test_smallStoryImageAndSaveToPhotos() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Photos writes only a disposable simulator fixture")
        #else
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments += ["-newsblur-ui-test-images", "-newsblur-ui-test-theme", "sepia"]
        launch(on: "reader-story-swift-1")
        let small = app.webViews.images["Small image fixture"].firstMatch
        XCTAssertTrue(small.waitForExistence(timeout: 60))
        small.tap()
        XCTAssertTrue(app.buttons["Close image"].waitForExistence(timeout: 5))
        let image = app.images["fullscreen-story-image"]
        XCTAssertEqual(image.frame.width, 120, accuracy: 1)
        XCTAssertEqual(image.frame.height, 80, accuracy: 1)
        image.doubleTap()
        let zoom = app.scrollViews["story-image-zoom"]
        expectation(for: NSPredicate(format: "value == 'Zoomed'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        XCTAssertGreaterThan(image.frame.width, 120)
        image.doubleTap()
        expectation(for: NSPredicate(format: "value == 'Fitted'"), evaluatedWith: zoom)
        waitForExpectations(timeout: 5)
        image.press(forDuration: 1.2)
        XCTAssertFalse(app.scrollViews["image-hover-disclosure"].exists, "An image without a title must not show its alt description as hover text")
        XCTAssertTrue(app.buttons["Save Image"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["Open Link"].exists)
        XCTAssertFalse(app.buttons["Open Image in Browser"].exists)
        app.buttons["Save Image"].tap()
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let permission = springboard.alerts.firstMatch
        if permission.waitForExistence(timeout: 3) {
            let allow = permission.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'Allow' AND NOT label CONTAINS[c] 'Don'" )).firstMatch
            XCTAssertTrue(allow.exists)
            allow.tap()
        }
        XCTAssertTrue(app.staticTexts["Image saved to Photos"].waitForExistence(timeout: 8))
        attachScreenshot(named: "small-image-saved")
        app.scrollViews["story-image-zoom"].swipeUp()
        XCTAssertTrue(app.buttons["Close image"].waitForNonExistence(timeout: 5))
        #endif
    }

    func test_liveAlphaImageViewer() throws {
        try requireLiveSession()
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        attachScreenshot(named: "claypad-image-viewer-initial")
        XCTAssertTrue(app.tables["feeds-list"].firstMatch.waitForExistence(timeout: 20))
        let feed = app.tables["feeds-list"].cells.matching(NSPredicate(format: "identifier MATCHES %@", "feed-row-[0-9]+")).allElementsBoundByIndex.first { $0.isHittable }
        try XCTUnwrap(feed).tap()
        let rows = app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH %@", "story-row-"))
        XCTAssertTrue(rows.firstMatch.waitForExistence(timeout: 20))
        var opened = false
        for row in rows.allElementsBoundByIndex.prefix(5) where row.isHittable {
            row.tap()
            let imageReady = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                self.app.webViews.images.allElementsBoundByIndex.contains { $0.isHittable && $0.frame.width > 100 && $0.frame.height > 60 }
            }, object: nil)
            if XCTWaiter.wait(for: [imageReady], timeout: 8) == .completed,
               let image = app.webViews.images.allElementsBoundByIndex.first(where: { $0.isHittable && $0.frame.width > 100 && $0.frame.height > 60 }) {
                image.tap()
                opened = app.buttons["Close image"].waitForExistence(timeout: 5)
                if opened { break }
            }
        }
        XCTAssertTrue(opened, "A story image must open over every iPad column")
        let viewer = app.scrollViews["story-image-zoom"]
        XCTAssertEqual(viewer.frame.width, app.frame.width, accuracy: 2)
        XCTAssertEqual(viewer.frame.height, app.frame.height, accuracy: 2)
        attachScreenshot(named: "claypad-fullscreen-image")
        app.buttons["Image actions"].tap()
        XCTAssertTrue(app.buttons["Save Image"].waitForExistence(timeout: 5))
        attachScreenshot(named: "claypad-image-actions")
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.9)).tap()
        app.buttons["Close image"].tap()
        XCTAssertTrue(app.buttons["Close image"].waitForNonExistence(timeout: 5))
        attachScreenshot(named: "claypad-image-returned")
    }

    override func setUpWithError() throws {
        continueAfterFailure = false
        // ReaderUITests.swift also runs after landscape tests that can stop before restoring portrait.
        if UIDevice.current.userInterfaceIdiom == .phone && XCUIDevice.shared.orientation != .portrait {
            XCUIDevice.shared.orientation = .portrait
        }
        app = XCUIApplication()
    }

    func test_liveAlphaIPadPortraitEdgeRevealsFeeds() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        XCUIDevice.shared.orientation = .portrait
        attachScreenshot(named: "claypad-before-edge-reproduction")
        let feeds = app.tables["feeds-list"].firstMatch
        if !feeds.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        XCTAssertTrue(feeds.waitForExistence(timeout: 15))
        let feed = feeds.cells.matching(NSPredicate(format: "identifier MATCHES %@", "feed-row-[0-9]+")).allElementsBoundByIndex.first { $0.isHittable }
        try XCTUnwrap(feed).tap()
        let stories = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(stories.waitForExistence(timeout: 15))
        attachScreenshot(named: "claypad-titles-before-edge")
        let origin = app.coordinate(withNormalizedOffset: .zero)
        let start = origin.withOffset(CGVector(dx: 1, dy: app.frame.height * 0.45))
        let end = origin.withOffset(CGVector(dx: 280, dy: app.frame.height * 0.45))
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0)
        attachScreenshot(named: "claypad-titles-after-edge")
        let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
        XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                       "Dragging from the left screen edge must reveal the feeds sidebar")
        #endif
    }

    func test_liveAlphaInitialPortraitEdgeRevealsFeeds() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        let stories = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(stories.waitForExistence(timeout: 15))
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertFalse(feeds.isHittable, "This checks launch directly into story titles, without opening the sidebar first")
        attachScreenshot(named: "claypad-initial-titles-before-first-edge")
        let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
        let edgeY = app.windows.firstMatch.frame.height * 0.45
        origin.withOffset(CGVector(dx: 1, dy: edgeY)).press(forDuration: 0.05,
            thenDragTo: origin.withOffset(CGVector(dx: 280, dy: edgeY)),
            withVelocity: .slow, thenHoldForDuration: 0)
        attachScreenshot(named: "claypad-initial-titles-after-first-edge")
        let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
        XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                       "The first edge drag on launch must reveal feeds without opening the sidebar first")
        #endif
    }

    func test_liveAlphaColdRowEdgeFlick() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        let stories = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(stories.waitForExistence(timeout: 15))
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertFalse(feeds.isHittable)
        attachScreenshot(named: "claypad-cold-row-before-edge-flick")
        let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
        let edgeY = app.windows.firstMatch.frame.height * 0.45
        var openedOnAttempt = 0
        for attempt in 1...3 {
            origin.withOffset(CGVector(dx: 1, dy: edgeY)).press(forDuration: 0.001,
                thenDragTo: origin.withOffset(CGVector(dx: 160, dy: edgeY)),
                withVelocity: .fast, thenHoldForDuration: 0)
            attachScreenshot(named: "claypad-cold-row-edge-flick-\(attempt)")
            if feeds.isHittable { openedOnAttempt = attempt; break }
        }
        XCTAssertEqual(openedOnAttempt, 1, "A natural first edge flick beside a story row must reveal feeds")
        #endif
    }

    func test_liveAlphaCookingBundleQuality() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad and live catalog")
        #else
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        XCUIDevice.shared.orientation = .portrait
        app.launch()
        let settings = app.buttons["feed-list-settings"]
        if !settings.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        XCTAssertTrue(settings.waitForExistence(timeout: 15))
        settings.tap()
        app.tables["grouped-action-menu"].staticTexts["Import or upload sites"].tap()
        let search = app.textFields["Search interests and sites"]
        XCTAssertTrue(search.waitForExistence(timeout: 15))
        search.tap()
        search.typeText("cooking")
        let cooking = app.buttons["onboarding.interest.food & cooking"]
        XCTAssertTrue(cooking.waitForExistence(timeout: 15))
        let icons = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == '5 sources'"), object: cooking)
        XCTAssertEqual(XCTWaiter.wait(for: [icons], timeout: 90), .completed,
                       "Cooking must have five validated, distinct feed icons.")
        attachScreenshot(named: "claypad-cooking-five-icons")
        cooking.tap()
        let add = app.buttons["onboarding.addBundle"]
        XCTAssertTrue(add.waitForExistence(timeout: 20))
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            (Int(add.label.split(separator: " ").dropFirst().first ?? "0") ?? 0) >= 5
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 30), .completed)
        let count = Int(add.label.split(separator: " ").dropFirst().first ?? "0") ?? 0
        XCTAssertGreaterThanOrEqual(count, 5)
        XCTAssertTrue(add.label.contains("“Cooking & Food” folder"), "The action should name the title-cased destination folder.")
        XCTAssertFalse(app.staticTexts["Make this bundle yours."].exists)
        XCTAssertFalse(app.staticTexts.matching(identifier: "No stories yet").allElementsBoundByIndex.contains { $0.isHittable },
                       "The visible bundle must contain real story previews; unrelated search results behind it are outside the bundle.")
        attachScreenshot(named: "claypad-cooking-validated-bundle")
        let card = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'discover-bundle-feed-'")).firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 5))
        card.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.07)).tap()
        XCTAssertEqual(card.value as? String, "Not included in bundle")
        attachScreenshot(named: "claypad-cooking-excluded")
        card.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.4)).tap()
        XCTAssertEqual(card.value as? String, "Included in bundle")
        attachScreenshot(named: "claypad-cooking-reincluded")
        #endif
    }

    func test_liveAlphaEconomicsShowsFeedsProgressively() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad and live discovery results")
        #else
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        XCUIDevice.shared.orientation = .portrait
        app.launch()
        let settings = app.buttons["feed-list-settings"]
        if !settings.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        XCTAssertTrue(settings.waitForExistence(timeout: 15))
        settings.tap()
        app.tables["grouped-action-menu"].staticTexts["Import or upload sites"].tap()
        let search = app.textFields["Search interests and sites"]
        XCTAssertTrue(search.waitForExistence(timeout: 15))
        search.tap()
        search.typeText("economics")
        let category = app.buttons["onboarding.interest.economics"]
        XCTAssertTrue(category.waitForExistence(timeout: 10))
        let icons = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == '5 sources'"), object: category)
        XCTAssertEqual(XCTWaiter.wait(for: [icons], timeout: 15), .completed)
        let start = Date()
        category.tap()
        let add = app.buttons["onboarding.addBundle"]
        XCTAssertTrue(add.waitForExistence(timeout: 10), "Completed sources should become selectable without waiting for the slowest source.")
        let elapsed = Date().timeIntervalSince(start)
        print("ClayPad Economics first selectable feeds: \(elapsed) seconds")
        XCTAssertFalse(add.label.hasPrefix("Add 0"))
        if add.label.hasPrefix("Add ") {
            XCTAssertTrue(add.isEnabled)
            XCTAssertTrue(add.label.contains("“Economics” folder"))
        }
        XCTAssertFalse(app.staticTexts["Loading your feeds…"].isHittable)
        XCTAssertFalse(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Adding ' AND label ENDSWITH ' in the background…'")).firstMatch.exists)
        attachScreenshot(named: "claypad-economics-first-selectable-feeds")
        app.buttons["Done"].tap()
        app.buttons["Close import and discovery"].tap()
        #endif
    }

    func test_liveAlphaCategoryIconsLoadTogether() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad and live favicon endpoint")
        #else
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        XCUIDevice.shared.orientation = .portrait
        app.launch()
        let settings = app.buttons["feed-list-settings"]
        if !settings.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        XCTAssertTrue(settings.waitForExistence(timeout: 15))
        let interests = ["all", "agriculture", "anime & manga", "architecture", "arts & culture", "automotive"]
            .map { "onboarding.interest." + $0 }
        for attempt in 1...2 {
            settings.tap()
            let action = app.tables["grouped-action-menu"].staticTexts["Import or upload sites"]
            XCTAssertTrue(action.waitForExistence(timeout: 5))
            let started = Date()
            action.tap()
            let loaded = app.buttons.matching(NSPredicate(format: "identifier IN %@ AND value == '5 sources'", interests))
            let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in loaded.count == interests.count }, object: nil)
            XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 10), .completed,
                           "The first six category cards should load together, without waiting on story previews.")
            let elapsed = Date().timeIntervalSince(started)
            XCTAssertLessThan(elapsed, 10, "Fresh icons must not sit behind per-category story requests.")
            print("ClayPad fresh category icons, opening \(attempt): \(elapsed) seconds")
            attachScreenshot(named: "claypad-fresh-icons-opening-\(attempt)")
            app.buttons["Close import and discovery"].tap()
            XCTAssertTrue(settings.waitForExistence(timeout: 5))
        }
        #endif
    }

    func test_liveAlphaImportLayout() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires the signed-in ClayPad")
        #else
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        XCUIDevice.shared.orientation = .portrait
        app.launch()
        let settings = app.buttons["feed-list-settings"]
        if !settings.isHittable { app.buttons["Sidebar"].firstMatch.tap() }
        XCTAssertTrue(settings.waitForExistence(timeout: 15))
        settings.tap()
        app.tables["grouped-action-menu"].staticTexts["Import or upload sites"].tap()
        XCTAssertTrue(app.textFields["Search interests and sites"].waitForExistence(timeout: 15))
        let architecture = app.buttons["onboarding.interest.architecture"]
        XCTAssertTrue(architecture.waitForExistence(timeout: 30))
        let presentation = app.otherElements["onboarding-presentation"]
        XCTAssertEqual(presentation.textFields.count, 1)
        XCTAssertLessThan(presentation.frame.width, app.frame.width)
        XCTAssertLessThan(presentation.frame.height, app.frame.height)
        let sources = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == '5 sources'"),
                                                object: app.buttons["onboarding.interest.all"])
        XCTAssertEqual(XCTWaiter.wait(for: [sources], timeout: 45), .completed)
        let close = app.buttons["Close import and discovery"]
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        let top = presentation.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.02))
        top.press(forDuration: 0.1, thenDragTo: presentation.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.7)))
        XCTAssertTrue(close.isHittable, "Pulling down must not dismiss setup.")
        XCTAssertTrue(app.staticTexts["50 categories to choose from"].exists)
        attachScreenshot(named: "claypad-import-sheet")
        close.tap()
        XCTAssertTrue(close.waitForNonExistence(timeout: 5))
        XCTAssertTrue(settings.isHittable, "Closing import early must return to the existing reader.")
        attachScreenshot(named: "claypad-import-closed")
        settings.tap()
        app.tables["grouped-action-menu"].staticTexts["Import or upload sites"].tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        #endif
    }

    func test_iPadPortraitFirstEdgeRevealsFeeds() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Uses isolated reader fixtures")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        for behavior in ["auto", "displace"] {
            app.launchArguments = ["-split_behavior", behavior, "-story_title_swipe_right", "back",
                                   "-enable_story_swipes", "YES", "-newsblur-ui-test-animations"]
            launch(on: "reader-feed-swift")
            XCTAssertTrue(waitForFixtureStoryTitles())
            let feeds = app.tables["feeds-list"].firstMatch
            XCTAssertFalse(feeds.isHittable)
            attachScreenshot(named: "ipad-before-first-edge-\(behavior)")
            let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
            let edgeY = storyRow("ui-story-swift-1").frame.midY - app.windows.firstMatch.frame.minY
            origin.withOffset(CGVector(dx: 1, dy: edgeY)).press(forDuration: 0.05,
                thenDragTo: origin.withOffset(CGVector(dx: 280, dy: edgeY)),
                withVelocity: .slow, thenHoldForDuration: 0)
            attachScreenshot(named: "ipad-after-first-edge-\(behavior)")
            let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
            XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                           "The first edge drag after launch must reveal feeds without a warm-up gesture")
            app.terminate()
        }
        #endif
    }

    func test_iPadFirstEdgeAfterClosingImportRevealsFeeds() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Uses isolated reader fixtures")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-split_behavior", "auto", "-story_title_swipe_right", "back",
                               "-enable_story_swipes", "YES", "-newsblur-ui-test-animations"]
        launch(on: "reader")
        let settings = app.buttons["feed-list-settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 15))
        settings.tap()
        app.tables["grouped-action-menu"].staticTexts["Import or upload sites"].tap()
        XCTAssertTrue(app.buttons["Import OPML"].waitForExistence(timeout: 10))
        app.buttons["Continue"].tap()
        app.buttons["Start reading"].tap()
        XCTAssertTrue(app.buttons["Start reading"].waitForNonExistence(timeout: 5))
        let feed = feedCell("910001")
        XCTAssertTrue(feed.waitForExistence(timeout: 10))
        feed.tap()
        XCTAssertTrue(waitForFixtureStoryTitles())
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertFalse(feeds.isHittable)
        attachScreenshot(named: "ipad-after-import-before-first-edge")
        let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
        let edgeY = app.windows.firstMatch.frame.height * 0.45
        origin.withOffset(CGVector(dx: 1, dy: edgeY)).press(forDuration: 0.05,
            thenDragTo: origin.withOffset(CGVector(dx: 280, dy: edgeY)),
            withVelocity: .slow, thenHoldForDuration: 0)
        attachScreenshot(named: "ipad-after-import-first-edge")
        let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
        XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                       "The first edge drag after closing import must reveal feeds")
        app.terminate()
        #endif
    }

    func test_iPadPortraitEdgeRevealsFeeds() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Uses isolated reader fixtures")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        for behavior in ["auto", "displace"] {
            for action in ["back", "save"] {
                app.launchArguments = ["-split_behavior", behavior, "-story_title_swipe_right", action,
                                       "-enable_story_swipes", "YES", "-newsblur-ui-test-animations"]
                launch(on: "reader-feed-swift")
                XCTAssertTrue(waitForFixtureStoryTitles())
                attachScreenshot(named: "ipad-titles-before-edge-\(behavior)-\(action)")
                let feeds = app.tables["feeds-list"].firstMatch
                XCTAssertFalse(feeds.isHittable, "The feed sidebar must start hidden")
                let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
                // ReaderUITests.swift uses the app window's content edge; titlebar drags belong to iPadOS window management.
                let edgeY = storyRow("ui-story-swift-1").frame.midY - app.windows.firstMatch.frame.minY
                let start = origin.withOffset(CGVector(dx: 1, dy: edgeY))
                start.press(forDuration: 0.05, thenDragTo: origin.withOffset(CGVector(dx: 35, dy: edgeY)),
                            withVelocity: .slow, thenHoldForDuration: 0.3)
                XCTAssertFalse(feeds.isHittable, "A short edge drag must cancel")
                if action == "save" {
                    let row = storyRow("ui-story-swift-1")
                    row.coordinate(withNormalizedOffset: CGVector(dx: 0.2, dy: 0.5)).press(forDuration: 0.05,
                        thenDragTo: row.coordinate(withNormalizedOffset: CGVector(dx: 0.8, dy: 0.5)),
                        withVelocity: .slow, thenHoldForDuration: 0)
                    let saved = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value ENDSWITH %@", ", Saved"),
                                                          object: storyRow("ui-story-swift-1"))
                    XCTAssertEqual(XCTWaiter.wait(for: [saved], timeout: 3), .completed,
                                   "Screen-edge recognition must preserve the configured row action")
                    XCTAssertFalse(feeds.isHittable)
                }
                let end = origin.withOffset(CGVector(dx: 280, dy: edgeY))
                start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0)
                attachScreenshot(named: "ipad-titles-after-edge-\(behavior)-\(action)")
                let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
                XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                               "Dragging from the screen edge must reveal the feeds sidebar")
                app.terminate()
            }
        }
        #endif
    }

    func test_iPadRowBackSurvivesCancelledEdge() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Uses isolated reader fixtures")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires iPad") }
        XCUIDevice.shared.orientation = .portrait
        app.launchArguments = ["-split_behavior", "auto", "-story_title_swipe_right", "back",
                               "-enable_story_swipes", "YES", "-newsblur-ui-test-animations"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        let feeds = app.tables["feeds-list"].firstMatch
        let row = storyRow("ui-story-swift-1")
        let origin = app.windows.firstMatch.coordinate(withNormalizedOffset: .zero)
        let edgeY = row.frame.midY - app.windows.firstMatch.frame.minY
        origin.withOffset(CGVector(dx: 1, dy: edgeY)).press(forDuration: 0.05,
            thenDragTo: origin.withOffset(CGVector(dx: 35, dy: edgeY)),
            withVelocity: .slow, thenHoldForDuration: 0.3)
        XCTAssertFalse(feeds.isHittable)
        row.coordinate(withNormalizedOffset: CGVector(dx: 0.2, dy: 0.5)).press(forDuration: 0.05,
            thenDragTo: row.coordinate(withNormalizedOffset: CGVector(dx: 0.8, dy: 0.5)),
            withVelocity: .slow, thenHoldForDuration: 0)
        let revealed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == true"), object: feeds)
        XCTAssertEqual(XCTWaiter.wait(for: [revealed], timeout: 5), .completed,
                       "The full-row Back action must remain interactive after a cancelled edge drag")
        attachScreenshot(named: "ipad-row-back-after-cancelled-edge")
        #endif
    }

    func test_feedFolderAndSpecialRowContextMenus() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Context menus use isolated simulator fixtures")
        #else
        app.launchArguments += ["-long_press_feed_title", "show_actions"]
        launch(on: "reader")
        let feed = feedCell("910001")
        XCTAssertTrue(feed.waitForExistence(timeout: 15))
        feed.press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Rename site…"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Statistics"].exists)
        XCTAssertTrue(app.buttons["Delete site…"].exists)
        attachScreenshot(named: "feed-context-menu")
        app.buttons["Rename site…"].tap()
        XCTAssertTrue(app.alerts["Rename Arc News"].waitForExistence(timeout: 5))
        app.alerts.buttons["Cancel"].tap()
        XCTAssertTrue(feed.isHittable, "Opening a menu must not navigate away from feeds")

        let folder = folderButton(named: "Tech")
        folder.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Rename folder…"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Mark as read…"].exists)
        XCTAssertFalse(app.buttons["Mute site"].exists)
        attachScreenshot(named: "folder-context-menu")
        app.buttons["Rename folder…"].tap()
        XCTAssertTrue(app.alerts["Rename Tech"].waitForExistence(timeout: 5))
        app.alerts.buttons["Cancel"].tap()

        let all = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "All Site Stories")).firstMatch
        XCTAssertTrue(all.exists)
        all.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Mark as read…"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["Delete folder…"].exists)
        attachScreenshot(named: "all-stories-context-menu")
        #endif
    }

    func test_markOlderFromFourthStoryRefreshesFeedAndFolderCounts() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Bulk read uses isolated simulator fixtures")
        #else
        app.launchArguments += ["-newsblur-ui-test-bulk-read", "-long_press_story_title", "show_actions",
                                "-default_feed_read_filter", "all", "-910002:read_filter", "all",
                                "-default_mark_read_filter", "manually"]
        launch(on: "reader-feed-swift")
        let fourth = storyRow("ui-bulk-3")
        XCTAssertTrue(fourth.waitForExistence(timeout: 15))
        XCTAssertTrue((storyRow("ui-bulk-0").value as? String)?.hasPrefix("Read") == true)
        attachScreenshot(named: "bulk-read-before-fourth-story")
        fourth.press(forDuration: 1.2)
        let older = app.buttons["Mark older as read"]
        XCTAssertTrue(older.waitForExistence(timeout: 5))
        older.tap()
        let fourthRead = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            (fourth.value as? String)?.hasPrefix("Read") == true
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [fourthRead], timeout: 15), .completed)
        XCTAssertTrue((storyRow("ui-bulk-1").value as? String)?.hasPrefix("Unread") == true)
        XCTAssertTrue((storyRow("ui-bulk-2").value as? String)?.hasPrefix("Unread") == true)
        attachScreenshot(named: "bulk-read-after-only-second-and-third-unread")
        XCTAssertTrue(ensureFeedsListVisible())
        let feed = feedCell("910002")
        let counts = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            feed.label == "Swift Weekly feed, 2 unread stories"
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [counts], timeout: 10), .completed)
        attachScreenshot(named: "bulk-read-feed-and-folder-counts")
        let folder = folderButton(named: "Swift")
        let disclosure = CGVector(dx: app.tables["feeds-list"].frame.maxX - 18, dy: folder.frame.midY)
        app.coordinate(withNormalizedOffset: .zero).withOffset(disclosure).tap()
        let folderCount = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            folder.label.contains("collapsed, 5 unread stories")
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [folderCount], timeout: 5), .completed)
        attachScreenshot(named: "bulk-read-collapsed-folder-count")
        #endif
    }

    func test_storyContextMenuClassic() throws { try checkStoryContextMenu(inlineList: false, theme: "light") }
    func test_storyContextMenuCards() throws { try checkStoryContextMenu(inlineList: true, theme: "medium") }

    func test_storyMenuInLandscapeOpensFeedFromFolder() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Context menus use isolated simulator fixtures")
        #else
        XCUIDevice.shared.orientation = .landscapeLeft
        defer { XCUIDevice.shared.orientation = .portrait }
        app.launchArguments += ["-long_press_story_title", "show_actions", "-newsblur-ui-test-theme", "dark"]
        launch(on: "reader-folder-tech")
        XCTAssertTrue(waitForFixtureStoryTitles())
        let story = app.cells.matching(NSPredicate(format: "identifier BEGINSWITH %@", "story-row-")).firstMatch
        XCTAssertTrue(story.waitForExistence(timeout: 10))
        story.press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Mark as read"].waitForExistence(timeout: 5))
        let menu = app.collectionViews.firstMatch
        XCTAssertTrue(menu.waitForExistence(timeout: 5))
        let openFeed = app.buttons["Open feed"]
        // ReaderUITests.swift scrolls the native menu's virtualized actions in compact landscape height.
        for _ in 0..<3 where !openFeed.isHittable {
            menu.swipeUp()
        }
        XCTAssertTrue(openFeed.isHittable)
        attachScreenshot(named: "story-context-menu-landscape-dark")
        openFeed.tap()
        XCTAssertTrue(app.navigationBars.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Swift Weekly")).firstMatch.waitForExistence(timeout: 10))
        #endif
    }

    func test_storyCustomLongPressStillSavesDirectly() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Context menus use isolated simulator fixtures")
        #else
        let grid = ["-story_titles_position", "titles_in_grid",
                    "-910002:story_titles_position", "titles_in_grid", "-sg_cols", "1"]
        let swipeMenu = ["-enable_story_swipes", "YES", "-story_title_swipe_right", "back",
                         "-story_title_swipe_left", "menu"]
        for options in [[], inlineListArguments, inlineListArguments + swipeMenu, grid] {
            app = XCUIApplication()
            app.launchArguments = ["-long_press_story_title", "save_story"] + options
            launch(on: "reader-feed-swift")
            XCTAssertTrue(waitForFixtureStoryTitles())
            if options == grid { XCTAssertTrue(app.scrollViews["story-titles-scroll"].exists) }
            let story = app.descendants(matching: .any)["story-row-ui-story-swift-1"].firstMatch
            XCTAssertTrue(story.waitForExistence(timeout: 10))
            story.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.4)).press(forDuration: 1.2)
            // FeedDetailCardView.swift exposes the embedded table cell's own value for the native menu.
            let saved = NSPredicate(format: "value CONTAINS %@", "Saved")
            let state = options == inlineListArguments + swipeMenu ? story.descendants(matching: .cell).firstMatch : story
            let savedStory = XCTNSPredicateExpectation(predicate: saved, object: state)
            wait(for: [savedStory], timeout: 5)
            XCTAssertFalse(app.buttons["Share link…"].exists)
            XCTAssertFalse(app.buttons["story-reader-back"].exists, "Saving by long press must leave the story list open")
        }
        #endif
    }

    func test_liveAlphaFeedTrainerStaysOpen() throws {
        try requireLiveSession()
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launchArguments = ["-long_press_feed_title", "show_actions"]
        app.launch()
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 20))
        attachScreenshot(named: "feed-trainer-before-opening")
        let target = try XCTUnwrap(feeds.cells.matching(NSPredicate(format: "identifier MATCHES %@", "feed-row-[0-9]+")).allElementsBoundByIndex.first { $0.isHittable })
        target.press(forDuration: 1.2)
        let train = app.buttons["Train intelligence…"].firstMatch
        XCTAssertTrue(train.waitForExistence(timeout: 5))
        attachScreenshot(named: "feed-trainer-menu")
        train.tap()
        let trainer = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "What do you")).firstMatch
        XCTAssertTrue(trainer.waitForExistence(timeout: 8))
        attachScreenshot(named: "feed-trainer-presented")
        let vanished = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in !trainer.exists }, object: nil)
        vanished.isInverted = true
        XCTAssertEqual(XCTWaiter.wait(for: [vanished], timeout: 3), .completed,
                       "Feed navigation must not dismiss the trainer immediately after it opens")
        attachScreenshot(named: "feed-trainer-settled")
    }

    func test_liveAlphaRowContextMenus() throws {
        try requireLiveSession()
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launchArguments = ["-long_press_feed_title", "show_actions", "-long_press_story_title", "show_actions"]
        app.launch()
        attachScreenshot(named: "claypad-before-context-menus")
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 20))
        let feed = feeds.cells.matching(NSPredicate(format: "identifier MATCHES %@", "feed-row-[0-9]+")).allElementsBoundByIndex.first { $0.isHittable }
        let target = try XCTUnwrap(feed)
        target.press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Rename site…"].waitForExistence(timeout: 5))
        attachScreenshot(named: "claypad-feed-context-menu")
        app.buttons["Rename site…"].tap()
        XCTAssertTrue(app.alerts.firstMatch.waitForExistence(timeout: 5))
        app.alerts.buttons["Cancel"].tap()
        target.tap()
        let story = app.cells.matching(NSPredicate(format: "identifier BEGINSWITH %@", "story-row-")).firstMatch
        let card = app.otherElements.matching(NSPredicate(format: "identifier BEGINSWITH %@", "story-row-")).firstMatch
        let loaded = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in story.exists || card.exists }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [loaded], timeout: 20), .completed)
        let row = story.exists ? story : card
        row.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.4)).press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Share link…"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Train intelligence…"].exists)
        attachScreenshot(named: "claypad-story-context-menu")
        // ReaderUITests.swift dismisses through the header without executing a story action on the live account.
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.04)).tap()
    }

    private func checkStoryContextMenu(inlineList: Bool, theme: String) throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Context menus use isolated simulator fixtures")
        #else
        app.launchArguments += ["-newsblur-ui-test-default-story-menu", "-show_ask_ai", "YES", "-newsblur-ui-test-theme", theme]
        launch(on: "reader-feed-swift", inlineList: inlineList)
        XCTAssertTrue(waitForFixtureStoryTitles())
        let story = storyRow("ui-story-swift-1")
        XCTAssertTrue(story.waitForExistence(timeout: 10))
        story.press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Save story"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["Mark as read"].exists)
        XCTAssertTrue(app.buttons["Share link…"].exists)
        XCTAssertTrue(app.buttons["Share story…"].exists)
        XCTAssertTrue(app.buttons["Share on NewsBlur…"].exists)
        XCTAssertTrue(app.buttons["Train intelligence…"].exists)
        XCTAssertTrue(app.buttons["Ask AI…"].exists)
        XCTAssertFalse(app.buttons["Open feed"].exists, "The current feed does not need an Open feed action")
        attachScreenshot(named: "story-context-menu-\(theme)")
        app.buttons["Save story"].tap()
        XCTAssertTrue(story.waitForExistence(timeout: 5))
        story.press(forDuration: 1.2)
        XCTAssertTrue(app.buttons["Unsave story"].waitForExistence(timeout: 5))
        app.buttons["Unsave story"].tap()
        #endif
    }

    func test_splitFooterSearchAndMenusAcrossRotation() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Footer fixture runs only on the simulator")
        #else
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }
        launch(on: "reader-feed-swift")
        XCTAssertTrue(storyRow("ui-story-swift-1").waitForExistence(timeout: 15),
                      "ReaderUITests.swift requires loaded fixture stories before exercising the footer")
        for orientation in [UIDeviceOrientation.portrait, .landscapeLeft, .portrait] {
            XCUIDevice.shared.orientation = orientation
            let search = app.buttons["Search stories"].firstMatch
            XCTAssertTrue(search.waitForExistence(timeout: 10))
            attachScreenshot(named: "split-footer-\(orientation.rawValue)")
            search.tap()
            XCTAssertTrue(app.textFields.firstMatch.waitForExistence(timeout: 5))
            attachScreenshot(named: "split-footer-search-\(orientation.rawValue)")
            let close = app.buttons["Close search"].firstMatch
            XCTAssertTrue(close.waitForExistence(timeout: 5))
            close.tap()
            let options = app.buttons["Mark Read options"].firstMatch
            options.tap()
            attachScreenshot(named: "split-footer-mark-read-\(orientation.rawValue)")
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).tap()
            XCTAssertTrue(search.wait(for: \.isHittable, toEqual: true, timeout: 5))
        }
        #endif
    }

    func test_relatedSitesCanBeClosedInLandscape() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Fixture discovery test runs only on the simulator")
        #else
        launch(on: "reader-feed-swift")
        defer { XCUIDevice.shared.orientation = .portrait }
        XCUIDevice.shared.orientation = .landscapeLeft
        let button = app.buttons["Related Sites"].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: 10))
        button.tap()
        XCTAssertTrue(app.staticTexts["Related sites"].firstMatch.waitForExistence(timeout: 5))
        attachScreenshot(named: "related-sites-landscape")
        let close = app.buttons["related-sites-close-button"].firstMatch
        XCTAssertTrue(close.waitForExistence(timeout: 3), "Landscape must offer an explicit dismissal control")
        let dialog = app.otherElements["related-sites-dialog"].firstMatch
        XCTAssertTrue(dialog.exists)
        XCTAssertLessThan(dialog.frame.width, app.frame.width - 100)
        close.tap()
        XCTAssertTrue(button.waitForExistence(timeout: 5))
        XCTAssertFalse(close.exists)
        button.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.97, dy: 0.45)).tap()
        XCTAssertFalse(close.exists, "Tapping outside the popover must dismiss it")
        XCUIDevice.shared.orientation = .portrait
        button.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 5))
        XCUIDevice.shared.orientation = .landscapeLeft
        let rotatedSheetReady = XCTNSPredicateExpectation(predicate: NSPredicate { [self] _, _ in
            app.frame.width > app.frame.height && close.isHittable
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [rotatedSheetReady], timeout: 10), .completed,
                       "An already-open portrait sheet must remain dismissible after rotation")
        attachScreenshot(named: "related-sites-portrait-sheet-rotated")
        close.tap()
        XCTAssertFalse(close.exists)
        #endif
    }

    func test_landscapeHeadersUseCompactHeight() throws {
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }
        #if targetEnvironment(simulator)
        launch(on: "reader")
        #else
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        #endif
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 20))
        attachScreenshot(named: "rotation-feed-portrait")
        XCUIDevice.shared.orientation = .landscapeLeft
        let landscapeSettled = XCTNSPredicateExpectation(predicate: NSPredicate { [self] _, _ in
            let bar = app.navigationBars.firstMatch.frame
            return app.frame.width > app.frame.height && bar.width > 500 && bar.height < 80
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [landscapeSettled], timeout: 10), .completed)
        attachScreenshot(named: "rotation-feed-landscape")
        let feedHeader = app.navigationBars.firstMatch.frame
        #if targetEnvironment(simulator)
        let row = feedCell("910001")
        #else
        let row = feeds.cells.matching(NSPredicate(format: "label BEGINSWITH %@", "SiliconANGLE feed,")).firstMatch
        #endif
        XCTAssertTrue(row.waitForExistence(timeout: 10))
        row.tap()
        let stories = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(stories.waitForExistence(timeout: 15))
        attachScreenshot(named: "rotation-stories-landscape")
        let storyHeader = app.navigationBars.firstMatch.frame
        XCTAssertTrue(stories.cells.firstMatch.waitForExistence(timeout: 10))
        stories.cells.firstMatch.tap()
        XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 15))
        attachScreenshot(named: "rotation-reader-landscape-before-scrolling")
        let geometry = XCTAttachment(string: "feed=\(feedHeader) stories=\(storyHeader)\n\(app.debugDescription)")
        geometry.name = "landscape-header-geometry"
        geometry.lifetime = .keepAlways
        add(geometry)
        XCTAssertLessThanOrEqual(feedHeader.maxY, 44.5)
        XCTAssertLessThanOrEqual(storyHeader.maxY, 44.5)
        for expectedList in [stories, feeds] {
            // ReaderUITests.swift starts at the actual screen edge; a percentage becomes 9.6pt in landscape and can miss UIKit's edge recognizer.
            let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.45))
                .withOffset(CGVector(dx: 2, dy: 0))
            let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.45))
            start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0)
            XCTAssertTrue(expectedList.waitForExistence(timeout: 5))
            XCTAssertTrue(expectedList.isHittable)
        }
        attachScreenshot(named: "landscape-after-swipe-back")
        XCUIDevice.shared.orientation = .portrait
        let portraitSettled = XCTNSPredicateExpectation(predicate: NSPredicate { [self] _, _ in
            app.frame.height > app.frame.width && app.navigationBars.firstMatch.frame.height >= 50
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [portraitSettled], timeout: 10), .completed)
        attachScreenshot(named: "portrait-header-restored")
    }

    func test_liveAlphaLandscapeFooterAndSearch() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires NB Alpha on the physical iPhone")
        #else
        // ReaderUITests.swift checks rotation against the signed-in account without resetting preferences.
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launch()
        defer { XCUIDevice.shared.orientation = .portrait }
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 20))
        let row = feeds.cells.matching(NSPredicate(format: "label BEGINSWITH %@", "SiliconANGLE feed,")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 10))
        row.tap()
        XCTAssertTrue(app.tables["story-titles-list"].firstMatch.waitForExistence(timeout: 15))
        XCUIDevice.shared.orientation = .landscapeLeft
        let search = app.buttons["SEARCH"].firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 10), app.debugDescription)
        XCTAssertGreaterThan(app.frame.width, app.frame.height)
        attachScreenshot(named: "live-alpha-centered-landscape-footer")
        search.tap()
        let field = app.textFields["Search stories"].firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 5), app.debugDescription)
        XCTAssertLessThan(field.frame.width, app.frame.width - 100)
        attachScreenshot(named: "live-alpha-matching-landscape-search")
        #endif
    }

    func test_liveAlphaCompletedSwipeBackKeepsIntelligenceLabels() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Requires NB Alpha on the physical iPhone")
        #else
        // ReaderUITests.swift launches the real signed-in account without fixture or preference-reset arguments.
        app = XCUIApplication(bundleIdentifier: "com.newsblur.NB-Alpha")
        app.launchArguments = ["-newsblur-toolbar-transition-probe"]
        app.launch()
        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 20), app.debugDescription)
        let row = feeds.cells.matching(NSPredicate(format: "label BEGINSWITH %@", "SiliconANGLE feed,")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 10), app.debugDescription)
        row.tap()
        let stories = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(stories.waitForExistence(timeout: 15), app.debugDescription)
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.01, dy: 0.45))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.45))
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0)
        let toolbar = app.toolbars["feed-list-toolbar"]
        XCTAssertTrue(toolbar.waitForExistence(timeout: 10))
        let trace = try XCTUnwrap(toolbar.value as? String)
        let data = try XCTUnwrap(trace.data(using: .utf8))
        let samples = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [[String: Double]])
        XCTAssertFalse(samples.isEmpty, "Must observe the actual interactive transition")
        let attachment = XCTAttachment(string: trace)
        attachment.name = "interactive-back-toolbar-geometry"
        attachment.lifetime = .keepAlways
        add(attachment)
        let viewportWidth = app.frame.width
        for sample in samples {
            XCTAssertEqual(sample["unread"] ?? 0, 68, accuracy: 0.5, "Labels changed during native swipe Back: \(trace)")
            XCTAssertEqual(sample["toolbar"] ?? 0, viewportWidth, accuracy: 0.5,
                           "Toolbar width changed during native swipe Back: \(trace)")
        }
        attachScreenshot(named: "live-alpha-after-interactive-back")
        #endif
    }

    func test_readerLaunchShowsFixtureFoldersAndFeeds() {
        launch(on: "reader")

        let feedsList = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feedsList.waitForExistence(timeout: 10))
        XCTAssertTrue(reveal(folderButton(named: "All Site Stories"), in: feedsList))
        XCTAssertTrue(reveal(folderButton(named: "Tech"), in: feedsList))
        XCTAssertTrue(reveal(folderButton(named: "Culture"), in: feedsList))
        XCTAssertTrue(reveal(feedCell("910001"), in: feedsList))
        XCTAssertTrue(reveal(feedCell("910002"), in: feedsList))
        XCTAssertTrue(reveal(feedCell("910003"), in: feedsList))
    }

    private func openShortFixtureStory() {
        launch(on: "reader-feed-swift")
        let row = storyCell("ui-story-swift-3")
        XCTAssertTrue(row.waitForExistence(timeout: 10))
        tapElementCenter(row)
    }

    func test_manualStoryFooterTogglesReadStateInPlace() {
        app.launchArguments += ["-default_mark_read_filter", "manually", "-show_sideoption_train", "YES"]
        openShortFixtureStory()
        let links = app.webViews.links
        let train = links["Train"].firstMatch
        XCTAssertTrue(train.waitForExistence(timeout: 15))
        if !train.isHittable { app.webViews.firstMatch.swipeUp() }
        attachScreenshot(named: "manual-story-footer")
        let markRead = links["Mark Read"].firstMatch
        let markUnread = links["Mark Unread"].firstMatch
        XCTAssertTrue(markRead.waitForExistence(timeout: 3))
        XCTAssertLessThan(markRead.frame.midX, train.frame.midX)
        XCTAssertEqual(markRead.frame.midY, train.frame.midY, accuracy: 2)

        markRead.tap()
        XCTAssertTrue(markUnread.waitForExistence(timeout: 5))
        attachScreenshot(named: "manual-story-footer-marked-read")
        markUnread.tap()
        XCTAssertTrue(markRead.waitForExistence(timeout: 5))
    }

    func test_manualReadRemainsAvailableWhenOtherStoryActionsAreHidden() {
        app.launchArguments += [
            "-default_mark_read_filter", "manually", "-show_sideoption_train", "NO",
            "-show_sideoption_share", "NO", "-show_sideoption_save", "NO",
            "-show_ask_ai", "NO", "-show_sideoption_listen", "NO",
        ]
        openShortFixtureStory()
        let links = app.webViews.links
        let markRead = links["Mark Read"].firstMatch
        XCTAssertTrue(markRead.waitForExistence(timeout: 15))
        XCTAssertFalse(links["Train"].firstMatch.exists)
        markRead.tap()
        XCTAssertTrue(links["Mark Unread"].firstMatch.waitForExistence(timeout: 5))
    }

    func test_automaticMarkingOmitsTheStoryFooterToggle() {
        app.launchArguments += ["-default_mark_read_filter", "selection", "-show_sideoption_train", "YES"]
        launch(on: "reader-story-swift-1")
        let links = app.webViews.links
        XCTAssertTrue(links["Train"].firstMatch.waitForExistence(timeout: 15))
        XCTAssertFalse(links["Mark Read"].firstMatch.exists)
        XCTAssertFalse(links["Mark Unread"].firstMatch.exists)
    }

    func test_sharingKeepsTheStoryInTheFocusedList() {
        app.launchArguments += ["-newsblur-ui-test-share-focus"]
        launch(on: "reader-story-swift-1")
        let story = waitForSwiftArticle(titled: "Swift Fixture Story One")
        let shareLink = story.links["Share"].firstMatch
        XCTAssertTrue(shareLink.waitForExistence(timeout: fixtureLoadTimeout), app.debugDescription)
        // ReaderUITests.swift scrolls the article before tapping. XCTest's automatic scroll
        // can aim below the Share link while the reader toolbar is moving.
        for _ in 0..<20 {
            if app.frame.contains(shareLink.frame) && shareLink.isHittable { break }
            story.swipeUp(velocity: .fast)
        }
        guard waitForStableVisibleFrame(of: shareLink) != nil else { return }
        shareLink.tap()
        let submit = app.buttons["Share"].firstMatch
        XCTAssertTrue(submit.waitForExistence(timeout: 5), app.debugDescription)
        submit.tap()
        XCTAssertTrue(app.webViews.links["Shared"].firstMatch.waitForExistence(timeout: 10), app.debugDescription)
        attachScreenshot(named: "shared-story-still-in-reader")
        story.swipeDown()
        let back = app.buttons.containing(.staticText, identifier: "Swift Weekly").firstMatch
        XCTAssertTrue(back.waitForExistence(timeout: 5), app.debugDescription)
        back.tap()
        let sharedRow = app.tables["story-titles-list"].cells["story-row-ui-story-swift-1"]
        XCTAssertTrue(sharedRow.waitForExistence(timeout: 5))
        XCTAssertTrue(sharedRow.isHittable)
        attachScreenshot(named: "shared-story-remains-in-focus")
    }

    func test_focusedRiverLoadsFollowingPagesWithoutScrolling() {
        app.launchArguments += ["-newsblur-ui-test-focused-pagination"]
        launch(on: "reader-folder-tech")
        let table = app.tables["story-titles-list"]
        XCTAssertTrue(table.waitForExistence(timeout: 10))
        XCTAssertTrue(table.cells["story-row-ui-focus-3-0"].waitForExistence(timeout: 15), app.debugDescription)
        XCTAssertTrue(table.cells["story-row-ui-focus-1-0"].exists)
        XCTAssertTrue(table.cells["story-row-ui-focus-2-0"].exists)
        XCTAssertFalse(table.cells["story-row-ui-focus-1-1"].exists)
        attachScreenshot(named: "focus-pages-load-without-scrolling")
    }

    func test_feedToolbarKeepsPrimaryControlsVisibleAndOrdered() {
        launch(on: "reader")
        let toolbar = app.toolbars["feed-list-toolbar"]
        let addButton = app.buttons["feed-list-add"]
        let settings = app.buttons["feed-list-settings"]
        let filter = app.segmentedControls["feed-list-intelligence"]
        XCTAssertTrue(filter.waitForExistence(timeout: 10))
        let feedsList = app.tables["feeds-list"].firstMatch
        let outerInset: CGFloat
        if #available(iOS 27.0, *) {
            outerInset = 0
        } else {
            outerInset = 8
        }
        XCTAssertEqual(toolbar.frame.minX - feedsList.frame.minX, outerInset, accuracy: 1)
        XCTAssertEqual(feedsList.frame.maxX - toolbar.frame.maxX, outerInset, accuracy: 1)
        XCTAssertTrue(addButton.isHittable)
        XCTAssertTrue(settings.isHittable)
        XCTAssertEqual(filter.buttons.count, 4)
        for button in filter.buttons.allElementsBoundByIndex {
            XCTAssertTrue(button.isHittable, "Every intelligence filter must remain directly available")
        }
        XCTAssertLessThanOrEqual(addButton.frame.maxX, filter.frame.minX)
        XCTAssertLessThanOrEqual(filter.frame.maxX, settings.frame.minX)
        XCTAssertLessThan(addButton.frame.minX - toolbar.frame.minX, 30)
        XCTAssertLessThan(toolbar.frame.maxX - settings.frame.maxX, 30)
        attachScreenshot(named: "feed-toolbar-primary-controls")
        addButton.tap()
        XCTAssertTrue(app.textFields["add-site-url-field"].waitForExistence(timeout: 5))
    }

    func test_readerScenarioWaitsForDelayedFeedFixture() {
        app.launchArguments = ["-newsblur-ui-test-feed-delay", "3"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        XCTAssertTrue(storyRow("ui-story-swift-1").waitForExistence(timeout: 5))
        attachScreenshot(named: "delayed-feed-fixture-requested-story-list")
    }

    func test_fixtureStoryMutationsDoNotSurviveRelaunch() {
        for inlineList in [false, true] {
            launchSwipes(inlineList: inlineList, right: "save", left: "read")
            assertFirstStoryState("Unread, Unsaved")
            swipeFirstStory(right: true)
            assertFirstStoryState("Unread, Saved")
            swipeFirstStory(right: false)
            assertFirstStoryState("Read, Saved")
            attachScreenshot(named: "fixture-before-relaunch-\(inlineList)")

            app.terminate()
            launchSwipes(inlineList: inlineList, right: "save", left: "read")
            assertFirstStoryState("Unread, Unsaved")
            attachScreenshot(named: "fixture-after-relaunch-\(inlineList)")
        }
    }

    private func showPreference(_ element: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        let scroll = app.scrollViews.firstMatch
        XCTAssertTrue(scroll.waitForExistence(timeout: 10), file: file, line: line)
        let viewport = scroll.frame
        // PreferencesView.swift loads sections lazily. Drag half a viewport at a time without flinging past a section.
        let top = scroll.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.25))
        let bottom = scroll.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.75))
        for _ in 0..<18 {
            var up = true
            if element.exists {
                let frame = element.frame
                if frame.minY >= viewport.minY && frame.maxY <= viewport.maxY && element.isHittable { return }
                up = frame.midY > viewport.midY
            }
            let start = up ? bottom : top
            start.press(forDuration: 0.05, thenDragTo: up ? top : bottom, withVelocity: .slow, thenHoldForDuration: 0.2)
        }
        XCTAssertTrue(element.isHittable, file: file, line: line)
    }

    func test_gesturePreferencesCollapseIndependentlyAndKeepSelections() {
        app.launchArguments = ["-newsblur-ui-test-reset-gestures", "-newsblur-ui-test-animations"]
        launch(on: "preferences")
        let feedToggle = app.switches["enable_feed_swipes"]
        let storyToggle = app.switches["enable_story_swipes"]
        let feedLeft = app.buttons["feed_title_swipe_left"]
        let storyLeft = app.buttons["story_title_swipe_left"]
        let storyRight = app.buttons["story_title_swipe_right"]
        showPreference(storyRight)
        XCTAssertTrue(storyLeft.label.contains("Read / unread"))
        XCTAssertTrue(storyRight.label.contains("Back to feeds"))
        XCTAssertTrue(app.buttons["long_press_story_title"].label.contains("Share"))
        storyRight.tap()
        app.buttons["Save / unsave"].tap()
        showPreference(feedToggle)
        feedToggle.tap()
        XCTAssertFalse(feedLeft.exists)
        XCTAssertFalse(app.buttons["feed_title_swipe_right"].exists)
        XCTAssertTrue(storyRight.exists)
        XCTAssertTrue(app.buttons["long_press_feed_title"].exists)
        showPreference(storyToggle)
        storyToggle.tap()
        XCTAssertFalse(storyRight.exists)
        XCTAssertFalse(app.buttons["story_title_swipe_left"].exists)
        XCTAssertTrue(app.buttons["long_press_story_title"].exists)
        attachScreenshot(named: "gesture-groups-swipes-off")
        storyToggle.tap()
        XCTAssertTrue(storyRight.waitForExistence(timeout: 3))
        XCTAssertTrue(storyRight.label.contains("Save / unsave"))
        XCTAssertFalse(feedLeft.exists)
        showPreference(feedToggle)
        feedToggle.tap()
        XCTAssertTrue(feedLeft.waitForExistence(timeout: 3))
        attachScreenshot(named: "gesture-groups-swipes-on")
    }

    func test_reduceMotionPreferencePersistsAcrossRelaunch() {
        // ReaderUITests.swift protects the actual switch binding and persistence, beyond ReaderMotion's animation policy.
        if UIDevice.current.userInterfaceIdiom == .pad { XCUIDevice.shared.orientation = .landscapeLeft }
        func showToggle() -> XCUIElement {
            app.launchArguments = ["-newsblur-ui-test-animations"]
            launch(on: "preferences")
            let toggle = app.switches["reduce_motion"]
            showPreference(toggle)
            return toggle
        }
        let toggle = showToggle()
        let original = toggle.value as? String
        attachScreenshot(named: "reduce-motion-original")
        toggle.tap()
        let changed = toggle.value as? String
        XCTAssertNotEqual(changed, original)
        attachScreenshot(named: "reduce-motion-toggled")
        app.terminate()
        let restored = showToggle()
        XCTAssertEqual(restored.value as? String, changed)
        attachScreenshot(named: "reduce-motion-after-relaunch")
        restored.tap()
        XCTAssertEqual(restored.value as? String, original)
    }

    func test_feedSwipeDirectionsWorkWithStorySwipesDisabled() {
        for right in [false, true] {
            app = XCUIApplication()
            app.launchArguments = ["-enable_feed_swipes", "YES", "-enable_story_swipes", "NO",
                                   "-feed_title_swipe_left", right ? "notifications" : "read",
                                   "-feed_title_swipe_right", right ? "read" : "notifications",
                                   "-show_feeds_after_being_read", "YES", "-newsblur-ui-test-animations"]
            launch(on: "reader")
            let row = feedCell("910002")
            guard let frame = waitForStableVisibleFrame(of: row) else { return }
            XCTAssertTrue(row.label.contains("4 unread stories"))
            swipeRow(in: frame, right: right)
            expectation(for: NSPredicate(format: "label == %@", "Swift Weekly feed"), evaluatedWith: row)
            waitForExpectations(timeout: 10)
        }
    }

    func test_disabledFeedSwipesLeaveStorySwipesEnabled() {
        app.launchArguments = ["-enable_feed_swipes", "NO", "-enable_story_swipes", "YES",
                               "-story_title_swipe_right", "save", "-story_title_swipe_left", "read",
                               "-newsblur-ui-test-animations"]
        launch(on: "reader")
        let row = feedCell("910002")
        let origin = app.coordinate(withNormalizedOffset: .zero)
        for right in [false, true] {
            guard let frame = waitForStableVisibleFrame(of: row) else { return }
            swipeRow(in: frame, right: right)
            XCTAssertTrue(row.label.contains("4 unread stories"))
        }
        guard let frame = waitForStableVisibleFrame(of: row) else { return }
        origin.withOffset(CGVector(dx: frame.midX, dy: frame.midY)).tap()
        XCTAssertTrue(waitForFixtureStoryTitles())
        swipeFirstStory(right: true)
        assertFirstStoryState("Unread, Saved")
    }

    func test_disabledStorySwipesKeepEdgeBack() { verifyDisabledStorySwipes(inlineList: false) }
    func test_inlineListDisabledStorySwipesKeepEdgeBack() { verifyDisabledStorySwipes(inlineList: true) }

    private func verifyDisabledStorySwipes(inlineList: Bool) {
        app.launchArguments = ["-enable_feed_swipes", "YES", "-enable_story_swipes", "NO",
                               "-story_title_swipe_right", "back", "-story_title_swipe_left", "save",
                               "-newsblur-ui-test-animations"]
        launch(on: "reader-feed-swift", inlineList: inlineList)
        XCTAssertTrue(waitForFixtureStoryTitles())
        swipeFirstStory(right: true, navigateBack: true)
        XCTAssertTrue(isVisibleOnScreen(fixtureStorySurface()))
        swipeFirstStory(right: false)
        XCTAssertTrue(isVisibleOnScreen(fixtureStorySurface()))
        swipeFirstStory(right: true, navigateBack: true, fromEdge: true)
        XCTAssertTrue(app.tables["feeds-list"].firstMatch.waitForExistence(timeout: 10))
    }

    func test_classicTitlesKeepEdgeSwipeBack() {
        verifyStoryListSwipeBack(classic: true, inlineList: false)
    }

    func test_classicInlineListKeepsEdgeSwipeBack() {
        verifyStoryListSwipeBack(classic: true, inlineList: true)
    }

    func test_currentTitlesKeepFullScreenSwipeBack() {
        verifyStoryListSwipeBack(classic: false, inlineList: false)
    }

    func test_currentInlineListKeepsFullScreenSwipeBack() {
        verifyStoryListSwipeBack(classic: false, inlineList: true)
    }

    func test_defaultStorySwipesToggleReadAndReturnToFeeds() {
        verifyDefaultStorySwipes(inlineList: false)
    }

    func test_defaultInlineListStorySwipesToggleReadAndReturnToFeeds() {
        verifyDefaultStorySwipes(inlineList: true)
    }

    private func verifyDefaultStorySwipes(inlineList: Bool) {
        app.launchArguments = ["-newsblur-ui-test-reset-gestures", "-newsblur-ui-test-animations",
                               "-default_feed_read_filter", "all", "-910002:read_filter", "all"]
        launch(on: "reader-feed-swift", inlineList: inlineList)
        XCTAssertTrue(waitForFixtureStoryTitles())
        let row = inlineList ? storyRow("ui-story-swift-1") : storyCell("ui-story-swift-1")
        guard waitForStableVisibleFrame(of: row) != nil else { return }
        let initialState = row.value as? String ?? ""
        XCTAssertTrue(initialState == "Read, Unsaved" || initialState == "Unread, Unsaved")
        let toggledState = initialState == "Read, Unsaved" ? "Unread, Unsaved" : "Read, Unsaved"
        // ReaderUITests.swift uses native row swipes because a delayed press-and-drag can open the article.
        row.swipeLeft(velocity: .slow)
        assertFirstStoryState(toggledState)
        attachScreenshot(named: inlineList ? "default-inline-list-left-read" : "default-left-read")
        row.swipeLeft(velocity: .slow)
        assertFirstStoryState(initialState)

        if inlineList {
            swipeFirstStory(right: true, navigateBack: true)
        } else {
            row.swipeRight(velocity: .slow)
        }
        XCTAssertTrue(app.tables["feeds-list"].firstMatch.waitForExistence(timeout: 10))
    }

    func test_classicStoryActionsAreReversible() {
        verifyClassicActions(inlineList: false)
    }

    func test_classicInlineListStoryActionsAreReversible() {
        verifyClassicActions(inlineList: true)
    }

    func test_reversedStorySwipeActions() {
        verifyClassicActions(inlineList: false, reversed: true)
    }

    func test_reversedInlineListStorySwipeActions() {
        verifyClassicActions(inlineList: true, reversed: true)
    }

    func test_saveSwipeWithLeftMenu() { verifySwipeMenu(inlineList: false, rightMenu: false) }
    func test_inlineListSaveSwipeWithLeftMenu() { verifySwipeMenu(inlineList: true, rightMenu: false) }
    func test_rightMenuWithReadSwipe() { verifySwipeMenu(inlineList: false, rightMenu: true) }
    func test_inlineListRightMenuWithReadSwipe() { verifySwipeMenu(inlineList: true, rightMenu: true) }
    func test_inlineListSwipeMenuIconsStayCompact() {
        launchSwipes(inlineList: true, right: "menu", left: "read")
        swipeFirstStory(right: true)
        XCTAssertTrue(app.buttons["Save"].firstMatch.waitForExistence(timeout: 10))
        attachScreenshot(named: "inline-list-swipe-menu-icon-sizes")
        let hierarchy = XCTAttachment(string: app.debugDescription)
        hierarchy.lifetime = .keepAlways
        add(hierarchy)
        for name in ["indicator-unread", "saved-stories", "email"] {
            let icon = app.images[name].firstMatch
            XCTAssertTrue(icon.exists, "Missing swipe icon \(name)")
            XCTAssertGreaterThan(icon.frame.width, 0)
            XCTAssertLessThanOrEqual(icon.frame.width, 18)
            XCTAssertLessThanOrEqual(icon.frame.height, 18)
        }
    }
    func test_shareSwipes() { verifyShareSwipes(inlineList: false) }
    func test_inlineListShareSwipes() { verifyShareSwipes(inlineList: true) }
    func test_leftSwipeBack() { verifyConfiguredBack(inlineList: false, leftBack: true) }
    func test_inlineListLeftSwipeBack() { verifyConfiguredBack(inlineList: true, leftBack: true) }
    func test_rightSwipeBackWithLeftAction() { verifyConfiguredBack(inlineList: false, leftBack: false) }
    func test_inlineListRightSwipeBackWithLeftAction() { verifyConfiguredBack(inlineList: true, leftBack: false) }

    private func launchSwipes(inlineList: Bool, right: String, left: String) {
        app = XCUIApplication()
        app.launchArguments = ["-story_title_swipe_right", right, "-story_title_swipe_left", left,
                               "-enable_story_swipes", "YES", "-newsblur-ui-test-animations",
                               "-default_feed_read_filter", "all", "-910002:read_filter", "all"]
        launch(on: "reader-feed-swift", inlineList: inlineList)
        XCTAssertTrue(waitForFixtureStoryTitles())
    }

    private func swipeFirstStory(right: Bool, navigateBack: Bool = false, fromEdge: Bool = false) {
        guard let frame = waitForStableVisibleFrame(of: storyRow("ui-story-swift-1")) else { return }
        if navigateBack && right {
            // FeedDetailCardView.swift can expose just the story text. UIKit measures a pop across the viewport.
            let viewport = app.frame
            let y = (frame.midY - viewport.minY) / viewport.height
            let startX = fromEdge ? 2 / viewport.width : 0.2
            let start = app.coordinate(withNormalizedOffset: CGVector(dx: startX, dy: y))
            let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.9, dy: y))
            // ReaderUITests.swift lets the interactive pop reach its endpoint before releasing.
            start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.2)
        } else {
            swipeRow(in: frame, right: right, distanceFraction: navigateBack ? 0.70 : 0.45)
        }
    }

    private func swipeRow(in frame: CGRect, right: Bool, distanceFraction: CGFloat = 0.45) {
        let origin = app.coordinate(withNormalizedOffset: .zero)
        let startX = frame.minX + frame.width * (right ? 0.18 : 0.82)
        let distance = frame.width * distanceFraction
        let start = origin.withOffset(CGVector(dx: startX, dy: frame.midY))
        let end = start.withOffset(CGVector(dx: right ? distance : -distance, dy: 0))
        // MCSwipeTableViewCell.m commits the last pan change it received before release.
        // Hold inside the first action's range so a busy simulator can deliver that change.
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.2)
    }

    private func assertFirstStoryState(_ value: String) {
        let predicate = NSPredicate(format: "identifier == %@ AND value == %@", "story-row-ui-story-swift-1", value)
        let row = app.descendants(matching: .any).matching(predicate).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 10), "Expected first story state: \(value)")
    }

    private func verifySwipeMenu(inlineList: Bool, rightMenu: Bool) {
        launchSwipes(inlineList: inlineList, right: rightMenu ? "menu" : "save", left: rightMenu ? "read" : "menu")
        if !rightMenu {
            swipeFirstStory(right: true)
            assertFirstStoryState("Unread, Saved")
        }
        swipeFirstStory(right: rightMenu)
        let save = app.buttons[rightMenu ? "Save" : "Unsave"].firstMatch
        XCTAssertTrue(save.waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["Share"].firstMatch.exists)
        XCTAssertTrue(app.buttons["Mark Read"].firstMatch.exists)
        save.tap()
        assertFirstStoryState(rightMenu ? "Unread, Saved" : "Unread, Unsaved")
        XCTAssertTrue(isVisibleOnScreen(fixtureStorySurface()))
    }

    private func swipeDirectAction(inlineList: Bool, right: Bool) {
        // StoryTitleSwipePreference.swift accepts a full swipe for direct actions.
        // MCSwipeTableViewCell.m needs a bounded drag to avoid its second action.
        guard inlineList else {
            swipeFirstStory(right: right)
            return
        }
        let row = storyRow("ui-story-swift-1")
        guard waitForStableVisibleFrame(of: row) != nil else { return }
        if right {
            row.swipeRight(velocity: .slow)
        } else {
            row.swipeLeft(velocity: .slow)
        }
    }

    private func verifyShareSwipes(inlineList: Bool) {
        for right in [true, false] {
            launchSwipes(inlineList: inlineList, right: right ? "share" : "back", left: right ? "menu" : "share")
            swipeDirectAction(inlineList: inlineList, right: right)
            // ReaderUITests.swift accepts the system share sheet's activity cell accessibility type.
            let copyLink = app.descendants(matching: .any)["Copy Link"].firstMatch
            XCTAssertTrue(copyLink.waitForExistence(timeout: 8), app.debugDescription)
            attachScreenshot(named: right ? "swipe-right-share" : "swipe-left-share")
            if right {
                // ReaderUITests.swift dismisses the system sheet before relaunching with the opposite mapping.
                app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.25)).tap()
                XCTAssertTrue(copyLink.waitForNonExistence(timeout: 8))
            }
        }
    }

    private func verifyConfiguredBack(inlineList: Bool, leftBack: Bool) {
        launchSwipes(inlineList: inlineList, right: leftBack ? "save" : "back", left: leftBack ? "back" : "save")
        attachScreenshot(named: "configured-back-before")
        swipeFirstStory(right: !leftBack, navigateBack: true)
        attachScreenshot(named: "configured-back-after")
        XCTAssertTrue(app.tables["feeds-list"].firstMatch.waitForExistence(timeout: 10))
    }

    private func verifyClassicActions(inlineList: Bool, reversed: Bool = false) {
        launchSwipes(inlineList: inlineList, right: reversed ? "read" : "save", left: reversed ? "save" : "read")
        let row = storyRow("ui-story-swift-1")
        guard let rowFrame = waitForStableVisibleFrame(of: row) else { return }
        assertFirstStoryState("Unread, Unsaved")
        func rowImageData() -> Data {
            let image = app.screenshot().image
            let scale = CGFloat(image.cgImage!.width) / app.frame.width
            let crop = rowFrame.applying(CGAffineTransform(scaleX: scale, y: scale)).integral
            return UIImage(cgImage: image.cgImage!.cropping(to: crop)!).pngData()!
        }
        let initialRowImage = inlineList ? rowImageData() : nil
        swipeDirectAction(inlineList: inlineList, right: !reversed)
        assertFirstStoryState("Unread, Saved")
        attachScreenshot(named: inlineList ? "inline-list-classic-saved" : "classic-saved")
        if let initialRowImage {
            XCTAssertNotEqual(rowImageData(), initialRowImage, "ReaderUITests.swift requires a visible saved indicator")
        }
        swipeDirectAction(inlineList: inlineList, right: !reversed)
        assertFirstStoryState("Unread, Unsaved")
        if let initialRowImage {
            XCTAssertEqual(rowImageData(), initialRowImage, "ReaderUITests.swift requires the saved indicator to disappear")
        }
        swipeDirectAction(inlineList: inlineList, right: reversed)
        assertFirstStoryState("Read, Unsaved")
        attachScreenshot(named: inlineList ? "inline-list-classic-read" : "classic-read")
        if let initialRowImage {
            XCTAssertNotEqual(rowImageData(), initialRowImage, "ReaderUITests.swift requires visible read-state dimming")
        }
        swipeDirectAction(inlineList: inlineList, right: reversed)
        assertFirstStoryState("Unread, Unsaved")
        if let initialRowImage {
            XCTAssertEqual(rowImageData(), initialRowImage, "ReaderUITests.swift requires unread appearance to return")
        }
        swipeRow(in: rowFrame, right: true, distanceFraction: 0.09)
        assertFirstStoryState("Unread, Unsaved")
        XCTAssertTrue(isVisibleOnScreen(fixtureStorySurface()))
        tapElementCenter(row)
        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
    }

    private func verifyStoryListSwipeBack(classic: Bool, inlineList: Bool) {
        app.launchArguments += ["-story_title_swipe_right", classic ? "save" : "back",
                                "-story_title_swipe_left", classic ? "read" : "menu",
                                "-enable_story_swipes", "YES", "-newsblur-ui-test-animations"]
        launch(on: "reader-feed-swift", inlineList: inlineList)
        XCTAssertTrue(waitForFixtureStoryTitles())
        attachScreenshot(named: classic ? "classic-before-edge-back" : "current-before-swipe-back")
        swipeFirstStory(right: true, navigateBack: true, fromEdge: classic)
        XCTAssertTrue(app.tables["feeds-list"].firstMatch.waitForExistence(timeout: 10))
        attachScreenshot(named: classic ? "classic-after-edge-back" : "current-after-swipe-back")
    }

    func test_goodReadsAppearsAtBottomAndLoadsTrendingStories() {
        launch(on: "reader-good-reads")

        let feedsList = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feedsList.waitForExistence(timeout: 10))

        let goodReadsFolder = folderButton(named: "Good Reads")
        XCTAssertTrue(reveal(goodReadsFolder, in: feedsList))
        attachScreenshot(named: "good-reads-feed-list")
        tapElementCenter(goodReadsFolder)

        let storyList = app.tables["story-titles-list"]
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))
        XCTAssertTrue(storyRow("ui-story-good-reads-1").waitForExistence(timeout: 10))
    }

    func test_selectingFolderLoadsRiverStories() {
        launch(on: "reader")

        let feedsList = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feedsList.waitForExistence(timeout: 10))

        // FolderTitleView.m's live button is inside the header. The table can also expose a stale direct copy.
        let cultureFolder = feedsList.otherElements.buttons.matching(identifier: "folder-header-culture").firstMatch
        guard let folderFrame = waitForStableVisibleFrame(of: cultureFolder) else { return }
        XCTAssertTrue(cultureFolder.wait(for: \.isHittable, toEqual: true, timeout: 10),
                      "Culture folder header must be tappable")
        app.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: folderFrame.midX, dy: folderFrame.midY)).tap()

        let storyList = app.tables["story-titles-list"]
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))
        let firstStory = storyList.cells.element(boundBy: 0)
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10))

        tapElementCenter(firstStory)

        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Design Notes Keeps Another Folder Alive")
    }

    func test_readerOpensBeforeDelayedArticleThenRevealsContent() {
        app.launchArguments += ["-newsblur-ui-test-delayed-story-ready", "-newsblur-ui-test-animations",
                                "-newsblur-ui-test-theme", "medium"]
        launch(on: "reader-feed-swift")
        let storyList = fixtureStorySurface()
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))
        attachScreenshot(named: "reader-before-opening")
        tapElementCenter(storyCells(in: storyList).element(boundBy: 0))

        XCTAssertTrue(currentStoryProbe().waitForExistence(timeout: 2), "Reader controls must not wait for article readiness")
        XCTAssertEqual(currentStoryProbe().label, "Swift Fixture Story One")
        // ReaderUITests.swift checks the current hierarchy. Resolving a missing firstMatch retries
        // until the fixture's delayed DOM notification, by which point the article should be visible.
        XCTAssertFalse(app.webViews.allElementsBoundByIndex.contains(where: \.isHittable),
                       "Unfinished article must remain hidden")
        attachScreenshot(named: "reader-open-while-article-prepares")
        expectation(for: NSPredicate(format: "hittable == YES"), evaluatedWith: app.webViews.firstMatch)
        waitForExpectations(timeout: 10)
        attachScreenshot(named: "reader-after-article-fades-in")
    }

    func test_selectingFeedLoadsStoriesAndOpeningStoryShowsDetail() {
        launch(on: "reader-feed-swift")

        let storyList = fixtureStorySurface()
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))

        let firstStory = storyCells(in: storyList).element(boundBy: 0)
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10))
        tapElementCenter(firstStory)

        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
    }

    func test_iPadKeyboardDownOpensFirstStoryFromStoryList() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Keyboard regression uses isolated simulator stories")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires the iPad split reader") }
        app.launchArguments += ["-newsblur-ui-test-theme", "sepia", "-feed_opening", "list"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        XCTAssertTrue(storyRow("ui-story-swift-1").waitForExistence(timeout: 15))
        XCTAssertEqual(currentStoryProbe().label, "No story selected", "The list-only preference must leave the reader empty before the first key")
        attachScreenshot(named: "ipad-keyboard-before-first-story")
        // ReaderUITests.swift sends actual hardware-key events while the feed selection still owns focus.
        app.typeKey(XCUIKeyboardKey.downArrow.rawValue, modifierFlags: [])
        let openedFirstStory = waitForLabel("Swift Fixture Story One", on: currentStoryProbe())
        if !openedFirstStory {
            print("KEYBOARD_FIRST_STORY_FAILURE \(app.debugDescription)")
            let screenshotPath = NSTemporaryDirectory() + "newsblur-keyboard-first-story-failure.png"
            try app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: screenshotPath))
            print("KEYBOARD_FIRST_STORY_SCREENSHOT \(screenshotPath)")
        }
        XCTAssertTrue(openedFirstStory)
        attachScreenshot(named: "ipad-keyboard-first-story")
        #endif
    }

    func test_iPadKeyboardArrowsNavigateStoriesAndSSavesAndUnsaves() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Keyboard regression uses isolated simulator stories")
        #else
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("Requires the iPad split reader") }
        app.launchArguments += ["-newsblur-ui-test-theme", "sepia"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        XCTAssertTrue(storyRow("ui-story-swift-1").waitForExistence(timeout: 15))
        tapElementCenter(storyRow("ui-story-swift-1"))
        expectation(for: NSPredicate(format: "label == %@", "Swift Fixture Story One"), evaluatedWith: currentStoryProbe())
        waitForExpectations(timeout: 10)
        app.typeKey(XCUIKeyboardKey.downArrow.rawValue, modifierFlags: [])
        expectation(for: NSPredicate(format: "label == %@", "Swift Fixture Story Two"), evaluatedWith: currentStoryProbe())
        waitForExpectations(timeout: 10)
        app.typeKey(XCUIKeyboardKey.upArrow.rawValue, modifierFlags: [])
        expectation(for: NSPredicate(format: "label == %@", "Swift Fixture Story One"), evaluatedWith: currentStoryProbe())
        waitForExpectations(timeout: 10)
        app.typeKey("s", modifierFlags: [])
        assertFirstStoryState("Read, Saved")
        attachScreenshot(named: "ipad-keyboard-s-saved")
        app.typeKey("s", modifierFlags: [])
        assertFirstStoryState("Read, Unsaved")
        attachScreenshot(named: "ipad-keyboard-s-unsaved")
        #endif
    }

    func test_rotatingFromStoryDetailKeepsStoryVisibleWhenReturningToPortrait() {
        let originalOrientation = XCUIDevice.shared.orientation
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = originalOrientation }
        launch(on: "reader-feed-swift")

        let storyList = fixtureStorySurface()
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))

        let firstStory = storyCells(in: storyList).element(boundBy: 0)
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10))
        tapElementCenter(firstStory)

        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
        XCTAssertTrue(isVisibleOnScreen(currentStory), "Story should be visible before rotation: \(debugVisibility(currentStory))")
        XCTAssertTrue(waitForRenderedFixtureArticle(orientation: .portrait))
        attachScreenshot(named: "portrait-story")

        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
        XCTAssertTrue(waitForRenderedFixtureArticle(orientation: .landscapeLeft))
        attachScreenshot(named: "landscape-story")

        XCUIDevice.shared.orientation = .portrait

        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
        XCTAssertTrue(isVisibleOnScreen(currentStory), "Story should stay visible after returning to portrait: \(debugVisibility(currentStory))")
        XCTAssertTrue(waitForRenderedFixtureArticle(orientation: .portrait))
        attachScreenshot(named: "portrait-after-rotate")
    }

    private func waitForRenderedFixtureArticle(orientation: UIDeviceOrientation) -> Bool {
        // ReaderUITests.swift scopes readiness to the rendered WKWebView, since the native model probe remains present while an article is blank.
        let titlePredicate = NSPredicate(format: "label == %@", "Swift Fixture Story One")
        let bodyPredicate = NSPredicate(format: "label BEGINSWITH %@",
                                        "The first Swift story should open in the detail reader.")
        var previousFrames: [CGRect]?
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { [self] _, _ in
            let appFrame = app.frame
            guard XCUIDevice.shared.orientation == orientation,
                  (appFrame.width > appFrame.height) == orientation.isLandscape,
                  let web = app.webViews.allElementsBoundByIndex.first(where: { $0.isHittable }) else {
                previousFrames = nil
                return false
            }
            let title = web.descendants(matching: .any).matching(titlePredicate).firstMatch
            let body = web.staticTexts.matching(bodyPredicate).firstMatch
            guard title.exists, body.exists, title.isHittable, body.isHittable else {
                previousFrames = nil
                return false
            }
            let webFrame = web.frame
            let titleFrame = title.frame
            let bodyFrame = body.frame
            let visibleWebFrame = appFrame.intersection(webFrame)
            guard !visibleWebFrame.isEmpty, !titleFrame.isEmpty, !bodyFrame.isEmpty,
                  visibleWebFrame.contains(titleFrame), visibleWebFrame.intersects(bodyFrame) else {
                previousFrames = nil
                return false
            }
            let frames = [appFrame, webFrame, titleFrame, bodyFrame]
            defer { previousFrames = frames }
            return previousFrames == frames
        }, object: nil)
        let completed = XCTWaiter.wait(for: [ready], timeout: 10) == .completed
        if !completed {
            attachScreenshot(named: "article-not-rendered-after-rotation-\(orientation.rawValue)")
            let diagnostic = XCTAttachment(string: "expectedOrientation=\(orientation.rawValue) actualOrientation=\(XCUIDevice.shared.orientation.rawValue) appFrame=\(app.frame)\n\(app.debugDescription)")
            diagnostic.name = "article-rotation-readiness"
            diagnostic.lifetime = .keepAlways
            add(diagnostic)
        }
        return completed
    }

    func test_conventionalPhoneReaderKeepsOneReadablePaneAcrossRotation() throws {
        guard UIDevice.current.userInterfaceIdiom == .phone else {
            throw XCTSkip("Conventional phone navigation is checked on an iPhone simulator")
        }
        XCUIDevice.shared.orientation = .portrait
        defer { XCUIDevice.shared.orientation = .portrait }
        app.launchArguments += ["-newsblur-ui-test-animations"]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        let row = storyRow("ui-story-swift-1")
        XCTAssertTrue(row.waitForExistence(timeout: 10))
        tapElementCenter(row)
        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))

        for orientation in [UIDeviceOrientation.portrait, .landscapeLeft, .portrait] {
            XCUIDevice.shared.orientation = orientation
            let expectedLandscape = orientation == .landscapeLeft
            let rotation = XCTNSPredicateExpectation(predicate: NSPredicate { [self] _, _ in
                (app.frame.width > app.frame.height) == expectedLandscape
            }, object: nil)
            let rotationResult = XCTWaiter.wait(for: [rotation], timeout: 10)
            let web = app.webViews.firstMatch
            attachScreenshot(named: "conventional-phone-reader-width-\(orientation.rawValue)")
            let webFrame = web.exists ? String(describing: web.frame) : "unavailable"
            let geometry = XCTAttachment(string: "expectedOrientation=\(orientation.rawValue) actualOrientation=\(XCUIDevice.shared.orientation.rawValue) rotationResult=\(rotationResult.rawValue) app=\(app.frame) web=\(webFrame)\n\(app.debugDescription)")
            geometry.name = "conventional-phone-reader-geometry"
            geometry.lifetime = .keepAlways
            add(geometry)

            XCTAssertEqual(rotationResult, .completed)
            XCTAssertTrue(waitForRenderedFixtureArticle(orientation: orientation))
            XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
            XCTAssertTrue(isVisibleOnScreen(currentStory))
            // ReaderUITests.swift permits the phone's protected horizontal edges, while rejecting a reader squeezed beside either list.
            XCTAssertGreaterThanOrEqual(web.frame.width, app.frame.width * 0.8,
                                        "A conventional phone must retain a readable single reader pane after rotation")
            XCTAssertFalse(app.tables["feeds-list"].firstMatch.isHittable,
                           "The feed list must remain below the reader in compact navigation")
            XCTAssertFalse(fixtureStorySurface().isHittable,
                           "Story titles must remain below the reader in compact navigation")
        }

        let storyBack = app.buttons.containing(.staticText, identifier: "Swift Weekly").firstMatch
        XCTAssertTrue(storyBack.waitForExistence(timeout: 5))
        XCTAssertTrue(storyBack.isHittable)
        storyBack.tap()
        XCTAssertTrue(waitForFixtureStoryTitles())
        XCTAssertTrue(storyRow("ui-story-swift-1").isHittable)
        attachScreenshot(named: "conventional-phone-after-back-to-stories")

        let feedsBack = app.navigationBars.buttons.firstMatch
        XCTAssertTrue(feedsBack.waitForExistence(timeout: 5))
        XCTAssertTrue(feedsBack.isHittable)
        feedsBack.tap()
        let feedsList = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feedsList.waitForExistence(timeout: 5))
        XCTAssertTrue(feedsList.isHittable)
        attachScreenshot(named: "conventional-phone-after-back-to-feeds")

        let feed = feedCell("910002")
        XCTAssertTrue(reveal(feed, in: feedsList))
        tapElementCenter(feed)
        XCTAssertTrue(waitForFixtureStoryTitles())
        let reopenedRow = storyRow("ui-story-swift-1")
        XCTAssertTrue(reopenedRow.waitForExistence(timeout: 10))
        tapElementCenter(reopenedRow)
        XCTAssertTrue(waitForRenderedFixtureArticle(orientation: .portrait))
        XCTAssertEqual(currentStoryProbe().label, "Swift Fixture Story One")
        attachScreenshot(named: "conventional-phone-reopened-story")
    }

    func test_selectingFeedShowsExpectedFixtureStoryRows() {
        launch(on: "reader-feed-swift")

        let storyList = fixtureStorySurface()
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))
        // FeedDetailTableCell.m exposes the drawn title in the cell's combined accessibility label.
        for (hash, title) in [("ui-story-swift-1", "Swift Fixture Story One"),
                              ("ui-story-swift-2", "Swift Fixture Story Two"),
                              ("ui-story-swift-3", "Swift Fixture Story Three")] {
            let row = storyCell(hash)
            XCTAssertTrue(reveal(row, in: storyList))
            XCTAssertTrue(row.label.contains("\"\(title)\""))
        }
    }

    func test_inlineListFindsVisibleStoriesAfterFilteredPage() {
        app.launchArguments = ["-newsblur-ui-test-hidden-first-page"]
        launch(on: "reader-feed-swift", inlineList: true)
        let rows = app.descendants(matching: .any)
        let found = rows["story-row-ui-story-swift-4"].firstMatch.waitForExistence(timeout: 16)
        attachScreenshot(named: "inline-list-hidden-page")
        XCTAssertTrue(found, "The second page should load when the first page contains only hidden stories.")
        XCTAssertFalse(rows["story-row-ui-story-swift-1"].firstMatch.exists)
    }

    func test_inlineListRespectsHiddenByline() {
        app.launchArguments = [
            "-st_author", "off", "-st_time", "off",
            "-ss_author", "off", "-ss_time", "off"
        ]
        launch(on: "reader-feed-swift", inlineList: true)
        XCTAssertTrue(waitForFixtureStoryTitles())
        let first = storyRow("ui-story-swift-1")
        XCTAssertTrue(first.waitForExistence(timeout: 10))
        XCTAssertTrue(first.label.contains("Swift Fixture Story One"), first.label)
        attachScreenshot(named: "inline-list-story-titles")
        XCTAssertFalse(first.label.contains("Swift Weekly"), "The hidden author is still in the story row: \(first.label)")
    }

    func test_storyTableShowsClusterRows() {
        launch(on: "reader-feed-swift-cluster")

        XCTAssertTrue(waitForFixtureStoryTitles())
        let related = storyCell("ui-story-swift-cluster-related")
        XCTAssertTrue(related.waitForExistence(timeout: 10))
        XCTAssertTrue(related.label.contains("Swift Cluster Fixture Related Coverage"), related.label)
    }

    func test_storyTableSupportsSwipeActionsAndReadToggling() {
        launchSwipes(inlineList: false, right: "back", left: "menu")

        let firstStory = storyRow("ui-story-swift-1")
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10))
        let rowFrame = firstStory.frame
        func rowImageData() -> Data {
            let image = app.screenshot().image
            let scale = CGFloat(image.cgImage!.width) / app.frame.width
            let crop = rowFrame.applying(CGAffineTransform(scaleX: scale, y: scale)).integral
            return UIImage(cgImage: image.cgImage!.cropping(to: crop)!).pngData()!
        }
        let initialRowImage = rowImageData()

        swipeElementLeft(firstStory)

        let readAction = app.buttons.matching(NSPredicate(format: "label IN %@", ["Mark Read", "Mark Unread"])).firstMatch
        XCTAssertTrue(readAction.waitForExistence(timeout: 2))
        let initialActionTitle = readAction.label
        let oppositeActionTitle = initialActionTitle == "Mark Read" ? "Mark Unread" : "Mark Read"
        XCTAssertTrue(app.buttons["Save"].firstMatch.waitForExistence(timeout: 2))
        XCTAssertTrue(app.buttons["Share"].firstMatch.waitForExistence(timeout: 2))

        readAction.tap()

        // ReaderUITests.swift verifies read-state changes on the row retained by the All filter.
        let updatedStory = storyRow("ui-story-swift-1")
        XCTAssertTrue(updatedStory.waitForExistence(timeout: 2))
        attachScreenshot(named: "table-menu-after-read-action")
        let updatedRowImage = rowImageData()
        swipeElementLeft(updatedStory)

        let oppositeAction = app.buttons[oppositeActionTitle].firstMatch
        XCTAssertTrue(oppositeAction.waitForExistence(timeout: 2))
        XCTAssertFalse(app.buttons[initialActionTitle].firstMatch.exists)
        XCTAssertNotEqual(updatedRowImage, initialRowImage, "ReaderUITests.swift requires visible read-state changes before reopening the menu")
        attachScreenshot(named: "table-menu-toggled")
        oppositeAction.tap()

        let restoredStory = storyRow("ui-story-swift-1")
        XCTAssertTrue(restoredStory.waitForExistence(timeout: 2))
        XCTAssertEqual(rowImageData(), initialRowImage, "ReaderUITests.swift requires the original appearance after reversing the read action")
        swipeElementLeft(restoredStory)
        XCTAssertTrue(app.buttons[initialActionTitle].firstMatch.waitForExistence(timeout: 2))
        XCTAssertFalse(oppositeAction.exists)
        attachScreenshot(named: "table-menu-restored")
    }

    func test_storyTableKeepsSwipeActionsScopedToOneRow() {
        launchSwipes(inlineList: false, right: "back", left: "menu")

        let firstStory = storyRow("ui-story-swift-1")
        let secondStory = storyRow("ui-story-swift-2")
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10))
        XCTAssertTrue(secondStory.waitForExistence(timeout: 10))

        let markReadButtons = app.buttons.matching(NSPredicate(format: "label IN %@", ["Mark Read", "Mark Unread"]))
        let saveButtons = app.buttons.matching(NSPredicate(format: "label == %@", "Save"))
        let shareButtons = app.buttons.matching(NSPredicate(format: "label == %@", "Share"))

        XCTAssertEqual(markReadButtons.count, 0)
        XCTAssertEqual(saveButtons.count, 0)
        XCTAssertEqual(shareButtons.count, 0)

        swipeElementLeft(firstStory)
        XCTAssertTrue(markReadButtons.firstMatch.waitForExistence(timeout: 2))
        XCTAssertEqual(markReadButtons.count, 1)
        XCTAssertEqual(saveButtons.count, 1)
        XCTAssertEqual(shareButtons.count, 1)

        swipeElementLeft(secondStory)
        XCTAssertTrue(markReadButtons.firstMatch.waitForExistence(timeout: 2))
        XCTAssertEqual(markReadButtons.count, 1)
        XCTAssertEqual(saveButtons.count, 1)
        XCTAssertEqual(shareButtons.count, 1)
    }

    func test_gridCardsAllowRepeatedVerticalScrollingThroughPages() {
        app.launchArguments += ["-newsblur-ui-test-bulk-read", "-newsblur-ui-test-animations",
                                "-story_titles_position", "titles_in_grid",
                                "-910002:story_titles_position", "titles_in_grid", "-sg_card", "standard",
                                "-sg_cols", "1", "-sg_height", "medium", "-sg_spacing", "comfortable",
                                "-enable_story_swipes", "YES", "-story_title_swipe_right", "back",
                                "-story_title_swipe_left", "read", "-long_press_story_title", "show_actions",
                                "-default_feed_read_filter", "all", "-910002:read_filter", "all",
                                "-default_mark_read_filter", "manually"]
        launch(on: "reader-feed-swift")
        let scroll = app.scrollViews["story-titles-scroll"].firstMatch
        XCTAssertTrue(scroll.waitForExistence(timeout: 20))
        XCTAssertTrue(storyRow("ui-bulk-0").waitForExistence(timeout: 20))
        XCTAssertEqual(storyRow("ui-bulk-1").frame.minY - storyRow("ui-bulk-0").frame.minY,
                       360, accuracy: 1, "Exercise the medium 350-point card with a 10-point phone gutter from StoryGridLayout.swift")
        attachScreenshot(named: "grid-before-vertical-scroll")
        let origin = app.coordinate(withNormalizedOffset: .zero)
        for swipe in 0..<16 {
            let visible = (0..<40).lazy.map { self.storyRow("ui-bulk-\($0)") }
                .first { $0.exists && $0.frame.minY > 200 && $0.frame.minY < 650 }
            guard let visible else { return XCTFail("No visible grid card before swipe \(swipe)") }
            let before = visible.frame.minY
            // ReaderUITests.swift starts inside a card, where its horizontal action gesture competes with scrolling.
            origin.withOffset(CGVector(dx: 190, dy: 620)).press(forDuration: 0.05,
                thenDragTo: origin.withOffset(CGVector(dx: 192, dy: 240)),
                withVelocity: .slow, thenHoldForDuration: 0)
            XCTAssertLessThan(visible.frame.minY, before - 100, "Grid swallowed vertical swipe \(swipe)")
            XCTAssertTrue(scroll.isHittable, "Vertical scrolling must not open a story or navigate back")
        }
        attachScreenshot(named: "grid-after-paginated-scroll")
        XCTAssertTrue((12..<40).contains { storyRow("ui-bulk-\($0)").isHittable },
                      "Scrolling must reach stories beyond the first page")
    }

    // ReaderUITests.swift exercises the upgrade from the retired preference in the CI smoke test.
    func test_experimentalTitlesTappingStoryOpensDetail() {
        app.launchArguments = [
            "-story_titles_style", "experimental", "-story_titles_position", "titles_on_left",
            "-st_author", "off", "-st_time", "off", "-ss_author", "off", "-ss_time", "off"
        ]
        launch(on: "reader-feed-swift")
        XCTAssertTrue(waitForFixtureStoryTitles())
        attachScreenshot(named: "upgraded-story-table")
        let first = storyCell("ui-story-swift-1")
        XCTAssertTrue(first.waitForExistence(timeout: 5), "An upgraded reader should get the standard story table.")
        guard first.exists else { return }
        tapElementCenter(first)
        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 10))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")
    }

    private func waitForSwiftArticle(titled title: String) -> XCUIElement {
        // ReaderUITests.swift must scroll the loaded article, not a pooled web view awaiting its document.
        let article = app.webViews.containing(NSPredicate(format: "label == %@", title)).firstMatch
        XCTAssertTrue(article.waitForExistence(timeout: fixtureLoadTimeout))
        XCTAssertTrue(article.wait(for: \.isHittable, toEqual: true, timeout: 10))
        return article
    }

    func test_nextStoryFetchesAdditionalPageWhenMoreUnreadExist() {
        launch(on: "reader-story-swift-1")

        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 60))
        XCTAssertEqual(currentStory.label, "Swift Fixture Story One")

        let nextButton = app.buttons["story-traverse-next-button"]
        XCTAssertTrue(nextButton.waitForExistence(timeout: 10))

        tapElementCenter(nextButton)
        XCTAssertTrue(waitForLabel("Swift Fixture Story Two", on: currentStory))

        tapElementCenter(nextButton)
        XCTAssertTrue(waitForLabel("Swift Fixture Story Three", on: currentStory))

        // Crossing a page boundary: the app must fetch page 2 before navigating.
        // Give extra timeout for the async fetch + render pipeline on slow CI runners.
        tapElementCenter(nextButton)
        XCTAssertTrue(waitForLabel("Swift Fixture Story Four", on: currentStory, timeout: 30))
    }

    func test_traverseButtonsReappearAfterBlankTapPeekAndUpwardScroll() {
        app.launchArguments += ["-newsblur-ui-test-animations", "-scroll_stories_horizontally", "YES",
                                "-story_always_show_navigation", "NO"]
        launch(on: "reader-story-swift-1")
        let story = waitForSwiftArticle(titled: "Swift Fixture Story One")
        // ReaderUITests.swift also checks the top toolbar across scroll-down, blank-tap reveal, and re-scroll.
        let backButton = app.buttons["story-reader-back"]
        let usesCustomToolbar = backButton.waitForExistence(timeout: 3)
        let restBackMinY = usesCustomToolbar ? backButton.frame.minY : 0

        dragUp(on: story, distance: 200)
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 < 0.01 })
        if usesCustomToolbar {
            XCTAssertTrue(waitForTraverseProbeMetric("toolbar") { $0 >= 43.0 },
                          "Scrolling down should hide the custom top toolbar")
            XCTAssertTrue(waitForElementMinY(backButton) { $0 <= restBackMinY - 40.0 },
                          "Scrolling down should translate the top toolbar upward; frame=\(backButton.frame)")
        } else {
            XCTAssertTrue(waitForTraverseProbeMetric("nav") { $0 < 0.05 },
                          "Scrolling down should fade out the top navigation bar")
        }
        attachScreenshot(named: "traversal-hidden-after-downward-scroll")
        story.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 > 0.99 })
        if usesCustomToolbar {
            XCTAssertTrue(waitForTraverseProbeMetric("toolbar") { $0 < 1.0 },
                          "A blank tap should restore the custom top toolbar")
            XCTAssertTrue(waitForElementMinY(backButton) { $0 >= restBackMinY - 1.0 },
                          "A blank tap should return the top toolbar to its resting frame; frame=\(backButton.frame)")
        } else {
            XCTAssertTrue(waitForTraverseProbeMetric("nav") { $0 > 0.99 },
                          "A blank tap should restore the top navigation bar")
        }
        attachScreenshot(named: "traversal-revealed-by-blank-tap")

        dragUp(on: story, distance: 150)
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 < 0.01 })
        if usesCustomToolbar {
            XCTAssertTrue(waitForTraverseProbeMetric("toolbar") { $0 >= 43.0 },
                          "Scrolling down again should hide the custom top toolbar")
            XCTAssertTrue(waitForElementMinY(backButton) { $0 <= restBackMinY - 40.0 },
                          "Scrolling down again should translate the top toolbar upward; frame=\(backButton.frame)")
        } else {
            XCTAssertTrue(waitForTraverseProbeMetric("nav") { $0 < 0.05 },
                          "Scrolling down again should fade out the top navigation bar")
        }
        let start = story.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.5))
        let peek = start.withOffset(CGVector(dx: -40, dy: 0))
        dragArticle(from: start, to: peek)
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 > 0.99 })
        XCTAssertTrue(waitForLabel("Swift Fixture Story One", on: currentStoryProbe()))
        attachScreenshot(named: "traversal-revealed-by-cancelled-peek")

        dragUp(on: story, distance: 150)
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 < 0.01 })
        let upward = start.withOffset(CGVector(dx: 0, dy: 140))
        dragArticle(from: start, to: upward)
        XCTAssertTrue(waitForTraverseFadeAlpha { $0 > 0.99 })
        attachScreenshot(named: "traversal-revealed-by-upward-scroll")
    }

    func test_alwaysShowStoryNavigationKeepsTraverseButtonsToTheEndOfTheStory() {
        app.launchArguments += ["-story_always_show_navigation", "YES", "-scroll_stories_horizontally", "YES"]
        launch(on: "reader-story-swift-1")
        let story = waitForSwiftArticle(titled: "Swift Fixture Story One")
        let nextButton = app.buttons["story-traverse-next-button"]
        XCTAssertTrue(nextButton.waitForExistence(timeout: 10))
        // ReaderUITests.swift finds the fixture's last paragraph so a scroll that silently stops cannot pass as the end.
        let lastParagraph = story.staticTexts
            .matching(NSPredicate(format: "label CONTAINS %@", "Fixture paragraph 60 ")).firstMatch
        func assertNavigationHeld(_ step: String) {
            XCTAssertFalse(waitForTraverseFadeAlpha({ $0 < 0.99 }, timeout: 1),
                           "\(step) faded navigation; alpha=\(traverseFadeAlpha() ?? -1)")
            XCTAssertGreaterThanOrEqual(traverseFadeAlpha() ?? -1, 0.99, "\(step) left no readable navigation opacity")
            XCTAssertTrue(app.frame.contains(nextButton.frame) && nextButton.isHittable,
                          "\(step) moved navigation off screen; \(debugVisibility(nextButton))")
        }

        dragUp(on: story, distance: 200)
        assertNavigationHeld("A mid-story drag")
        attachScreenshot(named: "navigation-held-mid-story")

        var sawLastParagraph = false
        for flick in 1...20 where !sawLastParagraph {
            story.swipeUp(velocity: .fast)
            assertNavigationHeld("Flick \(flick)")
            sawLastParagraph = lastParagraph.exists && lastParagraph.frame.maxY <= app.frame.maxY
        }
        XCTAssertTrue(sawLastParagraph, "Never scrolled to the fixture's last paragraph")
        story.swipeUp(velocity: .fast)
        var previousFrame = CGRect.null
        let settled = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            let frame = lastParagraph.frame
            defer { previousFrame = frame }
            return frame == previousFrame
        }, object: nil)
        XCTAssertEqual(XCTWaiter().wait(for: [settled], timeout: 15), .completed)
        assertNavigationHeld("The end of the story")
        attachScreenshot(named: "navigation-held-at-story-end")

        // ReaderUITests.swift rests inside the last 150 points, where phones attach navigation to the article end.
        dragUp(on: story, distance: -60)
        assertNavigationHeld("Resting just short of the end")
        attachScreenshot(named: "navigation-held-just-short-of-story-end")
    }

    func test_traverseButtonsFadeRelativeAfterNextWithHiddenToolbar() {
        app.launchArguments += ["-story_always_show_navigation", "NO"]
        launch(on: "reader-story-swift-1")

        let currentStory = currentStoryProbe()
        XCTAssertTrue(currentStory.waitForExistence(timeout: 60))

        let nextButton = app.buttons["story-traverse-next-button"]
        XCTAssertTrue(nextButton.waitForExistence(timeout: 10))
        XCTAssertTrue(waitForTraverseFadeAlpha({ $0 >= 0.99 }), "Traverse controls should start fully visible")

        let storyContent = waitForSwiftArticle(titled: "Swift Fixture Story One")

        dragUp(on: storyContent, distance: 52)
        XCTAssertTrue(
            waitForTraverseFadeAlpha({ $0 > 0.05 && $0 < 0.95 }),
            "Initial scroll should partially fade traversal controls without hiding them immediately; alpha=\(traverseFadeAlpha() ?? -1)"
        )

        tapElementCenter(nextButton)
        XCTAssertTrue(waitForLabel("Swift Fixture Story Two", on: currentStory))
        XCTAssertTrue(
            waitForTraverseFadeAlpha({ $0 >= 0.99 }),
            "Next story should reset traversal fade even while the toolbar remains hidden; alpha=\(traverseFadeAlpha() ?? -1)"
        )

        let nextStory = waitForSwiftArticle(titled: "Swift Fixture Story Two")
        dragUp(on: nextStory, distance: 20)
        XCTAssertTrue(
            waitForTraverseFadeAlpha({ $0 > 0.20 && $0 < 1.0 }),
            "First scroll on the next story should fade traversal controls relative to the new story; alpha=\(traverseFadeAlpha() ?? -1)"
        )
    }

    func test_profileCurrentStoryTitlesScroll() throws {
        try requireLiveSession()
#if compiler(>=6.2)
        guard #available(iOS 26.0, *) else {
            throw XCTSkip("XCTHitchMetric requires iOS 26.0 or newer")
        }

        app.activate()

        let storyList = app.tables["story-titles-list"].firstMatch
        XCTAssertTrue(storyList.waitForExistence(timeout: 10))

        measure(metrics: [
            XCTHitchMetric(application: app),
            XCTOSSignpostMetric.scrollingAndDecelerationMetric,
        ]) {
            storyList.swipeUp()
            storyList.swipeDown()
        }
#else
        throw XCTSkip("XCTHitchMetric requires Xcode 26 or newer to compile")
#endif
    }

    func test_openLiveAllSiteStories() throws {
        try requireLiveSession()
        app.activate()
        XCTAssertTrue(ensureFeedsListVisible())
        XCTAssertTrue(openLiveFolder(named: "All Site Stories"))
        XCTAssertTrue(waitForLiveStoryTitles())
    }

    func test_openLiveCodeFolder() throws {
        try requireLiveSession()
        app.activate()
        XCTAssertTrue(ensureFeedsListVisible())
        XCTAssertTrue(openLiveFolder(named: "Code"))
        XCTAssertTrue(waitForLiveStoryTitles())
    }

    func test_openLiveEngadgetFeed() throws {
        try requireLiveSession()
        app.activate()
        XCTAssertTrue(ensureFeedsListVisible())
        XCTAssertTrue(openLiveFeed(named: "Engadget"))
        XCTAssertTrue(waitForLiveStoryTitles())
    }

    func test_profileLiveStorySurfaceScroll() throws {
        try requireLiveSession()
#if compiler(>=6.2)
        guard #available(iOS 26.0, *) else {
            throw XCTSkip("XCTHitchMetric requires iOS 26.0 or newer")
        }

        app.activate()
        XCTAssertTrue(waitForLiveStoryTitles())

        let storySurface = liveStorySurface()
        XCTAssertTrue(storySurface.waitForExistence(timeout: 5))

        measure(metrics: [
            XCTHitchMetric(application: app),
            XCTOSSignpostMetric.scrollingAndDecelerationMetric,
        ]) {
            storySurface.swipeUp()
            storySurface.swipeDown()
        }
#else
        throw XCTSkip("XCTHitchMetric requires Xcode 26 or newer to compile")
#endif
    }

    func test_darkModeTransitionsAndCustomizeActionsScroll() throws {
        #if !targetEnvironment(simulator)
        throw XCTSkip("Dark-mode transition and Customize Actions audit uses isolated simulator fixtures")
        #else
        app.launchArguments = ["-newsblur-ui-test-theme", "dark", "-newsblur-ui-test-animations"]
        launch(on: "reader")

        let feeds = app.tables["feeds-list"].firstMatch
        XCTAssertTrue(feeds.waitForExistence(timeout: 15), "Feeds list must appear in dark mode")
        attachScreenshot(named: "dark-01-feeds")

        // Tap Swift Weekly feed -> Story list
        let swiftFeed = feedCell("910002")
        XCTAssertTrue(swiftFeed.waitForExistence(timeout: 10), "Swift Weekly fixture feed must exist")
        swiftFeed.tap()
        XCTAssertTrue(waitForFixtureStoryTitles(), "Story titles list must appear after tapping feed")
        let firstStory = storyRow("ui-story-swift-1")
        XCTAssertTrue(firstStory.waitForExistence(timeout: 10), "First fixture story row must appear")
        Thread.sleep(forTimeInterval: 0.5)
        attachScreenshot(named: "dark-02-story-list")

        // Tap first story -> Story detail
        firstStory.tap()
        let selectedStory = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == true AND value == %@", "ui-story-swift-1"),
            object: currentStoryProbe()
        )
        XCTAssertEqual(XCTWaiter.wait(for: [selectedStory], timeout: 15), .completed, "Story detail must load")
        Thread.sleep(forTimeInterval: 0.6)
        attachScreenshot(named: "dark-03-story-detail")

        // Navigate to next story in dark mode to verify inter-story transition has no white flash or jank
        let nextStoryBtn = app.buttons["reader-next"].exists
            ? app.buttons["reader-next"].firstMatch
            : app.buttons["Next"].firstMatch
        if nextStoryBtn.exists && nextStoryBtn.isHittable {
            nextStoryBtn.tap()
            Thread.sleep(forTimeInterval: 0.7)
            attachScreenshot(named: "dark-03b-next-story")
        }

        // Open Story Actions menu (handles phone StoryToolbar, Duo visible side rail, and Duo Closed overflow menu)
        if app.buttons["story-reader-actions"].waitForExistence(timeout: 2) {
            app.buttons["story-reader-actions"].firstMatch.tap()
        } else if app.buttons["reader-story-actions"].exists && app.buttons["reader-story-actions"].isHittable {
            app.buttons["reader-story-actions"].firstMatch.tap()
        } else {
            let moreButton = app.buttons["More"].firstMatch
            XCTAssertTrue(moreButton.waitForExistence(timeout: 5), "Story actions or More overflow button must exist in story detail")
            moreButton.tap()
            let overflowActions = app.buttons["Story actions"].exists
                ? app.buttons["Story actions"].firstMatch
                : app.staticTexts["Story actions"].firstMatch
            XCTAssertTrue(overflowActions.waitForExistence(timeout: 5), "Story actions must appear inside Duo Closed overflow menu")
            overflowActions.tap()
        }

        let customizeButton = app.buttons["story-actions-customize"].firstMatch
        XCTAssertTrue(customizeButton.waitForExistence(timeout: 5), "Customize actions button must appear as an accessible button in Story Actions popover")
        Thread.sleep(forTimeInterval: 0.3)
        attachScreenshot(named: "dark-04-actions-menu")

        // Tap Customize actions… -> Style sheet must scroll down to Actions section
        customizeButton.tap()
        let bottomActionsToggle = app.switches["appearance-story_bottom_actions"].firstMatch
        XCTAssertTrue(bottomActionsToggle.waitForExistence(timeout: 6), "Style sheet must open with Bottom of story toggle")
        Thread.sleep(forTimeInterval: 0.8)
        attachScreenshot(named: "dark-05-style-after-customize")

        let toggleFrame = bottomActionsToggle.frame
        let appBounds = app.frame
        XCTAssertTrue(
            toggleFrame.height > 0 && toggleFrame.maxY <= appBounds.maxY + 2 && toggleFrame.minY >= appBounds.minY,
            "Customize actions… must scroll the Style sheet so Bottom of story (\(toggleFrame)) is visible inside \(appBounds); isHittable=\(bottomActionsToggle.isHittable)"
        )
        XCTAssertTrue(
            bottomActionsToggle.isHittable,
            "Bottom of story toggle must be immediately hittable without manual scrolling (frame=\(toggleFrame), app=\(appBounds))"
        )

        // Dismiss Style sheet and navigate Back -> Story list -> Feeds list (verifying zero flash on unwind)
        let closeStyle = app.buttons["appearance-done"].firstMatch
        XCTAssertTrue(closeStyle.waitForExistence(timeout: 3), "Style sheet done button must exist")
        closeStyle.tap()
        Thread.sleep(forTimeInterval: 0.5)

        let backToTitles = app.buttons["story-reader-back"].exists
            ? app.buttons["story-reader-back"].firstMatch
            : app.buttons.matching(NSPredicate(format: "identifier == 'BackButton' OR label == 'Back' OR label == 'Swift Weekly'")).firstMatch
        if backToTitles.waitForExistence(timeout: 3) && backToTitles.isHittable {
            backToTitles.tap()
        } else {
            // Duo Closed vertical bar also supports native left-edge interactive pop back to Story Titles.
            let leftEdge = app.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.5))
            let rightMid = app.coordinate(withNormalizedOffset: CGVector(dx: 0.72, dy: 0.5))
            leftEdge.press(forDuration: 0.05, thenDragTo: rightMid)
        }
        XCTAssertTrue(waitForFixtureStoryTitles(), "Must return cleanly to Story Titles list")
        Thread.sleep(forTimeInterval: 0.5)
        attachScreenshot(named: "dark-06-back-to-titles")

        let backToFeeds = app.buttons.matching(NSPredicate(format: "identifier == 'BackButton' OR label == 'All' OR label == 'Back'")).firstMatch
        if backToFeeds.waitForExistence(timeout: 3) && backToFeeds.isHittable {
            backToFeeds.tap()
        } else {
            let leftEdge = app.coordinate(withNormalizedOffset: CGVector(dx: 0.02, dy: 0.5))
            let rightMid = app.coordinate(withNormalizedOffset: CGVector(dx: 0.72, dy: 0.5))
            leftEdge.press(forDuration: 0.05, thenDragTo: rightMid)
        }
        XCTAssertTrue(feeds.waitForExistence(timeout: 10), "Must return cleanly to Feeds list")
        Thread.sleep(forTimeInterval: 0.5)
        attachScreenshot(named: "dark-07-back-to-feeds")
        #endif
    }

    // ReaderUITests.swift runs manual navigation/profiling individually against a prepared signed-in simulator.
    // Open the desired story list before profiling, then run from clients/ios:
    // TEST_RUNNER_NEWSBLUR_LIVE_UI_TESTS=1 xcodebuild test -project NewsBlur.xcodeproj -scheme NewsBlur \
    //   -destination "id=$IOS_SIM_UDID" -only-testing:NewsBlurUITests/ReaderUITests/test_profileCurrentStoryTitlesScroll
    private func requireLiveSession() throws {
        guard ProcessInfo.processInfo.environment["NEWSBLUR_LIVE_UI_TESTS"] == "1" else {
            throw XCTSkip("Manual test requires a prepared signed-in simulator. Run individually with TEST_RUNNER_NEWSBLUR_LIVE_UI_TESTS=1.")
        }
    }

    private func folderButton(named title: String) -> XCUIElement {
        let predicate = NSPredicate(format: "label BEGINSWITH %@", "\(title) folder")
        return app.buttons.matching(predicate).firstMatch
    }

    private func feedCell(_ feedID: String) -> XCUIElement {
        app.tables["feeds-list"].cells.matching(identifier: "feed-row-\(feedID)").firstMatch
    }

    private func waitForStableVisibleFrame(of element: XCUIElement, timeout: TimeInterval = 30,
                                          file: StaticString = #filePath, line: UInt = #line) -> CGRect? {
        // ReaderUITests.swift uses coordinates here: isHittable can fail while table geometry is updating.
        var previousFrame: CGRect?
        var visibleFrame: CGRect?
        let predicate = NSPredicate { _, _ in
            guard element.exists else {
                previousFrame = nil
                return false
            }
            let frame = element.frame
            guard !frame.isEmpty, frame.minX.isFinite, frame.minY.isFinite,
                  frame.maxX.isFinite, frame.maxY.isFinite, self.app.frame.contains(frame) else {
                previousFrame = nil
                return false
            }
            defer { previousFrame = frame }
            guard previousFrame == frame else { return false }
            visibleFrame = frame
            return true
        }
        // ReaderUITests.swift captures the element above; passing it again makes XCTest spend the wait dumping its hierarchy.
        let expectation = XCTNSPredicateExpectation(predicate: predicate, object: nil)
        let completed = XCTWaiter().wait(for: [expectation], timeout: timeout) == .completed
        if !completed {
            attachScreenshot(named: "feed-element-did-not-settle")
            let frame = element.exists ? String(describing: element.frame) : "unavailable"
            XCTFail("Element never settled: exists=\(element.exists) " +
                    "frame=\(frame) appFrame=\(app.frame)", file: file, line: line)
        }
        return completed ? visibleFrame : nil
    }

    private func storyCell(_ storyHash: String) -> XCUIElement {
        app.tables["story-titles-list"].cells.matching(identifier: "story-row-\(storyHash)").firstMatch
    }

    private func storyRow(_ storyHash: String) -> XCUIElement {
        let identifier = "story-row-\(storyHash)"
        let matches = app.descendants(matching: .any).matching(identifier: identifier)
        let largestVisibleMatch = matches.allElementsBoundByIndex
            .filter { !$0.frame.isEmpty }
            .max { lhs, rhs in
                (lhs.frame.width * lhs.frame.height) < (rhs.frame.width * rhs.frame.height)
            }

        return largestVisibleMatch ?? matches.firstMatch
    }

    private func currentStoryProbe() -> XCUIElement {
        app.staticTexts["story-current-story"].firstMatch
    }

    private func traverseFadeProbe() -> XCUIElement {
        app.staticTexts["story-traverse-fade-state"].firstMatch
    }

    private func traverseProbeMetric(_ key: String, from element: XCUIElement? = nil) -> Double? {
        let fadeElement = element ?? traverseFadeProbe()
        guard let value = fadeElement.value as? String else {
            return nil
        }

        let prefix = "\(key)="
        return value.split(separator: " ")
            .first { $0.hasPrefix(prefix) }
            .flatMap { Double($0.dropFirst(prefix.count)) }
    }

    private func traverseFadeAlpha(from element: XCUIElement? = nil) -> Double? {
        traverseProbeMetric("alpha", from: element)
    }

    private func waitForTraverseProbeMetric(_ key: String, matching isExpected: @escaping (Double) -> Bool, timeout: TimeInterval = 5) -> Bool {
        let fadeProbe = traverseFadeProbe()
        guard fadeProbe.waitForExistence(timeout: timeout) else {
            return false
        }

        let predicate = NSPredicate { object, _ in
            guard let element = object as? XCUIElement,
                  let metric = self.traverseProbeMetric(key, from: element) else {
                return false
            }

            return isExpected(metric)
        }
        let expectation = XCTNSPredicateExpectation(predicate: predicate, object: fadeProbe)
        return XCTWaiter().wait(for: [expectation], timeout: timeout) == .completed
    }

    private func waitForTraverseFadeAlpha(_ isExpectedAlpha: @escaping (Double) -> Bool, timeout: TimeInterval = 5) -> Bool {
        waitForTraverseProbeMetric("alpha", matching: isExpectedAlpha, timeout: timeout)
    }

    private func waitForElementMinY(_ element: XCUIElement, matching isExpected: @escaping (CGFloat) -> Bool, timeout: TimeInterval = 5) -> Bool {
        let predicate = NSPredicate { object, _ in
            guard let target = object as? XCUIElement, target.exists else {
                return false
            }
            return isExpected(target.frame.minY)
        }
        let expectation = XCTNSPredicateExpectation(predicate: predicate, object: element)
        return XCTWaiter().wait(for: [expectation], timeout: timeout) == .completed
    }

    private func isVisibleOnScreen(_ element: XCUIElement) -> Bool {
        guard element.exists, !element.frame.isEmpty else {
            return false
        }

        return app.frame.intersects(element.frame)
    }

    private func debugVisibility(_ element: XCUIElement) -> String {
        "exists=\(element.exists) frame=\(element.frame) appFrame=\(app.frame)"
    }

    private func liveFeedCell(named title: String) -> XCUIElement {
        let predicate = NSPredicate(format: "label BEGINSWITH %@", "\(title) feed")
        return app.tables["feeds-list"].cells.matching(predicate).firstMatch
    }

    private func reveal(_ element: XCUIElement, in scrollView: XCUIElement, maxSwipes: Int = 6) -> Bool {
        if element.waitForExistence(timeout: 2) {
            return true
        }

        for _ in 0..<maxSwipes {
            scrollView.swipeDown()
            if element.waitForExistence(timeout: 1) {
                return true
            }
        }

        for _ in 0..<maxSwipes {
            scrollView.swipeUp()
            if element.waitForExistence(timeout: 1) {
                return true
            }
        }

        return element.exists
    }

    private func ensureFeedsListVisible() -> Bool {
        let feedsList = app.tables["feeds-list"].firstMatch
        if feedsList.waitForExistence(timeout: 3) {
            return true
        }

        let showSitesButton = app.buttons["Show Sites"].firstMatch
        if showSitesButton.waitForExistence(timeout: 2) {
            tapElementCenter(showSitesButton)
        } else {
            let sidebarButton = app.buttons["Sidebar"].firstMatch
            if sidebarButton.waitForExistence(timeout: 2) {
                tapElementCenter(sidebarButton)
            } else {
                let backButton = app.navigationBars.buttons.firstMatch
                if backButton.waitForExistence(timeout: 2) {
                    tapElementCenter(backButton)
                }
            }
        }

        return feedsList.waitForExistence(timeout: 5)
    }

    private func openLiveFolder(named title: String) -> Bool {
        let feedsList = app.tables["feeds-list"].firstMatch
        let folder = folderButton(named: title)
        guard reveal(folder, in: feedsList, maxSwipes: 10) else {
            return false
        }

        tapElementCenter(folder)
        return true
    }

    private func openLiveFeed(named title: String) -> Bool {
        let feedsList = app.tables["feeds-list"].firstMatch
        let feed = liveFeedCell(named: title)
        guard reveal(feed, in: feedsList, maxSwipes: 10) else {
            return false
        }

        tapElementCenter(feed)
        return true
    }

    private func fixtureStorySurface() -> XCUIElement {
        // ReaderUITests.swift checks both layouts in one snapshot. A single accessibility query
        // can take several seconds while the fixture switches from feeds to story titles.
        let surface = NSPredicate(
            format: "(identifier == %@ AND elementType == %lu) OR (identifier == %@ AND elementType IN %@)",
            "story-titles-list", XCUIElement.ElementType.table.rawValue,
            "story-titles-scroll", [XCUIElement.ElementType.scrollView.rawValue, XCUIElement.ElementType.other.rawValue]
        )
        return app.descendants(matching: .any).matching(surface).firstMatch
    }

    private func waitForFixtureStoryTitles() -> Bool {
        let surface = fixtureStorySurface()
        let available = NSPredicate { _, _ in surface.exists }
        let expectation = XCTNSPredicateExpectation(predicate: available, object: nil)
        return XCTWaiter().wait(for: [expectation], timeout: fixtureLoadTimeout) == .completed
    }

    private func storyCells(in storySurface: XCUIElement) -> XCUIElementQuery {
        let cells = storySurface.cells
        if cells.count > 0 {
            return cells
        }

        return app.cells
    }

    private func liveStorySurface() -> XCUIElement {
        let legacyTable = app.tables["story-titles-list"].firstMatch
        if legacyTable.exists {
            return legacyTable
        }

        let swiftUIScroll = app.scrollViews["story-titles-scroll"].firstMatch
        if swiftUIScroll.exists {
            return swiftUIScroll
        }

        let swiftUIContainer = app.otherElements["story-titles-scroll"].firstMatch
        if swiftUIContainer.exists {
            return swiftUIContainer
        }
        
        return legacyTable
    }

    private func waitForLiveStoryTitles() -> Bool {
        let legacyTable = app.tables["story-titles-list"].firstMatch
        if legacyTable.waitForExistence(timeout: 5), legacyTable.isHittable {
            return true
        }

        let swiftUIScroll = app.scrollViews["story-titles-scroll"].firstMatch
        if swiftUIScroll.waitForExistence(timeout: 10) {
            return true
        }

        let swiftUIContainer = app.otherElements["story-titles-scroll"].firstMatch
        if swiftUIContainer.waitForExistence(timeout: 10) {
            return true
        }

        return app.buttons["Show Sites"].waitForExistence(timeout: 10)
    }

    private func waitForLabel(_ label: String, on element: XCUIElement, timeout: TimeInterval = 10) -> Bool {
        let predicate = NSPredicate(format: "label == %@", label)
        let expectation = XCTNSPredicateExpectation(predicate: predicate, object: element)
        return XCTWaiter().wait(for: [expectation], timeout: timeout) == .completed
    }

    private func tapElementCenter(_ element: XCUIElement) {
        XCTAssertTrue(element.exists)

        let frame = element.frame
        if frame.isEmpty {
            element.tap()
            return
        }

        let coordinate = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
            .withOffset(CGVector(dx: frame.midX, dy: frame.midY))
        coordinate.tap()
    }

    private func attachScreenshot(named name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    private func swipeElementLeft(_ element: XCUIElement, distance: CGFloat = 180) {
        XCTAssertTrue(element.exists)

        let frame = element.frame
        XCTAssertFalse(frame.isEmpty)

        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
            .withOffset(CGVector(dx: frame.maxX - 12, dy: frame.midY))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
            .withOffset(CGVector(dx: max(frame.minX + 12, frame.maxX - distance), dy: frame.midY))

        // FeedDetailCardView.swift uses predicted travel to distinguish opening a menu from a full-swipe action.
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.2)
    }

    private func dragUp(on element: XCUIElement, distance: CGFloat) {
        XCTAssertTrue(element.exists)

        let frame = element.frame
        XCTAssertFalse(frame.isEmpty)

        let startY = min(frame.midY + distance / 2, frame.maxY - 20)
        let endY = max(frame.midY - distance / 2, frame.minY + 20)
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
            .withOffset(CGVector(dx: frame.midX, dy: startY))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0))
            .withOffset(CGVector(dx: frame.midX, dy: endY))

        dragArticle(from: start, to: end)
    }

    private func dragArticle(from start: XCUICoordinate, to end: XCUICoordinate) {
        // ReaderUITests.swift starts moving before WebKit selects text, then holds at the
        // destination so momentum cannot turn a partial fade or a peek into a full swipe.
        start.press(forDuration: 0.05, thenDragTo: end,
                    withVelocity: XCUIGestureVelocity(rawValue: 150), thenHoldForDuration: 0.5)
    }

    private var inlineListArguments: [String] {
        ["-story_titles_position", "titles_in_list", "-910002:story_titles_position", "titles_in_list"]
    }

    private func launch(on screen: String, inlineList: Bool = false) {
        app.launchArguments += [
            "-newsblur-ui-testing",
            "-newsblur-ui-test-screen",
            screen,
            "-ApplePersistenceIgnoreState",
            "YES",
        ]
        if inlineList {
            app.launchArguments += inlineListArguments
        }
        app.launch()
    }
}
