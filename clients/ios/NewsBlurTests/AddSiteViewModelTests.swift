import XCTest
import UIKit
import SwiftUI

@testable import NewsBlur

final class Test_DiscoverStoryPreview: XCTestCase {
    func test_titleDecodesEntitiesAndRemovesInlineMarkup() throws {
        let story = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:example",
            "story_title": "A &amp; <strong>B</strong>: &lt;code&gt; &#39;ready&#39;"
        ]))
        XCTAssertEqual(story.id, "42:example")
        XCTAssertEqual(story.title, "A & B: <code> 'ready'")
    }

    func test_excerptSeparatesParagraphsAndLineBreaksAndDecodesEntities() throws {
        let story = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:example",
            "story_content": "<p>First &amp; <strong>second</strong>.</p><p>Third&nbsp;line<br>Fourth line.</p>"
        ]))
        XCTAssertEqual(story.excerpt, "First & second. Third line Fourth line.")
    }

    func test_excerptOmitsScriptsStylesAndComments() throws {
        let story = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:example",
            "story_content": "<STYLE>.hidden { color: red; }</STYLE><script>window.secret = 'hidden';</script><!-- hidden comment --><p>Visible body.</p>"
        ]))
        XCTAssertEqual(story.excerpt, "Visible body.")
    }

    func test_titleAndExcerptPreserveRawMathComparisons() throws {
        let story = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:math", "story_title": "1 < 2 &amp; 3 > 2",
            "story_content": "<p>Values satisfy 1 < 2 &amp; 3 > 2.</p>"
        ]))
        XCTAssertEqual(story.title, "1 < 2 & 3 > 2")
        XCTAssertEqual(story.excerpt, "Values satisfy 1 < 2 & 3 > 2.")

        // AddSiteViewModelTests.swift: only a "<" that could open a tag (a letter, "/", "!" or "?") starts one, as in
        // describe_feeds_view.js stored_text, so a comparison glued to its operands keeps the rest of the title.
        XCTAssertEqual(DiscoverStory.previewText(from: "Why x<=y matters"), "Why x<=y matters")
        XCTAssertEqual(DiscoverStory.previewText(from: "Why <em>x</em><=y matters"), "Why x<=y matters")
    }

    func test_missingAndImageOnlyContentHaveNoExcerpt() throws {
        for content in [nil, "", "<p><img src='https://example.com/photo.jpg' alt='Photo'></p>"] as [String?] {
            var dictionary: [String: Any] = ["story_hash": "42:example"]
            dictionary["story_content"] = content
            let story = try XCTUnwrap(DiscoverStory(dict: dictionary))
            XCTAssertEqual(story.excerpt, "")
        }
    }

    func test_excerptBoundsLongArticlesAndOmitsIncompleteScripts() throws {
        let longStory = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:long",
            "story_content": "<p>" + String(repeating: "x", count: 20_000) + "</p>"
        ]))
        XCTAssertEqual(longStory.excerpt, String(repeating: "x", count: 500))

        let scriptStory = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:script",
            "story_content": "<script>" + String(repeating: "hidden", count: 3_000)
        ]))
        XCTAssertEqual(scriptStory.excerpt, "")
    }

    func test_popularAndTrendingFeedsPreserveStoryContentExcerpts() {
        let stories: [[String: Any]] = [[
            "story_hash": "42:example", "story_title": "Example", "story_content": "<p>Actual article text.</p>"
        ]]
        let popular = DiscoverPopularFeed(feedId: "42", feedDict: [:], storiesArray: stories)
        let trending = DiscoverPopularFeed(feedId: "42", feedDict: [:], storiesArray: stories)
        XCTAssertEqual(popular.stories.first?.excerpt, "Actual article text.")
        XCTAssertEqual(trending.stories.first?.excerpt, "Actual article text.")
    }

    func test_storyParsesTagsAndTimestampFromNumberStringOrDate() throws {
        let numeric = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:num",
            "story_timestamp": 1_750_000_123,
            "story_tags": ["  Swift ", "", "   ", 99, "iOS"],
        ]))
        XCTAssertEqual(numeric.timestamp, 1_750_000_123)
        XCTAssertEqual(numeric.tags, ["Swift", "iOS"])

        let stringStamp = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:str",
            "story_timestamp": " 1750000456 ",
        ]))
        XCTAssertEqual(stringStamp.timestamp, 1_750_000_456)

        let fromDate = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "42:date",
            "story_date": "2026-01-15 12:30:00",
        ]))
        XCTAssertEqual(fromDate.timestamp, 1_768_480_200)

        let undated = try XCTUnwrap(DiscoverStory(dict: ["story_hash": "42:none"]))
        XCTAssertEqual(undated.timestamp, 0)
        XCTAssertEqual(undated.tags, [])
    }

    func test_feedColorBarParsingFallsBackWithoutTurningInvalidHexBlack() {
        let colorOnly = StoryTitleRowConfiguration.feedColors(from: ["favicon_color": "#2E7D32"])
        XCTAssertEqual(colorOnly.bar, WindowLightSheetPalette.uiColor(hex: 0x2E7D32))
        XCTAssertEqual(colorOnly.topBorder, WindowLightSheetPalette.uiColor(hex: 0x2E7D32))

        let both = StoryTitleRowConfiguration.feedColors(from: [
            "favicon_fade": "AABBCC",
            "favicon_color": "#112233",
        ])
        XCTAssertEqual(both.bar, WindowLightSheetPalette.uiColor(hex: 0xAABBCC))
        XCTAssertEqual(both.topBorder, WindowLightSheetPalette.uiColor(hex: 0x112233))

        let invalid = StoryTitleRowConfiguration.feedColors(from: [
            "favicon_fade": "",
            "favicon_color": "not-hex",
        ])
        XCTAssertEqual(invalid.bar, WindowLightSheetPalette.uiColor(hex: 0x707070))
        XCTAssertEqual(invalid.topBorder, WindowLightSheetPalette.uiColor(hex: 0x505050))
    }

    @MainActor
    func test_imageURLNormalizationUpgradesProtocolRelativeAndRejectsInvalidSchemes() {
        XCTAssertEqual(
            DiscoverStoryImageCache.normalizedImageURL(from: " //cdn.example.com/pic.jpg ")?.absoluteString,
            "https://cdn.example.com/pic.jpg"
        )
        XCTAssertEqual(
            DiscoverStoryImageCache.normalizedImageURL(from: "http://example.com/a.png")?.absoluteString,
            "http://example.com/a.png"
        )
        XCTAssertNil(DiscoverStoryImageCache.normalizedImageURL(from: ""))
        XCTAssertNil(DiscoverStoryImageCache.normalizedImageURL(from: "javascript:alert(1)"))
        XCTAssertNil(DiscoverStoryImageCache.normalizedImageURL(from: "data:image/png;base64,abc"))
        XCTAssertNil(DiscoverStoryImageCache.normalizedImageURL(from: "https://"))
    }

    @MainActor
    func test_replacingARenderedStoryRowReleasesItsCell() {
        weak var discardedCell: FeedDetailTableCell?
        autoreleasepool {
            let host = DiscoverStoryRowHostView(frame: CGRect(x: 0, y: 0, width: 340, height: 96))
            host.cell.storyTitle = "A slower start with fruit and granola"
            host.layoutIfNeeded()
            _ = UIGraphicsImageRenderer(bounds: host.bounds).image { context in
                host.layer.render(in: context.cgContext)
            }
            discardedCell = host.cell
        }
        XCTAssertNil(discardedCell)
    }

    @MainActor
    func test_embeddedRowConfigurationMeasuresAllLayoutsAndRendersDirectImageAndSurface() throws {
        let defaults = UserDefaults.standard
        let keys = ["st_row", "story_list_preview_text_size", "story_list_preview_images_size", "st_time", "st_dot", "st_bar"]
        let saved = Dictionary(uniqueKeysWithValues: keys.map { ($0, defaults.object(forKey: $0)) })
        defer {
            for (key, value) in saved {
                if let value { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        defaults.set("medium", forKey: "story_list_preview_text_size")
        defaults.set("large_right", forKey: "story_list_preview_images_size")
        defaults.set("on", forKey: "st_time")
        defaults.set("on", forKey: "st_dot")
        defaults.set("inset", forKey: "st_bar")

        let cache = StoryTextLayoutCache()
        func makeConfig(
            excerpt: String = "Preview text describing the article in detail.",
            timestamp: Int = 1_750_000_123,
            tags: [String] = ["Design"],
            textSizeOverride: FeedDetailTextSize? = nil,
            expectsImage: Bool = true,
            image: UIImage? = nil,
            isLast: Bool = false
        ) -> StoryTitleRowConfiguration {
            StoryTitleRowConfiguration(
                storyID: "42:story",
                title: "A realistic headline inside a Discover feed card",
                excerpt: excerpt,
                authors: "\"Jane Reporter\"",
                timestamp: timestamp,
                tags: tags,
                siteTitle: "Example Journal",
                rawFeedDict: ["feed_title": "Example Journal", "favicon_color": "#336699"],
                storyIndex: 1,
                textSizeOverride: textSizeOverride,
                expectsImage: expectsImage,
                storyImage: image,
                siteFavicon: nil,
                isSelected: false,
                isLast: isLast,
                minHeight: textSizeOverride == .titleOnly ? 36 : 44,
                appearanceRevision: 1,
                layoutCache: cache
            )
        }

        for option in ReaderAppearance.rowLayouts {
            defaults.set(option.value, forKey: "st_row")
            let height = makeConfig().measuredHeight(forWidth: 340)
            XCTAssertTrue(height.isFinite && height >= 44, "Layout \(option.value) produced invalid height \(height)")
        }

        // Banner/timeline/front must drop image height when download fails (expectsImage = false).
        for layout in ["banner", "timeline", "front"] {
            defaults.set(layout, forKey: "st_row")
            let withImage = makeConfig(expectsImage: true).measuredHeight(forWidth: 340)
            let withoutImage = makeConfig(expectsImage: false).measuredHeight(forWidth: 340)
            XCTAssertGreaterThan(withImage, withoutImage, "Layout \(layout) should shrink when expectsImage becomes false")
        }

        // Section layout adds kicker height when story tags are present in single-feed mode.
        defaults.set("section", forKey: "st_row")
        XCTAssertGreaterThan(
            makeConfig(tags: ["Engineering"], expectsImage: false).measuredHeight(forWidth: 340),
            makeConfig(tags: [], expectsImage: false).measuredHeight(forWidth: 340)
        )

        // Single-feed invariants: isRiverOrSocial = false, empty preview -> nil, no storyHash when !expectsImage.
        defaults.set("standard", forKey: "st_row")
        let host = DiscoverStoryRowHostView(frame: CGRect(x: 0, y: 0, width: 340, height: 96))
        XCTAssertFalse(host.isUserInteractionEnabled)
        XCTAssertFalse(host.cell.shouldDrag)
        let headlineConfig = makeConfig(excerpt: "", timestamp: 0, tags: [], textSizeOverride: .titleOnly, expectsImage: false, isLast: true)
        headlineConfig.apply(to: host.cell)
        XCTAssertFalse(host.cell.isRiverOrSocial)
        XCTAssertNil(host.cell.storyContent)
        XCTAssertNil(host.cell.storyHash)
        XCTAssertEqual(host.cell.storyDate, "")
        XCTAssertEqual(host.cell.storyAuthor, "Jane Reporter")
        XCTAssertTrue(host.cell.hidesRowSeparator)

        // Direct cell.storyImage and custom rowBackgroundColor render without touching appDelegate cache.
        let redSwatch = UIGraphicsImageRenderer(size: CGSize(width: 40, height: 40)).image { ctx in
            UIColor(red: 0.9, green: 0.1, blue: 0.1, alpha: 1).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 40, height: 40))
        }
        let imageConfig = makeConfig(expectsImage: true, image: redSwatch, isLast: true)
        let renderSize = CGSize(width: 340, height: imageConfig.measuredHeight(forWidth: 340))
        host.frame = CGRect(origin: .zero, size: renderSize)
        imageConfig.apply(to: host.cell)
        host.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let rendered = UIGraphicsImageRenderer(size: renderSize, format: format).image { ctx in
            host.layer.render(in: ctx.cgContext)
        }
        let cg = try XCTUnwrap(rendered.cgImage)
        var pixel = [UInt8](repeating: 0, count: 4)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        let bitmap = try XCTUnwrap(CGContext(
            data: &pixel, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
            space: colorSpace, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ))
        // Sample inside the trailing large_right thumbnail region (80pt wide, flush to trailing edge).
        bitmap.draw(cg, in: CGRect(x: -(renderSize.width - 20), y: -(renderSize.height / 2), width: renderSize.width, height: renderSize.height))
        XCTAssertGreaterThan(pixel[0], 180, "Expected red direct storyImage pixel in trailing thumbnail, got \(pixel)")
        XCTAssertLessThan(pixel[1], 80)

        // hidesRowSeparator suppresses Terminal's dashed bottom rule on the last card row.
        defaults.set("terminal", forKey: "st_row")
        func bottomRuleInk(isLast: Bool) throws -> Int {
            let configuration = makeConfig(expectsImage: false, isLast: isLast)
            let termHeight = configuration.measuredHeight(forWidth: 340)
            let cell = FeedDetailTableCell(style: .default, reuseIdentifier: "TerminalRow")
            cell.frame = CGRect(x: 0, y: 0, width: 340, height: termHeight)
            let surface = UIColor.white
            configuration.apply(to: cell)
            cell.rowBackgroundColor = surface
            cell.layoutIfNeeded()
            let img = UIGraphicsImageRenderer(size: cell.bounds.size, format: format).image { ctx in
                surface.setFill()
                ctx.fill(cell.bounds)
                cell.layer.render(in: ctx.cgContext)
            }
            let imageCG = try XCTUnwrap(img.cgImage)
            var bytes = [UInt8](repeating: 0, count: 340 * 4)
            let rowCtx = try XCTUnwrap(CGContext(
                data: &bytes, width: 340, height: 1, bitsPerComponent: 8, bytesPerRow: 340 * 4,
                space: colorSpace, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
            ))
            rowCtx.draw(imageCG, in: CGRect(x: 0, y: 0, width: 340, height: termHeight))
            return (0..<340).filter { i in
                let offset = i * 4
                return bytes[offset] < 245 || bytes[offset + 1] < 245 || bytes[offset + 2] < 245
            }.count
        }
        XCTAssertGreaterThan(try bottomRuleInk(isLast: false), 50, "Non-last Terminal row should draw dashed bottom rule")
        XCTAssertEqual(try bottomRuleInk(isLast: true), 0, "Last Terminal row inside a card must hide its bottom rule")
    }

    @MainActor
    func test_hostedDiscoverStoryTitleRowKeepsNonZeroHeightInsideButton() throws {
        let feed = DiscoverPopularFeed(
            feedId: "99",
            feedDict: [
                "feed_title": "Axios",
                "feed_address": "https://api.axios.com/feed/",
                "feed_link": "https://www.axios.com/",
                "favicon_color": "3B6FB8",
            ]
        )
        let story = try XCTUnwrap(DiscoverStory(dict: [
            "story_hash": "99:abc",
            "story_title": "Headline spanning inside a card button",
            "story_content": "Preview sentence rendered by FeedDetailTableCell.",
            "story_authors": "Jane Reporter",
            "story_timestamp": 1_765_000_000,
        ]))
        let hosted = UIHostingController(
            rootView: VStack(alignment: .leading, spacing: 0) {
                Button(action: {}) {
                    DiscoverStoryTitleRowView(
                        feed: feed,
                        story: story,
                        index: 1,
                        isSelected: false,
                        isLast: true,
                        appearanceRevision: 0
                    )
                }
                .buttonStyle(.plain)
            }
        )
        let fitted = hosted.sizeThatFits(in: CGSize(width: 358, height: UIView.layoutFittingExpandedSize.height))
        XCTAssertGreaterThanOrEqual(fitted.height, 44, "Embedded FeedDetailTableCell row must not collapse to 0pt inside Button")
    }
}

