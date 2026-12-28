//
//  DiscoverStoryTitleRowView.swift
//  NewsBlur
//
//  Renders Discover feed card story previews and Describe headline rows with the
//  reader's native FeedDetailTableCell, StoryRowLayout, StoryTextLayoutCache, and
//  ReaderAppearance pipeline so cards match the user's chosen story titles style.
//

import ImageIO
import SwiftUI
import UIKit

// MARK: - Appearance Observer

// DiscoverStoryTitleRowView.swift shares one observer and layout cache across all visible
// List and Discover rows so unrelated UserDefaults writes never trigger SwiftUI re-renders.
@available(iOS 15.0, *)
@MainActor
final class StoryTitleAppearanceObserver: ObservableObject {
    static let shared = StoryTitleAppearanceObserver()

    @Published private(set) var revision: Int = 0
    let layoutCache = StoryTextLayoutCache()

    private var observers: [NSObjectProtocol] = []
    private var lastSignature: String

    private init() {
        lastSignature = Self.currentSignature()
        let center = NotificationCenter.default
        let names: [(Notification.Name, Any?)] = [
            (ReaderAppearance.didChangeNotification, nil),
            (DetailViewController.layoutDidChangeNotification, nil),
            (UserDefaults.didChangeNotification, UserDefaults.standard),
            (UIContentSizeCategory.didChangeNotification, nil),
        ]
        for (name, object) in names {
            let token = center.addObserver(forName: name, object: object, queue: .main) { [weak self] _ in
                Task { @MainActor [weak self] in
                    self?.refreshIfNeeded()
                }
            }
            observers.append(token)
        }
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    func refreshIfNeeded() {
        let signature = Self.currentSignature()
        guard signature != lastSignature else { return }
        lastSignature = signature
        layoutCache.removeAllLayouts()
        revision &+= 1
    }

    static func currentSignature(defaults: UserDefaults = .standard) -> String {
        let theme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
        let area = ReaderAppearance.activeLinearArea
        let visualKeys = ["st_color", "st_pcolor", "st_mcolor", "st_mweight", "st_msize", "st_meta", "st_bar"]
            .map { ReaderAppearance.value($0, area: area) }
            .joined(separator: ",")
        let textPref = defaults === UserDefaults.standard
            ? ReaderAppearance.value(ReaderAppearance.previewTextKey, area: area)
            : (defaults.string(forKey: ReaderAppearance.linearKey(ReaderAppearance.previewTextKey, for: area)) ?? "")
        let imagePref = defaults === UserDefaults.standard
            ? ReaderAppearance.value(ReaderAppearance.previewImageKey, area: area)
            : (defaults.string(forKey: ReaderAppearance.linearKey(ReaderAppearance.previewImageKey, for: area)) ?? "")
        let useSystemSize = defaults.bool(forKey: "use_system_font_size") ? "1" : "0"
        let contentSize = UIApplication.shared.preferredContentSizeCategory.rawValue
        return "\(theme)|\(area.rawValue)|\(ReaderAppearance.storyLayoutSignature)|\(visualKeys)|\(textPref)|\(imagePref)|\(useSystemSize)|\(contentSize)"
    }
}

// MARK: - Thumbnail & Favicon Cache

// DiscoverStoryTitleRowView.swift keeps a bounded in-memory cache of downsampled Discover
// thumbnails and failed URLs so scrolling stays smooth and missing images collapse cleanly.
@available(iOS 15.0, *)
@MainActor
final class DiscoverStoryImageCache {
    static let shared = DiscoverStoryImageCache()

    private let imageCache: NSCache<NSString, UIImage> = {
        let cache = NSCache<NSString, UIImage>()
        cache.countLimit = 120
        cache.totalCostLimit = 24 * 1_024 * 1_024
        return cache
    }()

    private let faviconCache: NSCache<NSString, UIImage> = {
        let cache = NSCache<NSString, UIImage>()
        cache.countLimit = 160
        return cache
    }()

    private var failedURLs = Set<String>()
    private var inFlight: [String: Task<UIImage?, Never>] = [:]
    private let maxFailedCount = 500

    static func normalizedImageURL(from raw: String?) -> URL? {
        guard var trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty else { return nil }
        if trimmed.hasPrefix("//") {
            trimmed = "https:" + trimmed
        }
        guard let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = url.host,
              !host.isEmpty else {
            return nil
        }
        return url
    }

