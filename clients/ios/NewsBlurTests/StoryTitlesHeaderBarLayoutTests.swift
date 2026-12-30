import XCTest
import UIKit
import SwiftUI

@testable import NewsBlur

@MainActor final class Test_StoryTitlesHeaderBarLayout: XCTestCase {
    private var originalDiscoverDisplay: Any?
    private var originalToolbarPosition: Any?

    override func setUp() {
        super.setUp()
        originalDiscoverDisplay = UserDefaults.standard.object(forKey: "discover_display")
        originalToolbarPosition = UserDefaults.standard.object(forKey: "story_toolbar_position")
        UserDefaults.standard.set("with_icons", forKey: "discover_display")
        UserDefaults.standard.set("bottom", forKey: "story_toolbar_position")
    }

    override func tearDown() {
        UserDefaults.standard.set(originalDiscoverDisplay, forKey: "discover_display")
        UserDefaults.standard.set(originalToolbarPosition, forKey: "story_toolbar_position")
        super.tearDown()
    }

    func test_switchingPrivateFeedsKeepsShortStoryGridsVisible() throws {
        let host = try HeaderDuoTestWindow()
        defer { host.close() }
        let parent = try XCTUnwrap(host.controller.view)
        host.controller.additionalSafeAreaInsets.top = 44
        let header = StoryTitlesHeaderBar()
        header.setup(in: parent)
        // StoryTitlesHeaderBarLayoutTests.swift models a grid whose stories don't fill the screen.
        let grid = UIHostingController(rootView: Text("Story"))
        let content = try XCTUnwrap(grid.view)
        content.translatesAutoresizingMaskIntoConstraints = false
        parent.addSubview(content)
        NSLayoutConstraint.activate([
            content.topAnchor.constraint(equalTo: header.contentTopAnchor),
            content.bottomAnchor.constraint(equalTo: parent.bottomAnchor),
            content.leadingAnchor.constraint(equalTo: parent.leadingAnchor),
            content.trailingAnchor.constraint(equalTo: parent.trailingAnchor)
        ])

        for vertical in [false, true] {
            header.setUsesSystemVerticalBar(vertical)
            host.window.layoutIfNeeded()
            let publicTop = vertical || header.usesFloatingBottomBar ? parent.bounds.minY : header.headerContainer.frame.maxY
            XCTAssertEqual(content.frame.minY, publicTop, accuracy: 0.5)

            header.setPrivateFeed(true)
            host.window.layoutIfNeeded()
            XCTAssertGreaterThan(content.frame.minY, vertical ? parent.safeAreaInsets.top : publicTop)
            XCTAssertLessThan(content.frame.minY, parent.bounds.midY)

            header.setPrivateFeed(false)
            host.window.layoutIfNeeded()
            XCTAssertEqual(content.frame.minY, publicTop, accuracy: 0.5)
        }
    }

    func test_reopeningSearchBeforeCloseAnimationCompletesKeepsFieldVisible() async throws {
        let host = try HeaderDuoTestWindow()
        defer { host.close() }
        let bar = StoryTitlesHeaderBar()
        bar.setup(in: host.controller.view)
        bar.addSearchField(UITextField())
        host.window.layoutIfNeeded()
        UIView.performWithoutAnimation { bar.setSearchActive(true) }
        host.window.layoutIfNeeded()

        // StoryTitlesHeaderBarLayoutTests.swift reproduces a second tap while the close animation is still pending.
        bar.setSearchActive(false)
        try await Task.sleep(nanoseconds: 50_000_000)
        bar.setSearchActive(true)
        try await Task.sleep(nanoseconds: 450_000_000)

        XCTAssertTrue(bar.isSearchActive)
        XCTAssertFalse(bar.searchContainer.isHidden, "The earlier close completion must not hide a newly reopened search")
        XCTAssertGreaterThan(bar.searchContainer.alpha, 0.99)
    }

    func test_activeSearchSurvivesFoldChangesAndRestoresTopToolbarPreference() throws {
        UserDefaults.standard.set("top", forKey: "story_toolbar_position")
        let host = try HeaderDuoTestWindow()
        defer { host.close() }
        let bar = StoryTitlesHeaderBar()
        let field = UITextField()
        bar.setup(in: host.controller.view)
        bar.addSearchField(field)
        UIView.performWithoutAnimation { bar.setSearchActive(true) }
        host.window.layoutIfNeeded()
        field.text = "Duo search"
        XCTAssertTrue(field.becomeFirstResponder())
        defer { field.resignFirstResponder() }

        for vertical in [true, false, true, false] {
            UIView.performWithoutAnimation {
                bar.setUsesSystemVerticalBar(vertical)
                host.window.layoutIfNeeded()
            }
            XCTAssertTrue(bar.isSearchActive)
            XCTAssertTrue(field.isFirstResponder)
            XCTAssertEqual(field.text, "Duo search")
            XCTAssertFalse(bar.headerContainer.isHidden)
            XCTAssertFalse(bar.searchContainer.isHidden)
            XCTAssertEqual(bar.pillBar.isHidden, vertical)
            XCTAssertFalse(bar.usesFloatingBottomBar, "Folding must preserve the user's top-toolbar preference")
            XCTAssertEqual(bar.headerContainer.bounds.height, vertical ? 36 : 72, accuracy: 0.5)
        }
        UIView.performWithoutAnimation { bar.setSearchActive(false) }
        host.window.layoutIfNeeded()
        XCTAssertEqual(bar.headerContainer.bounds.height, 36, accuracy: 0.5)
    }

    func test_nativeMarkReadMenuRetainsVisibleAndAgeActionsWithoutReadingAnything() {
        let bar = StoryTitlesHeaderBar()
        var marks = 0
        bar.markReadHandler = { _ in marks += 1 }
        bar.markReadVisibleHandler = { marks += 1 }
        bar.updateMarkReadMenuFull(title: "this site", showVisibleOption: true, visibleCount: 3)
        XCTAssertEqual(bar.nativeMarkReadMenu.children.map(\.title), [
            "Mark this site as read", "Mark these 3 stories read",
            "Older than 1 day", "Older than 3 days", "Older than 7 days", "Older than 14 days"
        ])
        bar.updateMarkReadMenuFull(title: "everything", showVisibleOption: false, visibleCount: 3)
        XCTAssertEqual(bar.nativeMarkReadMenu.children.count, 5)
        XCTAssertEqual(marks, 0)
    }

    func test_unselectedExpandedPhoneHasNoStoryToolbarOrReservedSpace() throws {
#if targetEnvironment(macCatalyst)
        throw XCTSkip("Expanded iPhone Duo layout is not used by Catalyst")
#else
        for position in ["bottom", "top"] {
            try assertStoryToolbarSelectionStates(phone: true, compact: false,
                                                  position: position, selections: [nil])
        }
#endif
    }

    func test_emptySelectedSourcesRestoreExpandedPhoneStoryToolbar() throws {
#if targetEnvironment(macCatalyst)
        throw XCTSkip("Expanded iPhone Duo layout is not used by Catalyst")
#else
        for position in ["bottom", "top"] {
            try assertStoryToolbarSelectionStates(phone: true, compact: false, position: position,
                                                  selections: [nil, "feed", nil, "everything", nil, "daily_briefing", nil])
        }
#endif
    }

    func test_unselectedCompactPhoneAndPadRetainStoryToolbar() throws {
        for (phone, compact) in [(true, true), (false, false), (false, true)] {
            try assertStoryToolbarSelectionStates(phone: phone, compact: compact,
                                                  position: "bottom", selections: [nil, "feed", nil])
        }
    }

    func test_unselectedSourceStaysHiddenAcrossSearchAndBarChangesThenRestoresSearch() throws {
        let host = try HeaderDuoTestWindow()
        defer { host.close() }
        let header = StoryTitlesHeaderBar()
        header.setup(in: host.controller.view)
        let field = UITextField()
        header.addSearchField(field)
        field.text = "Preserved search"
        UIView.performWithoutAnimation { header.setSearchActive(true) }
        header.setSourceControlsHidden(true)

        for vertical in [false, true, false] {
            UIView.performWithoutAnimation {
                header.setUsesSystemVerticalBar(vertical)
                header.setSearchActive(true)
                host.window.layoutIfNeeded()
            }
            XCTAssertTrue(header.headerContainer.isHidden)
            XCTAssertEqual(header.headerContainer.bounds.height, 0, accuracy: 0.5)
            XCTAssertTrue(header.isSearchActive)
            XCTAssertEqual(field.text, "Preserved search")
        }

        header.setSourceControlsHidden(false)
        host.window.layoutIfNeeded()
        XCTAssertFalse(header.headerContainer.isHidden)
        XCTAssertFalse(header.searchContainer.isHidden)
        XCTAssertEqual(header.headerContainer.bounds.height, (header.usesFloatingBottomBar ? 52 : 36) + 36,
                       accuracy: 0.5)
        XCTAssertEqual(field.text, "Preserved search")
    }

    private func assertStoryToolbarSelectionStates(phone: Bool, compact: Bool, position: String,
                                                  selections: [String?], file: StaticString = #filePath,
                                                  line: UInt = #line) throws {
        UserDefaults.standard.set(position, forKey: "story_toolbar_position")
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoTiledSidebarDetail()
        detail.simulatesPhone = phone
        detail.simulatesCollapsedTitles = false
        detail.isCompact = compact
        detail.appDelegate = app
        app.detailViewController = detail
        let collection = StoriesCollection()
        app.storiesCollection = collection
        let stories = HeaderUnselectedSourceStories()
        stories.appDelegate = app
        stories.storiesCollection = collection
        detail.feedDetailViewController = stories
        stories.loadViewIfNeeded()
        let host = try HeaderDuoTestWindow(controller: stories)
        let header = StoryTitlesHeaderBar()
        stories.storyTitlesHeaderBar = header
        header.setup(in: stories.view)
        let content = UIView()
        content.translatesAutoresizingMaskIntoConstraints = false
        stories.view.addSubview(content)
        NSLayoutConstraint.activate([
            content.topAnchor.constraint(equalTo: header.contentTopAnchor),
            content.bottomAnchor.constraint(equalTo: header.contentBottomAnchor),
            content.leadingAnchor.constraint(equalTo: stories.view.leadingAnchor),
            content.trailingAnchor.constraint(equalTo: stories.view.trailingAnchor)
        ])
        defer {
            host.close()
            host.window.rootViewController = nil
            header.headerContainer.removeFromSuperview()
            detail.feedDetailViewController = nil
            app.detailViewController = nil
            app.storiesCollection = nil
            stories.appDelegate = nil
            stories.storiesCollection = nil
        }

        for selection in selections {
            collection.activeFeed = selection == "feed" ? ["id": 1, "feed_title": "Empty selected feed"] : nil
            collection.activeFolder = selection == "feed" ? nil : selection
            collection.isRiverView = selection != nil && selection != "feed"
            collection.isDailyBriefing = selection == "daily_briefing"

            // StoryTitlesHeaderBarLayoutTests.swift exercises the real layout entry point without loading account data or a reader.
            stories.perform(Selector(("configureAdaptiveStoryToolbar")))
            stories.view.setNeedsLayout()
            stories.view.layoutIfNeeded()

            let hidden = phone && !compact && selection == nil
            let context = "phone=\(phone) compact=\(compact) position=\(position) selection=\(selection ?? "none")"
            XCTAssertFalse(header.usesSystemVerticalBar, "An embedded source pane keeps horizontal controls", file: file, line: line)
            XCTAssertEqual(header.headerContainer.isHidden, hidden, context, file: file, line: line)
            XCTAssertEqual(header.headerContainer.bounds.height, hidden ? 0 : (header.usesFloatingBottomBar ? 52 : 36),
                           accuracy: 0.5, context, file: file, line: line)
            if hidden {
                XCTAssertEqual(content.frame.minY, stories.view.bounds.minY, accuracy: 0.5, context, file: file, line: line)
                XCTAssertEqual(content.frame.maxY, stories.view.safeAreaLayoutGuide.layoutFrame.maxY,
                               accuracy: 0.5, context, file: file, line: line)
            }
            XCTAssertEqual(collection.activeFeedStories?.count ?? 0, 0,
                           "Toolbar visibility must depend on source selection, not whether stories have arrived", file: file, line: line)
        }
    }

    func test_expandedPhoneOptionsExposeRegularLayoutsAndFourGridColumns() throws {
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail
        let collection = StoriesCollection()
        collection.activeFeed = ["id": 1, "feed_title": "Synthetic Duo feed"]
        app.storiesCollection = collection
        let stories = HeaderDuoStories()
        stories.appDelegate = app
        stories.storiesCollection = collection
        let navigation = HeaderDuoMenuNavigation(rootViewController: stories)
        detail.feedDetailViewController = stories
        app.feedsNavigationController = navigation

        stories.doOpenOptionsMenu(UIBarButtonItem(title: "Options", style: .plain, target: nil, action: nil))

        let menu = try XCTUnwrap((navigation.capturedPresentation as? UINavigationController)?.topViewController as? MenuViewController)
        let items = try XCTUnwrap(menu.value(forKey: "items") as? [[String: Any]])
        let choices = items.compactMap { $0["segmentTitles"] as? [String] }
        XCTAssertTrue(choices.contains(["layout-split.png", "layout-top2.png", "layout-full.png", "layout-list.png", "layout-magazine.png", "layout-grid.png"]), "Expanded Duo should offer every regular reader layout")
        XCTAssertTrue(choices.contains(["Auto", "1", "2", "3", "4"]), "Expanded Duo should offer all grid column counts")
    }

    func test_compactPadOptionsKeepAllLayoutsAndGridColumns() throws {
        for compact in [false, true] {
            let app = NewsBlurAppDelegate()
            let detail = HeaderPadGridDetail()
            detail.appDelegate = app
            detail.isCompact = compact
            detail.traitOverrides.horizontalSizeClass = compact ? .compact : .regular
            detail.traitOverrides.verticalSizeClass = .regular
            app.detailViewController = detail
            let collection = StoriesCollection()
            collection.activeFeed = ["id": 1, "feed_title": "Synthetic iPad feed"]
            app.storiesCollection = collection
            let stories = HeaderDuoStories()
            stories.appDelegate = app
            stories.storiesCollection = collection
            let navigation = HeaderDuoMenuNavigation(rootViewController: stories)
            detail.feedDetailViewController = stories
            app.feedsNavigationController = navigation

            stories.doOpenOptionsMenu(UIBarButtonItem(title: "Options", style: .plain, target: nil, action: nil))

            let menu = try XCTUnwrap((navigation.capturedPresentation as? UINavigationController)?.topViewController as? MenuViewController)
            let items = try XCTUnwrap(menu.value(forKey: "items") as? [[String: Any]])
            let choices = items.compactMap { $0["segmentTitles"] as? [String] }
            XCTAssertTrue(choices.contains(["layout-split.png", "layout-top2.png", "layout-full.png", "layout-list.png", "layout-magazine.png", "layout-grid.png"]), "An iPad must retain all layout choices when compact=\(compact)")
            XCTAssertTrue(choices.contains(["Auto", "1", "2", "3", "4"]), "An iPad must retain all grid column counts when compact=\(compact)")
        }
    }

    func test_expandedPhoneStoryListOffersSidebarInOverlayMode() throws {
        guard UIDevice.current.userInterfaceIdiom == .phone else { throw XCTSkip("Requires a phone test host") }
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let oldDetail = app.detailViewController
        defer { app.detailViewController = oldDetail }
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = false
        let stories = HeaderDuoStories()
        stories.appDelegate = app
        stories.settingsBarButton = UIBarButtonItem(title: "Settings", style: .plain, target: nil, action: nil)
        detail.feedDetailViewController = stories
        app.detailViewController = detail

        stories.updateSidebarButton(for: .secondaryOnly)

        let buttons = (detail.feedDetailNavigationItem.leftBarButtonItems ?? []) + (detail.feedDetailNavigationItem.rightBarButtonItems ?? [])
        XCTAssertTrue(buttons.contains { $0.accessibilityLabel == "Sidebar" }, "Expanded Duo needs a control to recover the hidden sidebar")
    }

    func test_tiledExpandedPhoneOffersAVisibleActionToReturnToReadingColumns() throws {
        for phone in [true, false] {
            for style in [UISplitViewController.Style.doubleColumn, .tripleColumn] {
                for collapsed in [true, false] {
                    let app = NewsBlurAppDelegate()
                    let detail = HeaderDuoTiledSidebarDetail()
                    detail.simulatesPhone = phone
                    detail.simulatesCollapsedTitles = collapsed
                    detail.appDelegate = app
                    detail.isCompact = false
                    app.detailViewController = detail
                    app.splitViewController = SplitViewController(style: style)
                    let stories = HeaderDuoStories()
                    stories.fixtureApp = app
                    stories.appDelegate = app
                    stories.settingsBarButton = UIBarButtonItem(title: "Settings", style: .plain, target: nil, action: nil)
                    detail.feedDetailViewController = stories

                    stories.updateSidebarButton(for: .oneBesideSecondary)

                    // StoryTitlesHeaderBarLayoutTests.swift checks the shared, displayed item rather than a retained hidden button.
                    XCTAssertTrue(detail.feedDetailNavigationItem === detail.storiesNavigationItem)
                    let visibleButtons = detail.navigationItem.leftBarButtonItems ?? []
                    let sidebar = visibleButtons.first { $0.accessibilityLabel == "Sidebar" }
                    if phone && style == .doubleColumn {
                        let sidebar = try XCTUnwrap(sidebar, "Tiled Feeds must leave a visible action to restore the reading columns")
                        if collapsed {
                            XCTAssertTrue(sidebar.target as? DetailViewController === detail)
                            XCTAssertEqual(sidebar.action, #selector(DetailViewController.toggleStoryTitles(_:)))
                        } else {
                            XCTAssertTrue(sidebar.target as? FeedDetailViewController === stories)
                            XCTAssertEqual(sidebar.action, #selector(BaseViewController.toggleFeeds(_:)))
                        }
                    } else {
                        XCTAssertNil(sidebar, "Ordinary tiled iPad and triple-column layouts retain their existing controls")
                    }
                }
            }
        }
    }

    func test_moveToMenuExcludesVirtualFoldersAndKeepsRealDestinations() throws {
        let app = NewsBlurAppDelegate()
        app.dictFoldersArray = NSMutableArray(array: [
            "discover_sites", "daily_briefing", "dashboard", "infrequent", "everything",
            "river_global", "river_blurblogs", "saved_stories", "read_stories", "widget_stories", "saved_searches",
            "Technology", "Technology ▸ iOS", "discover_sites_notes", "daily_briefing_notes"
        ])
        let stories = HeaderDuoStories()
        stories.appDelegate = app
        let navigation = HeaderDuoMenuNavigation()

        // StoryTitlesHeaderBarLayoutTests.swift builds the actual Move To menu without invoking any move handler.
        stories.openMoveView(navigation)

        let menu = try XCTUnwrap(navigation.capturedShownController as? MenuViewController)
        let items = try XCTUnwrap(menu.value(forKey: "items") as? [[String: Any]])
        let titles = items.compactMap { $0["title"] as? String }.map {
            $0.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        XCTAssertEqual(titles, ["New Folder", "Top Level", "Technology", "iOS", "discover_sites_notes", "daily_briefing_notes"],
                       "Internal discovery and briefing entries are not destinations for subscribed feeds")
    }

    func test_duoVerticalBarDoesNotActivateStandaloneCompactPhoneHeader() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        guard UIDevice.current.userInterfaceIdiom == .phone else { throw XCTSkip("Requires a phone test host") }
        let stories = HeaderDuoStories()
        let navigation = CompactPhoneNavigationController(rootViewController: stories)
        navigation.traitOverrides.verticalSizeClass = .compact
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        host.window.layoutIfNeeded()
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection) else {
            throw XCTSkip("Requires Duo closed or partial with a system vertical bar")
        }
        navigation.view.setNeedsLayout()
        navigation.view.layoutIfNeeded()

        XCTAssertTrue(navigation.compactNavigationBar.isHidden, "Duo must keep its managed side navigation instead of adding a standalone top header")
        XCTAssertLessThanOrEqual(stories.additionalSafeAreaInsets.top, 0.5,
                                "The standalone compact-phone header must not add a positive top inset on Duo")
    }

    func test_verticalStoryNavigationCoversTopGapWithCurrentTheme() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let stories = HeaderDuoStories()
        stories.title = "All Site Stories"
        let navigation = CompactPhoneNavigationController(rootViewController: stories)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection) else {
            throw XCTSkip("Requires a Duo pose with a system vertical bar")
        }
        // StoryTitlesHeaderBarLayoutTests.swift recreates the opaque shared bar configured in FeedsObjCViewController.m.
        navigation.navigationBar.isTranslucent = false
        navigation.view.backgroundColor = .clear
        host.window.backgroundColor = .magenta

