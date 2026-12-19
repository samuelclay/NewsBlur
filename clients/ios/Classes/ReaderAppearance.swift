//
//  ReaderAppearance.swift
//  NewsBlur
//
//  The style choices for the feed list, story titles (Split/List, Magazine, Grid) and the story,
//  matching the web reader (media/js/newsblur/views/appearance_popover.js).
//  Each choice is a string in UserDefaults under the web's own name (fl_counts, st_title, sd_tags,
//  *_variant, sd_spacing, and so on), kept on this device. Drawing code asks this class for values,
//  and ReaderAppearanceView.swift is the screen that changes them.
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
    var iconName: String? = nil
    /// Leftmost "Hide" option on a spectrum track.
    var isHide = false
    /// Value represents a binary on/off key in a `Show` chip row (`isShowRow`).
    var onValue: String = "on"
    var offValue: String = "off"
    var id: String { value }
}

/// A per-style flavor (variant) shown in the 1-line Variant bar directly under Styles.
struct ReaderStyleVariant: Identifiable, Equatable {
    let id: String
    let title: String
    let values: [String: String]

    init(id: String, title: String, values: [String: String] = [:]) {
        self.id = id
        self.title = title
        self.values = values
    }
}

/// A setting drawn as one row of choices, an evenly-weighted spectrum track, a Show chip row,
/// or account-level toggles.
struct ReaderAppearanceSetting: Identifiable {
    let key: String
    let title: String
    let options: [ReaderAppearanceOption]
    var isToggle = false
    /// Single-row Show chip toggle group: each option's `value` is a preference key toggled between `onValue`/`offValue`.
    var isShowRow = false
    /// Evenly-weighted segmented spectrum track (`Hide` leftmost where hideable, active style's default dotted).
    var isSpectrum = false
    /// Virtual spectrum control backed by multiple underlying preferences (`st_image_tier`, `sm_image_toggle`, `sd_tags_tier`).
    var isVirtual = false
    /// A row of on and off chips, one per option, where each option's value is the key of an account
    /// preference shared with the web (Listen/ListenPreferences.swift) and not a style choice.
    var isAccountToggles = false
    /// Only offered in this story layout (ReaderAppearance.layoutFilter).
    var layout: String?
    /// The effective choice when the layout maps a saved setting to a different one.
    var displayedValue: String?
    /// Active Style + Variant's default option value, drawn with a subtle bottom indicator dot on spectrum tracks.
    var defaultOptionValue: String?
    var id: String { key }
}

/// A titled group of settings, such as Customize or Actions.
struct ReaderAppearanceGroup: Identifiable {
    let title: String
    let settings: [ReaderAppearanceSetting]
    var id: String { title }
}

/// A named Style with optional per-style variants. Choosing a Style resets area defaults while preserving
/// user-scoped settings (like font size, columns, height, sticky bar).
struct ReaderAppearancePreset: Identifiable {
    let name: String
    let title: String
    let values: [String: String]
    /// The family a style is listed under on the Style screen (ReaderAppearance.presetFamilies).
    var group: String?
    /// Per-style variants (2-3 tailored flavors per style).
    var variants: [ReaderStyleVariant] = [ReaderStyleVariant(id: "default", title: NBLocalization.text("Default"))]
    var id: String { name }
}

typealias ReaderAppearanceStyle = ReaderAppearancePreset

@objcMembers
class ReaderAppearance: NSObject {
    /// Posted after any style choice changes. The object is the changed key, or nil for a style/variant/reset.
    static let didChangeNotification = Notification.Name("ReaderAppearanceDidChange")

    // MARK: - Keys shared with older settings

    static let previewTextKey = "story_list_preview_text_size"
    static let previewImageKey = "story_list_preview_images_size"
    static let feedFontSizeKey = "feed_list_font_size"
    static let feedSpacingKey = "feed_list_spacing"
    /// Story titles have their own size and spacing. Until a reader sets them they follow the feed list's.
    static let titleFontSizeKey = "story_list_font_size"
    static let titleSpacingKey = "story_list_spacing"
    static let storyFontKey = "fontStyle"
    static let storyFontSizeKey = "story_font_size"
    static let storyLineSpacingKey = "story_line_spacing"

    private static let weightKeys: Set<String> = [
        "fl_sweight", "fl_fweight", "fl_cweight",
        "st_title", "st_mweight", "st_pweight",
        "sd_tweight", "sd_mweight", "sd_gweight",
        "sg_title", "sm_title",
    ]

    private static let defaultValues: [String: String] = [
        "fl_list": "standard", "fl_variant": "default",
        "fl_counts": "square", "fl_lines": "one", "fl_favicons": "on", "fl_foldericons": "on", "fl_folders": "regular",
        // ReaderAppearance.swift: site and folder names have always been drawn in Whitney Medium here, so
        // Medium is their default weight and the default row looks as it did.
        "fl_ssize": "m", "fl_scolor": "dark", "fl_sweight": "medium",
        "fl_fsize": "m", "fl_fcolor": "gray", "fl_fweight": "medium",
        "fl_csize": "m", "fl_ccolor": "black", "fl_cweight": "bold",
        feedSpacingKey: "comfortable",
        // Story titles (Split/List)
        "st_row": "standard", "st_variant": "default",
        "st_title": "bold", "st_size": "m", "st_color": "black",
        "st_place": "below", "st_meta": "site", "st_siteicon": "on", "st_site": "on", "st_author": "on",
        "st_time": "on", "st_dot": "on", "st_msize": "m", "st_mcolor": "light", "st_mweight": "regular",
        "st_psize": "s", "st_pcolor": "gray", "st_pweight": "regular", "st_image": "tall", "st_bar": "inset",
        "st_read": "dim",
        // Story detail
        "sd_header": "standard", "sd_variant": "default", "sd_spacing": "comfortable", "sd_tint": "none",
        "sd_tsize": "m", "sd_tcolor": "black", "sd_tweight": "bold",
        "sd_meta": "inline", "sd_date": "on", "sd_author": "on", "sd_showtags": "on",
        "sd_msize": "m", "sd_mcolor": "light", "sd_mweight": "regular",
        "sd_tags": "pill", "sd_tagsat": "line", "sd_gsize": "m", "sd_gcolor": "gray", "sd_gweight": "regular",
        "sd_actions": "soft", "sd_actionsize": "small",
        "sd_actionrest": "faded", "sd_labels": "on", "sd_lede": "off",
        "sd_sticky": "on",
        storyFontKey: "GothamNarrow-Book",
        // Grid (sg_*)
        "sg_card": "standard", "sg_variant": "default", "sg_cols": "auto", "sg_height": "auto",
        "sg_aspect": "16x10", "sg_preview": "medium", "sg_bar": "inset",
        "sg_size": "m", "sg_color": "black", "sg_title": "bold",
        "sg_siteicon": "on", "sg_site": "on", "sg_author": "on", "sg_time": "on", "sg_dot": "on", "sg_tag": "off",
        "sg_msize": "m", "sg_mcolor": "light",
        "sg_psize": "s", "sg_pcolor": "gray",
        "sg_read": "dim", "sg_spacing": "comfortable",
        // Magazine (sm_*)
        "sm_layout": "standard", "sm_variant": "default", "sm_width": "standard", "sm_image": "right",
        "sm_preview": "large", "sm_bar": "inset",
        "sm_size": "m", "sm_color": "black", "sm_title": "bold",
        "sm_siteicon": "on", "sm_site": "on", "sm_author": "on", "sm_time": "on", "sm_dot": "on", "sm_tag": "on",
        "sm_msize": "m", "sm_mcolor": "light",
        "sm_psize": "m", "sm_pcolor": "dark",
        "sm_read": "dim", "sm_spacing": "comfortable",
    ]

    /// User-scoped preferences that stay intact when switching styles and do not mark a style as Modified.
    private static let presetExcludedKeys: Set<String> = [
        "sg_cols", "sg_height", "sm_width", "sd_sticky",
        "sd_actions", "sd_actionsize", "sd_actionrest", "sd_labels",
        feedFontSizeKey, titleFontSizeKey, storyFontKey, storyFontSizeKey, storyLineSpacingKey,
    ]

    /// Legacy retired style IDs mapped onto their canonical (style, variant) pair across all five areas.
    private static let legacyStyleAliases: [ReaderAppearanceArea: [String: (style: String, variant: String)]] = [
        .feeds: [
            "airy": ("standard", "default"),
            "rounded": ("standard", "round"),
            "quiet": ("standard", "plain"),
        ],
        .titles: [
            "front": ("gazette", "front-page"),
            "banner": ("card", "banner"),
            "minimal": ("wire", "default"),
            "reader": ("standard", "default"),
            "quiet": ("standard", "default"),
            "headline": ("standard", "default"),
            "magazine": ("standard", "default"),
            "large": ("standard", "default"),
            "soft": ("standard", "default"),
            "compact": ("standard", "default"),
        ],
        .magazine: [
            "showcase": ("standard", "top-hero"),
            "sunday": ("broadsheet", "sunday"),
        ],
        .grid: [
            "top_rail": ("standard", "top-rail"),
            "compact": ("standard", "default"),
            "spine": ("standard", "default"),
            "gallery": ("framed", "gallery-mat"),
        ],
        .detail: [
            "band": ("standard", "band"),
            "ledger": ("reader", "ledger"),
            "emblem": ("byline", "emblem"),
            "night": ("poster", "night"),
            "front": ("splithero", "default"),
            "longform": ("quiet", "default"),
            "bold": ("standard", "default"),
            "magazine": ("standard", "default"),
            "minimal": ("standard", "default"),
        ],
    ]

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

    // MARK: - Style & variant resolution