    static func resolvedFaviconURL(from raw: String?) -> URL? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty else { return nil }
        if trimmed.hasPrefix("//") {
            return normalizedImageURL(from: trimmed)
        }
        let baseString = NewsBlurAppDelegate.shared()?.url ?? "https://www.newsblur.com"
        guard let resolved = URL(string: trimmed, relativeTo: URL(string: baseString))?.absoluteURL,
              let scheme = resolved.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = resolved.host,
              !host.isEmpty else {
            return nil
        }
        return resolved
    }

    func cachedImage(for url: URL) -> UIImage? {
        imageCache.object(forKey: url.absoluteString as NSString)
    }

    func hasFailed(_ url: URL) -> Bool {
        failedURLs.contains(url.absoluteString)
    }

    func cachedFeedFavicon(for feed: DiscoverPopularFeed) -> UIImage? {
        let key = feed.id as NSString
        if let cached = faviconCache.object(forKey: key) {
            return cached
        }
        if let faviconData = feed.faviconData,
           !faviconData.isEmpty,
           let data = Data(base64Encoded: faviconData),
           let decoded = UIImage(data: data),
           decoded.size.width > 0, decoded.size.height > 0 {
            faviconCache.setObject(decoded, forKey: key)
            return decoded
        }
        if let existing = NewsBlurAppDelegate.shared()?.getFavicon(feed.id),
           existing.size.width > 0, existing.size.height > 0 {
            return existing
        }
        if let url = Self.resolvedFaviconURL(from: feed.faviconUrl),
           let remote = cachedImage(for: url) {
            return remote
        }
        return nil
    }

    func loadImage(from url: URL, maxPixelSize: CGFloat = 960, session: URLSession = .shared) async -> UIImage? {
        let key = url.absoluteString
        if let cached = imageCache.object(forKey: key as NSString) {
            return cached
        }
        if failedURLs.contains(key) {
            return nil
        }
        if let existing = inFlight[key] {
            return await existing.value
        }

        // Unstructured task ensures one scrolling row disappearing does not cancel a shared fetch.
        let task = Task<UIImage?, Never> {
            let outcome = await Self.fetchAndDecode(url: url, maxPixelSize: maxPixelSize, session: session)
            self.inFlight.removeValue(forKey: key)
            switch outcome {
            case .loaded(let image):
                let cost = image.cgImage.map { $0.bytesPerRow * $0.height }
                    ?? Int(image.size.width * image.size.height * 4)
                self.imageCache.setObject(image, forKey: key as NSString, cost: max(cost, 1))
                return image
            case .failed:
                if self.failedURLs.count >= self.maxFailedCount {
                    self.failedURLs.removeAll(keepingCapacity: true)
                }
                self.failedURLs.insert(key)
                return nil
            case .cancelled:
                return nil
            }
        }
        inFlight[key] = task
        return await task.value
    }

    private enum FetchOutcome {
        case loaded(UIImage)
        case failed
        case cancelled
    }

    private nonisolated static func fetchAndDecode(url: URL, maxPixelSize: CGFloat, session: URLSession) async -> FetchOutcome {
        var request = URLRequest(url: url, cachePolicy: .returnCacheDataElseLoad, timeoutInterval: 15)
        request.setValue("image/*", forHTTPHeaderField: "Accept")
        do {
            let (data, response) = try await session.data(for: request)
            if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
                return .failed
            }
            guard !data.isEmpty, data.count <= 15 * 1_024 * 1_024 else {
                return .failed
            }
            guard let image = decodeImage(from: data, maxPixelSize: maxPixelSize) else {
                return .failed
            }
            return .loaded(image)
        } catch let error as URLError where error.code == .cancelled {
            return .cancelled
        } catch is CancellationError {
            return .cancelled
        } catch {
            return .failed
        }
    }

    private nonisolated static func decodeImage(from data: Data, maxPixelSize: CGFloat) -> UIImage? {
        let sourceOptions: [CFString: Any] = [kCGImageSourceShouldCache: false]
        if let source = CGImageSourceCreateWithData(data as CFData, sourceOptions as CFDictionary) {
            let downsampleOptions: [CFString: Any] = [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceShouldCacheImmediately: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: max(maxPixelSize, 64),
            ]
            if let cgImage = CGImageSourceCreateThumbnailAtIndex(source, 0, downsampleOptions as CFDictionary),
               cgImage.width > 0, cgImage.height > 0 {
                return UIImage(cgImage: cgImage)
            }
        }
        guard let fallback = UIImage(data: data),
              fallback.size.width > 0, fallback.size.height > 0 else {
            return nil
        }
        return fallback
    }
}