@MainActor
final class Test_DiscoverPanePresentation: XCTestCase {
    func test_discoveryProvidesInteractivePagesInsteadOfOnlySwitchingAfterSwipes() throws {
        let model = DiscoverSitesViewModel()
        model.searchState.isTrendingLoaded = true
        DiscoverSitesViewController.viewModelFactory = { model }
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        let discovery = DiscoverSitesViewController()
        window.rootViewController = UINavigationController(rootViewController: discovery)
        window.isHidden = false
        defer {
            window.isHidden = true
            DiscoverSitesViewController.viewModelFactory = nil
        }
        window.layoutIfNeeded()
        discovery.view.layoutIfNeeded()

        func descendants(_ view: UIView) -> [UIView] {
            view.subviews.flatMap { [$0] + descendants($0) }
        }
        let pager = try XCTUnwrap(descendants(discovery.view).compactMap { $0 as? UIScrollView }.first {
            $0.isPagingEnabled && $0.bounds.width > 0
        }, "Discovery needs a real pager so adjacent pages follow the finger before release")
        XCTAssertGreaterThan(pager.contentSize.width, pager.bounds.width)
        pager.setContentOffset(CGPoint(x: pager.bounds.width * 0.4, y: 0), animated: false)
        XCTAssertEqual(pager.contentOffset.x, pager.bounds.width * 0.4, accuracy: 1)
        XCTAssertEqual(model.activeTab, .search, "An unfinished drag must not prematurely commit another source")
    }

    func test_tryFeedAppearsUnderDiscoveryWithoutMovingSidebarSections() throws {
        let (app, _, feeds, _) = fixture()
        let folders = ["dashboard", "discover_sites", "daily_briefing", "infrequent", "everything", "Tech"]
        app.dictFoldersArray = NSMutableArray(array: folders)
        app.dictFolders = ["Tech": ["42"]]
        app.dictFeeds = ["42": ["id": 42, "feed_title": "Subscribed site"]]

        app.addTryFeed(toSidebar: ["id": 100, "feed_title": "Preview site"])

        XCTAssertEqual(app.dictFoldersArray as? [String], folders,
                       "Preview must preserve the fixed Dashboard, Discover, Briefing, Infrequent, and All Stories sections")
        XCTAssertEqual(app.dictFolders["discover_sites"] as? [String], ["100"])
        XCTAssertEqual(feeds.currentRowAtIndexPath, IndexPath(row: 0, section: 1))
        XCTAssertEqual(feeds.tableView(UITableView(), numberOfRowsInSection: 1), 1)

        app.addTryFeed(toSidebar: ["id": 101, "feed_title": "Another preview"])
        XCTAssertNil(app.dictFeeds["100"])
        XCTAssertEqual(app.dictFolders["discover_sites"] as? [String], ["101"])
        XCTAssertEqual(app.dictFoldersArray as? [String], folders)

        app.removeTryFeedFromSidebar()
        XCTAssertNil(app.dictFeeds["101"])
        XCTAssertNil(app.dictFolders["discover_sites"])
        XCTAssertEqual(app.dictFolders["Tech"] as? [String], ["42"])
        XCTAssertEqual(app.dictFoldersArray as? [String], folders)

        app.addTryFeed(toSidebar: ["id": 42, "feed_title": "Subscribed site"])
        XCTAssertEqual(app.dictFolders["discover_sites"] as? [String], ["42"])
        app.removeTryFeedFromSidebar()
        XCTAssertNotNil(app.dictFeeds["42"], "Leaving a subscribed preview must preserve the subscription")
        XCTAssertEqual(app.dictFolders["Tech"] as? [String], ["42"])
        XCTAssertNil(feeds.currentRowAtIndexPath)
        XCTAssertEqual(feeds.currentSection, 1)
    }

    func test_sidebarDiscoverySelectionReturnsToTheRetainedPageAfterPreview() throws {
        let (app, detail, _, _) = fixture()
        app.openDiscoverSitesView()
        let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
        detail.beginDiscoverPreview()

        app.openDiscoverSitesView()

        XCTAssertTrue(detail.isDiscoverSitesVisible)
        XCTAssertFalse(detail.canReturnToDiscoverSites)
        XCTAssertTrue(descendants(of: detail).contains { $0 === discovery },
                      "The sidebar must return to the same discovery page and its scroll position")
    }

    func test_previewSidebarRowKeepsTheReaderAndRetainedDiscoveryPage() throws {
        for startsInDiscovery in [false, true] {
            let app = DiscoverySidebarSelectionTestApp()
            let (_, detail, feeds, _) = fixture(app: app, feeds: DiscoverySidebarSelectionTestFeeds())
            app.dictFeeds = ["100": ["id": 100, "feed_title": "Preview site"]]
            app.dictFolders = ["discover_sites": ["100"]]
            app.tryFeedFeedId = "100"
            app.isTryFeedView = true
            app.openDiscoverSitesView()
            let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
            detail.beginDiscoverPreview()
            if startsInDiscovery { detail.returnToDiscoverSites() }
            app.storiesCollection.activeFeed = ["id": 100, "feed_title": "Preview site"]
            app.storiesCollection.activeFeedStories = [["story_hash": "100:selected", "story_title": "Selected story"]]
            app.activeStory = ["story_hash": "100:selected", "story_title": "Selected story"]

            let row = IndexPath(row: 0, section: 1)
            feeds.tableView(UITableView(), didSelectRowAt: row)

            XCTAssertTrue(detail.canReturnToDiscoverSites, "Tapping the preview row must preserve its Discover return path")
            XCTAssertFalse(detail.isDiscoverSitesVisible)
            XCTAssertEqual(feeds.currentRowAtIndexPath, row)
            XCTAssertEqual(app.storiesCollection.activeFeedStories?.count, 1, "Returning to an existing preview must retain its loaded titles")
            XCTAssertEqual(app.activeStory?["story_hash"] as? String, "100:selected")
            XCTAssertEqual(app.ordinaryFeedSelections, 0, "A preview row must not restart ordinary feed navigation")
            detail.returnToDiscoverSites()
            XCTAssertTrue(descendants(of: detail).contains { $0 === discovery })
        }
    }

    func test_openingDiscoveryAfterCompactBackStartsANewPage() throws {
        let (app, detail, feeds, navigation) = fixture()
        detail.compactLayout = true
        app.openDiscoverSitesView()
        let previousDiscovery = try XCTUnwrap(navigation.topViewController)
        detail.beginDiscoverPreview()
        navigation.pushViewController(UIViewController(), animated: false)
        navigation.popToRootViewController(animated: false)

        app.openDiscoverSitesView()

        XCTAssertTrue(navigation.viewControllers.first === feeds)
        XCTAssertTrue(navigation.topViewController is DiscoverSitesViewController)
        XCTAssertFalse(navigation.topViewController === previousDiscovery)
    }

    func test_subscriptionRowForThePreviewedFeedStillLeavesDiscovery() {
        let app = DiscoverySidebarSelectionTestApp()
        let (_, detail, feeds, _) = fixture(app: app, feeds: DiscoverySidebarSelectionTestFeeds())
        app.dictFeeds = ["100": ["id": 100, "feed_title": "Subscribed site"]]
        app.dictFolders = ["discover_sites": ["100"], "everything": ["100"]]
        app.tryFeedFeedId = "100"
        app.openDiscoverSitesView()
        detail.beginDiscoverPreview()

        feeds.tableView(UITableView(), didSelectRowAt: IndexPath(row: 0, section: 2))

        XCTAssertFalse(detail.canReturnToDiscoverSites)
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        XCTAssertEqual(app.ordinaryFeedSelections, 1)
    }

    func test_discoveryPreviewRestoresHiddenThreeColumnTitlesAtTheExistingWidth() throws {
        let (app, detail, _, _) = fixture()
        let titles = UIView(frame: CGRect(x: 0, y: 0, width: 320, height: 820))
        let divider = UIView(frame: CGRect(x: 320, y: 0, width: 1, height: 820))
        detail.view.addSubview(titles)
        detail.view.addSubview(divider)
        detail.leftContainerView = titles
        detail.verticalDividerView = divider
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor,
                                                       constant: detail.verticalDividerPosition)
        detail.view.addConstraint(leading)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.feedDetailViewController = DiscoveryPreviewTestFeedDetail()
        app.splitViewController = SplitViewController(style: .tripleColumn)

        // AddSiteViewModelTests.swift reproduces the retained hidden reader containers after leaving Dashboard.
        titles.isHidden = true
        divider.isHidden = true
        app.openDiscoverSitesView()
        detail.beginDiscoverPreview()
        UIView.performWithoutAnimation { detail.dismissFullscreenSidebarOverlayAfterFeedSelection() }

