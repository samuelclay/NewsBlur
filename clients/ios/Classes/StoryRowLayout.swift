//
//  StoryRowLayout.swift
//  NewsBlur
//
//  The sixteen row layouts of the story list, the web's st_row (media/css/reader/story_titles_rows.css): what
//  each one adds to a row, where it puts the pieces and what it draws the row on. The choice itself lives in
//  ReaderAppearance.swift. FeedDetailTableCell.m draws from these answers and FeedDetailObjCViewController.m
//  sizes rows from them, so a row is measured and drawn by the same numbers.
//
//  There are two kinds, as on the web. Reader, Inbox, Quiet, Terminal, Gazette, Section, Index, Tinted, Chip
//  and Card keep the standard row and dress it, so every Story titles choice still works under them. Timeline,
//  Front Page, Dateline, Block, Cover and Banner place the row's pieces themselves, so under them the byline's
//  Position and the image's Placement have nothing to move. Grid cards keep their own shape and take only a
//  layout's type (Gazette's serif).
//

import UIKit

@objcMembers
final class StoryRowLayout: NSObject {
    // MARK: - Which layout

    /// The reader's row layout for an explicit area (`.split` -> `ss_row`, `.titles` -> `st_row`).
    static func name(for area: ReaderAppearanceArea) -> String {
        ReaderAppearance.value("st_row", area: area)
    }

    /// The active per-style variant for an explicit area (`.split` -> `ss_variant`, `.titles` -> `st_variant`).
    static func variant(for area: ReaderAppearanceArea) -> String {
        ReaderAppearance.value("st_variant", area: area)
    }

    /// True when `area`'s row layout uses a fixed image frame (Cover, Duplex, or Card: Banner).
    static func usesFixedImageFrame(for area: ReaderAppearanceArea) -> Bool {
        let row = name(for: area)
        let v = variant(for: area)
        return row == "cover" || row == "duplex" || (row == "card" && v == "banner")
    }

    /// Where the story's image goes for `area`: "side", "below", "top", "cover", "duplex", or "none".
    static func imageMode(for area: ReaderAppearanceArea) -> String {
        let row = name(for: area)
        let v = variant(for: area)
        if row == "wire" { return "none" }
        if row == "gazette" && v == "front-page" { return "below" }
        if row == "card" && v == "banner" { return "top" }
        if row == "duplex" { return "duplex" }
        switch row {
        case "timeline": return "below"
        case "cover": return "cover"
        default: return "side"
        }
    }

    /// The reader's row layout, by the web's name. "standard" is the row the app has always drawn.
    static var name: String { name(for: ReaderAppearance.activeLinearArea) }

    /// The active per-style variant for story titles (`ss_variant` in Split, `st_variant` in List).
    static var variant: String { variant(for: ReaderAppearance.activeLinearArea) }

    private static func isOne(of names: String...) -> Bool {
        names.contains(name)
    }

    static var isWire: Bool { name == "wire" }
    static var isPullquote: Bool { name == "pullquote" }
    static var isDuplex: Bool { name == "duplex" }
    static var isFrontPage: Bool { name == "gazette" && variant == "front-page" }
    static var isBannerCard: Bool { name == "card" && variant == "banner" }
    static var usesFixedImageFrame: Bool { usesFixedImageFrame(for: ReaderAppearance.activeLinearArea) }
    static var usesItalicPullquotePreview: Bool { isPullquote }
    static var pullquoteIsClean: Bool { isPullquote && variant == "clean-quote" }
    static var duplexPhotoRight: Bool { isDuplex && variant == "img-right" }
    static var coverIsDuotone: Bool { name == "cover" && variant == "duotone" }
    static var chipIsOutline: Bool { name == "chip" && variant == "outline-chip" }
    static var tintedIsFramed: Bool { name == "tinted" && variant == "framed-tint" }
    static var sectionIsPill: Bool { name == "section" && variant == "pill-kicker" }
    static var datelineIsDashed: Bool { name == "dateline" && variant == "minimal-rail" }
    static var blockIsSlim: Bool { name == "block" && variant == "slim-stripe" }
    static var indexIsMono: Bool { name == "index" && variant == "mono-bold" }
    static var timelineIsCompactMedia: Bool { name == "timeline" && variant == "compact-media" }
    static var terminalIsClean: Bool { name == "terminal" && variant == "clean-mono" }
    static var wireTitlesOnly: Bool { isWire && (variant == "titles-only" || ReaderAppearance.linearValue(ReaderAppearance.previewTextKey) == "title") }