// MARK: - Row Configuration & Height Measurement

// DiscoverStoryTitleRowView.swift and FeedDetailCardView.swift use the same measurements and
// cell as FeedDetailObjCViewController.m. Discover defaults to an unread, single-feed row.
@available(iOS 15.0, *)
struct StoryTitleRowConfiguration {
    let storyID: String?
    let title: String
    let excerpt: String
    let authors: String
    let timestamp: Int
    let tags: [String]
    let siteTitle: String
    let rawFeedDict: [String: Any]
    let storyIndex: Int
    let textSizeOverride: FeedDetailTextSize?
    let expectsImage: Bool
    let storyImage: UIImage?
    let siteFavicon: UIImage?
    let isSelected: Bool
    let isLast: Bool
    let minHeight: CGFloat
    let appearanceRevision: Int
    let layoutCache: StoryTextLayoutCache
    var isRiver = false
    var isRead = false
    var isReadAvailable = false
    var isSaved = false
    var isShared = false
    var score: Int32 = 0
    var rowBackgroundColor: UIColor? = WindowLightSheetPalette.uiSurface

    static func currentTextSize(defaults: UserDefaults = .standard) -> FeedDetailTextSize {
        let raw = defaults === UserDefaults.standard
            ? ReaderAppearance.linearValue(ReaderAppearance.previewTextKey)
            : (defaults.string(forKey: ReaderAppearance.activeLinearKey(ReaderAppearance.previewTextKey)) ?? "")
        switch raw {
        case "short": return .short
        case "medium": return .medium
        case "long": return .long
        default: return .titleOnly
        }
    }

    static func prefersPreviewImages(defaults: UserDefaults = .standard) -> Bool {
        let pref = defaults === UserDefaults.standard
            ? ReaderAppearance.linearValue(ReaderAppearance.previewImageKey)
            : (defaults.string(forKey: ReaderAppearance.activeLinearKey(ReaderAppearance.previewImageKey)) ?? "")
        return !pref.isEmpty && pref != "none"
    }

    static func parseHexRGB(_ value: Any?) -> Int? {
        guard let raw = value as? String else { return nil }
        var cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleaned.hasPrefix("#") {
            cleaned.removeFirst()
        }
        guard cleaned.count == 6,
              cleaned.unicodeScalars.allSatisfy({ CharacterSet(charactersIn: "0123456789abcdefABCDEF").contains($0) }),
              let parsed = Int(cleaned, radix: 16) else {
            return nil
        }
        return parsed
    }

    static func feedColors(from rawFeedDict: [String: Any]) -> (bar: UIColor, topBorder: UIColor) {
        let fadeHex = parseHexRGB(rawFeedDict["favicon_fade"])
        let colorHex = parseHexRGB(rawFeedDict["favicon_color"])
        // DiscoverStoryTitleRowView.swift falls back between favicon_fade and favicon_color so Discover
        // feeds that return only favicon_color still render their brand color on the inset side bar.
        let bar = WindowLightSheetPalette.uiColor(hex: fadeHex ?? colorHex ?? 0x707070)
        let topBorder = WindowLightSheetPalette.uiColor(hex: colorHex ?? fadeHex ?? 0x505050)
        return (bar, topBorder)
    }

    var effectiveTextSize: FeedDetailTextSize {
        textSizeOverride ?? Self.currentTextSize()
    }

    var effectivePreview: String {
        (effectiveTextSize == .titleOnly || StoryRowLayout.hidesPreview) ? "" : excerpt
    }

    var formattedDate: String {
        guard timestamp > 0 else { return "" }
        return Utilities.formatShortDate(fromTimestamp: timestamp) ?? ""
    }

    var sanitizedAuthor: String {
        authors.replacingOccurrences(of: "\"", with: "")
    }

