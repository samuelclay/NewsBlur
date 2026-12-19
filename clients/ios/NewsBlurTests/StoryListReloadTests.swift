import XCTest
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
