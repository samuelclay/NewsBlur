import XCTest
import Combine
import SwiftUI
import WebKit

@testable import NewsBlur

@MainActor final class Test_StoryListReload: XCTestCase {
    func test_legacyTableReloadDoesNotRebuildUnusedSwiftUIStories() {
        let controller = StoryListReloadController()
        let cache = StoryListReloadCache()
        controller.storyCache = cache

        controller.configureDataSource()

        XCTAssertEqual(controller.tableReloadCount, 1)
        XCTAssertEqual(cache.reloadCount, 0)
        XCTAssertEqual(cache.dashboardRedrawCount, 0)
    }

    func test_switchingFromLegacyTableBuildsCurrentSwiftUIStories() {
        let controller = StoryListReloadController()
        let cache = StoryListReloadCache()
        controller.storyCache = cache
        controller.configureDataSource()

        controller.legacyTableForTest = false
        controller.configureDataSource()

        XCTAssertEqual(controller.tableReloadCount, 1)
        XCTAssertEqual(cache.reloadCount, 1)
    }

    func test_gridAndExperimentalLayoutsStillRebuildTheirStoryCache() {
        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        let cache = StoryListReloadCache()
        controller.storyCache = cache

        controller.configureDataSource()

        XCTAssertEqual(controller.tableReloadCount, 0)
        XCTAssertEqual(cache.reloadCount, 1)
    }

    func test_emptyLastPageRefreshesTheFooterWithoutReplacingStories() {
        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        let app = NewsBlurAppDelegate()
        let collection = StoriesCollection()
        collection.appDelegate = app
        app.storiesCollection = collection
        collection.setStories([["story_hash": "1:one", "story_feed_id": 1, "story_title": "One",
                                "story_timestamp": 1_800_000_030, "read_status": 0]])
        let cache = StoryCache(appDelegate: app)
        controller.storyCache = cache
        controller.pageFinished = false
        controller.configureDataSource()
        let first = cache.all.first
        XCTAssertNotNil(first)

        // StoryListReloadTests.swift models an empty page after the first page has already been displayed.
        var refreshed = false
        let observer = cache.objectWillChange.sink { refreshed = true }
        defer { observer.cancel() }
        controller.pageFinished = true
        controller.configureDataSource()
        XCTAssertTrue(refreshed, "The end marker must replace the loading indicator even when no rows changed")
        XCTAssertTrue(cache.all.first === first)
        refreshed = false
        controller.configureDataSource()
        XCTAssertFalse(refreshed, "An unchanged list and footer should stay put")
        controller.pageFinished = false
        controller.configureDataSource()
        XCTAssertTrue(refreshed, "Starting a new fetch must clear the end marker")
    }

    func test_dashboardRootRedrawsWithoutReloadingStoryList() {
        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        controller.dashboardForTest = true
        controller.dashboardIndex = -1
        let cache = StoryListReloadCache()
        controller.storyCache = cache

        controller.configureDataSource()

        XCTAssertEqual(cache.dashboardRedrawCount, 1)
        XCTAssertEqual(cache.reloadCount, 0)
        XCTAssertEqual(controller.tableReloadCount, 0)
    }

    func test_selectedDashboardModuleStillReloadsItsStories() {
        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        controller.dashboardForTest = true
        controller.dashboardIndex = 0
        let cache = StoryListReloadCache()
        controller.storyCache = cache

        controller.configureDataSource()

        XCTAssertEqual(cache.dashboardRedrawCount, 1)
        XCTAssertEqual(cache.reloadCount, 1)
        XCTAssertEqual(controller.tableReloadCount, 0)
    }

