// StoryTextLayoutCache.swift prepares the existing native cell's exact text measurements.
import UIKit

@objcMembers final class StoryTextLayout: NSObject {
    let titleSize: CGSize
    let previewSize: CGSize
    /// The row height that holds this text with the row's standard padding. FeedDetailObjCViewController.m
    /// gives the row this height, so a row is as tall as its own title and preview, as on the web.
    let fittedHeight: CGFloat
    /// The space above the text in a row of exactly the fitted height.
    let fittedGap: CGFloat

    /// Space between the title (and a byline under it) and the preview, as on the web's story titles.
    static let previewLead: CGFloat = 4

    init(titleSize: CGSize, previewSize: CGSize, fittedHeight: CGFloat, fittedGap: CGFloat) {
        self.titleSize = titleSize
        self.previewSize = previewSize
        self.fittedHeight = fittedHeight
        self.fittedGap = fittedGap
    }

    /// The space above the text in a row of the given height. A row taller than its text (one held open by
    /// its image) centers the text.
    @objc(contentGapForBoundsHeight:)
    func contentGap(boundsHeight: CGFloat) -> CGFloat {
        previewSize.height > 0 ? max((boundsHeight - fittedHeight) / 2 + fittedGap, 2) : 0
    }
}

@objcMembers final class StoryTextLayoutRequest: NSObject {
    private let title: NSString
    private let preview: NSString
    private let contentWidth: CGFloat
    private let titleFont: UIFont
    private let previewFont: UIFont
    private let textSize: Int
    private let shortTitles: Bool
    private let river: Bool
    private let comfortMargin: CGFloat
    private let riverPadding: CGFloat
    private let hasImage: Bool
    private let paragraphStyle: NSParagraphStyle
    // StoryTextLayoutCache.swift: the Story titles choices (ReaderAppearance.swift) that move or resize the text.
    private let area: ReaderAppearanceArea
    private let topLine: Bool
    private let bottomReserve: CGFloat
    private let betweenReserve: CGFloat
    // StoryTextLayoutCache.swift: compact spacing shortens a Short preview to one line.
    private let compact: Bool
    private let requestHash: Int
    let byteCost: Int

    convenience init(title: NSString, preview: NSString, contentWidth: CGFloat,
                     fontPointSize: CGFloat, textSize: Int, shortTitles: Bool, river: Bool,
                     comfortMargin: CGFloat, riverPadding: CGFloat, hasImage: Bool, read: Bool = false,
                     paragraphStyle: NSParagraphStyle) {
        self.init(title: title, preview: preview, contentWidth: contentWidth,
                  fontPointSize: fontPointSize, textSize: textSize, shortTitles: shortTitles, river: river,
                  comfortMargin: comfortMargin, riverPadding: riverPadding, hasImage: hasImage, read: read,
                  paragraphStyle: paragraphStyle, layoutActive: true)
    }

