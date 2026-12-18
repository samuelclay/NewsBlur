//
//  FeedListLayout.swift
//  NewsBlur
//
//  The twelve layouts of the feed list, the web's fl_list (media/css/reader/feed_list_layouts.css): where
//  counts, icons and folders sit and what a site's own color does. The choice itself lives in
//  ReaderAppearance.swift. FeedTableCell.m, FolderTitleView.m and UnreadCountView.m draw from these answers and
//  FeedsObjCViewController.m sizes rows and closes Cards' cards from them.
//
//  A layout changes where things sit and what a site's color does. How large, dark and heavy the text is and
//  what shape a count has stay with the other Feeds choices, which the preset of the same name sets.
//

import UIKit

@objcMembers
final class FeedListLayout: NSObject {
    // MARK: - Which layout

    /// The reader's feed list layout, by the web's name. "standard" is the list the app has always drawn.
    static var name: String { ReaderAppearance.value("fl_list") }

    private static func isOne(of names: String...) -> Bool {
        names.contains(name)
    }

    /// Mail, Dots, Spine and Terminal gray out a site with nothing to read and darken one with stories.
    static var graysReadSites: Bool { isOne(of: "mail", "dots", "spine", "terminal") }

    /// Airy, Ledger, Sidebar and Large draw folders as headings, with no folder icon.
    static var hidesFolderIcon: Bool { isOne(of: "airy", "ledger", "sidebar", "large") }

    /// Terminal and Tree put a disclosure arrow where the folder icon was.
    static var foldersUseDisclosure: Bool { isOne(of: "terminal", "tree") }

    /// Terminal is set in a fixed width face, with folders as paths and counts in brackets.
    static var usesMono: Bool { name == "terminal" }

    /// The Dots preset uses a dot for its default shape. The reader can still choose a numeric badge.
    static var countsAreDots: Bool { name == "dots" && ReaderAppearance.countsStyle == "square" }

    /// Ledger stands the counts in a column before the names.
    static var countsLead: Bool { name == "ledger" && ReaderAppearance.countsStyle != "hidden" }

    /// Tinted counts fills a site's unread badge with the site's color.
    static var tintsCounts: Bool { name == "tintcounts" }

    /// Color dots draws a dot of the site's color where its icon was.
    static var iconsAreColorDots: Bool { name == "colordots" }

    /// Spine runs the story list's color bar down the edge of each site.
    static var drawsSpine: Bool { name == "spine" }

    /// Large replaces a hidden badge with an unread caption instead (FeedTableCell.m).
    static var isLarge: Bool { name == "large" }
    static var showsUnreadLine: Bool { isLarge && ReaderAppearance.countsStyle == "hidden" }

    /// Sidebar shows what is open as an inset, rounded highlight in the accent color.
    static var isSidebar: Bool { name == "sidebar" }

    /// Cards makes each top folder a rounded card with its sites inside.
    static var isCards: Bool { name == "cards" }

    /// Tree runs a guide line down from each folder, with a tick out to everything inside it.
    static var isTree: Bool { name == "tree" }

    /// Whether a row draws in its own indent (Tree's guides, Cards' edges), so its content view covers the
    /// whole row and FeedTableCell.m moves the content over itself.
    static var drawsInIndent: Bool { isOne(of: "tree", "cards") }

    // MARK: - Geometry

    /// Sites start under their folder's name instead of indented from it (Airy, Ledger, Sidebar, Large, Cards).
    private static var flattensIndent: Bool { isOne(of: "airy", "ledger", "sidebar", "large", "cards") }

    /// How far a site's row is indented. `level` is how deep its folder is, one for a top folder.
    @objc(indentForLevel:width:)
    static func indent(level: Int, width: CGFloat) -> CGFloat {
        flattensIndent ? CGFloat(max(0, level - 1)) * 14 : CGFloat(level) * width
    }

    /// How far a folder's heading is indented. `depth` is zero for a top folder.
    @objc(folderIndentForDepth:)
    static func folderIndent(depth: Int) -> CGFloat {
        CGFloat(max(0, depth)) * (flattensIndent ? 14 : 28)
    }

    /// How much taller a site's row is than the standard row: Airy's air, and Large's second line.
    @objc(extraRowHeightForFontSize:compact:)
    static func extraRowHeight(fontSize: CGFloat, compact: Bool) -> CGFloat {
        switch name {
        case "airy": return 6
        case "large" where showsUnreadLine: return ceil(fontSize * 1.16) + (compact ? 2 : 6)
        default: return 0
        }
    }