        for (name, color) in [("sepia", UIColor(red: 0.95, green: 0.89, blue: 0.8, alpha: 1)),
                              ("dark", UIColor(red: 0.13, green: 0.14, blue: 0.15, alpha: 1))] {
            stories.view.backgroundColor = color
            let appearance = UINavigationBarAppearance()
            appearance.configureWithOpaqueBackground()
            appearance.backgroundColor = color
            navigation.navigationBar.barTintColor = color
            navigation.navigationBar.backgroundColor = color
            navigation.navigationBar.standardAppearance = appearance
            navigation.navigationBar.scrollEdgeAppearance = appearance
            navigation.navigationBar.compactAppearance = appearance
            navigation.navigationBar.compactScrollEdgeAppearance = appearance
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()

            let screenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
                host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
            }
            let attachment = XCTAttachment(image: screenshot)
            attachment.name = "duo-standalone-navigation-top-\(name)"
            attachment.lifetime = .keepAlways
            add(attachment)
            let point = CGPoint(x: host.window.bounds.midX, y: 2)
            let sample = try sampledRGB(screenshot, at: point)
            var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0, alpha: CGFloat = 0
            XCTAssertTrue(color.getRed(&red, green: &green, blue: &blue, alpha: &alpha))
            XCTAssertTrue(zip(sample, [red, green, blue]).allSatisfy { abs($0.0 - $0.1) < 0.03 },
                          "The vertical navigation's exposed top edge must follow \(name), not reveal its parent's background; actual RGB \(sample)")
        }
    }

    func test_closedStoryListStartsBelowItsTitleWithoutAnEmptyTopBand() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let root = UIViewController()
        root.title = "All"
        let stories = HeaderDuoStories()
        // StoryTitlesHeaderBarLayoutTests.swift mirrors MainInterface.storyboard's story-list edges and table constraints.
        stories.edgesForExtendedLayout = .bottom
        let table = UITableView(frame: .zero, style: .plain)
        let dataSource = HeaderDuoGeometryRows()
        table.dataSource = dataSource
        table.rowHeight = 72
        table.translatesAutoresizingMaskIntoConstraints = false
        stories.view.addSubview(table)
        stories.storyTitlesTable = table
        NSLayoutConstraint.activate([
            table.topAnchor.constraint(equalTo: stories.view.topAnchor),
            table.bottomAnchor.constraint(equalTo: stories.view.bottomAnchor),
            table.leadingAnchor.constraint(equalTo: stories.view.safeAreaLayoutGuide.leadingAnchor),
            table.trailingAnchor.constraint(equalTo: stories.view.safeAreaLayoutGuide.trailingAnchor)
        ])
        let title = UILabel()
        title.text = "All Site Stories"
        title.font = .systemFont(ofSize: 17, weight: .semibold)
        title.sizeToFit()
        stories.navigationItem.titleView = title
        stories.toolbarItems = [UIBarButtonItem(barButtonSystemItem: .search, target: nil, action: nil)]
        let navigation = CompactPhoneNavigationController(rootViewController: root)
        navigation.navigationBar.isTranslucent = false
        navigation.setToolbarHidden(false, animated: false)
        navigation.pushViewController(stories, animated: false)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection),
              navigation.traitCollection.horizontalSizeClass == .compact else {
            throw XCTSkip("Requires closed Duo with a native vertical bar")
        }
        table.reloadData()
        host.window.layoutIfNeeded()
        table.setContentOffset(CGPoint(x: 0, y: -table.adjustedContentInset.top), animated: false)
        host.window.layoutIfNeeded()

        let barFrame = navigation.navigationBar.convert(navigation.navigationBar.bounds, to: host.window)
        let titleFrame = title.convert(title.bounds, to: host.window)
        let firstRowFrame = table.convert(table.rectForRow(at: IndexPath(row: 0, section: 0)), to: host.window)
        let windowTop = host.window.safeAreaInsets.top
        let geometry = XCTAttachment(string: "window=\(host.window.bounds), safe=\(host.window.safeAreaInsets)\nnav=\(barFrame), title=\(titleFrame), firstRow=\(firstRowFrame)\ncontroller=\(stories.view.frame), safe=\(stories.view.safeAreaInsets), tableAdjusted=\(table.adjustedContentInset)\nstatus=\(String(describing: host.window.windowScene?.statusBarManager?.statusBarFrame)), hidden=\(String(describing: host.window.windowScene?.statusBarManager?.isStatusBarHidden))")
        geometry.name = "duo-story-list-empty-top-band-geometry"
        geometry.lifetime = .keepAlways
        add(geometry)
        let screenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
            host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
        }
        let image = XCTAttachment(image: screenshot)
        image.name = "duo-story-list-empty-top-band"
        image.lifetime = .keepAlways
        add(image)

        XCTAssertEqual(barFrame.minY, windowTop, accuracy: 1,
                       "Closed Duo must not reserve a horizontal status-bar band above its native title")
        XCTAssertEqual(firstRowFrame.minY, windowTop + barFrame.height, accuracy: 1,
                       "The first story must follow the native title without a second blank top band")
        XCTAssertTrue(title.isDescendant(of: navigation.navigationBar))
        XCTAssertFalse(title.isHidden)
        XCTAssertGreaterThan(titleFrame.width, 0)
        XCTAssertGreaterThan(titleFrame.height, 0)
        XCTAssertGreaterThanOrEqual(firstRowFrame.minY, titleFrame.maxY,
                                    "Removing the gap must not place stories underneath the visible title")
        XCTAssertFalse(navigation.isNavigationBarHidden)
        XCTAssertFalse(navigation.isToolbarHidden)
        XCTAssertTrue(navigation.navigationBar.backItem === root.navigationItem,
                      "The native Back item must remain available while the title is visible")

        table.setContentOffset(CGPoint(x: 0, y: 96), animated: false)
        let scrolledOffset = table.contentOffset
        let scrolledRow = IndexPath(row: 2, section: 0)
        let scrolledFrame = table.convert(table.rectForRow(at: scrolledRow), to: host.window)
        for _ in 0..<4 {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
        }
        XCTAssertEqual(table.contentOffset.y, scrolledOffset.y, accuracy: 1,
                       "Repeated layout must not drift a scrolled story list")
        XCTAssertEqual(table.convert(table.rectForRow(at: scrolledRow), to: host.window).minY,
                       scrolledFrame.minY, accuracy: 1)
        let scrolledImage = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
            host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
        }
        let scrolledAttachment = XCTAttachment(image: scrolledImage)
        scrolledAttachment.name = "duo-story-list-top-band-scrolled"
        scrolledAttachment.lifetime = .keepAlways
        add(scrolledAttachment)

        let reader = HeaderDuoRetainedReader()
        navigation.pushViewController(reader, animated: false)
        host.window.layoutIfNeeded()
        XCTAssertEqual(stories.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "The closed story-list correction must relinquish its inset when the reader takes over")
        XCTAssertEqual(reader.additionalSafeAreaInsets.top, 0, accuracy: 0.5)
        navigation.popViewController(animated: false)
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.navigationBar.convert(navigation.navigationBar.bounds, to: host.window).minY,
                       windowTop, accuracy: 1)
        XCTAssertEqual(title.convert(title.bounds, to: host.window).minY, titleFrame.minY, accuracy: 1)
        XCTAssertEqual(table.contentOffset.y, scrolledOffset.y, accuracy: 1,
                       "Returning from the reader must preserve the scrolled position")

        navigation.traitOverrides.horizontalSizeClass = .regular
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(stories.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "Expanded layouts must keep their normal native title insets")
        withExtendedLifetime(dataSource) {}
    }

    func test_closedStoryNavigationDoesNotPaintOverCollapsedNativeTitle() async throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let theme = UIColor(red: 0.84, green: 0.62, blue: 0.35, alpha: 1)
        let storyColor = UIColor(red: 0.125, green: 0.75, blue: 0.25, alpha: 1)
        let root = UIViewController()
        root.title = "All"
        let stories = HeaderDuoStories()
        stories.edgesForExtendedLayout = .all
        stories.view.backgroundColor = storyColor
        let rows = HeaderDuoGeometryRows()
        rows.backgroundColor = storyColor
        rows.rowCount = 60
        let table = UITableView(frame: .zero, style: .plain)
        table.backgroundColor = storyColor
        table.dataSource = rows
        table.rowHeight = 72
        table.translatesAutoresizingMaskIntoConstraints = false
        stories.view.addSubview(table)
        stories.storyTitlesTable = table
        NSLayoutConstraint.activate([
            table.topAnchor.constraint(equalTo: stories.view.topAnchor),
            table.bottomAnchor.constraint(equalTo: stories.view.bottomAnchor),
            table.leadingAnchor.constraint(equalTo: stories.view.safeAreaLayoutGuide.leadingAnchor),
            table.trailingAnchor.constraint(equalTo: stories.view.safeAreaLayoutGuide.trailingAnchor)
        ])
        let title = UILabel()
        title.text = "Engadget"
        title.sizeToFit()
        stories.navigationItem.titleView = title
        let navigation = CompactPhoneNavigationController(rootViewController: root)
        let bar = navigation.navigationBar
        bar.isTranslucent = true
        bar.backgroundColor = theme
        bar.barTintColor = theme
        let expandedAppearance = UINavigationBarAppearance()
        expandedAppearance.configureWithOpaqueBackground()
        expandedAppearance.backgroundColor = theme
        let collapsedAppearance = UINavigationBarAppearance()
        collapsedAppearance.configureWithTransparentBackground()
        func useAppearance(_ appearance: UINavigationBarAppearance) {
            bar.standardAppearance = appearance
            bar.scrollEdgeAppearance = appearance
            bar.compactAppearance = appearance
            bar.compactScrollEdgeAppearance = appearance
        }
        useAppearance(expandedAppearance)
        navigation.pushViewController(stories, animated: false)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection),
              navigation.traitCollection.horizontalSizeClass == .compact else {
            throw XCTSkip("Requires closed Duo with a native vertical bar")
        }
        table.reloadData()
        host.window.layoutIfNeeded()
        let expandedTopOffset = table.contentOffset.y
        func capture(_ name: String, expected: UIColor) throws {
            let frame = bar.convert(bar.bounds, to: host.window)
            let point = CGPoint(x: table.convert(table.bounds, to: host.window).maxX - 24, y: frame.midY)
            XCTAssertTrue(table.convert(table.bounds, to: host.window).contains(point),
                          "The synthetic story surface must extend beneath the native title, as in the real collapsed list")
            let screenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
                host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
            }
            let attachment = XCTAttachment(image: screenshot)
            attachment.name = "duo-native-title-surface-\(name)"
            attachment.lifetime = .keepAlways
            add(attachment)
            let geometry = XCTAttachment(string: "\(name): offset=\(table.contentOffset), adjusted=\(table.adjustedContentInset), expandedOffset=\(expandedTopOffset), table=\(table.convert(table.bounds, to: host.window)), bar=\(frame), title=\(title.convert(title.bounds, to: host.window))")
            geometry.name = "duo-native-title-surface-geometry-\(name)"
            geometry.lifetime = .keepAlways
            add(geometry)
            let rgb = try sampledRGB(screenshot, at: point)
            var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0, alpha: CGFloat = 0
            XCTAssertTrue(expected.getRed(&red, green: &green, blue: &blue, alpha: &alpha))
            XCTAssertTrue(zip(rgb, [red, green, blue]).allSatisfy { abs($0.0 - $0.1) < 0.035 },
                          "\(name) must render the correct surface beneath the system title; actual RGB \(rgb)")
        }
        func scroll(to offset: CGFloat) async throws {
            table.setContentOffset(CGPoint(x: 0, y: offset), animated: true)
            let deadline = Date().addingTimeInterval(2)
            while abs(table.contentOffset.y - offset) > 0.5, Date() < deadline {
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            XCTAssertEqual(table.contentOffset.y, offset, accuracy: 0.5)
        }
        try capture("expanded", expected: theme)
        // StoryTitlesHeaderBarLayoutTests.swift models the observed native collapse using public appearance/title state, never private UIKit subview mutations.
        title.isHidden = true
        useAppearance(collapsedAppearance)
        try await scroll(to: 651)
        XCTAssertEqual(bar.backgroundColor?.cgColor.alpha ?? 0, 0,
                       "A fixed navigation UIView fill must not cover the stories after UIKit collapses its own title/background")
        try capture("collapsed", expected: storyColor)
        title.isHidden = false
        useAppearance(expandedAppearance)
        // StoryTitlesHeaderBarLayoutTests.swift returns to the expanded offset; the collapsed adjusted inset is zero and would stop before UIKit reveals the title.
        try await scroll(to: expandedTopOffset)
        func isTitleVisible() -> Bool {
            var ancestor: UIView? = title
            while let view = ancestor {
                if view.isHidden || (view.layer.presentation()?.opacity ?? view.layer.opacity) < 0.99 { return false }
                if view === host.window { break }
                ancestor = view.superview
            }
            let frame = title.convert(title.bounds, to: host.window)
            let barFrame = bar.convert(bar.bounds, to: host.window)
            return title.window === host.window && frame.height > 0 && frame.minY >= barFrame.minY && frame.maxY <= barFrame.maxY
        }
        let titleDeadline = Date().addingTimeInterval(2)
        while !isTitleVisible(), Date() < titleDeadline {
            try await Task.sleep(nanoseconds: 20_000_000)
        }
        XCTAssertTrue(isTitleVisible(), "Returning to the expanded top offset must reveal the actual native title before its theme is sampled")
        try capture("returned-to-top", expected: theme)
        XCTAssertTrue(title.isDescendant(of: bar))
        XCTAssertTrue(bar.backItem === root.navigationItem)

        title.isHidden = true
        useAppearance(collapsedAppearance)
        table.setContentOffset(CGPoint(x: 0, y: 651), animated: false)
        let reader = HeaderDuoRetainedReader()
        navigation.pushViewController(reader, animated: false)
        bar.backgroundColor = .clear
        host.window.layoutIfNeeded()
        XCTAssertEqual(bar.backgroundColor?.cgColor.alpha ?? 0, 0,
                       "A reader's explicit transparent title bar must remain transparent")
        navigation.popViewController(animated: false)
        try capture("collapsed-after-reader-return", expected: storyColor)
        withExtendedLifetime(rows) {}
    }

    func test_verticalStoryNavigationRestoresContainerWhenReaderOrHiddenBarTakesOver() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let navigation = CompactPhoneNavigationController(rootViewController: UIViewController())
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection) else {
            throw XCTSkip("Requires a Duo pose with a system vertical bar")
        }
        let original = UIColor.purple
        let theme = UIColor.brown
        navigation.view.backgroundColor = original
        navigation.navigationBar.barTintColor = theme
        let stories = HeaderDuoStories()
        navigation.pushViewController(stories, animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.view.backgroundColor, theme)

        let readerAppearance = UINavigationBarAppearance()
        readerAppearance.configureWithTransparentBackground()
        let readerBackgroundColor = readerAppearance.backgroundColor
        let readerBackgroundEffect = readerAppearance.backgroundEffect
        let readerBackgroundImage = readerAppearance.backgroundImage
        navigation.navigationBar.standardAppearance = readerAppearance
        navigation.navigationBar.backgroundColor = .clear
        navigation.pushViewController(HeaderDuoRetainedReader(), animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.view.backgroundColor, original, "The story-list container fill must not carry into the reader")
        XCTAssertEqual(navigation.navigationBar.backgroundColor, .clear)
        XCTAssertEqual(navigation.navigationBar.standardAppearance.backgroundColor, readerBackgroundColor)
        XCTAssertEqual(navigation.navigationBar.standardAppearance.backgroundEffect, readerBackgroundEffect)
        XCTAssertEqual(navigation.navigationBar.standardAppearance.backgroundImage, readerBackgroundImage)

        navigation.popViewController(animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.view.backgroundColor, theme)
        // StoryTitlesHeaderBarLayoutTests.swift models ThemeManager refreshing the outer color while the native story list owns the bar.
        navigation.navigationBar.backgroundColor = theme
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.navigationBar.backgroundColor?.cgColor.alpha ?? 0, 0,
                       "A theme refresh must not reintroduce the fixed collapsed-title overlay")
        navigation.setNavigationBarHidden(true, animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.view.backgroundColor, original, "A hidden bar must relinquish its container fill")
        XCTAssertEqual(navigation.navigationBar.backgroundColor, theme,
                       "Leaving the managed native title must restore the prior outer fill")
    }

    func test_fullscreenTitlesOverlayRemovesOnlyTheOwningDuosRedundantStatusBand() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoFullscreenTitleOwner()
        detail.appDelegate = app
        app.detailViewController = detail
        let titles = HeaderDuoFullscreenTitleStories()
        titles.appDelegate = app
        let measured = HeaderDuoMeasuredSafeAreaView(frame: CGRect(x: 0, y: 58, width: 322, height: 611))
        measured.owner = titles
        measured.nativeSafeTop = 24
        titles.view = measured
        let navigation = HeaderDuoHorizontalBarNavigation(rootViewController: titles)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            app.detailViewController = nil
        }
        guard Utilities.usesSystemVerticalBar(host.window.traitCollection), host.window.safeAreaInsets.top == 0 else {
            throw XCTSkip("Requires a Duo window whose status is in the side rail")
        }
        // StoryTitlesHeaderBarLayoutTests.swift reproduces live148b: horizontal primary traits, bar y24/h58, title root y58 and safeTop24.
        navigation.reportsHorizontalBarTraits = true
        XCTAssertFalse(Utilities.usesSystemVerticalBar(navigation.traitCollection))
        titles.view.frame = CGRect(x: 0, y: 58, width: 322, height: 611)
        navigation.navigationBar.frame = CGRect(x: 0, y: 24, width: 322, height: 58)
        let layout = VerticalNavigationTitleLayout()
        defer { layout.restore() }
        for _ in 0..<3 { layout.update(navigation: navigation, controller: titles, enabled: true) }
        XCTAssertEqual(navigation.navigationBar.frame.minY, 0, accuracy: 0.5)
        XCTAssertEqual(titles.additionalSafeAreaInsets.top, -24, accuracy: 0.5)
        XCTAssertEqual(measured.safeAreaInsets.top, 0, accuracy: 0.5,
                       "The overlay starts below its 58pt title; it must not reserve another horizontal status band")
        XCTAssertEqual(titles.view.convert(CGPoint(x: 0, y: measured.safeAreaInsets.top), to: host.window).y, 58, accuracy: 0.5)

        detail.fullscreen = false
        layout.update(navigation: navigation, controller: titles, enabled: true)
        XCTAssertEqual(navigation.navigationBar.frame.minY, 24, accuracy: 0.5,
                       "Unrelated horizontal navigation must retain its system positioning")
        XCTAssertEqual(titles.additionalSafeAreaInsets.top, 0, accuracy: 0.5)
        XCTAssertEqual(measured.safeAreaInsets.top, 24, accuracy: 0.5)
    }

    func test_verticalTitleStatusCompensationSurvivesNativeMinimization() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let controller = UIViewController()
        let measuredView = HeaderDuoMeasuredSafeAreaView(frame: CGRect(x: 0, y: 0, width: 951, height: 669))
        measuredView.owner = controller
        controller.view = measuredView
        controller.edgesForExtendedLayout = .all
        let title = UILabel()
        title.text = "Feeds · Engadget"
        title.sizeToFit()
        controller.navigationItem.titleView = title
        let navigation = UINavigationController(rootViewController: controller)
        navigation.navigationBar.isTranslucent = true
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection),
              navigation.traitCollection.horizontalSizeClass == .regular,
              host.window.safeAreaInsets.top == 0 else {
            throw XCTSkip("Requires the measured expanded Duo configuration with status in the side rail")
        }
        let layout = VerticalNavigationTitleLayout()
        defer { layout.restore() }
        let bar = navigation.navigationBar
        // StoryTitlesHeaderBarLayoutTests.swift replays gap95's public geometry: after initial correction, the outer bar remains 58 while native safe top changes 58→24→58.
        // No private UIKit title views are mutated; our own title's visibility and measured safe area supply the native transition's inputs.
        for originalPadding in [CGFloat(0), CGFloat(6)] {
            controller.additionalSafeAreaInsets.top = originalPadding
            measuredView.nativeSafeTop = 82
            controller.view.frame = navigation.view.bounds
            bar.frame = CGRect(x: 0, y: 24, width: navigation.view.bounds.width, height: 58)
            // StoryTitlesHeaderBarLayoutTests.swift reproduces layout96's startup fade: an onscreen title at alpha0 is not a minimized title.
            title.alpha = 0
            layout.update(navigation: navigation, controller: controller, enabled: true, titleContent: title)
            XCTAssertEqual(bar.frame.minY, 0, accuracy: 0.5)
            XCTAssertEqual(controller.additionalSafeAreaInsets.top, originalPadding - 24, accuracy: 0.5,
                           "A startup fade must remove only the measured status offset, not all 82pt of native title space")
            XCTAssertEqual(measuredView.safeAreaInsets.top, 58 + originalPadding, accuracy: 0.5,
                           "The title that is fading onscreen still reserves its normal height")
            title.alpha = 1
            measuredView.nativeSafeTop = 58
            for _ in 0..<3 { layout.update(navigation: navigation, controller: controller, enabled: true, titleContent: title) }
            XCTAssertEqual(controller.additionalSafeAreaInsets.top, originalPadding, accuracy: 0.5,
                           "The settled visible title already excludes the status offset, as measured in gap95")
            XCTAssertEqual(measuredView.safeAreaInsets.top, 58 + originalPadding, accuracy: 0.5)

            for _ in 0..<2 {
                measuredView.nativeSafeTop = 24
                title.transform = CGAffineTransform(translationX: 0, y: -58)
                title.alpha = 0
                for _ in 0..<3 { layout.update(navigation: navigation, controller: controller, enabled: true, titleContent: title) }
                XCTAssertEqual(bar.frame.height, 58, accuracy: 0.5,
                               "The native outer frame stays full-height while its own title content minimizes")
                XCTAssertEqual(controller.additionalSafeAreaInsets.top, originalPadding - 24, accuracy: 0.5,
                               "Native minimization must compensate the status inset that remains after the title disappears")
                XCTAssertEqual(measuredView.safeAreaInsets.top, originalPadding, accuracy: 0.5,
                               "The scrolled story column must reach the protected top without a 24pt status strip")

                measuredView.nativeSafeTop = 58
                title.transform = .identity
                title.alpha = 1
                for _ in 0..<3 { layout.update(navigation: navigation, controller: controller, enabled: true, titleContent: title) }
                XCTAssertEqual(controller.additionalSafeAreaInsets.top, originalPadding, accuracy: 0.5)
                XCTAssertEqual(measuredView.safeAreaInsets.top, 58 + originalPadding, accuracy: 0.5,
                               "Reverse scrolling restores space for the real title without adding the old status band")
            }
            layout.restore()
            XCTAssertEqual(controller.additionalSafeAreaInsets.top, originalPadding, accuracy: 0.5,
                           "Leaving the vertical title must restore preexisting app padding")
        }
    }

    func test_expandedSharedTitleStartsAtProtectedTopWithoutEmptyBand() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail

        let rows = HeaderDuoGeometryRows()
        let table = UITableView(frame: .zero, style: .plain)
        table.dataSource = rows
        table.rowHeight = 72
        table.translatesAutoresizingMaskIntoConstraints = false
        let reader = UIView()
        reader.backgroundColor = .secondarySystemBackground
        reader.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(table)
        detail.view.addSubview(reader)
        // StoryTitlesHeaderBarLayoutTests.swift mirrors MainInterface.storyboard's two columns below Detail's shared safe-area top.
        NSLayoutConstraint.activate([
            table.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor),
            table.leadingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.leadingAnchor),
            table.widthAnchor.constraint(equalTo: detail.view.widthAnchor, multiplier: 0.5),
            table.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            reader.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor),
            reader.leadingAnchor.constraint(equalTo: table.trailingAnchor),
            reader.trailingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.trailingAnchor),
            reader.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor)
        ])
        let title = UILabel()
        title.text = "All Site Stories"
        title.font = .systemFont(ofSize: 17, weight: .semibold)
        title.sizeToFit()
        detail.navigationItem.titleView = title
        let readerAction = UIBarButtonItem(barButtonSystemItem: .action, target: nil, action: nil)
        detail.toolbarItems = [readerAction]
        let navigation = DetailNavigationController(rootViewController: detail)
        navigation.navigationBar.isTranslucent = true
        let appearance = UINavigationBarAppearance()
        appearance.configureWithTransparentBackground()
        navigation.navigationBar.standardAppearance = appearance
        navigation.navigationBar.scrollEdgeAppearance = appearance
        navigation.navigationBar.compactAppearance = appearance
        navigation.navigationBar.backgroundColor = .clear
        navigation.setToolbarHidden(false, animated: false)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection),
              navigation.traitCollection.horizontalSizeClass == .regular else {
            throw XCTSkip("Requires expanded Duo with a native vertical bar")
        }
        table.reloadData()
        host.window.layoutIfNeeded()
        table.setContentOffset(CGPoint(x: 0, y: -table.adjustedContentInset.top), animated: false)

        for name in ["All Site Stories", "Daily Briefing"] {
            title.text = name
            title.sizeToFit()
            navigation.navigationBar.setNeedsLayout()
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            let barFrame = navigation.navigationBar.convert(navigation.navigationBar.bounds, to: host.window)
            let titleFrame = title.convert(title.bounds, to: host.window)
            let rowFrame = table.convert(table.rectForRow(at: IndexPath(row: 0, section: 0)), to: host.window)
            let readerFrame = reader.convert(reader.bounds, to: host.window)
            let protectedTop = host.window.bounds.minY + host.window.safeAreaInsets.top
            let geometry = XCTAttachment(string: "title=\(name), window=\(host.window.bounds), safe=\(host.window.safeAreaInsets)\nnav=\(barFrame), title=\(titleFrame), firstRow=\(rowFrame), reader=\(readerFrame)\ndetail=\(detail.view.frame), safe=\(detail.view.safeAreaInsets), additional=\(detail.additionalSafeAreaInsets), tableAdjusted=\(table.adjustedContentInset)")
            geometry.name = "duo-expanded-shared-title-geometry-\(name)"
            geometry.lifetime = .keepAlways
            add(geometry)
            let screenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
                host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
            }
            let attachment = XCTAttachment(image: screenshot)
            attachment.name = "duo-expanded-shared-title-\(name)"
            attachment.lifetime = .keepAlways
            add(attachment)

            XCTAssertEqual(barFrame.minY, protectedTop, accuracy: 1,
                           "Expanded Duo must not retain a horizontal status-band offset above its shared title")
            XCTAssertEqual(rowFrame.minY, protectedTop + barFrame.height, accuracy: 1)
            XCTAssertEqual(readerFrame.minY, rowFrame.minY, accuracy: 1,
                           "Both expanded columns must begin below the same visible native title")
            XCTAssertTrue(title.isDescendant(of: navigation.navigationBar))
            XCTAssertFalse(title.isHidden)
            XCTAssertGreaterThan(titleFrame.height, 0)
            let pixel = 1 / max(1, host.window.traitCollection.displayScale)
            XCTAssertGreaterThanOrEqual(rowFrame.minY + pixel, titleFrame.maxY)
            XCTAssertTrue(detail.feedDetailNavigationItem === detail.storiesNavigationItem)
            XCTAssertTrue(detail.toolbarItems?.first === readerAction,
                          "The shared title must leave reader ownership of the native side actions intact")
            XCTAssertEqual(navigation.navigationBar.standardAppearance.backgroundColor, appearance.backgroundColor)
            XCTAssertEqual(navigation.navigationBar.standardAppearance.backgroundEffect, appearance.backgroundEffect)
        }

        detail.simulatesCompact = true
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(detail.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "Folding to the compact navigation stack must release the shared Detail correction")
        detail.simulatesCompact = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(navigation.navigationBar.convert(navigation.navigationBar.bounds, to: host.window).minY,
                       host.window.safeAreaInsets.top, accuracy: 1)

        detail.simulatesDiscovery = true
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(detail.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "Discover must receive the shared Detail's original inset")
        detail.simulatesDiscovery = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()

        navigation.setNavigationBarHidden(true, animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertEqual(detail.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "A hidden native title must release the correction")
        navigation.setNavigationBarHidden(false, animated: false)
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()

        let other = UIViewController()
        navigation.pushViewController(other, animated: false)
        host.window.layoutIfNeeded()
        XCTAssertEqual(detail.additionalSafeAreaInsets.top, 0, accuracy: 0.5,
                       "A new navigation owner must not retain the shared Detail's inset correction")
        XCTAssertEqual(other.additionalSafeAreaInsets.top, 0, accuracy: 0.5)
        withExtendedLifetime(rows) {}
    }

    func test_expandedDuoFeedHeadingPreservesOriginalTitleAndFaviconColors() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Expanded Duo navigation does not run on Catalyst")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.splitViewController = HeaderDuoFeedReturnSplit(style: .doubleColumn)
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatesCompact = true
        app.detailViewController = detail
        let source = UILabel()
        source.text = "     Color feed"
        source.font = .systemFont(ofSize: 17, weight: .medium)
        source.textColor = UIColor(red: 0.30, green: 0.29, blue: 0.28, alpha: 1)
        source.shadowColor = UIColor(white: 0.94, alpha: 1)
        source.shadowOffset = CGSize(width: 0, height: 1)
        source.sizeToFit()
        // StoryTitlesHeaderBarLayoutTests.swift uses an automatic-mode multicolor favicon like makeFeedTitle:, whose pixels must survive the expanded bar-button host.
        let originalIcon = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16)).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 8, height: 16))
            UIColor.blue.setFill()
            context.fill(CGRect(x: 8, y: 0, width: 8, height: 16))
        }
        let icon = UIImageView(image: originalIcon)
        icon.frame = CGRect(x: 0, y: 2, width: 16, height: 16)
        source.addSubview(icon)
        detail.navigationItem.titleView = source
        let navigation = DetailNavigationController(rootViewController: detail)
        navigation.navigationBar.tintColor = .systemBrown
        let appearance = UINavigationBarAppearance()
        appearance.configureWithOpaqueBackground()
        appearance.backgroundColor = UIColor(red: 0.95, green: 0.89, blue: 0.80, alpha: 1)
        navigation.navigationBar.standardAppearance = appearance
        navigation.navigationBar.scrollEdgeAppearance = appearance
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            app.detailViewController = nil
            app.splitViewController = nil
        }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              navigation.traitCollection.horizontalSizeClass == .regular else {
            throw XCTSkip("Requires expanded Duo")
        }
        func capture(_ name: String) -> UIImage {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            navigation.navigationBar.layoutIfNeeded()
            let ready = expectation(description: "Render \(name)")
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { ready.fulfill() }
            wait(for: [ready], timeout: 2)
            let image = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
                host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
            }
            let attachment = XCTAttachment(image: image)
            attachment.name = name
            attachment.lifetime = .keepAlways
            add(attachment)
            return image
        }
        func iconColors(_ image: UIImage) throws -> [[CGFloat]] {
            try [CGPoint(x: 4, y: 8), CGPoint(x: 12, y: 8)].map {
                try sampledRGB(image, at: icon.convert($0, to: host.window))
            }
        }
        func textColor(_ image: UIImage) throws -> [CGFloat] {
            // StoryTitlesHeaderBarLayoutTests.swift compares solid glyph interiors rather than antialiased edge pixels or a private UIKit rendering flag.
            var pixels: [[CGFloat]] = []
            for y in stride(from: CGFloat(3), to: source.bounds.height - 2, by: 1) {
                for x in stride(from: CGFloat(24), to: source.bounds.width - 2, by: 1) {
                    pixels.append(try sampledRGB(image, at: source.convert(CGPoint(x: x, y: y), to: host.window)))
                }
            }
            let darkest = pixels.sorted { $0.reduce(0, +) < $1.reduce(0, +) }.prefix(20)
            return (0..<3).map { channel in darkest.reduce(0) { $0 + $1[channel] } / CGFloat(darkest.count) }
        }
        func darkTextPixelCount(_ image: UIImage) throws -> Int {
            var count = 0
            for y in stride(from: CGFloat(0), to: source.bounds.height, by: 0.5) {
                for x in stride(from: CGFloat(24), to: source.bounds.width, by: 0.5) {
                    let rgb = try sampledRGB(image, at: source.convert(CGPoint(x: x, y: y), to: host.window))
                    if rgb.allSatisfy({ $0 < 0.7 }) { count += 1 }
                }
            }
            return count
        }
        let baseline = capture("duo-title-original-rendering")

        let expectedIcon = try iconColors(baseline)
        let expectedText = try textColor(baseline)
        let expectedShadow = try darkTextPixelCount(baseline)
        XCTAssertGreaterThan(expectedShadow, 5, "The fixture must render solid title glyphs")
        XCTAssertGreaterThan(expectedIcon[0][0], 0.9)
        XCTAssertLessThan(expectedIcon[0][2], 0.1)
        XCTAssertGreaterThan(expectedIcon[1][2], 0.9)
        for expanded in [true, false] {
            detail.simulatesCompact = !expanded
            let image = capture(expanded ? "duo-title-expanded-rendering" : "duo-title-restored-rendering")
            let actualIcon = try iconColors(image)
            let actualText = try textColor(image)
            XCTAssertLessThanOrEqual(try darkTextPixelCount(image), Int(Double(expectedShadow) * 1.15),
                                        "Expanded \(expanded): the shadow must not become a second dark copy of the title")
            for index in 0..<2 {
                for channel in 0..<3 {
                    XCTAssertEqual(actualIcon[index][channel], expectedIcon[index][channel], accuracy: 0.06,
                                   "Expanded \(expanded): preserve the actual favicon colors")
                }
            }
            for channel in 0..<3 {
                XCTAssertEqual(actualText[channel], expectedText[channel], accuracy: 0.035,
                               "Expanded \(expanded): preserve the normal title foreground and shadow")
            }
            XCTAssertEqual(source.shadowOffset, CGSize(width: 0, height: 1))
            if !expanded {
                XCTAssertTrue(icon.superview === source)
                XCTAssertTrue(icon.image === originalIcon)
                XCTAssertEqual(source.shadowColor, UIColor(white: 0.94, alpha: 1))
            }
        }
        #endif
    }

    func test_fullscreenDuoOverlayPreservesFaviconColorsAndReleasesReplacedTitles() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Expanded Duo navigation does not run on Catalyst")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoFullscreenTitleOwner()
        detail.appDelegate = app
        app.detailViewController = detail
        let titles = HeaderDuoFullscreenTitleStories()
        titles.appDelegate = app
        titles.view = UIView()
        let navigation = CompactPhoneNavigationController(rootViewController: titles)
        app.feedsNavigationController = navigation
        let feedsButton = UIBarButtonItem(title: "‹ Feeds", style: .plain, target: nil, action: nil)
        Utilities.keepBarButtonInHorizontalBar(feedsButton)
        titles.navigationItem.leftBarButtonItem = feedsButton
        let settingsButton = UIButton(type: .custom)
        settingsButton.setImage(Utilities.imageNamed("settings", sized: 30)?.withRenderingMode(.alwaysTemplate), for: .normal)
        titles.navigationItem.rightBarButtonItem = UIBarButtonItem(customView: settingsButton)
        navigation.navigationBar.tintColor = .systemBrown
        navigation.navigationBar.isTranslucent = false
        let appearance = UINavigationBarAppearance(idiom: .phone)
        appearance.backgroundColor = UIColor(red: 0.95, green: 0.89, blue: 0.80, alpha: 1)
        appearance.titleTextAttributes = [.foregroundColor: UIColor.systemBrown]
        navigation.navigationBar.standardAppearance = appearance
        navigation.navigationBar.scrollEdgeAppearance = appearance
        navigation.navigationBar.compactAppearance = appearance
        let readerAppearance = UINavigationBarAppearance()
        readerAppearance.configureWithTransparentBackground()
        navigation.navigationBar.compactScrollEdgeAppearance = readerAppearance
        let split = UISplitViewController(style: .doubleColumn)
        split.preferredSplitBehavior = .overlay
        split.preferredDisplayMode = .oneOverSecondary
        split.displayModeButtonVisibility = .never
        split.setViewController(navigation, for: .primary)
        split.setViewController(UIViewController(), for: .secondary)
        let host = try HeaderDuoTestWindow(controller: split)
        defer {
            host.close()
            app.detailViewController = nil
            app.feedsNavigationController = nil
        }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              host.window.traitCollection.horizontalSizeClass == .regular else {
            throw XCTSkip("Requires expanded Duo")
        }
        split.show(.primary)
        let originalIcon = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16)).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 8, height: 16))
            UIColor.blue.setFill()
            context.fill(CGRect(x: 8, y: 0, width: 8, height: 16))
        }
        var previousTitle: UILabel?
        var previousIcon: UIImageView?
        for name in ["First source", "Replacement source"] {
            let source = UILabel()
            source.text = "     \(name)"
            source.font = .systemFont(ofSize: 17, weight: .medium)
            source.textColor = UIColor(red: 0.30, green: 0.29, blue: 0.28, alpha: 1)
            source.shadowColor = UIColor(white: 0.94, alpha: 1)
            source.shadowOffset = CGSize(width: 0, height: 1)
            source.sizeToFit()
            let icon = UIImageView(image: originalIcon)
            icon.frame = CGRect(x: 0, y: 2, width: 16, height: 16)
            source.addSubview(icon)
            // StoryTitlesHeaderBarLayoutTests.swift exercises the native fullscreen overlay title host and a subsequent feed/theme replacement.
            titles.navigationItem.titleView = source
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            let ready = expectation(description: "Render overlay \(name)")
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { ready.fulfill() }
            wait(for: [ready], timeout: 2)
            let image = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
                host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
            }
            let attachment = XCTAttachment(image: image)
            attachment.name = "duo-overlay-\(name)"
            attachment.lifetime = .keepAlways
            add(attachment)
            let red = try sampledRGB(image, at: icon.convert(CGPoint(x: 4, y: 8), to: host.window))
            let blue = try sampledRGB(image, at: icon.convert(CGPoint(x: 12, y: 8), to: host.window))
            XCTAssertGreaterThan(red[0], 0.9, "The overlay must retain the red favicon pixels")
            XCTAssertLessThan(red[2], 0.1)
            XCTAssertGreaterThan(blue[2], 0.9, "The overlay must retain the blue favicon pixels")
            XCTAssertLessThan(blue[0], 0.1)
            if let previousTitle, let previousIcon {
                XCTAssertTrue(previousIcon.superview === previousTitle)
                XCTAssertTrue(previousIcon.image === originalIcon)
                XCTAssertEqual(previousTitle.shadowColor, UIColor(white: 0.94, alpha: 1))
            }
            previousTitle = source
            previousIcon = icon
        }
        detail.fullscreen = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertTrue(titles.navigationItem.titleView === previousTitle,
                      "Leaving fullscreen must restore the latest source, not an obsolete feed title")
        XCTAssertTrue(previousIcon?.superview === previousTitle)
        XCTAssertTrue(previousIcon?.image === originalIcon)
        XCTAssertEqual(previousTitle?.shadowColor, UIColor(white: 0.94, alpha: 1))
        #endif
    }

    func test_expandedDuoFeedsButtonBesideLiveTitlePreservesGearAndReaderActions() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let split = HeaderDuoFeedReturnSplit(style: .doubleColumn)
        split.view.frame = CGRect(x: 0, y: 0, width: 951, height: 669)
        app.splitViewController = split
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail
        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        // StoryTitlesHeaderBarLayoutTests.swift reproduces UIBarButtonItem+Image.m's real custom Settings button, which remains in the horizontal title bar.
        let settingsButton = UIButton(type: .custom)
        settingsButton.setImage(Utilities.imageNamed("settings", sized: 30)?.withRenderingMode(.alwaysTemplate), for: .normal)
        settingsButton.accessibilityLabel = "Settings"
        stories.settingsBarButton = UIBarButtonItem(customView: settingsButton)
        detail.feedDetailViewController = stories
        stories.updateSidebarButton(for: .secondaryOnly)
        let gear = try XCTUnwrap(stories.settingsBarButton)
        XCTAssertTrue(detail.navigationItem.leftBarButtonItems?.contains { $0 === gear } == true)
        XCTAssertTrue(detail.navigationItem.leftItemsSupplementBackButton)
        let readerItem = UIBarButtonItem(title: "Reader action", style: .plain, target: nil, action: nil)
        detail.toolbarItems = [readerItem]
        let sourceTitle = UILabel()
        sourceTitle.text = "All Site Stories"
        sourceTitle.font = .systemFont(ofSize: 17, weight: .semibold)
        sourceTitle.lineBreakMode = .byTruncatingTail
        sourceTitle.sizeToFit()
        detail.navigationItem.titleView = sourceTitle
        // StoryTitlesHeaderBarLayoutTests.swift measures the heading against its actual left-hand story column, not the combined reader width.
        detail.loadViewIfNeeded()
        detail.addChild(stories)
        stories.view.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(stories.view)
        NSLayoutConstraint.activate([
            stories.view.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            stories.view.topAnchor.constraint(equalTo: detail.view.topAnchor),
            stories.view.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            stories.view.widthAnchor.constraint(equalTo: detail.view.widthAnchor, multiplier: 0.5)
        ])
        stories.didMove(toParent: detail)
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            stories.willMove(toParent: nil)
            stories.view.removeFromSuperview()
            stories.removeFromParent()
            detail.feedDetailViewController = nil
            // StoryTitlesHeaderBarLayoutTests.swift breaks reverse ownership without invalidating dependencies of queued UIKit layout callbacks.
            app.detailViewController = nil
            app.splitViewController = nil
        }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              navigation.traitCollection.horizontalSizeClass == .regular else {
            throw XCTSkip("Requires an expanded regular-width phone, with either toolbar orientation")
        }
        func settleTitle() {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            navigation.navigationBar.layoutIfNeeded()
        }
        func descendants(_ view: UIView) -> [UIView] {
            [view] + view.subviews.flatMap(descendants)
        }
        func leadingHeading() throws -> UIView {
            try XCTUnwrap(detail.navigationItem.leftBarButtonItems?.compactMap(\.customView).first {
                descendants($0).contains { $0.accessibilityIdentifier == "expanded-feeds-back" }
            }, "Feeds and the live title must be managed as a native leading item")
        }
        settleTitle()
        let title = try leadingHeading()
        let button = try XCTUnwrap(descendants(title).first { $0.accessibilityIdentifier == "expanded-feeds-back" } as? UIButton,
                                   "Expanded Duo needs a visible Feeds control beside its current title, not only in the system rail")
        XCTAssertEqual(button.accessibilityLabel, "Feeds")
        XCTAssertTrue(button.isEnabled)
        XCTAssertTrue(button.isUserInteractionEnabled)
        XCTAssertFalse(button.isHidden)
        XCTAssertTrue(sourceTitle.isDescendant(of: title), "Preserve the actual dynamic title view, including its icons and styling")
        let barFrame = navigation.navigationBar.convert(navigation.navigationBar.bounds, to: host.window)
        let buttonFrame = button.convert(button.bounds, to: host.window)
        let sourceFrame = sourceTitle.convert(sourceTitle.bounds, to: host.window)
        let storyColumnFrame = stories.view.convert(stories.view.bounds, to: host.window)
        XCTAssertGreaterThan(storyColumnFrame.width, 250)
        XCTAssertLessThanOrEqual(buttonFrame.minX, storyColumnFrame.minX + 32,
                                "Feeds must start at the left edge of the story-list heading, not in the centered shared title above the reader")
        XCTAssertLessThanOrEqual(sourceFrame.maxX, storyColumnFrame.maxX,
                                "The current feed title must stay over its story list rather than extend into the reader heading")
        XCTAssertEqual(sourceFrame.midX, storyColumnFrame.midX, accuracy: 1,
                       "The feed/source title must be centered within its story-list column")
        XCTAssertGreaterThanOrEqual(buttonFrame.width, 44)
        XCTAssertGreaterThanOrEqual(buttonFrame.height, 44)
        XCTAssertGreaterThanOrEqual(buttonFrame.minY, barFrame.minY - 1)
        XCTAssertLessThanOrEqual(buttonFrame.maxY, barFrame.maxY + 1)
        XCTAssertLessThanOrEqual(buttonFrame.maxX, sourceFrame.minX)
        XCTAssertEqual(buttonFrame.midY, sourceFrame.midY, accuracy: 1)
        let gearFrame = settingsButton.convert(settingsButton.bounds, to: host.window)
        XCTAssertGreaterThan(gearFrame.width, 0)
        XCTAssertGreaterThanOrEqual(gearFrame.maxX, storyColumnFrame.maxX - 32,
                                    "Settings must be at the right edge of the story-list heading")
        XCTAssertLessThanOrEqual(gearFrame.maxX, storyColumnFrame.maxX - 8,
                                 "Settings must retain a usable inset from the column edge")
        XCTAssertFalse(gearFrame.intersects(buttonFrame), "The title action must not cover Settings")
        XCTAssertFalse(gearFrame.intersects(sourceFrame), "The live source title must not cover Settings")
        XCTAssertTrue(host.window.hitTest(CGPoint(x: buttonFrame.midX, y: buttonFrame.midY), with: nil)?.isDescendant(of: button) == true,
                      "The rendered title-bar button must receive touches")
        XCTAssertNil(detail.navigationItem.backAction, "Do not duplicate the title action with a synthesized rail Back")
        XCTAssertTrue(detail.navigationItem.leftBarButtonItems?.contains { $0 === gear } == true)
        XCTAssertTrue(detail.toolbarItems?.first === readerItem)
        button.sendActions(for: .touchUpInside)
        XCTAssertFalse(split.isFeedsListHidden)
        XCTAssertEqual(split.shownColumns, [.primary])
        button.sendActions(for: .touchUpInside)
        XCTAssertEqual(split.shownColumns, [.primary, .primary], "Feeds must reveal, not toggle, the sidebar")

        sourceTitle.text = "A long folder title that must truncate without hiding the Feeds return control"
        settleTitle()
        XCTAssertTrue(sourceTitle.isDescendant(of: title))
        XCTAssertEqual(sourceTitle.lineBreakMode, .byTruncatingTail)
        XCTAssertGreaterThan(sourceTitle.bounds.width, 0)
        XCTAssertLessThanOrEqual(sourceTitle.convert(sourceTitle.bounds, to: host.window).maxX, barFrame.maxX)
        XCTAssertGreaterThanOrEqual(button.bounds.width, 44)
        let longTitleFrame = sourceTitle.convert(sourceTitle.bounds, to: host.window)
        let longButtonFrame = button.convert(button.bounds, to: host.window)
        let longGearFrame = settingsButton.convert(settingsButton.bounds, to: host.window)
        XCTAssertLessThanOrEqual(longButtonFrame.minX, storyColumnFrame.minX + 32,
                                "Long folder names must not move the Feeds action away from the leading edge")
        XCTAssertLessThanOrEqual(longTitleFrame.maxX, storyColumnFrame.maxX,
                                "Long folder names must truncate within the story-list column")
        XCTAssertEqual(longTitleFrame.midX, storyColumnFrame.midX, accuracy: 1,
                       "Truncation must preserve the source title's column-centered alignment")
        XCTAssertGreaterThanOrEqual(longGearFrame.maxX, storyColumnFrame.maxX - 32)
        XCTAssertLessThanOrEqual(longGearFrame.maxX, storyColumnFrame.maxX - 8)
        XCTAssertFalse(longGearFrame.intersects(longTitleFrame), "UIKit must constrain long titles before they overlap Settings")
        XCTAssertFalse(longGearFrame.intersects(longButtonFrame))
        let longScreenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
            host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
        }
        let longAttachment = XCTAttachment(image: longScreenshot)
        longAttachment.name = "duo-expanded-feeds-long-title-with-custom-gear"
        longAttachment.lifetime = .keepAlways
        add(longAttachment)
        let replacement = UILabel()
        replacement.text = "Daily Briefing"
        replacement.sizeToFit()
        detail.navigationItem.titleView = replacement
        settleTitle()
        XCTAssertTrue(replacement.isDescendant(of: try leadingHeading()),
                      "A replacement title must become the live title without retaining the old source")
        XCTAssertNil(sourceTitle.window)
        let screenshot = UIGraphicsImageRenderer(bounds: host.window.bounds).image { _ in
            host.window.drawHierarchy(in: host.window.bounds, afterScreenUpdates: true)
        }
        let attachment = XCTAttachment(image: screenshot)
        attachment.name = "duo-expanded-feeds-beside-title-with-gear"
        attachment.lifetime = .keepAlways
        add(attachment)

        for mode in ["compact", "discover", "ipad", "hidden"] {
            detail.simulatesCompact = mode == "compact"
            detail.simulatesDiscovery = mode == "discover"
            detail.simulatesPhone = mode != "ipad"
            navigation.setNavigationBarHidden(mode == "hidden", animated: false)
            settleTitle()
            XCTAssertTrue(detail.navigationItem.titleView === replacement, "Restore the current source title for \(mode)")
            XCTAssertFalse(detail.navigationItem.leftBarButtonItems?.compactMap(\.customView).contains {
                descendants($0).contains { $0.accessibilityIdentifier == "expanded-feeds-back" }
            } == true, "Remove only the Duo heading when \(mode) takes ownership")
            XCTAssertTrue(detail.navigationItem.leftBarButtonItems?.contains { $0 === gear } == true)
            XCTAssertTrue(detail.toolbarItems?.first === readerItem)
            detail.simulatesCompact = false
            detail.simulatesDiscovery = false
            detail.simulatesPhone = true
            navigation.setNavigationBarHidden(false, animated: false)
            settleTitle()
            let restoredTitle = try leadingHeading()
            XCTAssertTrue(descendants(restoredTitle).contains { $0.accessibilityIdentifier == "expanded-feeds-back" },
                          "Expanded Feeds must return after \(mode), even when the system toolbar is horizontal")
            XCTAssertTrue(replacement.isDescendant(of: restoredTitle))
        }
    }

    func test_expandedDuoFeedsHeadingSurvivesLateSidebarUpdates() async throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("The expanded Duo heading is not used on Catalyst")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo native bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.splitViewController = HeaderDuoFeedReturnSplit(style: .doubleColumn)
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail
        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        let settingsButton = UIButton(type: .system)
        settingsButton.setImage(UIImage(systemName: "gearshape"), for: .normal)
        stories.settingsBarButton = UIBarButtonItem(customView: settingsButton)
        detail.feedDetailViewController = stories
        detail.loadViewIfNeeded()
        detail.addChild(stories)
        stories.view.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(stories.view)
        NSLayoutConstraint.activate([
            stories.view.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            stories.view.topAnchor.constraint(equalTo: detail.view.topAnchor),
            stories.view.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            stories.view.widthAnchor.constraint(equalTo: detail.view.widthAnchor, multiplier: 0.5)
        ])
        stories.didMove(toParent: detail)
        let sourceTitle = UILabel()
        sourceTitle.text = "SamMobile"
        sourceTitle.sizeToFit()
        detail.navigationItem.titleView = sourceTitle
        stories.updateSidebarButton(for: .secondaryOnly)
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            stories.willMove(toParent: nil)
            stories.view.removeFromSuperview()
            stories.removeFromParent()
            detail.feedDetailViewController = nil
            app.detailViewController = nil
            app.splitViewController = nil
        }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection), navigation.view.bounds.width > 800 else {
            throw XCTSkip("Requires the expanded Duo's native vertical bar")
        }
        func descendants(_ view: UIView) -> [UIView] {
            [view] + view.subviews.flatMap(descendants)
        }
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        navigation.navigationBar.layoutIfNeeded()
        let heading = try XCTUnwrap(detail.navigationItem.leftBarButtonItems?.first { item in
            item.customView.map { descendants($0).contains { $0.accessibilityIdentifier == "expanded-feeds-back" } } ?? false
        })
        let title = try XCTUnwrap(heading.customView)
        let button = try XCTUnwrap(descendants(title).first { $0.accessibilityIdentifier == "expanded-feeds-back" })
        // StoryTitlesHeaderBarLayoutTests.swift waits for UIKit to mount the initial native item before exercising the late child-only refresh.
        let renderDeadline = Date().addingTimeInterval(2)
        while !button.isDescendant(of: navigation.navigationBar) && Date() < renderDeadline {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            navigation.navigationBar.layoutIfNeeded()
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        XCTAssertTrue(sourceTitle.isDescendant(of: title))
        let initiallyMounted = button.isDescendant(of: navigation.navigationBar)
        XCTAssertTrue(initiallyMounted, "The regression must begin with an actually rendered native Feeds button")
        guard initiallyMounted else { return }

        // StoryTitlesHeaderBarLayoutTests.swift runs the child refresh after its parent's layout, as resolved tiling and feed completion do.
        for mode: UISplitViewController.DisplayMode in [.oneBesideSecondary, .secondaryOnly, .oneOverSecondary, .oneBesideSecondary] {
            stories.updateSidebarButton(for: mode)
            XCTAssertTrue(detail.navigationItem.leftBarButtonItems?.contains { $0 === heading } == true,
                          "A late \(mode) Sidebar refresh must preserve the native Feeds/source heading")
            XCTAssertTrue(detail.navigationItem.leftBarButtonItems?.contains { $0 === stories.settingsBarButton } == true)
            navigation.navigationBar.layoutIfNeeded()
            XCTAssertTrue(button.isDescendant(of: navigation.navigationBar),
                          "Feeds must remain rendered without requiring a new parent navigation layout")
            XCTAssertTrue(sourceTitle.isDescendant(of: title), "Keep the same live source title when updating Sidebar")
        }
        #endif
    }

    func test_expandedDuoHeadingRendersInsideTiledSecondarySafeArea() async throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("The expanded Duo heading is not used on Catalyst")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo native bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.splitViewController = HeaderDuoFeedReturnSplit(style: .doubleColumn)
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail
        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        let settingsButton = UIButton(type: .system)
        settingsButton.setImage(Utilities.imageNamed("settings", sized: 30), for: .normal)
        stories.settingsBarButton = UIBarButtonItem(customView: settingsButton)
        detail.feedDetailViewController = stories
        detail.loadViewIfNeeded()
        detail.addChild(stories)
        stories.view.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(stories.view)
        NSLayoutConstraint.activate([
            stories.view.leadingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.leadingAnchor),
            stories.view.trailingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.trailingAnchor),
            stories.view.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor),
            stories.view.bottomAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.bottomAnchor)
        ])
        stories.didMove(toParent: detail)
        let sourceTitle = UILabel()
        sourceTitle.text = "SamMobile"
        sourceTitle.sizeToFit()
        detail.navigationItem.titleView = sourceTitle
        stories.updateSidebarButton(for: .oneBesideSecondary)
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            stories.willMove(toParent: nil)
            stories.view.removeFromSuperview()
            stories.removeFromParent()
            detail.feedDetailViewController = nil
            app.detailViewController = nil
            app.splitViewController = nil
        }
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection), navigation.view.bounds.width > 800 else {
            throw XCTSkip("Requires the expanded Duo's native vertical bar")
        }
        let bar = navigation.navigationBar
        // StoryTitlesHeaderBarLayoutTests.swift reproduces the 527pt safe secondary measured beside partial Duo's native primary column.
        let availableWidth: CGFloat = 527
        navigation.additionalSafeAreaInsets.left = bar.bounds.width - bar.safeAreaInsets.right - availableWidth
        func descendants(_ view: UIView) -> [UIView] {
            [view] + view.subviews.flatMap(descendants)
        }
        var button: UIView?
        let deadline = Date().addingTimeInterval(2)
        repeat {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            bar.layoutIfNeeded()
            button = detail.navigationItem.leftBarButtonItems?.compactMap(\.customView)
                .flatMap(descendants).first { $0.accessibilityIdentifier == "expanded-feeds-back" }
            if button?.isDescendant(of: bar) == true && settingsButton.isDescendant(of: bar) { break }
            try await Task.sleep(nanoseconds: 10_000_000)
        } while Date() < deadline
        XCTAssertEqual(bar.bounds.width - bar.safeAreaInsets.left - bar.safeAreaInsets.right, availableWidth, accuracy: 1,
                       "The fixture must constrain the native bar, not merely resize its story view")
        XCTAssertEqual(stories.view.bounds.width, availableWidth, accuracy: 1)
        let feeds = try XCTUnwrap(button, "The native leading item must still own its Feeds action")
        XCTAssertTrue(feeds.isDescendant(of: bar), "Feeds must not overflow out of the tiled story heading")
        XCTAssertTrue(settingsButton.isDescendant(of: bar), "Settings must remain beside the tiled source title")
        guard feeds.isDescendant(of: bar), settingsButton.isDescendant(of: bar) else { return }
        let column = stories.view.convert(stories.view.bounds, to: host.window)
        let feedsFrame = feeds.convert(feeds.bounds, to: host.window)
        let settingsFrame = settingsButton.convert(settingsButton.bounds, to: host.window)
        let sourceFrame = sourceTitle.convert(sourceTitle.bounds, to: host.window)
        XCTAssertGreaterThanOrEqual(feedsFrame.width, 44)
        XCTAssertGreaterThanOrEqual(feedsFrame.minX, column.minX)
        XCTAssertLessThanOrEqual(feedsFrame.minX, column.minX + 32)
        XCTAssertGreaterThanOrEqual(settingsFrame.maxX, column.maxX - 32)
        XCTAssertLessThanOrEqual(settingsFrame.maxX, column.maxX)
        XCTAssertEqual(sourceFrame.midX, column.midX, accuracy: 1)
        XCTAssertFalse(feedsFrame.intersects(sourceFrame))
        XCTAssertFalse(settingsFrame.intersects(sourceFrame))
        XCTAssertTrue(host.window.hitTest(CGPoint(x: feedsFrame.midX, y: feedsFrame.midY), with: nil)?.isDescendant(of: feeds) == true)
        XCTAssertTrue(host.window.hitTest(CGPoint(x: settingsFrame.midX, y: settingsFrame.midY), with: nil)?.isDescendant(of: settingsButton) == true)
        #endif
    }

    func test_expandedDuoFeedsTitleTracksPlainTitleAndRestoresDiscoverOwnership() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        detail.isCompact = false
        detail.navigationItem.title = "All Site Stories"
        app.detailViewController = detail
        let original = UIAction(title: "Previous source") { _ in }
        detail.navigationItem.backAction = original
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            // StoryTitlesHeaderBarLayoutTests.swift leaves the detached controller's app valid until UIKit releases it.
            app.detailViewController = nil
        }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              navigation.traitCollection.horizontalSizeClass == .regular else {
            throw XCTSkip("Requires an expanded regular-width phone, with either toolbar orientation")
        }
        func descendants(_ view: UIView) -> [UIView] {
            [view] + view.subviews.flatMap(descendants)
        }
        func leadingHeading() throws -> UIView {
            try XCTUnwrap(detail.navigationItem.leftBarButtonItems?.compactMap(\.customView).first {
                descendants($0).contains { $0.accessibilityIdentifier == "expanded-feeds-back" }
            }, "Plain titles also belong beside Feeds in the native leading item")
        }
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        let title = try leadingHeading()
        XCTAssertTrue(descendants(title).contains { $0.accessibilityIdentifier == "expanded-feeds-back" })
        XCTAssertTrue(descendants(title).contains { ($0 as? UILabel)?.text == "All Site Stories" })
        XCTAssertEqual(detail.navigationItem.backAction?.identifier, original.identifier,
                       "Title navigation must preserve an existing native Back action")
        detail.navigationItem.title = "Daily Briefing"
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertTrue(descendants(title).contains { ($0 as? UILabel)?.text == "Daily Briefing" })
        XCTAssertFalse(descendants(title).contains { ($0 as? UILabel)?.text == "All Site Stories" })
        detail.simulatesDiscovery = true
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertNil(detail.navigationItem.titleView)
        XCTAssertEqual(detail.navigationItem.title, "Daily Briefing")
        XCTAssertEqual(detail.navigationItem.backAction?.identifier, original.identifier)
        detail.simulatesDiscovery = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        let restoredTitle = try leadingHeading()
        XCTAssertTrue(descendants(restoredTitle).contains { $0.accessibilityIdentifier == "expanded-feeds-back" })
        XCTAssertTrue(descendants(restoredTitle).contains { ($0 as? UILabel)?.text == "Daily Briefing" })
        XCTAssertEqual(detail.navigationItem.backAction?.identifier, original.identifier)
    }

    func test_expandedTitleHeaderDefersRoutingUntilCurrentTableIsCommitted() async throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo header minimization is not used on Catalyst")
        #else
        guard #available(iOS 27.0, *) else { throw XCTSkip("Requires Duo header minimization") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let detail = HeaderDuoSharedTitleDetail()
        detail.recordsScrollSources = true
        detail.appDelegate = app
        app.detailViewController = detail
        let previous = UIScrollView()
        detail.setContentScrollView(previous, for: .top)
        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        detail.feedDetailViewController = stories
        detail.addChild(stories)
        detail.view.addSubview(stories.view)
        stories.didMove(toParent: detail)
        let rows = HeaderDuoGeometryRows()
        rows.sectionCount = 0
        let table = HeaderDuoUpdatingTable(frame: stories.view.bounds)
        table.dataSource = rows
        stories.view.addSubview(table)
        stories.storyTitlesTable = table
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            stories.willMove(toParent: nil)
            stories.view.removeFromSuperview()
            stories.removeFromParent()
            detail.feedDetailViewController = nil
            app.detailViewController = nil
        }
        func layoutAndDrain() async {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            await withCheckedContinuation { continuation in
                DispatchQueue.main.async { continuation.resume() }
            }
        }
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous,
                      "An empty startup table must not attach while UIKit still has old separator state")
        rows.sectionCount = 1
        table.reloadData()
        table.layoutIfNeeded()
        table.simulatesUncommittedUpdates = true
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous)
        table.simulatesUncommittedUpdates = false
        table.isHidden = true
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous)
        table.isHidden = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous,
                      "Native source attachment must never run from the parent's layout callback")
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === table)

        table.simulatesUncommittedUpdates = true
        detail.simulatesDiscovery = true
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === table,
                      "Detaching an observer must also wait for the old table to finish its update")
        table.simulatesUncommittedUpdates = false
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous)

        detail.simulatesDiscovery = false
        navigation.view.setNeedsLayout()
        host.window.layoutIfNeeded()
        detail.simulatesDiscovery = true
        await layoutAndDrain()
        XCTAssertTrue(detail.contentScrollView(for: .top) === previous,
                      "A queued bind must revalidate its owner after Discover replaces the list")
        withExtendedLifetime(rows) {}
        #endif
    }

    func test_expandedTitleHeaderObservesOnlyStoriesAndRestoresPreviousScrollSource() async throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo header minimization is not used on Catalyst")
        #else
        guard #available(iOS 27.0, *) else { throw XCTSkip("Requires Duo header minimization") }
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let detail = HeaderDuoSharedTitleDetail()
        detail.appDelegate = app
        app.detailViewController = detail
        detail.navigationItem.title = "All Site Stories"
        let previousScrollSource = UIScrollView()
        detail.setContentScrollView(previousScrollSource, for: .top)
        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        detail.feedDetailViewController = stories
        detail.addChild(stories)
        detail.view.addSubview(stories.view)
        stories.didMove(toParent: detail)
        let table = UITableView(frame: CGRect(x: 0, y: 0, width: 400, height: 600))
        let rows = HeaderDuoGeometryRows()
        table.dataSource = rows
        stories.view.addSubview(table)
        stories.storyTitlesTable = table
        let article = UIScrollView(frame: CGRect(x: 400, y: 0, width: 400, height: 600))
        article.contentSize.height = 2400
        detail.view.addSubview(article)
        let navigation = DetailNavigationController(rootViewController: detail)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer {
            host.close()
            stories.willMove(toParent: nil)
            stories.view.removeFromSuperview()
            stories.removeFromParent()
            detail.feedDetailViewController = nil
            // StoryTitlesHeaderBarLayoutTests.swift breaks reverse ownership while deferred layout still has valid dependencies.
            app.detailViewController = nil
        }
        func layout() async {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            await withCheckedContinuation { continuation in
                DispatchQueue.main.async { continuation.resume() }
            }
        }
        await layout()
        XCTAssertTrue(detail.contentScrollView(for: .top) === table,
                      "The expanded Feeds/title header must explicitly observe the story-title list")
        article.setContentOffset(CGPoint(x: 0, y: 400), animated: false)
        await layout()
        XCTAssertTrue(detail.contentScrollView(for: .top) === table,
                      "Article scrolling must not claim the independent story-title header")

        let replacementTable = UITableView(frame: table.frame)
        replacementTable.dataSource = rows
        stories.view.addSubview(replacementTable)
        stories.storyTitlesTable = replacementTable
        await layout()
        XCTAssertTrue(detail.contentScrollView(for: .top) === replacementTable,
                      "The header must follow its current list rather than retain a replaced scroll view")

        for mode in ["compact", "discover", "ipad"] {
            detail.simulatesCompact = mode == "compact"
            detail.simulatesDiscovery = mode == "discover"
            detail.simulatesPhone = mode != "ipad"
            await layout()
            XCTAssertTrue(detail.contentScrollView(for: .top) === previousScrollSource,
                          "Leaving expanded title ownership for \(mode) must restore the previous scroll source")
            detail.simulatesCompact = false
            detail.simulatesDiscovery = false
            detail.simulatesPhone = true
            await layout()
            XCTAssertTrue(detail.contentScrollView(for: .top) === replacementTable)
        }
        let newerOwnerScroll = UIScrollView()
        detail.setContentScrollView(newerOwnerScroll, for: .top)
        detail.simulatesDiscovery = true
        await layout()
        XCTAssertTrue(detail.contentScrollView(for: .top) === newerOwnerScroll,
                      "Restoration must preserve a scroll source explicitly installed by the next owner")
        withExtendedLifetime(rows) {}
        #endif
    }

    func test_expandedEmbeddedStoryListKeepsItsFooterWhileReaderOwnsSystemBar() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = false
        app.detailViewController = detail
        let collection = StoriesCollection()
        collection.activeFeed = ["id": 1, "feed_title": "Synthetic embedded feed"]
        app.storiesCollection = collection
        let container = UIViewController()
        let readerItem = UIBarButtonItem(title: "Reader action", style: .plain, target: nil, action: nil)
        container.toolbarItems = [readerItem]
        let navigation = UINavigationController(rootViewController: container)
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        let stories = HeaderDuoStories()
        stories.appDelegate = app
        stories.storiesCollection = collection
        detail.feedDetailViewController = stories
        container.addChild(stories)
        stories.view.frame = container.view.bounds
        container.view.addSubview(stories.view)
        stories.didMove(toParent: container)
        let header = StoryTitlesHeaderBar()
        stories.storyTitlesHeaderBar = header
        header.setup(in: stories.view)
        host.window.layoutIfNeeded()
        guard Utilities.usesSystemVerticalBar(stories.traitCollection) else {
            throw XCTSkip("Requires Duo with a system vertical bar")
        }

        // StoryTitlesHeaderBarLayoutTests.swift models the regular reader's embedded story-list column, outside the navigation stack.
        stories.perform(Selector(("configureAdaptiveStoryToolbar")))
        host.window.layoutIfNeeded()

        XCTAssertFalse(header.pillBar.isHidden, "Embedded story-list actions must remain visible while the reader owns the native bar")
        XCTAssertFalse(header.usesSystemVerticalBar)
        XCTAssertTrue(stories.toolbarItems?.isEmpty ?? true)
        XCTAssertTrue(container.toolbarItems?.first === readerItem, "Story-list actions must not replace reader bar items")
    }

    func test_duoStoryListIncludesNativeSiteSettingsAndAnchorsItsMenuToThatItem() throws {
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires Duo bars") }
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = true
        app.detailViewController = detail
        let collection = StoriesCollection()
        collection.activeFeed = ["id": 1, "feed_title": "Synthetic Duo feed"]
        app.storiesCollection = collection
        let stories = HeaderDuoStories()
        stories.appDelegate = app
        stories.storiesCollection = collection
        stories.settingsBarButton = UIBarButtonItem(customView: UIButton(type: .custom))
        detail.feedDetailViewController = stories
        let navigation = HeaderDuoMenuNavigation(rootViewController: stories)
        app.feedsNavigationController = navigation
        let host = try HeaderDuoTestWindow(controller: navigation)
        defer { host.close() }
        let header = StoryTitlesHeaderBar()
        stories.storyTitlesHeaderBar = header
        header.setup(in: stories.view)
        host.window.layoutIfNeeded()
        guard Utilities.usesSystemVerticalBar(stories.traitCollection) else {
            throw XCTSkip("Requires Duo with a system vertical bar")
        }
        stories.perform(Selector(("configureAdaptiveStoryToolbar")))
        let items = (stories.toolbarItems ?? []) + (stories.navigationItem.leftBarButtonItems ?? []) + (stories.navigationItem.rightBarButtonItems ?? [])
        let settings = try XCTUnwrap(items.first { $0.accessibilityIdentifier == "story-list-settings" }, "Site Settings must be a visible system item, not a hidden custom navigation view")
        XCTAssertNil(settings.customView)
        XCTAssertEqual(settings.action, #selector(FeedDetailObjCViewController.doOpenSettingsMenu(_:)))

        // StoryTitlesHeaderBarLayoutTests.swift opens only the synthetic menu and never selects a site mutation.
        stories.doOpenSettingsMenu(settings)
        let presented = try XCTUnwrap(navigation.capturedPresentation)
        XCTAssertTrue(presented.popoverPresentationController?.barButtonItem === settings, "The menu must use the visible native settings item as its anchor")
    }

    func test_retainedReaderLayoutDoesNotUnhideAnotherControllersNavigationBar() {
        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = true
        app.detailViewController = detail
        let collection = StoriesCollection()
        collection.activeFeed = ["id": 1, "feed_title": "Synthetic Duo feed"]
        app.storiesCollection = collection
        let reader = HeaderDuoRetainedReader()
        reader.appDelegate = app
        reader.storyToolbar = StoryToolbar()
        reader.traverseView = UIView()
        reader.toolbarScrollHandler = StoryToolbarScrollHandler()
        let current = UIViewController()
        let item = UIBarButtonItem(title: "Current owner", style: .plain, target: nil, action: nil)
        current.toolbarItems = [item]
        let navigation = UINavigationController(rootViewController: reader)
        navigation.setViewControllers([reader, current], animated: false)
        navigation.loadViewIfNeeded()
        navigation.setNavigationBarHidden(true, animated: false)

        // StoryTitlesHeaderBarLayoutTests.swift models a late safe-area/layout callback after feeds or Discover became topmost.
        reader.perform(Selector(("updateReaderToolbarPresentation")))

        XCTAssertTrue(navigation.topViewController === current)
        XCTAssertTrue(navigation.isNavigationBarHidden, "An offscreen reader must not undo the current controller's navigation-bar choice")
        XCTAssertTrue(current.toolbarItems?.first === item)
    }

    func test_retainedReaderFoldPreservesVisibleControllersBackGesture() throws {
        let preferences = UserDefaults.standard
        let originalSwipe = preferences.object(forKey: "story_detail_swipe_left_edge")
        let originalOrientation = preferences.object(forKey: "scroll_stories_horizontally")
        defer {
            preferences.set(originalSwipe, forKey: "story_detail_swipe_left_edge")
            preferences.set(originalOrientation, forKey: "scroll_stories_horizontally")
        }
        preferences.set("none", forKey: "story_detail_swipe_left_edge")
        preferences.set(false, forKey: "scroll_stories_horizontally")

        let app = NewsBlurAppDelegate()
        let detail = HeaderDuoRegularDetail()
        detail.appDelegate = app
        detail.isCompact = true
        app.detailViewController = detail
        let collection = StoriesCollection()
        collection.activeFeed = ["id": 1, "feed_title": "Synthetic Duo feed"]
        app.storiesCollection = collection
        let reader = HeaderDuoRetainedReader()
        reader.appDelegate = app
        reader.storyToolbar = StoryToolbar()
        reader.traverseView = UIView()
        reader.toolbarScrollHandler = StoryToolbarScrollHandler()
        let navigation = UINavigationController(rootViewController: reader)
        navigation.loadViewIfNeeded()
        reader.perform(Selector(("updateReaderToolbarPresentation")))
        let gesture = try XCTUnwrap(navigation.interactivePopGestureRecognizer)
        XCTAssertFalse(gesture.isEnabled, "The reader initially applies its own disabled edge-swipe preference")

        let current = UIViewController()
        navigation.setViewControllers([reader, current], animated: false)
        gesture.isEnabled = true

        // StoryTitlesHeaderBarLayoutTests.swift models a fold callback reaching the retained reader below a newer screen.
        reader.verticalToolbar = false
        reader.perform(Selector(("updateReaderToolbarPresentation")))

        XCTAssertTrue(navigation.topViewController === current)
        XCTAssertTrue(gesture.isEnabled, "An offscreen reader must preserve the visible controller's Back gesture")

        reader.perform(Selector(("updatePopGestureForScrollOrientation")))
        XCTAssertTrue(gesture.isEnabled, "A retained reader's preference-change callback must also preserve the current gesture")

        navigation.setViewControllers([reader], animated: false)
        reader.perform(Selector(("updatePopGestureForScrollOrientation")))
        XCTAssertFalse(gesture.isEnabled, "The visible reader must still apply its own edge-swipe preference")
    }

    func test_narrowSidebarShortensFilterBeforeCompressingDiscover() throws {
        let (bar, parent) = makeBar(width: 320)
        // StoryTitlesHeaderBarLayoutTests.swift hosts glass in a window before checking its event routing.
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        let controller = UIViewController()
        window.rootViewController = controller
        controller.view.addSubview(parent)
        window.makeKeyAndVisible()
        defer { window.isHidden = true; previousWindow?.makeKey() }
        window.layoutIfNeeded()
        // StoryTitlesHeaderBarLayoutTests.swift gives this synthetic sidebar 320 usable points even when the phone remains in landscape.
        parent.frame.origin = controller.view.safeAreaLayoutGuide.layoutFrame.origin
        settle(bar, parent: parent)
        attach(bar, name: "header-narrow-unread")

        XCTAssertEqual(bar.headerContainer.safeAreaLayoutGuide.layoutFrame.width, 320, accuracy: 0.5)
        XCTAssertEqual(title(of: bar.optionsPill), "UNREAD")
        XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
        assertVisibleControlsFit(bar)
        let center = bar.discoverPill.convert(CGPoint(x: bar.discoverPill.bounds.midX, y: bar.discoverPill.bounds.midY), to: parent)
        let hit = parent.hitTest(center, with: nil)
        XCTAssertTrue(hit === bar.discoverPill || hit?.isDescendant(of: bar.discoverPill) == true,
                      "Discover must receive touches through its glass group, got \(String(describing: hit))")
    }

    func test_wideSidebarKeepsFilterAndSortOrder() {
        let (bar, parent) = makeBar(width: 600)
        withExtendedLifetime(parent) {
            XCTAssertEqual(title(of: bar.optionsPill), "UNREAD · NEWEST")
            XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
            assertVisibleControlsFit(bar)
        }
    }

    func test_resizingRestoresSortLabelAndNeverCollapsesActions() {
        let (bar, parent) = makeBar(width: 600)
        for width: CGFloat in [320, 600, 320, 600, 320] {
            parent.frame.size.width = width
            settle(bar, parent: parent)
            XCTAssertEqual(title(of: bar.optionsPill), width == 320 ? "UNREAD" : "UNREAD · NEWEST")
            XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
            assertVisibleControlsFit(bar)
        }
    }

    func test_phoneWidthKeepsFullSortAndFilterAcrossPreferenceUpdates() {
        let (bar, parent) = makeBar(width: 390)
        for width: CGFloat in [300, 320, 321, 340, 360, 375, 390, 450, 600, 320] {
            parent.frame.size.width = width
            for filter in ["all", "unread"] {
                for order in ["oldest", "newest"] {
                    bar.updateOptionsPill(order: order, readFilter: filter)
                    settle(bar, parent: parent)
                    let fullTitle = "\(filter.uppercased()) · \(order.uppercased())"
                    XCTAssertEqual(bar.optionsPill.accessibilityLabel, fullTitle)
                    if let visibleTitle = title(of: bar.optionsPill), !visibleTitle.isEmpty {
                        XCTAssertTrue([filter.uppercased(), fullTitle].contains(visibleTitle))
                        if let label = bar.optionsPill.titleLabel {
                            XCTAssertEqual(displayedText(of: bar.optionsPill), visibleTitle)
                            XCTAssertGreaterThanOrEqual(label.bounds.width, label.intrinsicContentSize.width - 0.5,
                                                       "The displayed filter must fit without clipping at width \(width)")
                            let labelFrame = label.convert(label.bounds, to: bar.optionsPill)
                            XCTAssertGreaterThanOrEqual(labelFrame.minX, -0.5)
                            XCTAssertLessThanOrEqual(labelFrame.maxX, bar.optionsPill.bounds.width + 0.5)
                        } else {
                            XCTFail("A configured filter title must have a rendered label")
                        }
                    } else {
                        // StoryTitlesHeaderBarLayoutTests.swift accepts the narrow-pane chevron instead of wrapped filter text.
                        XCTAssertNotNil(bar.optionsPill.configuration?.image ?? bar.optionsPill.image(for: .normal))
                        XCTAssertGreaterThanOrEqual(bar.optionsPill.bounds.width, 44)
                        XCTAssertNil(displayedText(of: bar.optionsPill),
                                     "Icon-only mode must not leave stale filter text visible at width \(width)")
                    }
                    if width >= 390 { XCTAssertEqual(title(of: bar.optionsPill), fullTitle) }
                    XCTAssertEqual(bar.optionsPill.titleLabel?.numberOfLines, 1)
                    XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
                    assertVisibleControlsFit(bar)
                }
            }
        }
    }

    func test_hiddenDiscoverAndMarkReadReleaseTheirWidthForTheSortLabel() {
        let (bar, parent) = makeBar(width: 360)
        XCTAssertEqual(title(of: bar.optionsPill), "UNREAD")
        bar.updateDiscoverVisibility(isRiver: true, isEverything: true, isSocial: false, isSaved: false, isRead: false, isWidget: false, isInfrequent: false)
        settle(bar, parent: parent)
        XCTAssertTrue(bar.discoverPill.isHidden)
        XCTAssertEqual(title(of: bar.optionsPill), "UNREAD · NEWEST")
        assertVisibleControlsFit(bar)

        bar.markReadContainer.isHidden = true
        bar.updateDiscoverVisibility(isRiver: true, isEverything: false, isSocial: false, isSaved: false, isRead: false, isWidget: false, isInfrequent: false)
        settle(bar, parent: parent)
        XCTAssertEqual(title(of: bar.optionsPill), "UNREAD · NEWEST")
        XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
        assertVisibleControlsFit(bar)
    }

    func test_dailyBriefingRetainsItsSettingsIconAndRestoresTheWideLabel() {
        let (bar, parent) = makeBar(width: 320)
        bar.setDailyBriefingMode(true)
        for width: CGFloat in [320, 600, 320] {
            parent.frame.size.width = width
            settle(bar, parent: parent)
            XCTAssertEqual(bar.discoverPill.accessibilityLabel, "Daily Briefing Settings")
            XCTAssertEqual(title(of: bar.optionsPill), width == 320 ? "UNREAD" : "UNREAD · NEWEST")
            XCTAssertEqual(title(of: bar.discoverPill), width == 320 ? nil : "BRIEFING SETTINGS")
            XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
            assertVisibleControlsFit(bar)
        }
        bar.setDailyBriefingMode(false)
        settle(bar, parent: parent)
        XCTAssertEqual(bar.discoverPill.accessibilityLabel, "Related Sites")
    }

    func test_faviconsSurviveStableLayoutWithoutRecreatingViewsOrSchedulingLayout() {
        let (bar, parent) = makeBar(width: 600)
        let icon = UIGraphicsImageRenderer(size: CGSize(width: 12, height: 12)).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 12, height: 12))
        }
        bar.updateDiscoverPill(favicons: Array(repeating: icon, count: 5))
        settle(bar, parent: parent)
        let images = bar.discoverPill.subviews.compactMap { $0 as? UIImageView }.filter { $0.image === icon }
        XCTAssertEqual(images.count, 5)
        let originalFrames = images.map(\.frame)
        var layoutCallbacks = 0
        let originalCallback = bar.headerContainer.onBoundsChange
        bar.headerContainer.onBoundsChange = { layoutCallbacks += 1; originalCallback?() }
        for _ in 0..<20 {
            bar.relayoutPills()
            bar.headerContainer.layoutIfNeeded()
        }
        XCTAssertEqual(layoutCallbacks, 0)
        XCTAssertEqual(images.map(\.frame), originalFrames)
        XCTAssertTrue(images.allSatisfy { $0.superview === bar.discoverPill })
        parent.frame.size.width = 320
        settle(bar, parent: parent)
        XCTAssertEqual(title(of: bar.optionsPill), "UNREAD")
        XCTAssertGreaterThanOrEqual(bar.discoverPill.bounds.width, 40)
        assertVisibleControlsFit(bar)
        parent.frame.size.width = 600
        settle(bar, parent: parent)
        XCTAssertEqual(bar.discoverPill.subviews.compactMap { $0 as? UIImageView }.filter { $0.image === icon }.count, 5)
    }

    func test_activeSearchColorsAndIndependentMarkActionsSurviveResizing() {
        let (bar, parent) = makeBar(width: 600)
        UIView.performWithoutAnimation { bar.setSearchActive(true) }
        let background = bar.searchPill.backgroundColor
        let foreground = bar.searchPill.tintColor
        let expandMenu = bar.markReadExpandButton.menu
        let mainMenu = bar.markReadPill.menu
        #if targetEnvironment(macCatalyst)
        XCTAssertNotNil(expandMenu)
        XCTAssertNotNil(mainMenu)
        let expandActions = expandMenu?.children.compactMap { $0 as? UIAction } ?? []
        let mainActions = mainMenu?.children.compactMap { $0 as? UIAction } ?? []
        XCTAssertEqual(mainActions.map(\.title), expandActions.map(\.title))
        XCTAssertEqual(mainActions.map(\.identifier), expandActions.map(\.identifier))
        #else
        // StoryTitlesHeaderBarLayoutTests.swift keeps iOS popovers detached from the interactive glass.
        XCTAssertNil(expandMenu)
        XCTAssertNil(mainMenu)
        XCTAssertTrue(bar.markReadPill.gestureRecognizers?.contains { $0 is UILongPressGestureRecognizer } == true)
        XCTAssertTrue(bar.markReadExpandButton.actions(forTarget: bar, forControlEvent: .touchUpInside)?.contains("handleMarkReadExpand") == true)
        #endif
        var mainTaps = 0
        bar.markReadTapHandler = { mainTaps += 1 }
        for width: CGFloat in [320, 600, 320] {
            parent.frame.size.width = width
            settle(bar, parent: parent)
            XCTAssertEqual(bar.searchPill.backgroundColor, background)
            XCTAssertEqual(bar.searchPill.tintColor, foreground)
            XCTAssertTrue(bar.isSearchActive)
            XCTAssertFalse(bar.searchContainer.isHidden)
            #if targetEnvironment(macCatalyst)
            // StoryTitlesHeaderBarLayoutTests.swift allows UIKit to copy a menu when assigning it to separate buttons.
            XCTAssertTrue(bar.markReadExpandButton.menu === expandMenu)
            XCTAssertTrue(bar.markReadPill.menu === mainMenu)
            XCTAssertTrue(bar.markReadExpandButton.showsMenuAsPrimaryAction)
            #else
            XCTAssertNil(bar.markReadExpandButton.menu)
            XCTAssertNil(bar.markReadPill.menu)
            XCTAssertFalse(bar.markReadExpandButton.showsMenuAsPrimaryAction)
            #endif
            // StoryTitlesHeaderBarLayoutTests.swift permits compound width to shrink while preserving the main target.
            XCTAssertGreaterThanOrEqual(bar.markReadPill.bounds.width, 52)
            XCTAssertLessThanOrEqual(bar.markReadContainer.bounds.width, 98.5)
            if width == 600 {
                XCTAssertEqual(bar.markReadContainer.bounds.width, 98, accuracy: 1 / max(1, bar.markReadContainer.traitCollection.displayScale))
            }
            XCTAssertEqual(bar.markReadExpandButton.frame.width, 26, accuracy: 0.01)
            XCTAssertEqual(bar.markReadPill.frame.maxX, bar.markReadContainer.bounds.width,
                           accuracy: 1 / max(1, bar.markReadContainer.traitCollection.displayScale))
            XCTAssertGreaterThan(bar.markReadPill.frame.minX, bar.markReadExpandButton.frame.maxX)
            XCTAssertLessThanOrEqual(bar.markReadPill.frame.minX - bar.markReadExpandButton.frame.maxX, 1)
            assertVisibleControlsFit(bar)
        }
        // StoryTitlesHeaderBarLayoutTests.swift invokes only this synthetic header's closure, never an account mark-all action.
        bar.markReadPill.sendActions(for: .touchUpInside)
        XCTAssertEqual(mainTaps, 1)
    }

    func test_duoOpenPortraitSplitToolbarShowsStoryTitlesHeadingAndAllStoryDetailControls() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo open portrait navigation is an iOS presentation")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires iOS 27 Duo bars") }
        let fixture = try makeOpenPortraitDuoToolbarFixture(layout: .left,
                                                            storyTitlesWidthMultiplier: 0.4,
                                                            hasVisibleStory: true,
                                                            showsTitlesBesideTiledFeeds: false,
                                                            isDuoFullscreen: false)
        defer { fixture.tearDown() }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              fixture.navigation.traitCollection.horizontalSizeClass == .regular,
              !Utilities.usesSystemVerticalBar(fixture.navigation.traitCollection) else {
            throw XCTSkip("Run with iPhone Duo Open in Portrait orientation (horizontal toolbar, no vertical bar)")
        }

        // First settle at full width (before split width resolves), then narrow to 40% split width
        // to reproduce stale ExpandedFeedsNavigationTitleView frame widths trapping UIKit in overflow.
        fixture.setStoryColumnMultiplier(1.0)
        fixture.refreshToolbarAndSettle()
        fixture.setStoryColumnMultiplier(0.4)
        fixture.refreshToolbarAndSettle()

        let bar = fixture.navigation.navigationBar
        let detail = fixture.detail
        let stories = fixture.stories
        let pages = fixture.pages

        XCTAssertNil(detail.navigationItem.overflowPresentationSource,
                     "Open Portrait Split must not overflow Story Titles or Story Detail toolbar items into '...'")

        // Story Titles left controls: < Feeds + visible feed title + Style + Settings, without redundant Sidebar.
        let leftItems = detail.navigationItem.leftBarButtonItems ?? []
        if let sidebar = stories.value(forKey: "sidebarBarButton") as? UIBarButtonItem {
            XCTAssertFalse(leftItems.contains { $0 === sidebar },
                           "Open Portrait Split already shows '< Feeds' in the horizontal bar and must not duplicate Sidebar beside it")
        }
        let feedsButton = try XCTUnwrap(fixture.descendants(of: bar).first {
            $0.accessibilityIdentifier == "expanded-feeds-back"
        } as? UIButton, "Open Portrait Split must mount the leading '< Feeds' button inside the navigation bar")
        XCTAssertTrue(feedsButton.isDescendant(of: bar))
        XCTAssertGreaterThanOrEqual(feedsButton.bounds.width, 44)
        XCTAssertTrue(fixture.sourceTitle.isDescendant(of: bar),
                      "Open Portrait Split must mount the live feed title inside the navigation bar")
        XCTAssertGreaterThan(fixture.sourceTitle.bounds.width, 20,
                             "Open Portrait Split must keep the feed title readable instead of crushing it to 0pt")
        let titleFrame = fixture.sourceTitle.convert(fixture.sourceTitle.bounds, to: fixture.host.window)
        let feedsFrame = feedsButton.convert(feedsButton.bounds, to: fixture.host.window)
        let columnFrame = stories.view.convert(stories.view.bounds, to: fixture.host.window)
        XCTAssertGreaterThanOrEqual(titleFrame.minX, feedsFrame.maxX - 1,
                                    "The feed title must not overlap '< Feeds'")
        XCTAssertLessThanOrEqual(titleFrame.maxX, columnFrame.maxX + 1,
                                 "The feed title must stay within the Story Titles column")
        let titlesStyleView = try XCTUnwrap((stories.value(forKey: "styleBarButton") as? UIBarButtonItem)?.customView)
        let titlesGearView = try XCTUnwrap(stories.settingsBarButton?.customView)
        XCTAssertTrue(titlesStyleView.isDescendant(of: bar), "Story Titles Style must stay mounted in the top bar")
        XCTAssertTrue(titlesGearView.isDescendant(of: bar), "Story Titles Settings must stay mounted in the top bar")

        // Story Detail right controls: Fullscreen, Story Actions, Style, Font Settings, Original Story — all mounted, zero overflow.
        let rightItems = detail.navigationItem.rightBarButtonItems ?? []
        XCTAssertEqual(rightItems.count, 5, "Open Portrait Split should show Fullscreen, Story Actions, Style, Settings, and Original Story")
        XCTAssertTrue(try XCTUnwrap(pages.fontSettingsButton?.customView).isDescendant(of: bar),
                      "Story Detail Settings (gear) must remain visible instead of overflowing into '...'")
        XCTAssertTrue(try XCTUnwrap(pages.originalStoryButton?.customView).isDescendant(of: bar),
                      "Story Detail Original Story (browser) must remain visible instead of overflowing into '...'")
        let detailStyleView = try XCTUnwrap((pages.value(forKey: "styleBarButton") as? UIBarButtonItem)?.customView)
        XCTAssertTrue(detailStyleView.isDescendant(of: bar),
                      "Story Detail Style must remain visible in the top bar")
        #endif
    }

    func test_duoOpenPortraitTiledFeedsAndGridWithoutStoryHideReaderButtonsAndKeepTitleHeading() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo open portrait navigation is an iOS presentation")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires iOS 27 Duo bars") }
        let scenarios: [(name: String, layout: DetailViewController.Layout, widthMultiplier: CGFloat, tiledFeeds: Bool, trailingWidth: CGFloat?)] = [
            ("tiled-feeds-and-titles", .left, 1.0, true, 401),
            ("magazine-no-story", .magazine, 1.0, false, nil),
            ("grid-no-story", .grid, 1.0, false, nil),
            ("list-no-story", .list, 1.0, false, nil)
        ]
        for scenario in scenarios {
            let fixture = try makeOpenPortraitDuoToolbarFixture(layout: scenario.layout,
                                                                storyTitlesWidthMultiplier: scenario.widthMultiplier,
                                                                hasVisibleStory: false,
                                                                showsTitlesBesideTiledFeeds: scenario.tiledFeeds,
                                                                isDuoFullscreen: false,
                                                                trailingColumnWidth: scenario.trailingWidth)
            defer { fixture.tearDown() }
            guard UIDevice.current.userInterfaceIdiom == .phone,
                  fixture.navigation.traitCollection.horizontalSizeClass == .regular,
                  !Utilities.usesSystemVerticalBar(fixture.navigation.traitCollection) else {
                throw XCTSkip("Run with iPhone Duo Open in Portrait orientation (horizontal toolbar, no vertical bar)")
            }
            fixture.refreshToolbarAndSettle()

            let bar = fixture.navigation.navigationBar
            let detail = fixture.detail
            let stories = fixture.stories

            XCTAssertTrue((detail.navigationItem.rightBarButtonItems ?? []).isEmpty,
                          "\(scenario.name): Story Detail toolbar buttons must not appear when Story Detail is not visible")
            XCTAssertNil(detail.navigationItem.overflowPresentationSource,
                         "\(scenario.name): Story Titles top bar must not collapse into '...'")
            let feedsButton = try XCTUnwrap(fixture.descendants(of: bar).first {
                $0.accessibilityIdentifier == "expanded-feeds-back"
            } as? UIButton, "\(scenario.name): '< Feeds' must be mounted in the navigation bar")
            XCTAssertTrue(feedsButton.isDescendant(of: bar), scenario.name)
            XCTAssertTrue(fixture.sourceTitle.isDescendant(of: bar), "\(scenario.name): feed title must be mounted")
            XCTAssertGreaterThan(fixture.sourceTitle.bounds.width, 20, "\(scenario.name): feed title must stay readable")
            XCTAssertTrue(try XCTUnwrap((stories.value(forKey: "styleBarButton") as? UIBarButtonItem)?.customView).isDescendant(of: bar), "\(scenario.name): Style must be mounted")
            XCTAssertTrue(try XCTUnwrap(stories.settingsBarButton?.customView).isDescendant(of: bar), "\(scenario.name): Settings must be mounted")
        }
        #endif
    }

    func test_duoOpenPortraitFullWidthStoryModesAndFullscreenShowAllControlsWithoutOverflow() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo open portrait navigation is an iOS presentation")
        #else
        guard #available(iOS 27.1, *) else { throw XCTSkip("Requires iOS 27 Duo bars") }
        let fullWidthModes: [(name: String, layout: DetailViewController.Layout)] = [
            ("titles-on-top", .top),
            ("titles-on-bottom", .bottom),
            ("list-open-story", .list)
        ]
        for mode in fullWidthModes {
            let fixture = try makeOpenPortraitDuoToolbarFixture(layout: mode.layout,
                                                                storyTitlesWidthMultiplier: 1.0,
                                                                hasVisibleStory: true,
                                                                showsTitlesBesideTiledFeeds: false,
                                                                isDuoFullscreen: false)
            defer { fixture.tearDown() }
            guard UIDevice.current.userInterfaceIdiom == .phone,
                  fixture.navigation.traitCollection.horizontalSizeClass == .regular,
                  !Utilities.usesSystemVerticalBar(fixture.navigation.traitCollection) else {
                throw XCTSkip("Run with iPhone Duo Open in Portrait orientation (horizontal toolbar, no vertical bar)")
            }
            fixture.refreshToolbarAndSettle()

            let bar = fixture.navigation.navigationBar
            let detail = fixture.detail
            let stories = fixture.stories
            let pages = fixture.pages

            XCTAssertNil(detail.navigationItem.overflowPresentationSource,
                         "\(mode.name): Open Portrait full-width story mode must not collapse the top bar into '...'")
            let feedsButton = try XCTUnwrap(fixture.descendants(of: bar).first {
                $0.accessibilityIdentifier == "expanded-feeds-back"
            } as? UIButton, "\(mode.name): '< Feeds' must be mounted")
            XCTAssertTrue(feedsButton.isDescendant(of: bar), mode.name)
            XCTAssertTrue(fixture.sourceTitle.isDescendant(of: bar), "\(mode.name): feed title must be mounted")
            XCTAssertGreaterThan(fixture.sourceTitle.bounds.width, 20, "\(mode.name): feed title must stay readable")
            XCTAssertTrue(try XCTUnwrap((stories.value(forKey: "styleBarButton") as? UIBarButtonItem)?.customView).isDescendant(of: bar), "\(mode.name): Story Titles Style must be mounted")
            XCTAssertTrue(try XCTUnwrap(stories.settingsBarButton?.customView).isDescendant(of: bar), "\(mode.name): Story Titles Settings must be mounted")
            XCTAssertTrue(try XCTUnwrap(pages.fontSettingsButton?.customView).isDescendant(of: bar), "\(mode.name): Story Detail Settings must be mounted")
            XCTAssertTrue(try XCTUnwrap(pages.originalStoryButton?.customView).isDescendant(of: bar), "\(mode.name): Story Detail Original Story must be mounted")
            if let markRead = pages.value(forKey: "markReadBarButton") as? UIBarButtonItem {
                XCTAssertFalse((detail.navigationItem.rightBarButtonItems ?? []).contains { $0 === markRead },
                               "\(mode.name): Open Portrait Duo already shows Mark Read in StoryTitlesHeaderBar and must not duplicate it in rightBarButtonItems")
            }
        }

        // Duo Fullscreen in Open Portrait: Sidebar on left (no < Feeds in secondary), all 5 Story Detail controls on right.
        let fullscreenFixture = try makeOpenPortraitDuoToolbarFixture(layout: .left,
                                                                      storyTitlesWidthMultiplier: 0.4,
                                                                      hasVisibleStory: true,
                                                                      showsTitlesBesideTiledFeeds: false,
                                                                      isDuoFullscreen: true)
        defer { fullscreenFixture.tearDown() }
        guard UIDevice.current.userInterfaceIdiom == .phone,
              fullscreenFixture.navigation.traitCollection.horizontalSizeClass == .regular,
              !Utilities.usesSystemVerticalBar(fullscreenFixture.navigation.traitCollection) else {
            throw XCTSkip("Run with iPhone Duo Open in Portrait orientation (horizontal toolbar, no vertical bar)")
        }
        fullscreenFixture.refreshToolbarAndSettle()
        let fsBar = fullscreenFixture.navigation.navigationBar
        let fsDetail = fullscreenFixture.detail
        let fsPages = fullscreenFixture.pages
        XCTAssertNil(fsDetail.navigationItem.overflowPresentationSource,
                     "Open Portrait Duo Fullscreen must not overflow Story Detail controls into '...'")
        XCTAssertEqual(fsDetail.navigationItem.leftBarButtonItems?.count, 1,
                       "Open Portrait Duo Fullscreen should show the Sidebar button on the left")
        XCTAssertEqual(fsDetail.navigationItem.rightBarButtonItems?.count, 5,
                       "Open Portrait Duo Fullscreen should show all 5 Story Detail controls on the right")
        XCTAssertTrue(try XCTUnwrap(fsPages.fontSettingsButton?.customView).isDescendant(of: fsBar))
        XCTAssertTrue(try XCTUnwrap(fsPages.originalStoryButton?.customView).isDescendant(of: fsBar))
        #endif
    }

    func test_duoOpenPortraitHorizontalBarItemPolicyOmitsDuplicateSidebarAndHiddenReaderButtons() throws {
        #if targetEnvironment(macCatalyst)
        throw XCTSkip("Duo open portrait navigation is an iOS presentation")
        #else
        // StoryTitlesHeaderBarLayoutTests.swift verifies the expanded horizontal Duo item policy deterministically
        // regardless of the host simulator's current fold posture.
        let splitFixture = try makeOpenPortraitDuoToolbarFixture(layout: .left,
                                                                 storyTitlesWidthMultiplier: 0.4,
                                                                 hasVisibleStory: true,
                                                                 showsTitlesBesideTiledFeeds: false,
                                                                 isDuoFullscreen: false)
        defer { splitFixture.tearDown() }
        if Utilities.usesSystemVerticalBar(splitFixture.navigation.traitCollection) {
            // Host is closed or landscape Duo; verify the Story Detail item policy directly.
            splitFixture.pages.updateStoryTitleNavigationButtons()
            let rightItems = splitFixture.detail.navigationItem.rightBarButtonItems ?? []
            XCTAssertEqual(rightItems.count, 5,
                           "Expanded horizontal Duo Split must provide Fullscreen, Story Actions, Style, Settings, and Original Story")
            if let markRead = splitFixture.pages.value(forKey: "markReadBarButton") as? UIBarButtonItem {
                XCTAssertFalse(rightItems.contains { $0 === markRead })
            }
            splitFixture.detail.simulatedShowsTitlesBesideTiledFeeds = true
            splitFixture.pages.updateStoryTitleNavigationButtons()
            XCTAssertTrue((splitFixture.detail.navigationItem.rightBarButtonItems ?? []).isEmpty,
                          "Tiled Feeds + Story Titles must clear Story Detail buttons while the reader is hidden")
            splitFixture.detail.simulatedShowsTitlesBesideTiledFeeds = false
            splitFixture.detail.simulatedLayout = .magazine
            splitFixture.detail.simulatedHasVisibleStory = false
            splitFixture.pages.updateStoryTitleNavigationButtons()
            XCTAssertTrue((splitFixture.detail.navigationItem.rightBarButtonItems ?? []).isEmpty,
                          "Magazine without an open story must clear Story Detail buttons")
            splitFixture.detail.simulatedLayout = .top
            splitFixture.detail.simulatedHasVisibleStory = true
            splitFixture.pages.updateStoryTitleNavigationButtons()
            let topItems = splitFixture.detail.navigationItem.rightBarButtonItems ?? []
            XCTAssertEqual(topItems.count, 5,
                           "Titles on Top on expanded horizontal Duo must omit duplicate Mark Read while keeping Story Detail controls")
            if let markRead = splitFixture.pages.value(forKey: "markReadBarButton") as? UIBarButtonItem {
                XCTAssertFalse(topItems.contains { $0 === markRead })
            }
            return
        }
        splitFixture.refreshToolbarAndSettle()
        let leftItems = splitFixture.detail.navigationItem.leftBarButtonItems ?? []
        if let sidebar = splitFixture.stories.sidebarBarButton {
            XCTAssertFalse(leftItems.contains { $0 === sidebar },
                           "Open Portrait Split already renders '< Feeds' and must not duplicate Sidebar")
        }
        XCTAssertEqual((splitFixture.detail.navigationItem.rightBarButtonItems ?? []).count, 5)
        splitFixture.detail.simulatedShowsTitlesBesideTiledFeeds = true
        splitFixture.refreshToolbarAndSettle()
        XCTAssertTrue((splitFixture.detail.navigationItem.rightBarButtonItems ?? []).isEmpty)
        #endif
    }

    private func makeOpenPortraitDuoToolbarFixture(
        layout: DetailViewController.Layout,
        storyTitlesWidthMultiplier: CGFloat,
        hasVisibleStory: Bool,
        showsTitlesBesideTiledFeeds: Bool,
        isDuoFullscreen: Bool,
        trailingColumnWidth: CGFloat? = nil
    ) throws -> OpenPortraitDuoToolbarFixture {
        let app = NewsBlurAppDelegate()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFeed = ["id": "1", "feed_title": "Swift Weekly"]
        app.storiesCollection = collection
        app.activeStory = hasVisibleStory ? ["story_hash": "1:story-1", "story_feed_id": "1", "story_title": "Swift Fixture Story One"] : nil

        let split = HeaderDuoFeedReturnSplit(style: .doubleColumn)
        app.splitViewController = split

        let detail = HeaderDuoOpenPortraitDetail()
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedLayout = layout
        detail.simulatedHasVisibleStory = hasVisibleStory
        detail.simulatedShowsTitlesBesideTiledFeeds = showsTitlesBesideTiledFeeds
        detail.simulatedDuoFullscreen = isDuoFullscreen
        app.detailViewController = detail

        let stories = HeaderDuoStories()
        stories.fixtureApp = app
        stories.appDelegate = app
        stories.storiesCollection = collection
        let settingsImage = Utilities.imageNamed("settings", sized: 30)?.withRenderingMode(.alwaysTemplate)
        let settingsButton = UIButton(type: .custom)
        settingsButton.setImage(settingsImage, for: .normal)
        settingsButton.addTarget(stories, action: #selector(FeedDetailObjCViewController.doOpenSettingsMenu(_:)), for: .touchUpInside)
        stories.settingsBarButton = UIBarButtonItem(customView: settingsButton)
        stories.settingsBarButton?.accessibilityLabel = NBLocalization.text("Settings")
        stories.setValue(ReaderStyleButton.buttonBarButtonItem(area: .titles, side: 30, target: stories, action: NSSelectorFromString("doOpenStyle:")),
                         forKey: "styleBarButton")
        detail.feedDetailViewController = stories

        let pages = HeaderDuoOpenPortraitPages()
        pages.fixtureApp = app
        pages.appDelegate = app
        pages.configureFixtureBarButtons()
        detail.storyPagesViewController = pages

        let sourceTitle = UILabel()
        sourceTitle.text = "Swift Weekly"
        sourceTitle.font = .systemFont(ofSize: 17, weight: .semibold)
        sourceTitle.lineBreakMode = .byTruncatingTail
        sourceTitle.sizeToFit()
        detail.navigationItem.titleView = sourceTitle

        detail.loadViewIfNeeded()
        detail.addChild(stories)
        stories.view.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(stories.view)
        let widthConstraint = stories.view.widthAnchor.constraint(equalTo: detail.view.widthAnchor, multiplier: storyTitlesWidthMultiplier)
        NSLayoutConstraint.activate([
            stories.view.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            stories.view.topAnchor.constraint(equalTo: detail.view.topAnchor),
            stories.view.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            widthConstraint
        ])
        stories.didMove(toParent: detail)

        let navigation = DetailNavigationController(rootViewController: detail)
        let host: HeaderDuoTestWindow
        if let trailingWidth = trailingColumnWidth {
            let container = UIViewController()
            container.view.backgroundColor = .systemBackground
            container.addChild(navigation)
            navigation.view.translatesAutoresizingMaskIntoConstraints = false
            container.view.addSubview(navigation.view)
            NSLayoutConstraint.activate([
                navigation.view.trailingAnchor.constraint(equalTo: container.view.trailingAnchor),
                navigation.view.topAnchor.constraint(equalTo: container.view.topAnchor),
                navigation.view.bottomAnchor.constraint(equalTo: container.view.bottomAnchor),
                navigation.view.widthAnchor.constraint(equalToConstant: trailingWidth)
            ])
            navigation.didMove(toParent: container)
            host = try HeaderDuoTestWindow(controller: container)
        } else {
            host = try HeaderDuoTestWindow(controller: navigation)
        }

        return OpenPortraitDuoToolbarFixture(
            app: app, split: split, detail: detail, stories: stories, pages: pages,
            navigation: navigation, host: host, sourceTitle: sourceTitle,
            storyWidthConstraint: widthConstraint
        )
    }

    private func makeBar(width: CGFloat) -> (StoryTitlesHeaderBar, UIView) {
        let parent = UIView(frame: CGRect(x: 0, y: 0, width: width, height: 100))
        let bar = StoryTitlesHeaderBar()
        bar.setup(in: parent)
        bar.updateOptionsPill(order: "newest", readFilter: "unread")
        bar.updateDiscoverVisibility(isRiver: true, isEverything: false, isSocial: false, isSaved: false, isRead: false, isWidget: false, isInfrequent: false)
        settle(bar, parent: parent)
        return (bar, parent)
    }

    private func sampledRGB(_ image: UIImage, at point: CGPoint) throws -> [CGFloat] {
        let source = try XCTUnwrap(image.cgImage)
        let pixel = try XCTUnwrap(source.cropping(to: CGRect(x: point.x * image.scale, y: point.y * image.scale,
                                                            width: 1, height: 1)))
        var bytes = [UInt8](repeating: 0, count: 4)
        try bytes.withUnsafeMutableBytes { buffer in
            let context = try XCTUnwrap(CGContext(data: buffer.baseAddress, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                                 space: CGColorSpaceCreateDeviceRGB(),
                                                 bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
            context.draw(pixel, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        }
        return bytes.prefix(3).map { CGFloat($0) / 255 }
    }

    private func settle(_ bar: StoryTitlesHeaderBar, parent: UIView) {
        // StoryTitlesHeaderBarLayoutTests.swift lets the real bounds callback and stack constraints settle after rotation.
        for _ in 0..<4 {
            parent.setNeedsLayout()
            parent.layoutIfNeeded()
            bar.relayoutPills()
            bar.headerContainer.layoutIfNeeded()
        }
    }

    private func title(of button: UIButton) -> String? {
        // StoryTitlesHeaderBarLayoutTests.swift does not fall back to cached legacy text when a configuration intentionally hides its title.
        if let configuration = button.configuration { return configuration.title }
        return button.title(for: .normal)
    }

    private func displayedText(of button: UIButton) -> String? {
        guard let label = button.titleLabel,
              let text = label.attributedText?.string ?? label.text,
              !text.isEmpty,
              label.bounds.width > 0, label.bounds.height > 0 else { return nil }
        var ancestor: UIView? = label
        while let view = ancestor {
            if view.isHidden || view.alpha <= 0.01 { return nil }
            if view === button { break }
            ancestor = view.superview
        }
        let visibleFrame = label.convert(label.bounds, to: button).intersection(button.bounds)
        return visibleFrame.isNull || visibleFrame.isEmpty ? nil : text
    }

    private func assertVisibleControlsFit(_ bar: StoryTitlesHeaderBar, file: StaticString = #filePath, line: UInt = #line) {
        let controls: [UIView] = [bar.discoverPill, bar.optionsPill, bar.searchPill, bar.markReadContainer]
        var previousRight: CGFloat = 0
        for control in controls where !control.isHidden {
            let rect = control.convert(control.bounds, to: bar.headerContainer)
            XCTAssertGreaterThanOrEqual(rect.minX, previousRight, file: file, line: line)
            XCTAssertLessThanOrEqual(rect.maxX, bar.headerContainer.bounds.width, file: file, line: line)
            XCTAssertGreaterThan(rect.width, 0, file: file, line: line)
            previousRight = rect.maxX
        }
        if !bar.searchPill.isHidden { XCTAssertGreaterThanOrEqual(bar.searchPill.bounds.width, 36, file: file, line: line) }
        if !bar.markReadContainer.isHidden {
            XCTAssertGreaterThanOrEqual(bar.markReadPill.bounds.width, 52, file: file, line: line)
            XCTAssertGreaterThanOrEqual(bar.markReadExpandButton.bounds.width, 26, file: file, line: line)
        }
    }

    private func attach(_ bar: StoryTitlesHeaderBar, name: String) {
        func display(_ layer: CALayer) {
            layer.displayIfNeeded()
            layer.sublayers?.forEach(display)
        }
        display(bar.headerContainer.layer)
        let image = UIGraphicsImageRenderer(bounds: bar.headerContainer.bounds).image { bar.headerContainer.layer.render(in: $0.cgContext) }
        let attachment = XCTAttachment(image: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}

@MainActor private final class HeaderDuoTestWindow {
    let window: UIWindow
    let controller: UIViewController
    private weak var previousKeyWindow: UIWindow?

    init(controller: UIViewController = UIViewController()) throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        previousKeyWindow = scene.windows.first(where: \.isKeyWindow)
        self.controller = controller
        window = UIWindow(windowScene: scene)
        window.rootViewController = controller
        window.makeKeyAndVisible()
        window.layoutIfNeeded()
    }

    func close() {
        window.isHidden = true
        previousKeyWindow?.makeKey()
    }
}

@MainActor private class HeaderDuoRegularHeightDetail: DetailViewController {
    override init(nibName nibNameOrNil: String?, bundle nibBundleOrNil: Bundle?) {
        super.init(nibName: nibNameOrNil, bundle: nibBundleOrNil)
        // StoryTitlesHeaderBarLayoutTests.swift models the inner display independently of the simulator host's traits.
        traitOverrides.verticalSizeClass = .regular
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        traitOverrides.verticalSizeClass = .regular
    }
}

@MainActor private final class HeaderDuoRegularDetail: HeaderDuoRegularHeightDetail {
    override var isPhone: Bool { true }
    override var storyTitlesInGrid: Bool { true }
    override var areStoryTitlesCollapsed: Bool { false }
    override func addDiscoverPreviewBackButton() {}
}

@MainActor private final class HeaderPadGridDetail: DetailViewController {
    override var isPhone: Bool { false }
    override var storyTitlesInGrid: Bool { true }
    override var areStoryTitlesCollapsed: Bool { false }
    override func addDiscoverPreviewBackButton() {}
}

@MainActor private final class HeaderDuoTiledSidebarDetail: HeaderDuoRegularHeightDetail {
    var simulatesPhone = true
    var simulatesCollapsedTitles = true
    override var isPhone: Bool { simulatesPhone }
    override var storyTitlesOnLeft: Bool { true }
    override var areStoryTitlesCollapsed: Bool { simulatesCollapsedTitles }
    override func addDiscoverPreviewBackButton() {}
}

@MainActor private final class HeaderDuoStories: FeedDetailViewController {
    var fixtureApp: NewsBlurAppDelegate?
    override var appDelegate: NewsBlurAppDelegate! {
        get { super.appDelegate }
        set { super.appDelegate = fixtureApp ?? newValue }
    }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 640, height: 440)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class HeaderUnselectedSourceStories: FeedDetailViewController {
    override var isPhone: Bool { appDelegate?.detailViewController?.isPhone ?? false }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 475, height: 669)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidDisappear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class HeaderDuoGeometryRows: NSObject, UITableViewDataSource {
    var backgroundColor: UIColor?
    var rowCount = 12
    var sectionCount = 1
    func numberOfSections(in tableView: UITableView) -> Int { sectionCount }
    func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int { rowCount }

    func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        let cell = UITableViewCell(style: .default, reuseIdentifier: nil)
        cell.textLabel?.text = "Story \(indexPath.row + 1)"
        if let backgroundColor { cell.backgroundColor = backgroundColor }
        return cell
    }
}

@MainActor private final class HeaderDuoUpdatingTable: UITableView {
    var simulatesUncommittedUpdates = false
    override var hasUncommittedUpdates: Bool { simulatesUncommittedUpdates || super.hasUncommittedUpdates }
}

@MainActor private final class HeaderDuoFullscreenTitleOwner: DetailViewController {
    var fullscreen = true
    override var isDuoFullscreenReader: Bool { fullscreen }
}

@MainActor private final class HeaderDuoFullscreenTitleStories: FeedDetailViewController {
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidDisappear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    // StoryTitlesHeaderBarLayoutTests.swift hosts only navigation rendering, without a loaded story collection to refresh on split resizing.
    override func viewWillTransition(to size: CGSize, with coordinator: UIViewControllerTransitionCoordinator) {}
}

@MainActor private final class HeaderDuoHorizontalBarNavigation: UINavigationController {
    var reportsHorizontalBarTraits = false
    override var traitCollection: UITraitCollection {
        reportsHorizontalBarTraits ? UITraitCollection(traitsFrom: [UITraitCollection(userInterfaceIdiom: .phone),
            UITraitCollection(horizontalSizeClass: .compact), UITraitCollection(verticalSizeClass: .regular)]) : super.traitCollection
    }
}

@MainActor private final class HeaderDuoMeasuredSafeAreaView: UIView {
    weak var owner: UIViewController?
    var nativeSafeTop: CGFloat = 82
    override var safeAreaInsets: UIEdgeInsets {
        var insets = super.safeAreaInsets
        insets.top = max(0, nativeSafeTop + (owner?.additionalSafeAreaInsets.top ?? 0))
        return insets
    }
}

@MainActor private final class HeaderDuoSharedTitleDetail: DetailViewController {
    var recordsScrollSources = false
    private var recordedScrollSource: UIScrollView?
    override func setContentScrollView(_ scrollView: UIScrollView?, for edge: NSDirectionalRectEdge) {
        if recordsScrollSources && edge == .top {
            recordedScrollSource = scrollView
        } else {
            super.setContentScrollView(scrollView, for: edge)
        }
    }
    override func contentScrollView(for edge: NSDirectionalRectEdge) -> UIScrollView? {
        recordsScrollSources && edge == .top ? recordedScrollSource : super.contentScrollView(for: edge)
    }
    var simulatesPhone = true
    var simulatesCompact = false
    var simulatesDiscovery = false
    override var isPhone: Bool { simulatesPhone }
    override var isPhoneOrCompact: Bool { simulatesCompact }
    override var isDiscoverSitesVisible: Bool { simulatesDiscovery }
    override var storyTitlesOnLeft: Bool { false }
    override var hasVisibleStoryForSidebarLayout: Bool { false }
    override var behaviorString: String { "tile" }
    override var feedsWidth: CGFloat {
        get { 320 }
        set {}
    }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 951, height: 669)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    // StoryTitlesHeaderBarLayoutTests.swift preserves Detail's real layout callback while excluding account loading and preferences writes.
}

@MainActor private final class HeaderDuoFeedReturnSplit: SplitViewController {
    private var primaryVisible = false
    var shownColumns: [UISplitViewController.Column] = []
    override var displayMode: UISplitViewController.DisplayMode { primaryVisible ? .oneOverSecondary : .secondaryOnly }
    override func show(_ column: UISplitViewController.Column) {
        shownColumns.append(column)
        if column == .primary { primaryVisible = true }
    }
}

@MainActor private final class HeaderDuoMenuNavigation: UINavigationController {
    var capturedPresentation: UIViewController?
    var capturedShownController: UIViewController?
    override func present(_ viewControllerToPresent: UIViewController, animated flag: Bool, completion: (() -> Void)? = nil) {
        // StoryTitlesHeaderBarLayoutTests.swift records the built menu without opening UI or invoking account actions.
        capturedPresentation = viewControllerToPresent
        completion?()
    }
    override func show(_ vc: UIViewController, sender: Any?) {
        capturedShownController = vc
    }
}

@MainActor private final class HeaderDuoRetainedReader: StoryPagesViewController {
    var verticalToolbar = true
    override var usesVerticalReaderToolbar: Bool { verticalToolbar }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 440, height: 640)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func viewSafeAreaInsetsDidChange() {}
    override func updateStoryTitleNavigationButtons() {}
    override func updateStatusBarState() {}
    override func setNextPreviousButtons() {}
}

@MainActor private final class OpenPortraitDuoToolbarFixture {
    let app: NewsBlurAppDelegate
    let split: HeaderDuoFeedReturnSplit
    let detail: HeaderDuoOpenPortraitDetail
    let stories: HeaderDuoStories
    let pages: HeaderDuoOpenPortraitPages
    let navigation: DetailNavigationController
    let host: HeaderDuoTestWindow
    let sourceTitle: UILabel
    private var storyWidthConstraint: NSLayoutConstraint

    init(app: NewsBlurAppDelegate,
         split: HeaderDuoFeedReturnSplit,
         detail: HeaderDuoOpenPortraitDetail,
         stories: HeaderDuoStories,
         pages: HeaderDuoOpenPortraitPages,
         navigation: DetailNavigationController,
         host: HeaderDuoTestWindow,
         sourceTitle: UILabel,
         storyWidthConstraint: NSLayoutConstraint) {
        self.app = app
        self.split = split
        self.detail = detail
        self.stories = stories
        self.pages = pages
        self.navigation = navigation
        self.host = host
        self.sourceTitle = sourceTitle
        self.storyWidthConstraint = storyWidthConstraint
    }

    func setStoryColumnMultiplier(_ multiplier: CGFloat) {
        storyWidthConstraint.isActive = false
        storyWidthConstraint = stories.view.widthAnchor.constraint(equalTo: detail.view.widthAnchor, multiplier: multiplier)
        storyWidthConstraint.isActive = true
    }

    func refreshToolbarAndSettle() {
        let mode: UISplitViewController.DisplayMode = detail.simulatedShowsTitlesBesideTiledFeeds ? .oneBesideSecondary : .secondaryOnly
        stories.updateSidebarButton(for: mode)
        pages.updateStoryTitleNavigationButtons()
        for _ in 0..<3 {
            navigation.view.setNeedsLayout()
            host.window.layoutIfNeeded()
            navigation.navigationBar.setNeedsLayout()
            navigation.navigationBar.layoutIfNeeded()
        }
    }

    func descendants(of view: UIView) -> [UIView] {
        [view] + view.subviews.flatMap(descendants(of:))
    }

    func tearDown() {
        host.close()
        stories.willMove(toParent: nil)
        stories.view.removeFromSuperview()
        stories.removeFromParent()
        detail.feedDetailViewController = nil
        detail.storyPagesViewController = nil
        app.detailViewController = nil
        app.splitViewController = nil
    }
}

@MainActor private final class HeaderDuoOpenPortraitDetail: DetailViewController {
    var simulatedLayout: DetailViewController.Layout = .left
    var simulatedHasVisibleStory = true
    var simulatedShowsTitlesBesideTiledFeeds = false
    var simulatedDuoFullscreen = false

    override var isPhone: Bool { true }
    override var isPhoneOrCompact: Bool { false }
    override var isDiscoverSitesVisible: Bool { false }
    override var layout: DetailViewController.Layout {
        get { simulatedLayout }
        set { simulatedLayout = newValue }
    }
    override var storyTitlesOnLeft: Bool { simulatedLayout == .left }
    override var storyTitlesInGridView: Bool { [.list, .magazine, .grid].contains(simulatedLayout) }
    override var hasVisibleStoryForSidebarLayout: Bool { simulatedHasVisibleStory }
    override var showsStoryTitlesBesideTiledFeeds: Bool { simulatedShowsTitlesBesideTiledFeeds }
    override var isDuoFullscreenReader: Bool { simulatedDuoFullscreen }
    override var areStoryTitlesCollapsed: Bool { simulatedDuoFullscreen }
    override var behaviorString: String { "tile" }
    override var feedsWidth: CGFloat {
        get { 268 }
        set {}
    }
    override func addDiscoverPreviewBackButton() {}
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 669, height: 951)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class HeaderDuoOpenPortraitPages: StoryPagesViewController {
    var fixtureApp: NewsBlurAppDelegate?
    override var appDelegate: NewsBlurAppDelegate! {
        get { super.appDelegate }
        set { super.appDelegate = fixtureApp ?? newValue }
    }
    override var isPhone: Bool { true }
    override var usesVerticalReaderToolbar: Bool { false }

    private func makeCustomImageBarItem(_ image: UIImage?, action: Selector, label: String) -> UIBarButtonItem {
        let button = UIButton(type: .custom)
        button.setImage(image, for: .normal)
        button.addTarget(self, action: action, for: .touchUpInside)
        let item = UIBarButtonItem(customView: button)
        item.accessibilityLabel = label
        return item
    }

    func configureFixtureBarButtons() {
        let settingsImage = Utilities.imageNamed("settings", sized: 30)?.withRenderingMode(.alwaysTemplate)
        fontSettingsButton = makeCustomImageBarItem(settingsImage,
                                                    action: #selector(StoryPagesObjCViewController.toggleFontSize(_:)),
                                                    label: NBLocalization.text("Story settings"))
        let styleItem = ReaderStyleButton.buttonBarButtonItem(area: .detail, side: 30, target: self, action: #selector(StoryPagesObjCViewController.openStoryStyle(_:)))
        setValue(styleItem, forKey: "styleBarButton")
        let originalImage = Utilities.imageNamed("original_button.png", sized: 30)?.withRenderingMode(.alwaysTemplate)
        originalStoryButton = makeCustomImageBarItem(originalImage,
                                                     action: #selector(StoryPagesObjCViewController.showOriginalSubview(_:)),
                                                     label: NBLocalization.text("Show original story"))
        let markReadImage = UIImage(named: "markread.png")?.withRenderingMode(.alwaysTemplate)
        let markReadItem = makeCustomImageBarItem(markReadImage,
                                                  action: NSSelectorFromString("markAllRead:"),
                                                  label: NBLocalization.text("Mark all as read"))
        setValue(markReadItem, forKey: "markReadBarButton")
        let actionsButton = StoryActionsToolbarButton { nil }
        setValue(actionsButton, forKey: "storyActionsToolbarButton")
        let actionsItem = actionsButton.makeBarItem(target: self, action: #selector(StoryPagesObjCViewController.openStoryActions(_:)), identifier: "reader-story-actions")
        setValue(actionsItem, forKey: "storyActionsBarButton")
    }

    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 401, height: 951)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func viewSafeAreaInsetsDidChange() {}
}

@MainActor final class Test_DuoClosedStoryTransitions: XCTestCase {
    private func prepareClosedDuoStack() async throws -> (app: NewsBlurAppDelegate, navigation: UINavigationController, stories: FeedDetailViewController, pages: StoryPagesViewController, window: UIWindow) {
        guard #available(iOS 27.1, *) else {
            throw XCTSkip("Duo closed vertical bar requires iOS 27.1+")
        }
        let app = try XCTUnwrap(UIApplication.shared.delegate as? NewsBlurAppDelegate)
        let feeds = try XCTUnwrap(app.feedsViewController)
        let navigation = try XCTUnwrap(feeds.navigationController)
        guard Utilities.usesSystemVerticalBar(navigation.traitCollection),
              app.detailViewController?.isPhoneOrCompact == true else {
            throw XCTSkip("Run on a closed iPhone Duo simulator with verticalBarEdge")
        }
        let stories = try XCTUnwrap(app.feedDetailViewController)
        let pages = try XCTUnwrap(app.storyPagesViewController)
        let window = try XCTUnwrap(feeds.view.window ?? navigation.view.window ?? app.window)

        for _ in 0..<40 {
            if let presenter = app.loginViewController?.presentingViewController ?? window.rootViewController?.presentedViewController {
                presenter.dismiss(animated: false)
                break
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        try await Task.sleep(nanoseconds: 200_000_000)
        app.loginViewController?.presentingViewController?.dismiss(animated: false)
        window.rootViewController?.presentedViewController?.dismiss(animated: false)
        navigation.presentedViewController?.dismiss(animated: false)

        app.showFeedsList(animated: false)
        try await Task.sleep(nanoseconds: 150_000_000)

        let feedId = "99001"
        let feedDict: [AnyHashable: Any] = [
            "id": feedId,
            "feed_title": "X",
            "favicon_color": "333333",
            "favicon_fade": "222222",
            "favicon_border": "444444",
            "favicon_text_color": "white",
        ]
        if app.dictFeeds == nil {
            app.dictFeeds = NSMutableDictionary()
        }
        app.dictFeeds[feedId] = feedDict

        let collection = app.storiesCollection!
        collection.isRiverView = false
        collection.isSocialView = false
        collection.isSocialRiverView = false
        collection.isSavedView = false
        collection.isReadView = false
        collection.activeFolder = nil
        collection.activeFeed = feedDict
        collection.feedPage = 1

        var feedStories: [NSMutableDictionary] = []
        var locations: [NSNumber] = []
        var locationIds: [String] = []
        for idx in 0..<18 {
            let hash = "\(feedId):story-\(idx)"
            let body = "<p>Paragraph one for story \(idx) testing smooth closed Duo transitions with realistic content length and layout.</p><p>Paragraph two keeps the document tall enough to measure scroll position and feed bar geometry accurately.</p>"
            let story: NSMutableDictionary = [
                "id": "story-\(idx)",
                "story_hash": hash,
                "story_feed_id": feedId,
                "story_title": "Story \(idx): long realistic headline that wraps across multiple lines in the closed Duo story titles list",
                "story_content": body,
                "story_authors": "sign0ll (@signull)",
                "story_timestamp": 1766590000 - idx * 3600,
                "read_status": 0,
                "story_permalink": "https://example.com/story/\(idx)",
            ]
            feedStories.append(story)
            locations.append(NSNumber(value: idx))
            locationIds.append(hash)
        }
        collection.activeFeedStories = feedStories
        collection.activeFeedStoryLocations = NSMutableArray(array: locations)
        collection.activeFeedStoryLocationIds = NSMutableArray(array: locationIds)
        collection.storyLocationsCount = Int32(feedStories.count)
        collection.storyCount = Int32(feedStories.count)
        app.activeStory = nil

        stories.loadViewIfNeeded()
        stories.pageFinished = true
        pages.loadViewIfNeeded()
        pages.resetPages()
        if !navigation.viewControllers.contains(stories) {
            navigation.pushViewController(stories, animated: false)
        } else {
            navigation.popToViewController(stories, animated: false)
        }
        stories.reload()
        window.layoutIfNeeded()
        try await Task.sleep(nanoseconds: 350_000_000)
        window.layoutIfNeeded()
        return (app, navigation, stories, pages, window)
    }

    func test_closedDuoPopFromStoryDetailDoesNotBumpStoryTitlesOrShiftOutgoingHeader() async throws {
        let (app, navigation, stories, pages, window) = try await prepareClosedDuoStack()
        defer { app.showFeedsList(animated: false) }

        let table = try XCTUnwrap(stories.storyTitlesTable)
        // Test both scrolled-down (like the video) and at-top states across repeated cycles.
        for scrolled in [true, false] {
            if scrolled {
                let topOffset = -table.adjustedContentInset.top
                table.setContentOffset(CGPoint(x: 0, y: topOffset + 48), animated: false)
            } else {
                table.setContentOffset(CGPoint(x: 0, y: -table.adjustedContentInset.top), animated: false)
            }
            window.layoutIfNeeded()
            try await Task.sleep(nanoseconds: 200_000_000)

            let anchorPath = IndexPath(row: 2, section: 0)
            let baselineCellY = table.convert(table.rectForRow(at: anchorPath), to: window).minY
            let baselineOffsetY = table.contentOffset.y
            let baselineAdjustedTop = table.adjustedContentInset.top
            let baselineAdditionalTop = stories.additionalSafeAreaInsets.top
            let baselineBarMinY = navigation.navigationBar.convert(navigation.navigationBar.bounds, to: window).minY
            print("DUO_TRANSITION_BASELINE scrolled=\(scrolled) cellY=\(baselineCellY) offsetY=\(baselineOffsetY) adjTop=\(baselineAdjustedTop) addTop=\(baselineAdditionalTop) barY=\(baselineBarMinY)")

            // Push Story Detail via the real row selection path.
            stories.loadStory(atRow: 2)
            let pushDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while Date() < pushDeadline {
                if navigation.topViewController === pages &&
                    navigation.transitionCoordinator == nil &&
                    pages.currentPage.hasStory &&
                    !pages.currentPage.webView.isHidden &&
                    pages.currentPage.webView.alpha > 0.99 {
                    break
                }
                try await Task.sleep(nanoseconds: 25_000_000)
            }
            try await Task.sleep(nanoseconds: 250_000_000)
            XCTAssertTrue(navigation.topViewController === pages, "Story Detail must be on top before pop")

            let page = try XCTUnwrap(pages.currentPage)
            let gradientBeforePopY = page.feedTitleGradient?.convert(page.feedTitleGradient.bounds, to: window).minY ?? -1
            let webOffsetBeforePopY = page.webView.scrollView.contentOffset.y
            let webAdjTopBeforePop = page.webView.scrollView.adjustedContentInset.top
            print("DUO_DETAIL_BEFORE_POP scrolled=\(scrolled) gradY=\(gradientBeforePopY) webOffsetY=\(webOffsetBeforePopY) webAdjTop=\(webAdjTopBeforePop) storiesAddTop=\(stories.additionalSafeAreaInsets.top) storiesTableOffset=\(table.contentOffset.y) storiesTableAdjTop=\(table.adjustedContentInset.top)")

            // Pop back to Story Titles with animation and sample every ~16ms through settle.
            navigation.popViewController(animated: true)
            var samples: [(ms: Int, cellY: CGFloat, viewY: CGFloat, tableY: CGFloat, safeTop: CGFloat, offsetY: CGFloat, adjTop: CGFloat, addTop: CGFloat, barY: CGFloat, barH: CGFloat, gradY: CGFloat, webOffY: CGFloat, inTrans: Bool)] = []
            let start = Date()
            while Date().timeIntervalSince(start) < 1.0 {
                let ms = Int(Date().timeIntervalSince(start) * 1000)
                let cellY = table.convert(table.rectForRow(at: anchorPath), to: window).minY
                let viewY = stories.view.convert(stories.view.bounds, to: window).minY
                let tableY = table.convert(table.bounds, to: window).minY
                let barRect = navigation.navigationBar.convert(navigation.navigationBar.bounds, to: window)
                let gradY = page.feedTitleGradient?.convert(page.feedTitleGradient.bounds, to: window).minY ?? -1
                samples.append((ms, cellY, viewY, tableY, stories.view.safeAreaInsets.top, table.contentOffset.y, table.adjustedContentInset.top, stories.additionalSafeAreaInsets.top, barRect.minY, barRect.height, gradY, page.webView.scrollView.contentOffset.y, navigation.transitionCoordinator != nil))
                try await Task.sleep(nanoseconds: 16_000_000)
            }

            for s in samples where s.ms <= 650 && (s.ms % 96 < 18 || abs(s.cellY - baselineCellY) > 1.5) {
                print("DUO_POP_SAMPLE scrolled=\(scrolled) t=\(s.ms)ms inTrans=\(s.inTrans) cellY=\(String(format: "%.1f", s.cellY)) viewY=\(String(format: "%.1f", s.viewY)) tableY=\(String(format: "%.1f", s.tableY)) safeTop=\(String(format: "%.1f", s.safeTop)) offsetY=\(String(format: "%.1f", s.offsetY)) adjTop=\(String(format: "%.1f", s.adjTop)) addTop=\(String(format: "%.1f", s.addTop)) barY=\(String(format: "%.1f", s.barY)) barH=\(String(format: "%.1f", s.barH))")
            }

            let cellYs = samples.map(\.cellY)
            let minCellY = cellYs.min() ?? baselineCellY
            let maxCellY = cellYs.max() ?? baselineCellY
            let finalCellY = cellYs.last ?? baselineCellY
            print("DUO_POP_SUMMARY scrolled=\(scrolled) baseline=\(baselineCellY) min=\(minCellY) max=\(maxCellY) final=\(finalCellY) span=\(maxCellY - minCellY)")

            XCTAssertLessThanOrEqual(maxCellY - minCellY, 1.5,
                                     "Story Titles bumped vertically during/after pop (scrolled=\(scrolled), baseline=\(baselineCellY), min=\(minCellY), max=\(maxCellY), final=\(finalCellY))")
            XCTAssertEqual(finalCellY, baselineCellY, accuracy: 1.5,
                           "Story Titles must return to its exact pre-push vertical position (scrolled=\(scrolled))")

            let inTransGradYs = samples.filter(\.inTrans).map(\.gradY).filter { $0 > -500 }
            if let minGrad = inTransGradYs.min(), gradientBeforePopY >= 0 {
                XCTAssertEqual(minGrad, gradientBeforePopY, accuracy: 2.0,
                               "Outgoing Story Detail header must not jump upward during pop (scrolled=\(scrolled), before=\(gradientBeforePopY), min=\(minGrad))")
            }
        }
    }

    func test_closedDuoInteractivePopPreservesOutgoingTransparentHeaderAndStoryTitlesGeometry() async throws {
        let (app, navigation, stories, pages, window) = try await prepareClosedDuoStack()
        let previousDelegate = navigation.delegate
        defer {
            navigation.delegate = previousDelegate
            app.showFeedsList(animated: false)
        }

        let table = try XCTUnwrap(stories.storyTitlesTable)
        table.setContentOffset(CGPoint(x: 0, y: -table.adjustedContentInset.top + 48), animated: false)
        window.layoutIfNeeded()
        try await Task.sleep(nanoseconds: 200_000_000)

        let anchorPath = IndexPath(row: 2, section: 0)
        let baselineCellY = table.convert(table.rectForRow(at: anchorPath), to: window).minY

        stories.loadStory(atRow: 2)
        let pushDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while Date() < pushDeadline {
            if navigation.topViewController === pages &&
                navigation.transitionCoordinator == nil &&
                pages.currentPage.hasStory &&
                !pages.currentPage.webView.isHidden &&
                pages.currentPage.webView.alpha > 0.99 {
                break
            }
            try await Task.sleep(nanoseconds: 25_000_000)
        }
        try await Task.sleep(nanoseconds: 250_000_000)
        XCTAssertTrue(navigation.topViewController === pages)

        let transition = DuoInteractivePopDriver()
        navigation.delegate = transition
        for cancelled in [true, false] {
            transition.driver = UIPercentDrivenInteractiveTransition()
            navigation.popViewController(animated: true)
            transition.driver?.update(0.25)
            try await Task.sleep(nanoseconds: 80_000_000)

            let bar = navigation.navigationBar
            let sharedBarAlpha = bar.standardAppearance.backgroundColor?.cgColor.alpha ?? 0
            let pagesItemAlpha = pages.navigationItem.standardAppearance?.backgroundColor?.cgColor.alpha ?? 0
            let storiesItemAlpha = stories.navigationItem.standardAppearance?.backgroundColor?.cgColor.alpha ?? 0
            let midSwipeCellY = table.convert(table.rectForRow(at: anchorPath), to: window).minY
            print("DUO_INTERACTIVE_POP cancelled=\(cancelled) sharedBarAlpha=\(sharedBarAlpha) pagesItemAlpha=\(pagesItemAlpha) storiesItemAlpha=\(storiesItemAlpha) baselineCellY=\(baselineCellY) midSwipeCellY=\(midSwipeCellY)")

            XCTAssertEqual(sharedBarAlpha, 0, accuracy: 0.01,
                           "FeedDetail.updateTheme must not snap an opaque slab onto the shared navigationBar during interactive swipe-back (cancelled=\(cancelled))")
            XCTAssertEqual(pagesItemAlpha, 0, accuracy: 0.01,
                           "StoryPages must keep its transparent navigationItem appearance during interactive swipe-back")
            XCTAssertGreaterThan(storiesItemAlpha, 0.99,
                                 "FeedDetail must configure its opaque navigationItem appearance for native cross-fade")
            XCTAssertEqual(midSwipeCellY, baselineCellY, accuracy: 1.5,
                           "Story Titles rows revealed beneath interactive swipe-back must already sit at their exact resting Y")

            if cancelled { transition.driver?.cancel() } else { transition.driver?.finish() }
            let settleDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while Date() < settleDeadline, navigation.transitionCoordinator != nil {
                try await Task.sleep(nanoseconds: 20_000_000)
            }
            try await Task.sleep(nanoseconds: 150_000_000)
            if cancelled {
                XCTAssertTrue(navigation.topViewController === pages)
                XCTAssertEqual(bar.standardAppearance.backgroundColor?.cgColor.alpha ?? 0, 0, accuracy: 0.01,
                               "Cancelling interactive swipe-back must leave StoryPages's transparent shared bar intact")
            } else {
                XCTAssertTrue(navigation.topViewController === stories)
                XCTAssertGreaterThan(bar.standardAppearance.backgroundColor?.cgColor.alpha ?? 0, 0.99,
                                     "Completing interactive swipe-back must sync FeedDetail's opaque appearance onto the shared bar")
                let finalCellY = table.convert(table.rectForRow(at: anchorPath), to: window).minY
                XCTAssertEqual(finalCellY, baselineCellY, accuracy: 1.5,
                               "Story Titles must not bump vertically when interactive swipe-back completes")
            }
        }
    }

    func test_closedDuoPushToStoryDetailTransitionsSmoothlyWithoutBlankSlideOrAbruptDraw() async throws {
        let (app, navigation, stories, pages, window) = try await prepareClosedDuoStack()
        defer { app.showFeedsList(animated: false) }

        // StoryTitlesHeaderBarLayoutTests.swift verifies cold open (row 2), reopen (row 2), preloaded neighbor (row 3), and distant fresh open (row 8).
        let cycles: [(cycle: Int, row: Int, expectPrepainted: Bool)] = [
            (1, 2, false),
            (2, 2, true),
            (3, 3, true),
            (4, 8, false),
        ]
        for spec in cycles {
            let cycle = spec.cycle
            stories.loadStory(atRow: spec.row)

            var samples: [(ms: Int, topIsPages: Bool, inTrans: Bool, pagePresX: CGFloat, webHidden: Bool, webAlpha: CGFloat, webPresAlpha: CGFloat, webW: CGFloat, scrollW: CGFloat, gradW: CGFloat, gradY: CGFloat, hasStory: Bool)] = []
            let start = Date()
            let sampleDeadline = start.addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            var settledAt: Date?
            while Date() < sampleDeadline {
                let now = Date()
                let ms = Int(now.timeIntervalSince(start) * 1000)
                let topIsPages = navigation.topViewController === pages
                let inTrans = navigation.transitionCoordinator != nil
                let pagePresX = pages.view.layer.presentation()?.convert(pages.view.bounds, to: window.layer).minX ?? pages.view.convert(pages.view.bounds, to: window).minX
                let cur = pages.currentPage
                let webHidden = cur?.webView.isHidden ?? true
                let webAlpha = cur?.webView.alpha ?? 0
                let webPresAlpha = CGFloat(cur?.webView.layer.presentation()?.opacity ?? Float(webAlpha))
                let webW = cur?.webView.bounds.width ?? 0
                let scrollW = pages.scrollView.bounds.width
                let gradRect = cur?.feedTitleGradient?.convert(cur?.feedTitleGradient.bounds ?? .zero, to: window) ?? .zero
                samples.append((ms, topIsPages, inTrans, pagePresX, webHidden, webAlpha, webPresAlpha, webW, scrollW, gradRect.width, gradRect.minY, cur?.hasStory ?? false))
                let isSettled = topIsPages && !inTrans && !webHidden && webAlpha > 0.99 && webPresAlpha > 0.99 && ms > 100
                if isSettled {
                    if settledAt == nil { settledAt = now }
                    if let settledAt, now.timeIntervalSince(settledAt) >= 0.15 { break }
                } else {
                    settledAt = nil
                }
                try await Task.sleep(nanoseconds: 16_000_000)
            }

            let finalScrollW = pages.scrollView.bounds.width
            for s in samples where s.ms <= 800 && (s.ms % 48 < 18 || s.inTrans) {
                print("DUO_PUSH_SAMPLE cycle=\(cycle) row=\(spec.row) t=\(s.ms)ms top=\(s.topIsPages) inTrans=\(s.inTrans) presX=\(String(format: "%.1f", s.pagePresX)) hidden=\(s.webHidden) alpha=\(String(format: "%.2f", s.webAlpha)) presAlpha=\(String(format: "%.2f", s.webPresAlpha)) webW=\(String(format: "%.1f", s.webW)) scrollW=\(String(format: "%.1f", s.scrollW)) gradW=\(String(format: "%.1f", s.gradW)) gradY=\(String(format: "%.1f", s.gradY)) has=\(s.hasStory)")
            }

            let duringPush = samples.filter { $0.topIsPages && $0.inTrans }
            let firstVisibleAfterPush = samples.first { $0.topIsPages && !$0.webHidden && $0.webAlpha > 0.5 }
            let pushStartMs = duringPush.first?.ms ?? 100
            let pushEndedSample = samples.first { $0.topIsPages && !$0.inTrans && $0.ms >= pushStartMs }
            print("DUO_PUSH_SUMMARY cycle=\(cycle) row=\(spec.row) finalScrollW=\(finalScrollW) duringPushCount=\(duringPush.count) firstVisibleMs=\(firstVisibleAfterPush?.ms ?? -1) pushEndedMs=\(pushEndedSample?.ms ?? -1)")

            // 1. Viewport width during push must already match final vertical-bar width (no late width shrink).
            for s in duringPush where s.webW > 0 {
                XCTAssertEqual(s.webW, finalScrollW, accuracy: 1.5,
                               "Cycle \(cycle) row \(spec.row): WebView must be laid out at final vertical-bar width during push, not full screen width (t=\(s.ms)ms, webW=\(s.webW), final=\(finalScrollW))")
            }
            // 2. Story content must never snap abruptly from alpha 0 -> 1 in a single frame without fading.
            let intermediateFadeSamples = samples.filter { $0.topIsPages && !$0.webHidden && $0.webPresAlpha > 0.05 && $0.webPresAlpha < 0.95 }
            let blankSlidingSamples = duringPush.filter { $0.pagePresX < window.bounds.width - 20 && ($0.webHidden || $0.webPresAlpha < 0.05) }
            print("DUO_PUSH_SMOOTHNESS cycle=\(cycle) row=\(spec.row) blankSlidingCount=\(blankSlidingSamples.count) intermediateFadeCount=\(intermediateFadeSamples.count)")

            if let pushEnd = pushEndedSample, let firstVis = firstVisibleAfterPush {
                XCTAssertLessThanOrEqual(firstVis.ms, pushEnd.ms,
                                         "Cycle \(cycle) row \(spec.row): Story Detail must already be painted/visible before the push transition finishes (firstVisible=\(firstVis.ms)ms, pushEnded=\(pushEnd.ms)ms)")
            } else {
                XCTFail("Cycle \(cycle) row \(spec.row): Story Detail never became visible after push")
            }

            if spec.expectPrepainted {
                // Re-opening the same story or an already-preloaded neighbor must slide in already painted with zero blank frames.
                XCTAssertEqual(blankSlidingSamples.count, 0,
                               "Cycle \(cycle) row \(spec.row): Preloaded story must slide in smoothly already painted, not blank for \(blankSlidingSamples.count) frames")
            } else {
                // Fresh stories may fade in smoothly as WebKit paints, or arrive already painted, but must NEVER snap 0 -> 1 in a single frame.
                let snappedWithoutFade = !blankSlidingSamples.isEmpty && intermediateFadeSamples.isEmpty
                XCTAssertFalse(snappedWithoutFade,
                               "Cycle \(cycle) row \(spec.row): Story Detail slid in blank (\(blankSlidingSamples.count) frames) and then abruptly snapped to full opacity without fading")
            }

            // Wait briefly for neighbor preloading before popping back so cycle 3 tests a genuinely preloaded neighbor.
            if cycle == 2 {
                let neighborDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
                while Date() < neighborDeadline {
                    if let next = pages.nextPage, next.hasStory && !next.webView.isHidden { break }
                    try await Task.sleep(nanoseconds: 25_000_000)
                }
            }

            // Pop back to Story Titles for the next cycle.
            navigation.popViewController(animated: true)
            let popDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while Date() < popDeadline {
                if navigation.topViewController === stories && navigation.transitionCoordinator == nil { break }
                try await Task.sleep(nanoseconds: 25_000_000)
            }
            try await Task.sleep(nanoseconds: 250_000_000)
        }

        // StoryTitlesHeaderBarLayoutTests.swift verifies popping all the way back to Feeds still clears the departed article.
        stories.loadStory(atRow: 2)
        let reopenDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while Date() < reopenDeadline {
            if navigation.topViewController === pages &&
                navigation.transitionCoordinator == nil &&
                pages.currentPage.hasStory &&
                !pages.currentPage.webView.isHidden {
                break
            }
            try await Task.sleep(nanoseconds: 25_000_000)
        }
        XCTAssertTrue(pages.currentPage.hasStory)
        navigation.popViewController(animated: false)
        window.layoutIfNeeded()
        XCTAssertTrue(navigation.topViewController === stories)
        XCTAssertTrue(pages.currentPage.hasStory,
                      "Popping back to Story Titles in the same feed must retain the painted article")

        // Pushing and popping directly to Feeds (root) must still clear the departed article.
        navigation.pushViewController(pages, animated: false)
        window.layoutIfNeeded()
        navigation.popToRootViewController(animated: false)
        window.layoutIfNeeded()
        XCTAssertFalse(pages.currentPage.hasStory,
                       "Popping all the way back to Feeds must still clear the departed article")
    }
}

@MainActor private final class DuoInteractivePopDriver: NSObject, UINavigationControllerDelegate, UIViewControllerAnimatedTransitioning {
    var driver: UIPercentDrivenInteractiveTransition?
    func navigationController(_ navigationController: UINavigationController,
                              animationControllerFor operation: UINavigationController.Operation,
                              from fromVC: UIViewController, to toVC: UIViewController) -> UIViewControllerAnimatedTransitioning? { self }
    func navigationController(_ navigationController: UINavigationController,
                              interactionControllerFor animationController: UIViewControllerAnimatedTransitioning) -> UIViewControllerInteractiveTransitioning? { driver }
    func transitionDuration(using transitionContext: UIViewControllerContextTransitioning?) -> TimeInterval { 0.4 }
    func animateTransition(using context: UIViewControllerContextTransitioning) {
        guard let from = context.view(forKey: .from), let to = context.view(forKey: .to),
              let target = context.viewController(forKey: .to) else { context.completeTransition(false); return }
        context.containerView.insertSubview(to, belowSubview: from)
        to.frame = context.finalFrame(for: target)
        UIView.animate(withDuration: transitionDuration(using: context), animations: {
            from.transform = CGAffineTransform(translationX: from.bounds.width, y: 0)
        }, completion: { _ in
            from.transform = .identity
            context.completeTransition(!context.transitionWasCancelled)
        })
    }
}