        XCTAssertTrue(detail.canReturnToDiscoverSites)
        XCTAssertFalse(titles.isHidden, "Trying a site must reveal the existing story-title column")
        XCTAssertEqual(titles.alpha, 1)
        XCTAssertFalse(divider.isHidden)
        XCTAssertEqual(divider.alpha, 1)
        XCTAssertEqual(leading.constant, detail.verticalDividerPosition)
    }

    func test_dashboardModuleLoadDoesNotRevealAnEmptyStoryTitleColumn() {
        let (app, detail, _, _) = fixture()
        let titles = UIView(frame: CGRect(x: 0, y: 0, width: 320, height: 820))
        let divider = UIView(frame: CGRect(x: 0, y: 0, width: 1, height: 820))
        detail.view.addSubview(titles)
        detail.view.addSubview(divider)
        detail.leftContainerView = titles
        detail.verticalDividerView = divider
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: -13)
        detail.view.addConstraint(leading)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.feedDetailViewController = DiscoveryPreviewTestFeedDetail()
        app.splitViewController = SplitViewController(style: .tripleColumn)
        detail.storyTitlesInDashboard = true
        titles.isHidden = true
        divider.isHidden = true

        // AddSiteViewModelTests.swift exercises the selection hook also called by background dashboard module loads.
        UIView.performWithoutAnimation { detail.dismissFullscreenSidebarOverlayAfterFeedSelection() }
        // DetailViewController.swift receives another layout pass when the dashboard's loaded modules resize.
        UIView.performWithoutAnimation { detail.viewDidLayoutSubviews() }

        XCTAssertTrue(titles.isHidden, "Dashboard modules own their titles; a standalone column must remain hidden")
        XCTAssertTrue(divider.isHidden)
        XCTAssertEqual(leading.constant, -13, "Loading a dashboard module must preserve the dashboard's full width")

        leading.constant = -13
        detail.viewWillTransition(to: CGSize(width: 1024, height: 820), with: DashboardResizeCoordinator())
        XCTAssertEqual(leading.constant, -13, "Resizing Dashboard must not restore the remembered reader column width")

        detail.storyTitlesInDashboard = false
        UIView.performWithoutAnimation { detail.dismissFullscreenSidebarOverlayAfterFeedSelection() }

        XCTAssertFalse(titles.isHidden, "Selecting a source after Dashboard must restore its story column")
        XCTAssertFalse(divider.isHidden)
        XCTAssertEqual(leading.constant, detail.verticalDividerPosition)
        withExtendedLifetime(app) {}
    }

    func test_dashboardNavigationTitleDoesNotFollowBackgroundModuleSelection() throws {
        let (app, detail, _, _) = fixture()
        detail.storyTitlesInDashboard = true
        app.storiesCollection.isRiverView = true
        app.storiesCollection.activeFolder = "dashboard"
        let dashboardTitle = try XCTUnwrap((app.makeFeedTitle(nil) as? UILabel)?.text)

        // AddSiteViewModelTests.swift models successive folder, social, and feed modules sharing the active collection.
        app.storiesCollection.activeFolder = "infrequent"
        XCTAssertEqual((app.makeFeedTitle(nil) as? UILabel)?.text, dashboardTitle)
        app.storiesCollection.isSocialRiverView = true
        app.storiesCollection.activeFolder = "river_global"
        XCTAssertEqual((app.makeFeedTitle(nil) as? UILabel)?.text, dashboardTitle)
        app.storiesCollection.isSocialRiverView = false
        app.storiesCollection.isRiverView = false
        app.storiesCollection.activeFolder = nil
        let feed: [AnyHashable: Any] = ["id": 42, "feed_title": "Subscribed site"]
        XCTAssertEqual((app.makeFeedTitle(feed) as? UILabel)?.text, dashboardTitle)

        detail.storyTitlesInDashboard = false
        let feedTitle = try XCTUnwrap((app.makeFeedTitle(feed) as? UILabel)?.text)
        XCTAssertNotEqual(feedTitle, dashboardTitle, "An explicit selection must show the selected source again")
        withExtendedLifetime(app) {}
    }

    func test_dashboardSidebarButtonOpensFeedsAndReaderSidebarStillRevealsTitles() throws {
        let (app, detail, _, _) = fixture()
        let titles = UIView()
        let divider = UIView()
        detail.view.addSubview(titles)
        detail.view.addSubview(divider)
        detail.leftContainerView = titles
        detail.verticalDividerView = divider
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: -13)
        detail.view.addConstraint(leading)
        detail.verticalDividerViewLeadingConstraint = leading
        titles.isHidden = true
        divider.isHidden = true
        detail.storyTitlesInDashboard = true
        let split = DashboardSidebarTestSplit(style: .tripleColumn)
        app.splitViewController = split
        let stories = DashboardSidebarTestFeedDetail()
        stories.fixtureApp = app
        stories.appDelegate = app
        stories.settingsBarButton = UIBarButtonItem(title: "Settings", style: .plain, target: nil, action: nil)
        detail.feedDetailViewController = stories

        func tapSidebar() throws {
            stories.updateSidebarButton(for: .secondaryOnly)
            let button = try XCTUnwrap(detail.feedDetailNavigationItem.leftBarButtonItems?.first)
            let action = try XCTUnwrap(button.action)
            UIView.performWithoutAnimation {
                UIApplication.shared.sendAction(action, to: button.target, from: button, for: nil)
            }
        }

        // AddSiteViewModelTests.swift dispatches the actual toolbar action instead of invoking the intended destination directly.
        try tapSidebar()
        XCTAssertEqual(split.shownColumns, [.primary], "Dashboard's Sidebar must open feeds instead of its nonexistent title column")
        XCTAssertEqual(leading.constant, -13)

        detail.storyTitlesInDashboard = false
        leading.constant = 0
        try tapSidebar()
        XCTAssertEqual(split.shownColumns, [.primary], "A collapsed reader must reveal its story titles before opening feeds")
        XCTAssertFalse(titles.isHidden)
        XCTAssertEqual(leading.constant, detail.verticalDividerPosition)
        withExtendedLifetime(app) {}
    }

    func test_discoveryStatusBackgroundCoversNavigationSafeAreaAcrossThemesAndSizes() throws {
        let (app, detail, _, _) = fixture()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        let navigation = UINavigationController(rootViewController: detail)
        navigation.additionalSafeAreaInsets.top = 32
        navigation.view.backgroundColor = .white
        window.rootViewController = navigation
        window.isHidden = false
        let theme = ThemeManager.shared.theme
        defer {
            detail.dismissDiscoverSites()
            ThemeManager.shared.theme = theme
            window.isHidden = true
            withExtendedLifetime(app) {}
        }

        detail.showDiscoverSites(DiscoveryStatusTestController())
        let background = try XCTUnwrap(navigation.view.subviews.first {
            $0.accessibilityIdentifier == "discover-status-bar-background"
        })
        XCTAssertFalse(background.isUserInteractionEnabled)

        // AddSiteViewModelTests.swift uses a live navigation window, including UIKit's own status-area wrappers.
        for theme in ["light", "sepia", "medium", "dark"] {
            ThemeManager.shared.theme = theme
            detail.updateTheme()
            for size in [CGSize(width: 880, height: 820), CGSize(width: 640, height: 1024)] {
                navigation.view.bounds.size = size
                navigation.view.setNeedsLayout()
                navigation.view.layoutIfNeeded()
                detail.viewDidLayoutSubviews()
                XCTAssertGreaterThan(background.bounds.height, 0)
                XCTAssertEqual(background.frame.minY, 0, accuracy: 0.5)
                XCTAssertEqual(background.frame.width, navigation.view.bounds.width, accuracy: 0.5)
                XCTAssertEqual(background.frame.maxY, navigation.view.safeAreaLayoutGuide.layoutFrame.minY, accuracy: 0.5)
                XCTAssertTrue(navigation.view.subviews.last === background,
                              "The status fill must cover navigation wrapper views, not just color their parent")
                let discoveryNavigation = try XCTUnwrap(detail.children.first as? UINavigationController)
                XCTAssertEqual(background.backgroundColor, discoveryNavigation.navigationBar.backgroundColor)
            }
        }

        detail.beginDiscoverPreview()
        XCTAssertNil(background.superview)
        XCTAssertEqual(navigation.view.backgroundColor, UIColor.white)
    }

    func test_livePadDiscoveryFillsContentAndKeepsSidebarSelection() async throws {
        // AddSiteViewModelTests.swift exercises the signed Alpha app without replacing its account or preferences.
#if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on a connected iPad with NewsBlur Alpha")
#else
        guard UIDevice.current.userInterfaceIdiom == .pad,
              Bundle.main.bundleIdentifier == "com.newsblur.NB-Alpha" else {
            throw XCTSkip("Requires NewsBlur Alpha on iPad")
        }
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        for _ in 0..<100 {
            if app.feedsNavigationController?.viewIfLoaded?.window != nil,
               app.dictFoldersArray?.contains("discover_sites") == true { break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        let detail = try XCTUnwrap(app.detailViewController)
        XCTAssertFalse(detail.isPhoneOrCompact)
        let feeds = try XCTUnwrap(app.feedsViewController)
        let section = try XCTUnwrap(app.dictFoldersArray?.index(of: "discover_sites"))
        XCTAssertNotEqual(section, NSNotFound)
        feeds.didSelectSectionHeader(withTag: section)
        try await Task.sleep(nanoseconds: 1_000_000_000)
        XCTAssertTrue(app.feedsNavigationController.topViewController === feeds)
        XCTAssertEqual(feeds.currentSection, section)
        let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
        let pane = discovery.view.convert(discovery.view.bounds, to: detail.view)
        XCTAssertEqual(pane.width, detail.view.bounds.width, accuracy: 1)
        detail.beginDiscoverPreview()
        detail.addDiscoverPreviewBackButton()
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        XCTAssertTrue(detail.feedDetailNavigationItem.leftBarButtonItems?.contains {
            $0.accessibilityIdentifier == "discover-preview-back"
        } == true)
        detail.returnToDiscoverSites()
        XCTAssertTrue(descendants(of: detail).contains { $0 === discovery })
        let everything = try XCTUnwrap(app.dictFoldersArray?.index(of: "everything"))
        XCTAssertNotEqual(everything, NSNotFound)
        feeds.didSelectSectionHeader(withTag: everything)
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        XCTAssertFalse(detail.canReturnToDiscoverSites)
        feeds.didSelectSectionHeader(withTag: section)
        try await Task.sleep(nanoseconds: 3_000_000_000)
        XCTAssertTrue(detail.isDiscoverSitesVisible)
        XCTAssertEqual(feeds.currentSection, section)
        let window = try XCTUnwrap(detail.view.window)
        let screenshot = UIGraphicsImageRenderer(bounds: window.bounds).image { _ in
            window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
        }
        let attachment = XCTAttachment(image: screenshot)
        attachment.name = "claypad-discovery-full-content-pane"
        attachment.lifetime = .keepAlways
        add(attachment)
#endif
    }

    func test_regularDiscoveryLeavesFeedsVisibleAndOccupiesTheContentPane() throws {
        let (app, detail, feeds, navigation) = fixture()
        app.openDiscoverSitesView()

        XCTAssertTrue(navigation.topViewController === feeds,
                      "Add + Discover Sites must leave the feed sidebar visible on iPad")
        let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
        detail.view.layoutIfNeeded()
        XCTAssertEqual(discovery.view.convert(discovery.view.bounds, to: detail.view).width,
                       detail.view.bounds.width, accuracy: 1,
                       "Discovery must cover both story titles and story detail")
    }

    func test_compactDiscoveryStillPushesOntoTheFeedNavigationStack() throws {
        let (app, detail, feeds, navigation) = fixture()
        detail.compactLayout = true
        app.openDiscoverSitesView()
        XCTAssertTrue(navigation.viewControllers.first === feeds)
        XCTAssertTrue(navigation.topViewController is DiscoverSitesViewController)
        XCTAssertFalse(descendants(of: detail).contains { $0 is DiscoverSitesViewController })
    }

    func test_previewReturnRetainsDiscoveryAndRestoresTheReaderVisibilityOnExit() throws {
        let (app, detail, feeds, _) = fixture()
        let titles = UIView()
        let article = UIView()
        let hiddenDivider = UIView()
        hiddenDivider.isHidden = true
        [titles, article, hiddenDivider].forEach { detail.view.addSubview($0) }
        app.openDiscoverSitesView()
        let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
        XCTAssertTrue(titles.isHidden && article.isHidden)
        XCTAssertEqual(feeds.currentSection, 1)

        detail.beginDiscoverPreview()
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        XCTAssertTrue(detail.canReturnToDiscoverSites)
        XCTAssertTrue(detail.feedDetailNavigationItem.leftBarButtonItems?.contains {
            $0.accessibilityIdentifier == "discover-preview-back"
        } == true)
        XCTAssertFalse(titles.isHidden || article.isHidden)
        XCTAssertTrue(hiddenDivider.isHidden)

        detail.returnToDiscoverSites()
        XCTAssertTrue(detail.isDiscoverSitesVisible)
        XCTAssertTrue(descendants(of: detail).contains { $0 === discovery })
        XCTAssertTrue(titles.isHidden && article.isHidden)

        detail.dismissDiscoverSites()
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        XCTAssertFalse(detail.canReturnToDiscoverSites)
        XCTAssertFalse(titles.isHidden || article.isHidden)
        XCTAssertTrue(hiddenDivider.isHidden)
        XCTAssertNil(discovery.parent)
    }

    func test_resizingDiscoveryDoesNotRestoreStaleReaderAboveIt() throws {
        let (app, detail, feeds, navigation) = fixture()
        app.openDiscoverSitesView()
        let discovery = try XCTUnwrap(descendants(of: detail).first { $0 is DiscoverSitesViewController })
        detail.collapseToSingleColumn()
        detail.restoreCompactNavigationAfterSplitCollapse(showFeed: true, showStory: true)
        XCTAssertTrue(navigation.topViewController === discovery)
        XCTAssertEqual(navigation.viewControllers.count, 2)

        detail.expandToTwoColumns()
        XCTAssertTrue(navigation.topViewController === feeds)
        XCTAssertTrue(descendants(of: detail).contains { $0 === discovery })
        XCTAssertTrue(detail.isDiscoverSitesVisible)
    }

    func test_backToFeedsDoesNotRestoreDismissedDiscoveryAfterResizing() throws {
        for previewWasActive in [false, true] {
            let (app, detail, feeds, navigation) = fixture()
            detail.compactLayout = true
            app.openDiscoverSitesView()
            let discovery = try XCTUnwrap(navigation.topViewController)
            if previewWasActive {
                detail.beginDiscoverPreview()
                navigation.pushViewController(UIViewController(), animated: false)
            }
            // AddSiteViewModelTests.swift uses the same navigation removal as a completed native Back.
            navigation.popToRootViewController(animated: false)
            XCTAssertTrue(navigation.topViewController === feeds)
            XCTAssertFalse(detail.isDiscoverSitesVisible)
            // AddSiteViewModelTests.swift exercises navigation without loading the storyboard reader layout.
            detail.view = nil
            detail.compactLayout = false
            detail.expandToTwoColumns()
            detail.collapseToSingleColumn()
            XCTAssertFalse(navigation.viewControllers.contains { $0 === discovery },
                           "Resizing must not resurrect discovery after Back to feeds, including an abandoned preview")
            XCTAssertFalse(detail.isDiscoverSitesVisible)
            XCTAssertFalse(detail.canReturnToDiscoverSites)
            app.openDiscoverSitesView()
            XCTAssertTrue(detail.isDiscoverSitesVisible)
            XCTAssertTrue(navigation.topViewController is DiscoverSitesViewController)
            XCTAssertFalse(navigation.topViewController === discovery)
        }
    }

    func test_activeDiscoveryPreviewSurvivesExpansionAndCollapse() throws {
        let (app, detail, _, navigation) = fixture()
        detail.compactLayout = true
        app.openDiscoverSitesView()
        let discovery = try XCTUnwrap(navigation.topViewController)
        detail.beginDiscoverPreview()
        navigation.pushViewController(UIViewController(), animated: false)
        // AddSiteViewModelTests.swift isolates retained preview routing from storyboard reader layout.
        detail.view = nil
        detail.compactLayout = false
        detail.expandToTwoColumns()
        XCTAssertTrue(detail.canReturnToDiscoverSites)
        XCTAssertFalse(detail.isDiscoverSitesVisible)
        detail.collapseToSingleColumn()
        XCTAssertTrue(navigation.viewControllers.contains { $0 === discovery })
        XCTAssertTrue(detail.canReturnToDiscoverSites)
        detail.returnToDiscoverSites()
        XCTAssertTrue(navigation.topViewController === discovery)
        XCTAssertFalse(detail.canReturnToDiscoverSites)
    }

    func test_nativeBackToDiscoveryClearsThePreviewReturnState() throws {
        let (app, detail, _, navigation) = fixture()
        detail.compactLayout = true
        app.openDiscoverSitesView()
        let discovery = try XCTUnwrap(navigation.topViewController)
        detail.beginDiscoverPreview()
        XCTAssertTrue(detail.canReturnToDiscoverSites)
        detail.discoverSitesDidAppear(discovery)
        XCTAssertFalse(detail.canReturnToDiscoverSites)
        XCTAssertTrue(detail.isDiscoverSitesVisible)
    }

    private func fixture(app: NewsBlurAppDelegate = NewsBlurAppDelegate(),
                         feeds: FeedsViewController = FeedsViewController()) -> (NewsBlurAppDelegate, DiscoveryPaneTestDetail, FeedsViewController, UINavigationController) {
        let detail = DiscoveryPaneTestDetail()
        let navigation = UINavigationController(rootViewController: feeds)
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.storiesCollection = StoriesCollection()
        app.dictFoldersArray = ["dashboard", "discover_sites", "everything"]
        detail.appDelegate = app
        feeds.appDelegate = app
        detail.loadViewIfNeeded()
        return (app, detail, feeds, navigation)
    }

    private func descendants(of controller: UIViewController) -> [UIViewController] {
        controller.children.flatMap { [$0] + descendants(of: $0) }
    }
}

@MainActor private final class DashboardResizeCoordinator: NSObject, UIViewControllerTransitionCoordinator {
    let containerView = UIView()
    let isAnimated = false
    let presentationStyle = UIModalPresentationStyle.none
    let initiallyInteractive = false
    let isInterruptible = true
    let isInteractive = false
    let isCancelled = false
    let transitionDuration: TimeInterval = 0
    let percentComplete: CGFloat = 1
    let completionVelocity: CGFloat = 1
    let completionCurve = UIView.AnimationCurve.linear
    let targetTransform = CGAffineTransform.identity

    func animate(alongsideTransition animation: ((UIViewControllerTransitionCoordinatorContext) -> Void)?,
                 completion: ((UIViewControllerTransitionCoordinatorContext) -> Void)? = nil) -> Bool {
        animation?(self)
        completion?(self)
        return true
    }
    func animateAlongsideTransition(in view: UIView?, animation: ((UIViewControllerTransitionCoordinatorContext) -> Void)?,
                                    completion: ((UIViewControllerTransitionCoordinatorContext) -> Void)? = nil) -> Bool {
        animate(alongsideTransition: animation, completion: completion)
    }
    func notifyWhenInteractionChanges(_ handler: @escaping (UIViewControllerTransitionCoordinatorContext) -> Void) {}
    func notifyWhenInteractionEnds(_ handler: @escaping (UIViewControllerTransitionCoordinatorContext) -> Void) {}
    func viewController(forKey key: UITransitionContextViewControllerKey) -> UIViewController? { nil }
    func view(forKey key: UITransitionContextViewKey) -> UIView? { nil }
}

@MainActor private final class DashboardSidebarTestSplit: SplitViewController {
    var shownColumns: [UISplitViewController.Column] = []
    override var displayMode: UISplitViewController.DisplayMode { .secondaryOnly }
    override func show(_ column: UISplitViewController.Column) { shownColumns.append(column) }
}

@MainActor private final class DashboardSidebarTestFeedDetail: FeedDetailViewController {
    var fixtureApp: NewsBlurAppDelegate?
    override var appDelegate: NewsBlurAppDelegate! {
        get { super.appDelegate }
        set { super.appDelegate = fixtureApp ?? newValue }
    }
    override func loadView() { view = UIView() }
    override func viewDidLoad() {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class DiscoverySidebarSelectionTestApp: NewsBlurAppDelegate {
    var ordinaryFeedSelections = 0
    override func loadFolder(_ folder: String!, feedID: String!) {
        ordinaryFeedSelections += 1
    }
}

@MainActor private final class DiscoverySidebarSelectionTestFeeds: FeedsViewController {
    override func clearDashboard() {}
}

@MainActor private final class DiscoveryPaneTestDetail: DetailViewController {
    var compactLayout = false
    private var testFeedsWidth: CGFloat = 320
    override var feedsWidth: CGFloat {
        get { testFeedsWidth }
        set { testFeedsWidth = newValue }
    }
    override var isPhoneOrCompact: Bool { compactLayout || isCompact }
    override var behaviorString: String { BehaviorValue.tile }
    override var layout: Layout {
        get { .left }
        set {}
    }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 880, height: 820)) }
    override func viewDidLoad() {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewDidLayoutSubviews() {
        if isDiscoverSitesVisible || leftContainerView != nil { super.viewDidLayoutSubviews() }
    }
}

@MainActor private final class DiscoveryStatusTestController: DiscoverSitesViewController {
    override func loadView() { view = UIView() }
    override func viewDidLoad() {}
}

@MainActor private final class DiscoveryPreviewTestFeedDetail: FeedDetailViewController {
    override func updateSidebarButton(for displayMode: UISplitViewController.DisplayMode) {}
}

@MainActor
final class AddSiteViewModelTests: XCTestCase {
    func test_addSitePresentationStartsAtCompactDetentOnPadAndMediumOnPhone() throws {
        let controller = AddSiteSheetViewController()
        let navigation = UINavigationController(rootViewController: controller)
        navigation.modalPresentationStyle = .pageSheet
        let sheet = try XCTUnwrap(navigation.sheetPresentationController)
        controller.setSheetController(sheet)

        let initial = UIDevice.current.userInterfaceIdiom == .pad
            ? UISheetPresentationController.Detent.Identifier("add-site-compact") : .medium
        XCTAssertEqual(sheet.detents.map(\.identifier), [initial, .large])
        XCTAssertEqual(sheet.selectedDetentIdentifier, initial)
        XCTAssertTrue(sheet.prefersGrabberVisible)
    }

    private final class MockAppEnvironment: AddSiteViewModelAppEnvironment {
        var url: String?
        var dictFoldersArray: Any?
        var allowsFeedLogin = true

        init(url: String?, folders: [String]) {
            self.url = url
            self.dictFoldersArray = folders
        }
    }

    private final class MockURLProtocol: URLProtocol {
        static var requestHandler: ((URLRequest) throws -> (HTTPURLResponse, Data))?

        override class func canInit(with request: URLRequest) -> Bool {
            true
        }

        override class func canonicalRequest(for request: URLRequest) -> URLRequest {
            request
        }

        override func startLoading() {
            guard let handler = Self.requestHandler else {
                client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
                return
            }

            do {
                let (response, data) = try handler(request)
                client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
                client?.urlProtocol(self, didLoad: data)
                client?.urlProtocolDidFinishLoading(self)
            } catch {
                client?.urlProtocol(self, didFailWithError: error)
            }
        }

        override func stopLoading() {}
    }

    override func tearDown() {
        MockURLProtocol.requestHandler = nil
        super.tearDown()
    }

    func test_foldersFiltersSystemFolders() {
        let environment = MockAppEnvironment(
            url: "https://www.newsblur.com",
            folders: ["everything", "saved_stories", "Tech", "Top \u{25B8} iOS"]
        )
        let viewModel = AddSiteViewModel(appEnvironment: environment)

        XCTAssertEqual(viewModel.folders, ["Tech", "Top \u{25B8} iOS"])
        XCTAssertEqual(viewModel.displayFolder, "— Top Level —")
    }

    func test_addSiteMarksSuccessAndBuildsExpectedRequest() async throws {
        let environment = MockAppEnvironment(url: "https://example.com", folders: [])
        let viewModel = AddSiteViewModel(
            appEnvironment: environment,
            session: makeSession()
        )

        MockURLProtocol.requestHandler = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://example.com/reader/add_url")
            XCTAssertEqual(request.httpMethod, "POST")

            let body = try XCTUnwrap(Self.requestBody(for: request))
            let fields = Self.formFields(from: body)
            XCTAssertEqual(fields["folder"], "Tech")
            XCTAssertEqual(fields["url"], "https://example.com/feed")
            XCTAssertEqual(fields["new_folder"], "Swift")

            let response = try XCTUnwrap(
                HTTPURLResponse(url: try XCTUnwrap(request.url), statusCode: 200, httpVersion: nil, headerFields: nil)
            )
            let data = try JSONSerialization.data(withJSONObject: ["code": 1])
            return (response, data)
        }

        viewModel.searchText = "https://example.com/feed"
        viewModel.selectedFolder = "Tech"
        viewModel.showAddFolder = true
        viewModel.newFolderName = "Swift"

        viewModel.addSite()

        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertNil(viewModel.errorMessage)
    }

    func test_challengeRetriesSameURLWithBlankPasswordAndEscapedEmail() async throws {
        let model = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://reader.example", folders: []),
                                     session: makeSession())
        let address = "https://publisher.example/feed?format=atom&tag=a+b"
        model.searchText = address
        model.selectedFolder = "A&B"
        MockURLProtocol.requestHandler = { request in
            let url = try XCTUnwrap(request.url)
            XCTAssertEqual(url.absoluteString, "https://reader.example/reader/add_url")
            let body = try XCTUnwrap(Self.requestBody(for: request))
            let fields = Self.formFields(from: body)
            XCTAssertEqual(fields["url"], address)
            XCTAssertEqual(fields["folder"], "A&B")
            let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil))
            if fields["feed_auth_type"] == nil {
                return (response, Data(#"{"code":-1,"requires_feed_auth":true,"feed_auth_allowed":true}"#.utf8))
            }
            XCTAssertFalse(body.contains(0x2B)) // AddSiteViewModelTests.swift: form decoders treat a raw + as a space.
            XCTAssertEqual(fields["feed_auth_username"], "reader+books@example.com")
            XCTAssertEqual(fields["feed_auth_secret"], "")
            return (response, Data(#"{"code":1,"feed":{"id":42,"is_authenticated_feed":true}}"#.utf8))
        }
        model.addSite()
        await waitUntil { !model.isAdding }
        XCTAssertNotNil(model.loginTarget)
        XCTAssertFalse(model.addedSuccess)
        model.addSite(login: FeedLogin(username: "reader+books@example.com"))
        await waitUntil { !model.isAdding }
        XCTAssertTrue(model.addedSuccess)
    }

    func test_updatePrivateLoginOmitsAddressAndRejectsIncompleteResponse() async throws {
        let model = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://reader.example", folders: []),
                                     session: makeSession())
        model.loginTarget = try XCTUnwrap(FeedLoginTarget(feed: [
            "id": 42, "feed_address": "privatefeed:opaque", "feed_link": "https://publisher.example",
            "is_authenticated_feed": true
        ]))
        MockURLProtocol.requestHandler = { request in
            let fields = Self.formFields(from: try XCTUnwrap(Self.requestBody(for: request)))
            XCTAssertEqual(fields["feed_auth_feed_id"], "42")
            XCTAssertEqual(fields["url"], "")
            XCTAssertEqual(fields["feed_auth_header"], "X-Key")
            XCTAssertEqual(fields["feed_auth_secret"], "a+b&c=d%")
            XCTAssertNil(fields["feed_auth_username"])
            let url = try XCTUnwrap(request.url)
            let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil))
            return (response, Data(#"{"code":1}"#.utf8))
        }
        model.addSite(login: FeedLogin(method: .header, header: "X-Key", secret: "a+b&c=d%"))
        await waitUntil { !model.isAdding }
        XCTAssertFalse(model.addedSuccess)
        XCTAssertNotNil(model.errorMessage)
    }

    func test_feedLoginRefusesCredentialsInURLAndInsecureDestinations() throws {
        let environment = MockAppEnvironment(url: "https://reader.example", folders: [])
        let model = AddSiteViewModel(appEnvironment: environment, session: makeSession())
        model.searchText = "https://reader:password@example.org/feed?link=https://example.com/"
        model.addSite()
        XCTAssertFalse(model.isAdding)
        XCTAssertNotNil(model.errorMessage)
        XCTAssertNil(FeedLoginTarget(address: "http://publisher.example/feed"))
        XCTAssertNil(FeedLoginTarget(address: "https://publisher.example/feed#fragment"))
        let target = try XCTUnwrap(FeedLoginTarget(address: "https://publisher.example/feed"))
        environment.url = "http://reader.example"
        let insecure = AddSiteViewModel(appEnvironment: environment, session: makeSession())
        insecure.loginTarget = target
        insecure.addSite(login: FeedLogin(method: .bearer, secret: "token"))
        XCTAssertFalse(insecure.isAdding)
        XCTAssertNotNil(insecure.errorMessage)
    }

    func test_convertingSubscriptionUsesOriginalAddressAndReturnsNewID() async throws {
        let environment = MockAppEnvironment(url: "https://reader.example", folders: [])
        let model = AddSiteViewModel(appEnvironment: environment, session: makeSession())
        let address = "https://publisher.example/feed?q=one&sort=two"
        model.loginTarget = try XCTUnwrap(FeedLoginTarget(feed: ["id": "42", "feed_address": address]))
        model.searchText = "https://other.example/"
        let login = FeedLogin(method: .cookie, secret: "sid=123; token=ABC+")
        environment.allowsFeedLogin = false
        model.addSite(login: login)
        XCTAssertFalse(model.isAdding)
        XCTAssertNotNil(model.errorMessage)

        environment.allowsFeedLogin = true
        MockURLProtocol.requestHandler = { request in
            let fields = Self.formFields(from: try XCTUnwrap(Self.requestBody(for: request)))
            XCTAssertEqual(fields["feed_auth_feed_id"], "42")
            XCTAssertEqual(fields["url"], address)
            XCTAssertEqual(fields["feed_auth_secret"], "sid=123; token=ABC+")
            XCTAssertFalse(request.value(forHTTPHeaderField: "Cookie")?.contains("sid=123") == true)
            let url = try XCTUnwrap(request.url)
            let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil))
            return (response, Data(#"{"code":1,"new_feed_id":84}"#.utf8))
        }
        model.addSite(login: login)
        await waitUntil { !model.isAdding }
        XCTAssertTrue(model.addedSuccess)
        XCTAssertEqual(model.updatedFeedID, 84)
    }

    func test_addSiteSurfacesServerErrors() async {
        let environment = MockAppEnvironment(url: "https://example.com", folders: [])
        let viewModel = AddSiteViewModel(
            appEnvironment: environment,
            session: makeSession()
        )

        MockURLProtocol.requestHandler = { request in
            let response = try XCTUnwrap(
                HTTPURLResponse(url: try XCTUnwrap(request.url), statusCode: 200, httpVersion: nil, headerFields: nil)
            )
            let data = try JSONSerialization.data(withJSONObject: ["code": -1, "message": "Already subscribed"])
            return (response, data)
        }

        viewModel.searchText = "https://example.com/feed"
        viewModel.addSite()

        await waitUntil { !viewModel.isAdding }
        XCTAssertEqual(viewModel.errorMessage, "Already subscribed")
        XCTAssertFalse(viewModel.addedSuccess)
    }

    /// What reached the server, in order, from the URL loading thread.
    private final class SentRequests: @unchecked Sendable {
        private let lock = NSLock()
        private var sent: [(path: String, fields: [String: String])] = []
        func record(_ path: String, _ fields: [String: String]) { lock.withLock { sent.append((path, fields)) } }
        var all: [(path: String, fields: [String: String])] { lock.withLock { sent } }
        func clear() { lock.withLock { sent = [] } }
    }

    func test_aTeamFolderPickedTakesTheSiteThroughTheTeamsEndpoint_aFolderOfOnesOwnWithItsTitleStaysOnTheirs() async throws {
        let team = TeamFeedList()
        team.update(fromFeedList: ["user_id": 24, "team_folders": [
            "Harbor Dispatch": ["id": 1, "path": ["Harbor Dispatch"], "root": true, "team_id": 7, "team_name": "Harbor Dispatch",
                                "can_edit": true],
            "Harbor Dispatch - City Hall": ["id": 2, "path": ["Harbor Dispatch", "City Hall"], "can_edit": true],
        ]])
        let viewModel = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://example.com", folders: []),
                                         session: makeSession())
        viewModel.teamFeedList = team
        let sent = SentRequests()
        MockURLProtocol.requestHandler = { request in
            let url = try XCTUnwrap(request.url)
            sent.record(url.path, Self.formFields(from: try XCTUnwrap(Self.requestBody(for: request))))
            let answer: [String: Any] = url.path == "/team/folders/create" ? ["code": 1, "folder_id": 31] : ["code": 1, "feed_id": 99]
            let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil))
            return (response, try JSONSerialization.data(withJSONObject: answer))
        }

        viewModel.searchText = "https://example.com/feed?a=1&b=2"
        viewModel.selectedFolder = "Harbor Dispatch \u{25B8} City Hall"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/add_site"])
        XCTAssertEqual(sent.all.last?.fields, ["team_id": "7", "folder_id": "2", "url": "https://example.com/feed?a=1&b=2"])

        // AddSiteViewModelTests.swift: a new folder named inside the team folder is made first, then takes the site.
        sent.clear()
        viewModel.addedSuccess = false
        viewModel.showAddFolder = true
        viewModel.newFolderName = "Zz iOS check"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/create", "/team/folders/add_site"])
        XCTAssertEqual(sent.all.first?.fields, ["team_id": "7", "parent_id": "2", "title": "Zz iOS check"])
        XCTAssertEqual(sent.all.last?.fields["folder_id"], "31")

        // AddSiteViewModelTests.swift: a folder of the person's own titled like the team's goes where it always went.
        sent.clear()
        viewModel.addedSuccess = false
        viewModel.showAddFolder = false
        viewModel.selectedFolder = "City Hall"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/reader/add_url"])
    }

    private func teamWithCityHall() -> TeamFeedList {
        let team = TeamFeedList()
        team.update(fromFeedList: ["user_id": 24, "team_folders": [
            "Harbor Dispatch": ["id": 1, "path": ["Harbor Dispatch"], "root": true, "team_id": 7, "team_name": "Harbor Dispatch",
                                "can_edit": true],
            "Harbor Dispatch - City Hall": ["id": 2, "path": ["Harbor Dispatch", "City Hall"], "can_edit": true],
        ]])
        return team
    }

    private func answering(_ answers: @escaping (String) -> [String: Any], into sent: SentRequests) {
        MockURLProtocol.requestHandler = { request in
            let url = try XCTUnwrap(request.url)
            sent.record(url.path, Self.formFields(from: try XCTUnwrap(Self.requestBody(for: request))))
            let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil))
            return (response, try JSONSerialization.data(withJSONObject: answers(url.path)))
        }
    }

    func test_aTeamFolderTheFeedListDoesNotListYetStaysTheDestination_andOneThatIsGoneIsRefusedNeverAddedAsOnesOwn() async throws {
        // AddSiteViewModelTests.swift: a folder just made from a team folder's menu, before the feed list's reload lands.
        let viewModel = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://example.com", folders: []),
                                         session: makeSession())
        viewModel.teamFeedList = TeamFeedList()
        let sent = SentRequests()
        answering({ _ in ["code": 1, "feed_id": 99] }, into: sent)
        viewModel.pick(TeamAddDestination(teamId: 7, folder: TeamFolderEntry(id: 31, path: ["Harbor Dispatch", "Zz iOS check"])))
        viewModel.searchText = "https://example.com/feed"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/add_site"])
        XCTAssertEqual(sent.all.last?.fields, ["team_id": "7", "folder_id": "31", "url": "https://example.com/feed"])

        sent.clear()
        viewModel.addedSuccess = false
        answering({ _ in ["code": -1, "reason": "not_found", "message": "That team folder or site wasn't found."] }, into: sent)
        viewModel.addSite()
        await waitUntil { !viewModel.isAdding && viewModel.errorMessage != nil }
        XCTAssertEqual(viewModel.errorMessage, "That team folder or site wasn't found.")
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/add_site"], "Nothing goes to the person's own folders")
        XCTAssertFalse(viewModel.addedSuccess)
    }

    func test_aFolderMadeBeforeTheSiteWasRefusedIsKept_soTryingAgainOnlyAddsTheSite() async throws {
        let viewModel = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://example.com", folders: []),
                                         session: makeSession())
        viewModel.teamFeedList = teamWithCityHall()
        let sent = SentRequests()
        answering({ path in path == "/team/folders/create" ? ["code": 1, "folder_id": 31] :
                    ["code": -1, "reason": "site_not_found", "message": "No site there."] }, into: sent)
        viewModel.selectedFolder = "Harbor Dispatch \u{25B8} City Hall"
        viewModel.showAddFolder = true
        viewModel.newFolderName = "Zz iOS check"
        viewModel.searchText = "https://example.com/wrong"
        viewModel.addSite()
        await waitUntil { !viewModel.isAdding && viewModel.errorMessage != nil }
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/create", "/team/folders/add_site"])
        XCTAssertEqual(viewModel.errorMessage, "No site there.")
        XCTAssertFalse(viewModel.showAddFolder)
        XCTAssertEqual(viewModel.teamDestination?.folder.id, 31)

        sent.clear()
        answering({ _ in ["code": 1, "feed_id": 99] }, into: sent)
        viewModel.searchText = "https://example.com/feed"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/team/folders/add_site"])
        XCTAssertEqual(sent.all.last?.fields["folder_id"], "31")
    }

    func test_addSiteOpenedOnItsOwnAfterATeamFolderOpeningThatAddedNothing_addsToOnesOwnFolders() async throws {
        let viewModel = AddSiteViewModel(appEnvironment: MockAppEnvironment(url: "https://example.com", folders: []),
                                         session: makeSession())
        viewModel.teamFeedList = teamWithCityHall()
        let previous = AddSiteSheetViewController.sharedViewModel
        AddSiteSheetViewController.sharedViewModel = viewModel
        defer { AddSiteSheetViewController.sharedViewModel = previous }

        let fromTeamMenu = AddSiteSheetViewController()
        fromTeamMenu.shouldReloadFeedsOnSuccess = false
        fromTeamMenu.initialTeamDestination = TeamAddDestination(
            teamId: 7, folder: TeamFolderEntry(id: 2, path: ["Harbor Dispatch", "City Hall"]))
        fromTeamMenu.loadViewIfNeeded()
        XCTAssertEqual(viewModel.teamDestination?.folder.id, 2)
        // AddSiteViewModelTests.swift: that sheet is closed without adding; Add Site is opened again on its own.
        let plain = AddSiteSheetViewController()
        plain.shouldReloadFeedsOnSuccess = false
        plain.loadViewIfNeeded()
        XCTAssertNil(viewModel.teamDestination)

        let sent = SentRequests()
        answering({ _ in ["code": 1] }, into: sent)
        viewModel.searchText = "https://example.com/feed"
        viewModel.addSite()
        await waitUntil { viewModel.addedSuccess && !viewModel.isAdding }
        XCTAssertEqual(sent.all.map(\.path), ["/reader/add_url"])
    }

    func test_expiredWaitStillChecksCompletedState() async {
        // AddSiteViewModelTests.swift may resume after its deadline when the hosted main actor is busy; completed work must still be observed.
        await waitUntil(timeout: 0) { true }
    }

    private func makeSession() -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [MockURLProtocol.self]
        return URLSession(configuration: configuration)
    }

    private static func requestBody(for request: URLRequest) -> Data? {
        if let body = request.httpBody {
            return body
        }

        guard let stream = request.httpBodyStream else {
            return nil
        }

        stream.open()
        defer { stream.close() }

        let bufferSize = 1024
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: bufferSize)

        while stream.hasBytesAvailable {
            let readCount = stream.read(&buffer, maxLength: bufferSize)
            guard readCount > 0 else { break }
            data.append(buffer, count: readCount)
        }

        return data.isEmpty ? nil : data
    }

    private static func formFields(from body: Data) -> [String: String] {
        let bodyString = String(decoding: body, as: UTF8.self)
        return bodyString
            .split(separator: "&")
            .reduce(into: [:]) { result, pair in
                let components = pair.split(separator: "=", maxSplits: 1).map(String.init)
                guard let key = components.first else { return }
                let value = components.count > 1 ? components[1] : ""
                let decodedValue = value.removingPercentEncoding ?? value
                result[key] = decodedValue
            }
    }

    // AddSiteViewModelTests.swift waits on URLSession and main actor work it doesn't schedule itself,
    // so the default budget is SimulatorTestTiming.realWorkTimeout: GitHub's runners stalled a 5 second wait.
    private func waitUntil(
        timeout: TimeInterval = SimulatorTestTiming.realWorkTimeout,
        condition: @escaping () -> Bool
    ) async {
        let deadline = Date().addingTimeInterval(timeout)

        while !condition() {
            guard Date() < deadline else {
                XCTFail("Timed out waiting for condition")
                return
            }

            try? await Task.sleep(nanoseconds: 10_000_000)
        }
    }
}