    private var storyDictionaryForKicker: NSDictionary? {
        tags.isEmpty ? nil : ["story_tags": tags]
    }

    func measuredHeight(forWidth boundsWidth: CGFloat, defaults: UserDefaults = .standard) -> CGFloat {
        guard boundsWidth.isFinite, boundsWidth > 0 else { return minHeight }

        let rawImageStyle = defaults === UserDefaults.standard
            ? ReaderAppearance.linearValue(ReaderAppearance.previewImageKey)
            : (defaults.string(forKey: ReaderAppearance.activeLinearKey(ReaderAppearance.previewImageKey)) ?? "")
        let fontDescriptor = ReaderAppearance.titleFontDescriptor(textStyle: UIFont.TextStyle.caption1.rawValue)
        let row = StoryRowLayout(boundsWidth: boundsWidth, fontSize: fontDescriptor.pointSize,
                                 imageStyle: rawImageStyle, river: isRiver, timestamp: timestamp)
        let imageStyle = row.previewStyle
        let hasSideImage = expectsImage && !imageStyle.isEmpty && imageStyle != "none"
        let comfortMargin: CGFloat = ReaderAppearance.titleComfortMargin
        let riverPadding = ReaderAppearance.storyRowTopPadding(river: isRiver, comfortMargin: comfortMargin)

        let paragraphStyle = NSMutableParagraphStyle()
        paragraphStyle.lineBreakMode = .byWordWrapping
        paragraphStyle.alignment = .left
        paragraphStyle.lineHeightMultiple = 0.95

        let contentWidth = max(40, StoryTextLayoutRequest.contentWidth(
            boundsWidth: row.textWidth,
            imageStyle: imageStyle,
            hasImage: hasSideImage
        ))

        let request = StoryTextLayoutRequest(
            title: title as NSString,
            preview: effectivePreview as NSString,
            contentWidth: contentWidth,
            fontPointSize: fontDescriptor.pointSize,
            textSize: Int(effectiveTextSize.rawValue),
            shortTitles: false,
            river: isRiver,
            comfortMargin: comfortMargin,
            riverPadding: riverPadding,
            hasImage: hasSideImage,
            read: isRead,
            paragraphStyle: paragraphStyle
        )

        let layout: StoryTextLayout
        if let cached = layoutCache.cachedLayout(for: request) {
            layout = cached
        } else {
            layout = request.measure()
            layoutCache.cacheLayout(layout, for: request)
        }

        var height = layout.fittedHeight
        if hasSideImage {
            let shapedHeight = ReaderAppearance.storyImageHeight(style: imageStyle)
            height = max(height, shapedHeight > 0 ? shapedHeight + 16 : 84)
        }
        if row.addsToTextHeight {
            let kicker = StoryRowLayout.kicker(story: storyDictionaryForKicker, siteTitle: siteTitle, river: isRiver)
            height = row.rowHeight(
                fittedHeight: height,
                contentWidth: contentWidth,
                boundsWidth: boundsWidth,
                hasImage: expectsImage,
                hasKicker: !kicker.isEmpty
            )
        }
        return max(ceil(height), minHeight)
    }

