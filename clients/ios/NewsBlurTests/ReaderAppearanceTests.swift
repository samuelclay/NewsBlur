import XCTest

@testable import NewsBlur

/// ReaderAppearanceTests.swift: choices stored before a style setting was split in two (ReaderAppearance.swift).
final class Test_ReaderAppearance: XCTestCase {
    private let keys = ["st_title", "st_size", "fl_folders", "fl_fweight"]
    private var saved: [String: Any] = [:]
    // ReaderAppearance.set also copies the Story titles choices to the app group for the widget (shareWithWidget).
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        saved = [:]
        for key in keys {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        for key in keys {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle { group?.set(savedWidgetStyle, forKey: "widget:story_style") } else { group?.removeObject(forKey: "widget:story_style") }
        super.tearDown()
    }

    // An old "larger" title was bold and extra large in one stored value. Choosing another weight replaces that
    // value, and the size it also stood for must not fall back to the default with it.
    func test_changingTheWeightOfAnOldLargerTitleKeepsItsSize() {
        UserDefaults.standard.set("larger", forKey: "st_title")
        XCTAssertEqual(ReaderAppearance.value("st_title"), "bold")
        XCTAssertEqual(ReaderAppearance.value("st_size"), "xl")

        ReaderAppearance.set("medium", for: "st_title")

        XCTAssertEqual(ReaderAppearance.value("st_title"), "medium")
        XCTAssertEqual(ReaderAppearance.value("st_size"), "xl")
    }

    func test_aSizeChosenSinceIsNotReplacedByTheOldLargerTitle() {
        UserDefaults.standard.set("larger", forKey: "st_title")
        UserDefaults.standard.set("s", forKey: "st_size")

        ReaderAppearance.set("medium", for: "st_title")

        XCTAssertEqual(ReaderAppearance.value("st_size"), "s")
    }

    // An old "quiet" folder style was its casing and its lighter weight in one stored value.
    func test_changingTheCasingOfOldQuietFoldersKeepsTheirWeight() {
        UserDefaults.standard.set("quiet", forKey: "fl_folders")
        XCTAssertEqual(ReaderAppearance.value("fl_folders"), "regular")
        let weight = ReaderAppearance.value("fl_fweight")
        XCTAssertNotEqual(weight, "medium", "Old quiet folders were lighter than this app's default Medium.")

        ReaderAppearance.set("caps", for: "fl_folders")

        XCTAssertEqual(ReaderAppearance.value("fl_folders"), "caps")
        XCTAssertEqual(ReaderAppearance.value("fl_fweight"), weight)
    }

    // ReaderAppearanceTests.swift: switching out of text-only minimal restores an image preview on every stacked story-title preset.
    func test_everyStackedStoryTitlePresetShowsAnImagePreview() {
        let defaults = UserDefaults.standard
        let titleKeys = ReaderAppearance.presetKeys(for: .titles)
        let savedTitles = Dictionary(uniqueKeysWithValues: titleKeys.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in titleKeys {
                if let value = savedTitles[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        for preset in ReaderAppearance.presets(for: .titles) {
            ReaderAppearance.applyPreset(named: "minimal", area: .titles)
            XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")

            ReaderAppearance.applyPreset(named: preset.name, area: .titles)
            XCTAssertEqual(ReaderAppearance.currentPreset(for: .titles)?.name, preset.name)
            if preset.name == "minimal" {
                XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")
            } else {
                XCTAssertNotEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none",
                                  "\(preset.name) should show an image preview")
            }
        }
    }
}

/// ReaderAppearanceTests.swift: the Story header layouts, their presets and the pieces they draw
/// (ReaderAppearance.swift `headerLayouts`, StoryHeaderLayout.swift).
final class Test_StoryHeaderLayouts: XCTestCase {
    private var saved: [String: Any] = [:]
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        saved = [:]
        for key in ReaderAppearance.presetKeys(for: .detail) {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        for key in ReaderAppearance.presetKeys(for: .detail) {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle { group?.set(savedWidgetStyle, forKey: "widget:story_style") } else { group?.removeObject(forKey: "widget:story_style") }
        super.tearDown()
    }

    // The Style screen draws the Story presets family by family, so a preset left out of every family, or a
    // layout without a preset, could never be chosen there.
    func test_everyStoryPresetIsListedInOneFamilyAndEveryLayoutHasOne() {
        let presets = ReaderAppearance.presets(for: .detail)
        let listed = ReaderAppearance.presetFamilies(for: .detail).flatMap { $0.presets.map(\.name) }

        XCTAssertEqual(listed.sorted(), presets.map(\.name).sorted())
        for layout in ReaderAppearance.headerLayouts where layout.value != "standard" {
            XCTAssertEqual(presets.first { $0.name == layout.value }?.values["sd_header"], layout.value)
        }
    }

    // A chosen preset is the one the screen shows as selected, which needs every preset to differ from the
    // ones before it, and a preset that keeps the standard header to take the story back to it.
    func test_aChosenStoryPresetIsTheCurrentOneAndItsLayoutReachesTheStoryPage() {
        for preset in ReaderAppearance.presets(for: .detail) {
            ReaderAppearance.applyPreset(named: preset.name, area: .detail)

            XCTAssertEqual(ReaderAppearance.currentPreset(for: .detail)?.name, preset.name)
            let layout = preset.values["sd_header"] ?? "standard"
            XCTAssertTrue(ReaderAppearance.storyBodyClasses.components(separatedBy: " ").contains("NB-sd-header-\(layout)"),
                          "\(preset.name) should lay the story out as \(layout)")
            XCTAssertEqual(ReaderAppearance.storyHeaderDrawsSite, layout != "standard")
        }
    }

    // The web counts words at 240 a minute and never says zero (stories.js reading_minutes); markup is not words.
    func test_readingTimeCountsWordsNotMarkupAndIsNeverZero() {
        let words = Array(repeating: "<a href=\"https://example.com/a b c d\" class=\"one two\">word</a>", count: 480)

        XCTAssertEqual(StoryHeaderLayout.readingMinutes(html: "<p>" + words.joined(separator: " ") + "</p>"), 2)
        XCTAssertEqual(StoryHeaderLayout.readingMinutes(html: "<p><img src=\"a.jpg\"></p>"), 1)
        XCTAssertEqual(StoryHeaderLayout.readingMinutes(html: nil), 1)
    }

    // A story's age is counted in the largest unit that fits, rounded to the nearest whole one.
    func test_timeAgoUsesTheLargestUnitThatFits() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        func ago(_ seconds: TimeInterval) -> String {
            StoryHeaderLayout.timeAgo(from: now.addingTimeInterval(-seconds), now: now)
        }

        XCTAssertTrue(ago(50 * 60).contains("50"), ago(50 * 60))
        XCTAssertTrue(ago(100 * 60).contains("2"), "A hundred minutes is nearer two hours than one: \(ago(100 * 60))")
        XCTAssertTrue(ago(3 * 86_400).contains("3"), ago(3 * 86_400))
        XCTAssertFalse(ago(29 * 86_400).contains("1"), "Twenty-nine days is not yet a month: \(ago(29 * 86_400))")
        XCTAssertTrue(ago(50 * 86_400).contains("2"), "Fifty days is nearer two months than one: \(ago(50 * 86_400))")
    }

    // The header is sent to the page as an attribute inside a single-quoted JavaScript string
    // (StoryDetailObjCViewController.m refreshHeader), so nothing a feed supplies may end either.
    func test_feedSuppliedTextCannotEndTheHeadersAttributesOrItsScriptString() {
        let story: [String: Any] = [
            "story_timestamp": 1_800_000_000,
            "story_tags": ["<b>'tag'</b>"],
            "image_urls": ["https://images.example/a\") ; background: url('x.jpg'); (\\.jpg"],
        ]
        let feed: [String: Any] = ["feed_title": "O'Brien's <Site> \\ \"Quoted\"", "favicon_color": "fff;} body{display:none",
                                   "feed_link": "https://www.example.com/blog?x='1'"]
        let layout = StoryHeaderLayout(story: story, feed: feed, favicon: nil, longDate: "Today", river: true)
        let pieces = [layout.headerAttributes, layout.band, layout.preface, layout.siteInline, layout.dates, layout.readTime]

        for piece in pieces {
            XCTAssertFalse(piece.contains("'"), piece)
            XCTAssertFalse(piece.contains("\\"), piece)
            XCTAssertFalse(piece.contains("<b>"), piece)
        }
        XCTAssertFalse(layout.headerAttributes.contains("--sd-site"), "A color that is not hex digits is left out")
        let style = layout.headerAttributes.components(separatedBy: " style=\"").last ?? ""
        XCTAssertEqual(style.components(separatedBy: "url(").count, 2, style)
        XCTAssertEqual(style.components(separatedBy: ")").count, 2, style)
        XCTAssertEqual(style.components(separatedBy: "\"").count, 2, "Only the attribute's own closing quote: \(style)")
        XCTAssertTrue(layout.siteInline.contains(">example.com<"), layout.siteInline)
    }

    // The story page is https, where a plain http image does not load, so the lead image is the secure copy
    // the server names for it, and a story without images has no lead for a layout to draw.
    func test_storyHeaderNamesItsLeadImageBySecureAddress() throws {
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        let page = StoryDetailViewController()
        page.appDelegate = app
        var story: [String: Any] = [
            "story_hash": "42:abc", "story_feed_id": 42, "story_title": "A story", "story_timestamp": 1_800_000_000,
            "story_permalink": "https://example.com/story", "story_content": "<p>Words</p>",
        ]
        page.activeStory = NSMutableDictionary(dictionary: story)
        XCTAssertFalse(try XCTUnwrap(page.getHeader()).contains("NB-has-lead"))

        story["image_urls"] = ["http://example.com/lead.jpg", "http://example.com/second.jpg"]
        story["secure_image_urls"] = ["http://example.com/lead.jpg": "https://secure.example/lead"]
        page.activeStory = NSMutableDictionary(dictionary: story)
        let header = try XCTUnwrap(page.getHeader())

        XCTAssertTrue(header.contains("NB-header NB-has-lead"))
        XCTAssertTrue(header.contains("--sd-lead: url(&quot;https://secure.example/lead&quot;)"), header)
        XCTAssertTrue(header.contains("data-lead-label=\"Open lead image\""), header)
        XCTAssertFalse(header.contains("url(&quot;http://example.com/lead.jpg"), header)
    }
}

/// ReaderAppearanceTests.swift: drawing regressions for Dateline's clock toggle (#17) and Large's two-line names (#18).
@MainActor final class Test_ReaderLayoutDrawing: XCTestCase {
    private let keys = ["st_row", "st_time", "st_dot", "st_bar", "fl_list", "fl_lines", "fl_counts", "fl_favicons"]
    private var saved: [String: Any] = [:]
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        saved = [:]
        for key in keys {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        for key in keys {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle { group?.set(savedWidgetStyle, forKey: "widget:story_style") } else { group?.removeObject(forKey: "widget:story_style") }
        super.tearDown()
    }

    func test_datelineHidesClockWhenTimeIsOffWhileKeepingRailAndBead() throws {
        UserDefaults.standard.set("dateline", forKey: "st_row")
        UserDefaults.standard.set("off", forKey: "st_dot")
        UserDefaults.standard.set("none", forKey: "st_bar")
        let size = CGSize(width: 340, height: 72)

        func makeCell() -> FeedDetailTableCell {
            let cell = FeedDetailTableCell(style: .default, reuseIdentifier: "StoryCell")
            cell.frame = CGRect(origin: .zero, size: size)
            cell.storyTitle = "Dateline title"
            cell.storyAuthor = "Reporter"
            cell.storyTimestamp = 1_800_000_000
            cell.siteTitle = "Example"
            cell.feedColorBar = .systemBlue
            cell.feedColorBarTopBorder = .systemBlue
            cell.storyTextLayoutCache = StoryTextLayoutCache()
            cell.isRead = false
            cell.layoutIfNeeded()
            return cell
        }

        func renderDateline(time: String) -> (image: UIImage, fontSize: CGFloat) {
            UserDefaults.standard.set(time, forKey: "st_time")
            let cell = makeCell()
            let descriptor = cell.perform(NSSelectorFromString("fontDescriptorUsingPreferredSize:"),
                                          with: UIFont.TextStyle.caption1)?.takeUnretainedValue() as? UIFontDescriptor
            let fontSize = descriptor?.pointSize ?? UIFontDescriptor.preferredFontDescriptor(withTextStyle: .caption1).pointSize
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            let image = UIGraphicsImageRenderer(size: size, format: format).image { ctx in
                ThemeManager.shared.storyListBackgroundColor.setFill()
                ctx.fill(CGRect(origin: .zero, size: size))
                cell.layer.render(in: ctx.cgContext)
            }
            return (image, fontSize)
        }

        let withTime = renderDateline(time: "on")
        let withoutTime = renderDateline(time: "off")
        let railX = Int(StoryRowLayout.leadingWidth(fontSize: withoutTime.fontSize) + 6)
        let clockRect = CGRect(x: 8, y: 4, width: max(1, railX - 18), height: Int(size.height) - 8)
        let railRect = CGRect(x: max(0, railX - 6), y: 4, width: 12, height: Int(size.height) - 8)

        XCTAssertGreaterThan(nonBackgroundInkCount(in: withTime.image, rect: clockRect), 10,
                             "Dateline with st_time=on should draw clock ink in the leading column")
        XCTAssertEqual(nonBackgroundInkCount(in: withoutTime.image, rect: clockRect), 0,
                       "Dateline with st_time=off must not draw the clock")
        XCTAssertGreaterThan(nonBackgroundInkCount(in: withoutTime.image, rect: railRect), 20,
                             "Dateline with st_time=off must keep the rail and bead visible")
    }

    func test_largeFeedLayoutWrapsLongTitleToTwoLinesWhenEnabled() throws {
        UserDefaults.standard.set("large", forKey: "fl_list")
        UserDefaults.standard.set("hidden", forKey: "fl_counts")
        UserDefaults.standard.set("off", forKey: "fl_favicons")
        let size = CGSize(width: 240, height: 80)

        func renderLargeCell(title: String, lines: String) -> UIImage {
            UserDefaults.standard.set(lines, forKey: "fl_lines")
            let app = NewsBlurAppDelegate()
            let cell = FeedTableCell(style: .default, reuseIdentifier: "FeedCell")
            cell.appDelegate = app
            cell.frame = CGRect(origin: .zero, size: size)
            cell.feedTitle = title
            cell.neutralCount = 5
            cell.siteColor = .systemBlue
            cell.layoutIfNeeded()
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            return UIGraphicsImageRenderer(size: size, format: format).image { ctx in
                cell.layer.render(in: ctx.cgContext)
            }
        }

        let textRect = CGRect(x: 8, y: 2, width: 210, height: 76)
        let longTitle = "A Remarkably Long Publication Title That Must Wrap Across Two Lines"
        let oneLineSpan = verticalInkSpan(in: renderLargeCell(title: longTitle, lines: "one"), rect: textRect)
        let twoLineSpan = verticalInkSpan(in: renderLargeCell(title: longTitle, lines: "two"), rect: textRect)
        XCTAssertGreaterThan(twoLineSpan - oneLineSpan, 8,
                             "Large layout with fl_lines=two must wrap long feed names and place the unread caption below (one=\(oneLineSpan), two=\(twoLineSpan))")

        let shortOne = verticalInkSpan(in: renderLargeCell(title: "Blog", lines: "one"), rect: textRect)
        let shortTwo = verticalInkSpan(in: renderLargeCell(title: "Blog", lines: "two"), rect: textRect)
        XCTAssertEqual(shortOne, shortTwo, accuracy: 2)
    }

    private func rgbaPixels(from image: UIImage) -> (bytes: [UInt8], width: Int, height: Int) {
        guard let cg = image.cgImage else { return ([], 0, 0) }
        let width = cg.width
        let height = cg.height
        var bytes = [UInt8](repeating: 0, count: width * height * 4)
        let context = CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8,
                                bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        context?.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
        return (bytes, width, height)
    }

    private func isDifferentPixel(_ bytes: [UInt8], offset: Int, bg: (Int, Int, Int)) -> Bool {
        abs(Int(bytes[offset]) - bg.0) + abs(Int(bytes[offset + 1]) - bg.1) + abs(Int(bytes[offset + 2]) - bg.2) > 24
    }

    private func nonBackgroundInkCount(in image: UIImage, rect: CGRect) -> Int {
        let (bytes, width, height) = rgbaPixels(from: image)
        guard width > 0, height > 0 else { return 0 }
        let bgOffset = (min(height - 1, 2) * width + min(width - 1, 2)) * 4
        let bg = (Int(bytes[bgOffset]), Int(bytes[bgOffset + 1]), Int(bytes[bgOffset + 2]))
        let minX = max(0, Int(rect.minX)), maxX = min(width, Int(rect.maxX))
        let minY = max(0, Int(rect.minY)), maxY = min(height, Int(rect.maxY))
        var count = 0
        for y in minY..<maxY {
            for x in minX..<maxX where isDifferentPixel(bytes, offset: (y * width + x) * 4, bg: bg) {
                count += 1
            }
        }
        return count
    }

    private func verticalInkSpan(in image: UIImage, rect: CGRect) -> Double {
        let (bytes, width, height) = rgbaPixels(from: image)
        guard width > 0, height > 0 else { return 0 }
        let bgOffset = (min(height - 1, 2) * width + min(width - 1, 2)) * 4
        let bg = (Int(bytes[bgOffset]), Int(bytes[bgOffset + 1]), Int(bytes[bgOffset + 2]))
        let minX = max(0, Int(rect.minX)), maxX = min(width, Int(rect.maxX))
        let minY = max(0, Int(rect.minY)), maxY = min(height, Int(rect.maxY))
        var firstY: Int?
        var lastY: Int?
        for y in minY..<maxY {
            for x in minX..<maxX where isDifferentPixel(bytes, offset: (y * width + x) * 4, bg: bg) {
                if firstY == nil { firstY = y }
                lastY = y
                break
            }
        }
        guard let firstY, let lastY else { return 0 }
        return Double(lastY - firstY + 1)
    }
}