@MainActor
final class DiscoverSitesViewModelTests: XCTestCase {
    // AddSiteViewModelTests.swift keeps held responses pending across slow hosted-simulator startup.
    private static let requestStartTimeout: TimeInterval = 30
    private static let responseHoldTimeout: TimeInterval = 60

    private final class Environment: AddSiteViewModelAppEnvironment {
        var url: String? = "https://example.com"
        var dictFoldersArray: Any? = ["Tech", "daily_briefing", "trending:good_reads", "everything"]
    }

    private final class ResponseProtocol: URLProtocol {
        static var handler: ((URLRequest) throws -> (Int, [String: Any]))?
        override class func canInit(with request: URLRequest) -> Bool { true }
        override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
        override func startLoading() {
            do {
                let (status, json) = try Self.handler!(request)
                let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
                client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
                client?.urlProtocol(self, didLoad: try JSONSerialization.data(withJSONObject: json))
                client?.urlProtocolDidFinishLoading(self)
            } catch { client?.urlProtocol(self, didFailWithError: error) }
        }
        override func stopLoading() {}
    }

    private func model() -> DiscoverSitesViewModel {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ResponseProtocol.self]
        return DiscoverSitesViewModel(appEnvironment: Environment(), session: URLSession(configuration: configuration))
    }

    private func waitUntil(_ condition: @escaping () -> Bool) async {
        for _ in 0..<500 {
            if condition() { return }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        XCTFail("Timed out waiting for discovery request")
    }

    private static func body(_ request: URLRequest) -> String {
        if let data = request.httpBody { return String(decoding: data, as: UTF8.self) }
        guard let stream = request.httpBodyStream else { return "" }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 1024)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            if count <= 0 { break }
            data.append(buffer, count: count)
        }
        return String(decoding: data, as: UTF8.self)
    }

    func test_sourceSearchReadsResultsAndKeepsLiteralPlus() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/popular_feeds" { return (200, ["code": 1, "feeds": []]) }
            XCTAssertEqual(request.url?.path, "/discover/youtube/search")
            XCTAssertTrue(request.url!.absoluteString.contains("C%2B%2B"))
            return (200, ["code": 1, "results": [["title": "C++ videos", "feed_url": "https://example.com/cpp.xml", "thumbnail": "https://example.com/icon.png"]]])
        }
        viewModel.searchFeeds(type: "youtube", query: "C++")
        await waitUntil { !viewModel.youtubeState.isSearching }
        XCTAssertEqual(viewModel.youtubeState.searchResults.first?.feedTitle, "C++ videos")
        XCTAssertNil(viewModel.youtubeState.errorMessage)
    }

    func test_addFeedFormPreservesAmpersandsPlusAndFolder() async {
        let viewModel = model()
        viewModel.selectedFolder = "Work ▸ Research & Development"
        ResponseProtocol.handler = { request in
            let body = Self.body(request)
            XCTAssertTrue(body.contains("%26"))
            XCTAssertTrue(body.contains("%2B"))
            let pairs = body.split(separator: "&")
            XCTAssertEqual(pairs.count, 2)
            XCTAssertTrue(pairs.contains { $0.removingPercentEncoding == "url=https://example.com/feed?q=C++&lang=en" })
            XCTAssertTrue(pairs.contains { $0.removingPercentEncoding == "folder=Research & Development" })
            return (200, ["code": 1])
        }
        viewModel.addFeed(url: "https://example.com/feed?q=C++&lang=en")
        XCTAssertTrue(viewModel.isAdding)
        await waitUntil { !viewModel.isAdding }
        XCTAssertTrue(viewModel.addedSuccess)
        XCTAssertEqual(viewModel.folders, ["Tech"])
    }

    func test_sourceErrorsAreNotSuccessfulEmptyResults() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (200, ["code": -1, "message": "Reddit API request failed.", "results": []]) }
        viewModel.searchFeeds(type: "reddit", query: "space")
        await waitUntil { !viewModel.redditState.isSearching }
        XCTAssertEqual(viewModel.redditState.errorMessage, "Reddit API request failed.")
        viewModel.searchFeeds(type: "reddit", query: "")
        XCTAssertFalse(viewModel.redditState.hasSearched)
        XCTAssertNil(viewModel.redditState.errorMessage)
    }

    func test_HTTPFailureDoesNotMarkSubscriptionSuccessful() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (503, ["message": "Temporarily unavailable"]) }
        viewModel.addFeed(url: "https://example.com/feed")
        await waitUntil { !viewModel.isAdding }
        XCTAssertFalse(viewModel.addedSuccess)
        XCTAssertTrue(viewModel.addErrorMessage?.contains("Temporarily unavailable") == true)
    }

    func test_popularPaginationUsesServerHasMoreAndDeduplicates() async {
        let viewModel = model()
        viewModel.newslettersState.platformFilter = "substack"
        ResponseProtocol.handler = { request in
            XCTAssertTrue(request.url!.absoluteString.contains("platform=substack"))
            return (200, ["code": 1, "has_more": false, "feeds": [["title": "Newsletter", "feed_url": "https://example.com/feed"]]])
        }
        viewModel.loadPopularFeeds(type: "newsletter", category: nil, subcategory: nil, offset: 0)
        await waitUntil { !viewModel.newslettersState.isLoading }
        viewModel.loadPopularFeeds(type: "newsletter", category: nil, subcategory: nil, offset: 1)
        await waitUntil { !viewModel.newslettersState.isLoading }
        XCTAssertEqual(viewModel.newslettersState.feeds.count, 1)
        XCTAssertEqual(viewModel.newslettersState.offset, 2)
        XCTAssertFalse(viewModel.newslettersState.hasMore)
    }

    func test_categorySelectionAndAppearanceSharePendingInitialRequest() async {
        let tabs: [(DiscoverTab, String, (DiscoverSitesViewModel) -> CategoryTabState)] = [
            (.popular, "all", { $0.popularState }),
            (.youtube, "youtube", { $0.youtubeState }),
            (.reddit, "reddit", { $0.redditState }),
            (.newsletters, "newsletter", { $0.newslettersState }),
            (.podcasts, "podcast", { $0.podcastsState })
        ]
        for (tab, type, state) in tabs {
            let viewModel = model()
            let started = expectation(description: "Initial \(type) request started")
            let release = DispatchSemaphore(value: 0)
            let lock = NSLock()
            var requestCount = 0
            ResponseProtocol.handler = { request in
                lock.lock()
                requestCount += 1
                let firstRequest = requestCount == 1
                lock.unlock()
                if firstRequest {
                    started.fulfill()
                    XCTAssertEqual(release.wait(timeout: .now() + Self.responseHoldTimeout), .success)
                }
                return (200, ["code": 1, "feeds": [["title": type, "feed_url": "https://example.com/feed"]]])
            }
            viewModel.onTabSelected(tab)
            await fulfillment(of: [started], timeout: Self.requestStartTimeout)
            // PopularTabView.swift and source-tab onAppear handlers repeat the initial load before it completes.
            viewModel.loadPopularFeeds(type: type, category: nil, subcategory: nil, offset: 0)
            release.signal()
            await waitUntil { !state(viewModel).isLoading }
            XCTAssertEqual(requestCount, 1, "Tab selection and appearance should share the pending \(type) request")
            XCTAssertEqual(state(viewModel).feeds.first?.feedTitle, type)
        }
    }

    func test_changedCategoryParametersReplacePendingInitialRequest() async {
        for changedParameter in ["category", "subcategory", "platform", "include_stories"] {
            let viewModel = model()
            let started = expectation(description: "Initial request before \(changedParameter) change")
            let release = DispatchSemaphore(value: 0)
            let lock = NSLock()
            var requestCount = 0
            ResponseProtocol.handler = { request in
                let parameters = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                let replacement = parameters.contains { $0.name == changedParameter }
                lock.lock()
                requestCount += 1
                lock.unlock()
                if !replacement {
                    started.fulfill()
                    XCTAssertEqual(release.wait(timeout: .now() + Self.responseHoldTimeout), .success)
                }
                let title = replacement ? "Changed filter" : "Original filter"
                return (200, ["code": 1, "feeds": [["title": title, "feed_url": "https://example.com/feed"]]])
            }
            viewModel.onTabSelected(.newsletters)
            await fulfillment(of: [started], timeout: Self.requestStartTimeout)
            if changedParameter == "platform" { viewModel.newslettersState.platformFilter = "substack" }
            if changedParameter == "include_stories" { viewModel.feedViewMode = .list }
            viewModel.loadPopularFeeds(type: "newsletter",
                                       category: changedParameter == "category" ? "Technology" : nil,
                                       subcategory: changedParameter == "subcategory" ? "Programming" : nil,
                                       offset: 0)
            release.signal()
            await waitUntil { !viewModel.newslettersState.isLoading }
            XCTAssertEqual(requestCount, 2, "Changing \(changedParameter) must replace the pending request")
            XCTAssertEqual(viewModel.newslettersState.feeds.first?.feedTitle, "Changed filter")
            XCTAssertEqual(viewModel.newslettersState.hasLoadedStories, changedParameter == "include_stories")
        }
    }

    func test_categoryRequestCanRetryAfterFailureAndReloadAfterSuccess() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (503, ["message": "Temporarily unavailable"]) }
        viewModel.onTabSelected(.popular)
        await waitUntil { !viewModel.popularState.isLoading }
        XCTAssertNotNil(viewModel.popularState.errorMessage)

        for title in ["Retry result", "Reload result"] {
            ResponseProtocol.handler = { _ in
                (200, ["code": 1, "feeds": [["title": title, "feed_url": "https://example.com/feed"]]])
            }
            viewModel.loadPopularFeeds(type: "all", category: nil, subcategory: nil, offset: 0)
            await waitUntil { !viewModel.popularState.isLoading }
            XCTAssertNil(viewModel.popularState.errorMessage)
            XCTAssertEqual(viewModel.popularState.feeds.first?.feedTitle, title)
        }
    }

    func test_gridCategoryReplacementReloadsStoryPreviewsWhenReturningToList() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            let parameters = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
            let category = parameters.first { $0.name == "category" }!.value!
            return (200, ["code": 1, "has_more": false, "feeds": [["title": category, "feed_url": "https://example.com/\(category)"]]])
        }
        viewModel.feedViewMode = .list
        viewModel.loadPopularFeeds(type: "popular", category: "A", subcategory: nil, offset: 0)
        await waitUntil { !viewModel.popularState.isLoading }
        XCTAssertTrue(viewModel.popularState.hasLoadedStories)
        viewModel.feedViewMode = .grid
        viewModel.loadPopularFeeds(type: "popular", category: "B", subcategory: nil, offset: 0)
        await waitUntil { !viewModel.popularState.isLoading }
        XCTAssertFalse(viewModel.popularState.hasLoadedStories)
        viewModel.feedViewMode = .list
        if !viewModel.popularState.hasLoadedStories {
            ResponseProtocol.handler = { request in
                let parameters = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(parameters.first { $0.name == "include_stories" }?.value, "true")
                XCTAssertEqual(parameters.first { $0.name == "category" }?.value, "B")
                return (200, ["code": 1, "feeds": [["title": "B", "feed_url": "https://example.com/B"]]])
            }
            viewModel.loadPopularFeeds(type: "popular", category: "B", subcategory: nil, offset: 0)
            await waitUntil { !viewModel.popularState.isLoading }
        }
        XCTAssertTrue(viewModel.popularState.hasLoadedStories)
    }

    func test_newsletterURLConversionProducesSubscribableCard() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/discover/newsletter/convert")
            return (200, ["code": 1, "feed_url": "https://example.substack.com/feed"])
        }
        viewModel.searchFeeds(type: "newsletter", query: "https://example.substack.com")
        await waitUntil { !viewModel.newslettersState.isSearching }
        XCTAssertEqual(viewModel.newslettersState.searchResults.first?.feedAddress, "https://example.substack.com/feed")
    }

    func test_webFeedRejectedAnalysisStopsAndSurfacesError() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (200, ["code": -1, "message": "Please enter a valid URL"] ) }
        viewModel.analyzeWebFeed(url: "invalid")
        await waitUntil { !viewModel.webFeedState.isAnalyzing }
        XCTAssertTrue(viewModel.webFeedState.errorMessage?.contains("Please enter a valid URL") == true)
        XCTAssertTrue(viewModel.webFeedState.variants.isEmpty)
    }

    func test_webFeedRSSDetectionRequiresExplicitSubscription() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/webfeed/analyze")
            return (200, ["code": 2, "feed_address": "https://example.com/rss"])
        }
        viewModel.analyzeWebFeed(url: "https://example.com/rss")
        await waitUntil { !viewModel.webFeedState.isAnalyzing }
        XCTAssertEqual(viewModel.webFeedState.detectedFeedURL, "https://example.com/rss")
        XCTAssertFalse(viewModel.addedSuccess)
    }

    func test_previewResolvesSourceURLToNumericFeedID() async throws {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/discover/link_popular_feed")
            XCTAssertTrue(request.url!.absoluteString.contains("feed_url="))
            return (200, ["code": 1, "feed_id": 123])
        }
        let feed = try XCTUnwrap(DiscoverSitesViewModel.parsePopularFeedEntry(["id": "channel-id", "title": "Channel", "feed_url": "https://example.com/rss"]))
        let resolved = await viewModel.resolvePreviewFeed(feed)
        XCTAssertEqual(resolved?.id, "123")
        XCTAssertEqual(resolved?.rawFeedDict["id"] as? Int, 123)
        XCTAssertEqual(resolved?.feedTitle, "Channel")
        XCTAssertFalse(viewModel.isPreparingPreview)
    }

    func test_clearingQueryDiscardsAlreadyStartedSearch() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in
            (200, ["code": 1, "results": [["title": "Old result", "feed_url": "https://example.com/old"]]])
        }
        viewModel.searchFeeds(type: "youtube", query: "old")
        viewModel.searchFeeds(type: "youtube", query: "")
        try? await Task.sleep(nanoseconds: 100_000_000)
        XCTAssertTrue(viewModel.youtubeState.searchResults.isEmpty)
        XCTAssertFalse(viewModel.youtubeState.isSearching)
        XCTAssertFalse(viewModel.youtubeState.hasSearched)
    }

    func test_webFeedSubscriptionUsesAnalyzedURLAfterTextIsEdited() async {
        let viewModel = model()
        viewModel.webFeedState.analyzedURL = "https://example.com/analyzed"
        viewModel.webFeedState.url = "https://example.com/edited"
        viewModel.webFeedState.variants = [WebFeedVariant(index: 0, dict: ["title_xpath": "//h2"])]
        viewModel.webFeedState.selectedVariantIndex = 0
        ResponseProtocol.handler = { request in
            let pairs = Self.body(request).split(separator: "&")
            XCTAssertTrue(pairs.contains { $0.removingPercentEncoding == "url=https://example.com/analyzed" })
            return (200, ["code": 1])
        }
        viewModel.subscribeWebFeed()
        await waitUntil { !viewModel.webFeedState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
        XCTAssertEqual(viewModel.addedFeedUrl, "https://example.com/analyzed")
        XCTAssertTrue(viewModel.addedFeedURLs.contains("https://example.com/analyzed"))
    }

    func test_webFeedPollingResumesWhenReturningToTab() async {
        let viewModel = model()
        viewModel.webFeedState.isAnalyzing = true
        viewModel.webFeedState.requestId = UUID().uuidString
        ResponseProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/webfeed/status")
            return (200, ["code": 1, "type": "complete", "variants_data": ["variants": [["label": "Articles", "title_xpath": "//h2"]]]])
        }
        viewModel.stopPolling()
        viewModel.onTabSelected(.webFeed)
        await waitUntil { !viewModel.webFeedState.isAnalyzing }
        XCTAssertEqual(viewModel.webFeedState.variants.first?.label, "Articles")
        XCTAssertNil(viewModel.webFeedState.errorMessage)
        viewModel.stopPolling()
    }

    func test_webFeedRefinementSendsHint() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            XCTAssertTrue(Self.body(request).split(separator: "&").contains {
                $0.removingPercentEncoding == "story_hint=Only articles & announcements"
            })
            return (200, ["code": -1, "message": "No matching articles"])
        }
        viewModel.analyzeWebFeed(url: "https://example.com", hint: "Only articles & announcements")
        await waitUntil { !viewModel.webFeedState.isAnalyzing }
        XCTAssertTrue(viewModel.webFeedState.errorMessage?.contains("No matching articles") == true)
    }

    func test_googleNewsCatalogWorksWithoutNetwork() {
        let viewModel = model()
        ResponseProtocol.handler = { _ in
            XCTFail("Bundled Google News catalog should not require a server endpoint")
            return (404, [:])
        }
        viewModel.loadGoogleNewsData()
        XCTAssertEqual(viewModel.googleNewsState.topics.count, 8)
        XCTAssertEqual(viewModel.googleNewsState.topics.first?.id, "WORLD")
        XCTAssertTrue(viewModel.googleNewsState.categories.contains { $0.name == "Technology" && $0.subcategories.contains("Artificial Intelligence") })
        XCTAssertTrue(viewModel.googleNewsState.isDataLoaded)
    }

    func test_webFeedAnalysisContractPreservesPreviewAndSubscriptionXPaths() async {
        let viewModel = model()
        viewModel.webFeedState.isAnalyzing = true
        viewModel.webFeedState.requestId = UUID().uuidString
        viewModel.webFeedState.analyzedURL = "https://example.com/articles"
        let variant: [String: Any] = [
            "label": "Articles", "story_container": "//article", "title": ".//h2/text()",
            "link": ".//a/@href", "content": ".//p/text()", "image": ".//img/@src",
            "author": ".//span[@class='author']/text()", "date": ".//time/@datetime",
            "preview_stories": [["title": "First article", "link": "https://example.com/articles/first",
                                 "content": "Article summary", "image": "https://example.com/first.jpg"]]
        ]
        ResponseProtocol.handler = { request in
            if request.url?.path == "/webfeed/status" {
                return (200, ["code": 1, "type": "complete", "variants_data": [
                    "variants": [variant], "page_title": "Example articles", "html_hash": "hash"
                ]])
            }
            XCTAssertEqual(request.url?.path, "/webfeed/subscribe")
            let pairs = Self.body(request).split(separator: "&").compactMap { $0.removingPercentEncoding }
            XCTAssertTrue(pairs.contains("story_container_xpath=//article"))
            XCTAssertTrue(pairs.contains("title_xpath=.//h2/text()"))
            XCTAssertTrue(pairs.contains("link_xpath=.//a/@href"))
            XCTAssertTrue(pairs.contains("feed_title=Example articles"))
            return (200, ["code": 1])
        }
        viewModel.onTabSelected(.webFeed)
        await waitUntil { !viewModel.webFeedState.isAnalyzing }
        XCTAssertEqual(viewModel.webFeedState.feedTitle, "Example articles")
        XCTAssertEqual(viewModel.webFeedState.variants.first?.stories.first?.title, "First article")
        XCTAssertEqual(viewModel.webFeedState.variants.first?.stories.first?.imageUrl, "https://example.com/first.jpg")
        viewModel.subscribeWebFeed()
        await waitUntil { !viewModel.webFeedState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
        viewModel.stopPolling()
    }

    func test_addedFeedURLsRecordConfirmedSubscriptionsAndReset() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (200, ["code": 1]) }
        viewModel.addFeed(url: "https://example.com/first")
        await waitUntil { !viewModel.isAdding }
        XCTAssertEqual(viewModel.addedFeedURLs, ["https://example.com/first"])
        viewModel.addFeed(url: "https://example.com/second")
        await waitUntil { !viewModel.isAdding }
        XCTAssertEqual(viewModel.addedFeedURLs, ["https://example.com/first", "https://example.com/second"])
        viewModel.reset()
        XCTAssertTrue(viewModel.addedFeedURLs.isEmpty)
    }

    func test_accountResetRejectsLateSubscriptionSuccess() async {
        let viewModel = model()
        let started = expectation(description: "Subscription request started")
        let release = DispatchSemaphore(value: 0)
        ResponseProtocol.handler = { _ in
            started.fulfill()
            XCTAssertEqual(release.wait(timeout: .now() + Self.responseHoldTimeout), .success)
            return (200, ["code": 1])
        }
        viewModel.addFeed(url: "https://example.com/previous-account")
        await fulfillment(of: [started], timeout: Self.requestStartTimeout)
        viewModel.reset()
        XCTAssertFalse(viewModel.isAdding)
        release.signal()
        try? await Task.sleep(nanoseconds: 150_000_000)
        XCTAssertFalse(viewModel.addedSuccess)
        XCTAssertTrue(viewModel.addedFeedURLs.isEmpty)
        XCTAssertNil(viewModel.addErrorMessage)
    }

    func test_accountResetStopsGoogleNewsBeforeItCanSubscribeAsTheNextAccount() async {
        let viewModel = model()
        let started = expectation(description: "Google News feed resolution started")
        let unexpectedSubscription = expectation(description: "No subscription after reset")
        unexpectedSubscription.isInverted = true
        let release = DispatchSemaphore(value: 0)
        ResponseProtocol.handler = { request in
            if request.url?.path == "/reader/add_url" {
                unexpectedSubscription.fulfill()
                return (200, ["code": 1])
            }
            started.fulfill()
            XCTAssertEqual(release.wait(timeout: .now() + Self.responseHoldTimeout), .success)
            return (200, ["code": 1, "feed_url": "https://example.com/old-query"])
        }
        viewModel.subscribeGoogleNews(query: "private query", topic: nil, language: "en")
        await fulfillment(of: [started], timeout: Self.requestStartTimeout)
        viewModel.reset()
        release.signal()
        await fulfillment(of: [unexpectedSubscription], timeout: 0.3)
        XCTAssertFalse(viewModel.addedSuccess)
        XCTAssertNil(viewModel.googleNewsState.errorMessage)
    }

    func test_unconfirmedSubscriptionDoesNotMarkFeedAdded() async {
        let viewModel = model()
        ResponseProtocol.handler = { _ in (200, ["code": 0]) }
        viewModel.addFeed(url: "https://example.com/feed")
        await waitUntil { !viewModel.isAdding }
        XCTAssertFalse(viewModel.addedSuccess)
        XCTAssertTrue(viewModel.addedFeedURLs.isEmpty)
        XCTAssertNotNil(viewModel.addErrorMessage)
    }

    func test_googleNewsSubscriptionRecordsResolvedFeedURL() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/google-news/feed" {
                return (200, ["code": 1, "feed_url": "https://news.google.com/rss/search?q=space"])
            }
            XCTAssertEqual(request.url?.path, "/reader/add_url")
            return (200, ["code": 1])
        }
        viewModel.subscribeGoogleNews(query: "space", topic: nil, language: "en")
        await waitUntil { !viewModel.googleNewsState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
        XCTAssertTrue(viewModel.addedFeedURLs.contains("https://news.google.com/rss/search?q=space"))
    }

    func test_googleNewsCategoriesAndSubcategoriesBecomeQueries() async {
        let viewModel = model()
        let category = GoogleNewsCategory(id: "Technology", name: "Technology", subcategories: ["Artificial Intelligence"])
        viewModel.selectGoogleNewsTopic(GoogleNewsTopic(id: "SCIENCE", name: "Science"))
        viewModel.selectGoogleNewsCategory(category)
        XCTAssertEqual(viewModel.googleNewsState.searchQuery, "Technology")
        viewModel.selectGoogleNewsSubcategory("Artificial Intelligence")
        XCTAssertEqual(viewModel.googleNewsState.searchQuery, "Artificial Intelligence")
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/google-news/feed" {
                let items = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(items.first { $0.name == "query" }?.value, "Artificial Intelligence")
                XCTAssertNil(items.first { $0.name == "topic" })
                return (200, ["code": 1, "feed_url": "https://news.google.com/rss/search?q=AI"])
            }
            return (200, ["code": 1])
        }
        viewModel.subscribeSelectedGoogleNews()
        await waitUntil { !viewModel.googleNewsState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
        viewModel.selectGoogleNewsSubcategory(nil)
        XCTAssertEqual(viewModel.googleNewsState.searchQuery, "Technology")
        viewModel.selectGoogleNewsCategory(nil)
        XCTAssertEqual(viewModel.googleNewsState.searchQuery, "")
    }

    func test_googleNewsCustomQueryTakesPrecedenceOverOfficialTopic() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/google-news/feed" {
                let items = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(items.first { $0.name == "query" }?.value, "space exploration")
                XCTAssertNil(items.first { $0.name == "topic" })
                return (200, ["code": 1, "feed_url": "https://news.google.com/rss/search?q=space"])
            }
            return (200, ["code": 1])
        }
        viewModel.subscribeGoogleNews(query: "  space exploration  ", topic: "SCIENCE", language: "en")
        await waitUntil { !viewModel.googleNewsState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
    }

    func test_googleNewsOfficialTopicUsesTopicParameterWithoutQuery() async {
        let viewModel = model()
        viewModel.googleNewsState.searchQuery = "Previous query"
        viewModel.selectGoogleNewsTopic(GoogleNewsTopic(id: "WORLD", name: "World"))
        XCTAssertEqual(viewModel.googleNewsState.searchQuery, "")
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/google-news/feed" {
                let items = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(items.first { $0.name == "topic" }?.value, "WORLD")
                XCTAssertNil(items.first { $0.name == "query" })
                return (200, ["code": 1, "feed_url": "https://news.google.com/rss/topics/world"])
            }
            return (200, ["code": 1])
        }
        viewModel.subscribeSelectedGoogleNews()
        await waitUntil { !viewModel.googleNewsState.isSubscribing }
        XCTAssertTrue(viewModel.addedSuccess)
    }

    func test_redditSearchKeepsCatalogResultsWhenRedditAPIUnavailable() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/popular_feeds" {
                let items = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(items.first { $0.name == "type" }?.value, "reddit")
                XCTAssertEqual(items.first { $0.name == "query" }?.value, "science")
                return (200, ["code": 1, "feeds": [["title": "Science", "feed_url": "https://reddit.com/r/science/.rss", "feed_id": 123]]])
            }
            return (200, ["code": -1, "message": "Reddit API request failed.", "results": []])
        }
        viewModel.searchFeeds(type: "reddit", query: "science")
        await waitUntil { !viewModel.redditState.isSearching }
        XCTAssertEqual(viewModel.redditState.searchResults.map(\.feedTitle), ["Science"])
        XCTAssertNil(viewModel.redditState.errorMessage)
    }

    func test_sourceSearchCombinesCatalogAndUpstreamAndDeduplicatesURLs() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/popular_feeds" {
                return (200, ["code": 1, "feeds": [["title": "Linked podcast", "feed_url": "https://example.com/shared", "feed_id": 123]]])
            }
            return (200, ["code": 1, "results": [
                ["name": "Unlinked duplicate", "feed_url": "https://example.com/shared"],
                ["name": "New podcast", "feed_url": "https://example.com/new"]
            ]])
        }
        viewModel.searchFeeds(type: "podcast", query: "science")
        await waitUntil { !viewModel.podcastsState.isSearching }
        XCTAssertEqual(viewModel.podcastsState.searchResults.map(\.feedTitle), ["Linked podcast", "New podcast"])
        XCTAssertEqual(viewModel.podcastsState.searchResults.first?.id, "123")
        XCTAssertNil(viewModel.podcastsState.errorMessage)
    }

    func test_sourceSearchKeepsUpstreamResultsWhenCatalogUnavailable() async {
        let viewModel = model()
        ResponseProtocol.handler = { request in
            if request.url?.path == "/discover/popular_feeds" { return (503, ["message": "Catalog unavailable"]) }
            return (200, ["code": 1, "results": [["title": "Channel", "feed_url": "https://example.com/channel"]]])
        }
        viewModel.searchFeeds(type: "youtube", query: "science")
        await waitUntil { !viewModel.youtubeState.isSearching }
        XCTAssertEqual(viewModel.youtubeState.searchResults.first?.feedTitle, "Channel")
        XCTAssertNil(viewModel.youtubeState.errorMessage)
    }

    func test_sourceSearchCardsPreserveAPIFields() throws {
        let fixtures: [[String: Any]] = [
            ["title": "NASA", "thumbnail": "https://example.com/youtube.png", "feed_url": "https://youtube.com/feed", "link": "https://youtube.com/nasa"],
            ["title": "Space", "icon": "https://example.com/reddit.png", "feed_url": "https://reddit.com/r/space/.rss", "subscribers": 42],
            ["name": "Science Friday", "artwork": "https://example.com/podcast.png", "feed_url": "https://example.com/podcast.xml"]
        ]
        for entry in fixtures {
            let feed = try XCTUnwrap(DiscoverSitesViewModel.parsePopularFeedEntry(entry))
            XCTAssertFalse(feed.feedTitle.isEmpty)
            XCTAssertFalse(feed.id.isEmpty)
            XCTAssertEqual(feed.feedAddress, entry["feed_url"] as? String)
            XCTAssertNotNil(feed.faviconUrl)
        }
        XCTAssertEqual(DiscoverSitesViewModel.parsePopularFeedEntry(fixtures[1])?.numSubscribers, 42)
        XCTAssertNil(DiscoverSitesViewModel.parsePopularFeedEntry(["title": "No subscribable URL"]))
    }
}

