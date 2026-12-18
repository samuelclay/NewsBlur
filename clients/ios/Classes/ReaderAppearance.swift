//
//  ReaderAppearance.swift
//  NewsBlur
//
//  The style choices for the feed list, story titles and the story, the same ones the web reader
//  offers in its Feeds, Story titles and Story menus (media/js/newsblur/views/appearance_popover.js).
//  Each choice is a string in UserDefaults under the web's own name (fl_counts, st_title, sd_tags and
//  so on), kept on this device. Drawing code asks this class for values, and ReaderAppearanceView.swift
//  is the screen that changes them.
//

import WidgetKit
import Foundation

/// One of the reader screens (or story title view modes) a reader can style.
/// Raw values 0, 1, 2 stay fixed for ObjC callers and saved identifiers; magazine and grid append at 3 and 4.
@objc enum ReaderAppearanceArea: Int, CaseIterable {
    case feeds = 0
    case titles = 1
    case detail = 2
    case magazine = 3
    case grid = 4

    /// The three top-level tabs shown in ReaderAppearanceView.swift so narrow phone headers never overflow.
    static let topLevelAreas: [ReaderAppearanceArea] = [.feeds, .titles, .detail]

    /// True for List/Split (`titles`), Magazine (`magazine`), and Grid (`grid`).
    var isStoryTitles: Bool {
        self == .titles || self == .magazine || self == .grid
    }

    /// Maps `.magazine` and `.grid` into the highlighted `Story titles` top-level tab.
    var topLevelArea: ReaderAppearanceArea {
        isStoryTitles ? .titles : self
    }

    var title: String {
        switch self {
        case .feeds: return NBLocalization.text("Feeds")
        case .titles, .magazine, .grid: return NBLocalization.text("Story titles")
        case .detail: return NBLocalization.text("Story")
        }
    }
}

/// One choice of a setting: the stored value and the name the reader sees.
struct ReaderAppearanceOption: Identifiable, Hashable {
    let value: String
    let title: String
    var id: String { value }
}

/// A setting drawn as one row of choices, or (when `isToggle`) as an on and off switch.
struct ReaderAppearanceSetting: Identifiable {
    let key: String
    let title: String
    let options: [ReaderAppearanceOption]
    var isToggle = false
    /// A row of on and off chips, one per option, where each option's value is the key of an account
    /// preference shared with the web (Listen/ListenPreferences.swift) and not a style choice. No preset
    /// names them, so they never make a preset read as Custom.
    var isAccountToggles = false
    /// Only offered in this story layout (ReaderAppearance.layoutFilter), such as the List style.
    var layout: String?
    /// The effective choice when the layout maps a saved setting to a different one.
    var displayedValue: String?
    var id: String { key }
}

/// A titled group of settings, such as Byline or Image.
struct ReaderAppearanceGroup: Identifiable {
    let title: String
    let settings: [ReaderAppearanceSetting]
    var id: String { title }
}

/// A named set of choices. Settings a preset does not name go back to their defaults.
struct ReaderAppearancePreset: Identifiable {
    let name: String
    let title: String
    let values: [String: String]
    /// The family a preset is listed under on the Style screen (ReaderAppearance.presetFamilies).
    var group: String?
    var id: String { name }
}

@objcMembers
class ReaderAppearance: NSObject {
    /// Posted after any style choice changes. The object is the changed key, or nil for a preset.
    static let didChangeNotification = Notification.Name("ReaderAppearanceDidChange")

    // MARK: - Keys shared with older settings

    static let previewTextKey = "story_list_preview_text_size"
    static let previewImageKey = "story_list_preview_images_size"
    static let feedFontSizeKey = "feed_list_font_size"
    static let feedSpacingKey = "feed_list_spacing"
    /// Story titles have their own size and spacing. Until a reader sets them they follow the feed list's.
    static let titleFontSizeKey = "story_list_font_size"
    static let titleSpacingKey = "story_list_spacing"
    static let storyFontSizeKey = "story_font_size"
    static let storyLineSpacingKey = "story_line_spacing"

    private static let defaultValues: [String: String] = [
        "fl_counts": "square", "fl_lines": "one", "fl_favicons": "on", "fl_folders": "regular",
        // ReaderAppearance.swift: site and folder names have always been drawn in Whitney Medium here, so
        // Medium is their default weight and the default row looks as it did.
        "fl_ssize": "m", "fl_scolor": "dark", "fl_sweight": "medium",
        "fl_fsize": "m", "fl_fcolor": "gray", "fl_fweight": "medium",
        "fl_csize": "m", "fl_ccolor": "black", "fl_cweight": "bold",
        "st_title": "semibold", "st_size": "m", "st_color": "black",
        "st_place": "below", "st_meta": "site", "st_site": "on", "st_author": "on",
        "st_time": "on", "st_dot": "on", "st_msize": "m", "st_mcolor": "light", "st_mweight": "regular",
        "st_psize": "s", "st_pcolor": "gray", "st_pweight": "regular", "st_image": "tall", "st_bar": "inset",
        "st_read": "fade",
        "sd_tsize": "m", "sd_tcolor": "black", "sd_tweight": "semibold",
        "sd_meta": "inline", "sd_date": "on", "sd_author": "on", "sd_showtags": "on",
        "sd_msize": "m", "sd_mcolor": "light", "sd_mweight": "regular",
        "sd_tags": "pill", "sd_tagsat": "line", "sd_gsize": "m", "sd_gcolor": "gray", "sd_gweight": "regular",
        "sd_actions": "soft", "sd_actionsize": "small",
        "sd_actionrest": "faded", "sd_labels": "on", "sd_lede": "off",
        "sd_header": "standard", "sd_sticky": "on",
        // ReaderAppearance.swift: how a story row and the feed list are built (StoryRowLayout.swift,
        // FeedListLayout.swift), the web's st_row and fl_list.
        "st_row": "standard", "fl_list": "standard",
        // ReaderAppearance.swift: independent Grid story title style choices (StoryGridLayout.swift).
        "sg_card": "standard", "sg_cols": "auto", "sg_height": "auto",
        "sg_aspect": "16x10", "sg_preview": "medium", "sg_bar": "inset",
        "sg_size": "m", "sg_color": "black", "sg_title": "semibold",
        "sg_site": "on", "sg_author": "on", "sg_time": "on", "sg_dot": "on", "sg_tag": "off",
        "sg_msize": "m", "sg_mcolor": "light",
        "sg_psize": "s", "sg_pcolor": "gray",
        "sg_read": "fade", "sg_spacing": "comfortable",
        // ReaderAppearance.swift: independent Magazine story title style choices (StoryMagazineLayout.swift).
        "sm_layout": "standard", "sm_width": "standard", "sm_image": "right",
        "sm_preview": "large", "sm_bar": "inset",
        "sm_size": "m", "sm_color": "black", "sm_title": "bold",
        "sm_site": "on", "sm_author": "on", "sm_time": "on", "sm_dot": "on", "sm_tag": "on",
        "sm_msize": "m", "sm_mcolor": "light",
        "sm_psize": "m", "sm_pcolor": "dark",
        "sm_read": "fade", "sm_spacing": "comfortable",
        feedSpacingKey: "comfortable",
    ]

    /// Viewport, sizing, and sticky-bar preferences that stay intact when switching presets.
    private static let presetExcludedKeys: Set<String> = ["sg_cols", "sg_height", "sd_sticky"]

    /// Resolves which story title area (`.titles`, `.magazine`, or `.grid`) matches the active feed's layout.
    @MainActor @objc static var activeTitlesArea: ReaderAppearanceArea {
        guard let detail = NewsBlurAppDelegate.shared?.detailViewController,
              !detail.storyTitlesInDashboard else {
            return .titles
        }
        switch detail.layout {
        case .grid: return .grid
        case .magazine: return .magazine
        default: return .titles
        }
    }

    /// Maps any story-titles area to `activeTitlesArea` while leaving `.feeds` and `.detail` untouched.
    @MainActor @objc(resolvedAreaForArea:)
    static func resolvedArea(for area: ReaderAppearanceArea) -> ReaderAppearanceArea {
        area.isStoryTitles ? activeTitlesArea : area
    }

    private static let inherited: [String: String] = [
        titleFontSizeKey: feedFontSizeKey,
        titleSpacingKey: feedSpacingKey,
    ]

    private static var defaults: UserDefaults { UserDefaults.standard }
    private static let cacheLock = NSLock()
    private static var cacheGeneration: UInt64 = 0
    private static var cachedValues: [String: String] = [:]
    private static var cachedFonts: [String: UIFont] = [:]
    private static let defaultsObserver: NSObjectProtocol = NotificationCenter.default.addObserver(
        forName: UserDefaults.didChangeNotification,
        object: UserDefaults.standard,
        queue: nil
    ) { _ in
        invalidateCache()
    }

    private static func invalidateCache() {
        cacheLock.lock()
        cacheGeneration &+= 1
        cachedValues.removeAll(keepingCapacity: true)
        cachedFonts.removeAll(keepingCapacity: true)
        cacheLock.unlock()
    }

    private static func cachedFont(named name: String, size: CGFloat, fallbackWeight: UIFont.Weight) -> UIFont {
        _ = defaultsObserver
        let cacheKey = "\(name)|\(size)|\(fallbackWeight.rawValue)"
        cacheLock.lock()
        if let existing = cachedFonts[cacheKey] {
            cacheLock.unlock()
            return existing
        }
        let generation = cacheGeneration
        cacheLock.unlock()
        let font = UIFont(name: name, size: size) ?? UIFont.systemFont(ofSize: size, weight: fallbackWeight)
        cacheLock.lock()
        if cacheGeneration == generation {
            cachedFonts[cacheKey] = font
        }
        cacheLock.unlock()
        return font
    }

    // MARK: - Reading and writing

    /// The reader's choice for a setting, or its default.
    @objc(choiceForKey:)
    static func value(_ key: String) -> String {
        _ = defaultsObserver
        cacheLock.lock()
        if let cached = cachedValues[key] {
            cacheLock.unlock()
            return cached
        }
        let generation = cacheGeneration
        cacheLock.unlock()
        let resolved = uncachedValue(key)
        cacheLock.lock()
        if cacheGeneration == generation {
            cachedValues[key] = resolved
        }
        cacheLock.unlock()
        return resolved
    }

    private static func uncachedValue(_ key: String) -> String {
        if let stored = defaults.string(forKey: key), !stored.isEmpty {
            // Weight and size were one choice before they were two: Quiet was semibold, Larger was bold.
            if key == "st_title", let weight = ["quiet": "semibold", "larger": "bold"][stored] {
                return weight
            }
            // Folder names had a Medium choice here before they had a weight of their own.
            if key == "fl_folders", stored == "quiet" {
                return "regular"
            }
            return stored
        }
        if let legacy = legacyValue(key) {
            return legacy
        }
        if let parent = inherited[key] {
            return value(parent)
        }
        return defaultValues[key] ?? ""
    }

    /// A choice made before its setting was split holds two settings in one stored value: an old "larger" title
    /// is both bold and extra large, an old "quiet" folder style is both its casing and its weight. Before the
    /// part that kept the key is overwritten, the other part is stored under its own key, so changing the
    /// title's weight does not also shrink it.
    private static func pinLegacy(before key: String) {
        let splits = ["st_title": ("larger", "st_size"), "fl_folders": ("quiet", "fl_fweight")]
        guard let (old, other) = splits[key], defaults.string(forKey: key) == old,
              (defaults.string(forKey: other) ?? "").isEmpty, let kept = legacyValue(other) else { return }
        defaults.set(kept, forKey: other)
    }