    /// Single-line row height for Wire across all 5 density steps.
    @objc(wireRowHeightForFontSize:)
    static func wireRowHeight(fontSize: CGFloat) -> CGFloat {
        let padV: CGFloat
        switch ReaderAppearance.linearValue(ReaderAppearance.titleSpacingKey) {
        case "tight": padV = 5
        case "compact": padV = 7
        case "roomy": padV = 13
        case "airy": padV = 17
        default: padV = 10
        }
        return ceil(max(30, fontSize * 1.35 + padV * 2))
    }

    /// Duplex image column width for a card of width `blockWidth`.
    @objc(duplexImageWidthForBlockWidth:)
    static func duplexImageWidth(blockWidth: CGFloat) -> CGFloat {
        max(96, min(176, (blockWidth * 0.42).rounded()))
    }

    /// Where a layout that places the pieces itself puts the byline, or nil when the reader's Position stands.
    static var forcedMetaPlace: String? {
        if isFrontPage { return "below" }
        if isBannerCard || isDuplex { return "above" }
        switch name {
        case "timeline": return "above"
        case "dateline", "block", "cover": return "below"
        default: return nil
        }
    }

    /// Gazette: Front Page writes the site as a wordmark over the headline, so the byline starts with the author.
    static var siteLeavesByline: Bool { isFrontPage }

    /// Dateline stands the time in its own column, so the byline has none.
    static var timeLeavesByline: Bool { name == "dateline" }

    /// Gazette sets the title and preview in a serif.
    static var usesSerif: Bool { name == "gazette" }

    /// Terminal sets the byline in a fixed width face.
    static var usesMonoByline: Bool { name == "terminal" }

    /// Wire drops a read story's title to regular weight.
    static var readDropsTitleWeight: Bool { isWire }

    /// Cover is a picture with a title on it, and has no preview.
    static var hidesPreview: Bool { name == "cover" }

    /// Only layouts that draw the site's favicon in their leading emblem omit the duplicate in the byline.
    static var hidesBylineFavicon: Bool {
        name == "timeline" || (name == "block" && !blockIsSlim)
    }

    /// Dateline's rail, Block's block, Pullquote's rail, Duplex's straight clipped bar, and Wire's dot replace the row bar.
    static var drawsOwnColorBar: Bool { isOne(of: "dateline", "block", "pullquote", "duplex", "wire") }

    /// The rule under a row: the table's own "rule", "none", Terminal's "dashed" or Gazette's "double".
    static var separator: String {
        switch name {
        case "terminal": return terminalIsClean ? "rule" : "dashed"
        case "gazette": return "double"
        case "dateline", "tinted", "card", "cover", "duplex": return "none"
        default: return "rule"
        }
    }

    /// Whether the table draws its own rule between rows.
    static var usesTableSeparator: Bool { separator == "rule" }

    // MARK: - The image

    /// Where the story's image goes: "side", "below" (Timeline, Gazette: Front Page), "top" (Card: Banner),
    /// "cover", "duplex" (flush 50/50 split card), or "none" (Wire).
    static var imageMode: String {
        imageMode(for: ReaderAppearance.activeLinearArea)
    }