@MainActor
final class Test_DiscoverSearchAccessibility: XCTestCase {
    func test_searchFieldRemainsUsableAtNarrowWidthWithLargestText() throws {
        for width: CGFloat in [320, 375] {
            try assertUsableSearch(size: .accessibility5, width: width)
        }
    }

    func test_searchFieldRemainsUsableAtNarrowWidthWithStandardText() throws {
        try assertUsableSearch(size: .large)
    }

    private func assertUsableSearch(size: DynamicTypeSize, width: CGFloat = 375) throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousKeyWindow = scene.windows.first(where: { $0.isKeyWindow })
        let window = UIWindow(windowScene: scene)
        let root = UIViewController()
        let host = UIHostingController(rootView: DiscoverSearchBarView(
            placeholder: "Search sites", text: .constant("NewsBlur"), viewMode: .constant(.grid))
            .environment(\.dynamicTypeSize, size)
            .frame(width: width, alignment: .topLeading))
        window.rootViewController = root
        window.makeKeyAndVisible()
        root.addChild(host)
        root.view.addSubview(host.view)
        host.view.frame = CGRect(x: 0, y: 60, width: width, height: 400)
        host.didMove(toParent: root)
        defer {
            window.isHidden = true
            previousKeyWindow?.makeKeyAndVisible()
        }
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            root.view.layoutIfNeeded()
            return !self.textFields(in: host.view).isEmpty && host.view.window != nil
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 5), .completed)
        let screenshot = UIGraphicsImageRenderer(bounds: host.view.bounds).image { _ in
            host.view.drawHierarchy(in: host.view.bounds, afterScreenUpdates: true)
        }
        let attachment = XCTAttachment(image: screenshot)
        attachment.name = "discovery-search-\(Int(width))-\(size)"
        attachment.lifetime = .keepAlways
        add(attachment)
        let field = try XCTUnwrap(textFields(in: host.view).first)
        XCTAssertGreaterThanOrEqual(field.bounds.width, 120,
                                    "The search field must retain enough width to enter and edit a query")
    }

    private func textFields(in view: UIView) -> [UITextField] {
        (view as? UITextField).map { [$0] } ?? view.subviews.flatMap { textFields(in: $0) }
    }
}