    @discardableResult
    func apply(to cell: FeedDetailTableCell, animatedReadState: Bool = false) -> Bool {
        let colors = Self.feedColors(from: rawFeedDict)
        let previewText = effectivePreview
        let storyDict = storyDictionaryForKicker

        cell.siteTitle = siteTitle
        cell.storyTitle = title
        // Pass nil (not "") when preview is empty so FeedDetailTableCell centers lone titles under top bylines.
        cell.storyContent = previewText.isEmpty ? nil : previewText
        cell.storyAuthor = sanitizedAuthor
        cell.storyDate = formattedDate
        cell.storyTimestamp = timestamp
        // Only pass storyHash when expecting an image so appDelegate's cache cannot inject an unmeasured thumbnail.
        cell.storyHash = expectsImage ? storyID : nil
        cell.storyImage = expectsImage ? storyImage : nil
        cell.expectsImage = expectsImage
        cell.clusterTier = nil

        cell.feedColorBar = colors.bar
        cell.feedColorBarTopBorder = colors.topBorder
        cell.siteFavicon = siteFavicon

        cell.storyKicker = StoryRowLayout.kicker(story: storyDict, siteTitle: siteTitle, river: isRiver)
        cell.storyKickerIsSite = StoryRowLayout.kickerIsSite(story: storyDict)
        cell.siteDomain = StoryRowLayout.domain(feed: rawFeedDict as NSDictionary)
        cell.storyIndex = storyIndex

        cell.storyScore = score
        cell.isSaved = isSaved
        cell.isShared = isShared
        cell.isReadAvailable = isReadAvailable
        cell.isShort = false
        cell.isRiverOrSocial = isRiver
        cell.isClusterStory = false
        cell.isDailyBriefingSummary = false
        cell.hasAlpha = false

        cell.textSize = effectiveTextSize
        cell.storyTextLayoutCache = layoutCache
        cell.rowBackgroundColor = rowBackgroundColor
        cell.hidesRowSeparator = isLast

        cell.isHighlighted = false
        if cell.isSelected != isSelected {
            cell.setSelected(isSelected, animated: false)
        }
        if animatedReadState && cell.isRead != isRead {
            cell.setRead(isRead, animated: true)
            return true
        }
        if cell.isRead != isRead {
            cell.isRead = isRead
        }
        cell.setNeedsDisplay()
        return false
    }
}

// MARK: - SwiftUI Row View

@available(iOS 15.0, *)
struct DiscoverStoryTitleRowView: View {
    enum AccessibilityMode {
        case story(id: String)
        case headline(feedID: String)
    }

    let feed: DiscoverPopularFeed
    let storyID: String?
    let title: String
    let excerpt: String
    let authors: String
    let timestamp: Int
    let imageUrls: [String]
    let tags: [String]
    let index: Int
    let textSizeOverride: FeedDetailTextSize?
    let isSelected: Bool
    let isLast: Bool
    let minHeight: CGFloat
    let appearanceRevision: Int
    let accessibilityMode: AccessibilityMode

    @Environment(\.displayScale) private var displayScale
    @State private var loadedImage: UIImage?
    @State private var loadedImageURL: String?
    @State private var failedImageURL: String?
    @State private var loadedFavicon: UIImage?
    @State private var loadedFaviconURL: String?

    private var imageCache: DiscoverStoryImageCache { .shared }
    private var appearance: StoryTitleAppearanceObserver { .shared }

    init(
        feed: DiscoverPopularFeed,
        story: DiscoverStory,
        index: Int,
        isSelected: Bool,
        isLast: Bool,
        appearanceRevision: Int
    ) {
        self.feed = feed
        self.storyID = story.id
        self.title = story.title
        self.excerpt = story.excerpt
        self.authors = story.authors
        self.timestamp = story.timestamp
        self.imageUrls = story.imageUrls
        self.tags = story.tags
        self.index = index
        self.textSizeOverride = nil
        self.isSelected = isSelected
        self.isLast = isLast
        self.minHeight = 44
        self.appearanceRevision = appearanceRevision
        self.accessibilityMode = .story(id: story.id)
    }

    init(
        feed: DiscoverPopularFeed,
        headline: DescribeResultStory,
        index: Int,
        isLast: Bool,
        appearanceRevision: Int
    ) {
        self.feed = feed
        self.storyID = nil
        self.title = headline.title
        self.excerpt = ""
        self.authors = ""
        self.timestamp = headline.date.map { Int($0.timeIntervalSince1970) } ?? 0
        self.imageUrls = []
        self.tags = []
        self.index = index
        self.textSizeOverride = .titleOnly
        self.isSelected = false
        self.isLast = isLast
        self.minHeight = 36
        self.appearanceRevision = appearanceRevision
        self.accessibilityMode = .headline(feedID: feed.id)
    }