    func test_parentMidpointUsesActualCellGeometryRegardlessOfPreviewChildrenAndInsets() throws {
        try withGeometryPreferences {
            var heights = Set<Int>()
            for textSize in [FeedDetailTextSize.titleOnly, .short, .medium, .long] {
                for childCount in [0, 1, 5] {
                    for inset: CGFloat in [0, 47, 101] {
                        let fixture = try makeGeometryFixture(children: [childCount], textSize: textSize, inset: inset)
                        let parent = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 0))
                        let next = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 1))
                        let rect = fixture.table.rectForRow(at: parent)
                        XCTAssertGreaterThan(rect.height, 0, "The real table must have measured its parent row")
                        heights.insert(Int(rect.height.rounded()))
                        XCTAssertEqual(next.row - parent.row - 1, childCount, "Use the production Match/Related row builder")
                        XCTAssertEqual(fixture.table.adjustedContentInset.top, inset, accuracy: 0.01)
                        XCTAssertGreaterThanOrEqual(rect.minY, fixture.table.tableHeaderView!.frame.height)
                        fixture.scroll(top: rect.midY - 0.5)
                        XCTAssertTrue(fixture.controller.marked.isEmpty, "Too early: size=\(textSize.rawValue), children=\(childCount), inset=\(inset)")
                        fixture.scroll(top: rect.midY + 0.5)
                        XCTAssertEqual(fixture.controller.marked, ["geometry-0"], "Too late: size=\(textSize.rawValue), children=\(childCount), inset=\(inset), height=\(rect.height)")
                    }
                }
            }
            XCTAssertGreaterThan(heights.count, 3, "Exercise real variable parent heights")
        }
    }

    func test_parentMidpointPreservesRealClusterModelAndVisibleCells() throws {
        try withGeometryPreferences {
            for clusterMarkRead in [true, false] {
                for spacing in ["compact", "comfortable"] {
                    UserDefaults.standard.set(spacing, forKey: "feed_list_spacing")
                    let fixture = try makeGeometryFixture(children: [4], textSize: .long, clusterMarkRead: clusterMarkRead)
                    let parentPath = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 0))
                    let paths = (0...4).map { IndexPath(row: parentPath.row + $0, section: 0) }
                    let cells = try paths.map { try XCTUnwrap(fixture.table.cellForRow(at: $0) as? FeedDetailTableCell) }
                    let reloadCount = fixture.table.reloadCount
                    fixture.scroll(top: fixture.table.rectForRow(at: parentPath).midY + 0.5)
                    XCTAssertEqual(fixture.controller.marked, ["geometry-0"])
                    let parent = try XCTUnwrap(fixture.controller.getStoryAtLocation(0))
                    XCTAssertEqual(parent["read_status"] as? Int, 1)
                    let children = try XCTUnwrap(parent["cluster_stories"] as? [[String: Any]])
                    XCTAssertEqual(children.map { $0["read_status"] as? Int }, Array(repeating: clusterMarkRead ? 1 : 0, count: 4))
                    for (index, path) in paths.enumerated() {
                        XCTAssertTrue(fixture.table.cellForRow(at: path) === cells[index])
                        XCTAssertEqual(cells[index].isRead, index == 0 || clusterMarkRead)
                    }
                    XCTAssertEqual(fixture.table.reloadCount, reloadCount)
                    XCTAssertEqual(fixture.table.rowReloadCount, 0)
                    let next = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 1))
                    fixture.scroll(top: fixture.table.rectForRow(at: next).minY - 0.5)
                    XCTAssertEqual(fixture.controller.marked, ["geometry-0"], "Children must not cause independent read operations")
                }
            }
        }
    }

    func test_fastScrollCrossesEachParentMidpointOnceAndReverseDoesNotRepeat() throws {
        try withGeometryPreferences {
            let fixture = try makeGeometryFixture(children: [5, 0, 2, 1], textSize: .medium, inset: 47)
            let third = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 2))
            let rect = fixture.table.rectForRow(at: third)
            fixture.scroll(top: rect.midY - 0.5)
            XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1"])
            fixture.scroll(top: rect.midY + 0.5)
            XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1", "geometry-2"])
            fixture.scroll(top: 0)
            fixture.scroll(top: rect.midY + 0.5)
            XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1", "geometry-2"])
            XCTAssertEqual(fixture.controller.getStoryAtLocation(3)?["read_status"] as? Int, 0)
        }
    }

    func test_lastParentMarksBeforeItsRelatedChildrenAndLoadingRow() throws {
        try withGeometryPreferences {
            let fixture = try makeGeometryFixture(children: [0, 5], textSize: .long, count: 2)
            let last = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 1))
            fixture.scroll(top: fixture.table.rectForRow(at: last).midY + 0.5)
            XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1"])
            XCTAssertEqual(fixture.table.numberOfRows(inSection: 0), 8, "Two parents, five children and the loading row")
        }
    }

    private func withGeometryPreferences(_ body: () throws -> Void) rethrows {
        let defaults = UserDefaults.standard
        let keys = ["story_clustering", "feed_list_spacing", "feed_list_font_size"]
        let previous = keys.map { defaults.object(forKey: $0) }
        defer {
            for (key, value) in zip(keys, previous) {
                if let value { defaults.set(value, forKey: key) }
                else { defaults.removeObject(forKey: key) }
            }
        }
        defaults.set(true, forKey: "story_clustering")
        defaults.set("comfortable", forKey: "feed_list_spacing")
        defaults.set("medium", forKey: "feed_list_font_size")
        try body()
    }

    private func makeGeometryFixture(children childCounts: [Int], textSize: FeedDetailTextSize,
                                     inset: CGFloat = 0, clusterMarkRead: Bool = true, count: Int = 12,
                                     newStoriesRow: NewStoriesRowState? = nil) throws -> StoryListGeometryFixture {
        let app = NewsBlurAppDelegate()
        app.selectedIntelligence = 0
        app.isPremium = true
        app.isPremiumArchive = true
        app.recentlyReadStories = NSMutableDictionary()
        app.dictUserProfile = ["preferences": ["cluster_mark_read": clusterMarkRead]]
        app.dictFeeds = ["1": ["id": 1, "feed_title": "Parent", "active": 1],
                         "2": ["id": 2, "feed_title": "Related", "active": 1]]
        let stories = StoriesCollection()
        stories.appDelegate = app
        stories.isRiverView = true
        stories.setStories((0..<count).map { index -> [String: Any] in
            let children = (0..<(index < childCounts.count ? childCounts[index] : 0)).map { child -> [String: Any] in
                ["story_hash": "child-\(index)-\(child)", "story_feed_id": 2, "story_title": "Related report \(child)",
                 "story_timestamp": 1_800_000_000 - child, "cluster_tier": child.isMultiple(of: 2) ? "title" : "semantic", "read_status": 0]
            }
            return ["story_hash": "geometry-\(index)", "story_feed_id": 1, "read_status": 0,
                    "story_title": "Parent report with a title whose full cell geometry changes with the preview size",
                    "story_content": String(repeating: "Preview content is part of the parent cell. ", count: 12),
                    "short_parsed_date": "3m", "story_authors": "Reporter", "image_urls": [],
                    "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0], "cluster_stories": children]
        })
        app.storiesCollection = stories
        let controller = StoryListGeometryController()
        controller.newStoriesRowForTest = newStoriesRow
        controller.appDelegate = app
        controller.storiesCollection = stories
        controller.textSize = textSize
        controller.pageFetching = true
        controller.isOnline = false
        controller.messageView = UIView()
        controller.messageView.isHidden = true
        let table = StoryListGeometryTable(frame: CGRect(x: 0, y: 0, width: 390, height: 780), style: .plain)
        table.estimatedRowHeight = 0
        table.estimatedSectionHeaderHeight = 0
        table.estimatedSectionFooterHeight = 0
        table.contentInsetAdjustmentBehavior = .never
        table.contentInset = UIEdgeInsets(top: inset, left: 0, bottom: 37, right: 0)
        table.tableHeaderView = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: inset == 0 ? 0 : 53))
        controller.storyTitlesTable = table
        controller.view = UIView(frame: table.frame)
        controller.view.addSubview(table)
        let rows = try XCTUnwrap(controller.perform(NSSelectorFromString("buildVisibleStoryRows"))?.takeUnretainedValue() as? [[String: Any]])
        controller.setValue(rows, forKey: "visibleStoryRows")
        table.dataSource = controller
        table.delegate = controller
        table.reloadData()
        table.layoutIfNeeded()
        XCTAssertEqual(table.numberOfSections, 1, "FeedDetail requires the empty/error message view to be hidden before displaying rows")
        XCTAssertEqual(table.numberOfRows(inSection: 0), rows.count + 1)
        controller.setValue(NSNotFound, forKey: "scrollingMarkReadRow")
        let fixture = StoryListGeometryFixture(controller: controller, table: table)
        fixture.scroll(top: 0)
        XCTAssertTrue(controller.marked.isEmpty, "Opening a list must not mark the first story")
        return fixture
    }

    func test_scrollingMarksPassedStoriesWithoutReloadingOrReplacingVisibleCells() throws {
        try withGeometryPreferences {
            let fixture = try makeGeometryFixture(children: [], textSize: .long)
            let path = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 0))
            let cell = try XCTUnwrap(fixture.table.cellForRow(at: path) as? FeedDetailTableCell)
            let reloadCount = fixture.table.reloadCount
            fixture.scroll(top: fixture.table.rectForRow(at: path).midY + 0.5)
            XCTAssertEqual(fixture.controller.marked, ["geometry-0"])
            XCTAssertTrue(fixture.table.cellForRow(at: path) === cell)
            XCTAssertTrue(cell.isRead)
            XCTAssertEqual(fixture.table.rowReloadCount, 0)
            XCTAssertEqual(fixture.table.reloadCount, reloadCount)
            XCTAssertEqual(fixture.controller.value(forKey: "scrollingMarkReadRow") as? Int, 1)
            let next = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 1))
            fixture.scroll(top: fixture.table.rectForRow(at: next).midY + 0.5)
            fixture.controller.checkScroll()
            XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1"])
        }
    }

    // The inline "N new stories" row isn't a story: it takes no story location, and resting on it or scrolling past it
    // must not mark stories read. A row without a story once counted as the list's end, marking everything.
    func test_inlineNewStoriesRowIsNotAStoryForLocationsOrScrollReading() throws {
        try withGeometryPreferences {
            for atBottom in [false, true] {
                let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 4,
                                                      newStoriesRow: NewStoriesRowState(count: 3, atBottom: atBottom))
                let rowIndex = atBottom ? 4 : 0
                XCTAssertTrue(fixture.table.cellForRow(at: IndexPath(row: rowIndex, section: 0)) is NewStoriesRowCell)
                XCTAssertEqual(fixture.controller.indexPath(forStoryLocation: 0), IndexPath(row: atBottom ? 0 : 1, section: 0))
                XCTAssertEqual(fixture.controller.indexPath(forStoryLocation: 3), IndexPath(row: atBottom ? 3 : 4, section: 0))

                let row = fixture.table.rectForRow(at: IndexPath(row: rowIndex, section: 0))
                fixture.scroll(top: row.midY)
                XCTAssertEqual(fixture.controller.marked, atBottom ? (0..<4).map { "geometry-\($0)" } : [],
                               "resting on the row marks only the stories above it")
            }
        }
    }

    // Reproduces the bug where inserting the inline "N new stories" row snapped cells down without animation and then
    // ReaderMotion's status-row fallback animated NewStoriesRowCell up from the bottom (+16pt -> 0pt).
    func test_inlineNewStoriesRowGrowsFromTopInsteadOfUpwardReaderMotionEntrance() throws {
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            defaults.set(false, forKey: "reduce_motion")
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 6)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            fixture.controller.runRealWillDisplay = true
            ReaderMotion.session(fixture.controller).didAppear()

            fixture.controller.newStoriesRowForTest = NewStoriesRowState(count: 2, atBottom: false)
            fixture.controller.newStoriesRowDidChange()

            let rowPath = IndexPath(row: 0, section: 0)
            let rowCell = try XCTUnwrap(fixture.table.cellForRow(at: rowPath) as? NewStoriesRowCell)
            XCTAssertNil(rowCell.layer.animation(forKey: "readerEntrance"),
                         "NewStoriesRowCell must never receive ReaderMotion's upward status-row entrance")

            let mask = try XCTUnwrap(rowCell.layer.mask,
                                     "Inserting at the top must clip-grow NewStoriesRowCell from its top edge")
            XCTAssertEqual(mask.anchorPoint.y, 0, accuracy: 0.001)
            let maskGrowth = try XCTUnwrap(mask.animation(forKey: "newStoriesRowGrowth") as? CABasicAnimation)
            XCTAssertEqual(maskGrowth.keyPath, "bounds.size.height")
            XCTAssertEqual((maskGrowth.fromValue as? NSNumber)?.doubleValue ?? -1, 0, accuracy: 0.01)
            XCTAssertEqual((maskGrowth.toValue as? NSNumber)?.doubleValue ?? -1, Double(NewStoriesRowCell.height), accuracy: 0.01)

            let contentGroup = try XCTUnwrap(rowCell.contentView.layer.animation(forKey: "newStoriesRowGrowth") as? CAAnimationGroup)
            let contentSlide = try XCTUnwrap(contentGroup.animations?.compactMap { $0 as? CABasicAnimation }.first { $0.keyPath == "transform.translation.y" })
            XCTAssertEqual((contentSlide.fromValue as? NSNumber)?.doubleValue ?? 0, -Double(NewStoriesRowCell.height), accuracy: 0.01)
            XCTAssertEqual((contentSlide.toValue as? NSNumber)?.doubleValue ?? 1, 0, accuracy: 0.01)

            let firstStoryCell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 1, section: 0)) as? FeedDetailTableCell)
            let storyPush = try XCTUnwrap(firstStoryCell.layer.animation(forKey: "newStoriesRowGrowth") as? CABasicAnimation)
            XCTAssertEqual(storyPush.keyPath, "transform.translation.y")
            XCTAssertEqual((storyPush.fromValue as? NSNumber)?.doubleValue ?? 0, -Double(NewStoriesRowCell.height), accuracy: 0.01)
            XCTAssertEqual((storyPush.toValue as? NSNumber)?.doubleValue ?? 1, 0, accuracy: 0.01)

            // Updating the count in place updates the label without reloading the row or restarting the growth.
            let reloadCountBeforeUpdate = fixture.table.rowReloadCount
            fixture.controller.newStoriesRowForTest = NewStoriesRowState(count: 3, atBottom: false)
            fixture.controller.newStoriesRowDidChange()
            XCTAssertEqual(fixture.table.rowReloadCount, reloadCountBeforeUpdate)
            XCTAssertEqual(rowCell.accessibilityLabel, NewStoriesAppearance.title(count: 3))
        }
    }

    // When the reader is scrolled down below the top edge, inserting the inline row keeps visible stories anchored
    // without running the top-edge grow animation.
    func test_inlineNewStoriesRowInsertionBelowTopPreservesScrollWithoutGrowAnimation() throws {
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            defaults.set(false, forKey: "reduce_motion")
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 20)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            let scrolledOffset: CGFloat = 240
            fixture.table.setContentOffset(CGPoint(x: 0, y: scrolledOffset), animated: false)
            fixture.table.layoutIfNeeded()

            fixture.controller.newStoriesRowForTest = NewStoriesRowState(count: 2, atBottom: false)
            fixture.controller.newStoriesRowDidChange()

            XCTAssertEqual(fixture.table.contentOffset.y, scrolledOffset + NewStoriesRowCell.height, accuracy: 0.5)
            for cell in fixture.table.visibleCells {
                XCTAssertNil(cell.layer.animation(forKey: "newStoriesRowGrowth"))
            }
        }
    }

    // With Reduce Motion enabled, inserting the inline row must fade opacity only without any mask or spatial slide.
    func test_inlineNewStoriesRowInsertionUsesFadeOnlyUnderReduceMotion() throws {
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            defaults.set(true, forKey: "reduce_motion")
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 6)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            fixture.controller.runRealWillDisplay = true
            ReaderMotion.session(fixture.controller).didAppear()

            fixture.controller.newStoriesRowForTest = NewStoriesRowState(count: 2, atBottom: false)
            fixture.controller.newStoriesRowDidChange()

            let rowCell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 0, section: 0)) as? NewStoriesRowCell)
            XCTAssertNil(rowCell.layer.animation(forKey: "readerEntrance"))
            XCTAssertNil(rowCell.layer.mask, "Reduce Motion must not attach a clip-grow mask")

            let fade = try XCTUnwrap(rowCell.contentView.layer.animation(forKey: "newStoriesRowGrowth") as? CABasicAnimation,
                                     "Reduce Motion must fade NewStoriesRowCell.contentView opacity only")
            XCTAssertEqual(fade.keyPath, "opacity")
            XCTAssertEqual((fade.fromValue as? NSNumber)?.doubleValue ?? -1, 0, accuracy: 0.01)
            XCTAssertEqual((fade.toValue as? NSNumber)?.doubleValue ?? -1, 1, accuracy: 0.01)

            let firstStoryCell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 1, section: 0)) as? FeedDetailTableCell)
            XCTAssertNil(firstStoryCell.layer.animation(forKey: "newStoriesRowGrowth"),
                         "Reduce Motion must not translate existing story cells")
        }
    }

    // Grabbing the list cancels an in-flight row growth immediately, and dismissing the top row without a tap
    // smoothly pulls visible story rows back up by its height.
    func test_inlineNewStoriesRowDraggingCancelsGrowthAndTopRemovalCollapsesUpward() throws {
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            defaults.set(false, forKey: "reduce_motion")
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 6)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            fixture.controller.newStoriesRowForTest = NewStoriesRowState(count: 2, atBottom: false)
            fixture.controller.newStoriesRowDidChange()

            let rowCell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 0, section: 0)) as? NewStoriesRowCell)
            let firstStoryCell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 1, section: 0)) as? FeedDetailTableCell)
            XCTAssertNotNil(rowCell.layer.mask)

            fixture.controller.scrollViewWillBeginDragging(fixture.table)
            XCTAssertNil(rowCell.layer.mask)
            XCTAssertNil(rowCell.contentView.layer.animation(forKey: "newStoriesRowGrowth"))
            XCTAssertNil(firstStoryCell.layer.animation(forKey: "newStoriesRowGrowth"))

            fixture.controller.newStoriesRowForTest = nil
            fixture.controller.newStoriesRowDidChange()

            let collapsedFirstStory = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 0, section: 0)) as? FeedDetailTableCell)
            let pullUp = try XCTUnwrap(collapsedFirstStory.layer.animation(forKey: "newStoriesRowGrowth") as? CABasicAnimation)
            XCTAssertEqual(pullUp.keyPath, "transform.translation.y")
            XCTAssertEqual((pullUp.fromValue as? NSNumber)?.doubleValue ?? 0, Double(NewStoriesRowCell.height), accuracy: 0.01)
            XCTAssertEqual((pullUp.toValue as? NSNumber)?.doubleValue ?? 1, 0, accuracy: 0.01)
        }
    }

    // Verifies the continuous tap handoff from the top inline "N new stories" row into arriving new stories:
    // existing Story 1 starts at y = H_row (never jumping to y = 0), never forces snapshotView(afterScreenUpdates: true),
    // clips new rows with bottom-anchored masks touching the collapsing overlay at every frame, and cleans up on finish.
    func test_tappingInlineNewStoriesRowTransitionsContinuouslyFromRowHeightToNewStories() throws {
        // 1. Verify exact continuous frame geometry across t ∈ [0, total] via NewStoriesTableArrival.frameOffsets.
        let sampleHeights: [CGFloat] = [92, 114, 86]
        let sampleCollapsingHeight = NewStoriesRowCell.height
        let duration = NewStoriesArrivalTiming.duration
        let stagger = NewStoriesArrivalTiming.stagger(count: sampleHeights.count)
        let delays = sampleHeights.indices.map { Double(sampleHeights.count - 1 - $0) * stagger }
        let total = (delays.max() ?? 0) + duration
        let totalSampleNewHeight = sampleHeights.reduce(0, +)

        let startFrame = NewStoriesTableArrival.frameOffsets(
            rowHeights: sampleHeights,
            collapsingHeight: sampleCollapsingHeight,
            delays: delays,
            duration: duration,
            at: 0
        )
        XCTAssertEqual(startFrame.remainingPillHeight, sampleCollapsingHeight, accuracy: 0.01)
        XCTAssertEqual(startFrame.existingRowOffset, sampleCollapsingHeight - totalSampleNewHeight, accuracy: 0.01,
                       "At t = 0, existing Story 1 offset must equal H_row - H_new")
        XCTAssertEqual(totalSampleNewHeight + startFrame.existingRowOffset, sampleCollapsingHeight, accuracy: 0.01,
                       "At t = 0, existing Story 1 must start at exact pre-tap y = H_row, never y = 0")

        var previousStory1Top = totalSampleNewHeight + startFrame.existingRowOffset
        let sampleCount = 40
        for step in 0...sampleCount {
            let time = total * Double(step) / Double(sampleCount)
            let frame = NewStoriesTableArrival.frameOffsets(
                rowHeights: sampleHeights,
                collapsingHeight: sampleCollapsingHeight,
                delays: delays,
                duration: duration,
                at: time
            )
            var revealedHeight: CGFloat = 0
            var finalMaxY: CGFloat = 0
            var previousVisibleBottom = frame.remainingPillHeight
            for (index, height) in sampleHeights.enumerated() {
                finalMaxY += height
                let progress = NewStoriesArrivalTiming.ease((time - delays[index]) / duration)
                let maskHeight = height * CGFloat(progress)
                revealedHeight += maskHeight
                let visibleBottom = finalMaxY + frame.newRowOffsets[index]
                let visibleTop = visibleBottom - maskHeight
                XCTAssertEqual(visibleTop, previousVisibleBottom, accuracy: 0.01,
                               "New row \(index) visible top must touch the collapsing row / row above at t=\(time)")
                XCTAssertGreaterThanOrEqual(visibleTop, -0.01,
                                            "New row \(index) must never bleed above y = 0 behind the header bar")
                previousVisibleBottom = visibleBottom
            }
            let story1RenderedTop = totalSampleNewHeight + frame.existingRowOffset
            XCTAssertEqual(frame.remainingPillHeight + revealedHeight, story1RenderedTop, accuracy: 0.01,
                           "remainingPillHeight + revealedNewHeight must equal existing Story 1 top at t=\(time)")
            XCTAssertEqual(previousVisibleBottom, story1RenderedTop, accuracy: 0.01,
                           "Bottom-most new row must touch existing Story 1 with zero gap or overlap at t=\(time)")
            XCTAssertGreaterThanOrEqual(story1RenderedTop, previousStory1Top - 0.01,
                                        "Existing Story 1 must glide monotonically downward when H_new > H_row")
            previousStory1Top = story1RenderedTop
        }
        let endFrame = NewStoriesTableArrival.frameOffsets(
            rowHeights: sampleHeights,
            collapsingHeight: sampleCollapsingHeight,
            delays: delays,
            duration: duration,
            at: total
        )
        XCTAssertEqual(endFrame.remainingPillHeight, 0, accuracy: 0.01)
        XCTAssertEqual(endFrame.existingRowOffset, 0, accuracy: 0.01)
        for offset in endFrame.newRowOffsets {
            XCTAssertEqual(offset, 0, accuracy: 0.01)
        }

        // 2. Verify end-to-end UITableView tap handoff, collapsing overlay, masks, leaving rows, and cleanup.
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            let previousRealtimeSetting = defaults.object(forKey: RealtimeNewStories.settingKey)
            defaults.set(false, forKey: "reduce_motion")
            defaults.set(true, forKey: RealtimeNewStories.settingKey)
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
                if let previousRealtimeSetting { defaults.set(previousRealtimeSetting, forKey: RealtimeNewStories.settingKey) }
                else { defaults.removeObject(forKey: RealtimeNewStories.settingKey) }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 6)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            // Present the top inline "2 new stories" row and finish its initial entrance.
            fixture.controller.showNewStoriesPill(count: 2, atBottom: false)
            fixture.controller.newStoriesRowGrowth?.finish(cancelled: true)
            fixture.table.layoutIfNeeded()

            let rowFrameBeforeTap = fixture.table.rectForRow(at: IndexPath(row: 0, section: 0))
            let rowHeight = rowFrameBeforeTap.height
            XCTAssertEqual(rowHeight, NewStoriesRowCell.height, accuracy: 0.5)
            XCTAssertTrue(fixture.table.cellForRow(at: IndexPath(row: 0, section: 0)) is NewStoriesRowCell)
            let preTapStory1MinY = fixture.table.rectForRow(at: IndexPath(row: 1, section: 0)).minY
            XCTAssertEqual(preTapStory1MinY, rowHeight, accuracy: 0.5)

            // Tap the inline row and immediately run the synchronous arrival handoff as RealtimeUpdates does.
            fixture.table.afterScreenUpdatesSnapshotCount = 0
            fixture.controller.didTapNewStoriesRow()

            let newStories: [[String: Any]] = (0..<2).map { index in
                [
                    "story_hash": "arriving-\(index)",
                    "story_feed_id": 1,
                    "read_status": 0,
                    "story_title": "Arriving headline \(index)",
                    "story_content": "Arriving preview copy for seamless tap handoff verification.",
                    "short_parsed_date": "1m",
                    "story_authors": "Reporter",
                    "image_urls": [],
                    "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
                    "cluster_stories": []
                ]
            }
            fixture.controller.presentNewStories(atBottom: false, insert: {
                let existing = fixture.controller.storiesCollection.activeFeedStories as? [[String: Any]] ?? []
                fixture.controller.storiesCollection.setStories(newStories + existing)
                return ["arriving-0", "arriving-1"]
            }, reload: {
                if let rows = fixture.controller.perform(NSSelectorFromString("buildVisibleStoryRows"))?.takeUnretainedValue() as? [[String: Any]] {
                    fixture.controller.setValue(rows, forKey: "visibleStoryRows")
                }
                fixture.table.reloadData()
            })

            XCTAssertEqual(fixture.table.afterScreenUpdatesSnapshotCount, 0,
                           "Tapping the inline row must never call snapshotView(afterScreenUpdates: true), which paints a y = 0 flash")

            let newRow0Height = fixture.table.rectForRow(at: IndexPath(row: 0, section: 0)).height
            let newRow1Height = fixture.table.rectForRow(at: IndexPath(row: 1, section: 0)).height
            let totalNewHeight = newRow0Height + newRow1Height
            XCTAssertGreaterThan(totalNewHeight, rowHeight)

            // Existing Story 1 (now at row 2, layout minY = totalNewHeight) must start at y = rowHeight (zero jump to 0).
            let existingStory1Cell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 2, section: 0)) as? FeedDetailTableCell)
            let existingGroup = try XCTUnwrap(existingStory1Cell.layer.animation(forKey: "newStoryArrival") as? CAAnimationGroup)
            let existingSlide = try XCTUnwrap(existingGroup.animations?.compactMap { $0 as? CAKeyframeAnimation }.first { $0.keyPath == "transform.translation.y" })
            let existingOffsets = try XCTUnwrap(existingSlide.values as? [NSNumber]).map { CGFloat($0.doubleValue) }
            let startOffset = try XCTUnwrap(existingOffsets.first)
            XCTAssertEqual(startOffset, rowHeight - totalNewHeight, accuracy: 0.01,
                           "Existing Story 1 must start at H_row - H_new so its rendered top stays at H_row")
            XCTAssertEqual(totalNewHeight + startOffset, rowHeight, accuracy: 0.01,
                           "Existing Story 1 must never jump to y = 0 on tap")
            XCTAssertEqual(try XCTUnwrap(existingOffsets.last), 0, accuracy: 0.01)

            // New story cells must carry bottom-anchored clip masks growing 0 -> row.height.
            for (index, expectedHeight) in [newRow0Height, newRow1Height].enumerated() {
                let cell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: index, section: 0)) as? FeedDetailTableCell)
                let mask = try XCTUnwrap(cell.layer.mask, "New row \(index) must have a bottom-anchored clip mask")
                XCTAssertEqual(mask.anchorPoint.y, 1, accuracy: 0.001)
                XCTAssertEqual(mask.position.y, expectedHeight, accuracy: 0.5)
                let reveal = try XCTUnwrap(mask.animation(forKey: "newStoryArrival") as? CAKeyframeAnimation)
                XCTAssertEqual(reveal.keyPath, "bounds.size.height")
                let heights = try XCTUnwrap(reveal.values as? [NSNumber]).map { CGFloat($0.doubleValue) }
                XCTAssertEqual(try XCTUnwrap(heights.first), 0, accuracy: 0.01)
                XCTAssertEqual(try XCTUnwrap(heights.last), expectedHeight, accuracy: 0.01)
            }

            // Collapsing overlay must sit in table with top-anchored mask (H_row -> 0) and snapshot slide/fade.
            let arrival = try XCTUnwrap(fixture.controller.newStoriesTableArrival)
            let collapsingOverlay = try XCTUnwrap(arrival.collapsingOverlay,
                                                  "Tapping the inline row must add a collapsing row overlay")
            XCTAssertTrue(collapsingOverlay.superview === fixture.table)
            XCTAssertEqual(collapsingOverlay.frame, rowFrameBeforeTap)
            let collapsingMask = try XCTUnwrap(collapsingOverlay.layer.mask)
            XCTAssertEqual(collapsingMask.anchorPoint.y, 0, accuracy: 0.001)
            let collapseAnim = try XCTUnwrap(collapsingMask.animation(forKey: "newStoryArrival") as? CABasicAnimation)
            XCTAssertEqual(collapseAnim.keyPath, "bounds.size.height")
            XCTAssertEqual((collapseAnim.fromValue as? NSNumber)?.doubleValue ?? -1, Double(rowHeight), accuracy: 0.01)
            XCTAssertEqual((collapseAnim.toValue as? NSNumber)?.doubleValue ?? -1, 0, accuracy: 0.01)

            let snapshotView = try XCTUnwrap(collapsingOverlay.subviews.first)
            let snapshotGroup = try XCTUnwrap(snapshotView.layer.animation(forKey: "newStoryArrival") as? CAAnimationGroup)
            let snapshotSlide = try XCTUnwrap(snapshotGroup.animations?.compactMap { $0 as? CABasicAnimation }.first { $0.keyPath == "transform.translation.y" })
            XCTAssertEqual((snapshotSlide.fromValue as? NSNumber)?.doubleValue ?? -1, 0, accuracy: 0.01)
            XCTAssertEqual((snapshotSlide.toValue as? NSNumber)?.doubleValue ?? 1, -Double(rowHeight), accuracy: 0.01)
            let snapshotFade = try XCTUnwrap(snapshotGroup.animations?.compactMap { $0 as? CABasicAnimation }.first { $0.keyPath == "opacity" })
            XCTAssertEqual((snapshotFade.fromValue as? NSNumber)?.doubleValue ?? -1, 1, accuracy: 0.01)
            XCTAssertEqual((snapshotFade.toValue as? NSNumber)?.doubleValue ?? -1, 0, accuracy: 0.01)
            XCTAssertEqual(snapshotFade.duration, duration * 0.75, accuracy: 0.005)

            // Verify finish(cancelled:) cleans up overlay and all new cell masks.
            arrival.finish(cancelled: false)
            XCTAssertNil(collapsingOverlay.superview, "finish(cancelled:) must remove the collapsing overlay")
            XCTAssertNil(arrival.collapsingOverlay)
            for index in 0..<2 {
                let cell = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: index, section: 0)) as? FeedDetailTableCell)
                XCTAssertNil(cell.layer.mask, "finish(cancelled:) must clear clip masks from new story cells")
            }

            // 3. Verify addLeavingRows with preInsertTopHeight: only adds leaving rows when totalNewHeight > preInsertTopHeight,
            //    and positions them at their exact pre-tap bottom pixel position.
            let rows = [
                NewStoriesTableArrival.Row(hash: "arriving-0", location: 0, minY: 0, height: newRow0Height),
                NewStoriesTableArrival.Row(hash: "arriving-1", location: 1, minY: newRow0Height, height: newRow1Height)
            ]
            let pushArrival = NewStoriesTableArrival(
                table: fixture.table,
                rows: rows,
                motion: .push,
                reduceMotion: false,
                target: 0,
                collapsingRow: (snapshot: UIView(frame: rowFrameBeforeTap), frame: rowFrameBeforeTap)
            )
            pushArrival.addLeavingRows(UIView(frame: fixture.table.bounds), oldOffset: 0, preInsertTopHeight: rowHeight)
            let leaving = try XCTUnwrap(pushArrival.leavingRows,
                                        "Leaving rows must be added when totalNewHeight exceeds preInsertTopHeight")
            let netPush = totalNewHeight - rowHeight
            let expectedTop = max(rowHeight, fixture.table.bounds.height - netPush)
            XCTAssertEqual(leaving.frame.minY, expectedTop + netPush, accuracy: 0.01)
            XCTAssertEqual(leaving.frame.height, fixture.table.bounds.height - expectedTop, accuracy: 0.01)
            pushArrival.start { _ in }
            let leavingGroup = try XCTUnwrap(leaving.layer.animation(forKey: "newStoryArrival") as? CAAnimationGroup)
            let leavingSlide = try XCTUnwrap(leavingGroup.animations?.compactMap { $0 as? CAKeyframeAnimation }.first { $0.keyPath == "transform.translation.y" })
            let leavingStartOffset = CGFloat((try XCTUnwrap((leavingSlide.values as? [NSNumber])?.first)).doubleValue)
            XCTAssertEqual(leaving.frame.minY + leavingStartOffset, expectedTop, accuracy: 0.01,
                           "Leaving rows must start at their exact pre-tap pixel position")
            pushArrival.finish(cancelled: true)
            XCTAssertNil(leaving.superview)
            XCTAssertNil(pushArrival.collapsingOverlay)

            let smallRow = [NewStoriesTableArrival.Row(hash: "arriving-0", location: 0, minY: 0, height: rowHeight - 8)]
            let noLeavingArrival = NewStoriesTableArrival(
                table: fixture.table,
                rows: smallRow,
                motion: .push,
                reduceMotion: false,
                target: 0,
                collapsingRow: (snapshot: UIView(frame: rowFrameBeforeTap), frame: rowFrameBeforeTap)
            )
            noLeavingArrival.addLeavingRows(UIView(frame: fixture.table.bounds), oldOffset: 0, preInsertTopHeight: rowHeight)
            XCTAssertNil(noLeavingArrival.leavingRows,
                         "No rows leave the bottom when totalNewHeight <= preInsertTopHeight")
        }
    }

    // If tapping the top inline row inserts nothing (insert() returns nil), the captured handoff must smoothly collapse
    // via NewStoriesRowGrowth instead of snapping away.
    func test_tappingInlineNewStoriesRowCollapsesSmoothlyWhenInsertReturnsNil() throws {
        try withGeometryPreferences {
            let defaults = UserDefaults.standard
            let previousReduceMotion = defaults.object(forKey: "reduce_motion")
            let previousRealtimeSetting = defaults.object(forKey: RealtimeNewStories.settingKey)
            defaults.set(false, forKey: "reduce_motion")
            defaults.set(true, forKey: RealtimeNewStories.settingKey)
            defer {
                if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
                else { defaults.removeObject(forKey: "reduce_motion") }
                if let previousRealtimeSetting { defaults.set(previousRealtimeSetting, forKey: RealtimeNewStories.settingKey) }
                else { defaults.removeObject(forKey: RealtimeNewStories.settingKey) }
            }

            let fixture = try makeGeometryFixture(children: [], textSize: .short, count: 6)
            let window = UIWindow(frame: fixture.table.frame)
            window.addSubview(fixture.controller.view)
            window.makeKeyAndVisible()
            defer {
                fixture.controller.cancelNewStoriesArrival()
                fixture.controller.view.removeFromSuperview()
                window.isHidden = true
            }

            fixture.controller.showNewStoriesPill(count: 2, atBottom: false)
            fixture.controller.newStoriesRowGrowth?.finish(cancelled: true)
            fixture.table.layoutIfNeeded()

            fixture.controller.didTapNewStoriesRow()
            fixture.controller.presentNewStories(atBottom: false, insert: { nil }, reload: {})

            XCTAssertNotNil(fixture.controller.newStoriesRowGrowth,
                            "When insert() returns nil after a top inline row tap, the row must smoothly collapse")
            let firstStory = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: 0, section: 0)) as? FeedDetailTableCell)
            let pullUp = try XCTUnwrap(firstStory.layer.animation(forKey: "newStoriesRowGrowth") as? CABasicAnimation)
            XCTAssertEqual(pullUp.keyPath, "transform.translation.y")
            XCTAssertEqual((pullUp.fromValue as? NSNumber)?.doubleValue ?? 0, Double(NewStoriesRowCell.height), accuracy: 0.01)
            XCTAssertEqual((pullUp.toValue as? NSNumber)?.doubleValue ?? 1, 0, accuracy: 0.01)
        }
    }

    // In SwiftUI Grid/Magazine layouts, tapping the top inline row defers clearing storyCache.newStoriesRow until
    // presentNewStoriesInCards runs its arrival transaction so collapse and card expansion animate simultaneously.
    func test_tappingTopInlineRowInCardsDefersRowRemovalIntoArrivalTransaction() {
        let defaults = UserDefaults.standard
        let previousReduceMotion = defaults.object(forKey: "reduce_motion")
        let previousRealtimeSetting = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.set(false, forKey: "reduce_motion")
        defaults.set(true, forKey: RealtimeNewStories.settingKey)
        defer {
            if let previousReduceMotion { defaults.set(previousReduceMotion, forKey: "reduce_motion") }
            else { defaults.removeObject(forKey: "reduce_motion") }
            if let previousRealtimeSetting { defaults.set(previousRealtimeSetting, forKey: RealtimeNewStories.settingKey) }
            else { defaults.removeObject(forKey: RealtimeNewStories.settingKey) }
        }

        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        let cache = StoryListReloadCache()
        controller.storyCache = cache
        controller.view = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: 780))

        controller.showNewStoriesPill(count: 3, atBottom: false)
        XCTAssertEqual(cache.newStoriesRow?.count, 3)

        controller.didTapNewStoriesRow()
        XCTAssertNotNil(cache.newStoriesRow,
                        "Tapping the top inline row in Grid/Magazine must not snap storyCache.newStoriesRow to nil before the arrival transaction")

        var rowWasClearedInsideReload = false
        controller.presentNewStories(atBottom: false, insert: { ["card-new-0"] }, reload: {
            rowWasClearedInsideReload = (cache.newStoriesRow == nil)
        })
        XCTAssertTrue(rowWasClearedInsideReload,
                      "presentNewStoriesInCards must clear storyCache.newStoriesRow inside the same transaction as reload()")
        XCTAssertNil(cache.newStoriesRow)
    }

    func test_scrollingPreservesClusterMarkReadPreference() throws {
        try withGeometryPreferences {
            for clusterMarkRead in [true, false] {
                let fixture = try makeGeometryFixture(children: [2], textSize: .short, clusterMarkRead: clusterMarkRead)
                let parent = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 0))
                fixture.scroll(top: fixture.table.rectForRow(at: parent).midY + 0.5)
                XCTAssertEqual(fixture.controller.marked, ["geometry-0"])
                for row in 1...2 {
                    let child = try XCTUnwrap(fixture.table.cellForRow(at: IndexPath(row: parent.row + row, section: 0)) as? FeedDetailTableCell)
                    XCTAssertEqual(child.isRead, clusterMarkRead)
                }
                let next = try XCTUnwrap(fixture.controller.indexPath(forStoryLocation: 1))
                let nextCell = try XCTUnwrap(fixture.table.cellForRow(at: next) as? FeedDetailTableCell)
                XCTAssertFalse(nextCell.isRead)
                XCTAssertEqual(fixture.table.rowReloadCount, 0)
            }
        }
    }

    func test_fastJumpIntoLoadingOrFinishedFooterMarksAllCrossedParents() throws {
        try withGeometryPreferences {
            for finished in [false, true] {
                let fixture = try makeGeometryFixture(children: [5, 0, 3], textSize: .medium, inset: 47, count: 3)
                fixture.controller.pageFinished = finished
                fixture.table.reloadData()
                fixture.table.layoutIfNeeded()
                let footer = IndexPath(row: fixture.table.numberOfRows(inSection: 0) - 1, section: 0)
                let rect = fixture.table.rectForRow(at: footer)
                XCTAssertGreaterThan(rect.height, 0)
                fixture.scroll(top: rect.midY)
                XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1", "geometry-2"])
                XCTAssertEqual(fixture.controller.value(forKey: "scrollingMarkReadRow") as? Int, 3)
                fixture.scroll(top: rect.maxY + 10)
                fixture.scroll(top: rect.midY)
                XCTAssertEqual(fixture.controller.marked, ["geometry-0", "geometry-1", "geometry-2"])
            }
        }
    }

}