    /// The margin between a card and the edge of the list, and the gap left under a card before the next.
    static let cardMargin: CGFloat = 8
    static let cardRadius: CGFloat = 11
    static let cardFootHeight: CGFloat = 8

    /// Whether a section of the feed list is one of the reader's own folders. Only those are cards, lose
    /// their icon or get a disclosure arrow; All Site Stories, Saved Stories and the rest keep their rows.
    @objc(isUserFolder:)
    static func isUserFolder(_ name: String) -> Bool {
        let special: Set<String> = ["everything", "infrequent", "dashboard", "discover_sites", "daily_briefing", "widget_stories",
                                    "read_stories", "river_global", "river_blurblogs", "saved_stories", "saved_searches",
                                    "try_feed", "interactions"]
        return !name.isEmpty && !special.contains(name) && !name.hasPrefix("trending:")
    }

    /// The top folder a folder belongs to: itself, or the first part of a nested folder's path.
    @objc(topFolderOf:)
    static func topFolder(of name: String) -> String {
        name.components(separatedBy: " ▸ ").first ?? name
    }

    // MARK: - Colors

    private static var theme: ThemeManager? { ThemeManager.shared }

    private static func themed(_ light: Int, _ sepia: Int, _ medium: Int, _ dark: Int) -> UIColor {
        theme?.color(fromLightRGB: light, sepiaRGB: UInt(sepia), mediumRGB: UInt(medium), darkRGB: UInt(dark)) ?? .gray
    }

    private static var isDark: Bool { theme?.isDarkTheme ?? false }

    /// A faint line in the list's text color: Tree's guides and the edge of a card.
    static var ruleColor: UIColor { themed(0xD9DAD5, 0xDCCDB6, 0x666668, 0x2E2E30) }

    /// What a card is made of, a step off the list.
    static var paperColor: UIColor { themed(0xFFFFFF, 0xFDF8EE, 0x565658, 0x1C1C1E) }

    static var siteBackgroundColor: UIColor { themed(0xF7F8F5, 0xF8ECD8, 0x48484A, 0x000000) }

    #if targetEnvironment(macCatalyst)
    /// WindowChrome.swift uses the same translucent sidebar in Gray and Black. Allow for
    /// the lighter material behind the transparent rows in FeedTableCell.m and FolderTitleView.m.
    static var sidebarCountBackgroundColor: UIColor {
        isDark ? UIColor(white: 0.2, alpha: 1) : siteBackgroundColor
    }
    #endif

    /// Sidebar's highlight leaves room for a white name and five readable strengths of the count.
    static var accentColor: UIColor { themed(0x255DA9, 0x255DA9, 0x2C62AF, 0x2C62AF) }

    /// The color of a site that has none of its own, and of an unread dot.
    static var neutralColor: UIColor { themed(0x8B8E86, 0x8B7B6B, 0xA5A39C, 0xA5A39C) }

    /// A site's color from its favicon_color, or nil when it has none.
    @objc(siteColorForHex:)
    static func siteColor(hex: String?) -> UIColor? {
        guard let hex, hex.count == 6, let value = UInt32(hex, radix: 16) else { return nil }
        return UIColor(red: CGFloat((value >> 16) & 0xFF) / 255, green: CGFloat((value >> 8) & 0xFF) / 255,
                       blue: CGFloat(value & 0xFF) / 255, alpha: 1)
    }

    /// Whether a site's color is pale, so dark text goes on it and it needs more ink to be read as text.
    @objc(colorIsLight:)
    static func colorIsLight(_ color: UIColor) -> Bool {
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0, alpha: CGFloat = 0
        color.getRed(&red, green: &green, blue: &blue, alpha: &alpha)
        return 0.299 * red + 0.587 * green + 0.114 * blue > 0.7
    }

    /// UnreadCountView.m applies the chosen strength to the badge, leaving the digit fully legible.
    @objc(countBadgeForFillColor:background:)
    static func countBadge(fillColor: UIColor, background: UIColor) -> UIColor {
        ReaderAppearance.mix(background, fillColor, amount: ReaderAppearance.countOpacity)
    }