    /// The image Placement the standard row's side image is drawn with. The layouts that put the image
    /// somewhere else have no side image, and Dateline and Block keep theirs on the trailing edge.
    @objc(sideImageStyle:)
    static func sideImageStyle(_ style: String) -> String {
        if imageMode != "side" { return "none" }
        if isOne(of: "dateline", "block") {
            return ["small_left": "small_right", "large_left": "large_right"][style] ?? style
        }
        return style
    }

    // FeedDetailTableCell.m and both row measurers need the same photo placement before fitting text.
    let previewMode: String
    let previewStyle: String
    let textWidth: CGFloat
    var addsToTextHeight: Bool { Self.name != "standard" || previewMode == "below" }

    @objc(initWithBoundsWidth:fontSize:imageStyle:river:timestamp:)
    init(boundsWidth: CGFloat, fontSize: CGFloat, imageStyle: String, river: Bool, timestamp: Int) {
        textWidth = Self.textBoundsWidth(boundsWidth: boundsWidth, fontSize: fontSize)
        let style = Self.sideImageStyle(imageStyle)
        #if targetEnvironment(macCatalyst)
        if !style.isEmpty && style != "none" {
            let width = StoryTextLayoutRequest.contentWidth(boundsWidth: textWidth, imageStyle: style, hasImage: true)
            // Keep enough room for a short phrase and, in mixed feeds, more than two ellipses.
            let titleWidth = 6.5 * (fontSize + 1) * ReaderAppearance.titleScale
            var bylineWidth: CGFloat = 0
            let site = river && ReaderAppearance.isLinearOn("st_site")
            let siteIcon = ReaderAppearance.isLinearOn("st_siteicon") && !Self.hidesBylineFavicon
            let author = ReaderAppearance.isLinearOn("st_author")
            let clock = ReaderAppearance.isLinearOn("st_time") && !Self.timeLeavesByline
            if site || siteIcon || author {
                // FeedDetailTableCell.m reserves an inset or a saved-story icon, then the favicon and names.
                let font = ReaderAppearance.bylineFont(strong: false)
                let hasTopByline = ReaderAppearance.storyRowHasTopByline(river: river, layoutActive: true)
                let padding: CGFloat = (!hasTopByline && ReaderAppearance.storyMetaPlace(river: river) != "between") ? 12 : 22
                let icon: CGFloat = siteIcon ? 20 : 0
                let names: CGFloat = (site && author) ? 2 : ((site || author) ? 1 : 0)
                if Self.usesMonoByline && clock && timestamp > 0 {
                    // Terminal's sortable stamp includes the whole calendar date for older stories.
                    let stamp = Self.stamp(timestamp: timestamp) as NSString
                    bylineWidth = padding + icon + ceil(stamp.size(withAttributes: [.font: font]).width) + 3 * names * font.pointSize
                } else {
                    bylineWidth = padding + icon + font.pointSize * (2 * names + (clock ? 2.5 : 0))
                }
            }
            if width < max(titleWidth, bylineWidth) {
                previewMode = "below"
                previewStyle = "none"
                return
            }
        }
        #endif
        previewMode = Self.imageMode
        previewStyle = style
    }

    /// Reader rounds even the tall, full-height preview in FeedDetailTableCell.m.
    @objc(sideImageRadius:)
    static func sideImageRadius(_ standard: CGFloat) -> CGFloat {
        switch name {
        case "reader": return 12
        case "section": return 4
        case "card": return 9
        default: return standard
        }
    }

    /// The height of the image under the text for a text column of this width: two to one for Timeline and
    /// sixteen to seven for Front Page, neither wider than the web lets it grow.
    @objc(bandHeightForWidth:)
    static func bandHeight(width: CGFloat) -> CGFloat {
        let size = bandSize(width: width)
        return size.height
    }

    @objc(bandSizeForWidth:)
    static func bandSize(width: CGFloat) -> CGSize {
        let front = isFrontPage
        let compactMedia = timelineIsCompactMedia
        let bandWidth = max(40, min(width, front ? 500 : (compactMedia ? 340 : 450)))
        let aspect: CGFloat = front ? (7.0 / 16.0) : (compactMedia ? 0.36 : 0.5)
        return CGSize(width: bandWidth, height: (bandWidth * aspect).rounded())
    }