@MainActor private final class StoryListReloadController: FeedDetailViewController {
    var legacyTableForTest = true
    var dashboardForTest = false
    var tableReloadCount = 0

    override var isLegacyTable: Bool { legacyTableForTest }
    override var isDashboard: Bool { dashboardForTest }
    override var isDailyBriefingView: Bool { false }

    override func reloadTable() {
        tableReloadCount += 1
    }
}

@MainActor private final class StoryListReloadCache: StoryCache {
    var reloadCount = 0
    var dashboardRedrawCount = 0

    override func reload() {
        reloadCount += 1
    }

    override func redrawDashboard() {
        dashboardRedrawCount += 1
    }
}

// StoryListReloadTests.swift keeps real row geometry and rendering; explicit calls control the scroll event timing.
@MainActor private final class StoryListGeometryController: FeedDetailViewController {
    var marked = [String]()
    var newStoriesRowForTest: NewStoriesRowState?
    var runRealWillDisplay = false
    override var newStoriesRowCount: Int { newStoriesRowForTest?.count ?? super.newStoriesRowCount }
    override var newStoriesRowAtBottom: Bool { newStoriesRowForTest?.atBottom ?? super.newStoriesRowAtBottom }
    override var isLegacyTable: Bool { true }
    override var isMarkReadOnScroll: Bool { true }
    override func viewDidLoad() {}
    override func scrollViewDidScroll(_ scrollView: UIScrollView!) {}
    override func tableView(_ tableView: UITableView, willDisplay cell: UITableViewCell, forRowAt indexPath: IndexPath) {
        if runRealWillDisplay {
            super.tableView(tableView, willDisplay: cell, forRowAt: indexPath)
        }
    }