    private static func luminance(_ color: UIColor) -> CGFloat {
        func linear(_ channel: CGFloat) -> CGFloat {
            channel <= 0.04045 ? channel / 12.92 : pow((channel + 0.055) / 1.055, 2.4)
        }
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0
        color.getRed(&red, green: &green, blue: &blue, alpha: nil)
        return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
    }

    /// UnreadCountView.m picks the ink with the higher contrast against the finished badge.
    @objc(countInkForBadgeColor:)
    static func countInk(badgeColor: UIColor) -> UIColor {
        let background = luminance(badgeColor) + 0.05
        let blackContrast = background / 0.05
        let whiteContrast = 1.05 / background
        return blackContrast > whiteContrast ? .black : .white
    }

    /// UnreadCountView.m draws bare counts directly on a feed, folder, card or selected row. Fading the
    /// digits themselves can make even the strongest choice illegible. Keep each color's hue and spread
    /// the five strengths over its readable range, allowing for antialiasing of the small numerals.
    @objc(plainCountInkForColor:background:)
    static func plainCountInk(color: UIColor, background: UIColor) -> UIColor {
        let ground = luminance(background) + 0.05
        let black = ground / 0.05, white = 1.05 / ground
        let lightInk = white > black
        let original = luminance(color) + 0.05
        let contrast = lightInk ? original / ground : ground / original
        let strongest = min(max(black, white), max(8, contrast))
        let strength = (ReaderAppearance.countOpacity - 0.5) * 2
        let target = min(5.4, strongest) + max(0, strongest - 5.4) * strength
        let desired = lightInk ? ground * target : ground / target
        let lighten = desired > original
        let end: UIColor = lighten ? .white : .black
        var low: CGFloat = 0, high: CGFloat = 1
        // Eight bisections resolve the mix to a single sRGB step.
        for _ in 0..<8 {
            let amount = (low + high) / 2
            let mixed = ReaderAppearance.mix(color, end, amount: amount)
            if (luminance(mixed) + 0.05 < desired) == lighten {
                low = amount
            } else {
                high = amount
            }
        }
        return ReaderAppearance.mix(color, end, amount: high)
    }

    /// A site's color as the list draws marks with it. A deep color would vanish into a dark list, so there
    /// it is lifted toward white.
    @objc(markColorForSiteColor:)
    static func markColor(siteColor: UIColor?) -> UIColor {
        let color = siteColor ?? neutralColor
        return isDark && !colorIsLight(color) ? ReaderAppearance.mix(color, .white, amount: 0.28) : color
    }

    /// A site's color pulled toward the list's text so it can be read as text. A pale color on a light list,
    /// or a deep one on a dark list, takes more of the text color.
    @objc(siteInkForSiteColor:)
    static func siteInk(siteColor: UIColor?) -> UIColor {
        let color = siteColor ?? neutralColor
        let ink = themed(0x000000, 0x2B2118, 0xFFFFFF, 0xFFFFFF)
        let needsMore = colorIsLight(color) != isDark
        return ReaderAppearance.mix(color, ink, amount: needsMore ? 0.52 : 0.28)
    }

    /// The tint of Large's tile behind a site's icon.
    @objc(tileColorForSiteColor:)
    static func tileColor(siteColor: UIColor?) -> UIColor {
        (siteColor ?? neutralColor).withAlphaComponent(0.16)
    }

    // MARK: - Large's second line

    private static let countFormatter: NumberFormatter = {
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        return formatter
    }()

    /// The unread count written out under a site's name: how many stories it has under the feed list's
    /// filter, "All read", or "Muted".
    @objc(unreadLineForCount:muted:)
    static func unreadLine(count: Int, muted: Bool) -> String {
        if muted { return NBLocalization.text("Muted") }
        if count <= 0 { return NBLocalization.text("All read") }
        let number = countFormatter.string(from: NSNumber(value: count)) ?? "\(count)"
        return String(format: NBLocalization.text("%@ unread"), number)
    }
}

/// The gap under a card in the Cards layout. The card itself is closed by its last site (FeedTableCell.m) or,
/// when no site is showing, by its heading (FolderTitleView.m), so a card has no more room under its last row
/// than above its first. FeedsObjCViewController.m gives this to the table as the footer of a top folder's
/// last section.
final class FeedListCardFootView: UIView {
    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        contentMode = .redraw
        isUserInteractionEnabled = false
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }
}