    var body: some View {
        let prefersImages = StoryTitleRowConfiguration.prefersPreviewImages()
        let resolvedImageURL = prefersImages
            ? imageUrls.compactMap(DiscoverStoryImageCache.normalizedImageURL(from:)).first
            : nil
        let imageKey = resolvedImageURL?.absoluteString
        let cachedImage = resolvedImageURL.flatMap { imageCache.cachedImage(for: $0) }
        let activeImage = cachedImage ?? (loadedImageURL == imageKey ? loadedImage : nil)
        let imageFailed = (resolvedImageURL.map { imageCache.hasFailed($0) } ?? false)
            || (imageKey != nil && failedImageURL == imageKey)
        let expectsImage = prefersImages && resolvedImageURL != nil && !imageFailed

        let needsLeadingFavicon = StoryRowLayout.name == "timeline" || StoryRowLayout.name == "block"
        let cachedFavicon = imageCache.cachedFeedFavicon(for: feed)
        let resolvedFaviconURL = (needsLeadingFavicon && cachedFavicon == nil)
            ? DiscoverStoryImageCache.resolvedFaviconURL(from: feed.faviconUrl)
            : nil
        let faviconKey = resolvedFaviconURL?.absoluteString
        let activeFavicon = cachedFavicon ?? (loadedFaviconURL == faviconKey ? loadedFavicon : nil)

        let configuration = StoryTitleRowConfiguration(
            storyID: storyID,
            title: title,
            excerpt: excerpt,
            authors: authors,
            timestamp: timestamp,
            tags: tags,
            siteTitle: feed.feedTitle,
            rawFeedDict: feed.rawFeedDict,
            storyIndex: index,
            textSizeOverride: textSizeOverride,
            expectsImage: expectsImage,
            storyImage: activeImage,
            siteFavicon: activeFavicon,
            isSelected: isSelected,
            isLast: isLast,
            minHeight: minHeight,
            appearanceRevision: appearanceRevision,
            layoutCache: appearance.layoutCache
        )

        rowBody(configuration: configuration)
            .contentShape(Rectangle())
            .task(id: imageKey) {
                guard let url = resolvedImageURL,
                      imageCache.cachedImage(for: url) == nil,
                      !imageCache.hasFailed(url) else { return }
                let scale = max(displayScale, 1)
                let maxPixels = max(320, min(1200, 460 * scale))
                let downloaded = await imageCache.loadImage(from: url, maxPixelSize: maxPixels)
                guard !Task.isCancelled else { return }
                if let downloaded {
                    loadedImageURL = url.absoluteString
                    loadedImage = downloaded
                } else {
                    failedImageURL = url.absoluteString
                }
            }
            .task(id: faviconKey) {
                guard let url = resolvedFaviconURL,
                      imageCache.cachedImage(for: url) == nil,
                      !imageCache.hasFailed(url) else { return }
                let downloaded = await imageCache.loadImage(from: url, maxPixelSize: 64)
                guard !Task.isCancelled, let downloaded else { return }
                loadedFaviconURL = url.absoluteString
                loadedFavicon = downloaded
            }
    }

    @ViewBuilder
    private func rowBody(configuration: StoryTitleRowConfiguration) -> some View {
        switch accessibilityMode {
        case .story(let id):
            StoryTitleRow(configuration: configuration)
                .accessibilityHidden(true)
                .overlay(
                    storyAccessibilityOverlay(storyID: id, configuration: configuration),
                    alignment: .topLeading
                )
        case .headline(let feedID):
            let parts = [title, configuration.formattedDate].filter { !$0.isEmpty }
            StoryTitleRow(configuration: configuration)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(parts.joined(separator: ", "))
                .accessibilityIdentifier("discover-describe-headline-\(feedID)")
        }
    }

    // DiscoverStoryTitleRowView.swift preserves transparent staticText nodes for VoiceOver and
    // AddSiteUITests (discover-story-title-* and discover-story-excerpt-*) without drawing pixels.
    private func storyAccessibilityOverlay(storyID: String, configuration: StoryTitleRowConfiguration) -> some View {
        let bylineParts = [configuration.sanitizedAuthor, configuration.formattedDate].filter { !$0.isEmpty }
        return VStack(alignment: .leading, spacing: 0) {
            Text(title)
                .font(.caption2)
                .lineLimit(1)
                .accessibilityIdentifier("discover-story-title-\(storyID)")
            if !configuration.effectivePreview.isEmpty {
                Text(configuration.effectivePreview)
                    .font(.caption2)
                    .lineLimit(1)
                    .accessibilityIdentifier("discover-story-excerpt-\(storyID)")
            }
            if !bylineParts.isEmpty {
                Text(bylineParts.joined(separator: " \u{00B7} "))
                    .font(.caption2)
                    .lineLimit(1)
            }
        }
        .foregroundColor(.clear)
        .allowsHitTesting(false)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .clipped()
    }
}