    private static func styleKey(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .feeds: return "fl_list"
        case .titles: return "st_row"
        case .magazine: return "sm_layout"
        case .grid: return "sg_card"
        case .detail: return "sd_header"
        }
    }

    private static func variantKey(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .feeds: return "fl_variant"
        case .titles: return "st_variant"
        case .magazine: return "sm_variant"
        case .grid: return "sg_variant"
        case .detail: return "sd_variant"
        }
    }

    private static func areaForStyleKey(_ key: String) -> ReaderAppearanceArea? {
        switch key {
        case "fl_list": return .feeds
        case "st_row": return .titles
        case "sm_layout": return .magazine
        case "sg_card": return .grid
        case "sd_header": return .detail
        default: return nil
        }
    }

    private static func areaForVariantKey(_ key: String) -> ReaderAppearanceArea? {
        switch key {
        case "fl_variant": return .feeds
        case "st_variant": return .titles
        case "sm_variant": return .magazine
        case "sg_variant": return .grid
        case "sd_variant": return .detail
        default: return nil
        }
    }

    static func resolveStyleAndVariant(area: ReaderAppearanceArea, rawStyle: String?, rawVariant: String?) -> (style: ReaderAppearancePreset, variant: ReaderStyleVariant) {
        let all = presets(for: area)
        let rawS = (rawStyle ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let rawV = (rawVariant ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        var styleName = rawS.isEmpty ? "standard" : rawS
        var variantId = rawV
        if let alias = legacyStyleAliases[area]?[styleName] {
            styleName = alias.style
            if variantId.isEmpty || variantId == "default" {
                variantId = alias.variant
            }
        }
        let style = all.first { $0.name == styleName } ?? all[0]
        let variants = style.variants.isEmpty ? [ReaderStyleVariant(id: "default", title: NBLocalization.text("Default"))] : style.variants
        let variant = variants.first { $0.id == variantId } ?? variants[0]
        return (style, variant)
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
        if let area = areaForStyleKey(key) {
            return resolveStyleAndVariant(area: area,
                                          rawStyle: defaults.string(forKey: key),
                                          rawVariant: defaults.string(forKey: variantKey(for: area))).style.name
        }
        if let area = areaForVariantKey(key) {
            return resolveStyleAndVariant(area: area,
                                          rawStyle: defaults.string(forKey: styleKey(for: area)),
                                          rawVariant: defaults.string(forKey: key)).variant.id
        }
        if let stored = defaults.string(forKey: key), !stored.isEmpty {
            // Weight and size were one choice before they were two: Quiet and Larger both map to Bold now that Semibold is retired.
            if key == "st_title", let weight = ["quiet": "bold", "larger": "bold"][stored] {
                return weight
            }
            // Normalize retired "semibold" weight choices onto "bold".
            if stored == "semibold", weightKeys.contains(key) {
                return "bold"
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

    private static func pinLegacy(before key: String) {
        let siteIconSplits = ["st_site": "st_siteicon", "sm_site": "sm_siteicon", "sg_site": "sg_siteicon"]
        if let iconKey = siteIconSplits[key], (defaults.string(forKey: iconKey) ?? "").isEmpty {
            defaults.set(value(iconKey), forKey: iconKey)
        }
        let splits = ["st_title": ("larger", "st_size"), "fl_folders": ("quiet", "fl_fweight")]
        guard let (old, other) = splits[key], defaults.string(forKey: key) == old,
              (defaults.string(forKey: other) ?? "").isEmpty, let kept = legacyValue(other) else { return }
        defaults.set(kept, forKey: other)
    }

    private static func legacyValue(_ key: String) -> String? {
        switch key {
        case "st_pcolor":
            return ["light": "lighter", "dark": "dark"][defaults.string(forKey: "st_preview") ?? ""]
        case "st_psize":
            return defaults.string(forKey: "st_preview") == "small" ? "s" : nil
        case "st_size":
            return defaults.string(forKey: "st_title") == "larger" ? "xl" : nil
        case "sd_tsize":
            return ["medium": "l", "large": "l", "bold": "l", "heavy": "xl"][defaults.string(forKey: "sd_title") ?? ""]
        case "sd_tweight":
            return ["medium": "medium", "large": "bold", "bold": "bold", "heavy": "bold"][defaults.string(forKey: "sd_title") ?? ""]
        case "sd_tint":
            let resolved = resolveStyleAndVariant(area: .detail,
                                                  rawStyle: defaults.string(forKey: "sd_header"),
                                                  rawVariant: defaults.string(forKey: "sd_variant"))
            return resolved.variant.values["sd_tint"] ?? resolved.style.values["sd_tint"]
        case "fl_fweight":
            return defaults.string(forKey: "fl_folders") == "quiet" ? "regular" : nil
        case "fl_foldericons":
            let resolved = resolveStyleAndVariant(area: .feeds,
                                                  rawStyle: defaults.string(forKey: "fl_list"),
                                                  rawVariant: defaults.string(forKey: "fl_variant"))
            return resolved.variant.values["fl_foldericons"] ?? resolved.style.values["fl_foldericons"]
        case "st_site":
            let resolved = resolveStyleAndVariant(area: .titles,
                                                  rawStyle: defaults.string(forKey: "st_row"),
                                                  rawVariant: defaults.string(forKey: "st_variant"))
            return resolved.variant.values["st_site"] ?? resolved.style.values["st_site"]
        case "sg_site":
            let resolved = resolveStyleAndVariant(area: .grid,
                                                  rawStyle: defaults.string(forKey: "sg_card"),
                                                  rawVariant: defaults.string(forKey: "sg_variant"))
            return resolved.variant.values["sg_site"] ?? resolved.style.values["sg_site"]
        case "st_siteicon":
            return defaults.string(forKey: "st_site") == "off" ? "off" : nil
        case "sm_siteicon":
            return defaults.string(forKey: "sm_site") == "off" ? "off" : nil
        case "sg_siteicon":
            return defaults.string(forKey: "sg_site") == "off" ? "off" : nil
        case "sg_cols":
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
        if handleVirtualSet(newValue, for: key) {
            return
        }
        pinInherited(for: key)
        pinLegacy(before: key)
        if let area = areaForStyleKey(key) {
            let resolved = resolveStyleAndVariant(area: area, rawStyle: newValue, rawVariant: nil)
            if key == "fl_list" {
                let needsBadge = countsStyle == "hidden" &&
                    (FeedListLayout.isLarge || resolved.style.name == "ledger" || resolved.style.name == "tintcounts")
                if resolved.style.name == "dots" || resolved.style.name == "large" || needsBadge {
                    defaults.set(resolved.style.values["fl_counts"] ?? defaultValues["fl_counts"], forKey: "fl_counts")
                }
                if resolved.style.name == "colordots" {
                    defaults.set("on", forKey: "fl_favicons")
                }
            }
            defaults.set(resolved.style.name, forKey: key)
            defaults.set(resolved.variant.id, forKey: variantKey(for: area))
            invalidateCache()
            NotificationCenter.default.post(name: didChangeNotification, object: key)
            shareWithWidget()
            return
        }
        defaults.set(newValue, forKey: key)
        invalidateCache()
        NotificationCenter.default.post(name: didChangeNotification, object: key)
        shareWithWidget()
    }

    // MARK: - Virtual streamlined spectrum controls

    static func virtualValue(for key: String) -> String {
        switch key {
        case "st_image_tier":
            let ip = value(previewImageKey)
            if ip.isEmpty || ip == "none" { return "none" }
            if StoryRowLayout.usesFixedImageFrame { return "show" }
            if ip.hasPrefix("large_") { return "large" }
            if value("st_image") == "square" { return "small" }
            return "medium"
        case "sm_image_toggle":
            return value("sm_image") == "none" ? "none" : "show"
        case "sd_tags_tier":
            if !isOn("sd_showtags") { return "off" }
            let tags = value("sd_tags")
            return tags == "link" ? "caps" : (tags.isEmpty ? "pill" : tags)
        default:
            return value(key)
        }
    }

    private static func virtualDefault(for key: String, baseline: [String: String]) -> String? {
        switch key {
        case "st_image_tier":
            let ip = baseline[previewImageKey] ?? "small_right"
            if ip == "none" { return "none" }
            if StoryRowLayout.usesFixedImageFrame { return "show" }
            if ip.hasPrefix("large_") { return "large" }
            if baseline["st_image"] == "square" { return "small" }
            return "medium"
        case "sm_image_toggle":
            return baseline["sm_image"] == "none" ? "none" : "show"
        case "sd_tags_tier":
            if baseline["sd_showtags"] == "off" { return "off" }
            let tags = baseline["sd_tags"] ?? "pill"
            return tags == "link" ? "caps" : tags
        default:
            return baseline[key]
        }
    }

    private static func handleVirtualSet(_ newValue: String, for key: String) -> Bool {
        switch key {
        case "st_image_tier":
            let style = currentStyle(for: .titles)
            let variant = currentVariant(for: .titles)
            let curIp = value(previewImageKey)
            let side = curIp.hasSuffix("_left") ? "left" : "right"
            if newValue == "none" {
                defaults.set("none", forKey: previewImageKey)
            } else if newValue == "show" {
                let base = styleBaseline(for: .titles, style: style, variant: variant)
                let natural = base[previewImageKey] ?? "large_\(side)"
                defaults.set(natural == "none" ? "large_\(side)" : natural, forKey: previewImageKey)
            } else if newValue == "small" {
                defaults.set("small_\(side)", forKey: previewImageKey)
                defaults.set("square", forKey: "st_image")
            } else if newValue == "medium" {
                defaults.set("small_\(side)", forKey: previewImageKey)
                defaults.set("tall", forKey: "st_image")
            } else if newValue == "large" {
                defaults.set("large_\(side)", forKey: previewImageKey)
                defaults.set("tall", forKey: "st_image")
            }
            invalidateCache()
            NotificationCenter.default.post(name: didChangeNotification, object: previewImageKey)
            shareWithWidget()
            return true
        case "sm_image_toggle":
            if newValue == "none" {
                defaults.set("none", forKey: "sm_image")
            } else {
                let style = currentStyle(for: .magazine)
                let variant = currentVariant(for: .magazine)
                let base = styleBaseline(for: .magazine, style: style, variant: variant)
                let natural = base["sm_image"] ?? "right"
                defaults.set(natural == "none" ? "right" : natural, forKey: "sm_image")
            }
            invalidateCache()
            NotificationCenter.default.post(name: didChangeNotification, object: "sm_image")
            shareWithWidget()
            return true
        case "sd_tags_tier":
            if newValue == "off" {
                defaults.set("off", forKey: "sd_showtags")
            } else {
                defaults.set("on", forKey: "sd_showtags")
                defaults.set(newValue, forKey: "sd_tags")
            }
            invalidateCache()
            NotificationCenter.default.post(name: didChangeNotification, object: "sd_tags")
            return true
        default:
            return false
        }
    }

    // MARK: - Widget

    private static let widgetStyleKeys = ["st_title", "st_size", "st_color", "st_place", "st_meta", "st_siteicon", "st_site", "st_author",
                                          "st_time", "st_msize", "st_mcolor", "st_mweight", "st_bar"]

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

    private static func pinInherited(for parentKey: String) {
        for (child, parent) in inherited where parent == parentKey {
            if (defaults.string(forKey: child) ?? "").isEmpty {
                defaults.set(value(parent), forKey: child)
            }
        }
    }

    // MARK: - Typed answers & 5-step Density helpers

    static var titleFontSize: String { value(titleFontSizeKey) }

    /// 5-step balanced density multiplier (`tight` -> `airy`, `comfortable` == 1.0).
    static func densityScale(for spacing: String) -> CGFloat {
        switch spacing {
        case "tight": return 0.52
        case "compact": return 0.74
        case "roomy": return 1.28
        case "airy": return 1.58
        default: return 1.0
        }
    }

    static var titleSpacingIsCompact: Bool {
        let s = value(titleSpacingKey)
        return s == "tight" || s == "compact"
    }

    static var feedSpacingIsCompact: Bool {
        let s = value(feedSpacingKey)
        return s == "tight" || s == "compact"
    }

    /// Row height adjustment (pt) for FeedsObjCViewController.m across the 5 feed list densities.
    @objc static var feedSpacingAdjustment: CGFloat {
        switch value(feedSpacingKey) {
        case "tight": return -10
        case "compact": return -6
        case "roomy": return 6
        case "airy": return 12
        default: return 0
        }
    }

    /// Comfort margin (pt) for FeedDetailTableCell.m & StoryTextLayoutCache.swift across the 5 story title densities.
    @objc static var titleComfortMargin: CGFloat {
        switch value(titleSpacingKey) {
        case "tight": return 0
        case "compact": return 2
        case "roomy": return 16
        case "airy": return 24
        default: return 10
        }
    }

    /// Estimated/base row height delta (pt) for FeedDetailObjCViewController.m across the 5 story title densities.
    @objc static var titleRowSpacingDelta: CGFloat {
        switch value(titleSpacingKey) {
        case "tight": return -14
        case "compact": return -8
        case "roomy": return 8
        case "airy": return 16
        default: return 0
        }
    }

    static var titleWeight: CGFloat {
        switch value("st_title") {
        case "regular": return UIFont.Weight.regular.rawValue
        case "medium": return UIFont.Weight.medium.rawValue
        default: return UIFont.Weight.bold.rawValue
        }
    }

    static var titleScale: CGFloat {
        switch value("st_size") {
        case "xs": return 0.85
        case "s": return 0.9
        case "l": return 1.0
        case "xl": return 1.14
        default: return 0.95
        }
    }

    // MARK: - Size, color and weight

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

    @objc(fontNameForKey:)
    static func fontName(_ key: String) -> String {
        fontName(weight: value(key))
    }

    private static func fontName(weight: String) -> String {
        switch weight {
        case "medium": return "WhitneySSm-Medium"
        case "semibold", "bold": return "WhitneySSm-Bold"
        default: return "WhitneySSm-Book"
        }
    }

    private static let tones = ["lighter", "light", "gray", "dark", "black"]

    @objc(feedColorForKey:base:strongest:)
    static func feedColor(_ key: String, base: UIColor, strongest: UIColor) -> UIColor {
        guard let chosen = tones.firstIndex(of: value(key)),
              let standard = tones.firstIndex(of: defaultValues[key] ?? ""), chosen != standard else { return base }
        if chosen < standard {
            return base.withAlphaComponent(base.cgColor.alpha * (1 - 0.18 * CGFloat(standard - chosen)))
        }
        return mix(base, strongest, amount: CGFloat(chosen - standard) / CGFloat(tones.count - 1 - standard))
    }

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

    static func storyInk(_ color: UIColor, tone: String, opacity: Double, background: UIColor) -> UIColor {
        let ground = luminance(background) + 0.05
        let black = ground / 0.05, white = 1.05 / ground
        let strongest = min(18, max(black, white))
        let weakest = min(5.4, max(4.55, strongest * 0.62))
        let level = CGFloat(tones.firstIndex(of: tone) ?? (tones.count - 1)) / CGFloat(tones.count - 1)
        let unreadStrength = 0.20 + 0.80 * level
        let unreadContrast = weakest + (strongest - weakest) * unreadStrength
        let target = white > black ? ground * unreadContrast : ground / unreadContrast
        let lighten = target > luminance(color) + 0.05
        let unreadInk = mix(color, toward: lighten ? .white : .black) { mixed in
            let adjusted = luminance(mixed) + 0.05
            return lighten ? adjusted >= target : adjusted <= target
        }
        guard opacity < 0.999 else { return unreadInk }
        // Read story text blends smoothly toward the row surface across Full / Muted / Faded / Dim / Ghost
        // so read headlines and metadata dim alongside photos while keeping all five tones ordered.
        let keep = max(0.18, min(1.0, CGFloat(opacity)))
        return mix(background, unreadInk, amount: keep)
    }

    @objc(overlayColorForTone:)
    static func overlayColor(_ tone: String) -> UIColor {
        overlayColor(tone, read: false)
    }

    @objc(overlayColorForTone:read:)
    static func overlayColor(_ tone: String, read: Bool) -> UIColor {
        let baseAlpha: CGFloat
        switch tone {
        case "lighter": baseAlpha = 0.62
        case "light": baseAlpha = 0.76
        case "gray": baseAlpha = 0.86
        case "dark": baseAlpha = 0.94
        default: baseAlpha = 1.0
        }
        guard read else { return .white.withAlphaComponent(baseAlpha) }
        let readOpacity = CGFloat(StoryCardPalette.current.readOpacity(style: value("st_read"), isRead: true))
        return .white.withAlphaComponent(baseAlpha * (0.40 + 0.60 * readOpacity))
    }

    @objc static var bylineColorIsStrong: Bool {
        ["dark", "black"].contains(value("st_mcolor"))
    }

    @objc(bylineFontStrong:)
    static func bylineFont(strong: Bool) -> UIFont {
        let size = (11 * textScale("st_msize") * 2).rounded() / 2
        var weight = value("st_mweight")
        if strong {
            weight = weight == "regular" ? "medium" : "bold"
        }
        if StoryRowLayout.usesMonoByline {
            let weights: [String: UIFont.Weight] = ["medium": .medium, "semibold": .bold, "bold": .bold]
            return UIFont.monospacedSystemFont(ofSize: size - 0.5, weight: weights[weight] ?? .regular)
        }
        return cachedFont(named: fontName(weight: weight), size: size, fallbackWeight: .regular)
    }

    @objc static var countFont: UIFont {
        let weight: UIFont.Weight
        switch value("fl_cweight") {
        case "regular": weight = .regular
        case "medium": weight = .medium
        default: weight = .bold
        }
        let size = (12 * textScale("fl_csize") * 2).rounded() / 2
        if FeedListLayout.usesSerif {
            let base = UIFont.systemFont(ofSize: size, weight: weight)
            if let serif = base.fontDescriptor.withDesign(.serif) {
                return UIFont(descriptor: serif, size: size)
            }
        }
        return UIFont.systemFont(ofSize: size, weight: weight)
    }

    @objc static var countOpacity: CGFloat {
        switch value("fl_ccolor") {
        case "lighter": return 0.5
        case "light": return 0.64
        case "gray": return 0.76
        case "dark": return 0.88
        default: return 1
        }
    }

    @objc static var storyRowRuleColor: UIColor {
        guard let theme = ThemeManager.shared else { return .separator }
        return theme.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFBF1E2, mediumRGB: 0x464646, darkRGB: 0x1C1C1C)
    }

    static var barWidth: CGFloat {
        switch value("st_bar") {
        case "none": return 0
        case "hair": return 1.5
        case "bar": return 5
        case "two-tone": return 8
        default: return 3
        }
    }

    static var barIsInset: Bool { value("st_bar") == "inset" }

    @objc static var readOpacity: CGFloat {
        switch value("st_read") {
        case "weight": return 0.88
        case "soft": return 0.70
        case "fade": return 0.52
        case "dim": return 0.35
        case "ghost": return 0.18
        default: return 0.35
        }
    }

    // MARK: - Story rows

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

    private static func rowFont(_ weight: String, size: CGFloat, italic: Bool = false, layoutActive: Bool = true) -> UIFont {
        let systemWeight: UIFont.Weight
        switch weight {
        case "medium": systemWeight = .medium
        case "semibold", "bold": systemWeight = .bold
        default: systemWeight = .regular
        }
        if (layoutActive && StoryRowLayout.usesSerif) || italic {
            let base = UIFont.systemFont(ofSize: size, weight: systemWeight)
            var desc = base.fontDescriptor.withDesign(.serif) ?? base.fontDescriptor
            if italic, let italicDesc = desc.withSymbolicTraits(desc.symbolicTraits.union(.traitItalic)) {
                desc = italicDesc
            }
            return UIFont(descriptor: desc, size: size)
        }
        return cachedFont(named: fontName(weight: weight), size: size, fallbackWeight: systemWeight)
    }

    @objc(titleFontWithSize:read:)
    static func titleFont(size: CGFloat, read: Bool) -> UIFont {
        titleFont(size: size, read: read, layoutActive: true)
    }

    @objc(titleFontWithSize:read:layoutActive:)
    static func titleFont(size: CGFloat, read: Bool, layoutActive: Bool) -> UIFont {
        let weight = read && readChangesTitleFont ? "regular" : value("st_title")
        let scaled = (size * titleScale * 2).rounded() / 2
        return rowFont(weight, size: scaled, layoutActive: layoutActive)
    }

    @objc static var readChangesTitleFont: Bool {
        StoryRowLayout.readDropsTitleWeight
    }

    @objc(previewFontWithSize:)
    static func previewFont(size: CGFloat) -> UIFont {
        previewFont(size: size, layoutActive: true)
    }

    @objc(previewFontWithSize:layoutActive:)
    static func previewFont(size: CGFloat, layoutActive: Bool) -> UIFont {
        let scale = textScale("st_psize")
        let scaled = scale == 1 ? size : (size * scale * 2).rounded() / 2
        return rowFont(value("st_pweight"), size: scaled,
                       italic: layoutActive && StoryRowLayout.usesItalicPullquotePreview,
                       layoutActive: layoutActive)
    }

    private static func bylineHasAuthorOrTime(layoutActive: Bool = true) -> Bool {
        isOn("st_author") || (isOn("st_time") && (!layoutActive || !StoryRowLayout.timeLeavesByline))
    }

    static func storyMetaVisible(river: Bool, layoutActive: Bool = true) -> Bool {
        let frontPageHasWordmark = layoutActive && StoryRowLayout.siteLeavesByline && river && isOn("st_site")
        let siteName = river && isOn("st_site") && !frontPageHasWordmark
        let siteIcon = isOn("st_siteicon") && !frontPageHasWordmark && (!layoutActive || !StoryRowLayout.hidesBylineFavicon)
        return siteName || siteIcon || bylineHasAuthorOrTime(layoutActive: layoutActive)
    }

    @objc(storyMetaPlaceWithRiver:layoutActive:)
    static func storyMetaPlace(river: Bool, layoutActive: Bool = true) -> String {
        guard storyMetaVisible(river: river, layoutActive: layoutActive) else { return "" }
        if layoutActive, let place = StoryRowLayout.forcedMetaPlace { return place }
        return value("st_place")
    }

    @objc(storyRowTopPaddingWithRiver:comfortMargin:)
    static func storyRowTopPadding(river: Bool, comfortMargin: CGFloat) -> CGFloat {
        (storyMetaPlace(river: river) == "above" ? 20 : -10) + comfortMargin
    }

    @objc(storyRowBottomReserveForPlace:)
    static func storyRowBottomReserve(place: String) -> CGFloat {
        place == "below" ? 18 : 4
    }

    @objc(storyRowBetweenReserveForPlace:)
    static func storyRowBetweenReserve(place: String) -> CGFloat {
        place == "between" ? 18 : 0
    }

    @objc(storyRowHeightAdjustmentWithRiver:layoutActive:)
    static func storyRowHeightAdjustment(river: Bool, layoutActive: Bool = true) -> CGFloat {
        switch storyMetaPlace(river: river, layoutActive: layoutActive) {
        case "above": return 16
        case "between": return 4
        case "below": return 0
        default: return -14
        }
    }

    @objc static var readBlend: CGFloat {
        switch value("st_read") {
        case "weight": return 0.28
        case "soft": return 0.64
        case "fade": return 1.0
        case "dim": return 1.36
        case "ghost": return 1.72
        default: return 1.36
        }
    }

    private static var readStepPosition: CGFloat {
        switch value("st_read") {
        case "weight": return 0.0
        case "soft": return 0.25
        case "fade": return 0.50
        case "dim": return 0.75
        case "ghost": return 1.0
        default: return 0.75
        }
    }

    @objc(readAlphaFromFaded:)
    static func readAlpha(faded: CGFloat) -> CGFloat {
        let t = readStepPosition
        let maxAlpha = 1 - (1 - faded) * 0.22
        let minAlpha = max(0.05, faded * 0.32)
        return maxAlpha + (minAlpha - maxAlpha) * t
    }

    static func luminance(_ color: UIColor) -> CGFloat {
        func linear(_ channel: CGFloat) -> CGFloat {
            channel <= 0.04045 ? channel / 12.92 : pow((channel + 0.055) / 1.055, 2.4)
        }
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0
        color.getRed(&red, green: &green, blue: &blue, alpha: nil)
        return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
    }

    static func mix(_ color: UIColor, toward end: UIColor, until meetsTarget: (UIColor) -> Bool) -> UIColor {
        var low: CGFloat = 0, high: CGFloat = 1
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

    static func overlayBackground(_ color: UIColor) -> UIColor {
        let limit: CGFloat = 0.045
        guard luminance(color) > limit else { return color }
        return mix(color, toward: .black) { luminance($0) < limit }
    }

    @objc(mixColor:withColor:amount:)
    static func mix(_ first: UIColor, _ second: UIColor, amount: CGFloat) -> UIColor {
        if amount <= 0 { return first }
        if amount > 1 { return second.withAlphaComponent(second.cgColor.alpha * max(0.1, 2 - amount)) }
        if amount >= 1 { return second }
        var r1: CGFloat = 0, g1: CGFloat = 0, b1: CGFloat = 0, a1: CGFloat = 0
        var r2: CGFloat = 0, g2: CGFloat = 0, b2: CGFloat = 0, a2: CGFloat = 0
        first.getRed(&r1, green: &g1, blue: &b1, alpha: &a1)
        second.getRed(&r2, green: &g2, blue: &b2, alpha: &a2)
        return UIColor(red: r1 + (r2 - r1) * amount, green: g1 + (g2 - g1) * amount,
                       blue: b1 + (b2 - b1) * amount, alpha: a1 + (a2 - a1) * amount)
    }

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

    @objc(storyImageHorizontalMarginForStyle:drawsOwnColorBar:)
    static func storyImageHorizontalMargin(style: String, drawsOwnColorBar: Bool) -> CGFloat {
        guard !style.isEmpty, style != "none" else { return 0 }
        if storyImageIsInset(style: style) { return 14 }
        guard ["small_left", "large_left"].contains(style) else { return 0 }
        if drawsOwnColorBar { return 0 }
        switch value("st_bar") {
        case "none": return 0
        case "two-tone": return 8
        case "bar", "hair": return 6
        default: return 10
        }
    }

    @objc static var storyDotShift: CGFloat { isOn("st_dot") ? 0 : 14 }

    @objc static var storyLayoutSignature: String {
        ["st_row", "st_variant", "st_title", "st_size", "st_place", "st_siteicon", "st_site", "st_author", "st_time", "st_dot",
         "st_psize", "st_pweight", "st_image", "st_bar", "st_read",
         titleFontSizeKey, titleSpacingKey].map { value($0) }.joined(separator: ",")
    }

    static var countsStyle: String { value("fl_counts") }

    // MARK: - 79 Distinct Styles + Per-Style Variants (Parity with Web appearance_popover.js)

    static func presets(for area: ReaderAppearanceArea) -> [ReaderAppearancePreset] {
        switch area {
        case .feeds:
            return feedStyles
        case .titles:
            return titleStyles
        case .magazine:
            return magazineStyles
        case .grid:
            return gridStyles
        case .detail:
            return detailStyles
        }
    }

    // ---- 1. Feeds (15 Styles) ----
    private static var feedStyles: [ReaderAppearancePreset] {
        [
            ReaderAppearancePreset(
                name: "standard", title: NBLocalization.text("Standard"),
                values: ["fl_list": "standard"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Square counts"), values: ["fl_counts": "square"]),
                    ReaderStyleVariant(id: "round", title: NBLocalization.text("Round pills"), values: ["fl_counts": "round"]),
                    ReaderStyleVariant(id: "plain", title: NBLocalization.text("Plain digits"), values: ["fl_counts": "plain", "fl_fweight": "regular"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "mail", title: NBLocalization.text("Mail"),
                values: ["fl_list": "mail", "fl_counts": "plain", "fl_sweight": "bold", "fl_folders": "caps", "fl_fsize": "s"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Blue unread dot")),
                    ReaderStyleVariant(id: "unread-only", title: NBLocalization.text("Subtle read fade")),
                ]
            ),
            ReaderAppearancePreset(
                name: "dots", title: NBLocalization.text("Dots"),
                values: ["fl_list": "dots", "fl_counts": "square"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Solid dots")),
                    ReaderStyleVariant(id: "ring", title: NBLocalization.text("Open rings")),
                ]
            ),
            ReaderAppearancePreset(
                name: "ledger", title: NBLocalization.text("Ledger"),
                values: ["fl_list": "ledger", "fl_sweight": "medium", "fl_favicons": "off", "fl_folders": "caps", "fl_fsize": "s", "fl_counts": "plain"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Type only"), values: ["fl_favicons": "off"]),
                    ReaderStyleVariant(id: "with-icons", title: NBLocalization.text("With icons"), values: ["fl_favicons": "on"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "terminal", title: NBLocalization.text("Terminal"),
                values: ["fl_list": "terminal", "fl_sweight": "regular", "fl_favicons": "off", "fl_foldericons": "off", "fl_fcolor": "black", "fl_fweight": "bold", "fl_counts": "plain", "fl_cweight": "regular"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Bracket counts")),
                    ReaderStyleVariant(id: "plain", title: NBLocalization.text("Plain counts")),
                ]
            ),
            ReaderAppearancePreset(
                name: "index", title: NBLocalization.text("Index"),
                values: ["fl_list": "index", "fl_sweight": "regular", "fl_favicons": "off", "fl_fcolor": "black", "fl_fweight": "bold", "fl_counts": "plain", "fl_cweight": "regular"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dotted leaders"), values: ["fl_favicons": "off"]),
                    ReaderStyleVariant(id: "with-icons", title: NBLocalization.text("With icons"), values: ["fl_favicons": "on"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "sidebar", title: NBLocalization.text("Sidebar"),
                values: ["fl_list": "sidebar", "fl_scolor": "black", "fl_sweight": "medium", "fl_fsize": "s", "fl_fcolor": "light", "fl_fweight": "bold", "fl_counts": "plain", "fl_cweight": "medium"],
                group: "structure",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Solid accent")),
                    ReaderStyleVariant(id: "tinted-pill", title: NBLocalization.text("Soft tint")),
                ]
            ),
            ReaderAppearancePreset(
                name: "cards", title: NBLocalization.text("Cards"),
                values: ["fl_list": "cards", "fl_sweight": "medium", "fl_fcolor": "black", "fl_counts": "round"],
                group: "structure",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Elevated")),
                    ReaderStyleVariant(id: "outlined", title: NBLocalization.text("Outlined")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tree", title: NBLocalization.text("Tree"),
                values: ["fl_list": "tree", "fl_sweight": "medium", "fl_counts": "plain"],
                group: "structure",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Solid lines")),
                    ReaderStyleVariant(id: "dotted", title: NBLocalization.text("Dotted guides")),
                ]
            ),
            ReaderAppearancePreset(
                name: "large", title: NBLocalization.text("Large"),
                values: ["fl_list": "large", "fl_ssize": "l", "fl_scolor": "black", "fl_sweight": "bold", "fl_folders": "caps", "fl_fsize": "s", "fl_fcolor": "light", "fl_counts": "hidden"],
                group: "structure",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Soft tiles")),
                    ReaderStyleVariant(id: "solid-icons", title: NBLocalization.text("Bold tiles")),
                ]
            ),
            ReaderAppearancePreset(
                name: "shelf", title: NBLocalization.text("Shelf"),
                values: ["fl_list": "shelf", "fl_sweight": "medium", "fl_folders": "caps", "fl_fsize": "s", "fl_counts": "round"],
                group: "structure",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Tile cards")),
                    ReaderStyleVariant(id: "compact-3", title: NBLocalization.text("Compact tiles")),
                ]
            ),
            ReaderAppearancePreset(
                name: "colordots", title: NBLocalization.text("Color dots"),
                values: ["fl_list": "colordots", "fl_sweight": "medium", "fl_counts": "plain"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Filled dots")),
                    ReaderStyleVariant(id: "rings", title: NBLocalization.text("Color rings")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tintcounts", title: NBLocalization.text("Tinted counts"),
                values: ["fl_list": "tintcounts", "fl_sweight": "medium", "fl_counts": "round"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Site badges")),
                    ReaderStyleVariant(id: "tinted-text", title: NBLocalization.text("Tinted wash")),
                ]
            ),
            ReaderAppearancePreset(
                name: "spine", title: NBLocalization.text("Spine"),
                values: ["fl_list": "spine", "fl_counts": "plain"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Full bar")),
                    ReaderStyleVariant(id: "inset", title: NBLocalization.text("Inset pill")),
                ]
            ),
            ReaderAppearancePreset(
                name: "meter", title: NBLocalization.text("Meter"),
                values: ["fl_list": "meter", "fl_sweight": "medium", "fl_folders": "caps", "fl_fsize": "s", "fl_counts": "plain"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Volume bar")),
                    ReaderStyleVariant(id: "underline", title: NBLocalization.text("Bottom meter")),
                ]
            ),
        ]
    }

    // ---- 2. Story Titles Split / List (16 Styles) ----
    private static var titleStyles: [ReaderAppearancePreset] {
        [
            ReaderAppearancePreset(
                name: "standard", title: NBLocalization.text("Standard"),
                values: ["st_row": "standard", "st_bar": "inset", previewTextKey: "medium", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Inset bar"), values: ["st_bar": "inset"]),
                    ReaderStyleVariant(id: "full-bar", title: NBLocalization.text("Full bar"), values: ["st_bar": "bar"]),
                    ReaderStyleVariant(id: "two-tone", title: NBLocalization.text("Two-tone"), values: ["st_bar": "two-tone"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "wire", title: NBLocalization.text("Wire"),
                values: ["st_row": "wire", "st_title": "bold", "st_bar": "none", "st_site": "off", "st_author": "off", "st_read": "weight",
                         previewTextKey: "short", previewImageKey: "none", titleSpacingKey: "comfortable"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Inline snippet"), values: [previewTextKey: "short"]),
                    ReaderStyleVariant(id: "titles-only", title: NBLocalization.text("Titles only"), values: [previewTextKey: "title"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "inbox", title: NBLocalization.text("Inbox"),
                values: ["st_row": "inbox", "st_title": "medium", "st_place": "above", "st_meta": "time", "st_bar": "none",
                         "st_author": "off", "st_image": "square", previewTextKey: "short", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Mail row"), values: [previewImageKey: "small_right"]),
                    ReaderStyleVariant(id: "no-thumb", title: NBLocalization.text("Text only"), values: [previewImageKey: "none"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "timeline", title: NBLocalization.text("Timeline"),
                values: ["st_row": "timeline", "st_title": "regular", "st_bar": "none", "st_site": "off", "st_dot": "off",
                         previewTextKey: "medium", previewImageKey: "large_right", titleSpacingKey: "comfortable"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Wide photo")),
                    ReaderStyleVariant(id: "compact-media", title: NBLocalization.text("Compact media")),
                ]
            ),
            ReaderAppearancePreset(
                name: "terminal", title: NBLocalization.text("Terminal"),
                values: ["st_row": "terminal", "st_title": "medium", "st_place": "above", "st_meta": "quiet", "st_msize": "s",
                         "st_bar": "none", "st_dot": "off", "st_image": "square", previewTextKey: "title", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dashed log")),
                    ReaderStyleVariant(id: "clean-mono", title: NBLocalization.text("Clean mono")),
                ]
            ),
            ReaderAppearancePreset(
                name: "gazette", title: NBLocalization.text("Gazette"),
                values: ["st_row": "gazette", "st_title": "bold", "st_size": "l", "st_psize": "m", "st_place": "above",
                         "st_meta": "caps", "st_msize": "s", "st_mcolor": "black", "st_bar": "none", "st_dot": "off",
                         previewTextKey: "medium", previewImageKey: "large_right", titleSpacingKey: "comfortable"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Broadsheet"), values: ["st_size": "l", "st_place": "above"]),
                    ReaderStyleVariant(id: "front-page", title: NBLocalization.text("Front Page photo"), values: ["st_size": "xl", "st_place": "below"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "section", title: NBLocalization.text("Section"),
                values: ["st_row": "section", "st_title": "bold", "st_bar": "none", "st_dot": "off", "st_author": "off",
                         "st_image": "square", previewTextKey: "medium", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Square kicker")),
                    ReaderStyleVariant(id: "pill-kicker", title: NBLocalization.text("Pill kicker")),
                ]
            ),
            ReaderAppearancePreset(
                name: "dateline", title: NBLocalization.text("Dateline"),
                values: ["st_row": "dateline", "st_bar": "none", "st_dot": "off", "st_image": "square",
                         previewTextKey: "medium", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Solid rail")),
                    ReaderStyleVariant(id: "minimal-rail", title: NBLocalization.text("Dashed rail")),
                ]
            ),
            ReaderAppearancePreset(
                name: "index", title: NBLocalization.text("Index"),
                values: ["st_row": "index", "st_title": "bold", "st_place": "between", "st_bar": "none", "st_dot": "off",
                         "st_author": "off", "st_image": "square", previewTextKey: "title", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Serif numerals")),
                    ReaderStyleVariant(id: "mono-bold", title: NBLocalization.text("Mono bold")),
                ]
            ),
            ReaderAppearancePreset(
                name: "pullquote", title: NBLocalization.text("Pullquote"),
                values: ["st_row": "pullquote", "st_title": "bold", "st_bar": "none", "st_dot": "off",
                         previewTextKey: "medium", previewImageKey: "none", titleSpacingKey: "comfortable"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Tinted quote")),
                    ReaderStyleVariant(id: "clean-quote", title: NBLocalization.text("Clean rail")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tinted", title: NBLocalization.text("Tinted"),
                values: ["st_row": "tinted", "st_place": "above", "st_bar": "none", "st_dot": "off", "st_author": "off",
                         "st_image": "square", previewTextKey: "medium", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Soft wash")),
                    ReaderStyleVariant(id: "framed-tint", title: NBLocalization.text("Framed tint")),
                ]
            ),
            ReaderAppearancePreset(
                name: "chip", title: NBLocalization.text("Chip"),
                values: ["st_row": "chip", "st_place": "above", "st_meta": "time", "st_bar": "none", "st_author": "off",
                         "st_image": "square", previewTextKey: "medium", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Solid pill")),
                    ReaderStyleVariant(id: "outline-chip", title: NBLocalization.text("Tinted outline")),
                ]
            ),
            ReaderAppearancePreset(
                name: "block", title: NBLocalization.text("Block"),
                values: ["st_row": "block", "st_site": "off", "st_dot": "off", "st_image": "square",
                         previewTextKey: "short", previewImageKey: "small_right", titleSpacingKey: "comfortable"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Edge emblem")),
                    ReaderStyleVariant(id: "slim-stripe", title: NBLocalization.text("Slim stripe")),
                ]
            ),
            ReaderAppearancePreset(
                name: "cover", title: NBLocalization.text("Cover"),
                values: ["st_row": "cover", "st_title": "bold", "st_bar": "none", "st_dot": "off", "st_author": "off",
                         previewTextKey: "title", previewImageKey: "large_right", titleSpacingKey: "comfortable"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dark scrim")),
                    ReaderStyleVariant(id: "duotone", title: NBLocalization.text("Site duotone")),
                ]
            ),
            ReaderAppearancePreset(
                name: "card", title: NBLocalization.text("Card"),
                values: ["st_row": "card", "st_bar": "none", "st_dot": "off", "st_author": "off", "st_image": "square",
                         previewTextKey: "medium", previewImageKey: "large_right", titleSpacingKey: "comfortable"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Side thumb")),
                    ReaderStyleVariant(id: "banner", title: NBLocalization.text("Top banner")),
                ]
            ),
            ReaderAppearancePreset(
                name: "duplex", title: NBLocalization.text("Duplex"),
                values: ["st_row": "duplex", "st_title": "bold", "st_place": "above", "st_bar": "none", "st_dot": "off",
                         "st_author": "off", previewTextKey: "medium", previewImageKey: "large_left", titleSpacingKey: "comfortable"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo left")),
                    ReaderStyleVariant(id: "img-right", title: NBLocalization.text("Photo right")),
                ]
            ),
        ]
    }

    // ---- 3. Magazine (16 Styles) ----
    private static var magazineStyles: [ReaderAppearancePreset] {
        [
            ReaderAppearancePreset(
                name: "standard", title: NBLocalization.text("Standard"),
                values: ["sm_layout": "standard", "sm_image": "right"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo right"), values: ["sm_image": "right"]),
                    ReaderStyleVariant(id: "photo-left", title: NBLocalization.text("Photo left"), values: ["sm_image": "left"]),
                    ReaderStyleVariant(id: "top-hero", title: NBLocalization.text("Top photo"), values: ["sm_image": "top", "sm_bar": "none", "sm_size": "l"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "lead", title: NBLocalization.text("Lead + Stream"),
                values: ["sm_layout": "lead", "sm_image": "left"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Elevated hero")),
                    ReaderStyleVariant(id: "full-hero", title: NBLocalization.text("Cinema hero")),
                ]
            ),
            ReaderAppearancePreset(
                name: "alternating", title: NBLocalization.text("Alternating"),
                values: ["sm_layout": "alternating", "sm_image": "alt", "sm_bar": "rule"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("50 / 50 zigzag")),
                    ReaderStyleVariant(id: "asym", title: NBLocalization.text("60 / 40 feature")),
                ]
            ),
            ReaderAppearancePreset(
                name: "quiet", title: NBLocalization.text("Quiet Essay"),
                values: ["sm_layout": "quiet", "sm_bar": "none", "sm_title": "medium", "sm_pcolor": "light",
                         "sm_mcolor": "lighter", "sm_dot": "off", "sm_tag": "off", "sm_read": "weight"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Side thumb"), values: ["sm_image": "right"]),
                    ReaderStyleVariant(id: "text-only", title: NBLocalization.text("Text only"), values: ["sm_image": "none"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "digest", title: NBLocalization.text("Digest Stack"),
                values: ["sm_layout": "digest", "sm_bar": "none"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Elevated cards")),
                    ReaderStyleVariant(id: "flat", title: NBLocalization.text("Flat outlined")),
                ]
            ),
            ReaderAppearancePreset(
                name: "broadsheet", title: NBLocalization.text("Broadsheet"),
                values: ["sm_layout": "broadsheet", "sm_image": "top", "sm_bar": "none", "sm_size": "l"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Front page"), values: ["sm_image": "top", "sm_bar": "none"]),
                    ReaderStyleVariant(id: "sunday", title: NBLocalization.text("Sunday cadence"), values: ["sm_image": "alt", "sm_bar": "rule", "sm_tag": "off"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "review", title: NBLocalization.text("Literary Review"),
                values: ["sm_layout": "review", "sm_image": "top", "sm_bar": "none", "sm_title": "regular", "sm_size": "l", "sm_dot": "off"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Italic display")),
                    ReaderStyleVariant(id: "upright", title: NBLocalization.text("Upright serif")),
                ]
            ),
            ReaderAppearancePreset(
                name: "index", title: NBLocalization.text("Editorial Index"),
                values: ["sm_layout": "index", "sm_bar": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Neutral numbers")),
                    ReaderStyleVariant(id: "tinted-idx", title: NBLocalization.text("Site numbers")),
                ]
            ),
            ReaderAppearancePreset(
                name: "swiss", title: NBLocalization.text("Swiss Issue"),
                values: ["sm_layout": "swiss", "sm_image": "top", "sm_bar": "none", "sm_title": "bold", "sm_size": "l"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Ink tags")),
                    ReaderStyleVariant(id: "accent-tag", title: NBLocalization.text("Site badges")),
                ]
            ),
            ReaderAppearancePreset(
                name: "masthead", title: NBLocalization.text("Masthead"),
                values: ["sm_layout": "masthead", "sm_bar": "none", "sm_size": "l"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Soft tint")),
                    ReaderStyleVariant(id: "solid-band", title: NBLocalization.text("Solid band")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tinted", title: NBLocalization.text("Tinted Spread"),
                values: ["sm_layout": "tinted", "sm_bar": "none", "sm_tag": "off"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Hero + pairs")),
                    ReaderStyleVariant(id: "even-2", title: NBLocalization.text("Even 2-up")),
                ]
            ),
            ReaderAppearancePreset(
                name: "pullcard", title: NBLocalization.text("Color Pull-Card"),
                values: ["sm_layout": "pullcard", "sm_bar": "spine", "sm_tag": "off"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo right")),
                    ReaderStyleVariant(id: "left-photo", title: NBLocalization.text("Photo left")),
                ]
            ),
            ReaderAppearancePreset(
                name: "cover", title: NBLocalization.text("Cover Story"),
                values: ["sm_layout": "cover", "sm_image": "top", "sm_bar": "none", "sm_size": "l", "sm_preview": "medium"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Lead + pairs")),
                    ReaderStyleVariant(id: "even-cinema", title: NBLocalization.text("Cinema stack")),
                ]
            ),
            ReaderAppearancePreset(
                name: "mosaic", title: NBLocalization.text("Flipboard Mosaic"),
                values: ["sm_layout": "mosaic", "sm_image": "top", "sm_bar": "none", "sm_preview": "medium"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("1-2-3 mosaic")),
                    ReaderStyleVariant(id: "stack-hero", title: NBLocalization.text("Stacked hero")),
                ]
            ),
            ReaderAppearancePreset(
                name: "overlap", title: NBLocalization.text("Overlapping Card"),
                values: ["sm_layout": "overlap", "sm_image": "top", "sm_bar": "none", "sm_size": "l"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Seam pill")),
                    ReaderStyleVariant(id: "no-pill", title: NBLocalization.text("Clean seam")),
                ]
            ),
            ReaderAppearancePreset(
                name: "lookbook", title: NBLocalization.text("Lookbook"),
                values: ["sm_layout": "lookbook", "sm_image": "right", "sm_bar": "none", "sm_title": "regular", "sm_size": "l", "sm_dot": "off"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Light spread")),
                    ReaderStyleVariant(id: "dark-mat", title: NBLocalization.text("Dark gallery")),
                ]
            ),
        ]
    }

    // ---- 4. Grid (15 Styles) ----
    private static var gridStyles: [ReaderAppearancePreset] {
        [
            ReaderAppearancePreset(
                name: "standard", title: NBLocalization.text("Standard"),
                values: ["sg_card": "standard", "sg_bar": "inset"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Inset bar"), values: ["sg_bar": "inset"]),
                    ReaderStyleVariant(id: "top-rail", title: NBLocalization.text("Top color rail"), values: ["sg_bar": "rail", "sg_aspect": "16x9", "sg_title": "bold", "sg_tag": "on"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "sidecar", title: NBLocalization.text("Sidecar"),
                values: ["sg_card": "sidecar", "sg_bar": "none", "sg_aspect": "square", "sg_preview": "small"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo left")),
                    ReaderStyleVariant(id: "2-col", title: NBLocalization.text("Wide 2-col")),
                ]
            ),
            ReaderAppearancePreset(
                name: "framed", title: NBLocalization.text("Framed"),
                values: ["sg_card": "framed", "sg_bar": "none", "sg_pcolor": "light"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Classic frame")),
                    ReaderStyleVariant(id: "gallery-mat", title: NBLocalization.text("Gallery mat"), values: ["sg_aspect": "4x3", "sg_preview": "title", "sg_author": "off"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "borderless", title: NBLocalization.text("Borderless"),
                values: ["sg_card": "borderless", "sg_bar": "none", "sg_site": "off", "sg_author": "off", "sg_pcolor": "light"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Rounded photo")),
                    ReaderStyleVariant(id: "square", title: NBLocalization.text("Sharp corners")),
                ]
            ),
            ReaderAppearancePreset(
                name: "bento", title: NBLocalization.text("Bento Tile"),
                values: ["sg_card": "bento", "sg_bar": "none", "sg_aspect": "square", "sg_preview": "large"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Corner thumb")),
                    ReaderStyleVariant(id: "left-thumb", title: NBLocalization.text("Left thumb")),
                ]
            ),
            ReaderAppearancePreset(
                name: "gazette", title: NBLocalization.text("Gazette"),
                values: ["sg_card": "gazette", "sg_bar": "none", "sg_title": "bold", "sg_size": "l", "sg_tag": "on"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Open column")),
                    ReaderStyleVariant(id: "boxed", title: NBLocalization.text("Ruled card")),
                ]
            ),
            ReaderAppearancePreset(
                name: "folio", title: NBLocalization.text("Folio"),
                values: ["sg_card": "folio", "sg_bar": "none", "sg_title": "bold", "sg_aspect": "4x3", "sg_author": "off", "sg_tag": "on"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Neutral index")),
                    ReaderStyleVariant(id: "tinted-num", title: NBLocalization.text("Site numbers")),
                ]
            ),
            ReaderAppearancePreset(
                name: "ledger", title: NBLocalization.text("Ledger"),
                values: ["sg_card": "ledger", "sg_bar": "none", "sg_aspect": "16x9", "sg_author": "off"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Paper band")),
                    ReaderStyleVariant(id: "tinted-band", title: NBLocalization.text("Tinted band")),
                ]
            ),
            ReaderAppearancePreset(
                name: "terminal", title: NBLocalization.text("Terminal"),
                values: ["sg_card": "terminal", "sg_bar": "none", "sg_aspect": "16x9", "sg_size": "s", "sg_pcolor": "light", "sg_tag": "on"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dashed box")),
                    ReaderStyleVariant(id: "solid", title: NBLocalization.text("Solid mono")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tinted", title: NBLocalization.text("Tinted"),
                values: ["sg_card": "tinted", "sg_bar": "none", "sg_tag": "on"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Soft wash")),
                    ReaderStyleVariant(id: "accent-border", title: NBLocalization.text("Crisp edge")),
                ]
            ),
            ReaderAppearancePreset(
                name: "poster", title: NBLocalization.text("Poster Block"),
                values: ["sg_card": "poster", "sg_bar": "none", "sg_title": "bold", "sg_aspect": "16x9", "sg_author": "off"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo + footer")),
                    ReaderStyleVariant(id: "full-poster", title: NBLocalization.text("Full color")),
                ]
            ),
            ReaderAppearancePreset(
                name: "colorhead", title: NBLocalization.text("Color Header"),
                values: ["sg_card": "colorhead", "sg_bar": "none", "sg_title": "bold", "sg_aspect": "16x10", "sg_preview": "small"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Soft tint")),
                    ReaderStyleVariant(id: "solid-top", title: NBLocalization.text("Saturated")),
                ]
            ),
            ReaderAppearancePreset(
                name: "cover", title: NBLocalization.text("Cover"),
                values: ["sg_card": "cover", "sg_bar": "none", "sg_site": "off", "sg_title": "bold", "sg_size": "l", "sg_preview": "title"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dark scrim")),
                    ReaderStyleVariant(id: "duotone", title: NBLocalization.text("Site duotone")),
                ]
            ),
            ReaderAppearancePreset(
                name: "glass", title: NBLocalization.text("Split Glass"),
                values: ["sg_card": "glass", "sg_bar": "none", "sg_title": "bold", "sg_preview": "small", "sg_author": "off"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Frosted light")),
                    ReaderStyleVariant(id: "dark-glass", title: NBLocalization.text("Smoked glass")),
                ]
            ),
            ReaderAppearancePreset(
                name: "polaroid", title: NBLocalization.text("Polaroid"),
                values: ["sg_card": "polaroid", "sg_bar": "none", "sg_aspect": "4x3", "sg_preview": "title", "sg_author": "off"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Square print")),
                    ReaderStyleVariant(id: "tilted", title: NBLocalization.text("Subtle tilt")),
                ]
            ),
        ]
    }

    // ---- 5. Story Detail (17 Styles) ----
    private static var detailStyles: [ReaderAppearancePreset] {
        [
            ReaderAppearancePreset(
                name: "standard", title: NBLocalization.text("Standard"),
                values: ["sd_header": "standard", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "newsblur",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Classic strip")),
                    ReaderStyleVariant(id: "band", title: NBLocalization.text("Flat Band + date"), values: ["sd_tsize": "l", "sd_meta": "author"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "reader", title: NBLocalization.text("Reader"),
                values: ["sd_header": "reader", "sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "hash", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Clean hairline")),
                    ReaderStyleVariant(id: "ledger", title: NBLocalization.text("Ledger line"), values: ["sd_tsize": "s", "sd_tweight": "bold", "sd_msize": "s", "sd_tags": "hash", "sd_tagsat": "inline"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "byline", title: NBLocalization.text("Byline"),
                values: ["sd_header": "byline", "sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "outline", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Author avatar")),
                    ReaderStyleVariant(id: "emblem", title: NBLocalization.text("Site emblem"), values: ["sd_tsize": "xl", "sd_meta": "author"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "quiet", title: NBLocalization.text("Quiet"),
                values: ["sd_header": "quiet", "sd_tsize": "xl", "sd_tweight": "regular", "sd_tcolor": "dark", "sd_msize": "s", "sd_mcolor": "lighter", "sd_showtags": "off", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Centered serif")),
                    ReaderStyleVariant(id: "left-aligned", title: NBLocalization.text("Left aligned")),
                ]
            ),
            ReaderAppearancePreset(
                name: "terminal", title: NBLocalization.text("Terminal"),
                values: ["sd_header": "terminal", "sd_tweight": "medium", "sd_msize": "s", "sd_tags": "hash", "sd_spacing": "comfortable", "sd_tint": "dark"],
                group: "plain",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Dashed header")),
                    ReaderStyleVariant(id: "boxed", title: NBLocalization.text("Framed log")),
                ]
            ),
            ReaderAppearancePreset(
                name: "gazette", title: NBLocalization.text("Gazette"),
                values: ["sd_header": "gazette", "sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "caps", "sd_tags": "caps", "sd_gweight": "bold", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Double rule")),
                    ReaderStyleVariant(id: "single-rule", title: NBLocalization.text("Hairline rule")),
                ]
            ),
            ReaderAppearancePreset(
                name: "section", title: NBLocalization.text("Section"),
                values: ["sd_header": "section", "sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "caps", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Tag square")),
                    ReaderStyleVariant(id: "pill", title: NBLocalization.text("Pill kicker")),
                ]
            ),
            ReaderAppearancePreset(
                name: "margin", title: NBLocalization.text("Margin"),
                values: ["sd_header": "margin", "sd_tsize": "l", "sd_tweight": "bold", "sd_msize": "s", "sd_tags": "caps", "sd_gweight": "bold", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Ruled gutter")),
                    ReaderStyleVariant(id: "no-rule", title: NBLocalization.text("Open gutter")),
                ]
            ),
            ReaderAppearancePreset(
                name: "dateline", title: NBLocalization.text("Dateline"),
                values: ["sd_header": "dateline", "sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "hash", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Outlined leaf")),
                    ReaderStyleVariant(id: "filled-leaf", title: NBLocalization.text("Filled leaf")),
                ]
            ),
            ReaderAppearancePreset(
                name: "dossier", title: NBLocalization.text("Dossier"),
                values: ["sd_header": "dossier", "sd_tsize": "xl", "sd_tweight": "bold", "sd_tags": "caps", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "print",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("4-col spec bar")),
                    ReaderStyleVariant(id: "grid-2x2", title: NBLocalization.text("2×2 spec box")),
                ]
            ),
            ReaderAppearancePreset(
                name: "tinted", title: NBLocalization.text("Tinted"),
                values: ["sd_header": "tinted", "sd_tsize": "l", "sd_tags": "outline", "sd_spacing": "comfortable", "sd_tint": "light"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Thin top bar")),
                    ReaderStyleVariant(id: "strong-bar", title: NBLocalization.text("Bold top bar")),
                ]
            ),
            ReaderAppearancePreset(
                name: "poster", title: NBLocalization.text("Poster"),
                values: ["sd_header": "poster", "sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author", "sd_spacing": "comfortable", "sd_tint": "dark"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Site gradient")),
                    ReaderStyleVariant(id: "night", title: NBLocalization.text("Night"), values: ["sd_tags": "outline"]),
                ]
            ),
            ReaderAppearancePreset(
                name: "spine", title: NBLocalization.text("Spine"),
                values: ["sd_header": "spine", "sd_tsize": "l", "sd_tweight": "bold", "sd_tags": "outline", "sd_spacing": "comfortable", "sd_tint": "light"],
                group: "color",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Full edge bar")),
                    ReaderStyleVariant(id: "inset", title: NBLocalization.text("Inset bar")),
                ]
            ),
            ReaderAppearancePreset(
                name: "cover", title: NBLocalization.text("Cover"),
                values: ["sd_header": "cover", "sd_tsize": "l", "sd_tweight": "bold", "sd_meta": "author", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Cinema hero")),
                    ReaderStyleVariant(id: "tall", title: NBLocalization.text("Tall showcase")),
                ]
            ),
            ReaderAppearancePreset(
                name: "card", title: NBLocalization.text("Card"),
                values: ["sd_header": "card", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Square thumb")),
                    ReaderStyleVariant(id: "wide-thumb", title: NBLocalization.text("Wide thumb")),
                ]
            ),
            ReaderAppearancePreset(
                name: "splithero", title: NBLocalization.text("Split Hero"),
                values: ["sd_header": "splithero", "sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "caps", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Photo right")),
                    ReaderStyleVariant(id: "photo-left", title: NBLocalization.text("Photo left")),
                ]
            ),
            ReaderAppearancePreset(
                name: "overlap", title: NBLocalization.text("Overlap"),
                values: ["sd_header": "overlap", "sd_tsize": "xl", "sd_tweight": "bold", "sd_meta": "author", "sd_tags": "outline", "sd_spacing": "comfortable", "sd_tint": "none"],
                group: "picture",
                variants: [
                    ReaderStyleVariant(id: "default", title: NBLocalization.text("Seam pill")),
                    ReaderStyleVariant(id: "no-pill", title: NBLocalization.text("Clean overlap")),
                ]
            ),
        ]
    }

    // Compatibility option lists (used by tests and callers inspecting the available styles).
    static var headerLayouts: [ReaderAppearanceOption] { detailStyles.map { option($0.name, $0.title) } }
    static var rowLayouts: [ReaderAppearanceOption] { titleStyles.map { option($0.name, $0.title) } }
    static var feedLayouts: [ReaderAppearanceOption] { feedStyles.map { option($0.name, $0.title) } }
    static var gridCardLayouts: [ReaderAppearanceOption] { gridStyles.map { option($0.name, $0.title) } }
    static var magazineLayouts: [ReaderAppearanceOption] { magazineStyles.map { option($0.name, $0.title) } }

    // MARK: - Style families, sticky active Style, Variants & Inline Reset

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
        return families.map { family in
            (title: family.1, presets: all.filter { $0.group == family.0 })
        }
    }

    /// Whether the story page draws the site itself (StoryHeaderLayout.swift). Every style except Standard
    /// (both Classic strip and Band variant) draws the site inside the HTML header.
    @objc static var storyHeaderDrawsSite: Bool {
        value("sd_header") != "standard"
    }

    /// Whether the sticky native feed bar over the story uses the flat Band layout (Standard's Band variant).
    @objc static var storyHeaderUsesBandBar: Bool {
        value("sd_header") == "standard" && value("sd_variant") == "band"
    }

    @objc static var storyHeaderShowsDate: Bool { isOn("sd_date") }
    @objc static var storyHeaderFeedBarIsSticky: Bool { isOn("sd_sticky") }

    /// The keys a style of this area owns and resets when chosen or reset.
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
        if area == .feeds {
            keys.append(feedSpacingKey)
        } else if area == .titles {
            keys += [previewTextKey, previewImageKey, titleSpacingKey]
        }
        return Array(Set(keys)).sorted()
    }

    /// Expected preference map for a given Style + Variant.
    static func styleBaseline(for area: ReaderAppearanceArea, style: ReaderAppearancePreset, variant: ReaderStyleVariant? = nil) -> [String: String] {
        let v = variant ?? style.variants.first ?? ReaderStyleVariant(id: "default", title: NBLocalization.text("Default"))
        var baseline = [String: String]()
        let standard = presets(for: area).first
        for key in presetKeys(for: area) {
            baseline[key] = defaultValues[key] ?? ""
        }
        if let standard {
            for (k, val) in standard.values { baseline[k] = val }
        }
        for (k, val) in style.values { baseline[k] = val }
        for (k, val) in v.values { baseline[k] = val }
        baseline[styleKey(for: area)] = style.name
        baseline[variantKey(for: area)] = v.id
        return baseline
    }

    /// Sticky active Style — ALWAYS returns a Style (never nil).
    static func currentStyle(for area: ReaderAppearanceArea) -> ReaderAppearancePreset {
        resolveStyleAndVariant(area: area,
                               rawStyle: defaults.string(forKey: styleKey(for: area)),
                               rawVariant: defaults.string(forKey: variantKey(for: area))).style
    }

    /// Active Variant for the current sticky Style.
    static func currentVariant(for area: ReaderAppearanceArea) -> ReaderStyleVariant {
        resolveStyleAndVariant(area: area,
                               rawStyle: defaults.string(forKey: styleKey(for: area)),
                               rawVariant: defaults.string(forKey: variantKey(for: area))).variant
    }

    /// True when any Customize control for this area differs from the active Style + Variant baseline.
    /// Switching variants or user-scoped settings (`presetExcludedKeys`) never marks Modified.
    @objc(isModifiedForArea:)
    static func isModified(for area: ReaderAppearanceArea) -> Bool {
        let style = currentStyle(for: area)
        let variant = currentVariant(for: area)
        let baseline = styleBaseline(for: area, style: style, variant: variant)
        let sKey = styleKey(for: area)
        let vKey = variantKey(for: area)
        for key in presetKeys(for: area) where key != sKey && key != vKey {
            if area == .titles, key == previewTextKey, style.name == "cover" { continue }
            if area == .titles, key == previewImageKey, style.name == "wire" { continue }
            if area == .magazine, key == "sm_preview", style.name == "cover" { continue }
            if area == .grid, key == "sg_preview", (style.name == "cover" || style.name == "polaroid") { continue }
            if value(key) != baseline[key] {
                return true
            }
        }
        return false
    }

    /// Compatibility wrapper returning the sticky active Style (never nil).
    static func currentPreset(for area: ReaderAppearanceArea) -> ReaderAppearancePreset? {
        currentStyle(for: area)
    }

    /// The name shown on the Style triggers and VoiceOver — always the active Style name, never "Custom".
    @objc(currentPresetTitleForArea:)
    static func currentPresetTitle(for area: ReaderAppearanceArea) -> String {
        currentStyle(for: area).title
    }

    @objc(applyPresetNamed:area:)
    static func applyPreset(named name: String, area: ReaderAppearanceArea) {
        applyStyle(named: name, area: area, variantId: nil)
    }

    static func applyStyle(named name: String, area: ReaderAppearanceArea, variantId: String? = nil) {
        let resolved = resolveStyleAndVariant(area: area, rawStyle: name, rawVariant: variantId)
        let baseline = styleBaseline(for: area, style: resolved.style, variant: resolved.variant)
        if area == .feeds { pinInherited(for: feedSpacingKey) }
        for key in presetKeys(for: area) {
            if let val = baseline[key] {
                defaults.set(val, forKey: key)
            }
        }
        invalidateCache()
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
        shareWithWidget()
    }

    /// Switches per-style Variant without marking the Style as modified (updates variant-owned keys cleanly).
    static func applyVariant(_ variantId: String, area: ReaderAppearanceArea) {
        let style = currentStyle(for: area)
        let oldVariant = currentVariant(for: area)
        guard let newVariant = style.variants.first(where: { $0.id == variantId }),
              newVariant.id != oldVariant.id else { return }
        let oldBaseline = styleBaseline(for: area, style: style, variant: oldVariant)
        let newBaseline = styleBaseline(for: area, style: style, variant: newVariant)
        defaults.set(style.name, forKey: styleKey(for: area))
        defaults.set(newVariant.id, forKey: variantKey(for: area))
        let variantKeys = Set(oldVariant.values.keys).union(newVariant.values.keys)
        for key in variantKeys {
            guard let expectedNew = newBaseline[key] else { continue }
            let expectedOld = oldBaseline[key]
            if newVariant.values[key] != nil || value(key) == expectedOld {
                defaults.set(expectedNew, forKey: key)
            }
        }
        invalidateCache()
        NotificationCenter.default.post(name: didChangeNotification, object: nil)
        shareWithWidget()
    }

    /// Inline Reset restores all Customize controls to the active Style + active Variant defaults.
    static func resetStyle(for area: ReaderAppearanceArea) {
        let style = currentStyle(for: area)
        let variant = currentVariant(for: area)
        applyStyle(named: style.name, area: area, variantId: variant.id)
    }

    // MARK: - Streamlined Customize controls (6-8 rows per area, zero duplicate Layout row)

    private static func option(_ value: String, _ title: String, iconName: String? = nil, isHide: Bool = false,
                               onValue: String = "on", offValue: String = "off") -> ReaderAppearanceOption {
        ReaderAppearanceOption(value: value, title: title, iconName: iconName, isHide: isHide, onValue: onValue, offValue: offValue)
    }

    private static var weightOptions: [ReaderAppearanceOption] {
        [
            option("regular", NBLocalization.text("Regular")),
            option("medium", NBLocalization.text("Medium")),
            option("bold", NBLocalization.text("Bold")),
        ]
    }

    private static var storyFontOptions: [ReaderAppearanceOption] {
        [
            option("NB-avenir", "Avenir"),
            option("ChronicleSSm-Book", "Chronicle"),
            option("NB-georgia", "Georgia"),
            option("GothamNarrow-Book", "Gotham Narrow"),
            option("NB-helvetica", "Helvetica"),
            option("NB-palatino", "Palatino"),
            option("NB-sanfrancisco", "San Francisco"),
            option("WhitneySSm-Book", "Whitney"),
        ]
    }

    private static var readStyleOptions: [ReaderAppearanceOption] {
        [
            option("weight", NBLocalization.text("Full")),
            option("soft", NBLocalization.text("Muted")),
            option("fade", NBLocalization.text("Faded")),
            option("dim", NBLocalization.text("Dim")),
            option("ghost", NBLocalization.text("Ghost")),
        ]
    }

    private static var densityOptions: [ReaderAppearanceOption] {
        [
            option("tight", NBLocalization.text("Tight")),
            option("compact", NBLocalization.text("Compact")),
            option("comfortable", NBLocalization.text("Comfortable")),
            option("roomy", NBLocalization.text("Roomy")),
            option("airy", NBLocalization.text("Airy")),
        ]
    }

    private static var sizeOptions: [ReaderAppearanceOption] {
        [option("xs", "XS"), option("small", "S"), option("medium", "M"), option("large", "L"), option("xl", "XL")]
    }

    private static func previewOptions(shortValue: String, longValue: String) -> [ReaderAppearanceOption] {
        [
            option("title", NBLocalization.text("Hide"), isHide: true),
            option(shortValue, NBLocalization.text("Short")),
            option("medium", NBLocalization.text("Medium")),
            option(longValue, NBLocalization.text("Long")),
        ]
    }

    static func groups(for area: ReaderAppearanceArea, compactPhone: Bool = false, river: Bool = false) -> [ReaderAppearanceGroup] {
        let style = currentStyle(for: area)
        let variant = currentVariant(for: area)
        let baseline = styleBaseline(for: area, style: style, variant: variant)

        func spectrum(_ key: String, title: String, options: [ReaderAppearanceOption], isVirtual: Bool = false) -> ReaderAppearanceSetting {
            let defVal = isVirtual ? virtualDefault(for: key, baseline: baseline) : baseline[key]
            return ReaderAppearanceSetting(
                key: key, title: title, options: options,
                isSpectrum: true, isVirtual: isVirtual,
                defaultOptionValue: defVal
            )
        }

        switch area {
        case .feeds:
            let countsOptions: [ReaderAppearanceOption] = [
                option("hidden", FeedListLayout.isLarge ? NBLocalization.text("Under title") : NBLocalization.text("Hide"), isHide: !FeedListLayout.isLarge),
                option("plain", NBLocalization.text("Plain")),
                option("square", FeedListLayout.name == "dots" ? NBLocalization.text("Dots") : NBLocalization.text("Square")),
                option("round", NBLocalization.text("Round")),
            ]
            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Customize"), settings: [
                    ReaderAppearanceSetting(key: "fl_show", title: NBLocalization.text("Show"), options: [
                        option("fl_favicons", NBLocalization.text("Site icons"), iconName: "favicon"),
                        option("fl_foldericons", NBLocalization.text("Folder icons"), iconName: "folder"),
                        option("fl_lines", NBLocalization.text("Two-line names"), iconName: "title", onValue: "two", offValue: "one"),
                    ], isShowRow: true),
                    spectrum("fl_counts", title: NBLocalization.text("Counts"), options: countsOptions),
                    spectrum("fl_sweight", title: NBLocalization.text("Weight"), options: weightOptions),
                    spectrum(feedSpacingKey, title: NBLocalization.text("Density"), options: densityOptions),
                    spectrum(feedFontSizeKey, title: NBLocalization.text("Size"), options: sizeOptions),
                ]),
            ]

        case .titles:
            var showChips: [ReaderAppearanceOption] = [
                option("st_siteicon", NBLocalization.text("Site icon"), iconName: "favicon"),
            ]
            if river { showChips.append(option("st_site", NBLocalization.text("Site name"), iconName: "site")) }
            showChips += [
                option("st_author", NBLocalization.text("Author"), iconName: "author"),
                option("st_time", NBLocalization.text("Date"), iconName: "clock"),
                option("st_dot", NBLocalization.text("Unread dot"), iconName: "dot"),
            ]
            let imageOpts: [ReaderAppearanceOption] = StoryRowLayout.usesFixedImageFrame
                ? [option("none", NBLocalization.text("Hide"), isHide: true), option("show", NBLocalization.text("Show"))]
                : [
                    option("none", NBLocalization.text("Hide"), isHide: true),
                    option("small", NBLocalization.text("Small")),
                    option("medium", NBLocalization.text("Medium")),
                    option("large", NBLocalization.text("Large")),
                ]
            var rows: [ReaderAppearanceSetting] = [
                ReaderAppearanceSetting(key: "st_show", title: NBLocalization.text("Show"), options: showChips, isShowRow: true),
            ]
            if style.name != "cover" {
                rows.append(spectrum(previewTextKey, title: NBLocalization.text("Preview"),
                                     options: previewOptions(shortValue: "short", longValue: "long")))
            }
            if style.name != "wire" {
                rows.append(spectrum("st_image_tier", title: NBLocalization.text("Image"), options: imageOpts, isVirtual: true))
            }
            rows += [
                spectrum("st_title", title: NBLocalization.text("Title"), options: weightOptions),
                spectrum("st_read", title: NBLocalization.text("Read stories"), options: readStyleOptions),
                spectrum(titleSpacingKey, title: NBLocalization.text("Density"), options: densityOptions),
                spectrum(titleFontSizeKey, title: NBLocalization.text("Size"), options: sizeOptions),
            ]
            return [ReaderAppearanceGroup(title: NBLocalization.text("Customize"), settings: rows)]

        case .magazine:
            var showChips: [ReaderAppearanceOption] = [
                option("sm_siteicon", NBLocalization.text("Site icon"), iconName: "favicon"),
            ]
            if river { showChips.append(option("sm_site", NBLocalization.text("Site name"), iconName: "site")) }
            showChips += [
                option("sm_author", NBLocalization.text("Author"), iconName: "author"),
                option("sm_time", NBLocalization.text("Date"), iconName: "clock"),
                option("sm_dot", NBLocalization.text("Unread dot"), iconName: "dot"),
                option("sm_tag", NBLocalization.text("Tag"), iconName: "tags"),
            ]
            var rows: [ReaderAppearanceSetting] = [
                ReaderAppearanceSetting(key: "sm_show", title: NBLocalization.text("Show"), options: showChips, isShowRow: true),
            ]
            if style.name != "cover" {
                rows.append(spectrum("sm_preview", title: NBLocalization.text("Preview"),
                                     options: previewOptions(shortValue: "small", longValue: "large")))
            }
            rows += [
                spectrum("sm_image_toggle", title: NBLocalization.text("Image"), options: [
                    option("none", NBLocalization.text("Hide"), isHide: true),
                    option("show", NBLocalization.text("Show")),
                ], isVirtual: true),
                spectrum("sm_title", title: NBLocalization.text("Title"), options: weightOptions),
                spectrum("sm_read", title: NBLocalization.text("Read stories"), options: readStyleOptions),
                spectrum("sm_spacing", title: NBLocalization.text("Density"), options: densityOptions),
            ]
            if !compactPhone {
                rows.append(spectrum("sm_width", title: NBLocalization.text("Width"), options: [
                    option("narrow", NBLocalization.text("Narrow")),
                    option("standard", NBLocalization.text("Standard")),
                    option("wide", NBLocalization.text("Wide")),
                ]))
            }
            return [ReaderAppearanceGroup(title: NBLocalization.text("Customize"), settings: rows)]

        case .grid:
            let columnOptions: [ReaderAppearanceOption] = compactPhone
                ? [option("auto", NBLocalization.text("Auto")), option("1", "1"), option("2", "2")]
                : [option("auto", NBLocalization.text("Auto")), option("1", "1"), option("2", "2"), option("3", "3"), option("4", "4")]
            var showChips: [ReaderAppearanceOption] = [
                option("sg_siteicon", NBLocalization.text("Site icon"), iconName: "favicon"),
            ]
            if river { showChips.append(option("sg_site", NBLocalization.text("Site name"), iconName: "site")) }
            showChips += [
                option("sg_author", NBLocalization.text("Author"), iconName: "author"),
                option("sg_time", NBLocalization.text("Date"), iconName: "clock"),
                option("sg_tag", NBLocalization.text("Tag"), iconName: "tags"),
            ]
            var rows: [ReaderAppearanceSetting] = [
                ReaderAppearanceSetting(key: "sg_show", title: NBLocalization.text("Show"), options: showChips, isShowRow: true),
            ]
            if style.name != "cover" && style.name != "polaroid" {
                rows.append(spectrum("sg_preview", title: NBLocalization.text("Preview"),
                                     options: previewOptions(shortValue: "small", longValue: "large")))
            }
            rows += [
                spectrum("sg_aspect", title: NBLocalization.text("Image"), options: [
                    option("none", NBLocalization.text("Hide"), isHide: true),
                    option("16x9", "16:9"), option("16x10", "16:10"), option("4x3", "4:3"), option("square", "1:1"),
                ]),
                spectrum("sg_title", title: NBLocalization.text("Title"), options: weightOptions),
                spectrum("sg_read", title: NBLocalization.text("Read stories"), options: readStyleOptions),
                spectrum("sg_spacing", title: NBLocalization.text("Density"), options: densityOptions),
                spectrum("sg_cols", title: NBLocalization.text("Columns"), options: columnOptions),
                spectrum("sg_height", title: NBLocalization.text("Height"), options: [
                    option("auto", NBLocalization.text("Auto")),
                    option("short", NBLocalization.text("Short", context: "grid height")),
                    option("medium", NBLocalization.text("Medium", context: "grid height")),
                    option("tall", NBLocalization.text("Tall", context: "grid height")),
                ]),
            ]
            return [ReaderAppearanceGroup(title: NBLocalization.text("Customize"), settings: rows)]

        case .detail:
            let hasStoryActions = ListenPreferences.storyButtons.contains { ListenPreferences.isActionOn($0.localKey) }
                || StoryActions.servicePreferenceKeys.contains(where: ListenPreferences.isActionOn)
                || NewsBlurAppDelegate.shared?.storyPagesViewController?.currentPage?.showsManualReadButton() == true

            var showChips: [ReaderAppearanceOption] = [
                option("sd_date", NBLocalization.text("Date"), iconName: "clock"),
                option("sd_author", NBLocalization.text("Author"), iconName: "author"),
                option("sd_lede", NBLocalization.text("Larger lede"), iconName: "lede"),
            ]
            if !storyHeaderDrawsSite {
                showChips.append(option("sd_sticky", NBLocalization.text("Sticky bar"), iconName: "sticky"))
            }

            var actionRows: [ReaderAppearanceSetting] = []
            if hasStoryActions {
                actionRows += [
                    spectrum("sd_actions", title: NBLocalization.text("Shape"), options: [
                        option("soft", NBLocalization.text("Filled")), option("round", NBLocalization.text("Round")),
                        option("pill", NBLocalization.text("Outlined")), option("ios", NBLocalization.text("Bordered")),
                    ]),
                    spectrum("sd_actionrest", title: NBLocalization.text("At rest"), options: [
                        option("ghost", NBLocalization.text("Ghost")), option("faded", NBLocalization.text("Faded")), option("full", NBLocalization.text("Full")),
                    ]),
                    ReaderAppearanceSetting(key: "sd_labels", title: NBLocalization.text("Names"),
                                            options: [option("on", NBLocalization.text("On")), option("off", NBLocalization.text("Off"))],
                                            isToggle: true),
                ]
            }
            actionRows += [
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
            ]

            return [
                ReaderAppearanceGroup(title: NBLocalization.text("Customize"), settings: [
                    ReaderAppearanceSetting(key: "sd_show", title: NBLocalization.text("Show"), options: showChips, isShowRow: true),
                    spectrum("sd_tags_tier", title: NBLocalization.text("Tags"), options: [
                        option("off", NBLocalization.text("Hide"), isHide: true),
                        option("hash", "#tags"),
                        option("outline", NBLocalization.text("Outlined")),
                        option("caps", NBLocalization.text("Caps")),
                        option("pill", NBLocalization.text("Filled")),
                    ], isVirtual: true),
                    spectrum("sd_tweight", title: NBLocalization.text("Title"), options: weightOptions),
                    spectrum("sd_spacing", title: NBLocalization.text("Density"), options: densityOptions),
                    spectrum("sd_tint", title: NBLocalization.text("Tint"), options: [
                        option("none", NBLocalization.text("No tint"), isHide: true),
                        option("light", NBLocalization.text("Light tint")),
                        option("dark", NBLocalization.text("Dark tint")),
                    ]),
                    ReaderAppearanceSetting(key: storyFontKey, title: NBLocalization.text("Font"), options: storyFontOptions),
                ]),
                ReaderAppearanceGroup(title: NBLocalization.text("Actions"), settings: actionRows),
            ]
        }
    }

    // MARK: - Story page

    /// Classes for the story page's body, one per choice, named as the web names them (NB-sd-tsize-m, NB-sd-variant-band, NB-sd-spacing-airy).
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