    /// The corner radius of the image under the text.
    static var bandRadius: CGFloat { isFrontPage ? 4 : 12 }

    /// The space between the text and the image under it.
    static let bandGap: CGFloat = 8

    /// The height of Banner's picture across a card of this width: sixteen to six, capped where a wide list
    /// would make it too tall.
    @objc(topBandHeightForWidth:)
    static func topBandHeight(width: CGFloat) -> CGFloat {
        min((width * 6.0 / 16.0).rounded(), 154)
    }

    // MARK: - Geometry

    /// Whether the row is its own rounded block on the list (Tinted, Cover, Card, Duplex).
    static var drawsBlock: Bool { isOne(of: "tinted", "card", "cover", "duplex") }

    /// The margin around the row's content. Blocks sit apart from each other and from the list's edges.
    static var outerInsets: UIEdgeInsets {
        switch name {
        case "tinted", "cover": return UIEdgeInsets(top: 4, left: 10, bottom: 4, right: 10)
        case "duplex": return UIEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
        case "card": return isBannerCard
            ? UIEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
            : UIEdgeInsets(top: 5, left: 12, bottom: 5, right: 12)
        default: return .zero
        }
    }

    static var blockRadius: CGFloat { name == "tinted" ? 10 : 12 }

    private static func scale(fontSize: CGFloat) -> CGFloat {
        max(0.85, min(fontSize / 13, 1.5))
    }

    /// The width of the column a layout stands in front of the row: Timeline's avatar, Dateline's clock and
    /// rail, Block's block (or slim stripe variant) and Index's numeral.
    @objc(leadingWidthForFontSize:)
    static func leadingWidth(fontSize: CGFloat) -> CGFloat {
        let scale = scale(fontSize: fontSize)
        switch name {
        case "timeline": return ReaderAppearance.isLinearOn("st_siteicon") ? 38 : 0
        case "dateline": return ReaderAppearance.isLinearOn("st_time") ? (62 * scale).rounded() : 8
        case "block": return blockIsSlim ? 10 : (ReaderAppearance.isLinearOn("st_siteicon") ? 34 : 6)
        case "index": return (32 * scale).rounded()
        default: return 0
        }
    }

    /// The width left for the standard row inside the layout's margins and beside its leading column.
    @objc(textBoundsWidthForBoundsWidth:fontSize:)
    static func textBoundsWidth(boundsWidth: CGFloat, fontSize: CGFloat) -> CGFloat {
        let insets = outerInsets
        let inner = boundsWidth - insets.left - insets.right - leadingWidth(fontSize: fontSize)
        if isDuplex {
            let preview = ReaderAppearance.linearValue(ReaderAppearance.previewImageKey)
            let prefersImages = !preview.isEmpty && preview != "none"
            if prefersImages {
                return max(80, inner - duplexImageWidth(blockWidth: boundsWidth - insets.left - insets.right))
            }
            return max(80, inner - 10)
        }
        return max(80, inner)
    }

    /// The height of the line a kicker takes over the title (Section's label, Front Page's wordmark).
    static var kickerHeight: CGFloat { sectionIsPill ? 21 : 17 }

    /// The room Cover keeps over its title, and the least height a cover has.
    private static let coverTopRoom: CGFloat = 45
    private static let coverMinimumHeight: CGFloat = 150