    /// What a choice made before its setting was split or renamed reads as now. Only asked when the new key has
    /// no stored value, so a reader's later choice always wins.
    private static func legacyValue(_ key: String) -> String? {
        switch key {
        case "st_pcolor":
            // The preview's one Text choice (st_preview) became its color and its size.
            return ["light": "lighter", "dark": "dark"][defaults.string(forKey: "st_preview") ?? ""]
        case "st_psize":
            return defaults.string(forKey: "st_preview") == "small" ? "s" : nil
        case "st_size":
            // The title's Larger choice was both bold and large.
            return defaults.string(forKey: "st_title") == "larger" ? "xl" : nil
        case "sd_tsize":
            // The story title's one choice (sd_title) became its size and its weight.
            return ["medium": "l", "large": "l", "bold": "l", "heavy": "xl"][defaults.string(forKey: "sd_title") ?? ""]
        case "sd_tweight":
            return ["medium": "medium", "large": "semibold", "bold": "bold", "heavy": "bold"][defaults.string(forKey: "sd_title") ?? ""]
        case "fl_fweight":
            // Folder names' old Medium choice drew them in the regular face here (FolderTitleView.m), one step
            // lighter than the Medium face that is this app's default.
            return defaults.string(forKey: "fl_folders") == "quiet" ? "regular" : nil
        case "sg_cols":
            // ReaderAppearance.swift: migrate legacy grid_columns into sg_cols when sg_cols is unset.
            guard let old = defaults.string(forKey: "grid_columns")?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !old.isEmpty else { return nil }
            if old == "0" || old == "auto" { return "auto" }
            if ["1", "2", "3", "4"].contains(old) { return old }
            return nil
        default:
            return nil
        }
    }

    @objc(isOn:)
    static func isOn(_ key: String) -> Bool {
        value(key) != "off"
    }

    @objc(is:equalTo:)
    static func isValue(_ key: String, _ expected: String) -> Bool {
        value(key) == expected
    }

    @objc(setChoice:forKey:)
    static func set(_ newValue: String, for key: String) {
        pinInherited(for: key)
        pinLegacy(before: key)
        if key == "fl_list" {
            // FeedListLayout.swift uses the default shape for Dots and a hidden badge for Large's
            // caption. Leaving that caption should keep the count visible in its new layout.
            let needsBadge = countsStyle == "hidden" &&
                (FeedListLayout.isLarge || newValue == "ledger" || newValue == "tintcounts")
            if newValue == "dots" || newValue == "large" || needsBadge {
                defaults.set(feedLayoutText[newValue]?["fl_counts"] ?? defaultValues["fl_counts"], forKey: "fl_counts")
            }
            if newValue == "colordots" {
                defaults.set("on", forKey: "fl_favicons")
            }
        }
        defaults.set(newValue, forKey: key)
        invalidateCache()
        NotificationCenter.default.post(name: didChangeNotification, object: key)
        shareWithWidget()
    }

    // MARK: - Widget

    /// The Story titles choices a widget row can show. Widget Extension/WidgetStoryView.swift reads them.
    private static let widgetStyleKeys = ["st_title", "st_size", "st_color", "st_place", "st_meta", "st_site", "st_author",
                                          "st_time", "st_msize", "st_mcolor", "st_mweight", "st_bar"]

    /// Copies those choices to the app group, where the widget can read them, and redraws the widgets
    /// when one changed. Called on every change and once at launch (ReaderAppearanceView.swift).
    @objc static func shareWithWidget() {
        guard let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group") else { return }
        var style = [String: String]()
        for key in widgetStyleKeys {
            style[key] = value(key)
        }
        if let shared = group.dictionary(forKey: "widget:story_style") as? [String: String], shared == style { return }
        group.set(style, forKey: "widget:story_style")
        WidgetCenter.shared.reloadAllTimelines()
    }

    /// Before the feed list's size or spacing changes, story titles keep the value they were following,
    /// so the two move apart instead of together.
    private static func pinInherited(for parentKey: String) {
        for (child, parent) in inherited where parent == parentKey {
            if (defaults.string(forKey: child) ?? "").isEmpty {
                defaults.set(value(parent), forKey: child)
            }
        }
    }

    // MARK: - Typed answers for drawing code

    static var titleFontSize: String { value(titleFontSizeKey) }
    static var titleSpacingIsCompact: Bool { value(titleSpacingKey) == "compact" }
    static var feedSpacingIsCompact: Bool { value(feedSpacingKey) == "compact" }

    /// Story title weight as a UIFont weight, for an unread story.
    static var titleWeight: CGFloat {
        switch value("st_title") {
        case "regular": return UIFont.Weight.regular.rawValue
        case "medium": return UIFont.Weight.medium.rawValue
        case "bold": return UIFont.Weight.bold.rawValue
        default: return UIFont.Weight.semibold.rawValue
        }
    }

    /// How much larger or smaller the title is than the row's base size.
    static var titleScale: CGFloat {
        switch value("st_size") {
        case "xs": return 0.85
        case "s": return 0.9
        case "l": return 1.0
        case "xl": return 1.14
        default: return 0.95
        }
    }

    // MARK: - Size, color and weight (every piece of text has the same three choices)

    /// How much larger or smaller a piece of text is than its usual size, for a size choice such as fl_ssize.
    @objc(textScaleForKey:)
    static func textScale(_ key: String) -> CGFloat {
        switch value(key) {
        case "xs": return 0.82
        case "s": return 0.91
        case "l": return 1.1
        case "xl": return 1.22
        default: return 1
        }
    }

    /// The Whitney face for a weight choice such as st_pweight.
    @objc(fontNameForKey:)
    static func fontName(_ key: String) -> String {
        fontName(weight: value(key))
    }

    private static func fontName(weight: String) -> String {
        switch weight {
        case "medium": return "WhitneySSm-Medium"
        case "semibold": return "WhitneySSm-Semibold"
        case "bold": return "WhitneySSm-Bold"
        default: return "WhitneySSm-Book"
        }
    }

    private static let tones = ["lighter", "light", "gray", "dark", "black"]

    /// A feed list color for a color choice such as fl_scolor. `base` is the color drawn before there was a
    /// choice, which the default still draws; lighter choices let it through by degrees and darker ones move
    /// it toward `strongest`, so the steps hold in every theme. FeedTableCell.m and FolderTitleView.m use it.
    @objc(feedColorForKey:base:strongest:)
    static func feedColor(_ key: String, base: UIColor, strongest: UIColor) -> UIColor {
        guard let chosen = tones.firstIndex(of: value(key)),
              let standard = tones.firstIndex(of: defaultValues[key] ?? ""), chosen != standard else { return base }
        if chosen < standard {
            return base.withAlphaComponent(base.cgColor.alpha * (1 - 0.18 * CGFloat(standard - chosen)))
        }
        return mix(base, strongest, amount: CGFloat(chosen - standard) / CGFloat(tones.count - 1 - standard))
    }

    /// FeedDetailTableCell.m uses these theme hues as the starting point for each story tone.
    private static func storyTone(_ tone: String) -> UIColor {
        guard let theme = ThemeManager.shared else { return .label }
        switch tone {
        case "lighter": return theme.color(fromLightRGB: 0x979797, sepiaRGB: 0x9F9182, mediumRGB: 0x8C8C8C, darkRGB: 0x787878)
        case "light": return theme.color(fromLightRGB: 0x808080, sepiaRGB: 0x8B7B6B, mediumRGB: 0xA0A0A0, darkRGB: 0x8F8F8F)
        case "gray": return theme.color(fromLightRGB: 0x404040, sepiaRGB: 0x404040, mediumRGB: 0xC0C0C0, darkRGB: 0xB0B0B0)
        case "dark": return theme.color(fromLightRGB: 0x282828, sepiaRGB: 0x3A3A3A, mediumRGB: 0xC8C8C8, darkRGB: 0xBEBEBE)
        default: return theme.color(fromLightRGB: 0x111111, sepiaRGB: 0x333333, mediumRGB: 0xD0D0D0, darkRGB: 0xCCCCCC)
        }
    }

    /// FeedDetailTableCell.m uses the actual row or block beneath the text, including the selected surface.
    @objc(storyColorForKey:read:background:)
    static func storyColor(_ key: String, read: Bool, background: UIColor? = nil) -> UIColor {
        let surface = background ?? ThemeManager.shared?.storyListBackgroundColor ?? .systemBackground
        return rowInk(nil, tone: value(key), read: read, background: surface)
    }

    @objc(rowInkForColor:tone:read:background:)
    static func rowInk(_ color: UIColor?, tone: String, read: Bool, background: UIColor) -> UIColor {
        let opacity = StoryCardPalette.current.readOpacity(style: value("st_read"), isRead: read)
        return storyInk(color ?? storyTone(tone), tone: tone, opacity: opacity, background: background)
    }

    /// FeedDetailTableCell.m and StoryCardPalette.swift share a readable range for all five tones.
    /// Fading the glyphs directly makes faint text disappear. Instead, reserve some contrast for
    /// each tone even at the faintest read level, with room for antialiasing in the small byline.
    static func storyInk(_ color: UIColor, tone: String, opacity: Double, background: UIColor) -> UIColor {
        let ground = luminance(background) + 0.05
        let black = ground / 0.05, white = 1.05 / ground
        let strongest = min(18, max(black, white))
        let weakest = min(5.6, max(4.55, strongest * 0.75))
        let level = CGFloat(tones.firstIndex(of: tone) ?? (tones.count - 1)) / CGFloat(tones.count - 1)
        let strength = (0.25 + 0.75 * level) * CGFloat(opacity)
        let contrast = weakest + (strongest - weakest) * strength
        let target = white > black ? ground * contrast : ground / contrast
        let lighten = target > luminance(color) + 0.05
        return mix(color, toward: lighten ? .white : .black) { mixed in
            let adjusted = luminance(mixed) + 0.05
            return lighten ? adjusted >= target : adjusted <= target
        }
    }

    /// FeedDetailTableCell.m and the Grid and Magazine covers use the five tones on top of a
    /// darkened photo, matching the reversed text in storyDetailView.css.
    @objc(overlayColorForTone:)
    static func overlayColor(_ tone: String) -> UIColor {
        switch tone {
        case "lighter": return .white.withAlphaComponent(0.62)
        case "light": return .white.withAlphaComponent(0.76)
        case "gray": return .white.withAlphaComponent(0.86)
        case "dark": return .white.withAlphaComponent(0.94)
        default: return .white
        }
    }

    /// Whether the byline's color is at least as dark as the site name's usual color, so a site name set in
    /// bold (FeedDetailTableCell.m) takes the byline's color instead of standing out lighter than it.
    @objc static var bylineColorIsStrong: Bool {
        ["dark", "black"].contains(value("st_mcolor"))
    }

    /// The byline's font on a story row. The site name's `strong` face is one step heavier than the rest.
    @objc(bylineFontStrong:)
    static func bylineFont(strong: Bool) -> UIFont {
        let size = (11 * textScale("st_msize") * 2).rounded() / 2
        var weight = value("st_mweight")
        if strong {
            weight = ["regular": "medium", "medium": "semibold"][weight] ?? "bold"
        }
        // Terminal sets the byline in a fixed width face (StoryRowLayout.swift).
        if StoryRowLayout.usesMonoByline {
            let weights: [String: UIFont.Weight] = ["medium": .medium, "semibold": .semibold, "bold": .bold]
            return UIFont.monospacedSystemFont(ofSize: size - 0.5, weight: weights[weight] ?? .regular)
        }
        return cachedFont(named: fontName(weight: weight), size: size, fallbackWeight: .regular)
    }

    /// An unread count's font (UnreadCountView.m): the system face at the chosen weight, scaled with the badge.
    @objc static var countFont: UIFont {
        let weight: UIFont.Weight
        switch value("fl_cweight") {
        case "regular": weight = .regular
        case "medium": weight = .medium
        case "semibold": weight = .semibold
        default: weight = .bold
        }
        return UIFont.systemFont(ofSize: (12 * textScale("fl_csize") * 2).rounded() / 2, weight: weight)
    }