    override func markStoryReadIfNeeded(_ story: [AnyHashable: Any]!, isScrolling: Bool) -> Bool {
        guard storiesCollection.isStoryUnread(story) else { return false }
        marked.append(story["story_hash"] as! String)
        // A nil feed preserves the real parent/child model mutation without database, sync or feed UI side effects.
        storiesCollection.markStoryRead(story, feed: nil)
        return true
    }
}

@MainActor private struct StoryListGeometryFixture {
    let controller: StoryListGeometryController
    let table: StoryListGeometryTable

    func scroll(top: CGFloat) {
        table.setContentOffset(CGPoint(x: 0, y: top - table.adjustedContentInset.top), animated: false)
        table.layoutIfNeeded()
        controller.checkScroll()
    }
}

@MainActor private final class StoryListGeometryTable: UITableView {
    var reloadCount = 0
    var rowReloadCount = 0
    var afterScreenUpdatesSnapshotCount = 0
    override func reloadData() {
        reloadCount += 1
        super.reloadData()
    }
    override func reloadRows(at indexPaths: [IndexPath], with animation: UITableView.RowAnimation) {
        rowReloadCount += 1
        super.reloadRows(at: indexPaths, with: animation)
    }
    override func snapshotView(afterScreenUpdates afterUpdates: Bool) -> UIView? {
        if afterUpdates { afterScreenUpdatesSnapshotCount += 1 }
        return super.snapshotView(afterScreenUpdates: afterUpdates)
    }
}

@MainActor final class Test_TrainerContext: XCTestCase {
    func test_selected_passage_survives_trainer_reload_but_not_the_next_open() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, _, _ in
            trainer.beginStoryTraining(hiddenText: "  A \"quoted\"\nfooter ")
            try withMountedTrainerView(trainer) {
                XCTAssertEqual(trainer.storyCache.hiddenTextPattern, "A \"quoted\" footer")
                XCTAssertFalse(trainer.storyCache.hiddenTextIsRegex)
                trainer.storyCache.hiddenTextPattern = "A * footer"
                trainer.reload()
                XCTAssertEqual(trainer.storyCache.hiddenTextPattern, "A * footer")
            }
            trainer.beginStoryTraining(hiddenText: nil)
            XCTAssertTrue(trainer.storyCache.hiddenTextPattern.isEmpty)
            XCTAssertFalse(trainer.storyCache.startsWithHiddenText)
        }
    }

    func test_mountedStoryTrainerPreservesRetainedArticleAfterSwiftUIAppears() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, collection in
            trainer.isStoryTrainer = true
            trainer.reload()
            XCTAssertEqual(trainer.storyCache.selected?.hash, "930001:article-a")

            try withMountedTrainerView(trainer) {
                XCTAssertEqual(trainer.storyCache.selected?.hash, "930001:article-a")
                XCTAssertEqual(trainer.trainerView.feed?.id, "930001")
                XCTAssertEqual(trainer.trainerView.titleWords, ["Retained", "Article", "Alpha"])
                XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Alpha"])
                XCTAssertEqual(trainer.trainerView.authors.first?.score, .like)
                XCTAssertEqual(trainer.trainerView.titles.first?.score, .dislike)
                XCTAssertEqual(listCache.currentFeed?.id, "930002")
                XCTAssertNil(listCache.selected)
                XCTAssertEqual(listCache.all.map(\.hash), ["930002:article-b"])
                XCTAssertEqual((collection.activeClassifiers["930002"] as? NSDictionary)?["authors"] as? [String: Int],
                               ["Author Beta": 0])

                // StoryListReloadTests.swift verifies the view's explicit refresh path after its appearance callback, without submitting training.
                collection.activeClassifiers["930001"] = ["authors": ["Author Alpha": -1], "titles": ["Retained": 1]]
                trainer.trainerView.reload()
                XCTAssertEqual(trainer.storyCache.selected?.hash, "930001:article-a")
                XCTAssertEqual(trainer.trainerView.feed?.id, "930001")
                XCTAssertEqual(trainer.trainerView.authors.first?.score, .dislike)
                XCTAssertEqual(trainer.trainerView.titles.first?.score, .like)
                XCTAssertEqual(listCache.currentFeed?.id, "930002")
                XCTAssertNil(listCache.selected)
                XCTAssertEqual((collection.activeClassifiers["930002"] as? NSDictionary)?["authors"] as? [String: Int],
                               ["Author Beta": 0])
            }
        }
    }

    func test_mountedFeedTrainerUsesBrowsedFeedAfterSwiftUIAppears() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, _ in
            trainer.isStoryTrainer = false
            trainer.reload()

            try withMountedTrainerView(trainer) {
                XCTAssertEqual(trainer.trainerView.feed?.id, "930002")
                XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Beta"])
                XCTAssertTrue(trainer.trainerView.titleWords.isEmpty)
                XCTAssertTrue(trainer.storyCache === listCache)
                XCTAssertNil(listCache.selected)
                trainer.trainerView.reload()
                XCTAssertEqual(trainer.trainerView.feed?.id, "930002")
                XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Beta"])
                XCTAssertTrue(trainer.trainerView.titleWords.isEmpty)
                XCTAssertNil(listCache.selected)
            }
        }
    }

    private func withMountedTrainerView(_ trainer: TrainerViewController, assertions: () -> Void) throws {
        let appWindow = try XCTUnwrap(NewsBlurAppDelegate.shared.window)
        let scene = try XCTUnwrap(appWindow.windowScene)
        let previousKeyWindow = scene.windows.first(where: \.isKeyWindow)
        let appeared = expectation(description: "The actual TrainerView must complete its SwiftUI onAppear callback")
        var hasAppeared = false
        let controller = UIHostingController(rootView: trainer.trainerView.onAppear {
            guard !hasAppeared else { return }
            hasAppeared = true
            DispatchQueue.main.async { appeared.fulfill() }
        })
        let window = UIWindow(windowScene: scene)
        window.frame = appWindow.bounds
        window.rootViewController = controller
        defer {
            // StoryListReloadTests.swift removes the mounted SwiftUI tree before restoring the account fixture.
            window.isHidden = true
            window.rootViewController = nil
            controller.view.removeFromSuperview()
            previousKeyWindow?.makeKey()
        }
        window.makeKeyAndVisible()
        window.layoutIfNeeded()
        controller.view.layoutIfNeeded()
        guard XCTWaiter.wait(for: [appeared], timeout: 5) == .completed else {
            XCTFail("TrainerView did not appear in its window")
            return
        }
        XCTAssertTrue(controller.view.window === window)
        assertions()
    }

    func test_storyTrainerRetainsArticleAAfterBrowsingFeedB() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, collection in
            trainer.isStoryTrainer = true
            trainer.isFeedLoaded = true

            for _ in 0..<2 {
                trainer.reload()

                XCTAssertEqual(trainer.storyCache.selected?.hash, "930001:article-a")
                XCTAssertEqual(trainer.storyCache.selected?.author, "Author Alpha")
                XCTAssertEqual(trainer.trainerView.titleWords, ["Retained", "Article", "Alpha"])
                XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Alpha"],
                               "The retained article must still offer its author when the browsed feed owns the current classifier response")
                XCTAssertEqual(trainer.trainerView.authors.first?.score, .like,
                               "Browsing another feed must not erase the retained article's existing classifier score")
                XCTAssertEqual(trainer.trainerView.titles.map(\.name), ["Retained"])
                XCTAssertEqual(trainer.trainerView.titles.first?.score, .dislike)
                XCTAssertEqual(trainer.trainerView.feed?.id, "930001",
                               "TrainerView passes this feed identifier to every new classifier action")
                XCTAssertEqual(trainer.storyCache.currentFeed?.id, "930001")
                XCTAssertFalse(trainer.storyCache === listCache,
                               "Training the retained article must not replace the browsed story-list context")
                XCTAssertEqual(listCache.currentFeed?.id, "930002")
                XCTAssertNil(listCache.selected)
                XCTAssertEqual(listCache.all.map(\.hash), ["930002:article-b"])
                XCTAssertEqual(collection.activeFeed?["id"] as? Int, 930002)
                XCTAssertEqual((collection.activeClassifiers["930002"] as? NSDictionary)?["authors"] as? [String: Int],
                               ["Author Beta": 0], "Restoring A's scores must not replace B's classifiers")
                XCTAssertEqual((collection.activePopularAuthors.first as? [Any])?.first as? String, "Author Beta")
            }
        }
    }

    func test_retainedStoryTrainerReloadUsesUpdatedScoresAndLeavesBrowsedFeedUntouched() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, collection in
            trainer.isStoryTrainer = true
            trainer.reload()

            // StoryListReloadTests.swift mirrors the local classifier update without submitting a rule to the account.
            collection.activeClassifiers["930001"] = ["authors": ["Author Alpha": -1], "titles": ["Retained": 1]]
            trainer.reload()

            XCTAssertEqual(trainer.trainerView.authors.first?.score, .dislike)
            XCTAssertEqual(trainer.trainerView.titles.first?.score, .like)
            XCTAssertEqual(trainer.trainerView.feed?.id, "930001")
            XCTAssertEqual(listCache.currentFeed?.id, "930002")
            XCTAssertEqual((collection.activeClassifiers["930002"] as? NSDictionary)?["authors"] as? [String: Int],
                           ["Author Beta": 0])
        }
    }

    func test_retainedStoryTrainerDoesNotReuseScoresAfterAccountReset() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, _, collection in
            trainer.isStoryTrainer = true
            trainer.reload()
            XCTAssertEqual(trainer.trainerView.authors.first?.score, .like)

            trainer.resetForAccountChange()
            XCTAssertNil(trainer.storyCache.selected)
            collection.activeClassifiers.removeObject(forKey: "930001")
            trainer.reload()

            XCTAssertNil(collection.activeClassifiers["930001"],
                         "A new session must not inherit classifier scores captured before authentication")
            XCTAssertTrue(trainer.trainerView.authors.isEmpty)
        }
    }

    func test_storyTrainerFollowsNewArticleSelectionAfterBrowsingFeedB() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, collection in
            let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
            app.activeStory = try XCTUnwrap(collection.activeFeedStories.first as? AnyDictionary)
            listCache.reload()
            trainer.isStoryTrainer = true
            trainer.reload()

            XCTAssertEqual(trainer.storyCache.selected?.hash, "930002:article-b")
            XCTAssertEqual(trainer.trainerView.feed?.id, "930002")
            XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Beta"])
            XCTAssertEqual(trainer.trainerView.authors.first?.score, Feed.Score.none)
            XCTAssertNil(collection.activeClassifiers["930001"])
            XCTAssertEqual(listCache.selected?.hash, "930002:article-b")
        }
    }

    func test_feedTrainerUsesBrowsedFeedBWhileArticleAIsRetained() throws {
        try withRetainedArticleAndBrowsedFeed { trainer, listCache, _ in
            trainer.isStoryTrainer = false
            trainer.isFeedLoaded = true
            trainer.reload()

            XCTAssertEqual(trainer.trainerView.feed?.id, "930002")
            XCTAssertEqual(trainer.trainerView.authors.map(\.name), ["Author Beta"])
            XCTAssertTrue(trainer.trainerView.titleWords.isEmpty)
            XCTAssertNil(trainer.storyCache.selected)
            XCTAssertEqual(listCache.currentFeed?.id, "930002")
            XCTAssertEqual(NewsBlurAppDelegate.shared.activeStory?["story_hash"] as? String, "930001:article-a")
        }
    }

    func test_inlineArticleTrainingRestoresRetainedScoresWithoutOpeningTrainer() throws {
        for kind in ["author", "tag"] {
            let appDelegate = RetainedInlineClassifierAppDelegate()
            let collection = StoriesCollection()
            collection.appDelegate = appDelegate
            appDelegate.storiesCollection = collection
            appDelegate.activeUsername = "retained-inline-classifier-test"
            appDelegate.activeStory = ["story_hash": "1:retained", "story_feed_id": 1]
            collection.activeFeed = ["id": 1]
            collection.activeClassifiers = ["1": ["authors": ["Jane": 1], "tags": ["swift": 1], "titles": ["Retained": -1]]]
            let trainer = InlineClassifierTrainer()
            trainer.appDelegate = appDelegate
            appDelegate.trainerViewController = trainer
            defer {
                appDelegate.trainerViewController = nil
                trainer.appDelegate = nil
                collection.appDelegate = nil
            }
            trainer.captureRetainedStoryContext()

            // StoryListReloadTests.swift mirrors browsing source B while the fullscreen reader keeps article A mounted.
            collection.activeFeed = ["id": 2]
            let browsedClassifiers: [String: Any] = ["authors": ["Other": -1], "tags": ["other": 0]]
            collection.activeClassifiers = ["2": browsedClassifiers]
            XCTAssertFalse(trainer.isViewLoaded)
            XCTAssertFalse(trainer.isStoryTrainer)
            XCTAssertEqual(trainer.reloadCount, 0, "The inline action must work before any trainer dialog reload")
            let page = StoryDetailViewController()
            page.appDelegate = appDelegate
            page.activeStory = NSMutableDictionary(dictionary: appDelegate.activeStory)
            let webView = WKWebView()
            let value = kind == "author" ? "Jane" : "swift"
            let key = kind == "author" ? "authors" : "tags"
            let url = try XCTUnwrap(URL(string: "http://ios.newsblur.com/classify-\(kind)/\(value)"))
            let action = InlineClassifierNavigationAction(url: url)
            for expectedScore in [-1, 0] {
                let browsedFeedID = expectedScore < 0 ? 2 : 3
                if expectedScore == 0 {
                    // StoryListReloadTests.swift replaces the source response again between inline taps, while A stays mounted.
                    collection.activeFeed = ["id": browsedFeedID]
                    collection.activeClassifiers = ["\(browsedFeedID)": browsedClassifiers]
                }
                // StoryListReloadTests.swift exercises the exact author/tag link handler without presenting the trainer.
                page.webView(webView, decidePolicyFor: unsafeBitCast(action, to: WKNavigationAction.self)) { policy in
                    XCTAssertEqual(policy, .cancel)
                }
                XCTAssertEqual(classifierScore(appDelegate, feedId: "1", key: key, value: value), expectedScore)
                let parameter = expectedScore < 0 ? "dislike_\(kind)" : "remove_like_\(kind)"
                XCTAssertEqual(appDelegate.savedClassifierParameters?[parameter] as? String, value)
                XCTAssertEqual(appDelegate.savedClassifierParameters?["feed_id"] as? String, "1")
                XCTAssertEqual(classifierScore(appDelegate, feedId: "1", key: "titles", value: "Retained"), -1)
                XCTAssertEqual(collection.activeClassifiers["\(browsedFeedID)"] as? NSDictionary, browsedClassifiers as NSDictionary)
                XCTAssertEqual(collection.activeFeed?["id"] as? Int, browsedFeedID)
                XCTAssertFalse(trainer.isViewLoaded)
            }
        }
    }

    private func classifierScore(_ appDelegate: NewsBlurAppDelegate, feedId: String, key: String, value: String) -> Int? {
        let feedClassifiers = appDelegate.storiesCollection.activeClassifiers[feedId] as? [String: Any]
        let classifiers = feedClassifiers?[key] as? [String: Any]
        return classifiers?[value] as? Int
    }

    private func withRetainedArticleAndBrowsedFeed(
        _ body: (TrainerViewController, StoryCache, StoriesCollection) throws -> Void
    ) throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let storiesController = try XCTUnwrap(app.feedDetailViewController)
        let originalCollection = app.storiesCollection
        let originalStory = app.activeStory
        let originalFeeds = app.dictFeeds
        let originalActiveFeeds = app.dictActiveFeeds
        let originalCache = storiesController.storyCache
        let originalCachedFeeds = StoryCache.feeds
        let originalCachedFolder = StoryCache.folder
        let collection = StoriesCollection()
        collection.appDelegate = app
        let listCache = StoryCache()
        let trainer = TrainerViewController()
        trainer.appDelegate = app
        defer {
            // StoryListReloadTests.swift breaks the hosting view's interaction cycle before restoring the live account's untouched model objects.
            trainer.hostingController.rootView = TrainerView(interaction: DetachedTrainerContextInteraction(), cache: listCache)
            trainer.hostingController.view.removeFromSuperview()
            trainer.appDelegate = nil
            app.storiesCollection = originalCollection
            app.activeStory = originalStory
            app.dictFeeds = originalFeeds
            app.dictActiveFeeds = originalActiveFeeds
            storiesController.storyCache = originalCache
            StoryCache.feeds = originalCachedFeeds
            StoryCache.folder = originalCachedFolder
            collection.appDelegate = nil
        }

        let feedA: [AnyHashable: Any] = ["id": 930001, "feed_title": "Feed Alpha"]
        let feedB: [AnyHashable: Any] = ["id": 930002, "feed_title": "Feed Beta"]
        let storyA = makeStory(feedID: 930001, suffix: "a", title: "Retained Article Alpha", author: "Author Alpha")
        let storyB = makeStory(feedID: 930002, suffix: "b", title: "Browsed Article Beta", author: "Author Beta")
        app.dictFeeds = ["930001": feedA, "930002": feedB]
        app.dictActiveFeeds = app.dictFeeds
        app.storiesCollection = collection
        storiesController.storyCache = listCache
        collection.activeFeed = feedA
        collection.activeFeedStories = [storyA]
        collection.activeFeedStoryLocations = [0]
        collection.activeFeedStoryLocationIds = ["930001:article-a"]
        collection.storyCount = 1
        collection.storyLocationsCount = 1
        collection.activeClassifiers = ["930001": ["authors": ["Author Alpha": 1], "titles": ["Retained": -1]]]
        collection.activePopularAuthors = [["Author Alpha", 1]]
        collection.activePopularTags = []
        app.activeStory = storyA
        listCache.reload()
        XCTAssertEqual(listCache.selected?.hash, "930001:article-a", "Begin with article A selected in feed A")
        trainer.captureRetainedStoryContext()

        // StoryListReloadTests.swift mirrors the completed feed-B response while fullscreen browsing retains the mounted article-A action context.
        collection.activeFeed = feedB
        collection.activeFeedStories = [storyB]
        collection.activeFeedStoryLocationIds = ["930002:article-b"]
        collection.activeClassifiers = ["930002": ["authors": ["Author Beta": 0]]]
        collection.activePopularAuthors = [["Author Beta", 1]]
        listCache.reload()
        XCTAssertEqual(app.activeStory?["story_hash"] as? String, "930001:article-a")
        XCTAssertEqual(listCache.currentFeed?.id, "930002")
        XCTAssertNil(listCache.selected, "A is retained by the reader and is not a story-list selection in B")
        try body(trainer, listCache, collection)
    }

    private func makeStory(feedID: Int, suffix: String, title: String, author: String) -> [AnyHashable: Any] {
        ["story_hash": "\(feedID):article-\(suffix)", "story_feed_id": feedID,
         "story_title": title, "story_authors": author, "story_content": "<p>Readable fixture article.</p>",
         "story_timestamp": 1_800_000_000, "read_status": 1,
         "story_permalink": "https://example.invalid/\(suffix)", "story_tags": [],
         "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0]]
    }
}