    /// The row's height, given the height that fits its title and preview (StoryTextLayoutCache.swift, with
    /// any side image already allowed for). `contentWidth` is the text column's width, `hasImage` whether the
    /// story is expected to show an image, and `hasKicker` whether it has a line over its title.
    @objc(rowHeightForFittedHeight:contentWidth:boundsWidth:hasImage:hasKicker:)
    func rowHeight(fittedHeight: CGFloat, contentWidth: CGFloat, boundsWidth: CGFloat,
                   hasImage: Bool, hasKicker: Bool) -> CGFloat {
        if Self.isWire {
            return Self.wireRowHeight(fontSize: 14)
        }
        let insets = Self.outerInsets
        var height = fittedHeight
        if hasKicker { height += Self.kickerHeight }
        switch previewMode {
        case "below":
            if hasImage { height += Self.bandHeight(width: contentWidth) + Self.bandGap }
        case "top":
            if hasImage { height += Self.topBandHeight(width: boundsWidth - insets.left - insets.right) }
        case "cover":
            height = max(height + Self.coverTopRoom, Self.coverMinimumHeight)
        case "duplex":
            if hasImage { height = max(height, 128) }
        default:
            break
        }
        switch Self.name {
        case "timeline": height = max(height, 56)
        case "dateline": height = max(height, 52)
        case "pullquote": height += 14
        default: break
        }
        return ceil(height + insets.top + insets.bottom)
    }

    // MARK: - The kicker

    /// The line over the title: for Section the story's first tag, or its site where sites are shown; for
    /// Front Page the site as a wordmark. Empty when the row has none.
    @objc(kickerForStory:siteTitle:river:)
    static func kicker(story: NSDictionary?, siteTitle: String?, river: Bool) -> String {
        let site = river && ReaderAppearance.isLinearOn("st_site") ? (siteTitle ?? "") : ""
        if isFrontPage { return site }
        switch name {
        case "section":
            return firstTag(of: story) ?? site
        default:
            return ""
        }
    }

    /// Whether the kicker is the story's site, which then leaves the byline.
    @objc(kickerIsSiteForStory:)
    static func kickerIsSite(story: NSDictionary?) -> Bool {
        isFrontPage || (name == "section" && firstTag(of: story) == nil)
    }

    private static func firstTag(of story: NSDictionary?) -> String? {
        guard let tags = story?["story_tags"] as? [Any] else { return nil }
        for tag in tags {
            if let text = tag as? String {
                let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
                if !trimmed.isEmpty { return trimmed }
            }
        }
        return nil
    }

    // MARK: - Times and addresses

