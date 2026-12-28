import XCTest
import UIKit

@testable import NewsBlur

final class Test_StoryTextLayoutCache: XCTestCase {
    func test_contentFontParagraphAndGeometryChangesCannotReusePreparedMeasurements() {
        let cache = StoryTextLayoutCache()
        let original = request()
        cache.cacheLayout(original.measure(), for: original)
        XCTAssertNotNil(cache.cachedLayout(for: request()))
        for changed in [request(title: "A changed title"), request(preview: "A changed preview"),
                        request(width: 180), request(pointSize: 18),
                        request(textSize: 1), request(short: true), request(river: false),
                        request(margin: 0), request(padding: 20), request(image: true),
                        request(lineHeight: 1.2)] {
            XCTAssertNil(cache.cachedLayout(for: changed))
        }
    }

    func test_readStoryDrawnInRegularWeightIsMeasuredApartFromTheUnreadStory() {
        let defaults = UserDefaults.standard
        let originalRow = defaults.object(forKey: "st_row")
        let originalRead = defaults.object(forKey: "st_read")
        let originalTitle = defaults.object(forKey: "st_title")
        defer {
            if let originalRow { defaults.set(originalRow, forKey: "st_row") } else { defaults.removeObject(forKey: "st_row") }
            if let originalRead { defaults.set(originalRead, forKey: "st_read") } else { defaults.removeObject(forKey: "st_read") }
            if let originalTitle { defaults.set(originalTitle, forKey: "st_title") } else { defaults.removeObject(forKey: "st_title") }
        }
        ReaderAppearance.set("standard", for: "st_row")
        ReaderAppearance.set("bold", for: "st_title")
        ReaderAppearance.set("weight", for: "st_read")
        let standardCache = StoryTextLayoutCache()
        let standardUnread = request()
        standardCache.cacheLayout(standardUnread.measure(), for: standardUnread)
        XCTAssertNotNil(standardCache.cachedLayout(for: request(read: true)))

        ReaderAppearance.set("wire", for: "st_row")
        let cache = StoryTextLayoutCache()
        let unread = request()
        cache.cacheLayout(unread.measure(), for: unread)
        // Wire drops read titles to regular weight, which wraps at different words, so the unread story's lines must not be reused.
        XCTAssertNil(cache.cachedLayout(for: request(read: true)))
        XCTAssertNotNil(cache.cachedLayout(for: request()))
    }

    func test_previewSizeWeightAndCompactSpacingAreMeasuredApart() {
        let defaults = UserDefaults.standard
        let keys = ["st_psize", "st_pweight", "st_preview", ReaderAppearance.titleSpacingKey]
        let previous = keys.map { defaults.object(forKey: $0) }
        defer { zip(keys, previous).forEach { defaults.set($1, forKey: $0) } }
        keys.forEach { defaults.removeObject(forKey: $0) }
        defaults.set("comfortable", forKey: ReaderAppearance.titleSpacingKey)

        let cache = StoryTextLayoutCache()
        let standard = request(textSize: 1)
        let twoLines = standard.measure()
        cache.cacheLayout(twoLines, for: standard)
        // A larger or heavier preview wraps at different words, so the standard preview's lines must not be reused.
        for (key, value) in [("st_psize", "xl"), ("st_pweight", "bold")] {
            defaults.set(value, forKey: key)
            XCTAssertNil(cache.cachedLayout(for: request(textSize: 1)), "\(key) changed the preview's font")
            defaults.removeObject(forKey: key)
        }
        XCTAssertNotNil(cache.cachedLayout(for: request(textSize: 1)))

        // With compact spacing a Short preview is one line, and its row is not the comfortable row's.
        defaults.set("compact", forKey: ReaderAppearance.titleSpacingKey)
        let compact = request(textSize: 1)
        XCTAssertNil(cache.cachedLayout(for: compact))
        XCTAssertLessThan(compact.measure().previewSize.height, twoLines.previewSize.height)
    }