    init(title: NSString, preview: NSString, contentWidth: CGFloat,
         fontPointSize: CGFloat, textSize: Int, shortTitles: Bool, river: Bool,
         comfortMargin: CGFloat, riverPadding: CGFloat, hasImage: Bool, read: Bool = false,
         paragraphStyle: NSParagraphStyle, layoutActive: Bool) {
        // StoryTextLayoutCache.swift keeps NSString's exact UTF-16, including a preview cut at its 500-unit limit.
        self.title = title.copy() as! NSString
        self.preview = preview.copy() as! NSString
        self.contentWidth = contentWidth
        // StoryTextLayoutCache.swift snapshots the active linear area (Split vs List) so switching modes never serves stale heights.
        area = ReaderAppearance.activeLinearArea
        // StoryTextLayoutCache.swift measures with the font FeedDetailTableCell.m draws: a read story can use a lighter one.
        titleFont = ReaderAppearance.titleFont(size: fontPointSize + 1, read: read, layoutActive: layoutActive)
        previewFont = ReaderAppearance.previewFont(size: fontPointSize - 1, layoutActive: layoutActive)
        let metaPlace = ReaderAppearance.storyMetaPlace(river: river, layoutActive: layoutActive)
        topLine = ReaderAppearance.storyRowHasTopByline(river: river, layoutActive: layoutActive)
        bottomReserve = ReaderAppearance.storyRowBottomReserve(place: metaPlace, river: river, layoutActive: layoutActive)
        betweenReserve = ReaderAppearance.storyRowBetweenReserve(place: metaPlace)
        compact = ReaderAppearance.titleSpacingIsCompact
        self.textSize = textSize
        self.shortTitles = shortTitles
        self.river = river
        self.comfortMargin = comfortMargin
        self.riverPadding = riverPadding
        self.hasImage = hasImage
        self.paragraphStyle = paragraphStyle.copy() as! NSParagraphStyle
        byteCost = (title.length + preview.length) * 2 + 1_024
        var hasher = Hasher()
        hasher.combine(area.rawValue)
        hasher.combine(title.hash)
        hasher.combine(preview.hash)
        hasher.combine(contentWidth)
        hasher.combine(fontPointSize)
        hasher.combine(textSize)
        hasher.combine(shortTitles)
        hasher.combine(river)
        hasher.combine(comfortMargin)
        hasher.combine(riverPadding)
        hasher.combine(hasImage)
        hasher.combine(paragraphStyle.hash)
        hasher.combine(titleFont.fontName)
        hasher.combine(titleFont.pointSize)
        hasher.combine(previewFont.fontName)
        hasher.combine(previewFont.pointSize)
        hasher.combine(compact)
        hasher.combine(topLine)
        hasher.combine(bottomReserve)
        hasher.combine(betweenReserve)
        requestHash = hasher.finalize()
        super.init()
    }

    override var hash: Int { requestHash }

    override func isEqual(_ object: Any?) -> Bool {
        guard let other = object as? StoryTextLayoutRequest else { return false }
        return area == other.area
            && title.isEqual(other.title) && preview.isEqual(other.preview)
            && contentWidth == other.contentWidth
            && titleFont.isEqual(other.titleFont) && previewFont.isEqual(other.previewFont)
            && textSize == other.textSize && shortTitles == other.shortTitles && river == other.river
            && comfortMargin == other.comfortMargin && riverPadding == other.riverPadding
            && hasImage == other.hasImage && paragraphStyle.isEqual(other.paragraphStyle)
            && topLine == other.topLine && bottomReserve == other.bottomReserve
            && betweenReserve == other.betweenReserve && compact == other.compact
    }

    @objc(contentWidthForBoundsWidth:imageStyle:hasImage:)
    class func contentWidth(boundsWidth: CGFloat, imageStyle: String, hasImage: Bool) -> CGFloat {
        let left = ["small_left", "large_left"].contains(imageStyle)
        let imageWidth = ReaderAppearance.storyImageWidth(style: imageStyle)
        let margin = ReaderAppearance.storyImageHorizontalMargin(style: imageStyle,
                                                                 drawsOwnColorBar: StoryRowLayout.drawsOwnColorBar)
        var width = boundsWidth - 24 - 18 - margin + ReaderAppearance.storyDotShift
        if left || (imageStyle != "none" && hasImage) { width -= imageWidth }
        return width
    }

    /// How many lines of preview each preview length shows, as the web's split view does (story_titles.css).
    private var previewLines: CGFloat {
        if shortTitles { return 1 }
        switch textSize {
        // With compact spacing a Short preview is a single line, as on the web.
        case 1: return compact ? 1 : 2
        case 3: return 5
        default: return 3
        }
    }