@MainActor private final class InlineClassifierTrainer: TrainerViewController {
    var reloadCount = 0
    override func reload() { reloadCount += 1 }
}

private final class InlineClassifierNavigationAction: NSObject {
    @objc let request: URLRequest
    init(url: URL) { request = URLRequest(url: url) }
}

private final class RetainedInlineClassifierAppDelegate: NewsBlurAppDelegate {
    var savedClassifierParameters: [String: Any]?

    override func post(_ urlString: String!, parameters: Any!, success: ((URLSessionDataTask, Any?) -> Void)!, failure: ((URLSessionDataTask?, Error) -> Void)!) {
        savedClassifierParameters = parameters as? [String: Any]
    }

    override func recalculateIntelligenceScores(_ feedId: Any!) {
    }
}

@MainActor private final class DetachedTrainerContextInteraction: TrainerInteraction {
    var isStoryTrainer = false
    let aiPrompts = TrainerAIPromptModel(userProfile: { nil })
    func reloadTrainerContext() {}
}

// MARK: - iPad List View inline story height & switching stability

/// StoryListReloadTests.swift reproduces iPad List view inline story bugs:
/// wrong/stuck 1000pt heights, 0.4s reload jumps, viewDidDisappear clearing,
/// scroll-enabled inner webViews, and leftover nav-bar insets.
@MainActor final class Test_InlineListStoryLayout: XCTestCase {
    func test_inlineListRevealDoesNotTriggerDelayedFeedDetailReload() async {
        let fixture = makeInlineListFixture()
        defer { fixture.tearDown() }

        fixture.page.perform(NSSelectorFromString("revealCurrentStory"))
        try? await Task.sleep(nanoseconds: 550_000_000)

        XCTAssertEqual(fixture.feedDetail.reloadCallCount, 0,
                       "Revealing an inline story must update its height directly without reloading the entire feed list 0.4s later")
    }

    func test_inlineListStoryViewDidDisappearPreservesActiveStory() {
        let fixture = makeInlineListFixture()
        defer { fixture.tearDown() }

        let swiftUIHost = UIViewController()
        swiftUIHost.addChild(fixture.pages)
        swiftUIHost.view.addSubview(fixture.pages.view)
        fixture.pages.didMove(toParent: swiftUIHost)
        defer {
            fixture.pages.willMove(toParent: nil)
            fixture.pages.view.removeFromSuperview()
            fixture.pages.removeFromParent()
        }

        fixture.page.viewDidDisappear(false)

        XCTAssertTrue(fixture.page.hasStory, "Scrolling a tall inline story must not clear its active document")
        XCTAssertEqual(fixture.page.activeStoryId, "501:inline-a")
    }

    func test_inlineListResetPagesKeepsArticleWebViewScrollDisabled() {
        let fixture = makeInlineListFixture()
        defer { fixture.tearDown() }

        fixture.pages.resetPages()

        XCTAssertFalse(fixture.pages.currentPage.webView.scrollView.isScrollEnabled,
                       "resetPages must keep inner WKWebView scrolling disabled when stories render inline in List/Magazine/Grid")
    }

    func test_inlineListUpdateContentInsetClearsTopAndBottomInsets() {
        let fixture = makeInlineListFixture()
        defer { fixture.tearDown() }

        fixture.page.webView.scrollView.contentInset = UIEdgeInsets(top: 96, left: 0, bottom: 44, right: 0)
        fixture.page.updateContentInset(forNavigationBarAlpha: 1.0)

        XCTAssertEqual(fixture.page.webView.scrollView.contentInset.top, 0, accuracy: 0.5,
                       "Inline stories live inside FeedDetailGridView's ScrollView and must not reserve an inner top nav-bar inset")
        XCTAssertEqual(fixture.page.webView.scrollView.contentInset.bottom, 0, accuracy: 0.5,
                       "Inline stories must not carry stale inner bottom content insets")
    }

    func test_inlineListStoryViewSizesToShortAndTallRealHTMLWithoutStickingAt1000OrReloadingSameStory() async throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let scene = try XCTUnwrap(app.window?.windowScene)
        let previousKeyWindow = scene.windows.first(where: \.isKeyWindow)
        let pagedKey = DuoPagedReaderPreferences.singlePagePagedEnabledKey
        let previousPaged = UserDefaults.standard.object(forKey: pagedKey)
        UserDefaults.standard.set(false, forKey: pagedKey)
        defer { UserDefaults.standard.set(previousPaged, forKey: pagedKey) }
        let originalDetail = app.detailViewController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory
        let originalFeeds = app.dictFeeds
        let originalActiveFeeds = app.dictActiveFeeds