    private static let clockLock = NSLock()
    private static var clockCache: [String: [String]] = [:]
    private static let timeFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.dateStyle = .none
        formatter.timeStyle = .short
        return formatter
    }()
    private static let weekdayFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.setLocalizedDateFormatFromTemplate("EEE")
        return formatter
    }()
    private static let dayFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.setLocalizedDateFormatFromTemplate("MMMd")
        return formatter
    }()
    private static let stampTimeFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "HH:mm"
        return formatter
    }()
    private static let stampDayFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HH:mm"
        return formatter
    }()

    /// A story's time in the three pieces the layouts write, kept by timestamp and by today's date so drawing
    /// a row never formats a date twice: Dateline's lead and rest ("9:14" and "AM" today, "Fri" and "6:30 PM"
    /// this week, "Dec 4" and the time before that) and Terminal's sortable stamp ("09:14" today,
    /// "2026-12-04 18:30" before).
    private static func timePieces(timestamp: Int) -> [String] {
        let now = Date()
        let calendar = Calendar.current
        let key = "\(timestamp)|\(calendar.ordinality(of: .day, in: .era, for: now) ?? 0)"
        clockLock.lock()
        defer { clockLock.unlock() }
        if let cached = clockCache[key] { return cached }
        let date = Date(timeIntervalSince1970: TimeInterval(timestamp))
        let time = timeFormatter.string(from: date)
        let pieces: [String]
        if calendar.isDate(date, inSameDayAs: now) {
            // The clock without its AM or PM leads; a 24 hour clock has no second piece.
            let period = [timeFormatter.amSymbol, timeFormatter.pmSymbol].compactMap { $0 }.first { time.contains($0) } ?? ""
            let clock = period.isEmpty ? time : time.replacingOccurrences(of: period, with: "")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            pieces = [clock, period, stampTimeFormatter.string(from: date)]
        } else {
            let daysAgo = now.timeIntervalSince(date) / 86_400
            let day = daysAgo >= 0 && daysAgo < 6 ? weekdayFormatter.string(from: date) : dayFormatter.string(from: date)
            pieces = [day, time, stampDayFormatter.string(from: date)]
        }
        if clockCache.count > 512 { clockCache.removeAll(keepingCapacity: true) }
        clockCache[key] = pieces
        return pieces
    }

    @objc(clockLeadForTimestamp:)
    static func clockLead(timestamp: Int) -> String { timePieces(timestamp: timestamp)[0] }

    @objc(clockRestForTimestamp:)
    static func clockRest(timestamp: Int) -> String { timePieces(timestamp: timestamp)[1] }

    @objc(stampForTimestamp:)
    static func stamp(timestamp: Int) -> String { timePieces(timestamp: timestamp)[2] }

    /// A site's address as Terminal writes it: its host, without the scheme or a leading "www.".
    @objc(domainForFeed:)
    static func domain(feed: NSDictionary?) -> String {
        guard name == "terminal" else { return "" }
        let link = (feed?["feed_link"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? (feed?["feed_address"] as? String) ?? ""
        var host = link
        if let range = host.range(of: "://") { host = String(host[range.upperBound...]) }
        if host.lowercased().hasPrefix("www.") { host = String(host.dropFirst(4)) }
        return host.components(separatedBy: CharacterSet(charactersIn: "/?#")).first ?? ""
    }

    /// A story's number in Index: its place in the list, two digits wide.
    @objc(indexLabelForNumber:)
    static func indexLabel(number: Int) -> String {
        String(format: "%02d", number)
    }

    // MARK: - Colors

    private static var theme: ThemeManager? { ThemeManager.shared }

    private static func themed(_ light: Int, _ sepia: Int, _ medium: Int, _ dark: Int) -> UIColor {
        theme?.color(fromLightRGB: light, sepiaRGB: UInt(sepia), mediumRGB: UInt(medium), darkRGB: UInt(dark)) ?? .gray
    }

    private static var listColor: UIColor { theme?.storyListBackgroundColor ?? .systemBackground }

    private static var isSepia: Bool { theme?.effectiveTheme == ThemeStyleSepia }
    private static var isDark: Bool { theme?.isDarkTheme ?? false }

    /// A stronger rule than the one between rows: Terminal's dashes, Gazette's double rule, Dateline's rail
    /// and Banner's border.
    static var strongRuleColor: UIColor { themed(0xD3D0C6, 0xCBB9A1, 0x6D6D6D, 0x2B2B2B) }

    /// A quiet fill a shade off the list: an image that has not arrived, and a read Chip.
    static var fillColor: UIColor { themed(0xE9E8E2, 0xE7D6BE, 0x5A5A5A, 0x161616) }

    /// The read color of the marks a layout draws: a read Index numeral, a read Dateline bead.
    static var readMarkColor: UIColor { themed(0xB8B8B8, 0xB8A898, 0x8A8A8A, 0x505050) }

    /// What the rows lie on. Card lays a shade over the list so its cards, which keep the list's own color,
    /// stand off it.
    static var groundColor: UIColor {
        guard name == "card" || name == "duplex" else { return listColor }
        if isDark { return ReaderAppearance.mix(listColor, themed(0x000000, 0x000000, 0x000000, 0x1A1A1A), amount: 0.28) }
        if isSepia { return ReaderAppearance.mix(listColor, UIColor(red: 90 / 255.0, green: 70 / 255.0, blue: 40 / 255.0, alpha: 1), amount: 0.1) }
        return ReaderAppearance.mix(listColor, UIColor(red: 40 / 255.0, green: 36 / 255.0, blue: 20 / 255.0, alpha: 1), amount: 0.07)
    }

    /// StoryRowLayout.swift: ground shade for rows embedded on a custom card surface (DiscoverStoryTitleRowView.swift).
    @objc(groundColorForSurface:)
    static func groundColor(for surface: UIColor) -> UIColor {
        guard name == "card" || name == "duplex" else { return surface }
        if isDark {
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0
            if surface.getRed(&r, green: &g, blue: &b, alpha: nil), max(r, g, b) < 0.02 {
                return ReaderAppearance.mix(surface, themed(0x000000, 0x000000, 0x000000, 0x1A1A1A), amount: 0.28)
            }
            let amount: CGFloat = theme?.effectiveTheme == ThemeStyleDark ? 0.5 : 0.4
            return ReaderAppearance.mix(surface, .black, amount: amount)
        }
        if isSepia { return ReaderAppearance.mix(surface, UIColor(red: 90 / 255.0, green: 70 / 255.0, blue: 40 / 255.0, alpha: 1), amount: 0.1) }
        return ReaderAppearance.mix(surface, UIColor(red: 40 / 255.0, green: 36 / 255.0, blue: 20 / 255.0, alpha: 1), amount: 0.07)
    }

    /// The site's color pulled toward the theme's text, so it can be read as text.
    @objc(siteInkForColor:)
    static func siteInk(_ color: UIColor) -> UIColor {
        if isDark { return ReaderAppearance.mix(color, .white, amount: 0.42) }
        if isSepia { return ReaderAppearance.mix(color, UIColor(red: 0x2B / 255.0, green: 0x23 / 255.0, blue: 0x18 / 255.0, alpha: 1), amount: 0.3) }
        return ReaderAppearance.mix(color, .black, amount: 0.28)
    }

    /// What a block is filled with. Tinted washes the list in the site's color, lighter once read and
    /// stronger when open; Cover is the site's color, deepened, behind its picture; Card and Banner keep
    /// the list's own color.
    @objc(blockColorForSiteColor:read:selected:)
    static func blockColor(siteColor: UIColor, read: Bool, selected: Bool) -> UIColor {
        blockColor(siteColor: siteColor, read: read, selected: selected, surface: listColor)
    }

    @objc(blockColorForSiteColor:read:selected:surface:)
    static func blockColor(siteColor: UIColor, read: Bool, selected: Bool, surface: UIColor) -> UIColor {
        switch name {
        case "tinted":
            return ReaderAppearance.mix(surface, siteColor, amount: selected ? 0.2 : (read ? 0.04 : 0.11))
        case "cover":
            let background = ReaderAppearance.mix(siteColor, .black, amount: 0.45)
            return StoryCardPalette.fallbackColor(ReaderAppearance.overlayBackground(background))
        default:
            return selected ? themed(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) : surface
        }
    }

    /// The ring around an open story's block, in its site's color.
    @objc(selectionRingForSiteColor:)
    static func selectionRing(siteColor: UIColor) -> UIColor {
        ReaderAppearance.mix(siteColor, themed(0x111111, 0x333333, 0xD0D0D0, 0xCCCCCC), amount: 0.2)
    }

    /// Chip's pill: the site's color a little deepened, or pale once the story is read.
    @objc(chipColorForSiteColor:read:)
    static func chipColor(siteColor: UIColor, read: Bool) -> UIColor {
        read ? ReaderAppearance.mix(fillColor, siteColor, amount: 0.34) : ReaderAppearance.mix(siteColor, .black, amount: 0.14)
    }

    /// The tint behind Timeline's avatar.
    @objc(avatarColorForSiteColor:)
    static func avatarColor(siteColor: UIColor) -> UIColor {
        avatarColor(siteColor: siteColor, surface: listColor)
    }

    @objc(avatarColorForSiteColor:surface:)
    static func avatarColor(siteColor: UIColor, surface: UIColor) -> UIColor {
        ReaderAppearance.mix(surface, siteColor, amount: 0.16)
    }
}