@MainActor
final class Test_DiscoverFeedFreshness: XCTestCase {
    private let now = ISO8601DateFormatter().date(from: "2026-09-19T12:00:00Z")!
    private let utc = TimeZone(secondsFromGMT: 0)!
    private let locale = Locale(identifier: "en_US")
    private var previousLanguage: Any?

    // AddSiteViewModelTests.swift compares the English labels, so the interface language is English here.
    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        if let previousLanguage {
            UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        } else {
            UserDefaults.standard.removeObject(forKey: NBLocalization.preferenceKey)
        }
        super.tearDown()
    }

    func test_activeLabelsMatchWebAtElapsedDayBoundaries() throws {
        let cases: [(Double, String)] = [
            (0, "Updated today"), (0.999, "Updated today"),
            (1, "Updated 1 day ago"), (1.999, "Updated 1 day ago"), (6.999, "Updated 6 days ago"),
            (7, "Updated 1 week ago"), (13.999, "Updated 1 week ago"),
            (14, "Updated 2 weeks ago"), (29.999, "Updated 4 weeks ago"),
            (30, "Updated 1 month ago"), (59.999, "Updated 1 month ago"),
            (60, "Updated 2 months ago"), (364.999, "Updated 12 months ago")
        ]
        for (days, label) in cases {
            let date = now.addingTimeInterval(-days * 86400)
            let value = try XCTUnwrap(freshness(ISO8601DateFormatter().string(from: date)))
            XCTAssertEqual(value.status, .active, "Elapsed days: \(days)")
            XCTAssertEqual(value.label, label, "Elapsed days: \(days)")
        }
    }

    func test_exactYearBoundaryUsesTheLocalizedLastStoryDate() throws {
        let lastStory = now.addingTimeInterval(-365 * 86400)
        let value = try XCTUnwrap(freshness(ISO8601DateFormatter().string(from: lastStory)))
        XCTAssertEqual(value.status, .stale)
        XCTAssertEqual(value.label, "Stale — last story Sep 19, 2025")

        let british = try XCTUnwrap(DiscoverFeedFreshness(lastStoryDate: "2025-04-19T12:00:00Z", now: now,
            locale: Locale(identifier: "en_GB"), timeZone: utc))
        XCTAssertEqual(british.label, "Stale — last story 19 Apr 2025")
    }

    func test_missingInvalidAndFutureDatesMatchWebSemantics() throws {
        let missingValues: [Any?] = [nil, NSNull(), "", 0, false]
        for missing in missingValues {
            XCTAssertEqual(freshness(missing)?.status, .noStories)
            XCTAssertEqual(freshness(missing)?.label, "No stories yet")
            XCTAssertNil(DiscoverFeedFreshness(lastStoryDate: missing, now: now, showEmpty: false))
        }
        for invalid in ["not a date", " ", "2026-13-01T12:00:00Z", "2026-09-18T12:00:00Z invalid"] {
            XCTAssertNil(freshness(invalid))
        }
        let future = try XCTUnwrap(freshness("2030-01-01T00:00:00Z"))
        XCTAssertEqual(future.status, .active)
        XCTAssertEqual(future.label, "Updated today")
    }

    func test_timestampOffsetsFractionalSecondsAndNaiveLocalDatesMatchWeb() throws {
        for value in ["2026-09-18T12:00:00Z", "2026-09-18T08:00:00-04:00",
                      "2026-09-18T12:00:00.000000+00:00", "2026-09-18 12:00:00"] {
            XCTAssertEqual(freshness(value)?.label, "Updated 1 day ago")
        }
        let japan = TimeZone(secondsFromGMT: 9 * 3600)!
        let localDate = DiscoverFeedFreshness(lastStoryDate: "2026-09-18T21:00:00", now: now,
                                            locale: locale, timeZone: japan)
        XCTAssertEqual(localDate?.label, "Updated 1 day ago")
        let dateOnly = DiscoverFeedFreshness(lastStoryDate: "2026-09-19", now: now.addingTimeInterval(4 * 3600),
                                           locale: locale, timeZone: japan)
        XCTAssertEqual(dateOnly?.label, "Updated today", "JavaScript interprets ISO date-only values in UTC")
        XCTAssertEqual(freshness(now.addingTimeInterval(-23 * 3600).timeIntervalSince1970 * 1000)?.label,
                       "Updated today", "The web counts elapsed 24-hour periods, not calendar days")
    }

    func test_catalogParsingPrefersLinkedDateAndFallsBackToTheOuterDate() throws {
        let linkedDates: [Any] = [NSNull(), "", "2026-09-18T12:00:00Z", "invalid"]
        for linkedDate in linkedDates {
            let feed = try XCTUnwrap(DiscoverSitesViewModel.parsePopularFeedEntry([
                "last_story_date": "2025-09-19T12:00:00Z",
                "feed": ["id": 1, "feed_address": "https://example.com/rss", "last_story_date": linkedDate]
            ]))
            let value = feed.freshness(now: now, locale: locale, timeZone: utc)
            if linkedDate as? String == "invalid" { XCTAssertNil(value) }
            else if linkedDate as? String == "2026-09-18T12:00:00Z" { XCTAssertEqual(value?.label, "Updated 1 day ago") }
            else { XCTAssertEqual(value?.status, .stale) }
        }
    }

    func test_searchCardConversionPreservesFreshnessAndExistingFields() {
        let result = AutocompleteResult(dict: [
            "label": "Example", "value": "https://example.com/rss", "num_subscribers": 12,
            "favicon": "base64-icon", "last_story_date": "2026-09-18T12:00:00Z"
        ])
        let feed = DiscoverPopularFeed(autocompleteResult: result)
        XCTAssertEqual(feed.feedTitle, "Example")
        XCTAssertEqual(feed.feedAddress, result.value)
        XCTAssertEqual(feed.numSubscribers, 12)
        XCTAssertEqual(feed.faviconData, "base64-icon")
        XCTAssertEqual(feed.freshness(now: now, locale: locale, timeZone: utc)?.label, "Updated 1 day ago")
    }

    private func freshness(_ date: Any?) -> DiscoverFeedFreshness? {
        DiscoverFeedFreshness(lastStoryDate: date, now: now, locale: locale, timeZone: utc)
    }
}