    func measure() -> StoryTextLayout {
        // StoryTextLayoutCache.swift preserves FeedDetailTableCell.m's bounding rectangles and drawing options.
        // The text is capped by lines, never by a row height: the row is sized to the text (fittedHeight), so
        // one measurement serves both the row's height and its drawing.
        let options: NSStringDrawingOptions = [.truncatesLastVisibleLine, .usesLineFragmentOrigin]
        let lineScale = paragraphStyle.lineHeightMultiple > 0 ? paragraphStyle.lineHeightMultiple : 1
        let titleLines: CGFloat = shortTitles ? 2 : 4
        let titleStarted = ReaderPerformance.start()
        let titleSize = title.boundingRect(
            with: CGSize(width: contentWidth, height: ceil(titleFont.lineHeight * lineScale * titleLines) + 1),
            options: options,
            attributes: [.font: titleFont, .paragraphStyle: paragraphStyle], context: nil).size
        if titleStarted > 0 { ReaderPerformance.finish("story.title.layout", since: titleStarted) }
        var previewSize = CGSize.zero
        let topEdge = topLine ? riverPadding : 0
        // Padding above and below the text. A comfortable row (comfortMargin) breathes a little more.
        let pad = 8 + comfortMargin / 2
        // FeedDetailTableCell.m keeps the title within 6 points of a byline that leads the row.
        let gap = topLine ? 6 : pad
        let fitted: CGFloat
        if preview.length > 0 {
            let previewStarted = ReaderPerformance.start()
            previewSize = preview.boundingRect(
                with: CGSize(width: contentWidth, height: ceil(previewFont.lineHeight * lineScale * previewLines) + 1),
                options: options,
                attributes: [.font: previewFont, .paragraphStyle: paragraphStyle], context: nil).size
            if previewStarted > 0 { ReaderPerformance.finish("story.preview.layout", since: previewStarted) }
            let block = titleSize.height + betweenReserve + StoryTextLayout.previewLead + previewSize.height
            fitted = topEdge + gap + block + pad + bottomReserve + comfortMargin
        } else if topLine {
            // FeedDetailTableCell.m centers a lone title under a byline that leads the row.
            fitted = riverPadding + titleSize.height + 8 + bottomReserve + comfortMargin
        } else {
            // FeedDetailTableCell.m starts a lone title 14 points under the row's top padding.
            fitted = 14 + riverPadding + titleSize.height + betweenReserve + 6 + bottomReserve + comfortMargin
        }
        return StoryTextLayout(titleSize: titleSize, previewSize: previewSize,
                               fittedHeight: ceil(fitted), fittedGap: gap)
    }
}

@objcMembers final class StoryTextLayoutCache: NSObject {
    private struct Entry {
        let layout: StoryTextLayout
        var lastUse: UInt64
    }
    private final class Work {
        let identifier: String
        let requests: [StoryTextLayoutRequest]
        let cost: Int
        var cancelled = false
        init(identifier: String, requests: [StoryTextLayoutRequest]) {
            self.identifier = identifier
            self.requests = requests
            cost = requests.reduce(0) { $0 + $1.byteCost }
        }
    }

    private let lock = NSLock()
    private let worker: DispatchQueue
    private var entries = [StoryTextLayoutRequest: Entry]()
    private var entryCost = 0
    private var clock: UInt64 = 0
    private var pending = [String: Work]()
    private var order = [String]()
    private var active: Work?
    private var draining = false
    private var memoryObserver: NSObjectProtocol?
    private let countLimit = 256
    private let costLimit = 4 * 1_024 * 1_024
    private let pendingLimit = 24

    override convenience init() {
        self.init(worker: DispatchQueue(label: "com.newsblur.story-text-layout", qos: .userInitiated))
    }

    @nonobjc init(worker: DispatchQueue) {
        self.worker = worker
        super.init()
        memoryObserver = NotificationCenter.default.addObserver(
            forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: nil
        ) { [weak self] _ in self?.removeAllLayouts() }
    }

    deinit {
        if let memoryObserver { NotificationCenter.default.removeObserver(memoryObserver) }
    }