        let detail = InlineListTestDetailViewController()
        let pages = InlineListTestPagesViewController()
        let currentPage = InlineListTestStoryPage()
        let web = WKWebView(frame: CGRect(x: 0, y: 0, width: 768, height: 1000))
        currentPage.view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1000))
        currentPage.webView = web
        currentPage.view.addSubview(web)
        web.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        pages.view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1000))
        pages.scrollView = UIScrollView(frame: pages.view.bounds)
        pages.scrollView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        pages.view.addSubview(pages.scrollView)
        pages.addChild(currentPage)
        pages.scrollView.addSubview(currentPage.view)
        currentPage.didMove(toParent: pages)
        pages.currentPage = currentPage
        currentPage.appDelegate = app
        pages.appDelegate = app
        detail.appDelegate = app
        detail.storyPagesViewController = pages

        let storyTallDict: [AnyHashable: Any] = [
            "story_hash": "501:tall",
            "story_feed_id": 501,
            "story_title": "Tall Inline Story",
            "story_authors": "Reporter",
            "story_content": "<p>Tall</p>",
            "story_timestamp": 1_800_000_000,
            "read_status": 0,
            "story_permalink": "https://example.invalid/tall",
            "story_tags": [],
            "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
        ]
        let storyShortDict: [AnyHashable: Any] = [
            "story_hash": "501:short",
            "story_feed_id": 501,
            "story_title": "Short Inline Story",
            "story_authors": "Reporter",
            "story_content": "<p>Short</p>",
            "story_timestamp": 1_800_000_001,
            "read_status": 0,
            "story_permalink": "https://example.invalid/short",
            "story_tags": [],
            "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
        ]

        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.setStories([storyTallDict, storyShortDict])
        app.dictFeeds = ["501": ["id": 501, "feed_title": "Inline Feed", "active": 1]]
        app.dictActiveFeeds = app.dictFeeds
        app.storiesCollection = collection
        app.detailViewController = detail
        app.activeStory = storyTallDict

        let cache = StoryCache(appDelegate: app)
        let interaction = InlineListNoopInteraction()
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 768, height: 1024)
        let tallStory = Story(index: 0, dictionary: storyTallDict, storiesCollection: collection, appDelegate: app)
        let shortStory = Story(index: 1, dictionary: storyShortDict, storiesCollection: collection, appDelegate: app)
        let host = UIHostingController(rootView: ScrollView {
            StoryView(cache: cache, story: tallStory, interaction: interaction)
                .frame(width: 768)
        })
        window.rootViewController = host
        window.makeKeyAndVisible()

        defer {
            window.isHidden = true
            window.rootViewController = nil
            previousKeyWindow?.makeKey()
            currentPage.willMove(toParent: nil)
            currentPage.view.removeFromSuperview()
            currentPage.removeFromParent()
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            web.stopLoading()
            app.detailViewController = originalDetail
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
            app.dictFeeds = originalFeeds
            app.dictActiveFeeds = originalActiveFeeds
            collection.appDelegate = nil
        }

        // StoryListReloadTests.swift waits for both WebKit's measurement and the animated frame.
        // The initial placeholder also falls within the short article's asserted range.
        func waitForArticleLayout(bodyHeight: CGFloat) async {
            let expectedHeight = bodyHeight + 64 + InlineStoryLayout.bottomClearance
            NotificationCenter.default.post(name: InlineStoryLayout.heightDidChangeNotification, object: currentPage)
            host.view.setNeedsLayout()
            let settled = await waitUntil(timeout: SimulatorTestTiming.realWorkTimeout) {
                host.view.layoutIfNeeded()
                let measured = pages.preferredContentSize.height
                return abs(measured - expectedHeight) < 0.5 && abs(pages.view.bounds.height - measured) < 0.5
            }
            XCTAssertTrue(settled, "Expected height \(expectedHeight), measured \(pages.preferredContentSize.height), rendered \(pages.view.bounds.height)")
        }

        // Load tall 2200px article with a trailing <script> + text node (real NewsBlur DOM shape).
        let tallHTML = """
        <!DOCTYPE html><html><body id="story_pane" style="margin:0;padding:0 0 64px 0;">
        <div id="NB-premium-check"><div style="height:2200px;">Tall body</div></div>
        <script>window.__nbLoaded = true;</script>
        </body></html>
        """
        currentPage.activeStory = NSMutableDictionary(dictionary: storyTallDict)
        currentPage.activeStoryId = "501:tall"
        currentPage.hasStory = true
        currentPage.pageIndex = 0
        await loadHTMLAndWait(tallHTML, in: web)
        await waitForArticleLayout(bodyHeight: 2200)

        let tallHeight = pages.view.bounds.height
        XCTAssertGreaterThan(tallHeight, 2200,
                             "Tall inline story must expand past 2200pt instead of staying clipped at 1000pt (got \(tallHeight))")

        // Unrelated SwiftUI update for the SAME story must neither call updatePage again nor flash height back to 1000pt.
        let updateCountAfterTallLoad = pages.updatePageCallCount
        host.rootView = ScrollView {
            StoryView(cache: cache, story: tallStory, interaction: interaction)
                .frame(width: 768)
        }
        host.view.setNeedsLayout()
        host.view.layoutIfNeeded()
        try? await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertEqual(pages.updatePageCallCount, updateCountAfterTallLoad,
                       "Re-rendering StoryView for the same story hash must not reload StoryPagesViewController")
        XCTAssertGreaterThan(pages.view.bounds.height, 2200,
                             "Re-rendering the same inline story must keep its measured height instead of resetting to 1000pt")

        // Switch to a short 240px article with trailing <script> + whitespace text node while WKWebView starts >2200pt tall.
        app.activeStory = storyShortDict
        currentPage.activeStory = NSMutableDictionary(dictionary: storyShortDict)
        currentPage.activeStoryId = "501:short"
        currentPage.hasStory = true
        currentPage.pageIndex = 1
        host.rootView = ScrollView {
            StoryView(cache: cache, story: shortStory, interaction: interaction)
                .frame(width: 768)
        }
        let shortHTML = """
        <!DOCTYPE html><html><body id="story_pane" style="margin:0;padding:0 0 64px 0;">
        <div id="NB-premium-check"><div style="height:240px;">Short body</div></div>
        <script>window.__nbLoaded = true;</script>
        </body></html>
        """
        await loadHTMLAndWait(shortHTML, in: web)
        await waitForArticleLayout(bodyHeight: 240)

        let shortHeight = pages.view.bounds.height
        XCTAssertGreaterThan(shortHeight, 240)
        XCTAssertLessThan(shortHeight, 520,
                          "Short inline story must shrink to its intrinsic content height instead of sticking at 1000pt or the prior tall height (got \(shortHeight))")
    }

    func test_inlineStoryHeightModelClampsRejectsStaleCallbacksAndSuppressesSubTwoPointJitter() {
        let model = InlineStoryHeightModel()
        XCTAssertEqual(model.height, InlineStoryLayout.initialHeight)
        XCTAssertNotEqual(model.height, 1000, "Initial placeholder height must never be hardcoded to 1000pt")

        model.prepare(for: "501:a")
        XCTAssertEqual(model.activeStoryHash, "501:a")
        XCTAssertFalse(model.hasMeasuredCurrentStory)

        // Rejects stale/mismatched story hash and non-positive or non-finite values.
        XCTAssertFalse(model.applyMeasuredHeight(1500, for: "501:stale"))
        XCTAssertFalse(model.applyMeasuredHeight(0, for: "501:a"))
        XCTAssertFalse(model.applyMeasuredHeight(-20, for: "501:a"))
        XCTAssertFalse(model.applyMeasuredHeight(.nan, for: "501:a"))
        XCTAssertFalse(model.applyMeasuredHeight(.infinity, for: "501:a"))
        XCTAssertFalse(model.hasMeasuredCurrentStory)

        // Applies real measurement with bottom clearance and clamps minimum/maximum bounds.
        XCTAssertTrue(model.applyMeasuredHeight(2200, for: "501:a"))
        XCTAssertTrue(model.hasMeasuredCurrentStory)
        XCTAssertEqual(model.height, 2200 + InlineStoryLayout.bottomClearance)

        // Same-hash prepare preserves measured height completely.
        model.prepare(for: "501:a")
        XCTAssertEqual(model.height, 2200 + InlineStoryLayout.bottomClearance)
        XCTAssertTrue(model.hasMeasuredCurrentStory)

        // Sub-2pt jitter is ignored once measured, while >= 2pt changes apply.
        XCTAssertFalse(model.applyMeasuredHeight(2201, for: "501:a"))
        XCTAssertEqual(model.height, 2200 + InlineStoryLayout.bottomClearance)
        XCTAssertTrue(model.applyMeasuredHeight(2210, for: "501:a"))
        XCTAssertEqual(model.height, 2210 + InlineStoryLayout.bottomClearance)

        // Extreme measurements clamp safely within [minimumHeight, maximumHeight].
        XCTAssertTrue(model.applyMeasuredHeight(40, for: "501:a"))
        XCTAssertEqual(model.height, InlineStoryLayout.minimumHeight)
        XCTAssertTrue(model.applyMeasuredHeight(90_000, for: "501:a"))
        XCTAssertEqual(model.height, InlineStoryLayout.maximumHeight)

        // Switching to a new story holds the previous clamped height until the incoming story measures,
        // never dipping to a placeholder or resetting to 1000pt, and rejects late outgoing callbacks.
        model.prepare(for: "501:b")
        XCTAssertEqual(model.activeStoryHash, "501:b")
        XCTAssertFalse(model.hasMeasuredCurrentStory)
        XCTAssertEqual(model.height, InlineStoryLayout.maximumHeight)
        XCTAssertFalse(model.applyMeasuredHeight(2200, for: "501:a"))
        XCTAssertTrue(model.applyMeasuredHeight(240, for: "501:b"))
        XCTAssertEqual(model.height, 240 + InlineStoryLayout.bottomClearance)
    }

    func test_inlineStoryScrollPlanProducesSingleTargetForSwitchCloseAndCompactModes() {
        // Same story hash never scrolls.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:a",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:a",
                isPhoneOrCompact: false,
                isGridView: true
            ),
            .none
        )

        // Opening from closed defers one layout pass for newly inserted StoryView; switching between
        // already-open inline stories scrolls synchronously in the same frame to avoid a 1-frame drop.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: nil,
                newStoryHash: "501:a",
                oldStoryCardID: nil,
                newStoryCardID: "501:a",
                isPhoneOrCompact: false,
                isGridView: true
            ),
            .inlineStory(animated: false, deferLayout: true)
        )
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:b",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:b",
                isPhoneOrCompact: false,
                isGridView: true
            ),
            .inlineStory(animated: false, deferLayout: false)
        )

        // Closing an inline story on iPad returns cleanly to the previously expanded card.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:b",
                newStoryHash: nil,
                oldStoryCardID: "501:b",
                newStoryCardID: nil,
                isPhoneOrCompact: false,
                isGridView: true
            ),
            .storyCard(id: "501:b", animated: false)
        )

        // Compact/phone mode scrolls to the selected card on open, and does nothing on close.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: nil,
                newStoryHash: "501:b",
                oldStoryCardID: nil,
                newStoryCardID: "501:b",
                isPhoneOrCompact: true,
                isGridView: true
            ),
            .storyCard(id: "501:b", animated: false)
        )
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:b",
                newStoryHash: nil,
                oldStoryCardID: "501:b",
                newStoryCardID: nil,
                isPhoneOrCompact: true,
                isGridView: true
            ),
            .none
        )

        // Non-grid experimental iPad list scrolls animatedly to the newly selected card.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:b",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:b",
                isPhoneOrCompact: false,
                isGridView: false
            ),
            .storyCard(id: "501:b", animated: true)
        )
    }

    func test_inlineListChangeActiveFeedDetailRowSyncsOncePerStoryAndSkipsRedundantReload() {
        let app = InlineListTestAppDelegate()
        let collection = StoriesCollection()
        collection.appDelegate = app
        let storyADict: [AnyHashable: Any] = ["story_hash": "501:a", "story_feed_id": 501, "story_title": "Story A"]
        let storyBDict: [AnyHashable: Any] = ["story_hash": "501:b", "story_feed_id": 501, "story_title": "Story B"]
        collection.setStories([storyADict, storyBDict])
        app.storiesCollection = collection

        let controller = StoryListReloadController()
        controller.legacyTableForTest = false
        controller.appDelegate = app
        controller.storiesCollection = collection
        let cache = StoryListReloadCache(appDelegate: app)
        controller.storyCache = cache

        app.activeStory = storyADict
        controller.changeActiveFeedDetailRow()
        XCTAssertEqual(cache.reloadCount, 1, "Switching to Story A in SwiftUI mode must sync StoryCache immediately")

        cache.selected = Story(index: 0, dictionary: storyADict, storiesCollection: collection, appDelegate: app)
        controller.changeActiveFeedDetailRow()
        XCTAssertEqual(cache.reloadCount, 1, "Repeat changeActiveFeedDetailRow for the already-selected hash must not trigger a redundant StoryCache reload")

        app.activeStory = storyBDict
        controller.changeActiveFeedDetailRow()
        XCTAssertEqual(cache.reloadCount, 2, "Switching to Story B must sync StoryCache immediately without waiting on deferredReload")
        collection.appDelegate = nil
    }

    func test_inlineListHorizontalSwipeAt50PercentHoldsCommitUntilDecelerationFinishes() {
        let fixture = makeInlinePagingFixture()
        defer { fixture.tearDown() }

        // Begin dragging horizontally from Story 0 toward Story 1 past the 50% midpoint.
        fixture.pages.scrollViewWillBeginDragging(fixture.pages.scrollView)
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768 * 0.65, y: 0)
        fixture.pages.scrollViewDidScroll(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 0,
                       "Inline horizontal swipe must hold currentPage at Story 0 past 50% instead of snapping mid-drag")
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-0",
                       "Inline horizontal swipe must not mutate activeStory at 50% mid-drag")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 0,
                       "Inline horizontal swipe must not reload the feed list mid-drag")

        // Pulling back below 50% and settling back on Story 0 must cancel cleanly with zero commits.
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768 * 0.25, y: 0)
        fixture.pages.scrollViewDidScroll(fixture.pages.scrollView)
        fixture.pages.scrollView.contentOffset = .zero
        fixture.pages.scrollViewDidEndDecelerating(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 0)
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-0")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 0)

        // Swiping all the way to Story 1 and letting deceleration finish must commit Story 1 cleanly once.
        fixture.pages.scrollViewWillBeginDragging(fixture.pages.scrollView)
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768 * 0.65, y: 0)
        fixture.pages.scrollViewDidScroll(fixture.pages.scrollView)
        XCTAssertEqual(fixture.pages.updatePageCallCount, 0)

        fixture.pages.scrollView.contentOffset = CGPoint(x: 768, y: 0)
        fixture.pages.scrollViewDidEndDecelerating(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 1,
                       "Completing a horizontal swipe must advance currentPage to Story 1")
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-1")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 1)
    }

    func test_inlineListSwipeCommitStillRunsWhileSuppressMarkAsReadIsActive() {
        let fixture = makeInlinePagingFixture()
        defer { fixture.tearDown() }

        // Tapping a story sets suppressMarkAsRead for 1s; swiping immediately must still commit on settle.
        fixture.feedDetail.suppressMarkAsRead = true
        fixture.pages.scrollViewWillBeginDragging(fixture.pages.scrollView)
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768, y: 0)
        fixture.pages.scrollViewDidEndDecelerating(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 1,
                       "Settling a swipe onto Story 1 must still commit even while suppressMarkAsRead is temporarily active")
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-1")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 1)
    }

    func test_inlineListAnimatedNextButtonHoldsCommitAt50PercentUntilScrollAnimationEnds() {
        let fixture = makeInlinePagingFixture()
        defer { fixture.tearDown() }

        fixture.pages.changePage(1, animated: true)

        // Mid-animation at 60%, the list and activeStory must still hold on Story 0.
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768 * 0.60, y: 0)
        fixture.pages.scrollViewDidScroll(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 0,
                       "Animated Next slide must hold currentPage at Story 0 past 50% until the horizontal slide finishes")
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-0")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 0)

        // Once the horizontal slide completes at 100%, commit Story 1 cleanly once.
        fixture.pages.scrollView.contentOffset = CGPoint(x: 768, y: 0)
        fixture.pages.scrollViewDidEndScrollingAnimation(fixture.pages.scrollView)

        XCTAssertEqual(fixture.pages.currentPage.pageIndex, 1)
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-1")
        XCTAssertEqual(fixture.pages.updatePageCallCount, 1)
    }

    func test_inlineStoryHeightModelPreservesCurrentHeightAcrossStorySwitchUntilNewMeasurementArrives() {
        let model = InlineStoryHeightModel(initialStoryHash: "501:a")
        XCTAssertTrue(model.applyMeasuredHeight(820, for: "501:a"))
        let storyAHeight = model.height
        XCTAssertEqual(storyAHeight, 820 + InlineStoryLayout.bottomClearance)

        // Switching to Story B must hold Story A's settled height until Story B measures, avoiding a mid-switch jump to 560pt.
        model.prepare(for: "501:b")
        XCTAssertEqual(model.height, storyAHeight,
                       "Switching between open inline stories must hold the previous height instead of dipping to a placeholder clamp")

        XCTAssertTrue(model.applyMeasuredHeight(680, for: "501:b"))
        XCTAssertEqual(model.height, 680 + InlineStoryLayout.bottomClearance)
    }

    func test_inlineStoryAccordionLayoutReturnsZeroWhenCollapsedAndConcreteHeightWhenExpanded() {
        XCTAssertEqual(InlineStoryLayout.headerHeight, 50)
        XCTAssertEqual(InlineStoryLayout.collapseDuration, 0.12, accuracy: 0.0001)
        XCTAssertEqual(InlineStoryLayout.expandDuration, 0.16, accuracy: 0.0001)

        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsed, contentHeight: 844),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsing, contentHeight: 2224),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanding, contentHeight: 420),
            InlineStoryLayout.headerHeight + 420
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanded, contentHeight: 1640),
            InlineStoryLayout.headerHeight + 1640
        )

        XCTAssertEqual(InlineStoryLayout.presentedContentOpacity(phase: .collapsed), 0, accuracy: 0.0001)
        XCTAssertEqual(InlineStoryLayout.presentedContentOpacity(phase: .collapsing), 0.12, accuracy: 0.0001)
        XCTAssertEqual(InlineStoryLayout.presentedContentOpacity(phase: .expanding), 1.0, accuracy: 0.0001)
        XCTAssertEqual(InlineStoryLayout.presentedContentOpacity(phase: .expanded), 1.0, accuracy: 0.0001)
    }

    func test_inlineStoryHeightModelResetsHeightOnlyForFreshTapExpandAndHoldsForSwipe() {
        let model = InlineStoryHeightModel(initialStoryHash: "501:a")
        XCTAssertTrue(model.applyMeasuredHeight(820, for: "501:a"))
        let swipeHeldHeight = model.height
        XCTAssertEqual(swipeHeldHeight, 820 + InlineStoryLayout.bottomClearance)

        // Horizontal swipe / Next / Prev switch (`resetHeightForFreshExpand: false`) holds 844pt until Story B measures.
        model.prepare(for: "501:b", resetHeightForFreshExpand: false)
        XCTAssertEqual(model.height, swipeHeldHeight)
        XCTAssertFalse(model.hasMeasuredCurrentStory)

        XCTAssertTrue(model.applyMeasuredHeight(2200, for: "501:b"))
        XCTAssertEqual(model.height, 2200 + InlineStoryLayout.bottomClearance)

        // Tap-to-switch from collapsed (`resetHeightForFreshExpand: true`) drops a giant 2224pt Story B back to 420pt
        // so Story C expands cleanly from a compact height before its real DOM measurement arrives.
        model.prepare(for: "501:c", resetHeightForFreshExpand: true)
        XCTAssertEqual(model.activeStoryHash, "501:c")
        XCTAssertEqual(model.height, InlineStoryLayout.initialHeight)
        XCTAssertFalse(model.hasMeasuredCurrentStory)

        XCTAssertTrue(model.applyMeasuredHeight(510, for: "501:c"))
        XCTAssertEqual(model.height, 510 + InlineStoryLayout.bottomClearance)
    }

    func test_inlineStoryAccordionTapOpenSwitchCloseAndInterruptRetargetsCleanly() async throws {
        let fixture = makeInlineAccordionFixture()
        defer { fixture.tearDown() }

        let feedDetail = fixture.feedDetail
        let cache = feedDetail.storyCache
        let collection = try XCTUnwrap(feedDetail.storiesCollection)

        var recordedPhases = [InlineStoryPresentationPhase]()
        let cancellable = cache.$inlineStoryPhase
            .dropFirst()
            .sink { recordedPhases.append($0) }
        defer { cancellable.cancel() }

        let stories = (0..<3).compactMap { index -> Story? in
            guard let dict = collection.activeFeedStories[index] as? [AnyHashable: Any] else {
                return nil
            }
            return Story(index: index, dictionary: dict, storiesCollection: collection, appDelegate: fixture.app)
        }
        XCTAssertEqual(stories.count, 3)
        let story0 = stories[0]
        let story1 = stories[1]
        let story2 = stories[2]

        // 1. Open from closed (`nil -> Story 0`): starts collapsed, increments reset token, expands -> expanded.
        XCTAssertNil(cache.selected)
        XCTAssertEqual(cache.inlineStoryPhase, .expanded)
        recordedPhases.removeAll()

        feedDetail.tapped(story: story0, in: nil)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsed)
        XCTAssertEqual(cache.selected?.hash, "501:inline-0")
        XCTAssertEqual(cache.inlineStoryResetHeightToken, 1)
        XCTAssertEqual(feedDetail.loadedStoryHashes, ["501:inline-0"])

        let openedExpanded = await waitUntil(timeout: 5.0) {
            cache.inlineStoryPhase == .expanded
        }
        XCTAssertTrue(openedExpanded, "Opening from closed must settle in .expanded")
        XCTAssertEqual(recordedPhases, [.collapsed, .expanding, .expanded])
        XCTAssertEqual(cache.selected?.hash, "501:inline-0")

        // 2. Switch via tap (`Story 0 -> Story 1`): collapses for ~120ms before switching activeStory, then expands Story 1.
        recordedPhases.removeAll()
        let tokenBeforeSwitch = cache.inlineStoryResetHeightToken
        feedDetail.tapped(story: story1, in: nil)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsing)
        XCTAssertEqual(cache.selected?.hash, "501:inline-0",
                       "Switching via tap must keep Story 0 mounted while collapsing")
        XCTAssertEqual(fixture.app.activeStory?["story_hash"] as? String, "501:inline-0")
        XCTAssertEqual(feedDetail.loadedStoryHashes, ["501:inline-0"])

        let switchedExpanded = await waitUntil(timeout: 5.0) {
            cache.selected?.hash == "501:inline-1" && cache.inlineStoryPhase == .expanded
        }
        XCTAssertTrue(switchedExpanded, "Tap-switch must finish collapsing and expand into Story 1")
        XCTAssertEqual(recordedPhases, [.collapsing, .collapsed, .expanding, .expanded])
        XCTAssertEqual(cache.inlineStoryResetHeightToken, tokenBeforeSwitch + 1)
        XCTAssertEqual(feedDetail.loadedStoryHashes, ["501:inline-0", "501:inline-1"])

        // 3. Interrupt mid-collapse (`Story 1` open -> tap `Story 0`, then 30ms later tap `Story 2`):
        //    must collapse once and expand straight into Story 2, NEVER opening Story 0.
        recordedPhases.removeAll()
        let loadedBeforeInterrupt = feedDetail.loadedStoryHashes.count
        feedDetail.inlineAccordionCollapseNanoseconds = 250_000_000
        feedDetail.tapped(story: story0, in: nil)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsing)

        try? await Task.sleep(nanoseconds: 30_000_000)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsing)
        feedDetail.tapped(story: story2, in: nil)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsing)
        XCTAssertEqual(feedDetail.loadedStoryHashes.count, loadedBeforeInterrupt,
                       "Retargeting mid-collapse must not select either story until the collapse finishes")

        let retargetedExpanded = await waitUntil(timeout: 5.0) {
            cache.selected?.hash == "501:inline-2" && cache.inlineStoryPhase == .expanded
        }
        feedDetail.inlineAccordionCollapseNanoseconds = UInt64(InlineStoryLayout.collapseDuration * 1_000_000_000)
        XCTAssertTrue(retargetedExpanded, "Interrupting mid-collapse must expand directly into Story 2")
        XCTAssertEqual(recordedPhases, [.collapsing, .collapsed, .expanding, .expanded])
        XCTAssertEqual(Array(feedDetail.loadedStoryHashes.dropFirst(loadedBeforeInterrupt)), ["501:inline-2"],
                       "Story 0 must never be opened when retargeted to Story 2 mid-collapse")

        // 4. Horizontal swipe / Next (`changeActiveFeedDetailRow`) keeps inlineStoryPhase `.expanded` without collapsing.
        recordedPhases.removeAll()
        let tokenBeforeSwipe = cache.inlineStoryResetHeightToken
        fixture.app.activeStory = collection.activeFeedStories[1] as? [AnyHashable: Any]
        feedDetail.changeActiveFeedDetailRow()
        XCTAssertEqual(cache.selected?.hash, "501:inline-1")
        XCTAssertEqual(cache.inlineStoryPhase, .expanded)
        XCTAssertEqual(cache.inlineStoryResetHeightToken, tokenBeforeSwipe)
        XCTAssertTrue(recordedPhases.isEmpty, "Swipe/Next selection changes must never collapse or alter inlineStoryPhase")

        // 5. Close via `hid(story:)`: collapses for ~120ms, then clears activeStory and restores `.expanded`.
        recordedPhases.removeAll()
        feedDetail.hid(story: story1)
        XCTAssertEqual(cache.inlineStoryPhase, .collapsing)
        XCTAssertEqual(cache.selected?.hash, "501:inline-1",
                       "Closing via header tap must keep Story 1 mounted while collapsing")
        XCTAssertNotNil(fixture.app.activeStory)

        let closedCleanly = await waitUntil(timeout: 5.0) {
            cache.selected == nil && cache.inlineStoryPhase == .expanded
        }
        XCTAssertTrue(closedCleanly, "Closing via hid(story:) must clear activeStory and restore .expanded")
        XCTAssertEqual(recordedPhases, [.collapsing, .expanded])
        XCTAssertNil(fixture.app.activeStory)
        XCTAssertNil(cache.selected)
    }

    func test_inlineStoryScrollPlanAnimatesExpandForTapAccordionAndStaysSynchronousForSwipe() {
        // Tap-to-open from closed with `.collapsed` or `.expanding` glides smoothly in sync with expand.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: nil,
                newStoryHash: "501:a",
                oldStoryCardID: nil,
                newStoryCardID: "501:a",
                isPhoneOrCompact: false,
                isGridView: true,
                inlineStoryPhase: .collapsed
            ),
            .inlineStory(animated: true, deferLayout: true)
        )
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: nil,
                newStoryHash: "501:a",
                oldStoryCardID: nil,
                newStoryCardID: "501:a",
                isPhoneOrCompact: false,
                isGridView: true,
                inlineStoryPhase: .expanding
            ),
            .inlineStory(animated: true, deferLayout: true)
        )

        // Tap-to-switch (`Story A -> Story B`) arriving in `.collapsed` / `.expanding` glides smoothly with expand.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:b",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:b",
                isPhoneOrCompact: false,
                isGridView: true,
                inlineStoryPhase: .collapsed
            ),
            .inlineStory(animated: true, deferLayout: true)
        )
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:b",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:b",
                isPhoneOrCompact: false,
                isGridView: true,
                inlineStoryPhase: .expanding
            ),
            .inlineStory(animated: true, deferLayout: true)
        )

        // Horizontal swipe / Next / Prev (`Story A -> Story B` while `.expanded`) stays synchronous and zero-drop.
        XCTAssertEqual(
            InlineStoryScrollPlan.target(
                oldStoryHash: "501:a",
                newStoryHash: "501:b",
                oldStoryCardID: "501:a",
                newStoryCardID: "501:b",
                isPhoneOrCompact: false,
                isGridView: true,
                inlineStoryPhase: .expanded
            ),
            .inlineStory(animated: false, deferLayout: false)
        )
    }

    func test_detailViewControllerListAndTopLayoutsAlignTopContainerFlushWithLeadingEdge() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let storyboard = UIStoryboard(name: "MainInterface", bundle: Bundle(for: DetailViewController.self))
        let detail = try XCTUnwrap(storyboard.instantiateViewController(withIdentifier: "DetailViewController") as? DetailViewController)
        detail.appDelegate = app
        detail.loadViewIfNeeded()

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 768, height: 1024))
        window.rootViewController = detail
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            window.rootViewController = nil
            detail.feedDetailViewController?.willMove(toParent: nil)
            detail.feedDetailViewController?.viewIfLoaded?.removeFromSuperview()
            detail.feedDetailViewController?.removeFromParent()
            detail.storyPagesViewController?.willMove(toParent: nil)
            detail.storyPagesViewController?.viewIfLoaded?.removeFromSuperview()
            detail.storyPagesViewController?.removeFromParent()
        }

        let positionKey = app.storiesCollection.storyTitlesPositionKey ?? "story_titles_position"
        let originalLayout = UserDefaults.standard.object(forKey: positionKey)
        defer {
            if let originalLayout { UserDefaults.standard.set(originalLayout, forKey: positionKey) }
            else { UserDefaults.standard.removeObject(forKey: positionKey) }
        }

        // List layout (grid-hosted): topContainerView must start flush at x = 0, never shifted -12pt off the left edge.
        UserDefaults.standard.set(DetailViewController.LayoutValue.list, forKey: positionKey)
        detail.updateLayout(reload: false, fetchFeeds: false)
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()

        let listMinX = detail.topContainerView.convert(detail.topContainerView.bounds, to: detail.view).minX
        XCTAssertEqual(listMinX, 0, accuracy: 0.5,
                       "List layout topContainerView must align flush at x = 0 instead of overflowing off the left edge (got \(listMinX))")
        XCTAssertTrue(detail.verticalDividerView.isHidden,
                      "Vertical divider must be hidden in List/Magazine/Grid layout")
        XCTAssertTrue(detail.leftContainerView.isHidden,
                      "Left container must be hidden in List/Magazine/Grid layout")

        // Top Split layout: topContainerView and bottomContainerView must also start flush at x = 0.
        UserDefaults.standard.set(DetailViewController.LayoutValue.top, forKey: positionKey)
        detail.updateLayout(reload: false, fetchFeeds: false)
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()

        let topMinX = detail.topContainerView.convert(detail.topContainerView.bounds, to: detail.view).minX
        let bottomMinX = detail.bottomContainerView.convert(detail.bottomContainerView.bounds, to: detail.view).minX
        XCTAssertEqual(topMinX, 0, accuracy: 0.5,
                       "Top split topContainerView must align flush at x = 0 (got \(topMinX))")
        XCTAssertEqual(bottomMinX, 0, accuracy: 0.5,
                       "Top split bottomContainerView must align flush at x = 0 (got \(bottomMinX))")

        // Returning to Left Split must restore the left container and vertical divider visibility.
        UserDefaults.standard.set(DetailViewController.LayoutValue.left, forKey: positionKey)
        detail.updateLayout(reload: false, fetchFeeds: false)
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()

        XCTAssertFalse(detail.leftContainerView.isHidden,
                       "Returning to Left Split layout must restore leftContainerView visibility")
        XCTAssertFalse(detail.verticalDividerView.isHidden,
                       "Returning to Left Split layout must restore verticalDividerView visibility")
    }

    func test_inlineStoryAccordionLayoutOmitsHeaderBarHeightInListViewAndKeepsItInMagazineAndGrid() throws {
        // List view (`includesHeaderBar: false`): collapses to 0 and expands to exact article content height without +50pt header.
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsed, contentHeight: 844, includesHeaderBar: false),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsing, contentHeight: 2224, includesHeaderBar: false),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanding, contentHeight: 420, includesHeaderBar: false),
            420
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanded, contentHeight: 1640, includesHeaderBar: false),
            1640
        )

        // Magazine & Grid (`includesHeaderBar: true`): keeps the 50pt StoryHeaderView bar in the expanded accordion height.
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsed, contentHeight: 844, includesHeaderBar: true),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .collapsing, contentHeight: 2224, includesHeaderBar: true),
            0
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanding, contentHeight: 420, includesHeaderBar: true),
            InlineStoryLayout.headerHeight + 420
        )
        XCTAssertEqual(
            InlineStoryLayout.presentedContainerHeight(phase: .expanded, contentHeight: 1640, includesHeaderBar: true),
            InlineStoryLayout.headerHeight + 1640
        )

        let fixture = makeInlineAccordionFixture()
        defer { fixture.tearDown() }
        let story = try XCTUnwrap(fixture.feedDetail.storyCache.all.first)
        let interaction = InlineListNoopInteraction()
        let defaultStoryView = StoryView(cache: fixture.feedDetail.storyCache, story: story, interaction: interaction)
        let listStoryView = StoryView(cache: fixture.feedDetail.storyCache, story: story, interaction: interaction, showsHeaderBar: false)
        XCTAssertTrue(defaultStoryView.showsHeaderBar, "Magazine and Grid callers must default to showing StoryHeaderView")
        XCTAssertFalse(listStoryView.showsHeaderBar, "List view inline StoryView must omit StoryHeaderView")
    }

    func test_inlineListSelectedRowMatchesReadRowHeightAcrossStyles() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory
        let originalFeeds = app.dictFeeds
        let originalActiveFeeds = app.dictActiveFeeds

        let savedAreaOverride = ReaderAppearance.activeTitlesAreaOverride
        let keys = ReaderAppearance.presetKeys(for: .titles) + ["st_pinned_keys"]
        let savedDefaults = Dictionary(uniqueKeysWithValues: keys.compactMap { key in
            UserDefaults.standard.object(forKey: key).map { (key, $0) }
        })
        let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
        let savedWidgetStyle = group?.object(forKey: "widget:story_style")

        let storyDict: [AnyHashable: Any] = [
            "story_hash": "501:inline-header-height",
            "story_feed_id": 501,
            "story_title": "Inline List Selected Row Keeps Exact Read-State Height Across Styles",
            "story_authors": "Sam Clay",
            "story_content": "<p>Expanding an article inline in List view keeps the tapped story row unchanged at its exact read-state height while only the article body below unfolds.</p>",
            "story_timestamp": 1_800_000_000,
            "read_status": 1,
            "story_permalink": "https://example.invalid/inline-header-height",
            "story_tags": ["Design", "iPad"],
            "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
        ]
        let feedDict: [AnyHashable: Any] = [
            "id": 501,
            "feed_title": "Inline Feed",
            "favicon_color": "2A5B84",
            "favicon_fade": "7AA0C4",
            "active": 1,
        ]

        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFeed = feedDict
        collection.setStories([storyDict])
        app.dictFeeds = ["501": feedDict]
        app.dictActiveFeeds = app.dictFeeds
        app.storiesCollection = collection
        app.activeStory = storyDict

        defer {
            ReaderAppearance.activeTitlesAreaOverride = savedAreaOverride
            for key in keys {
                if let value = savedDefaults[key] {
                    UserDefaults.standard.set(value, forKey: key)
                } else {
                    UserDefaults.standard.removeObject(forKey: key)
                }
            }
            if let savedWidgetStyle {
                group?.set(savedWidgetStyle, forKey: "widget:story_style")
            } else {
                group?.removeObject(forKey: "widget:story_style")
            }
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
            app.dictFeeds = originalFeeds
            app.dictActiveFeeds = originalActiveFeeds
            collection.appDelegate = nil
        }

        let story = Story(index: 0, dictionary: storyDict, storiesCollection: collection, appDelegate: app)
        XCTAssertTrue(story.isSelected, "Fixture story must be selected so suppression is actively exercised")
        XCTAssertTrue(story.isRead, "Fixture story must be in its read state")

        let renderer = UIGraphicsImageRenderer(size: CGSize(width: 120, height: 80))
        let thumbnail = renderer.image { context in
            UIColor.systemTeal.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 120, height: 80))
        }

        ReaderAppearance.activeTitlesAreaOverride = .titles
        let appearance = StoryTitleAppearanceObserver.shared
        let width: CGFloat = 768

        for style in ["wire", "standard", "timeline", "block", "cover"] {
            ReaderAppearance.applyGlobalStyle(named: style, area: .titles)

            app.activeStory = nil
            XCTAssertFalse(story.isSelected)
            let normalReadConfig = ListStoryRow.makeConfiguration(
                story: story,
                image: thumbnail,
                appearance: appearance,
                suppressesSelectionHighlight: false
            )

            app.activeStory = storyDict
            XCTAssertTrue(story.isSelected)
            let inlineHeaderConfig = ListStoryRow.makeConfiguration(
                story: story,
                image: thumbnail,
                appearance: appearance,
                suppressesSelectionHighlight: true
            )

            XCTAssertFalse(inlineHeaderConfig.isSelected,
                           "Inline List header in \(style) must suppress selection highlight so it stays in normal read state")
            XCTAssertTrue(inlineHeaderConfig.isRead,
                          "Inline List header in \(style) must stay in read state")

            let normalHeight = normalReadConfig.measuredHeight(forWidth: width)
            let inlineHeaderHeight = inlineHeaderConfig.measuredHeight(forWidth: width)
            XCTAssertEqual(inlineHeaderHeight, normalHeight, accuracy: 0.01,
                           "Expanded inline List header in \(style) must match normal read row height (header: \(inlineHeaderHeight), normal: \(normalHeight))")

            let cell = FeedDetailTableCell(style: .default, reuseIdentifier: "InlineHeaderCheck")
            inlineHeaderConfig.apply(to: cell, animatedReadState: false)
            XCTAssertFalse(cell.isSelected, "Applied FeedDetailTableCell in \(style) must not show yellow selection highlight")
            XCTAssertTrue(cell.isRead, "Applied FeedDetailTableCell in \(style) must render in normal read state")
        }
    }

    private func waitUntil(timeout: TimeInterval, condition: @escaping @MainActor () -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if condition() {
                return true
            }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        return condition()
    }

    private struct InlineAccordionFixture {
        let app: InlineListTestAppDelegate
        let detail: InlineListTestDetailViewController
        let feedDetail: InlineAccordionTestFeedDetailViewController
        let collection: StoriesCollection

        @MainActor func tearDown() {
            feedDetail.resetPendingReloadsForFeedChange()
            feedDetail.appDelegate = nil
            detail.appDelegate = nil
            collection.appDelegate = nil
            app.testDetail = nil
            app.testFeedDetail = nil
            app.storiesCollection = nil
        }
    }

    private func makeInlineAccordionFixture() -> InlineAccordionFixture {
        let app = InlineListTestAppDelegate()
        let detail = InlineListTestDetailViewController()
        let feedDetail = InlineAccordionTestFeedDetailViewController()
        let collection = StoriesCollection()
        collection.appDelegate = app
        let stories: [[AnyHashable: Any]] = (0..<3).map { index in
            [
                "story_hash": "501:inline-\(index)",
                "story_feed_id": 501,
                "story_title": "Inline Story \(index)",
                "story_authors": "Reporter",
                "story_content": "<p>Body \(index)</p>",
                "story_timestamp": 1_800_000_000 + index,
                "read_status": 0,
                "story_permalink": "https://example.invalid/\(index)",
                "story_tags": [],
                "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
            ]
        }
        collection.setStories(stories)
        app.dictFeeds = ["501": ["id": 501, "feed_title": "Inline Feed", "active": 1]]
        app.dictActiveFeeds = app.dictFeeds
        app.storiesCollection = collection
        app.testDetail = detail
        app.testFeedDetail = feedDetail
        app.activeStory = nil
        detail.appDelegate = app
        detail.feedDetailViewController = feedDetail
        feedDetail.appDelegate = app
        feedDetail.storiesCollection = collection
        feedDetail.storyTitlesTable = UITableView()
        feedDetail.storyCache = StoryCache(appDelegate: app)
        feedDetail.storyCache.reload()
        return InlineAccordionFixture(app: app, detail: detail, feedDetail: feedDetail, collection: collection)
    }

    private func makeInlinePagingFixture() -> InlineListFixture {
        let fixture = makeInlineListFixture()
        let collection = StoriesCollection()
        collection.appDelegate = fixture.app
        let stories: [[AnyHashable: Any]] = (0..<3).map { index in
            [
                "story_hash": "501:inline-\(index)",
                "story_feed_id": 501,
                "story_title": "Inline Story \(index)",
                "story_authors": "Reporter",
                "story_content": "<p>Body \(index)</p>",
                "story_timestamp": 1_800_000_000 + index,
                "read_status": 0,
                "story_permalink": "https://example.invalid/\(index)",
                "story_tags": [],
                "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0],
            ]
        }
        collection.setStories(stories)
        fixture.app.storiesCollection = collection
        fixture.feedDetail.storiesCollection = collection
        fixture.feedDetail.storyTitlesTable = UITableView()
        fixture.feedDetail.storyCache = StoryCache(appDelegate: fixture.app)
        fixture.app.activeStory = stories[0]

        fixture.pages.scrollView.bounds = CGRect(x: 0, y: 0, width: 768, height: 800)
        fixture.pages.scrollView.contentSize = CGSize(width: 768 * 3, height: 800)
        fixture.pages.scrollView.contentOffset = .zero
        fixture.pages.scrollView.isPagingEnabled = true

        fixture.pages.previousPage.pageIndex = -1
        fixture.pages.currentPage.pageIndex = 0
        fixture.pages.currentPage.activeStory = NSMutableDictionary(dictionary: stories[0])
        fixture.pages.currentPage.activeStoryId = "501:inline-0"
        fixture.pages.currentPage.hasStory = true
        fixture.pages.nextPage.pageIndex = 1
        fixture.pages.nextPage.activeStory = NSMutableDictionary(dictionary: stories[1])
        fixture.pages.nextPage.activeStoryId = "501:inline-1"
        fixture.pages.nextPage.hasStory = true
        fixture.pages.updatePageCallCount = 0

        return fixture
    }

    private func loadHTMLAndWait(_ html: String, in webView: WKWebView) async {
        let delegate = InlineWebLoadDelegate()
        let previousDelegate = webView.navigationDelegate
        webView.navigationDelegate = delegate
        await withCheckedContinuation { continuation in
            delegate.onFinish = { continuation.resume() }
            webView.loadHTMLString(html, baseURL: URL(string: "https://newsblur.com/"))
        }
        webView.navigationDelegate = previousDelegate
    }

    private struct InlineListFixture {
        let app: InlineListTestAppDelegate
        let detail: InlineListTestDetailViewController
        let feedDetail: InlineListTestFeedDetailViewController
        let pages: InlineListTestPagesViewController
        let page: InlineListTestStoryPage

        @MainActor func tearDown() {
            page.willMove(toParent: nil)
            page.view.removeFromSuperview()
            page.removeFromParent()
            page.webView?.stopLoading()
            page.appDelegate = nil
            pages.currentPage = nil
            pages.nextPage = nil
            pages.previousPage = nil
            pages.appDelegate = nil
            feedDetail.appDelegate = nil
            detail.appDelegate = nil
            app.testDetail = nil
            app.testFeedDetail = nil
            app.testPages = nil
        }
    }

    private func makeInlineListFixture() -> InlineListFixture {
        let app = InlineListTestAppDelegate()
        let detail = InlineListTestDetailViewController()
        let feedDetail = InlineListTestFeedDetailViewController()
        let pages = InlineListTestPagesViewController()
        let page = InlineListTestStoryPage()
        let nextPage = InlineListTestStoryPage()
        let prevPage = InlineListTestStoryPage()

        for p in [page, nextPage, prevPage] {
            p.view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 800))
            p.webView = WKWebView(frame: p.view.bounds)
            p.view.addSubview(p.webView)
            p.appDelegate = app
        }
        pages.view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 800))
        pages.scrollView = UIScrollView(frame: pages.view.bounds)
        pages.view.addSubview(pages.scrollView)
        pages.addChild(page)
        pages.scrollView.addSubview(page.view)
        page.didMove(toParent: pages)
        pages.currentPage = page
        pages.nextPage = nextPage
        pages.previousPage = prevPage
        pages.appDelegate = app
        detail.appDelegate = app
        detail.storyPagesViewController = pages
        detail.feedDetailViewController = feedDetail
        feedDetail.appDelegate = app

        app.testDetail = detail
        app.testFeedDetail = feedDetail
        app.testPages = pages
        app.feedsNavigationController = UINavigationController(rootViewController: UIViewController())

        let storyDict: [AnyHashable: Any] = [
            "story_hash": "501:inline-a",
            "story_feed_id": 501,
            "story_title": "Inline Story A",
        ]
        app.activeStory = storyDict
        page.activeStory = NSMutableDictionary(dictionary: storyDict)
        page.activeStoryId = "501:inline-a"
        page.setValue("501:inline-a", forKey: "storyLoadHash")
        page.hasStory = true
        page.pageIndex = 0
        page.webView.scrollView.isScrollEnabled = false

        return InlineListFixture(app: app, detail: detail, feedDetail: feedDetail, pages: pages, page: page)
    }
}