// MARK: - UIViewRepresentable Host

@available(iOS 15.0, *)
struct StoryTitleRow: View {
    let configuration: StoryTitleRowConfiguration
    var width: CGFloat? = nil
    @State private var fallbackWidth: CGFloat = 340

    // DiscoverStoryTitleRowView.swift sizes every row explicitly from StoryTextLayoutCache rather
    // than relying on an availability-gated sizeThatFits witness (which iOS 26 collapses to 0pt
    // inside Button + LazyVGrid when attached to an iOS 15 UIViewRepresentable conformance).
    var body: some View {
        if let width = width, width.isFinite, width > 0 {
            row(width: width)
        } else {
            row(width: fallbackWidth)
                .background(
                    GeometryReader { proxy in
                        Color.clear
                            .onAppear { updateWidthIfNeeded(proxy.size.width) }
                            .onChange(of: proxy.size.width) { updateWidthIfNeeded($0) }
                    }
                )
        }
    }

    private func row(width: CGFloat) -> some View {
        let measuredHeight = configuration.measuredHeight(forWidth: width)
        return DiscoverStoryRowRepresentable(configuration: configuration, measuredHeight: measuredHeight)
            .frame(maxWidth: .infinity, minHeight: measuredHeight, maxHeight: measuredHeight, alignment: .leading)
    }

    private func updateWidthIfNeeded(_ newWidth: CGFloat) {
        guard newWidth.isFinite, newWidth > 0, abs(newWidth - fallbackWidth) > 0.5 else { return }
        fallbackWidth = newWidth
    }
}

@available(iOS 15.0, *)
private struct DiscoverStoryRowRepresentable: UIViewRepresentable {
    let configuration: StoryTitleRowConfiguration
    let measuredHeight: CGFloat

    func makeUIView(context: Context) -> DiscoverStoryRowHostView {
        let host = DiscoverStoryRowHostView()
        host.measuredHeight = measuredHeight
        host.renderedStoryID = configuration.storyID
        configuration.apply(to: host.cell, animatedReadState: false)
        return host
    }

    func updateUIView(_ uiView: DiscoverStoryRowHostView, context: Context) {
        let sameStory = uiView.renderedStoryID != nil && uiView.renderedStoryID == configuration.storyID
        uiView.renderedStoryID = configuration.storyID
        uiView.measuredHeight = measuredHeight
        let didAnimateRead = configuration.apply(to: uiView.cell, animatedReadState: sameStory)
        if !didAnimateRead {
            uiView.redrawCell()
        }
    }
}

// DiscoverStoryTitleRowView.swift disables MCSwipeTableViewCell's default pan recognizer so embedded
// FeedDetailTableCell previews never steal touches from vertical scrolls or Discover tab paging.
final class DiscoverStoryRowHostView: UIView {
    let cell = FeedDetailTableCell(style: .default, reuseIdentifier: "DiscoverStoryRow")
    var renderedStoryID: String?
    var measuredHeight: CGFloat = 44 {
        didSet {
            if abs(oldValue - measuredHeight) > 0.5 {
                invalidateIntrinsicContentSize()
            }
        }
    }

    override var intrinsicContentSize: CGSize {
        CGSize(width: UIView.noIntrinsicMetric, height: measuredHeight)
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        // DiscoverStoryTitleRowView.swift provides the row's accessible text in SwiftUI.
        // The rendering cell must not cover the enclosing button with a second accessibility target.
        accessibilityElementsHidden = true
        clipsToBounds = true
        backgroundColor = .clear

        cell.isUserInteractionEnabled = false
        cell.shouldDrag = false
        cell.mode = .none
        cell.selectionStyle = .none
        cell.contentMode = .redraw
        cell.gestureRecognizers?.forEach { $0.isEnabled = false }
        addSubview(cell)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        if cell.frame != bounds {
            cell.frame = bounds
            cell.contentView.frame = bounds
        }
        redrawCell()
    }

    func redrawCell() {
        guard bounds.width > 0, bounds.height > 0 else { return }
        cell.setNeedsDisplay()
        cell.contentView.subviews.forEach { subview in
            if subview.frame != bounds {
                subview.frame = bounds
            }
            subview.setNeedsDisplay()
        }
    }
}