    @objc(cachedLayoutForRequest:)
    func cachedLayout(for request: StoryTextLayoutRequest) -> StoryTextLayout? {
        locked {
            guard var entry = entries[request] else { return nil }
            clock &+= 1
            entry.lastUse = clock
            entries[request] = entry
            return entry.layout
        }
    }

    @objc(cacheLayout:forRequest:)
    func cacheLayout(_ layout: StoryTextLayout, for request: StoryTextLayoutRequest) {
        locked { store(layout, for: request) }
    }

    func prefetch(_ requests: [StoryTextLayoutRequest], identifier: String) {
        let shouldStart: Bool = locked {
            let missing = Array(requests.prefix(2)).filter { entries[$0] == nil }
            guard !missing.isEmpty else { return false }
            if let work = pending[identifier], work.requests == missing { return false }
            if let active, !active.cancelled, active.identifier == identifier, active.requests == missing { return false }
            let work = Work(identifier: identifier, requests: missing)
            guard work.cost <= costLimit else { return false }
            removePending(identifier)
            if active?.identifier == identifier { active?.cancelled = true }
            while !order.isEmpty && (pending.count + (active == nil ? 0 : 1) >= pendingLimit
                                    || pendingCost + work.cost > costLimit) {
                removePending(order[0])
            }
            guard pending.count + (active == nil ? 0 : 1) < pendingLimit,
                  pendingCost + work.cost <= costLimit else { return false }
            pending[identifier] = work
            order.append(identifier)
            guard !draining else { return false }
            draining = true
            return true
        }
        if shouldStart {
            // StoryTextLayoutCache.swift queues one drain, so cancelled jobs do not retain captured strings in blocks.
            worker.async { [weak self] in self?.drain() }
        }
    }

    func cancelPrefetch(_ identifiers: [String]) {
        locked {
            for identifier in identifiers {
                removePending(identifier)
                if active?.identifier == identifier { active?.cancelled = true }
            }
        }
    }

    func removeAllLayouts() {
        locked {
            entries.removeAll()
            entryCost = 0
            pending.removeAll()
            order.removeAll()
            active?.cancelled = true
        }
    }

    @nonobjc var cachedEntryCount: Int { locked { entries.count } }
    @nonobjc var cachedByteCost: Int { locked { entryCost } }
    @nonobjc var pendingRowCount: Int { locked { pending.count + (active == nil ? 0 : 1) } }
    @nonobjc var pendingByteCost: Int { locked { pendingCost } }

    private var pendingCost: Int { pending.values.reduce(active?.cost ?? 0) { $0 + $1.cost } }

    private func removePending(_ identifier: String) {
        pending.removeValue(forKey: identifier)
        order.removeAll { $0 == identifier }
    }

    private func drain() {
        while let work: Work = locked({
            guard let identifier = order.first, let work = pending[identifier] else {
                draining = false
                return nil
            }
            removePending(identifier)
            active = work
            return work
        }) {
            autoreleasepool {
                for request in work.requests {
                    guard locked({ !work.cancelled && entries[request] == nil }) else { continue }
                    // StoryTextLayoutCache.swift never holds its lock while Core Text measures or opens fallback fonts.
                    let layout = request.measure()
                    locked {
                        if !work.cancelled { store(layout, for: request) }
                    }
                }
            }
            locked { active = nil }
        }
    }

    private func store(_ layout: StoryTextLayout, for request: StoryTextLayoutRequest) {
        guard request.byteCost <= costLimit else { return }
        if entries.removeValue(forKey: request) != nil { entryCost -= request.byteCost }
        while !entries.isEmpty && (entries.count >= countLimit || entryCost + request.byteCost > costLimit) {
            guard let oldest = entries.min(by: { $0.value.lastUse < $1.value.lastUse })?.key else { break }
            entries.removeValue(forKey: oldest)
            entryCost -= oldest.byteCost
        }
        clock &+= 1
        entries[request] = Entry(layout: layout, lastUse: clock)
        entryCost += request.byteCost
    }

    @nonobjc private func locked<T>(_ body: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }
        return body()
    }
}