@MainActor private final class InlineListTestAppDelegate: NewsBlurAppDelegate {
    var testDetail: DetailViewController?
    var testFeedDetail: FeedDetailViewController?
    var testPages: StoryPagesViewController?

    override var detailViewController: DetailViewController! {
        get { testDetail }
        set { testDetail = newValue }
    }
    override var feedDetailViewController: FeedDetailViewController! { testFeedDetail }
    override var storyPagesViewController: StoryPagesViewController! { testPages }
}

private final class InlineWebLoadDelegate: NSObject, WKNavigationDelegate {
    var onFinish: (() -> Void)?
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        onFinish?()
        onFinish = nil
    }
}

@MainActor private final class InlineListTestDetailViewController: DetailViewController {
    override var isPhoneOrCompact: Bool { false }
    override var storyTitlesInGridView: Bool { true }
    override var storyTitlesInLegacyTable: Bool { false }
    override func prepareStoriesForGridView() {
        storyPagesViewController?.currentPage?.webView?.scrollView.isScrollEnabled = false
    }
    override func dismissFullscreenSidebarOverlayAfterStorySelection() {}
    override func restoreStoryKeyboardFocusIfNeeded() {}
}

@MainActor private class InlineListTestFeedDetailViewController: FeedDetailViewController {
    var reloadCallCount = 0
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1024))
        view = root
    }
    override func viewDidLoad() {}
    override func reload() {
        reloadCallCount += 1
    }
    override func markStoryReadIfNeeded(_ story: [AnyHashable : Any]!, isScrolling: Bool) -> Bool {
        false
    }
    override func redrawUnreadStory() {}
}