    /// How strongly an unread count shows: its color choice is the badge's opacity.
    @objc static var countOpacity: CGFloat {
        switch value("fl_ccolor") {
        case "lighter": return 0.5
        case "light": return 0.64
        case "gray": return 0.76
        case "dark": return 0.88
        default: return 1
        }
    }

    /// The rule between story rows: a light line that barely separates them. It is white on the Light theme's
    /// pale gray list, a warm near-white on Warm, and a line a little darker or lighter than the list on Medium
    /// and Dark. FeedDetailObjCViewController.m gives it to the table and FeedDetailTableCell.m to a selected row.
    @objc static var storyRowRuleColor: UIColor {
        guard let theme = ThemeManager.shared else { return .separator }
        return theme.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFBF1E2, mediumRGB: 0x464646, darkRGB: 0x1C1C1C)
    }

    /// Width of the site color bar on a story row, and how far it sits from the row's edges.
    static var barWidth: CGFloat {
        switch value("st_bar") {
        case "none": return 0
        case "hair": return 1.5
        case "bar": return 4
        default: return 3
        }
    }

    static var barIsInset: Bool { value("st_bar") == "inset" }

    /// Opacity of a read story's row contents.
    static var readOpacity: CGFloat {
        switch value("st_read") {
        case "soft": return 0.72
        case "weight": return 1.0
        case "dim": return 0.32
        case "ghost": return 0.18
        default: return 0.5
        }
    }

    // MARK: - Story rows (FeedDetailTableCell.m, StoryTextLayoutCache.swift, FeedDetailObjCViewController.m)

    /// The story list's base font, from its own size choice. The feed list keeps its own in FeedTableCell.m.
    @objc(titleFontDescriptorWithTextStyle:)
    static func titleFontDescriptor(textStyle: String) -> UIFontDescriptor {
        var descriptor = UIFontDescriptor.preferredFontDescriptor(withTextStyle: UIFont.TextStyle(rawValue: textStyle))
        if !defaults.bool(forKey: "use_system_font_size") {
            switch titleFontSize {
            case "xs": descriptor = descriptor.withSize(11)
            case "small": descriptor = descriptor.withSize(13)
            case "medium": descriptor = descriptor.withSize(14)
            case "large": descriptor = descriptor.withSize(16)
            case "xl": descriptor = descriptor.withSize(18)
            default: break
            }
        }
        return descriptor
    }

    /// StoryRowLayout.swift's Gazette uses the system serif so the same four weights are
    /// available for measuring and drawing the title and preview.
    private static func rowFont(_ weight: String, size: CGFloat) -> UIFont {
        let systemWeight: UIFont.Weight
        switch weight {
        case "medium": systemWeight = .medium
        case "semibold": systemWeight = .semibold
        case "bold": systemWeight = .bold
        default: systemWeight = .regular
        }
        if StoryRowLayout.usesSerif {
            let base = UIFont.systemFont(ofSize: size, weight: systemWeight)
            if let serif = base.fontDescriptor.withDesign(.serif) {
                return UIFont(descriptor: serif, size: size)
            }
        }
        return cachedFont(named: fontName(weight: weight), size: size, fallbackWeight: systemWeight)
    }

    /// The story title's font at a row's base size, including the regular face for read stories.
    @objc(titleFontWithSize:read:)
    static func titleFont(size: CGFloat, read: Bool) -> UIFont {
        let weight = read && readChangesTitleFont ? "regular" : value("st_title")
        let scaled = (size * titleScale * 2).rounded() / 2
        return rowFont(weight, size: scaled)
    }

    /// Whether a read story's title is set in the regular face: the "regular weight" read style, and the Quiet
    /// row layout (StoryRowLayout.swift). Such a story is measured again when it is read.
    @objc static var readChangesTitleFont: Bool {
        isValue("st_read", "weight") || StoryRowLayout.readDropsTitleWeight
    }

    @objc(previewFontWithSize:)
    static func previewFont(size: CGFloat) -> UIFont {
        let scale = textScale("st_psize")
        let scaled = scale == 1 ? size : (size * scale * 2).rounded() / 2
        return rowFont(value("st_pweight"), size: scaled)
    }

    /// FeedDetailTableCell.m gives the site its own emphasis only alongside an author or time.
    private static func bylineHasAuthorOrTime(layoutActive: Bool = true) -> Bool {
        isOn("st_author") || (isOn("st_time") && (!layoutActive || !StoryRowLayout.timeLeavesByline))
    }

    /// The site shows in the byline only where stories from several sites are mixed.
    static func storyMetaVisible(river: Bool, layoutActive: Bool = true) -> Bool {
        // Front Page lifts the site out of the byline and Dateline the time (StoryRowLayout.swift).
        let site = river && isOn("st_site") && (!layoutActive || !StoryRowLayout.siteLeavesByline)
        return site || bylineHasAuthorOrTime(layoutActive: layoutActive)
    }

    /// FeedDetailGridCardStyles.swift gives some site labels and tag pills their own size or color.
    private static func gridBylineUsesStyle(river: Bool, color: Bool) -> Bool {
        if isOn("sg_time") { return true }
        let card = StoryGridCardStyle(rawValue: value("sg_card")) ?? .standard
        let site = river && isOn("sg_site")
        let author = isOn("sg_author")
        let tag = isOn("sg_tag")
        if color {
            return (author && card != .terminal)
                || (site && [.compact, .gazette, .glass].contains(card))
                || (tag && [.gazette, .folio].contains(card))
        }
        return site || author || (tag && [.gazette, .folio, .terminal, .tinted].contains(card))
    }

    /// FeedDetailMagazineView.swift scales every byline field, but preserves the colors of site badges.
    private static func magazineBylineUsesStyle(river: Bool, color: Bool) -> Bool {
        if isOn("sm_time") || isOn("sm_author") { return true }
        let site = river && isOn("sm_site")
        let tag = isOn("sm_tag")
        guard color else { return site || tag }
        let layout = StoryMagazineStyle(rawValue: value("sm_layout")) ?? .standard
        return (site && [.showcase, .quiet].contains(layout))
            || (tag && [.lead, .alternating, .showcase, .quiet, .sunday, .tinted, .mosaic].contains(layout))
    }

    /// Where the byline sits: "below" the preview, "between" the title and preview, "above" the title, or "" for none.
    @objc(storyMetaPlaceWithRiver:layoutActive:)
    static func storyMetaPlace(river: Bool, layoutActive: Bool = true) -> String {
        // Daily Briefing uses a standard row even when StoryRowLayout.swift moves fields elsewhere.
        guard storyMetaVisible(river: river, layoutActive: layoutActive) else { return "" }
        if layoutActive, let place = StoryRowLayout.forcedMetaPlace { return place }
        return value("st_place")
    }

    /// Space above the title: room for the byline when it leads the row.
    @objc(storyRowTopPaddingWithRiver:comfortMargin:)
    static func storyRowTopPadding(river: Bool, comfortMargin: CGFloat) -> CGFloat {
        (storyMetaPlace(river: river) == "above" ? 20 : -10) + comfortMargin
    }

    /// Space kept under the preview: the byline's line when it closes the row, otherwise a small margin.
    @objc(storyRowBottomReserveForPlace:)
    static func storyRowBottomReserve(place: String) -> CGFloat {
        place == "below" ? 18 : 4
    }

    /// Space kept between the title and the preview for a byline that sits there.
    @objc(storyRowBetweenReserveForPlace:)
    static func storyRowBetweenReserve(place: String) -> CGFloat {
        place == "between" ? 18 : 0
    }

    /// How much taller or shorter a row is than one with its byline below the preview.
    @objc(storyRowHeightAdjustmentWithRiver:layoutActive:)
    static func storyRowHeightAdjustment(river: Bool, layoutActive: Bool = true) -> CGFloat {
        switch storyMetaPlace(river: river, layoutActive: layoutActive) {
        case "above": return 16
        case "between": return 4
        case "below": return 0
        default: return -14
        }
    }

    /// FeedDetailTableCell.m keeps the stronger fades for photos and read marks.
    @objc static var readBlend: CGFloat {
        switch value("st_read") {
        case "soft": return 0.5
        case "weight": return 0.15
        case "dim": return 1.38
        case "ghost": return 1.64
        default: return 1.0
        }
    }

    /// Opacity for a read story's image, site icon and marks, given the opacity they have when fully faded.
    @objc(readAlphaFromFaded:)
    static func readAlpha(faded: CGFloat) -> CGFloat {
        let blend = readBlend
        if blend > 1 { return max(0.05, faded * (2 - blend)) }
        return 1 - (1 - faded) * blend
    }

    static func luminance(_ color: UIColor) -> CGFloat {
        func linear(_ channel: CGFloat) -> CGFloat {
            channel <= 0.04045 ? channel / 12.92 : pow((channel + 0.055) / 1.055, 2.4)
        }
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0
        color.getRed(&red, green: &green, blue: &blue, alpha: nil)
        return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
    }

    /// FeedListLayout.swift and StoryCardPalette.swift retain the original hue as they adjust contrast.
    static func mix(_ color: UIColor, toward end: UIColor, until meetsTarget: (UIColor) -> Bool) -> UIColor {
        var low: CGFloat = 0, high: CGFloat = 1
        // ReaderAppearance.swift: eight bisections resolve the mix to a single sRGB step.
        for _ in 0..<8 {
            let amount = (low + high) / 2
            if meetsTarget(mix(color, end, amount: amount)) {
                high = amount
            } else {
                low = amount
            }
        }
        return mix(color, end, amount: high)
    }

    /// StoryCardPalette.swift and StoryHeaderLayout.swift draw white text as faint as 62% on top of a
    /// site color. Limit pale backgrounds for that lightest choice while leaving dark sites intact.
    static func overlayBackground(_ color: UIColor) -> UIColor {
        let limit: CGFloat = 0.045
        guard luminance(color) > limit else { return color }
        return mix(color, toward: .black) { luminance($0) < limit }
    }

    @objc(mixColor:withColor:amount:)
    static func mix(_ first: UIColor, _ second: UIColor, amount: CGFloat) -> UIColor {
        if amount <= 0 { return first }
        // ReaderAppearance.swift treats amounts past 1 as a fade of the second color.
        if amount > 1 { return second.withAlphaComponent(second.cgColor.alpha * max(0.1, 2 - amount)) }
        if amount >= 1 { return second }
        var r1: CGFloat = 0, g1: CGFloat = 0, b1: CGFloat = 0, a1: CGFloat = 0
        var r2: CGFloat = 0, g2: CGFloat = 0, b2: CGFloat = 0, a2: CGFloat = 0
        first.getRed(&r1, green: &g1, blue: &b1, alpha: &a1)
        second.getRed(&r2, green: &g2, blue: &b2, alpha: &a2)
        return UIColor(red: r1 + (r2 - r1) * amount, green: g1 + (g2 - g1) * amount,
                       blue: b1 + (b2 - b1) * amount, alpha: a1 + (a2 - a1) * amount)
    }

    /// The story image's size on a row, and whether it sits inset with rounded corners. A zero height means
    /// the image runs the height of the row.
    @objc(storyImageWidthForStyle:)
    static func storyImageWidth(style: String) -> CGFloat {
        let small = ["small", "small_left", "small_right"].contains(style)
        if isValue("st_image", "wide") { return small ? 72 : 108 }
        return small ? 60 : 80
    }

    @objc(storyImageHeightForStyle:)
    static func storyImageHeight(style: String) -> CGFloat {
        switch value("st_image") {
        case "square": return storyImageWidth(style: style)
        case "wide": return (storyImageWidth(style: style) * 0.66).rounded()
        default: return 0
        }
    }

    @objc(storyImageIsInsetForStyle:)
    static func storyImageIsInset(style: String) -> Bool {
        ["small", "small_left", "small_right"].contains(style) || !isValue("st_image", "tall")
    }

    /// Leading/trailing margin beside a story image (FeedDetailTableCell.m, StoryTextLayoutCache.swift).
    /// Inset images (small, square, wide) sit 14pt in; tall left-side images still leave room for the
    /// active site color bar (`inset`, `bar`, or `hair`) so the bar never draws on top of the preview.
    @objc(storyImageHorizontalMarginForStyle:drawsOwnColorBar:)
    static func storyImageHorizontalMargin(style: String, drawsOwnColorBar: Bool) -> CGFloat {
        guard !style.isEmpty, style != "none" else { return 0 }
        if storyImageIsInset(style: style) { return 14 }
        guard ["small_left", "large_left"].contains(style) else { return 0 }
        if drawsOwnColorBar { return 0 }
        switch value("st_bar") {
        case "none": return 0
        case "bar", "hair": return 6
        default: return 10
        }
    }

    /// How far the text moves toward the row's edge when the unread mark is hidden.
    @objc static var storyDotShift: CGFloat { isOn("st_dot") ? 0 : 14 }

    /// Every choice that changes a story row's measurements, for cache keys.
    @objc static var storyLayoutSignature: String {
        ["st_row", "st_title", "st_size", "st_place", "st_site", "st_author", "st_time", "st_dot", "st_psize", "st_pweight", "st_image", "st_bar", "st_read",
         titleFontSizeKey, titleSpacingKey].map { value($0) }.joined(separator: ",")
    }

    /// Radius of an unread count: square corners, a full pill, or no badge at all.
    static var countsStyle: String { value("fl_counts") }

    // MARK: - Presets

    static func presets(for area: ReaderAppearanceArea) -> [ReaderAppearancePreset] {
        switch area {
        case .feeds:
            // One preset for each feed list layout, named after it and listed in its family after the three
            // that keep the standard list (appearance_popover.js feed_layout_presets).
            return [
                ReaderAppearancePreset(name: "standard", title: NBLocalization.text("Standard"), values: [:], group: "newsblur"),
                ReaderAppearancePreset(name: "rounded", title: NBLocalization.text("Rounded"), values: ["fl_counts": "round"],
                                       group: "newsblur"),
                ReaderAppearancePreset(name: "quiet", title: NBLocalization.text("Minimal"),
                                       values: ["fl_counts": "plain", "fl_fweight": "regular"], group: "newsblur"),
            ] + feedLayouts.dropFirst().map { layout in
                ReaderAppearancePreset(name: layout.value, title: layout.title,
                                       values: (feedLayoutText[layout.value] ?? [:]).merging(["fl_list": layout.value]) { $1 },
                                       group: feedLayoutFamilies[layout.value])
            }
        case .titles:
            // Seven rows, each with one idea about how large, dark and heavy its title is beside its byline and
            // preview. Each names the preview, image and spacing too, so moving between presets always lands
            // on the same row. Size stays the reader's own.
            return [
                ReaderAppearancePreset(name: "standard", title: NBLocalization.text("Standard"),
                                       values: [previewTextKey: "medium", previewImageKey: "small_right",
                                                titleSpacingKey: "comfortable"], group: "newsblur"),
                // Headline: capital byline over a large black title, a big image.
                ReaderAppearancePreset(name: "headline", title: NBLocalization.text("Headline"),
                                       values: ["st_title": "bold", "st_size": "xl", "st_place": "above", "st_meta": "caps",
                                                "st_psize": "l", "st_pcolor": "dark", "st_bar": "bar",
                                                previewTextKey: "long", previewImageKey: "large_right",
                                                titleSpacingKey: "comfortable"], group: "newsblur"),
                // Magazine: a bold title beside a large image, with a long dark preview to read.
                ReaderAppearancePreset(name: "magazine", title: NBLocalization.text("Magazine"),
                                       values: ["st_title": "bold", "st_size": "l", "st_psize": "m", "st_pcolor": "dark",
                                                previewTextKey: "long", previewImageKey: "large_left",
                                                titleSpacingKey: "comfortable"], group: "newsblur"),
                // Large: everything a size up, for reading at a distance.
                ReaderAppearancePreset(name: "large", title: NBLocalization.text("Large"),
                                       values: ["st_size": "xl", "st_psize": "l",
                                                previewTextKey: "medium", previewImageKey: "small_right",
                                                titleSpacingKey: "comfortable"], group: "newsblur"),
                // Soft: nothing shouts. A medium gray title over a pale byline and preview, no site color.
                ReaderAppearancePreset(name: "soft", title: NBLocalization.text("Soft"),
                                       values: ["st_title": "medium", "st_color": "gray", "st_psize": "m", "st_pcolor": "lighter",
                                                "st_mcolor": "lighter", "st_meta": "quiet", "st_bar": "none",
                                                previewTextKey: "medium", previewImageKey: "small_right",
                                                titleSpacingKey: "comfortable"], group: "newsblur"),
                // Compact: small text, one line of preview, a small square image and tight spacing.
                ReaderAppearancePreset(name: "compact", title: NBLocalization.text("Compact"),
                                       values: ["st_size": "s", "st_pcolor": "light", "st_msize": "xs",
                                                "st_place": "between", "st_meta": "time", "st_image": "square",
                                                "st_author": "off",
                                                previewTextKey: "short", previewImageKey: "small_left",
                                                titleSpacingKey: "compact"], group: "newsblur"),
                // Minimal: a ledger. No preview or image, and unread is bold while read is regular, so nothing
                // has to fade.
                ReaderAppearancePreset(name: "minimal", title: NBLocalization.text("Minimal"),
                                       values: ["st_title": "bold", "st_meta": "quiet", "st_bar": "hair",
                                                "st_read": "weight", "st_author": "off",
                                                previewTextKey: "title", previewImageKey: "none",
                                                titleSpacingKey: "compact"], group: "newsblur"),
            ] + rowLayouts.dropFirst().map { layout in
                // One preset for each row layout, named after it and listed in its family. Each names the
                // preview, image and spacing too, like the first seven (appearance_popover.js title_row_presets).
                ReaderAppearancePreset(name: layout.value, title: layout.title,
                                       values: (rowLayoutSets[layout.value] ?? [:])
                                           .merging(["st_row": layout.value, titleSpacingKey: "comfortable"]) { $1 },
                                       group: rowLayoutFamilies[layout.value])
            }
        case .magazine:
            return [
                ReaderAppearancePreset(name: "standard", title: NBLocalization.text("Standard"),
                                       values: [:], group: "newsblur"),
            ] + magazineLayouts.dropFirst().map { layout in
                ReaderAppearancePreset(name: layout.value, title: layout.title,
                                       values: (magazineLayoutSets[layout.value] ?? [:])
                                           .merging(["sm_layout": layout.value]) { $1 },
                                       group: magazineLayoutFamilies[layout.value])
            }
        case .grid:
            return [
                ReaderAppearancePreset(name: "standard", title: NBLocalization.text("Standard"),
                                       values: [:], group: "newsblur"),
            ] + gridCardLayouts.dropFirst().map { layout in
                ReaderAppearancePreset(name: layout.value, title: layout.title,
                                       values: (gridCardLayoutSets[layout.value] ?? [:])
                                           .merging(["sg_card": layout.value]) { $1 },
                                       group: gridCardLayoutFamilies[layout.value])
            }
        case .detail:
            // One preset for each header layout, named after it and listed in its family, between Standard and
            // the three presets that keep the standard header (appearance_popover.js header_presets).
            let headerPresets = headerLayouts.dropFirst().map { layout in
                ReaderAppearancePreset(name: layout.value, title: layout.title,
                                       values: (headerText[layout.value] ?? [:]).merging(["sd_header": layout.value]) { $1 },
                                       group: headerFamilies[layout.value])
            }
            return [
                ReaderAppearancePreset(name: "standard", title: NBLocalization.text("Standard"), values: [:], group: "newsblur"),
            ] + headerPresets + [
                ReaderAppearancePreset(name: "bold", title: NBLocalization.text("Bold"),
                                       values: ["sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "hash",
                                                "sd_actionsize": "regular", "sd_actionrest": "full"], group: "newsblur"),
                ReaderAppearancePreset(name: "magazine", title: NBLocalization.text("Magazine"),
                                       values: ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "caps", "sd_tags": "caps", "sd_gweight": "bold",
                                                "sd_lede": "on", "sd_actions": "pill", "sd_actionsize": "regular",
                                                "sd_actionrest": "faded"], group: "newsblur"),
                ReaderAppearancePreset(name: "minimal", title: NBLocalization.text("Minimal"),
                                       values: ["sd_tsize": "l", "sd_tweight": "medium", "sd_showtags": "off", "sd_actions": "pill",
                                                "sd_labels": "off"], group: "newsblur"),
            ]
        }
    }

    // MARK: - Story header layouts

    /// How an open story's header is built (clients/ios/static/storyDetailView.css, "Header layouts"): where the
    /// site lives, what the header sits on, how the byline is laid out, and whether the lead image and the
    /// reading time take part. The names are the web's (appearance_popover.js `headers`). Standard is first.
    static var headerLayouts: [ReaderAppearanceOption] {
        [
            option("standard", NBLocalization.text("Standard")), option("reader", NBLocalization.text("Reader")),
            option("emblem", NBLocalization.text("Emblem")), option("front", NBLocalization.text("Front Page")),
            option("cover", NBLocalization.text("Cover")), option("tinted", NBLocalization.text("Tinted")),
            option("poster", NBLocalization.text("Poster")), option("gazette", NBLocalization.text("Gazette")),
            option("ledger", NBLocalization.text("Ledger")), option("margin", NBLocalization.text("Margin")),
            option("section", NBLocalization.text("Section")), option("card", NBLocalization.text("Card")),
            option("terminal", NBLocalization.text("Terminal")), option("spine", NBLocalization.text("Spine")),
            option("byline", NBLocalization.text("Byline")), option("dateline", NBLocalization.text("Dateline")),
            option("quiet", NBLocalization.text("Quiet")), option("band", NBLocalization.text("Band")),
            option("longform", NBLocalization.text("Longform")), option("night", NBLocalization.text("Night")),
        ]
    }

    /// The text choices each header layout's preset sets with it (appearance_popover.js `header_text`).
    private static let headerText: [String: [String: String]] = [
        "reader": ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "hash"],
        "emblem": ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "outline"],
        "front": ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "caps", "sd_tags": "caps", "sd_gweight": "bold"],
        "cover": ["sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author"],
        "tinted": ["sd_tsize": "l", "sd_tags": "outline"],
        "poster": ["sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author"],
        "gazette": ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "caps", "sd_tags": "caps", "sd_gweight": "bold"],
        "ledger": ["sd_tsize": "s", "sd_msize": "s", "sd_tags": "hash", "sd_tagsat": "inline"],
        "margin": ["sd_tsize": "l", "sd_tweight": "bold", "sd_msize": "s", "sd_tags": "caps", "sd_gweight": "bold"],
        "section": ["sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "link"],
        "card": [:],
        "terminal": ["sd_tweight": "medium", "sd_msize": "s", "sd_tags": "hash"],
        "spine": ["sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "outline"],
        "byline": ["sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "outline"],
        "dateline": ["sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "hash"],
        "quiet": ["sd_tsize": "xl", "sd_tweight": "regular", "sd_tcolor": "dark", "sd_msize": "s", "sd_mcolor": "lighter",
                  "sd_showtags": "off"],
        "band": ["sd_tsize": "l", "sd_meta": "author"],
        "longform": ["sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "caps", "sd_gweight": "bold"],
        "night": ["sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "outline"],
    ]

    /// The family each header layout's preset belongs to (appearance_popover.js `header_groups`).
    private static let headerFamilies: [String: String] = [
        "band": "newsblur",
        "reader": "plain", "emblem": "plain", "byline": "plain", "ledger": "plain", "quiet": "plain", "terminal": "plain",
        "front": "print", "gazette": "print", "section": "print", "margin": "print", "dateline": "print",
        "tinted": "color", "poster": "color", "spine": "color", "night": "color",
        "cover": "picture", "card": "picture", "longform": "picture",
    ]

    // MARK: - Story row layouts

    /// How a story's row is built in the story list (StoryRowLayout.swift): where the site and the time sit,
    /// what the row is drawn on, and what the image does. The names are the web's (appearance_popover.js
    /// `title_rows`). Standard is first.
    static var rowLayouts: [ReaderAppearanceOption] {
        [
            option("standard", NBLocalization.text("Standard")), option("reader", NBLocalization.text("Reader")),
            option("inbox", NBLocalization.text("Inbox")), option("timeline", NBLocalization.text("Timeline")),
            option("quiet", NBLocalization.text("Quiet")), option("terminal", NBLocalization.text("Terminal")),
            option("front", NBLocalization.text("Front Page")), option("gazette", NBLocalization.text("Gazette")),
            option("section", NBLocalization.text("Section")), option("dateline", NBLocalization.text("Dateline")),
            option("index", NBLocalization.text("Index")), option("tinted", NBLocalization.text("Tinted")),
            option("chip", NBLocalization.text("Chip")), option("block", NBLocalization.text("Block")),
            option("cover", NBLocalization.text("Cover")), option("banner", NBLocalization.text("Banner")),
            option("card", NBLocalization.text("Card")),
        ]
    }

    /// The older choices each row layout's preset sets with it (appearance_popover.js `title_row_sets`). The
    /// web's preview lengths and image placements are written here under this app's names for them.
    private static let rowLayoutSets: [String: [String: String]] = [
        "reader": ["st_place": "above", "st_meta": "caps", "st_bar": "none", "st_dot": "off", "st_author": "off",
                   "st_image": "square", previewTextKey: "medium", previewImageKey: "small_right"],
        "inbox": ["st_title": "medium", "st_place": "above", "st_meta": "time", "st_bar": "none", "st_author": "off",
                  "st_image": "square", previewTextKey: "medium", previewImageKey: "small_right"],
        "timeline": ["st_title": "regular", "st_bar": "none", "st_dot": "off",
                     previewTextKey: "medium", previewImageKey: "large_right"],
        "quiet": ["st_title": "medium", "st_size": "l", "st_place": "between", "st_meta": "quiet", "st_msize": "s",
                  "st_mcolor": "lighter", "st_bar": "none", "st_dot": "off", "st_author": "off", "st_read": "soft",
                  "st_image": "square", previewTextKey: "title", previewImageKey: "small_right"],
        "terminal": ["st_title": "medium", "st_place": "above", "st_meta": "quiet", "st_msize": "s", "st_bar": "none",
                     "st_dot": "off", "st_image": "square", previewTextKey: "title", previewImageKey: "small_right"],
        "front": ["st_title": "bold", "st_size": "xl", "st_bar": "none", "st_dot": "off",
                  previewTextKey: "medium", previewImageKey: "large_right"],
        "gazette": ["st_title": "bold", "st_size": "l", "st_psize": "m", "st_meta": "caps", "st_msize": "s",
                    "st_mcolor": "black", "st_bar": "none", "st_dot": "off",
                    previewTextKey: "medium", previewImageKey: "large_right"],
        "section": ["st_title": "bold", "st_bar": "none", "st_dot": "off", "st_author": "off", "st_image": "square",
                    previewTextKey: "medium", previewImageKey: "small_right"],
        "dateline": ["st_bar": "none", "st_dot": "off", "st_image": "square",
                     previewTextKey: "medium", previewImageKey: "small_right"],
        "index": ["st_title": "bold", "st_place": "between", "st_bar": "none", "st_dot": "off", "st_author": "off",
                  "st_image": "square", previewTextKey: "title", previewImageKey: "small_right"],
        "tinted": ["st_place": "above", "st_bar": "none", "st_dot": "off", "st_author": "off", "st_image": "square",
                   previewTextKey: "medium", previewImageKey: "small_right"],
        "chip": ["st_place": "above", "st_meta": "time", "st_bar": "none", "st_author": "off", "st_image": "square",
                 previewTextKey: "medium", previewImageKey: "small_right"],
        "block": ["st_dot": "off", "st_image": "square", previewTextKey: "short", previewImageKey: "small_right"],
        "cover": ["st_title": "bold", "st_bar": "none", "st_dot": "off", "st_author": "off",
                  previewTextKey: "title", previewImageKey: "large_right"],
        "banner": ["st_bar": "none", "st_dot": "off", "st_author": "off",
                   previewTextKey: "medium", previewImageKey: "large_right"],
        "card": ["st_bar": "none", "st_dot": "off", "st_author": "off", "st_image": "square",
                 previewTextKey: "medium", previewImageKey: "large_right"],
    ]

    /// The family each row layout's preset belongs to (appearance_popover.js `title_row_groups`).
    private static let rowLayoutFamilies: [String: String] = [
        "reader": "plain", "inbox": "plain", "timeline": "plain", "quiet": "plain", "terminal": "plain",
        "front": "print", "gazette": "print", "section": "print", "dateline": "print", "index": "print",
        "tinted": "color", "chip": "color", "block": "color",
        "cover": "picture", "banner": "picture", "card": "picture",
    ]

    // MARK: - Feed list layouts

    /// How the feed list itself is drawn (FeedListLayout.swift): where counts, icons and folders sit and what
    /// a site's own color does. The names are the web's (appearance_popover.js `feed_layouts`). Standard is first.
    static var feedLayouts: [ReaderAppearanceOption] {
        [
            option("standard", NBLocalization.text("Standard")), option("airy", NBLocalization.text("Airy")),
            option("mail", NBLocalization.text("Mail")), option("dots", NBLocalization.text("Dots")),
            option("ledger", NBLocalization.text("Ledger")), option("terminal", NBLocalization.text("Terminal")),
            option("sidebar", NBLocalization.text("Sidebar")), option("cards", NBLocalization.text("Cards")),
            option("tree", NBLocalization.text("Tree")), option("large", NBLocalization.text("Large")),
            option("colordots", NBLocalization.text("Color dots")),
            option("tintcounts", NBLocalization.text("Tinted counts")), option("spine", NBLocalization.text("Spine")),
        ]
    }

    /// The text and count choices each feed list layout's preset sets with it (appearance_popover.js
    /// `feed_layout_text`).
    private static let feedLayoutText: [String: [String: String]] = [
        "airy": ["fl_ssize": "l", "fl_scolor": "black", "fl_sweight": "regular", "fl_folders": "caps", "fl_fsize": "s",
                 "fl_fcolor": "light", "fl_counts": "plain", "fl_cweight": "regular"],
        "mail": ["fl_counts": "plain"],
        "dots": [:],
        "ledger": ["fl_sweight": "medium", "fl_favicons": "off", "fl_folders": "caps", "fl_fsize": "s", "fl_counts": "plain"],
        "terminal": ["fl_sweight": "regular", "fl_favicons": "off", "fl_fcolor": "black", "fl_fweight": "semibold",
                     "fl_counts": "plain", "fl_cweight": "regular"],
        "sidebar": ["fl_scolor": "black", "fl_sweight": "medium", "fl_fsize": "s", "fl_fcolor": "light",
                    "fl_fweight": "semibold", "fl_counts": "plain", "fl_cweight": "medium"],
        "cards": ["fl_sweight": "medium", "fl_fcolor": "black", "fl_counts": "round"],
        "tree": ["fl_sweight": "medium", "fl_counts": "plain"],
        "large": ["fl_ssize": "l", "fl_scolor": "black", "fl_sweight": "semibold", "fl_folders": "caps", "fl_fsize": "s",
                  "fl_fcolor": "light", "fl_counts": "hidden"],
        "colordots": ["fl_sweight": "medium", "fl_counts": "plain"],
        "tintcounts": ["fl_sweight": "semibold", "fl_counts": "round"],
        "spine": ["fl_counts": "plain"],
    ]

    /// The family each feed list layout's preset belongs to (appearance_popover.js `feed_layout_groups`).
    private static let feedLayoutFamilies: [String: String] = [
        "airy": "plain", "mail": "plain", "dots": "plain", "ledger": "plain", "terminal": "plain",
        "sidebar": "structure", "cards": "structure", "tree": "structure", "large": "structure",
        "colordots": "color", "tintcounts": "color", "spine": "color",
    ]

    // MARK: - Grid card layouts

    /// All 16 Grid card styles (StoryGridLayout.swift, FeedDetailGridCardStyles.swift). Standard is first.
    static var gridCardLayouts: [ReaderAppearanceOption] {
        [
            option("standard", NBLocalization.text("Standard")),
            option("top_rail", NBLocalization.text("Top Rail")),
            option("compact", NBLocalization.text("Compact")),
            option("framed", NBLocalization.text("Framed")),
            option("borderless", NBLocalization.text("Borderless")),
            option("bento", NBLocalization.text("Bento Tile")),
            option("gazette", NBLocalization.text("Gazette")),
            option("folio", NBLocalization.text("Folio")),
            option("ledger", NBLocalization.text("Ledger")),
            option("terminal", NBLocalization.text("Terminal")),
            option("tinted", NBLocalization.text("Tinted")),
            option("spine", NBLocalization.text("Spine")),
            option("poster", NBLocalization.text("Poster Block")),
            option("cover", NBLocalization.text("Cover")),
            option("glass", NBLocalization.text("Split Glass")),
            option("gallery", NBLocalization.text("Gallery Mat")),
        ]
    }

    private static let gridCardLayoutSets: [String: [String: String]] = [
        "top_rail": ["sg_bar": "rail", "sg_aspect": "16x9", "sg_title": "bold", "sg_tag": "on"],
        "compact": ["sg_bar": "none", "sg_aspect": "16x9", "sg_size": "s", "sg_preview": "small",
                    "sg_author": "off", "sg_spacing": "compact"],
        "framed": ["sg_bar": "none", "sg_pcolor": "light"],
        "borderless": ["sg_bar": "none", "sg_author": "off", "sg_pcolor": "light"],
        "bento": ["sg_bar": "none", "sg_aspect": "square", "sg_preview": "large"],
        "gazette": ["sg_bar": "none", "sg_title": "bold", "sg_size": "l", "sg_tag": "on"],
        "folio": ["sg_bar": "none", "sg_title": "bold", "sg_aspect": "4x3", "sg_author": "off", "sg_tag": "on"],
        "ledger": ["sg_bar": "none", "sg_aspect": "16x9", "sg_author": "off"],
        "terminal": ["sg_bar": "none", "sg_aspect": "16x9", "sg_size": "s", "sg_pcolor": "light", "sg_tag": "on"],
        "tinted": ["sg_bar": "none", "sg_tag": "on"],
        "spine": ["sg_bar": "spine", "sg_aspect": "16x9"],
        "poster": ["sg_bar": "none", "sg_title": "bold", "sg_aspect": "16x9", "sg_author": "off"],
        "cover": ["sg_bar": "none", "sg_title": "bold", "sg_size": "l", "sg_preview": "title"],
        "glass": ["sg_bar": "none", "sg_title": "bold", "sg_preview": "small", "sg_author": "off"],
        "gallery": ["sg_bar": "none", "sg_aspect": "4x3", "sg_preview": "title", "sg_author": "off"],
    ]

    private static let gridCardLayoutFamilies: [String: String] = [
        "top_rail": "newsblur", "compact": "newsblur",
        "framed": "plain", "borderless": "plain", "bento": "plain",
        "gazette": "print", "folio": "print", "ledger": "print", "terminal": "print",
        "tinted": "color", "spine": "color", "poster": "color",
        "cover": "picture", "glass": "picture", "gallery": "picture",
    ]

    // MARK: - Magazine layouts

    /// All 16 Magazine editorial styles (StoryMagazineLayout.swift, FeedDetailMagazineView.swift). Standard is first.
    static var magazineLayouts: [ReaderAppearanceOption] {
        [
            option("standard", NBLocalization.text("Standard")),
            option("lead", NBLocalization.text("Lead + Stream")),
            option("alternating", NBLocalization.text("Alternating")),
            option("showcase", NBLocalization.text("Showcase")),
            option("quiet", NBLocalization.text("Quiet Essay")),
            option("digest", NBLocalization.text("Digest Stack")),
            option("broadsheet", NBLocalization.text("Broadsheet")),
            option("review", NBLocalization.text("Literary Review")),
            option("sunday", NBLocalization.text("Sunday Supplement")),
            option("index", NBLocalization.text("Editorial Index")),
            option("masthead", NBLocalization.text("Masthead")),
            option("tinted", NBLocalization.text("Tinted Spread")),
            option("pullcard", NBLocalization.text("Color Pull-Card")),
            option("cover", NBLocalization.text("Cover Story")),
            option("mosaic", NBLocalization.text("Flipboard Mosaic")),
            option("overlap", NBLocalization.text("Overlapping Card")),
        ]
    }

    private static let magazineLayoutSets: [String: [String: String]] = [
        "lead": ["sm_image": "left"],
        "alternating": ["sm_image": "alt", "sm_bar": "rule"],
        "showcase": ["sm_width": "narrow", "sm_image": "top", "sm_bar": "none", "sm_size": "l"],
        "quiet": ["sm_width": "narrow", "sm_bar": "none", "sm_title": "medium", "sm_pcolor": "light",
                  "sm_mcolor": "lighter", "sm_dot": "off", "sm_tag": "off", "sm_read": "weight"],
        "digest": ["sm_bar": "none"],
        "broadsheet": ["sm_width": "wide", "sm_image": "top", "sm_bar": "none", "sm_size": "l"],
        "review": ["sm_width": "narrow", "sm_image": "top", "sm_bar": "none", "sm_title": "regular",
                   "sm_size": "l", "sm_dot": "off"],
        "sunday": ["sm_width": "wide", "sm_image": "alt", "sm_bar": "rule", "sm_size": "l", "sm_tag": "off"],
        "index": ["sm_bar": "none"],
        "masthead": ["sm_bar": "rule", "sm_size": "l"],
        "tinted": ["sm_width": "wide", "sm_bar": "none", "sm_tag": "off"],
        "pullcard": ["sm_bar": "spine", "sm_tag": "off"],
        "cover": ["sm_width": "wide", "sm_image": "top", "sm_bar": "none", "sm_size": "l", "sm_preview": "medium"],
        "mosaic": ["sm_width": "wide", "sm_image": "top", "sm_bar": "none", "sm_preview": "medium"],
        "overlap": ["sm_width": "narrow", "sm_image": "top", "sm_bar": "none", "sm_size": "l"],
    ]

    private static let magazineLayoutFamilies: [String: String] = [
        "lead": "newsblur", "alternating": "newsblur",
        "showcase": "plain", "quiet": "plain", "digest": "plain",
        "broadsheet": "print", "review": "print", "sunday": "print", "index": "print",
        "masthead": "color", "tinted": "color", "pullcard": "color",
        "cover": "picture", "mosaic": "picture", "overlap": "picture",
    ]

    // MARK: - Preset families

    /// The setting that names an area's layout. A preset that sets it is a layout's own preset.
    private static func layoutKey(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .feeds: return "fl_list"
        case .titles: return "st_row"
        case .magazine: return "sm_layout"
        case .grid: return "sg_card"
        case .detail: return "sd_header"
        }
    }

    /// The presets come in families, each a labelled row of the Style screen, as the web menus list them
    /// (appearance_popover.js `preset_groups`). Story titles and Story share five: the reader's own look, plain
    /// reading layouts, ones borrowed from print, ones led by the site's color, and ones led by the story's
    /// image. Feeds has four: the reader's own look, plain lists, ones that change how folders and sites are
    /// built, and ones drawn with each site's color. Within a family the presets that keep the standard layout
    /// come first.
    static func presetFamilies(for area: ReaderAppearanceArea) -> [(title: String, presets: [ReaderAppearancePreset])] {
        let all = presets(for: area)
        let families: [(String, String)]
        if area == .feeds {
            families = [("newsblur", "NewsBlur"), ("plain", NBLocalization.text("Plain")),
                        ("structure", NBLocalization.text("Structure")), ("color", NBLocalization.text("Site color"))]
        } else {
            families = [("newsblur", "NewsBlur"), ("plain", NBLocalization.text("Plain")), ("print", NBLocalization.text("Print")),
                        ("color", NBLocalization.text("Site color")), ("picture", NBLocalization.text("Picture"))]
        }
        let key = layoutKey(for: area)
        return families.map { family in
            let members = all.filter { $0.group == family.0 }
            return (title: family.1,
                    presets: members.filter { $0.values[key] == nil } + members.filter { $0.values[key] != nil })
        }
    }

    /// Whether the story page draws the site itself (StoryHeaderLayout.swift), so StoryDetailObjCViewController.m
    /// leaves out the bar it otherwise lays over the top of the story. Every layout except Standard and Band does
    /// (both Standard and Band show the sticky native feed bar over the story).
    @objc static var storyHeaderDrawsSite: Bool {
        let layout = value("sd_header")
        return layout != "standard" && layout != "band"
    }

    /// Whether the sticky native feed bar over the story uses the flat Band layout (StoryHeaderLayout.swift).
    @objc static var storyHeaderUsesBandBar: Bool {
        value("sd_header") == "band"
    }

    /// Whether the story header shows the story date (`sd_date`), used by StoryBandFeedBarView in StoryHeaderLayout.swift.
    @objc static var storyHeaderShowsDate: Bool {
        isOn("sd_date")
    }

    /// Whether Standard and Band pin the native feed title bar at the top while scrolling (`sd_sticky`).
    @objc static var storyHeaderFeedBarIsSticky: Bool {
        isOn("sd_sticky")
    }

    /// The keys a preset of this area decides: the area's own settings, plus the older ones its presets name.
    /// Excludes user preferences (`sg_cols`, `sg_height`, `sd_sticky`) so switching presets preserves them.
    static func presetKeys(for area: ReaderAppearanceArea) -> [String] {
        let prefix: String
        switch area {
        case .feeds: prefix = "fl_"
        case .titles: prefix = "st_"
        case .magazine: prefix = "sm_"
        case .grid: prefix = "sg_"
        case .detail: prefix = "sd_"
        }
        var keys = defaultValues.keys.filter { $0.hasPrefix(prefix) && !presetExcludedKeys.contains($0) }
        if area == .titles {
            keys += [previewTextKey, previewImageKey, titleSpacingKey]
        }
        return keys.sorted()
    }

    private static func presetValue(_ preset: ReaderAppearancePreset, key: String, standard: ReaderAppearancePreset?) -> String {
        preset.values[key] ?? standard?.values[key] ?? defaultValues[key] ?? value(key)
    }

    /// The preset whose every choice matches the reader's, or nil when the reader has made their own mix.
    static func currentPreset(for area: ReaderAppearanceArea) -> ReaderAppearancePreset? {
        let all = presets(for: area)
        let keys = presetKeys(for: area)
        return all.first { preset in
            keys.allSatisfy { value($0) == presetValue(preset, key: $0, standard: all.first) }
        }
    }

    /// The name shown on the Style rows of the menus: the preset, or Custom.
    @objc(currentPresetTitleForArea:)
    static func currentPresetTitle(for area: ReaderAppearanceArea) -> String {
        currentPreset(for: area)?.title ?? NBLocalization.text("Custom")
    }

    @objc(applyPresetNamed:area:)
    static func applyPreset(named name: String, area: ReaderAppearanceArea) {
        let all = presets(for: area)
        guard let preset = all.first(where: { $0.name == name }) else { return }
        for key in presetKeys(for: area) {
            defaults.set(presetValue(preset, key: key, standard: all.first), forKey: key)
        }
        invalidateCache()
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
        shareWithWidget()
    }

    // MARK: - What the style screen offers

    private static func option(_ value: String, _ title: String) -> ReaderAppearanceOption {
        ReaderAppearanceOption(value: value, title: title)
    }

    private static func toggle(_ key: String, _ title: String) -> ReaderAppearanceSetting {
        ReaderAppearanceSetting(key: key, title: title,
                                options: [option("on", NBLocalization.text("On")), option("off", NBLocalization.text("Off"))],
                                isToggle: true)
    }

    /// StoryRowLayout.swift and FeedDetailMagazineView.swift place some images themselves. Keep the
    /// reader's saved placement as the enabled choice until they explicitly turn the image off.
    private static func imageVisibility(_ key: String, fallback: String) -> ReaderAppearanceSetting {
        let saved = value(key)
        let enabled = saved.isEmpty || saved == "none" ? fallback : saved
        return ReaderAppearanceSetting(key: key, title: NBLocalization.text("Show"), options: [
            option(enabled, NBLocalization.text("On")), option("none", NBLocalization.text("Off")),
        ])
    }

    private static func rowBylineStyle(river: Bool) -> ReaderAppearanceSetting {
        // FeedDetailTableCell.m draws fixed site badges for Chip and Terminal. Inbox always
        // emphasizes the sender, and only Reader and Gazette capitalize the entire byline.
        let layout = StoryRowLayout.name
        let site = river && isOn("st_site") && !StoryRowLayout.siteLeavesByline && !["chip", "terminal"].contains(layout)
        // At Bold, FeedDetailTableCell.m can still emphasize the site with its own color.
        let distinctSiteColor = layout == "tinted" || (layout != "cover" && !bylineColorIsStrong)
        let bold = site && bylineHasAuthorOrTime() && layout != "inbox"
            && (value("st_mweight") != "bold" || distinctSiteColor)
        let time = isOn("st_time") && !StoryRowLayout.timeLeavesByline
        var styles = [ReaderAppearanceOption]()
        if bold { styles.append(option("site", NBLocalization.text("Site in bold"))) }
        styles.append(option("quiet", NBLocalization.text("Plain")))
        if time { styles.append(option("time", NBLocalization.text("Time on right"))) }
        if site || ["reader", "gazette"].contains(layout) {
            styles.append(option("caps", NBLocalization.text("Capitals")))
        }
        let saved = value("st_meta")
        let effective = styles.contains { $0.value == saved } ? saved : (bold ? "site" : "quiet")
        return ReaderAppearanceSetting(key: "st_meta", title: NBLocalization.text("Style"),
                                       options: styles, displayedValue: effective)
    }

    private static var rowImagePlacement: ReaderAppearanceSetting {
        guard StoryRowLayout.imageMode == "side" else { return imageVisibility(previewImageKey, fallback: "large_right") }
        let placements = [
            option("none", NBLocalization.text("None")), option("small_left", NBLocalization.text("Small left")),
            option("large_left", NBLocalization.text("Large left")), option("large_right", NBLocalization.text("Large right")),
            option("small_right", NBLocalization.text("Small right")),
        ]
        return ReaderAppearanceSetting(key: previewImageKey, title: NBLocalization.text("Placement"),
                                       options: placements.filter { StoryRowLayout.sideImageStyle($0.value) == $0.value },
                                       displayedValue: StoryRowLayout.sideImageStyle(value(previewImageKey)))
    }

    private static var gridImageAspect: ReaderAppearanceSetting {
        let card = value("sg_card")
        if ["bento", "cover", "glass"].contains(card) {
            return imageVisibility("sg_aspect", fallback: card == "bento" ? "square" : "16x10")
        }
        return ReaderAppearanceSetting(key: "sg_aspect", title: NBLocalization.text("Aspect"), options: [
            option("none", NBLocalization.text("None")), option("16x9", "16:9"),
            option("16x10", "16:10"), option("4x3", "4:3"), option("square", NBLocalization.text("Square")),
        ])
    }

    private static func magazineImagePlacement(compact: Bool) -> ReaderAppearanceSetting {
        let layout = StoryMagazineStyle(rawValue: value("sm_layout")) ?? .standard
        let supportsSideImages = !compact && [.standard, .alternating, .quiet, .digest, .masthead].contains(layout)
        guard layout == .lead || supportsSideImages else { return imageVisibility("sm_image", fallback: "top") }
        // FeedDetailMagazineView.swift always puts the lead image above the headline. Only the smaller
        // stories below it take a placement, and their images sit to one side.
        let placements = [
            option("none", NBLocalization.text("None")), option("top", NBLocalization.text("Top")),
            option("left", NBLocalization.text("Left")), option("right", NBLocalization.text("Right")),
            option("alt", NBLocalization.text("Alternating")),
        ]
        return ReaderAppearanceSetting(key: "sm_image", title: NBLocalization.text("Placement"),
                                       options: placements.filter { layout != .lead || $0.value != "top" },
                                       displayedValue: layout == .lead && value("sm_image") == "top" ? "left" : nil)
    }

    private static var sizeOptions: [ReaderAppearanceOption] {
        // ReaderAppearance.swift keeps the size abbreviations language-neutral, like clothing sizes.
        [option("xs", "XS"), option("small", "S"), option("medium", "M"), option("large", "L"), option("xl", "XL")]
    }

    /// Size, Color and Weight for one piece of text, always in that order. The size letters stay
    /// language-neutral, like clothing sizes.
    private static func textSettings(size: String, color: String, weight: String) -> [ReaderAppearanceSetting] {
        [
            ReaderAppearanceSetting(key: size, title: NBLocalization.text("Size"), options: [
                option("xs", "XS"), option("s", "S"), option("m", "M"), option("l", "L"), option("xl", "XL"),
            ]),
            ReaderAppearanceSetting(key: color, title: NBLocalization.text("Color"), options: [
                option("lighter", NBLocalization.text("Lighter")), option("light", NBLocalization.text("Light")),
                option("gray", NBLocalization.text("Gray")), option("dark", NBLocalization.text("Dark")),
                option("black", NBLocalization.text("Black")),
            ]),
            ReaderAppearanceSetting(key: weight, title: NBLocalization.text("Weight"), options: [
                option("regular", NBLocalization.text("Regular")), option("medium", NBLocalization.text("Medium")),
                option("semibold", NBLocalization.text("Semibold")), option("bold", NBLocalization.text("Bold")),
            ]),
        ]
    }

    private static func textSizeAndColorSettings(size: String, color: String) -> [ReaderAppearanceSetting] {
        [
            ReaderAppearanceSetting(key: size, title: NBLocalization.text("Size"), options: [
                option("xs", "XS"), option("s", "S"), option("m", "M"), option("l", "L"), option("xl", "XL"),
            ]),
            ReaderAppearanceSetting(key: color, title: NBLocalization.text("Color"), options: [
                option("lighter", NBLocalization.text("Lighter")), option("light", NBLocalization.text("Light")),
                option("gray", NBLocalization.text("Gray")), option("dark", NBLocalization.text("Dark")),
                option("black", NBLocalization.text("Black")),
            ]),
        ]
    }

    private static var readStyleOptions: [ReaderAppearanceOption] {
        [
            option("weight", NBLocalization.text("Regular weight")), option("soft", NBLocalization.text("Lightly")),
            option("fade", NBLocalization.text("Faded")), option("dim", NBLocalization.text("Dimmer")),
            option("ghost", NBLocalization.text("Faintest")),
        ]
    }

    private static var spacingOptions: [ReaderAppearanceOption] {
        [option("compact", NBLocalization.text("Compact")), option("comfortable", NBLocalization.text("Comfortable"))]
    }

    /// ReaderAppearanceView.swift leaves choices that a layout overrides out of the menu. Their saved values
    /// remain available when the reader switches back.
    static func groups(for area: ReaderAppearanceArea, compactPhone: Bool = false, river: Bool = false) -> [ReaderAppearanceGroup] {
        // StoryDetailObjCViewController.m also adds Mark Read on eligible stories in manual mode.
        // Keep the switches available when the last button is off, along with the saved style choices.
        let hasStoryActions = area == .detail && (
            ListenPreferences.storyButtons.contains { ListenPreferences.isActionOn($0.localKey) }
                || StoryActions.servicePreferenceKeys.contains(where: ListenPreferences.isActionOn)
                || NewsBlurAppDelegate.shared?.storyPagesViewController?.currentPage?.showsManualReadButton() == true
        )
        return allGroups(for: area, compactPhone: compactPhone, river: river).compactMap { group in
            let settings = group.settings.filter { setting in
                switch setting.key {
                case "fl_csize", "fl_ccolor":
                    return countsStyle != "hidden"
                case "fl_cweight":
                    return countsStyle != "hidden" && !FeedListLayout.countsAreDots
                case "st_site":
                    // FeedDetailTableCell.m keeps these two site emblems in single-feed lists.
                    return river || ["timeline", "block"].contains(StoryRowLayout.name)
                case "sg_site", "sm_site":
                    return river
                case "st_place":
                    return StoryRowLayout.forcedMetaPlace == nil && storyMetaVisible(river: river)
                case "st_meta":
                    return setting.options.count > 1 && storyMetaVisible(river: river)
                case "st_msize", "st_mcolor", "st_mweight":
                    if bylineHasAuthorOrTime() { return true }
                    guard storyMetaVisible(river: river) else { return false }
                    // FeedDetailTableCell.m preserves the site's ink and Chip's fixed bold face.
                    if setting.key == "st_mcolor" { return !["chip", "tinted", "terminal"].contains(StoryRowLayout.name) }
                    return setting.key != "st_mweight" || StoryRowLayout.name != "chip"
                case "sg_msize", "sg_mcolor":
                    return gridBylineUsesStyle(river: river, color: setting.key == "sg_mcolor")
                case "sm_msize", "sm_mcolor":
                    return magazineBylineUsesStyle(river: river, color: setting.key == "sm_mcolor")
                case previewTextKey:
                    return !StoryRowLayout.hidesPreview
                case "st_psize", "st_pcolor", "st_pweight":
                    return !StoryRowLayout.hidesPreview && value(previewTextKey) != "title"
                case "st_image":
                    return StoryRowLayout.imageMode == "side" && value(previewImageKey) != "none"
                case "st_bar":
                    return !StoryRowLayout.drawsOwnColorBar
                case "sg_psize", "sg_pcolor":
                    return value("sg_preview") != "title"
                case "sm_psize", "sm_pcolor":
                    return value("sm_preview") != "title"
                case "sm_width":
                    return !compactPhone
                case "sd_actions", "sd_actionsize", "sd_actionrest", "sd_labels":
                    return hasStoryActions
                case "sd_msize", "sd_mcolor", "sd_mweight":
                    // Other headers keep a site or reading time in the byline (storyDetailView.css).
                    return isOn("sd_date") || isOn("sd_author")
                        || !["standard", "tinted", "card", "spine"].contains(value("sd_header"))
                case "sd_meta":
                    // StoryHeaderLayout.swift moves the date into the site line for Front Page and a named
                    // Band. Byline always leads with the author.
                    return isOn("sd_date") && isOn("sd_author") && !["front", "byline"].contains(value("sd_header"))
                        && !(river && storyHeaderUsesBandBar)
                case "sd_tags", "sd_tagsat", "sd_gsize", "sd_gcolor", "sd_gweight":
                    return isOn("sd_showtags")
                default:
                    return true
                }
            }
            return settings.isEmpty ? nil : ReaderAppearanceGroup(title: group.title, settings: settings)
        }
    }

    private static func allGroups(for area: ReaderAppearanceArea, compactPhone: Bool, river: Bool) -> [ReaderAppearanceGroup] {
        switch area {
        case .feeds:
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Feed list"), settings: [
                    ReaderAppearanceSetting(key: "fl_list", title: NBLocalization.text("Layout"), options: feedLayouts),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Sites"), settings: [
                    ReaderAppearanceSetting(key: "fl_lines", title: NBLocalization.text("Site names"), options: [
                        option("one", NBLocalization.text("One line")), option("two", NBLocalization.text("Two lines")),
                    ]),
                ] + textSettings(size: "fl_ssize", color: "fl_scolor", weight: "fl_sweight") + [
                    toggle("fl_favicons", NBLocalization.text("Site icons")),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Folders"), settings: [
                    ReaderAppearanceSetting(key: "fl_folders", title: NBLocalization.text("Folder names"), options: [
                        option("regular", NBLocalization.text("As written")), option("caps", NBLocalization.text("Capitals")),
                    ]),
                ] + textSettings(size: "fl_fsize", color: "fl_fcolor", weight: "fl_fweight")),
                // FeedListLayout.swift uses a dot instead of the default badge in Dots and a caption
                // under the name when Large has no badge.
                ReaderAppearanceGroup(title: NBLocalization.text("Unread counts"), settings: [
                    ReaderAppearanceSetting(key: "fl_counts", title: NBLocalization.text("Shape"), options: [
                        option("square", FeedListLayout.name == "dots" ? NBLocalization.text("Dots") : NBLocalization.text("Square")),
                        option("round", NBLocalization.text("Round")),
                        option("plain", NBLocalization.text("Number")),
                        option("hidden", FeedListLayout.isLarge ? NBLocalization.text("Under title") : NBLocalization.text("Hidden")),
                    ]),
                ] + textSettings(size: "fl_csize", color: "fl_ccolor", weight: "fl_cweight")),
                ReaderAppearanceGroup(title: NBLocalization.text("Text"), settings: [
                    ReaderAppearanceSetting(key: feedFontSizeKey, title: NBLocalization.text("Size"), options: sizeOptions),
                    ReaderAppearanceSetting(key: feedSpacingKey, title: NBLocalization.text("Spacing"), options: spacingOptions),
                ]),
            ]
        case .titles:
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Story row"), settings: [
                    ReaderAppearanceSetting(key: "st_row", title: NBLocalization.text("Layout"), options: rowLayouts),
                ]),
                // The title's size beside the rest of the row; the Text group's Size scales the whole row.
                ReaderAppearanceGroup(title: NBLocalization.text("Title"),
                                      settings: textSettings(size: "st_size", color: "st_color", weight: "st_title")),
                ReaderAppearanceGroup(title: NBLocalization.text("Byline"), settings: [
                    ReaderAppearanceSetting(key: "st_place", title: NBLocalization.text("Position"), options: [
                        option("below", value(previewTextKey) == "title" ? NBLocalization.text("Bottom") : NBLocalization.text("Below preview")),
                        option("between", NBLocalization.text("Under title")),
                        option("above", NBLocalization.text("Above title")),
                    ]),
                    rowBylineStyle(river: river),
                    toggle("st_site", NBLocalization.text("Site")),
                    toggle("st_author", NBLocalization.text("Author")),
                    toggle("st_time", NBLocalization.text("Time")),
                    toggle("st_dot", NBLocalization.text("Unread mark")),
                ] + textSettings(size: "st_msize", color: "st_mcolor", weight: "st_mweight")),
                ReaderAppearanceGroup(title: NBLocalization.text("Preview"), settings: [
                    ReaderAppearanceSetting(key: previewTextKey, title: NBLocalization.text("Length"), options: [
                        option("title", NBLocalization.text("None")), option("short", NBLocalization.text("Short")),
                        option("medium", NBLocalization.text("Medium")), option("long", NBLocalization.text("Long")),
                    ]),
                ] + textSettings(size: "st_psize", color: "st_pcolor", weight: "st_pweight")),
                ReaderAppearanceGroup(title: NBLocalization.text("Image"), settings: [
                    rowImagePlacement,
                    ReaderAppearanceSetting(key: "st_image", title: NBLocalization.text("Shape"), options: [
                        option("tall", NBLocalization.text("Story height")), option("square", NBLocalization.text("Square")), option("wide", NBLocalization.text("Landscape")),
                    ]),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Row"), settings: [
                    ReaderAppearanceSetting(key: "st_bar", title: NBLocalization.text("Site color"), options: [
                        option("inset", NBLocalization.text("Inset")), option("bar", NBLocalization.text("Bar")),
                        option("hair", NBLocalization.text("Hairline")), option("none", NBLocalization.text("None")),
                    ]),
                    ReaderAppearanceSetting(key: "st_read", title: NBLocalization.text("Read stories"), options: [
                        option("weight", NBLocalization.text("Regular weight")), option("soft", NBLocalization.text("Lightly")), option("fade", NBLocalization.text("Faded")),
                        option("dim", NBLocalization.text("Dimmer")), option("ghost", NBLocalization.text("Faintest")),
                    ]),
                    ReaderAppearanceSetting(key: titleSpacingKey, title: NBLocalization.text("Spacing"), options: spacingOptions),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Text"), settings: [
                    ReaderAppearanceSetting(key: titleFontSizeKey, title: NBLocalization.text("Size"), options: sizeOptions),
                ]),
            ]
        case .magazine:
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Magazine"), settings: [
                    ReaderAppearanceSetting(key: "sm_layout", title: NBLocalization.text("Layout"), options: magazineLayouts),
                    ReaderAppearanceSetting(key: "sm_width", title: NBLocalization.text("Width"), options: [
                        option("narrow", NBLocalization.text("Narrow")),
                        option("standard", NBLocalization.text("Standard")),
                        option("wide", NBLocalization.text("Wide")),
                    ]),
                    ReaderAppearanceSetting(key: "sm_spacing", title: NBLocalization.text("Spacing"), options: spacingOptions),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Title"),
                                      settings: textSettings(size: "sm_size", color: "sm_color", weight: "sm_title")),
                ReaderAppearanceGroup(title: NBLocalization.text("Byline"), settings: [
                    toggle("sm_site", NBLocalization.text("Site")),
                    toggle("sm_author", NBLocalization.text("Author")),
                    toggle("sm_time", NBLocalization.text("Time")),
                    toggle("sm_dot", NBLocalization.text("Unread mark")),
                    toggle("sm_tag", NBLocalization.text("Tag")),
                ] + textSizeAndColorSettings(size: "sm_msize", color: "sm_mcolor")),
                ReaderAppearanceGroup(title: NBLocalization.text("Preview"), settings: [
                    ReaderAppearanceSetting(key: "sm_preview", title: NBLocalization.text("Length"), options: [
                        option("title", NBLocalization.text("None")),
                        option("small", NBLocalization.text("Short")),
                        option("medium", NBLocalization.text("Medium")),
                        option("large", NBLocalization.text("Long")),
                    ]),
                ] + textSizeAndColorSettings(size: "sm_psize", color: "sm_pcolor")),
                ReaderAppearanceGroup(title: NBLocalization.text("Image"), settings: [
                    magazineImagePlacement(compact: compactPhone),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Row"), settings: [
                    ReaderAppearanceSetting(key: "sm_bar", title: NBLocalization.text("Site color"), options: [
                        option("inset", NBLocalization.text("Inset")),
                        option("rule", NBLocalization.text("Rule")),
                        option("spine", NBLocalization.text("Spine")),
                        option("none", NBLocalization.text("None")),
                    ]),
                    ReaderAppearanceSetting(key: "sm_read", title: NBLocalization.text("Read stories"), options: readStyleOptions),
                ]),
            ]
        case .grid:
            let columnOptions: [ReaderAppearanceOption] = compactPhone
                ? [option("auto", NBLocalization.text("Auto")), option("1", "1"), option("2", "2")]
                : [option("auto", NBLocalization.text("Auto")), option("1", "1"), option("2", "2"), option("3", "3"), option("4", "4")]
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Grid"), settings: [
                    ReaderAppearanceSetting(key: "sg_card", title: NBLocalization.text("Layout"), options: gridCardLayouts),
                    ReaderAppearanceSetting(key: "sg_cols", title: NBLocalization.text("Columns"), options: columnOptions),
                    ReaderAppearanceSetting(key: "sg_height", title: NBLocalization.text("Height"), options: [
                        option("auto", NBLocalization.text("Auto")),
                        option("short", NBLocalization.text("Short", context: "grid height")),
                        option("medium", NBLocalization.text("Medium", context: "grid height")),
                        option("tall", NBLocalization.text("Tall", context: "grid height")),
                    ]),
                    ReaderAppearanceSetting(key: "sg_spacing", title: NBLocalization.text("Spacing"), options: spacingOptions),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Title"),
                                      settings: textSettings(size: "sg_size", color: "sg_color", weight: "sg_title")),
                ReaderAppearanceGroup(title: NBLocalization.text("Byline"), settings: [
                    toggle("sg_site", NBLocalization.text("Site")),
                    toggle("sg_author", NBLocalization.text("Author")),
                    toggle("sg_time", NBLocalization.text("Time")),
                    toggle("sg_dot", NBLocalization.text("Unread mark")),
                    toggle("sg_tag", NBLocalization.text("Tag")),
                ] + textSizeAndColorSettings(size: "sg_msize", color: "sg_mcolor")),
                ReaderAppearanceGroup(title: NBLocalization.text("Preview"), settings: [
                    ReaderAppearanceSetting(key: "sg_preview", title: NBLocalization.text("Length"), options: [
                        option("title", NBLocalization.text("None")),
                        option("small", NBLocalization.text("Short")),
                        option("medium", NBLocalization.text("Medium")),
                        option("large", NBLocalization.text("Long")),
                    ]),
                ] + textSizeAndColorSettings(size: "sg_psize", color: "sg_pcolor")),
                ReaderAppearanceGroup(title: NBLocalization.text("Image"), settings: [
                    gridImageAspect,
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Card"), settings: [
                    ReaderAppearanceSetting(key: "sg_bar", title: NBLocalization.text("Site color"), options: [
                        option("inset", NBLocalization.text("Inset")),
                        option("rail", NBLocalization.text("Top rail")),
                        option("spine", NBLocalization.text("Spine")),
                        option("none", NBLocalization.text("None")),
                    ]),
                    ReaderAppearanceSetting(key: "sg_read", title: NBLocalization.text("Read stories"), options: readStyleOptions),
                ]),
            ]
        case .detail:
            var headerSettings: [ReaderAppearanceSetting] = [
                ReaderAppearanceSetting(key: "sd_header", title: NBLocalization.text("Layout"), options: headerLayouts),
            ]
            // ReaderAppearance.swift: only Standard and Band draw the native feed title bar, so hide Sticky feed bar for other headers.
            if !storyHeaderDrawsSite {
                headerSettings.append(toggle("sd_sticky", NBLocalization.text("Sticky feed bar")))
            }
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Header"), settings: headerSettings),
                ReaderAppearanceGroup(title: NBLocalization.text("Story text"), settings: [
                    toggle("sd_lede", NBLocalization.text("Larger first paragraph")),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Title"),
                                      settings: textSettings(size: "sd_tsize", color: "sd_tcolor", weight: "sd_tweight")),
                ReaderAppearanceGroup(title: NBLocalization.text("Byline"), settings: [
                    ReaderAppearanceSetting(key: "sd_meta", title: NBLocalization.text("Order"), options: [
                        option("inline", NBLocalization.text("Date · Author")), option("author", NBLocalization.text("Author · Date")),
                        option("stacked", NBLocalization.text("Stacked")), option("caps", NBLocalization.text("Capitals")),
                    ]),
                    toggle("sd_date", NBLocalization.text("Date")),
                    toggle("sd_author", NBLocalization.text("Author")),
                    toggle("sd_showtags", NBLocalization.text("Tags")),
                ] + textSettings(size: "sd_msize", color: "sd_mcolor", weight: "sd_mweight")),
                // The tags' size scales the whole tag; a liked or disliked tag keeps its green or red.
                ReaderAppearanceGroup(title: NBLocalization.text("Tags"), settings: [
                    ReaderAppearanceSetting(key: "sd_tags", title: NBLocalization.text("Style"), options: [
                        option("pill", NBLocalization.text("Filled")), option("outline", NBLocalization.text("Outlined")), option("hash", NBLocalization.text("#tags")),
                        option("caps", NBLocalization.text("Capitals")), option("link", NBLocalization.text("Links")),
                    ]),
                    ReaderAppearanceSetting(key: "sd_tagsat", title: NBLocalization.text("Position"), options: [
                        option("line", NBLocalization.text("Own line")), option("inline", NBLocalization.text("After byline")),
                    ]),
                ] + textSettings(size: "sd_gsize", color: "sd_gcolor", weight: "sd_gweight")),
                ReaderAppearanceGroup(title: NBLocalization.text("Actions"), settings: [
                    ReaderAppearanceSetting(key: "sd_actions", title: NBLocalization.text("Shape"), options: [
                        option("soft", NBLocalization.text("Filled")), option("round", NBLocalization.text("Round")),
                        option("pill", NBLocalization.text("Outlined")), option("ios", NBLocalization.text("Bordered")),
                    ]),
                    ReaderAppearanceSetting(key: "sd_actionsize", title: NBLocalization.text("Size"), options: [
                        option("small", NBLocalization.text("Small")), option("regular", NBLocalization.text("Regular")),
                    ]),
                    ReaderAppearanceSetting(key: "sd_actionrest", title: NBLocalization.text("At rest"), options: [
                        option("ghost", NBLocalization.text("Ghost")), option("faded", NBLocalization.text("Faded")), option("full", NBLocalization.text("Full")),
                    ]),
                    toggle("sd_labels", NBLocalization.text("Names")),
                    // Which buttons a story has, saved to the account and shared with the web. The app has no
                    // related stories for a story, so the web's Related button is not offered here.
                    ReaderAppearanceSetting(key: "story_buttons", title: NBLocalization.text("Buttons"), options: [
                        option("show_sideoption_email", NBLocalization.text("Email")),
                        option("show_sideoption_save", NBLocalization.text("Save")),
                        option("show_sideoption_train", NBLocalization.text("Train")),
                        option("show_sideoption_share", NBLocalization.text("Share")),
                        option("show_ask_ai", NBLocalization.text("Ask AI")),
                        option("show_sideoption_listen", NBLocalization.text("Listen")),
                    ], isAccountToggles: true),
                    ReaderAppearanceSetting(key: "story_sharing", title: NBLocalization.text("Sharing"),
                                            options: StoryActions.services.map { option($0.preferenceKey, $0.title) },
                                            isAccountToggles: true),
                ]),
            ]
        }
    }

    // MARK: - Story page

    /// Classes for the story page's body, one per choice, named as the web names them (NB-sd-tsize-m).
    /// clients/ios/static/storyDetailView.css answers to them.
    static var storyBodyClasses: String {
        defaultValues.keys
            .filter { $0.hasPrefix("sd_") }
            .sorted()
            .map { "NB-" + $0.replacingOccurrences(of: "_", with: "-") + "-" + value($0) }
            .joined(separator: " ")
    }

    /// JavaScript that replaces the story page's style classes without reloading the story.
    static var storyBodyClassScript: String {
        "(function () { var b = document.body; if (!b) return; "
            + "b.className = b.className.split(/\\s+/).filter(function (c) { return c.indexOf('NB-sd-') !== 0; })"
            + ".concat('\(storyBodyClasses)'.split(' ')).join(' '); })();"
    }
}