    func test_splitAndListAreasCacheLayoutsIndependently() {
        let defaults = UserDefaults.standard
        let keys = ["st_row", "st_title", "ss_row", "ss_title",
                    ReaderAppearance.titleSpacingKey, ReaderAppearance.splitSpacingKey]
        let saved = Dictionary(uniqueKeysWithValues: keys.compactMap { k in defaults.object(forKey: k).map { (k, $0) } })
        defer {
            ReaderAppearance.activeTitlesAreaOverride = nil
            for key in keys {
                if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }
        keys.forEach { defaults.removeObject(forKey: $0) }

        ReaderAppearance.set("standard", for: "st_row")
        ReaderAppearance.set("comfortable", for: ReaderAppearance.titleSpacingKey)
        ReaderAppearance.set("standard", for: "ss_row")
        ReaderAppearance.set("comfortable", for: ReaderAppearance.splitSpacingKey)

        let cache = StoryTextLayoutCache()
        ReaderAppearance.activeTitlesAreaOverride = .titles
        let listReq = request(textSize: 1)
        cache.cacheLayout(listReq.measure(), for: listReq)

        // Switching to Split must never hit List's cached entry even when baseline settings match.
        ReaderAppearance.activeTitlesAreaOverride = .split
        XCTAssertNil(cache.cachedLayout(for: request(textSize: 1)),
                     "Split area request must not reuse a cached List entry")

        // Split compact spacing shrinks Split's measured preview without affecting List's cached measurement.
        ReaderAppearance.set("compact", for: ReaderAppearance.splitSpacingKey)
        let splitCompact = request(textSize: 1)
        cache.cacheLayout(splitCompact.measure(), for: splitCompact)
        XCTAssertLessThan(splitCompact.measure().previewSize.height, listReq.measure().previewSize.height)

        ReaderAppearance.activeTitlesAreaOverride = .titles
        XCTAssertNotNil(cache.cachedLayout(for: request(textSize: 1)),
                        "List cached layout must stay intact after Split changes")
    }

    func test_mutableInputsAreSnapshottedBeforeWorkerMeasurement() {
        let title = NSMutableString(string: "A short title")
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineHeightMultiple = 0.95
        let original = request(title: title, paragraph: paragraph)
        let expected = original.measure()
        title.append(String(repeating: " changed", count: 40))
        paragraph.lineHeightMultiple = 3
        let actual = original.measure()
        XCTAssertEqual(actual.titleSize, expected.titleSize)
        XCTAssertEqual(actual.previewSize, expected.previewSize)
        XCTAssertEqual(actual.fittedHeight, expected.fittedHeight)
        XCTAssertFalse(original.isEqual(request(title: title, paragraph: paragraph)))
    }

    func test_cancelledQueuedRowsReleaseCapturedTextWithoutWaitingForWorker() {
        let queue = DispatchQueue(label: "test.story-text-layout.cancel")
        queue.suspend()
        let cache = StoryTextLayoutCache(worker: queue)
        weak var first: StoryTextLayoutRequest?
        weak var last: StoryTextLayoutRequest?
        for index in 0..<100 {
            let item = request(title: "Queued story \(index)" as NSString)
            if index == 0 { first = item }
            if index == 99 { last = item }
            cache.prefetch([item], identifier: "row-\(index)")
            XCTAssertLessThanOrEqual(cache.pendingRowCount, 24)
            XCTAssertLessThanOrEqual(cache.pendingByteCost, 4 * 1_024 * 1_024)
        }
        XCTAssertNil(first, "The bounded queue must release displaced requests, including their text.")
        XCTAssertNotNil(last)
        cache.cancelPrefetch((0..<100).map { "row-\($0)" })
        XCTAssertNil(last, "Cancelling a dispatch block must not leave its captured story text retained.")
        XCTAssertEqual(cache.pendingRowCount, 0)
        queue.resume()
        queue.sync {}
        XCTAssertEqual(cache.cachedEntryCount, 0)
    }

    func test_cacheBoundsBothEntryCountAndActualTextCost() {
        let cache = StoryTextLayoutCache()
        let scalar = StoryTextLayout(titleSize: CGSize(width: 80, height: 15), previewSize: .zero, fittedHeight: 40, fittedGap: 2)
        for index in 0..<300 {
            cache.cacheLayout(scalar, for: request(title: "Cached story \(index)" as NSString))
            XCTAssertLessThanOrEqual(cache.cachedEntryCount, 256)
        }
        XCTAssertEqual(cache.cachedEntryCount, 256)
        XCTAssertNil(cache.cachedLayout(for: request(title: "Cached story 0")))
        XCTAssertNotNil(cache.cachedLayout(for: request(title: "Cached story 299")))

        cache.removeAllLayouts()
        for index in 0..<8 {
            let title = (String(repeating: "文", count: 524_288) + "\(index)") as NSString
            cache.cacheLayout(scalar, for: request(title: title))
            XCTAssertLessThanOrEqual(cache.cachedByteCost, 4 * 1_024 * 1_024)
        }
        XCTAssertEqual(cache.cachedEntryCount, 3, "Four 1 MiB strings plus request metadata exceed the 4 MiB budget.")
        let oversized = request(title: String(repeating: "文", count: 2_097_152) as NSString)
        cache.cacheLayout(scalar, for: oversized)
        cache.prefetch([oversized], identifier: "oversized")
        XCTAssertNil(cache.cachedLayout(for: oversized))
        XCTAssertEqual(cache.pendingRowCount, 0)
    }

    func test_backgroundMeasurementsPublishScalarsAndClearCancelsQueuedWork() {
        let queue = DispatchQueue(label: "test.story-text-layout.prepare")
        let cache = StoryTextLayoutCache(worker: queue)
        let item = request(title: "数学 العربية 👩🏽‍🔬")
        cache.prefetch([item], identifier: "row")
        queue.sync {}
        let actual = cache.cachedLayout(for: item)
        XCTAssertNotNil(actual)
        let expected = item.measure()
        XCTAssertEqual(actual?.titleSize, expected.titleSize)
        XCTAssertEqual(actual?.previewSize, expected.previewSize)
        XCTAssertEqual(actual?.fittedHeight, expected.fittedHeight)
        queue.suspend()
        cache.prefetch([request(title: "New content")], identifier: "next-row")
        cache.removeAllLayouts()
        queue.resume()
        queue.sync {}
        XCTAssertEqual(cache.cachedEntryCount, 0)
        XCTAssertEqual(cache.pendingRowCount, 0)
    }

    func test_clearingDuringActiveMeasurementRejectsItsResultAndAllowsFreshWork() throws {
        let queue = DispatchQueue(label: "test.story-text-layout.active-cancel")
        let cache = StoryTextLayoutCache(worker: queue)
        let title = "Active cancellation layout fixture 数学 العربية"
        let item = request(title: title as NSString)
        let entered = expectation(description: "Worker has measured title and still owns the request")
        let resume = DispatchSemaphore(value: 0)
        let probe = try TextMeasurementProbe(matching: [title]) { isMain in
            if !isMain {
                entered.fulfill()
                resume.wait()
            }
        }
        defer { probe.restore() }
        cache.prefetch([item], identifier: "row")
        wait(for: [entered], timeout: 5)

        cache.removeAllLayouts()
        resume.signal()
        queue.sync {}

        XCTAssertNil(cache.cachedLayout(for: item))
        XCTAssertEqual(cache.cachedEntryCount, 0)
        XCTAssertEqual(cache.pendingRowCount, 0)
        let fresh = request(title: "Replacement content after cancellation")
        cache.prefetch([fresh], identifier: "row")
        queue.sync {}
        XCTAssertNotNil(cache.cachedLayout(for: fresh))
    }

    private func request(title: NSString = "A measured title", preview: NSString = "A paragraph with enough text to wrap onto several lines and exercise the exact title-dependent preview bounds.",
                         width: CGFloat = 250, pointSize: CGFloat = 13,
                         textSize: Int = 2, short: Bool = false, river: Bool = true,
                         margin: CGFloat = 10, padding: CGFloat = 30, image: Bool = false, read: Bool = false,
                         lineHeight: CGFloat = 0.95, paragraph: NSParagraphStyle? = nil) -> StoryTextLayoutRequest {
        let style = NSMutableParagraphStyle()
        style.lineBreakMode = .byWordWrapping
        style.alignment = .left
        style.lineHeightMultiple = lineHeight
        return StoryTextLayoutRequest(title: title, preview: preview, contentWidth: width,
            fontPointSize: pointSize, textSize: textSize, shortTitles: short,
            river: river, comfortMargin: margin, riverPadding: padding, hasImage: image,
            read: read, paragraphStyle: paragraph ?? style)
    }
}
