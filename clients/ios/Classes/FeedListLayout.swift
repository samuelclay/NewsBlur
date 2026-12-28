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

    /// The active per-style variant for the feed list.
    static var variant: String { ReaderAppearance.value("fl_variant") }

    private static func isOne(of names: String...) -> Bool {
        names.contains(name)
    }

    /// Mail, Dots, Spine, Terminal, Index and Meter gray out a site with nothing to read and darken one with stories.
    static var graysReadSites: Bool { isOne(of: "mail", "dots", "spine", "terminal", "index", "meter") }

    /// Folders keep their icons unless the reader explicitly turns Folder icons off (Terminal defaults off).
    static var hidesFolderIcon: Bool { !ReaderAppearance.isOn("fl_foldericons") }

    /// Terminal shows a disclosure arrow when Folder icons are off; turning Folder icons on draws real folder icons.
    static var foldersUseDisclosure: Bool { name == "terminal" && !ReaderAppearance.isOn("fl_foldericons") }

    /// Terminal is set in a fixed width face, with folders as paths and optional counts in brackets.
    static var usesMono: Bool { name == "terminal" }
    static var usesTerminalBrackets: Bool { name == "terminal" && variant != "plain" }

    /// Index uses serif typography, italic double-ruled folder headings, and dotted leader lines.
    static var isIndex: Bool { name == "index" }
    static var usesSerif: Bool { name == "index" }

    /// Mail draws a blue unread dot and hairline separators.
    static var isMail: Bool { name == "mail" }
    static var mailUnreadOnlyFade: Bool { name == "mail" && variant == "unread-only" }
    static var mailUnreadDotColor: UIColor { UIColor(red: 0x2F / 255.0, green: 0x7D / 255.0, blue: 0xE1 / 255.0, alpha: 1) }

    /// Shelf draws compact rounded tile cards per feed.
    static var isShelf: Bool { name == "shelf" }
    static var shelfIsCompact: Bool { name == "shelf" && variant == "compact-3" }

    /// Meter fills a proportional logarithmic site-colored wash (or bottom bar) behind each unread feed.
    static var isMeter: Bool { name == "meter" }
    static var meterIsUnderline: Bool { name == "meter" && variant == "underline" }

    /// Logarithmic unread volume fraction (0..1) matching feed_title_view.js meter_pct().
    @objc(meterFractionForUnreadCount:)
    static func meterFraction(unreadCount: Int) -> CGFloat {
        guard unreadCount > 0 else { return 0 }
        let frac = log10(Double(unreadCount) + 1.0) / 2.6
        return CGFloat(min(1.0, max(0.14, frac)))
    }

    /// The Dots style uses a dot (or ring variant) for its default shape.
    static var countsAreDots: Bool { name == "dots" && ReaderAppearance.countsStyle == "square" }
    static var dotsAreRings: Bool { countsAreDots && variant == "ring" }

    /// Ledger stands the counts in a column before the names.
    static var countsLead: Bool { name == "ledger" && ReaderAppearance.countsStyle != "hidden" }

    /// Tinted counts fills a site's unread badge with the site's color (or row wash variant).
    static var tintsCounts: Bool { name == "tintcounts" }
    static var tintCountsIsWash: Bool { name == "tintcounts" && variant == "tinted-text" }

    /// Color dots draws a dot (or ring variant) of the site's color where its icon was.
    static var iconsAreColorDots: Bool { name == "colordots" }
    static var colorDotsAreRings: Bool { name == "colordots" && variant == "rings" }

    /// Spine runs the story list's color bar down the edge of each site (or inset pill variant).
    static var drawsSpine: Bool { name == "spine" }
    static var spineIsInset: Bool { name == "spine" && variant == "inset" }

    /// Large replaces a hidden badge with an unread caption instead (FeedTableCell.m).
    static var isLarge: Bool { name == "large" }
    static var largeTilesBold: Bool { name == "large" && variant == "solid-icons" }
    static var showsUnreadLine: Bool { isLarge && ReaderAppearance.countsStyle == "hidden" }

    /// Sidebar shows what is open as an inset, rounded highlight (solid accent by default, soft tint variant).
    static var isSidebar: Bool { name == "sidebar" }
    static var sidebarIsTinted: Bool { name == "sidebar" && variant == "tinted-pill" }

    /// Cards makes each top folder a rounded card with its sites inside (or outlined variant).
    static var isCards: Bool { name == "cards" }
    static var cardsAreOutlined: Bool { name == "cards" && variant == "outlined" }

    /// Tree runs a guide line down from each folder, with a tick out to everything inside it.
    static var isTree: Bool { name == "tree" }
    static var treeIsDotted: Bool { name == "tree" && variant == "dotted" }

    /// Whether a row draws in its own indent (Tree's guides, Cards' edges), so its content view covers the
    /// whole row and FeedTableCell.m moves the content over itself.
    static var drawsInIndent: Bool { isOne(of: "tree", "cards") }

    // MARK: - Geometry

    /// Sites start under their folder's name instead of indented from it.
    private static var flattensIndent: Bool { isOne(of: "mail", "ledger", "index", "sidebar", "large", "cards", "shelf", "meter") }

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

    /// How much taller a site's row is than the standard row: Shelf's tile card, and Large's second line.
    @objc(extraRowHeightForFontSize:compact:)
    static func extraRowHeight(fontSize: CGFloat, compact: Bool) -> CGFloat {
        switch name {
        case "shelf": return shelfIsCompact ? 4 : 10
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
        let opacity = ReaderAppearance.countOpacity
        return opacity >= 0.99 ? fillColor : ReaderAppearance.mix(background, fillColor, amount: opacity)
    }

    /// UnreadCountView.m draws white digits on badges, switching to dark ink only on genuinely pale site colors.
    @objc(countInkForBadgeColor:)
    static func countInk(badgeColor: UIColor) -> UIColor {
        colorIsLight(badgeColor) ? UIColor(white: 0, alpha: 0.78) : .white
    }

    /// UnreadCountView.m keeps white/light digits at full strength and picks whichever ink has higher contrast
    /// when a reader lowers count strength and fades the badge toward the row background.
    @objc(badgeInkForBadgeColor:fullStrengthInk:)
    static func badgeInk(badgeColor: UIColor, fullStrengthInk: UIColor) -> UIColor {
        if ReaderAppearance.countOpacity >= 0.99 { return fullStrengthInk }
        let darkInk = UIColor(white: 0, alpha: 0.78)
        let badgeLum = ReaderAppearance.luminance(badgeColor)
        let darkComposited = ReaderAppearance.mix(badgeColor, .black, amount: 0.78)
        let whiteContrast = 1.05 / (badgeLum + 0.05)
        let darkContrast = (badgeLum + 0.05) / (ReaderAppearance.luminance(darkComposited) + 0.05)
        return whiteContrast >= darkContrast ? .white : darkInk
    }

    /// UnreadCountView.m draws bare counts directly on a feed, folder, card or selected row. Preserve the
    /// authentic count color (muted gray, green focus, blue saved, or site tint) while nudging only colors
    /// that would otherwise fall below a readable floor against the row background.
    @objc(plainCountInkForColor:background:)
    static func plainCountInk(color: UIColor, background: UIColor) -> UIColor {
        let ground = ReaderAppearance.luminance(background) + 0.05
        let black = ground / 0.05, white = 1.05 / ground
        let lightInk = white > black
        let original = ReaderAppearance.luminance(color) + 0.05
        let contrast = lightInk ? original / ground : ground / original
        let floor: CGFloat = 3.5
        if contrast >= floor { return color }
        let desired = lightInk ? ground * floor : ground / floor
        return ReaderAppearance.mix(color, toward: lightInk ? .white : .black) { mixed in
            let adjusted = ReaderAppearance.luminance(mixed) + 0.05
            return lightInk ? adjusted >= desired : adjusted <= desired
        }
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
        (siteColor ?? neutralColor).withAlphaComponent(largeTilesBold ? 0.28 : 0.16)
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