@MainActor private final class InlineAccordionTestFeedDetailViewController: InlineListTestFeedDetailViewController {
    var loadedStoryHashes = [String]()
    override var isInlineAccordionReduceMotionEnabled: Bool { false }
    override var isLegacyTable: Bool { false }
    override var isDashboard: Bool { false }
    override var isDailyBriefingView: Bool { false }

    override func loadStory(atRow row: Int) {
        let storyIndex = storiesCollection.index(fromLocation: row)
        guard storyIndex >= 0,
              storyIndex < storiesCollection.activeFeedStories.count,
              let dict = storiesCollection.activeFeedStories[storyIndex] as? [AnyHashable: Any] else {
            return
        }
        appDelegate.activeStory = dict
        if let hash = dict["story_hash"] as? String {
            loadedStoryHashes.append(hash)
        }
    }
}

@MainActor private final class InlineListTestPagesViewController: StoryPagesViewController {
    var updatePageCallCount = 0
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1000)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidDisappear(_ animated: Bool) {}
    override func viewDidLayoutSubviews() {}
    override func updateStoryTitleNavigationButtons() {}
    override func updatePage(withActiveStory location: Int, updateFeedDetail: Bool) {
        updatePageCallCount += 1
    }
}

@MainActor private final class InlineListTestStoryPage: StoryDetailViewController {
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1000)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
}

@MainActor private final class InlineListNoopInteraction: FeedDetailInteraction {
    var hasNoMoreStories: Bool { true }
    var isPremiumRestriction: Bool { false }
    var isMarkReadOnScroll: Bool { false }
    func pullToRefresh() {}
    func tapped(dash: DashList) {}
    func visible(story: Story) {}
    func tapped(story: Story, in dash: DashList?) {}
    func changeDashboard(dash: DashList) {}
    func addFirstDashboard() {}
    func addDashboard(before: Bool, dash: DashList) {}
    func reloadOneDash(with dash: DashList) {}
    func reading(story: Story) {}
    func read(story: Story) {}
    func unread(story: Story) {}
    func hid(story: Story) {}
    func scrolled(story: Story, offset: CGFloat?) {}
    func openPremiumDialog() {}
}
