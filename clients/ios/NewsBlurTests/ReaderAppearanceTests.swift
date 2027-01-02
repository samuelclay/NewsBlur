import Combine
import CoreText
import SwiftUI
import WebKit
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

    func test_manualListSizesAreOnlyOfferedWhenTheyCanChangeTheText() {
        let defaults = UserDefaults.standard
        let oldValue = defaults.object(forKey: "use_system_font_size")
        defer { defaults.set(oldValue, forKey: "use_system_font_size") }

        let sizes: [(ReaderAppearanceArea, String)] = [
            (.feeds, ReaderAppearance.feedFontSizeKey),
            (.titles, ReaderAppearance.titleFontSizeKey),
            (.split, ReaderAppearance.splitFontSizeKey),
        ]
        for (area, key) in sizes {
            func offersSizeChoices() -> Bool {
                ReaderAppearance.groups(for: area).flatMap(\.settings).contains {
                    $0.key == key && !$0.options.isEmpty
                }
            }
            defaults.set(true, forKey: "use_system_font_size")
            XCTAssertFalse(offersSizeChoices(), "System text size overrides \(key)")
            defaults.set(false, forKey: "use_system_font_size")
            XCTAssertTrue(offersSizeChoices(), "Turning system size off should restore \(key)")
        }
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

    func test_storyTitleWeightChangesTheJapaneseGlyphsAlongsideLatinText() throws {
        let previousArea = ReaderAppearance.activeTitlesAreaOverride
        defer { ReaderAppearance.activeTitlesAreaOverride = previousArea }
        ReaderAppearance.activeTitlesAreaOverride = .titles

        func japaneseWeight(_ choice: String) throws -> Double {
            ReaderAppearance.set(choice, for: "st_title")
            let title = ReaderAppearance.titleFont(size: 17, read: false, layoutActive: false)
            let text = NSAttributedString(string: "ユーザーとPixel Watch", attributes: [
                .font: title, NSAttributedString.Key(kCTLanguageAttributeName as String): "ja"
            ])
            let runs = CTLineGetGlyphRuns(CTLineCreateWithAttributedString(text)) as! [CTRun]
            func font(_ run: CTRun) -> CTFont {
                (CTRunGetAttributes(run) as NSDictionary)[kCTFontAttributeName] as! CTFont
            }
            let latin = font(try XCTUnwrap(runs.last))
            XCTAssertEqual(CTFontCopyPostScriptName(latin) as String, ReaderAppearance.fontName("st_title"))
            let japanese = font(try XCTUnwrap(runs.first))
            return try XCTUnwrap((CTFontCopyTraits(japanese) as NSDictionary)[kCTFontWeightTrait] as? Double)
        }

        let regular = try japaneseWeight("regular")
        let medium = try japaneseWeight("medium")
        let bold = try japaneseWeight("bold")
        XCTAssertLessThan(regular, medium)
        XCTAssertLessThan(medium, bold)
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

    // ReaderAppearanceTests.swift: switching out of text-only Wire restores an image preview on every
    // image-bearing story-title style, and legacy "minimal" resolves to Wire.
    func test_everyImageStoryTitleStyleRestoresAnImagePreview() {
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

        // Legacy alias check: "minimal" -> "wire".
        ReaderAppearance.applyPreset(named: "minimal", area: .titles)
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .titles)?.name, "wire")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")

        let textOnlyStyles: Set<String> = ["wire", "pullquote"]
        for style in ReaderAppearance.presets(for: .titles) {
            ReaderAppearance.applyPreset(named: "wire", area: .titles)
            XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")

            ReaderAppearance.applyPreset(named: style.name, area: .titles)
            XCTAssertEqual(ReaderAppearance.currentPreset(for: .titles)?.name, style.name)
            XCTAssertFalse(ReaderAppearance.isModified(for: .titles))
            if textOnlyStyles.contains(style.name) {
                XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")
            } else {
                XCTAssertNotEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none",
                                  "\(style.name) should show an image preview")
            }
        }
    }

    // ReaderAppearanceTests.swift: sticky Style, per-style variants, inline reset, and 5-step density.
    func test_stickyStyleVariantsInlineResetAndFiveStepDensityAcrossAllAreas() {
        let defaults = UserDefaults.standard
        let allKeys = ReaderAppearanceArea.allCases.flatMap { ReaderAppearance.presetKeys(for: $0) }
            + ["sd_sticky", "sg_cols", "sg_height", "sm_width",
               ReaderAppearance.feedFontSizeKey, ReaderAppearance.titleFontSizeKey]
        let savedAll = Dictionary(uniqueKeysWithValues: allKeys.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in allKeys {
                if let value = savedAll[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        // All 6 areas expose the 95 curated styles (16 each for independent Split and List) with 2-3 variants each and no duplicate layout rows.
        let expectedCounts: [(ReaderAppearanceArea, Int, String)] = [
            (.feeds, 15, "fl_list"),
            (.split, 16, "ss_row"),
            (.titles, 16, "st_row"),
            (.magazine, 16, "sm_layout"),
            (.grid, 15, "sg_card"),
            (.detail, 17, "sd_header"),
        ]
        var total = 0
        for (area, expectedCount, layoutKey) in expectedCounts {
            let styles = ReaderAppearance.presets(for: area)
            total += styles.count
            XCTAssertEqual(styles.count, expectedCount, "Expected \(expectedCount) styles for \(area)")
            let familyNames = ReaderAppearance.presetFamilies(for: area).flatMap { $0.presets.map(\.name) }
            XCTAssertEqual(familyNames.sorted(), styles.map(\.name).sorted(), "Every style in \(area) must belong to one family")
            for style in styles {
                XCTAssertGreaterThanOrEqual(style.variants.count, 2, "\(area).\(style.name) should offer at least 2 variants")
            }
            let settingKeys = ReaderAppearance.groups(for: area).flatMap(\.settings).map(\.key)
            XCTAssertFalse(settingKeys.contains(layoutKey), "Duplicate layout row \(layoutKey) must not appear in Customize for \(area)")
        }
        XCTAssertEqual(total, 95)

        // Switching variants never marks the style as modified; customizing keeps the style sticky + modified;
        // resetStyle restores the active style + variant defaults.
        ReaderAppearance.applyPreset(named: "duplex", area: .titles)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "duplex")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        ReaderAppearance.applyVariant("img-right", area: .titles)
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "img-right")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles), "Selecting a per-style variant must not mark modified")

        ReaderAppearance.set("tight", for: ReaderAppearance.titleSpacingKey)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "duplex", "Customizing must keep Style sticky")
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles))

        ReaderAppearance.resetStyle(for: .titles)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "duplex")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "img-right", "Reset preserves active variant")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.titleSpacingKey), "comfortable")

        // 5-step density scales monotonically from tight -> airy.
        let densities = ["tight", "compact", "comfortable", "roomy", "airy"]
        let scales = densities.map { ReaderAppearance.densityScale(for: $0) }
        XCTAssertTrue(zip(scales, scales.dropFirst()).allSatisfy(<), "Density scale must increase strictly across 5 steps")
    }

    // ReaderAppearanceTests.swift: Semibold is removed across all weight settings (Regular / Medium / Bold only),
    // legacy stored "semibold" normalizes to "bold", and Story Detail includes Font without marking Modified.
    func test_semiboldRemovedAndStoryDetailFontPreservedAcrossStyles() {
        let defaults = UserDefaults.standard
        let detailKeys = ReaderAppearance.presetKeys(for: .detail) + [ReaderAppearance.storyFontKey, "st_title", "ss_title", "fl_sweight", "sg_title", "sm_title"]
        let savedState = Dictionary(uniqueKeysWithValues: detailKeys.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in detailKeys {
                if let value = savedState[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        // No weight setting in any area offers Semibold.
        for area in ReaderAppearanceArea.allCases {
            for setting in ReaderAppearance.groups(for: area).flatMap(\.settings)
            where ["fl_sweight", "st_title", "ss_title", "sm_title", "sg_title", "sd_tweight"].contains(setting.key) {
                XCTAssertEqual(setting.options.map(\.value), ["regular", "medium", "bold"],
                               "\(area).\(setting.key) must only offer Regular, Medium, Bold")
            }
        }

        // Legacy saved "semibold" normalizes cleanly to "bold".
        for weightKey in ["fl_sweight", "st_title", "ss_title", "sm_title", "sg_title", "sd_tweight"] {
            defaults.set("semibold", forKey: weightKey)
            XCTAssertEqual(ReaderAppearance.value(weightKey), "bold", "\(weightKey) must normalize legacy semibold to bold")
        }

        // Story Detail Customize Story group includes Text size, Line space, Font (all 8 iOS reading fonts),
        // and Larger lede; changing Text size, Line space, or Font does not mark Modified and survives style switches.
        let detailGroups = ReaderAppearance.groups(for: .detail)
        let storyGroup = detailGroups.first { $0.title == NBLocalization.text("Customize Story") }
        let fontSetting = storyGroup?.settings.first { $0.key == ReaderAppearance.storyFontKey }
        XCTAssertNotNil(fontSetting, "Story Detail Customize Story group must include Font")
        XCTAssertEqual(fontSetting?.options.map(\.value), [
            "NB-avenir", "ChronicleSSm-Book", "NB-georgia", "GothamNarrow-Book",
            "NB-helvetica", "NB-palatino", "NB-sanfrancisco", "WhitneySSm-Book",
        ])
        let textSizeSetting = storyGroup?.settings.first { $0.key == ReaderAppearance.storyFontSizeKey }
        XCTAssertEqual(textSizeSetting?.options.map(\.value), ["xs", "small", "medium", "large", "xl"])
        let lineSpaceSetting = storyGroup?.settings.first { $0.key == ReaderAppearance.storyLineSpacingKey }
        XCTAssertEqual(lineSpaceSetting?.options.map(\.value), ["xs", "small", "medium", "large", "xl"])

        ReaderAppearance.applyPreset(named: "standard", area: .detail)
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail))
        ReaderAppearance.set("ChronicleSSm-Book", for: ReaderAppearance.storyFontKey)
        ReaderAppearance.set("large", for: ReaderAppearance.storyFontSizeKey)
        ReaderAppearance.set("xl", for: ReaderAppearance.storyLineSpacingKey)
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyFontKey), "ChronicleSSm-Book")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyFontSizeKey), "large")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyLineSpacingKey), "xl")
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail), "Changing Font, Text size, or Line space must not mark Style as modified")

        ReaderAppearance.applyPreset(named: "gazette", area: .detail)
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyFontKey), "ChronicleSSm-Book",
                       "Switching Story Detail styles must preserve the reader's chosen Font")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyFontSizeKey), "large",
                       "Switching Story Detail styles must preserve the reader's chosen Text size")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.storyLineSpacingKey), "xl",
                       "Switching Story Detail styles must preserve the reader's chosen Line space")
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail))

        // Bundled Bold OTF faces exist for Gotham Narrow, Chronicle, and Whitney so WebKit never synthesizes faux bold.
        for resource in ["GothamNarrow-Bold", "GothamNarrow-Medium", "ChronicleSSm-Bold", "WhitneySSm-Bold-Bas"] {
            XCTAssertNotNil(Bundle.main.path(forResource: resource, ofType: "otf"),
                            "\(resource).otf must be bundled in Resources")
        }
    }

    // ReaderAppearanceTests.swift: separate Site icon (*_siteicon) and Site name (*_site) toggles across List,
    // Magazine, and Grid, preset defaults, distinct icons, and unset-key upgrade fallbacks (including fl_foldericons).
    func test_siteIconAndSiteNameShowRowsPresetDefaultsAndUpgradeFallbacks() throws {
        let defaults = UserDefaults.standard
        let tracked = ReaderAppearance.presetKeys(for: .feeds)
            + ReaderAppearance.presetKeys(for: .split)
            + ReaderAppearance.presetKeys(for: .titles)
            + ReaderAppearance.presetKeys(for: .magazine)
            + ReaderAppearance.presetKeys(for: .grid)
        let savedState = Dictionary(uniqueKeysWithValues: tracked.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in tracked {
                if let value = savedState[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        // 1. Show rows include Site icon in BOTH single-feed and river views, and Site name only in river views.
        let areas: [(area: ReaderAppearanceArea, showKey: String, iconKey: String, nameKey: String)] = [
            (.split, "ss_show", "ss_siteicon", "ss_site"),
            (.titles, "st_show", "st_siteicon", "st_site"),
            (.magazine, "sm_show", "sm_siteicon", "sm_site"),
            (.grid, "sg_show", "sg_siteicon", "sg_site"),
        ]
        for entry in areas {
            let singleShow = try XCTUnwrap(
                ReaderAppearance.groups(for: entry.area, river: false).first?.settings.first(where: { $0.key == entry.showKey })
            )
            let singleKeys = singleShow.options.map(\.value)
            XCTAssertTrue(singleKeys.contains(entry.iconKey), "\(entry.area) single-feed Show row must include \(entry.iconKey)")
            XCTAssertFalse(singleKeys.contains(entry.nameKey), "\(entry.area) single-feed Show row must omit \(entry.nameKey)")

            let riverShow = try XCTUnwrap(
                ReaderAppearance.groups(for: entry.area, river: true).first?.settings.first(where: { $0.key == entry.showKey })
            )
            let riverKeys = riverShow.options.map(\.value)
            XCTAssertTrue(riverKeys.contains(entry.iconKey), "\(entry.area) river Show row must include \(entry.iconKey)")
            XCTAssertTrue(riverKeys.contains(entry.nameKey), "\(entry.area) river Show row must include \(entry.nameKey)")

            let iconOption = try XCTUnwrap(riverShow.options.first(where: { $0.value == entry.iconKey }))
            let nameOption = try XCTUnwrap(riverShow.options.first(where: { $0.value == entry.nameKey }))
            XCTAssertEqual(iconOption.iconName, "favicon")
            XCTAssertEqual(nameOption.iconName, "site")
            XCTAssertNotEqual(iconOption.iconName, nameOption.iconName)
            if #available(iOS 16.0, *) {
                XCTAssertEqual(ReaderAppearanceIcon.name(forSetting: entry.iconKey), "favicon")
                XCTAssertEqual(ReaderAppearanceIcon.name(forSetting: entry.nameKey), "site")
            }
        }

        // 2. Preset defaults: icon-only on List wire/block/timeline and Grid cover/borderless; both on everywhere else.
        let iconOnlyTitles: Set<String> = ["wire", "block", "timeline"]
        for preset in ReaderAppearance.presets(for: .titles) {
            ReaderAppearance.applyPreset(named: preset.name, area: .titles)
            XCTAssertEqual(ReaderAppearance.value("st_siteicon"), "on", "List \(preset.name) must default st_siteicon on")
            XCTAssertEqual(ReaderAppearance.value("st_site"), iconOnlyTitles.contains(preset.name) ? "off" : "on",
                           "List \(preset.name) st_site default mismatch")
            XCTAssertFalse(ReaderAppearance.isModified(for: .titles))
        }

        let iconOnlyGrid: Set<String> = ["cover", "borderless"]
        for preset in ReaderAppearance.presets(for: .grid) {
            ReaderAppearance.applyPreset(named: preset.name, area: .grid)
            XCTAssertEqual(ReaderAppearance.value("sg_siteicon"), "on", "Grid \(preset.name) must default sg_siteicon on")
            XCTAssertEqual(ReaderAppearance.value("sg_site"), iconOnlyGrid.contains(preset.name) ? "off" : "on",
                           "Grid \(preset.name) sg_site default mismatch")
            XCTAssertFalse(ReaderAppearance.isModified(for: .grid))
        }

        for preset in ReaderAppearance.presets(for: .magazine) {
            ReaderAppearance.applyPreset(named: preset.name, area: .magazine)
            XCTAssertEqual(ReaderAppearance.value("sm_siteicon"), "on", "Magazine \(preset.name) must default sm_siteicon on")
            XCTAssertEqual(ReaderAppearance.value("sm_site"), "on", "Magazine \(preset.name) must default sm_site on")
            XCTAssertFalse(ReaderAppearance.isModified(for: .magazine))
        }

        // 3. Unset-key upgrade fallbacks keep existing Terminal / Wire / Block / Timeline / Cover / Borderless users
        // on their preset defaults without showing as Modified, while explicit values still win.
        ReaderAppearance.applyPreset(named: "terminal", area: .feeds)
        defaults.removeObject(forKey: "fl_foldericons")
        XCTAssertEqual(ReaderAppearance.value("fl_foldericons"), "off")
        XCTAssertTrue(FeedListLayout.foldersUseDisclosure)
        XCTAssertFalse(ReaderAppearance.isModified(for: .feeds))
        ReaderAppearance.set("on", for: "fl_foldericons")
        XCTAssertEqual(ReaderAppearance.value("fl_foldericons"), "on")

        for style in ["wire", "block", "timeline"] {
            ReaderAppearance.applyPreset(named: style, area: .titles)
            defaults.removeObject(forKey: "st_site")
            XCTAssertEqual(ReaderAppearance.value("st_site"), "off", "Unset st_site on \(style) must fall back to off")
            XCTAssertFalse(ReaderAppearance.isModified(for: .titles), "Unset st_site on \(style) must not mark Modified")
            ReaderAppearance.set("on", for: "st_site")
            XCTAssertEqual(ReaderAppearance.value("st_site"), "on")
        }
        defaults.removeObject(forKey: "st_site")
        defaults.set("minimal", forKey: "st_row")
        XCTAssertEqual(ReaderAppearance.value("st_site"), "off", "Legacy alias minimal->wire with unset st_site must fall back to off")
        defaults.set("standard", forKey: "st_row")
        XCTAssertEqual(ReaderAppearance.value("st_site"), "on")

        for style in ["cover", "borderless"] {
            ReaderAppearance.applyPreset(named: style, area: .grid)
            defaults.removeObject(forKey: "sg_site")
            XCTAssertEqual(ReaderAppearance.value("sg_site"), "off", "Unset sg_site on \(style) must fall back to off")
            XCTAssertFalse(ReaderAppearance.isModified(for: .grid), "Unset sg_site on \(style) must not mark Modified")
            ReaderAppearance.set("on", for: "sg_site")
            XCTAssertEqual(ReaderAppearance.value("sg_site"), "on")
        }
        defaults.removeObject(forKey: "sg_site")
        defaults.set("standard", forKey: "sg_card")
        XCTAssertEqual(ReaderAppearance.value("sg_site"), "on")

        // Pre-split readers who turned Site off keep site icons off while *_siteicon is unset,
        // while toggling Site name off via ReaderAppearance.set pins *_siteicon so site icons stay on.
        for (siteKey, iconKey) in [("st_site", "st_siteicon"), ("sm_site", "sm_siteicon"), ("sg_site", "sg_siteicon")] {
            defaults.removeObject(forKey: iconKey)
            defaults.removeObject(forKey: siteKey)
            ReaderAppearance.set("off", for: siteKey)
            XCTAssertEqual(ReaderAppearance.value(siteKey), "off")
            XCTAssertEqual(ReaderAppearance.value(iconKey), "on", "Toggling \(siteKey) off must keep \(iconKey) on")

            defaults.removeObject(forKey: iconKey)
            defaults.set("off", forKey: siteKey)
            XCTAssertEqual(ReaderAppearance.value(iconKey), "off", "\(iconKey) must inherit legacy \(siteKey)=off when unset")
            defaults.set("on", forKey: iconKey)
            XCTAssertEqual(ReaderAppearance.value(iconKey), "on", "explicit \(iconKey)=on must override \(siteKey)=off")
        }
    }

    // ReaderAppearanceTests.swift: Read stories (`st_read`, `sm_read`, `sg_read`) defaults to Dim,
    // exposes Full · Muted · Faded · Dim · Ghost over backward-compatible keys, scales strictly linearly
    // without a piecewise kink, and leaves bold->regular read title weight strictly to Wire.
    func test_readStoriesScaleDefaultsToDimIsStrictlyLinearAndOnlyWireDropsTitleWeight() throws {
        let defaults = UserDefaults.standard
        let tracked = ["ss_read", "st_read", "sm_read", "sg_read", "st_row", "st_title"]
        let savedState = Dictionary(uniqueKeysWithValues: tracked.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in tracked {
                if let value = savedState[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }
        tracked.forEach { defaults.removeObject(forKey: $0) }

        // 1. Split, List, Magazine, and Grid default to Dim ("dim").
        XCTAssertEqual(ReaderAppearance.value("ss_read"), "dim")
        XCTAssertEqual(ReaderAppearance.value("st_read"), "dim")
        XCTAssertEqual(ReaderAppearance.value("sm_read"), "dim")
        XCTAssertEqual(ReaderAppearance.value("sg_read"), "dim")

        // 2. Options expose Full · Muted · Faded · Dim · Ghost with backward-compatible stored keys.
        let orderedSteps = ["weight", "soft", "fade", "dim", "ghost"]
        let expectedLabels = ["Full", "Muted", "Faded", "Dim", "Ghost"]
        for (area, key) in [(ReaderAppearanceArea.split, "ss_read"), (.titles, "st_read"), (.magazine, "sm_read"), (.grid, "sg_read")] {
            let setting = try XCTUnwrap(
                ReaderAppearance.groups(for: area).flatMap(\.settings).first(where: { $0.key == key })
            )
            XCTAssertEqual(setting.options.map(\.value), orderedSteps, "\(area).\(key) stored values")
            XCTAssertEqual(setting.options.map(\.title), expectedLabels, "\(area).\(key) display labels")
        }

        // 3. StoryCardPalette.readOpacity and ReaderAppearance.readOpacity follow the same linear 5-step scale.
        let expectedOpacities: [Double] = [0.88, 0.68, 0.48, 0.30, 0.12]
        for kind in [StoryCardPalette.ThemeKind.light, .sepia, .dark, .black] {
            let palette = StoryCardPalette(kind: kind)
            XCTAssertEqual(palette.readOpacity(style: "ghost", isRead: false), 1.0, accuracy: 0.0001)
            let values = orderedSteps.map { palette.readOpacity(style: $0, isRead: true) }
            for (actual, expected) in zip(values, expectedOpacities) {
                XCTAssertEqual(actual, expected, accuracy: 0.0001, "StoryCardPalette(\(kind)) readOpacity mismatch")
            }
            let deltas = zip(values, values.dropFirst()).map(-)
            for delta in deltas {
                XCTAssertEqual(delta, 0.19, accuracy: 0.015, "StoryCardPalette(\(kind)) step delta must be uniform")
            }
            XCTAssertEqual(palette.readOpacity(style: "unknown", isRead: true), 0.30, accuracy: 0.0001)
        }

        let readerOpacities = orderedSteps.map { step -> CGFloat in
            XCTAssertEqual(Double(ReaderAppearance.readOpacity(forStyle: step)),
                           StoryCardPalette(kind: .light).readOpacity(style: step, isRead: true),
                           accuracy: 0.0001)
            ReaderAppearance.set(step, for: "st_read")
            return ReaderAppearance.readOpacity
        }
        for (actual, expected) in zip(readerOpacities, expectedOpacities) {
            XCTAssertEqual(Double(actual), expected, accuracy: 0.0001)
        }
        let opacityDeltas = zip(readerOpacities, readerOpacities.dropFirst()).map(-)
        for delta in opacityDeltas {
            XCTAssertEqual(Double(delta), 0.19, accuracy: 0.015, "ReaderAppearance.readOpacity step delta must be uniform")
        }
        defaults.set("unknown", forKey: "st_read")
        XCTAssertEqual(Double(ReaderAppearance.readOpacity), 0.30, accuracy: 0.0001)
        XCTAssertEqual(Double(ReaderAppearance.readOpacity(forStyle: "unknown")), 0.30, accuracy: 0.0001)

        // 4. ReaderAppearance.readAlpha(faded:) and readBlend are strictly linear with uniform step deltas (no kink at fade).
        let blends = orderedSteps.map { step -> CGFloat in
            ReaderAppearance.set(step, for: "st_read")
            return ReaderAppearance.readBlend
        }
        let blendDeltas = zip(blends.dropFirst(), blends).map(-)
        for delta in blendDeltas {
            XCTAssertEqual(Double(delta), 0.36, accuracy: 0.0001, "readBlend must step uniformly by 0.36")
        }

        for faded in [CGFloat(0.15), 0.25, 0.34, 0.60] {
            let alphas = orderedSteps.map { step -> CGFloat in
                ReaderAppearance.set(step, for: "st_read")
                return ReaderAppearance.readAlpha(faded: faded)
            }
            let deltas = zip(alphas, alphas.dropFirst()).map(-)
            let expectedStep = try XCTUnwrap(deltas.first)
            XCTAssertGreaterThan(expectedStep, 0, "readAlpha(faded: \(faded)) must strictly decrease")
            for delta in deltas {
                XCTAssertEqual(Double(delta), Double(expectedStep), accuracy: 0.0001,
                               "readAlpha(faded: \(faded)) must have uniform step deltas with no kink at fade")
            }
        }

        // 5. Only Wire drops read titles to regular weight; st_read = "weight" (Full) never changes title weight.
        ReaderAppearance.set("standard", for: "st_row")
        for step in orderedSteps {
            ReaderAppearance.set(step, for: "st_read")
            XCTAssertFalse(ReaderAppearance.readChangesTitleFont, "Standard with st_read=\(step) must not change title font")
        }
        XCTAssertEqual(StoryCardFonts.effectiveTitleWeight("bold", isRead: true, readStyle: "weight"), "bold")
        XCTAssertEqual(StoryCardFonts.effectiveTitleWeight("medium", isRead: true, readStyle: "weight"), "medium")

        ReaderAppearance.set("wire", for: "st_row")
        ReaderAppearance.set("dim", for: "st_read")
        XCTAssertTrue(ReaderAppearance.readChangesTitleFont, "Wire must still drop read titles to regular weight")
    }
}

/// ReaderAppearanceTests.swift: the Story header layouts, their presets and the pieces they draw
/// (ReaderAppearance.swift `headerLayouts`, StoryHeaderLayout.swift).
final class Test_StoryHeaderLayouts: XCTestCase {
    private var saved: [String: Any] = [:]
    private var savedScope: ReaderAppearanceScope?
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        savedScope = ReaderAppearance.activeScope
        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.syncActiveScope(nil)
        let defaults = UserDefaults.standard
        saved = [:]
        let detailKeys = ReaderAppearance.presetKeys(for: .detail) + ["sd_sticky", ReaderAppearance.pinnedCustomizeKeysDefaultsKey]
        for key in detailKeys {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        let detailKeys = ReaderAppearance.presetKeys(for: .detail) + ["sd_sticky", ReaderAppearance.pinnedCustomizeKeysDefaultsKey]
        for key in detailKeys {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle { group?.set(savedWidgetStyle, forKey: "widget:story_style") } else { group?.removeObject(forKey: "widget:story_style") }
        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.syncActiveScope(savedScope)
        super.tearDown()
    }

    func test_streamlinedDetailCustomizeMenuShowsExpectedRowsAndNormalizesLegacyAliases() throws {
        // Legacy "front" normalizes to "splithero"; legacy "band" normalizes to "standard" + variant "band".
        ReaderAppearance.set("front", for: "sd_header")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "splithero")
        XCTAssertTrue(ReaderAppearance.storyHeaderDrawsSite)

        ReaderAppearance.set("band", for: "sd_header")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "band")
        XCTAssertTrue(ReaderAppearance.storyHeaderUsesBandBar)
        XCTAssertFalse(ReaderAppearance.storyHeaderDrawsSite)

        let detailGroups = ReaderAppearance.groups(for: .detail)
        XCTAssertEqual(detailGroups.map(\.title), [
            NBLocalization.text("Customize Header"),
            NBLocalization.text("Customize Story"),
            NBLocalization.text("Feed bar"),
            NBLocalization.text("Actions"),
        ])
        let headerKeys = detailGroups[0].settings.map(\.key)
        XCTAssertEqual(headerKeys, ["sd_show", "sd_tags_tier", "sd_tweight", "sd_spacing", "sd_tint"])
        XCTAssertEqual(detailGroups[0].settings.first(where: { $0.key == "sd_show" })?.options.map(\.value), ["sd_date", "sd_author"])
        let headerPadSetting = detailGroups[0].settings.first(where: { $0.key == "sd_spacing" })
        XCTAssertEqual(headerPadSetting?.title, NBLocalization.text("Header pad"))
        XCTAssertEqual(headerPadSetting?.options.map(\.value), ["tight", "compact", "comfortable", "roomy", "airy"])
        let tintValues = detailGroups[0].settings
            .first(where: { $0.key == "sd_tint" })?.options.map(\.value)
        XCTAssertEqual(tintValues, ["none", "light", "dark"])

        let storyKeys = detailGroups[1].settings.map(\.key)
        XCTAssertEqual(storyKeys, [
            ReaderAppearance.storyFontSizeKey,
            ReaderAppearance.storyLineSpacingKey,
            ReaderAppearance.storyFontKey,
            "sd_story_show",
        ])
        XCTAssertEqual(detailGroups[1].settings.first(where: { $0.key == "sd_story_show" })?.options.map(\.value), ["sd_lede"])

        // Default tint policy: Site color styles + Terminal default tinted; Print/Picture/Plain default No tint.
        for (style, expectedTint) in [
            ("tinted", "light"), ("spine", "light"),
            ("poster", "dark"), ("terminal", "dark"),
            ("standard", "none"), ("reader", "none"), ("gazette", "none"),
            ("section", "none"), ("margin", "none"), ("dateline", "none"),
            ("dossier", "none"), ("cover", "none"), ("card", "none"),
            ("splithero", "none"), ("overlap", "none"),
        ] {
            ReaderAppearance.applyPreset(named: style, area: .detail)
            XCTAssertEqual(ReaderAppearance.value("sd_tint"), expectedTint, "\(style) default sd_tint")
        }

        // Pre-upgrade readers who already saved Poster/Night/Tinted/Spine/Terminal without sd_tint keep their header color.
        for (savedHeader, expectedTint) in [
            ("poster", "dark"), ("night", "dark"), ("terminal", "dark"),
            ("tinted", "light"), ("spine", "light"), ("gazette", "none"),
        ] {
            UserDefaults.standard.removeObject(forKey: "sd_tint")
            UserDefaults.standard.removeObject(forKey: "sd_variant")
            UserDefaults.standard.set(savedHeader, forKey: "sd_header")
            XCTAssertEqual(ReaderAppearance.value("sd_tint"), expectedTint, "unset sd_tint for legacy \(savedHeader)")
            XCTAssertTrue(ReaderAppearance.storyBodyClasses.components(separatedBy: " ").contains("NB-sd-tint-\(expectedTint)"))
        }
        // Explicit "none" overrides the style default.
        UserDefaults.standard.set("poster", forKey: "sd_header")
        ReaderAppearance.set("none", for: "sd_tint")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "none")
    }

    @MainActor
    func test_headerTogglesAlsoHideDatesAndTagsOutsideTheByline() async throws {
        let webView = try await loadHeader()
        for (header, key, selector) in [
            ("splithero", "sd_date", ".NB-story-date"),
            ("dossier", "sd_date", ".NB-feed-story-dossier-date"),
            ("dateline", "sd_date", ".NB-feed-story-leaf"),
            ("section", "sd_showtags", ".NB-feed-story-kicker"),
        ] {
            ReaderAppearance.applyPreset(named: header, area: .detail)
            for choice in ["on", "off", "on"] {
                ReaderAppearance.set(choice, for: key)
                _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
                let visible = try await webView.evaluateJavaScript(
                    "document.querySelector('\(selector)').getClientRects().length > 0"
                ) as? Bool
                XCTAssertEqual(visible, choice == "on", "\(header) with \(key) \(choice)")
            }
        }
    }

    @MainActor
    func test_titleColorChangesTheLinkOnBothPaperAndPhotoHeaders() async throws {
        let webView = try await loadHeader()
        for header in ["standard", "cover"] {
            ReaderAppearance.applyPreset(named: header, area: .detail)
            var colors = Set<String>()
            for tone in ["lighter", "black"] {
                ReaderAppearance.set(tone, for: "sd_tcolor")
                _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
                let color = try await webView.evaluateJavaScript(
                    "getComputedStyle(document.querySelector('.NB-story-permalink')).color"
                ) as? String
                colors.insert(try XCTUnwrap(color))
            }
            XCTAssertEqual(colors.count, 2, "\(header) title link ignored the color setting")
        }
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
            XCTAssertEqual(ReaderAppearance.storyHeaderDrawsSite, layout != "standard" && layout != "band")
        }
    }

    // Band keeps its flat site-colored bar (with date in rivers, thin strip in a single feed) pinned at the top
    // of the story while scrolling, just like Standard's native feed header, and updates live on Style changes.
    @MainActor
    func test_bandLayoutUsesStickyFlatFeedHeaderInRiverAndSingleFeed() throws {
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.isRiverView = true
        app.dictFeeds = [
            "42": [
                "id": "42",
                "feed_title": "Daring Fireball",
                "favicon_color": "4a525a",
                "favicon_fade": "6a727a",
                "favicon_border": "2a323a",
                "favicon_text_color": "white",
            ]
        ]

        let page = StoryDetailViewController()
        page.appDelegate = app
        page.loadViewIfNeeded()
        page.view.frame = CGRect(x: 0, y: 0, width: 700, height: 800)
        let webView = BandStickyHeaderWebView(frame: page.view.bounds)
        page.webView = webView
        page.view.addSubview(webView)
        let timestamp = 1_800_000_000
        let expectedDate = try XCTUnwrap(Utilities.formatLongDate(fromTimestamp: timestamp))
        page.activeStory = NSMutableDictionary(dictionary: [
            "story_hash": "42:abc",
            "story_feed_id": 42,
            "story_title": "A story",
            "story_timestamp": timestamp,
            "story_permalink": "https://example.com/story",
            "story_content": "<p>Words</p>",
        ])

        ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: "band")
        page.drawFeedGradient()

        let riverBand = try XCTUnwrap(page.feedTitleGradient)
        XCTAssertFalse(riverBand.isHidden, "Band must keep the native sticky feed header visible")
        XCTAssertTrue(riverBand.superview === webView)
        XCTAssertEqual(riverBand.bounds.height, 36, accuracy: 0.5,
                       "Flat band river bar should use the tall 36pt height")
        XCTAssertEqual(riverBand.accessibilityIdentifier, "story-band-feed-bar")
        let titleLabel = try XCTUnwrap(findLabel(in: riverBand, id: "story-band-feed-title"))
        let dateLabel = try XCTUnwrap(findLabel(in: riverBand, id: "story-band-feed-date"))
        XCTAssertEqual(titleLabel.text, "Daring Fireball")
        XCTAssertEqual(dateLabel.text, expectedDate)
        XCTAssertFalse(dateLabel.isHidden)

        // Scrolling down keeps Band's native header pinned at the top of the story viewport like Standard.
        webView.scrollView.contentOffset = CGPoint(x: 0, y: 400)
        page.updateFeedTitleGradientPosition()
        XCTAssertLessThanOrEqual(abs(riverBand.frame.minY), 1.0,
                                 "Band feed bar must remain pinned at the top while scrolling")

        // Turning Feed bar Date off updates the live Band bar without reloading the story.
        ReaderAppearance.set("off", for: "sd_bar_date")
        let bandWithoutDate = try XCTUnwrap(page.feedTitleGradient)
        XCTAssertFalse(bandWithoutDate.isHidden)
        XCTAssertTrue(findLabel(in: bandWithoutDate, id: "story-band-feed-date")?.isHidden ?? true,
                      "Turning off sd_bar_date must hide the date inside the sticky Band bar")

        // Switching live to Cover uses On scroll (hidden at top, revealed when scrolled past header);
        // turning Feed bar Off hides/removes it; switching to Standard: Classic gradient restores the 26pt slim bar.
        webView.scrollView.contentOffset = .zero
        ReaderAppearance.applyStyle(named: "cover", area: .detail)
        let coverBar = try XCTUnwrap(page.feedTitleGradient as? StoryBandFeedBarView)
        XCTAssertTrue(coverBar.isOnScrollMode)
        XCTAssertTrue(coverBar.isHidden, "On scroll feed bar starts covered by the story header at scroll 0")
        coverBar.updateScrollReveal(headerHeight: 200, scrolledAmount: 185)
        XCTAssertFalse(coverBar.isHidden, "On scroll feed bar must uncover 1:1 as the story header lifts off it")
        XCTAssertNotNil(coverBar.layer.mask, "Mid-curtain reveal must mask only the header-covered top slice")
        coverBar.updateScrollReveal(headerHeight: 200, scrolledAmount: 220)
        XCTAssertFalse(coverBar.isHidden)
        XCTAssertNil(coverBar.layer.mask, "Once past the header, the full feed bar is uncovered with no mask")

        ReaderAppearance.set("off", for: "sd_bar")
        XCTAssertNil(page.feedTitleGradient, "Turning Feed bar Off on non-Standard styles removes the native bar")

        ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: "default")
        let standardBar = try XCTUnwrap(page.feedTitleGradient)
        XCTAssertFalse(standardBar.isHidden)
        XCTAssertEqual(standardBar.bounds.height, 26, accuracy: 0.5)
        XCTAssertEqual(standardBar.accessibilityIdentifier, "story-band-feed-bar")

        // In a single feed (non-river), Flat band keeps a thin 10pt flat site-colored strip at rest.
        app.storiesCollection.isRiverView = false
        ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: "band")
        let singleFeedBand = try XCTUnwrap(page.feedTitleGradient)
        XCTAssertFalse(singleFeedBand.isHidden)
        XCTAssertEqual(singleFeedBand.accessibilityIdentifier, "story-band-feed-bar")
        XCTAssertEqual(singleFeedBand.bounds.height, 10, accuracy: 0.5)
    }

    // Feed bar options live in their own Style group, are preset-owned across all 17 Story styles,
    // honor legacy sd_sticky=off, hide On scroll on Standard, and scroll Standard offscreen when Off.
    @MainActor
    func test_stickyFeedBarOptionPersistsAcrossPresetsHidesForOtherHeadersAndScrollsWhenOff() throws {
        XCTAssertTrue(ReaderAppearance.storyHeaderFeedBarIsSticky)
        XCTAssertEqual(ReaderAppearance.storyHeaderFeedBarMode, "top")

        // Every one of the 17 Story styles owns valid Feed bar defaults (all with favicon on) and stays unmodified.
        let expectedModes: [String: String] = [
            "standard": "top", "reader": "scroll", "byline": "scroll", "quiet": "scroll",
            "terminal": "top", "gazette": "scroll", "section": "top", "margin": "scroll",
            "dateline": "top", "dossier": "scroll", "tinted": "top", "poster": "scroll",
            "spine": "top", "cover": "scroll", "card": "top", "splithero": "scroll", "overlap": "scroll",
        ]
        for preset in ReaderAppearance.presets(for: .detail) {
            ReaderAppearance.applyPreset(named: preset.name, area: .detail)
            XCTAssertEqual(ReaderAppearance.storyHeaderFeedBarMode, expectedModes[preset.name],
                           "Story style \(preset.name) default sd_bar mismatch")
            XCTAssertTrue(ReaderAppearance.storyHeaderFeedBarShowsIcon,
                          "Story style \(preset.name) must default sd_bar_icon to on")
            XCTAssertFalse(ReaderAppearance.isModified(for: .detail),
                           "Selecting \(preset.name) must not mark the style modified")
        }

        // Standard hides On scroll in the Feed bar group and coerces scroll -> top.
        ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: "default")
        ReaderAppearance.set("scroll", for: "sd_bar")
        XCTAssertEqual(ReaderAppearance.storyHeaderFeedBarMode, "top",
                       "Standard must coerce On scroll to Top")
        let standardGroups = ReaderAppearance.groups(for: .detail)
        let standardBarGroup = try XCTUnwrap(standardGroups.first(where: { $0.title == NBLocalization.text("Feed bar") }))
        let standardStickySetting = try XCTUnwrap(standardBarGroup.settings.first(where: { $0.key == "sd_bar" }))
        XCTAssertFalse(standardStickySetting.options.contains(where: { $0.value == "scroll" }),
                       "Standard must not offer On scroll")

        // Non-Standard styles collapse Color/Height/Show when Sticky is Off; Standard keeps them (hiding Story title).
        ReaderAppearance.applyStyle(named: "gazette", area: .detail)
        ReaderAppearance.set("off", for: "sd_bar")
        let gazetteOffGroup = try XCTUnwrap(ReaderAppearance.groups(for: .detail).first(where: { $0.title == NBLocalization.text("Feed bar") }))
        XCTAssertEqual(gazetteOffGroup.settings.map(\.key), ["sd_bar"],
                       "Non-Standard styles must collapse Color/Height/Show when Sticky is Off")

        ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: "default")
        ReaderAppearance.set("off", for: "sd_bar")
        let standardOffGroup = try XCTUnwrap(ReaderAppearance.groups(for: .detail).first(where: { $0.title == NBLocalization.text("Feed bar") }))
        XCTAssertEqual(standardOffGroup.settings.map(\.key), ["sd_bar", "sd_bar_color", "sd_bar_size", "sd_bar_show"])
        let standardOffShow = try XCTUnwrap(standardOffGroup.settings.first(where: { $0.key == "sd_bar_show" }))
        XCTAssertFalse(standardOffShow.options.contains(where: { $0.value == "sd_bar_title" }),
                       "Story title chip must hide when Sticky is Off on Standard")

        // Dossier Source cell and untagged Overlap kicker both include the site favicon.
        let layout = StoryHeaderLayout(
            story: ["story_title": "Test", "story_timestamp": 1_800_000_000, "story_content": "<p>Words</p>"],
            feed: ["feed_title": "Daring Fireball", "favicon_color": "4a525a"],
            favicon: "data:image/png;base64,AAAA",
            longDate: "Today",
            river: true
        )
        XCTAssertTrue(layout.preface.contains("NB-feed-story-dossier-source-name") && layout.preface.contains("feed_favicon"),
                      "Dossier Source cell must include the site favicon")
        XCTAssertTrue(layout.preface.contains("NB-kicker-is-site") && layout.preface.contains("NB-feed-story-kicker-text"),
                      "Untagged kicker must include NB-kicker-is-site and site favicon markup")

        // Verify live scroll positioning for both Flat band and Classic gradient when sd_bar is off vs on.
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.isRiverView = true
        app.dictFeeds = [
            "42": [
                "id": "42",
                "feed_title": "Daring Fireball",
                "favicon_color": "4a525a",
                "favicon_fade": "6a727a",
                "favicon_border": "2a323a",
                "favicon_text_color": "white",
            ]
        ]

        let page = StoryDetailViewController()
        page.appDelegate = app
        page.loadViewIfNeeded()
        page.view.frame = CGRect(x: 0, y: 0, width: 700, height: 800)
        let webView = BandStickyHeaderWebView(frame: page.view.bounds)
        page.webView = webView
        page.view.addSubview(webView)
        page.activeStory = NSMutableDictionary(dictionary: [
            "story_hash": "42:abc",
            "story_feed_id": 42,
            "story_title": "A story",
            "story_timestamp": 1_800_000_000,
            "story_permalink": "https://example.com/story",
            "story_content": "<p>Words</p>",
        ])

        let detail = DetailViewController()
        detail.appDelegate = app
        detail.isCompact = true
        let pages = StoryPagesViewController(nibName: nil, bundle: nil)
        pages.appDelegate = app
        detail.storyPagesViewController = pages
        pages.currentPage = page
        pages.toolbarScrollHandler = StoryToolbarScrollHandler()
        let toolbar = StoryToolbar(frame: CGRect(x: 0, y: 0, width: webView.bounds.width, height: StoryToolbar.toolbarHeight))
        pages.storyToolbar = toolbar

        for variant in ["band", "default"] {
            ReaderAppearance.applyStyle(named: "standard", area: .detail, variantId: variant)
            ReaderAppearance.set("off", for: "sd_bar")
            webView.scrollView.contentInset = UIEdgeInsets(top: 64, left: 0, bottom: 0, right: 0)
            webView.scrollView.contentOffset = CGPoint(x: 0, y: -64)
            page.drawFeedGradient()

            let bar = try XCTUnwrap(page.feedTitleGradient)
            XCTAssertFalse(bar.isHidden)
            XCTAssertEqual(bar.frame.minY, 64, accuracy: 1.0,
                           "At the top of the story, non-sticky standard:\(variant) bar should align with contentInset.top")

            // Scrolling down 200pt from top moves the bar smoothly offscreen (-136pt).
            webView.scrollView.contentOffset = CGPoint(x: 0, y: 136)
            page.updateFeedTitleGradientPosition()
            XCTAssertEqual(bar.frame.minY, -136, accuracy: 1.0,
                           "Scrolling down with sd_bar off must scroll standard:\(variant) feed bar off the top")

            // Toggling sticky back on mid-scroll re-pins the bar at the top immediately.
            ReaderAppearance.set("top", for: "sd_bar")
            let pinnedBar = try XCTUnwrap(page.feedTitleGradient)
            XCTAssertGreaterThanOrEqual(pinnedBar.frame.minY, -1.0,
                                        "Re-enabling sd_bar mid-scroll must pin standard:\(variant) feed bar back at the top")

            // StoryDetailObjCViewController.m must keep the site visible when the toolbar slides back
            // over a story that is already scrolled, even in landscape with no top safe area.
            app.detailViewController = detail
            defer { app.detailViewController = nil }
            for offset in [toolbar.bounds.height, toolbar.bounds.height / 2, 0] {
                pages.setToolbarOffset(offset)
                XCTAssertEqual(pinnedBar.frame.minY, toolbar.frame.maxY, accuracy: 0.5,
                               "The sticky standard:\(variant) bar must follow the visible toolbar edge")
            }
        }

        // Overlap (On scroll) must stay completely hidden while the header card bottom is still below
        // the bar's bottom edge — even when StoryToolbar has slid offscreen and targetY < contentInset.top.
        app.detailViewController = detail
        defer { app.detailViewController = nil }
        let toolbarH = toolbar.bounds.height
        ReaderAppearance.applyPreset(named: "overlap", area: .detail)
        webView.scrollView.contentInset = UIEdgeInsets(top: toolbarH, left: 0, bottom: 0, right: 0)
        page.setValue(180.0, forKey: "measuredHeaderHeight")
        page.drawFeedGradient()
        let overlapBar = try XCTUnwrap(page.feedTitleGradient as? StoryBandFeedBarView)
        pages.setToolbarOffset(toolbarH) // toolbar hidden -> targetY == 0

        // Card bottom in webView = 180 - 140 = 40pt > bar bottom (0 + 34 = 34pt): bar must stay hidden.
        webView.scrollView.contentOffset = CGPoint(x: 0, y: 140)
        page.updateFeedTitleGradientPosition()
        XCTAssertTrue(overlapBar.isHidden,
                      "On scroll bar must not reveal early over the Overlap header when StoryToolbar slides away")

        // Card bottom = 180 - 156 = 24pt (inside 0..34pt): bar uncovers only the bottom 10pt below the card.
        webView.scrollView.contentOffset = CGPoint(x: 0, y: 156)
        page.updateFeedTitleGradientPosition()
        XCTAssertFalse(overlapBar.isHidden, "On scroll bar should start revealing once header bottom crosses bar bottom")
        XCTAssertNotNil(overlapBar.layer.mask, "Partial reveal must mask the portion still covered by the Overlap card")

        // Card bottom = 180 - 182 = -2pt: full bar revealed, no mask.
        webView.scrollView.contentOffset = CGPoint(x: 0, y: 182)
        page.updateFeedTitleGradientPosition()
        XCTAssertFalse(overlapBar.isHidden)
        XCTAssertNil(overlapBar.layer.mask, "Full On scroll bar should have no mask once the Overlap card clears top")
    }

    // StoryHeaderLayout.swift: Band's river feed bar lives inside WKWebView above its scrollView and moves
    // on every scroll frame. Using Auto Layout constraints inside it dirties StoryDetailObjCViewController's
    // viewWillLayoutSubviews -> drawFeedGradient in an infinite loop, destroying the bar every frame and
    // clamping WKWebView rubber-banding at top and bottom.
    @MainActor
    func test_bandFeedBarDoesNotTriggerLayoutLoopWhenScrolling() throws {
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.isRiverView = true
        app.dictFeeds = [
            "42": [
                "id": "42",
                "feed_title": "Daring Fireball",
                "favicon_color": "4a525a",
                "favicon_fade": "6a727a",
                "favicon_border": "2a323a",
                "favicon_text_color": "white",
            ]
        ]

        let page = StoryDetailViewController()
        page.appDelegate = app
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = page
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            window.rootViewController = nil
        }

        let webView = BandStickyHeaderWebView(frame: page.view.bounds)
        webView.scrollView.contentInset = UIEdgeInsets(top: 106, left: 0, bottom: 0, right: 0)
        webView.scrollView.contentOffset = CGPoint(x: 0, y: -106)
        page.webView = webView
        page.view.addSubview(webView)
        page.activeStory = NSMutableDictionary(dictionary: [
            "story_hash": "42:abc",
            "story_feed_id": 42,
            "story_title": "A story",
            "story_timestamp": 1_800_000_000,
            "story_permalink": "https://example.com/story",
            "story_content": "<p>Words</p>",
        ])

        ReaderAppearance.applyPreset(named: "band", area: .detail)
        page.drawFeedGradient()
        window.layoutIfNeeded()

        // Pump main queue so any viewWillLayoutSubviews -> dispatch_async(drawFeedGradient) runs once after initial layout.
        let initialSettled = expectation(description: "Initial layout settled")
        DispatchQueue.main.async {
            window.layoutIfNeeded()
            DispatchQueue.main.async { initialSettled.fulfill() }
        }
        wait(for: [initialSettled], timeout: SimulatorTestTiming.realWorkTimeout)

        let stableBar = try XCTUnwrap(page.feedTitleGradient)
        XCTAssertEqual(stableBar.accessibilityIdentifier, "story-band-feed-bar")
        XCTAssertTrue(stableBar.constraints.isEmpty,
                      "StoryBandFeedBarView must use frame layout so moving it during scroll never triggers Auto Layout on WKWebView")

        // Simulate top rubber-banding (pulling down past -contentInset.top) across multiple frames.
        for offsetY in stride(from: CGFloat(-110), through: CGFloat(-180), by: -14) {
            webView.scrollView.contentOffset = CGPoint(x: 0, y: offsetY)
            page.updateFeedTitleGradientPosition()
            window.layoutIfNeeded()
            let frameSettled = expectation(description: "Scroll frame \(offsetY) settled")
            DispatchQueue.main.async { frameSettled.fulfill() }
            wait(for: [frameSettled], timeout: SimulatorTestTiming.realWorkTimeout)
        }

        XCTAssertTrue(page.feedTitleGradient === stableBar,
                      "Scrolling/rubber-banding on Band must not trigger viewWillLayoutSubviews -> drawFeedGradient recreation loop")

        // Verify manual layout positions title and date cleanly within bounds without overlap.
        let titleLabel = try XCTUnwrap(findLabel(in: stableBar, id: "story-band-feed-title"))
        let dateLabel = try XCTUnwrap(findLabel(in: stableBar, id: "story-band-feed-date"))
        XCTAssertGreaterThan(titleLabel.frame.width, 0)
        XCTAssertGreaterThan(dateLabel.frame.width, 0)
        XCTAssertFalse(titleLabel.frame.intersects(dateLabel.frame),
                       "Title and date labels in StoryBandFeedBarView must not overlap")
        XCTAssertLessThanOrEqual(dateLabel.frame.maxX, stableBar.bounds.width)
    }

    @MainActor
    func test_datelineSingleSiteMarginRightAlignedAndCommonTintedHeaderWash() async throws {
        let webView = try await loadHeader(width: 700, siteColor: "2d7a4f")

        // 1. Dateline deduplicates the site in river Top mode (shown in the Top bar) and displays it
        // ONLY in the byline (.NB-feed-story-site-inline) when Feed bar is Off, never duplicated above.
        ReaderAppearance.applyPreset(named: "dateline", area: .detail)
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let topBarInlineDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-feed-story-site-inline')).display"
        ) as? String
        XCTAssertEqual(topBarInlineDisplay, "none", "Dateline in River Top mode must omit duplicate inline site")

        // Overlap without a lead image keeps its 12px top margin inside #NB-header-container (flow-root)
        // so the measured document bottom edge never reveals the On scroll feed bar early over the card.
        ReaderAppearance.applyPreset(named: "overlap", area: .detail)
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let overlapHeights = try await webView.evaluateJavaScript("""
            (function(){
                var el = document.getElementById('NB-header-container');
                var inner = el.querySelector('.NB-header-inner');
                var rootTop = document.documentElement.getBoundingClientRect().top;
                return {
                    containerTop: el.getBoundingClientRect().top - rootTop,
                    containerHeight: el.getBoundingClientRect().height,
                    innerBottom: inner.getBoundingClientRect().bottom - rootTop,
                    innerHeight: inner.getBoundingClientRect().height
                };
            })()
        """) as? [String: Double]
        let containerH = try XCTUnwrap(overlapHeights?["containerHeight"])
        let innerBottom = try XCTUnwrap(overlapHeights?["innerBottom"])
        let innerH = try XCTUnwrap(overlapHeights?["innerHeight"])
        XCTAssertGreaterThanOrEqual(containerH, innerH + 10.0,
                                    "Overlap no-image #NB-header-container must contain its 12px top margin")
        XCTAssertEqual(containerH, innerBottom, accuracy: 1.0,
                       "Overlap no-image container bottom must match inner card bottom in document coordinates")

        ReaderAppearance.applyPreset(named: "dateline", area: .detail)
        ReaderAppearance.set("off", for: "sd_bar")
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let topSiteDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-feed-story-site')).display"
        ) as? String
        let inlineSiteDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-feed-story-site-inline')).display"
        ) as? String
        XCTAssertEqual(topSiteDisplay, "none", "Dateline must not repeat the feed title above the headline")
        XCTAssertNotEqual(inlineSiteDisplay, "none", "Dateline must show the feed title inside the byline when Feed bar is Off")

        // 2. Dateline defaults to No tint, and Customize -> Tint switches cleanly between None, Light wash, and Dark gradient.
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "none")
        let datelineUntintedBg = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-header-inner')).backgroundColor"
        ) as? String
        XCTAssertEqual(datelineUntintedBg, "rgba(0, 0, 0, 0)", "Dateline must be untinted by default")

        ReaderAppearance.set("light", for: "sd_tint")
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let datelineLightBg = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-header-inner')).backgroundColor"
        ) as? String
        XCTAssertNotEqual(datelineLightBg, "rgba(0, 0, 0, 0)", "Light tint must paint a soft site-colored header wash")

        ReaderAppearance.set("dark", for: "sd_tint")
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let datelineDarkGrad = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-header-inner')).backgroundImage"
        ) as? String
        let datelineDarkInk = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-story-permalink')).color"
        ) as? String
        XCTAssertTrue(datelineDarkGrad?.contains("linear-gradient") == true, "Dark tint must render a Poster-style site gradient")
        XCTAssertEqual(datelineDarkInk, "rgb(255, 255, 255)", "Dark tint must render crisp white headline typography")

        // 3. Margin at wide width right-justifies the feed title flush with the byline/date column.
        ReaderAppearance.applyPreset(named: "margin", area: .detail)
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let marginSiteDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-feed-story-site')).display"
        ) as? String
        XCTAssertEqual(marginSiteDisplay, "block", "Margin wide column must override flex so the site right-aligns")
        let marginDelta = try await webView.evaluateJavaScript("""
            (() => {
                const site = document.querySelector('.NB-feed-story-site-name').getBoundingClientRect();
                const date = document.querySelector('.NB-feed-story-date-line').getBoundingClientRect();
                const preface = document.querySelector('.NB-feed-story-preface').getBoundingClientRect();
                return Math.abs((preface.right - 20) - site.right) + (site.left > preface.left + 10 ? 0 : 100);
            })()
        """) as? Double
        XCTAssertLessThan(try XCTUnwrap(marginDelta), 8.0, "Margin feed title must be right-justified flush with the byline")
    }

    @MainActor
    func test_storyDetailDensityScalesHeightsPaddingElementSpacingAndBodyRhythmMonotonically() async throws {
        // ReaderAppearanceTests.swift: audit every Story Detail style across all 5 density levels
        // (tight < compact < comfortable < roomy < airy) to guarantee monotonic header heights,
        // vertical padding, inter-element spacing, hero heights, and story body rhythm.
        let densities = ["tight", "compact", "comfortable", "roomy", "airy"]
        let styles: [(preset: String, variant: String?, width: CGFloat, expectHero: Bool)] = [
            ("standard", nil, 700, false),
            ("standard", "band", 700, false),
            ("reader", nil, 700, false),
            ("reader", "ledger", 700, false),
            ("byline", nil, 700, false),
            ("byline", "emblem", 700, false),
            ("quiet", nil, 700, false),
            ("terminal", nil, 700, false),
            ("gazette", nil, 700, false),
            ("section", nil, 700, false),
            ("margin", nil, 700, false),
            ("dateline", nil, 700, false),
            ("dossier", nil, 700, false),
            ("tinted", nil, 700, false),
            ("poster", nil, 700, false),
            ("spine", nil, 700, false),
            ("cover", nil, 700, true),
            ("cover", "tall", 700, true),
            ("card", nil, 700, true),
            ("card", "wide-thumb", 700, true),
            ("splithero", nil, 700, true),
            ("overlap", nil, 700, true),
            ("standard", nil, 390, false),
            ("cover", nil, 390, true),
            ("overlap", nil, 390, true),
        ]

        let wideWebView = try await loadHeader(width: 700, siteColor: "2d7a4f", withLeadImage: true)
        let phoneWebView = try await loadHeader(width: 390, siteColor: "2d7a4f", withLeadImage: true)

        let measureJS = """
            (() => {
                const header = document.querySelector('.NB-header');
                const inner = document.querySelector('.NB-header-inner');
                const preface = document.querySelector('.NB-feed-story-preface');
                const title = document.querySelector('.NB-story-title');
                const byline = document.querySelector('.NB-feed-story-date-line');
                const dossierCell = document.querySelector('.NB-feed-story-dossier-cell');
                const leadBelow = document.querySelector('.NB-feed-story-lead-below');
                const leadInside = document.querySelector('.NB-feed-story-lead-inside');
                const story = document.querySelector('#NB-story');
                const para = document.querySelector('#NB-story p');
                const csHeader = getComputedStyle(header);
                const csInner = getComputedStyle(inner);
                const csStory = getComputedStyle(story);
                const csPara = getComputedStyle(para);
                const headerRect = header.getBoundingClientRect();
                const titleRect = title.getBoundingClientRect();
                const bylineRect = byline.getBoundingClientRect();
                const prefaceRect = preface.getBoundingClientRect();
                const leadBelowRect = leadBelow ? leadBelow.getBoundingClientRect() : null;
                const leadInsideRect = leadInside ? leadInside.getBoundingClientRect() : null;
                let gap = 0;
                if (dossierCell && getComputedStyle(dossierCell.parentElement).display !== 'none') {
                    gap = dossierCell.getBoundingClientRect().height + parseFloat(getComputedStyle(preface).marginBottom);
                } else {
                    const preGap = getComputedStyle(preface).display !== 'none' && prefaceRect.height > 0 && titleRect.top >= prefaceRect.bottom - 1
                        ? (titleRect.top - prefaceRect.bottom) : 0;
                    const byGap = getComputedStyle(byline).display !== 'none' && bylineRect.height > 0 && bylineRect.top >= titleRect.bottom - 1
                        ? (bylineRect.top - titleRect.bottom)
                        : (getComputedStyle(byline).display !== 'none' && titleRect.top >= bylineRect.bottom - 1 ? (titleRect.top - bylineRect.bottom) : 0);
                    gap = Math.max(0, preGap) + Math.max(0, byGap);
                }
                let heroH = 0;
                if (leadBelow && getComputedStyle(leadBelow).display !== 'none' && leadBelowRect.height > 0) {
                    heroH = leadBelowRect.height;
                } else if (leadInside && getComputedStyle(leadInside).display !== 'none' && leadInsideRect.height > 0) {
                    heroH = leadInsideRect.height;
                }
                const isStd = document.body.classList.contains('NB-sd-header-standard') && !document.body.classList.contains('NB-sd-variant-band');
                const padTop = isStd ? parseFloat(csHeader.paddingTop) + parseFloat(csInner.paddingTop) : parseFloat(csInner.paddingTop);
                const padBot = isStd ? parseFloat(csHeader.paddingBottom) + parseFloat(csInner.paddingBottom) : parseFloat(csInner.paddingBottom);
                return {
                    headerH: headerRect.height,
                    padTop: padTop,
                    padBot: padBot,
                    padSum: padTop + padBot,
                    innerPadTop: parseFloat(csInner.paddingTop),
                    gap: gap,
                    heroH: heroH,
                    storyPadTop: parseFloat(csStory.paddingTop),
                    storyLH: parseFloat(csStory.lineHeight),
                    paraMB: parseFloat(csPara.marginBottom),
                };
            })()
        """

        for entry in styles {
            let webView = entry.width >= 560 ? wideWebView : phoneWebView
            ReaderAppearance.applyPreset(named: entry.preset, area: .detail)
            if let variant = entry.variant {
                ReaderAppearance.set(variant, for: "sd_variant")
            }
            var heights: [Double] = []
            var padSums: [Double] = []
            var gaps: [Double] = []
            var heroHs: [Double] = []
            let label = "\(entry.preset)\(entry.variant.map { "+\($0)" } ?? "")@\(Int(entry.width))"

            for density in densities {
                ReaderAppearance.set(density, for: "sd_spacing")
                _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
                let raw = try await webView.evaluateJavaScript(measureJS)
                let m = try XCTUnwrap(raw as? [String: Any])
                let headerH = try XCTUnwrap(m["headerH"] as? Double)
                let padTop = try XCTUnwrap(m["padTop"] as? Double)
                let padSum = try XCTUnwrap(m["padSum"] as? Double)
                let innerPadTop = try XCTUnwrap(m["innerPadTop"] as? Double)
                let gap = try XCTUnwrap(m["gap"] as? Double)
                let heroH = try XCTUnwrap(m["heroH"] as? Double)

                if entry.preset == "dossier" {
                    XCTAssertEqual(innerPadTop, 0, accuracy: 0.5, "\(label) \(density) must keep spec bar flush at top")
                }
                if entry.preset == "standard" && entry.variant == nil {
                    XCTAssertEqual(innerPadTop, 0, accuracy: 0.5, "\(label) \(density) must scale .NB-header instead of adding padding to .NB-header-inner")
                }
                if entry.preset == "overlap" {
                    XCTAssertGreaterThanOrEqual(padTop, 16.0, "\(label) \(density) must keep paddingTop >= 16px so floating pill clears title")
                }
                heights.append(headerH)
                padSums.append(padSum)
                gaps.append(gap)
                heroHs.append(heroH)
            }

            for i in 0..<(densities.count - 1) {
                XCTAssertLessThan(heights[i], heights[i + 1],
                                  "\(label) header height must strictly increase: \(densities[i])=\(heights[i]) vs \(densities[i + 1])=\(heights[i + 1])")
                XCTAssertLessThan(padSums[i], padSums[i + 1],
                                  "\(label) vertical padding must strictly increase: \(densities[i])=\(padSums[i]) vs \(densities[i + 1])=\(padSums[i + 1])")
                if entry.expectHero {
                    XCTAssertLessThan(heroHs[i], heroHs[i + 1],
                                      "\(label) hero height must strictly increase: \(densities[i])=\(heroHs[i]) vs \(densities[i + 1])=\(heroHs[i + 1])")
                }
            }
            if entry.preset != "margin" || entry.width < 560 {
                XCTAssertLessThan(gaps[0], gaps[2], "\(label) inter-element spacing must grow from tight (\(gaps[0])) to comfortable (\(gaps[2]))")
                XCTAssertLessThan(gaps[2], gaps[4], "\(label) inter-element spacing must grow from comfortable (\(gaps[2])) to airy (\(gaps[4]))")
            }
        }

        // Story body rhythm: top padding, line-height, and paragraph margin-bottom must strictly increase
        // across all 5 densities AND compose cleanly with user Line Spacing (small vs large).
        ReaderAppearance.applyPreset(named: "standard", area: .detail)
        var storyPads: [Double] = []
        var storyLHs: [Double] = []
        var paraMBs: [Double] = []
        for density in densities {
            ReaderAppearance.set(density, for: "sd_spacing")
            _ = try await wideWebView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
            let raw = try await wideWebView.evaluateJavaScript(measureJS)
            let m = try XCTUnwrap(raw as? [String: Any])
            storyPads.append(try XCTUnwrap(m["storyPadTop"] as? Double))
            storyLHs.append(try XCTUnwrap(m["storyLH"] as? Double))
            paraMBs.append(try XCTUnwrap(m["paraMB"] as? Double))
        }
        for i in 0..<(densities.count - 1) {
            XCTAssertLessThan(storyPads[i], storyPads[i + 1], "Story body paddingTop must increase \(densities[i]) -> \(densities[i + 1])")
            XCTAssertLessThan(storyLHs[i], storyLHs[i + 1], "Story body line-height must increase \(densities[i]) -> \(densities[i + 1])")
            XCTAssertLessThan(paraMBs[i], paraMBs[i + 1], "Story paragraph margin-bottom must increase \(densities[i]) -> \(densities[i + 1])")
        }
        // Verify Density composes with Line Spacing (doesn't flatten NB-line-spacing-small == NB-line-spacing-large).
        ReaderAppearance.set("airy", for: "sd_spacing")
        _ = try await wideWebView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        _ = try await wideWebView.evaluateJavaScript("document.body.classList.remove('NB-line-spacing-large'); document.body.classList.add('NB-line-spacing-small');")
        let smallRaw = try await wideWebView.evaluateJavaScript(measureJS)
        let smallAiryLH = try XCTUnwrap((smallRaw as? [String: Any])?["storyLH"] as? Double)
        _ = try await wideWebView.evaluateJavaScript("document.body.classList.remove('NB-line-spacing-small'); document.body.classList.add('NB-line-spacing-large');")
        let largeRaw = try await wideWebView.evaluateJavaScript(measureJS)
        let largeAiryLH = try XCTUnwrap((largeRaw as? [String: Any])?["storyLH"] as? Double)
        XCTAssertLessThan(smallAiryLH, largeAiryLH, "Story Detail Density must compose with Line Spacing instead of overriding it")
    }

    @MainActor
    private func loadHeader(width: CGFloat = 390, siteColor: String? = nil, withLeadImage: Bool = false) async throws -> WKWebView {
        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.isRiverView = true
        var feed: [String: Any] = ["id": "42", "feed_title": "Example"]
        if let siteColor { feed["favicon_color"] = siteColor }
        app.dictFeeds = ["42": feed]
        let page = StoryDetailViewController()
        page.appDelegate = app
        var story: [String: Any] = [
            "story_hash": "42:abc", "story_feed_id": 42, "story_title": "A story headline for density checks", "story_timestamp": 1_800_000_000,
            "story_permalink": "https://example.com/story", "story_tags": ["Swift", "iOS"], "story_authors": "Jo",
        ]
        if withLeadImage {
            story["image_urls"] = ["https://example.com/lead.jpg"]
            story["story_content"] = "<p><img src=\"https://example.com/lead.jpg\"></p><p>First paragraph of the story body.</p><p>Second paragraph of the story body.</p>"
        }
        page.activeStory = NSMutableDictionary(dictionary: story)
        let header = try XCTUnwrap(page.getHeader())
        let cssURL = try XCTUnwrap(Bundle.main.url(forResource: "storyDetailView", withExtension: "css"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)

        let webView = WKWebView(frame: CGRect(x: 0, y: 0, width: width, height: 900))
        let navDelegate = HeaderCSSNavigationDelegate()
        webView.navigationDelegate = navDelegate
        let bodyClass = width >= 560 ? "NB-ipad-wide" : "NB-iphone"
        let html = """
        <!DOCTYPE html>
        <html>
        <head><style>\(css)</style></head>
        <body id="story_pane" class="\(bodyClass) NB-river NB-line-spacing-medium \(ReaderAppearance.storyBodyClasses)">
          <div id="NB-header-container">\(header)</div>
          <div id="NB-story" class="NB-story"><p>First paragraph of the story body.</p><p>Second paragraph of the story body.</p></div>
        </body>
        </html>
        """
        let loaded = expectation(description: "Story CSS loaded in WKWebView")
        navDelegate.onFinish = { loaded.fulfill() }
        webView.loadHTMLString(html, baseURL: nil)
        await fulfillment(of: [loaded], timeout: SimulatorTestTiming.realWorkTimeout)
        return webView
    }

    // storyDetailView.css: body.NB-sd-showtags-off must beat body[class*="NB-sd-tags-"] and inline tag
    // rules so turning Tags off hides tags in Band and every other preset.
    @MainActor
    func test_bandPresetHidesTagsWhenShowTagsIsOff() async throws {
        ReaderAppearance.applyPreset(named: "band", area: .detail)
        ReaderAppearance.set("off", for: "sd_showtags")
        let webView = try await loadHeader()

        let bandLineDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-story-tags')).display"
        ) as? String
        XCTAssertEqual(bandLineDisplay, "none",
                       "Band with sd_showtags=off must hide .NB-story-tags instead of letting NB-sd-tags-* restore display:flex")

        // Inline tag placement (NB-sd-tagsat-inline) also sets display:contents with higher specificity.
        ReaderAppearance.set("inline", for: "sd_tagsat")
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let bandInlineDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-story-tags')).display"
        ) as? String
        XCTAssertEqual(bandInlineDisplay, "none",
                       "Band with sd_showtags=off and sd_tagsat=inline must still hide .NB-story-tags")

        // Turning Tags back on restores visibility.
        ReaderAppearance.set("on", for: "sd_showtags")
        ReaderAppearance.set("line", for: "sd_tagsat")
        _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
        let restoredDisplay = try await webView.evaluateJavaScript(
            "getComputedStyle(document.querySelector('.NB-story-tags')).display"
        ) as? String
        XCTAssertEqual(restoredDisplay, "flex",
                       "Turning sd_showtags back on must show .NB-story-tags again")
    }

    private func findLabel(in view: UIView, id: String) -> UILabel? {
        if let label = view as? UILabel, label.accessibilityIdentifier == id { return label }
        for subview in view.subviews {
            if let found = findLabel(in: subview, id: id) { return found }
        }
        return nil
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
        XCTAssertTrue(header.contains("data-lead-candidates="), header)
        XCTAssertFalse(header.contains("url(&quot;http://example.com/lead.jpg"), header)
    }

    func test_storyHeaderLeadCandidatesPreserveOrderDeduplicateAndUpgradeSecureURLs() {
        let story: [String: Any] = [
            "image_urls": [
                "javascript:alert(1)",
                "http://example.com/tiny.jpg",
                "https://secure.example/tiny",
                "https://example.com/hero.jpg",
                "https://example.com/hero.jpg",
            ],
            "secure_image_urls": [
                "http://example.com/tiny.jpg": "https://secure.example/tiny",
            ],
        ]
        let candidates = StoryHeaderLayout.leadImageCandidates(story: story)
        XCTAssertEqual(candidates.map(\.drawn), ["https://secure.example/tiny", "https://example.com/hero.jpg"])
        XCTAssertEqual(candidates.map(\.named), ["http://example.com/tiny.jpg", "https://example.com/hero.jpg"])
    }
}

/// ReaderAppearanceTests.swift: drawing regressions for Dateline's clock toggle (#17) and Large's two-line names (#18).
@MainActor final class Test_ReaderLayoutDrawing: XCTestCase {
    private let keys = ["st_row", "st_variant", "st_title", "st_size", "st_time", "st_siteicon", "st_site", "st_author", "st_place", "st_order", "st_dot", "st_bar",
                        "st_meta", "st_mcolor", "st_mweight", "st_msize", "st_read", "st_image", "st_psize",
                        "story_list_preview_images_size", "story_list_preview_text_size", "story_title_spacing",
                        "fl_list", "fl_variant", "fl_lines", "fl_counts", "fl_favicons", "fl_foldericons",
                        "fl_folders", "fl_ssize", "fl_scolor", "fl_sweight", "fl_fsize", "fl_fcolor", "fl_fweight",
                        "fl_csize", "fl_ccolor", "fl_cweight", "feed_list_spacing"]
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

    func test_fadingAReadBylineKeepsItsTonesDistinctAndVisiblyDimsReadText() {
        let ground = ReaderAppearance.luminance(ThemeManager.shared.storyListBackgroundColor) + 0.05
        // Unread tones stay WCAG AA readable (>= 4.5) and strictly ordered from lighter -> black.
        let unreadContrasts = ["lighter", "light", "gray", "dark", "black"].map { tone -> CGFloat in
            ReaderAppearance.set(tone, for: "st_mcolor")
            let color = ReaderAppearance.storyColor("st_mcolor", read: false)
            let ink = ReaderAppearance.luminance(color) + 0.05
            return max(ink, ground) / min(ink, ground)
        }
        XCTAssertGreaterThanOrEqual(unreadContrasts[0], 4.5, "Unread tones must remain crisp")
        XCTAssertTrue(zip(unreadContrasts, unreadContrasts.dropFirst()).allSatisfy(<), "Unread tones must stay ordered")

        // Read tones step visibly downward across weight -> soft -> fade -> dim -> ghost while keeping tones distinct.
        var previous: [CGFloat]?
        var titleContrastsByStyle: [String: CGFloat] = [:]
        for style in ["weight", "soft", "fade", "dim", "ghost"] {
            ReaderAppearance.set(style, for: "st_read")
            let contrasts = ["lighter", "light", "gray", "dark", "black"].map { tone -> CGFloat in
                ReaderAppearance.set(tone, for: "st_mcolor")
                let color = ReaderAppearance.storyColor("st_mcolor", read: true)
                let ink = ReaderAppearance.luminance(color) + 0.05
                return max(ink, ground) / min(ink, ground)
            }
            let minContrast: CGFloat = style == "ghost" ? 1.1 : 1.2
            XCTAssertGreaterThanOrEqual(contrasts[0], minContrast, "\(style) faintest read tone should stay visible")
            XCTAssertTrue(zip(contrasts, contrasts.dropFirst()).allSatisfy(<), style)
            if let previous {
                XCTAssertTrue(zip(contrasts, previous).allSatisfy(<), "\(style) must dim below previous read style")
            }
            titleContrastsByStyle[style] = contrasts.last
            previous = contrasts
        }
        XCTAssertLessThan(titleContrastsByStyle["ghost"] ?? 99, 3.0, "Ghost read headlines must visibly fade, not stay near-black")
        XCTAssertLessThan(titleContrastsByStyle["dim"] ?? 99, (titleContrastsByStyle["weight"] ?? 0) * 0.5,
                          "Default Dim read headlines must drop noticeably below Full read contrast")
        XCTAssertLessThan(titleContrastsByStyle["fade"] ?? 99, (titleContrastsByStyle["weight"] ?? 0) * 0.5,
                          "Faded read headlines must drop noticeably below Full read contrast")
    }

    func test_fixedAndEmptyBylinesSuspendTheReadersPositionChoice() {
        ReaderAppearance.set("between", for: "st_place")
        ReaderAppearance.set("timeline", for: "st_row")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: true), "above")

        ReaderAppearance.set("standard", for: "st_row")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: true), "between")

        for key in ["st_site", "st_time", "st_author"] { ReaderAppearance.set("off", for: key) }
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: true), "between",
                       "st_siteicon alone still shows the favicon in the byline")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: false), "between",
                       "st_siteicon shows the favicon in single-feed bylines too")
        ReaderAppearance.set("off", for: "st_siteicon")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: true), "")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: false), "")
        ReaderAppearance.set("on", for: "st_author")
        XCTAssertEqual(ReaderAppearance.storyMetaPlace(river: true), "between")
    }

    func test_splitBylineDrawsSiteAboveAndDateAuthorBelowWithCustomizableOrder() {
        let savedAreaOverride = ReaderAppearance.activeTitlesAreaOverride
        defer { ReaderAppearance.activeTitlesAreaOverride = savedAreaOverride }
        ReaderAppearance.activeTitlesAreaOverride = .titles

        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.set("split", for: "st_place")
        ReaderAppearance.set("on", for: "st_siteicon")
        ReaderAppearance.set("on", for: "st_site")
        ReaderAppearance.set("on", for: "st_author")
        ReaderAppearance.set("on", for: "st_time")
        ReaderAppearance.set("author-date", for: "st_order")

        // Use a bright green site favicon so we can verify it renders in the top band for river Split,
        // and in the bottom band (not top) for single-feed Split.
        let greenIcon = UIColor(red: 0.05, green: 0.85, blue: 0.15, alpha: 1)
        let riverAuthorDate = renderStoryRow(icon: greenIcon, river: true).image
        let topBand = CGRect(x: 20, y: 0, width: 280, height: 30)
        let bottomBand = CGRect(x: 20, y: 38, width: 280, height: 34)

        func greenPixelCount(in image: UIImage, rect: CGRect) -> Int {
            guard let cg = image.cgImage else { return 0 }
            let w = cg.width, h = cg.height
            var buf = [UInt8](repeating: 0, count: w * h * 4)
            guard let ctx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return 0 }
            ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            var count = 0
            let minX = max(0, Int(rect.minX)), maxX = min(w, Int(rect.maxX))
            let minY = max(0, Int(rect.minY)), maxY = min(h, Int(rect.maxY))
            for y in minY..<maxY {
                for x in minX..<maxX {
                    let i = (y * w + x) * 4
                    if Int(buf[i + 1]) > 140 && Int(buf[i]) < 90 && Int(buf[i + 2]) < 90 { count += 1 }
                }
            }
            return count
        }

        func bandBytes(in image: UIImage, rect: CGRect) -> [UInt8] {
            guard let cg = image.cgImage else { return [] }
            let w = cg.width, h = cg.height
            var buf = [UInt8](repeating: 0, count: w * h * 4)
            guard let ctx = CGContext(data: &buf, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return [] }
            ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            var out: [UInt8] = []
            let minX = max(0, Int(rect.minX)), maxX = min(w, Int(rect.maxX))
            let minY = max(0, Int(rect.minY)), maxY = min(h, Int(rect.maxY))
            out.reserveCapacity((maxY - minY) * (maxX - minX) * 4)
            for y in minY..<maxY {
                let start = (y * w + minX) * 4
                let end = (y * w + maxX) * 4
                out.append(contentsOf: buf[start..<end])
            }
            return out
        }

        // River Split: favicon is in the top band (with site title) and NOT duplicated in the bottom band.
        XCTAssertGreaterThan(greenPixelCount(in: riverAuthorDate, rect: topBand), 50,
                             "Split river row must draw the site favicon in the top band above the title")
        XCTAssertEqual(greenPixelCount(in: riverAuthorDate, rect: bottomBand), 0,
                       "Split river row must not duplicate the site favicon in the bottom author/date band")

        // Flipping Order to Date · Author visibly changes the bottom band without altering the top site band.
        ReaderAppearance.set("date-author", for: "st_order")
        let riverDateAuthor = renderStoryRow(icon: greenIcon, river: true).image
        XCTAssertEqual(bandBytes(in: riverAuthorDate, rect: topBand), bandBytes(in: riverDateAuthor, rect: topBand),
                       "Changing byline order must keep the top site band identical in Split mode")
        XCTAssertNotEqual(bandBytes(in: riverAuthorDate, rect: bottomBand), bandBytes(in: riverDateAuthor, rect: bottomBand),
                          "Changing byline order between Author · Date and Date · Author must update the bottom band")

        // Single-feed Split: NO top header band; favicon + date/author render cleanly in the bottom band.
        let singleFeedSplit = renderStoryRow(icon: greenIcon, river: false).image
        XCTAssertEqual(greenPixelCount(in: singleFeedSplit, rect: topBand), 0,
                       "Split single-feed row must not render a top site header band")
        XCTAssertGreaterThan(greenPixelCount(in: singleFeedSplit, rect: bottomBand), 50,
                             "Split single-feed row must place favicon with Date/Author in the bottom band")
    }

    private func renderStoryRow(icon: UIColor? = nil, timestamp: Int = 1_800_000_000, domain: String = "",
                                briefing: Bool = false, river: Bool? = nil, score: Int32 = 0,
                                isRead: Bool = false, siteColor: UIColor = .systemBlue,
                                tags: [String] = []) -> (image: UIImage, leading: Int) {
        let size = CGSize(width: 340, height: 72)
        let cell = FeedDetailTableCell(style: .default, reuseIdentifier: "StoryCell")
        cell.frame = CGRect(origin: .zero, size: size)
        cell.storyTitle = "News headline"
        cell.storyAuthor = "Reporter"
        cell.storyTimestamp = timestamp
        cell.siteTitle = "Example"
        cell.siteDomain = domain
        cell.feedColorBar = .systemTeal
        cell.feedColorBarTopBorder = siteColor
        cell.storyScore = score
        if !briefing { cell.storyTextLayoutCache = StoryTextLayoutCache() }
        cell.isRead = isRead
        let isRiver = river ?? (icon != nil)
        cell.isRiverOrSocial = isRiver
        let storyDict: NSDictionary = tags.isEmpty ? [:] : ["story_tags": tags]
        if isRiver || !tags.isEmpty {
            cell.storyKicker = StoryRowLayout.kicker(story: storyDict, siteTitle: cell.siteTitle, river: isRiver)
            cell.storyKickerIsSite = StoryRowLayout.kickerIsSite(story: storyDict)
        }
        if let icon {
            cell.siteFavicon = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16)).image { ctx in
                icon.setFill()
                ctx.fill(CGRect(x: 0, y: 0, width: 16, height: 16))
            }
        }
        cell.layoutIfNeeded()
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
        return (image, Int(StoryRowLayout.leadingWidth(fontSize: fontSize)))
    }

    private func matchingPixelCount(in image: UIImage, rect: CGRect,
                                    where predicate: (Int, Int, Int) -> Bool) -> Int {
        let (bytes, width, height) = rgbaPixels(from: image)
        guard width > 0, height > 0 else { return 0 }
        let minX = max(0, Int(rect.minX)), maxX = min(width, Int(rect.maxX))
        let minY = max(0, Int(rect.minY)), maxY = min(height, Int(rect.maxY))
        var count = 0
        for y in minY..<maxY {
            for x in minX..<maxX {
                let offset = (y * width + x) * 4
                if predicate(Int(bytes[offset]), Int(bytes[offset + 1]), Int(bytes[offset + 2])) {
                    count += 1
                }
            }
        }
        return count
    }

    func test_inboxListRowDrawsNewsBlurIndicatorIconsInsteadOfBlueDot() {
        ReaderAppearance.applyPreset(named: "inbox", area: .titles)
        ReaderAppearance.set("on", for: "st_dot")
        ReaderAppearance.set("none", for: "st_bar")
        ReaderAppearance.set("off", for: "st_siteicon")

        let indicatorRect = CGRect(x: 12, y: 4, width: 18, height: 40)
        let neutral = renderStoryRow(score: 0, siteColor: .systemOrange).image
        let focus = renderStoryRow(score: 1, siteColor: .systemOrange).image
        let hidden = renderStoryRow(score: -1, siteColor: .systemOrange).image

        ReaderAppearance.set("off", for: "st_dot")
        let dotOff = renderStoryRow(score: 0, siteColor: .systemOrange).image

        XCTAssertNotEqual(neutral.pngData(), dotOff.pngData(),
                          "Inbox with st_dot=on must draw the unread indicator")
        XCTAssertGreaterThan(nonBackgroundInkCount(in: neutral, rect: indicatorRect), 10,
                             "Inbox neutral row must render indicator-unread pixels")
        let bluePixels = matchingPixelCount(in: neutral, rect: indicatorRect) { r, g, b in
            b > r + 40 && b > g + 20
        }
        XCTAssertEqual(bluePixels, 0,
                       "Inbox neutral row must render NewsBlur's indicator-unread icon, not a blue mail dot")

        let focusGreenPixels = matchingPixelCount(in: focus, rect: indicatorRect) { r, g, b in
            g > r + 15 && g > b + 15
        }
        XCTAssertGreaterThan(focusGreenPixels, 10,
                             "Inbox focus row must render green indicator-focus icon")

        let hiddenRedPixels = matchingPixelCount(in: hidden, rect: indicatorRect) { r, g, b in
            r > g + 35 && r > b + 35
        }
        XCTAssertGreaterThan(hiddenRedPixels, 10,
                             "Inbox hidden row must render red indicator-hidden icon")
        XCTAssertNotEqual(neutral.pngData(), focus.pngData())
        XCTAssertNotEqual(neutral.pngData(), hidden.pngData())
        XCTAssertNotEqual(focus.pngData(), hidden.pngData())
    }

    func test_wireListRowKeepsSiteColorDotForNeutralAndDrawsNewsBlurIconsForFocusAndHidden() {
        ReaderAppearance.applyPreset(named: "wire", area: .titles)
        ReaderAppearance.set("on", for: "st_dot")
        ReaderAppearance.set("off", for: "st_siteicon")
        ReaderAppearance.set("off", for: "st_site")
        ReaderAppearance.set("off", for: "st_time")

        let indicatorRect = CGRect(x: 8, y: 20, width: 18, height: 32)
        let blueSite = UIColor(red: 0x22 / 255.0, green: 0x55 / 255.0, blue: 0xEE / 255.0, alpha: 1)
        let orangeSite = UIColor(red: 0xEE / 255.0, green: 0x66 / 255.0, blue: 0x11 / 255.0, alpha: 1)

        // Neutral Wire rows keep their site-colored dot.
        let neutralBlue = renderStoryRow(score: 0, siteColor: blueSite).image
        let neutralOrange = renderStoryRow(score: 0, siteColor: orangeSite).image
        let neutralBluePixels = matchingPixelCount(in: neutralBlue, rect: indicatorRect) { r, g, b in
            b > r + 50 && b > g + 25
        }
        XCTAssertGreaterThan(neutralBluePixels, 10,
                             "Wire neutral row must keep its site-colored dot")
        XCTAssertNotEqual(neutralBlue.pngData(), neutralOrange.pngData(),
                          "Wire neutral dot must reflect siteColor")

        // Focus and hidden Wire rows draw NewsBlur's real indicator-focus / indicator-hidden icons
        // instead of siteColor, and fade when read.
        let focusBlueSite = renderStoryRow(score: 1, siteColor: blueSite).image
        let focusOrangeSite = renderStoryRow(score: 1, siteColor: orangeSite).image
        let focusRead = renderStoryRow(score: 1, isRead: true, siteColor: blueSite).image
        let focusGreenPixels = matchingPixelCount(in: focusBlueSite, rect: indicatorRect) { r, g, b in
            g > r + 15 && g > b + 15
        }
        XCTAssertGreaterThan(focusGreenPixels, 10,
                             "Wire focus row must draw green indicator-focus icon")
        XCTAssertEqual(focusBlueSite.pngData(), focusOrangeSite.pngData(),
                       "Wire focus icon must not be replaced by siteColor")
        XCTAssertNotEqual(focusBlueSite.pngData(), focusRead.pngData(),
                          "Wire focus icon must dim when read")

        let hiddenBlueSite = renderStoryRow(score: -1, siteColor: blueSite).image
        let hiddenOrangeSite = renderStoryRow(score: -1, siteColor: orangeSite).image
        let hiddenRead = renderStoryRow(score: -1, isRead: true, siteColor: blueSite).image
        let hiddenRedPixels = matchingPixelCount(in: hiddenBlueSite, rect: indicatorRect) { r, g, b in
            r > g + 35 && r > b + 35
        }
        XCTAssertGreaterThan(hiddenRedPixels, 10,
                             "Wire hidden row must draw red indicator-hidden icon")
        XCTAssertEqual(hiddenBlueSite.pngData(), hiddenOrangeSite.pngData(),
                       "Wire hidden icon must not be replaced by siteColor")
        XCTAssertNotEqual(hiddenBlueSite.pngData(), hiddenRead.pngData(),
                          "Wire hidden icon must dim when read")
    }

    func test_terminalKeepsTheInlineTimeVisibleAfterALongDomain() {
        ReaderAppearance.set("terminal", for: "st_row")
        ReaderAppearance.set("quiet", for: "st_meta")
        ReaderAppearance.set("xl", for: "st_msize")
        ReaderAppearance.set("on", for: "st_site")
        ReaderAppearance.set("on", for: "st_author")
        func row(_ timestamp: Int) -> Data? {
            renderStoryRow(icon: .green, timestamp: timestamp, domain: "neighborhood-news.seattle.example").image.pngData()
        }

        ReaderAppearance.set("on", for: "st_time")
        XCTAssertNotEqual(row(1_800_000_000), row(1_800_003_600))
        ReaderAppearance.set("off", for: "st_time")
        XCTAssertEqual(row(1_800_000_000), row(1_800_003_600))
    }

    func test_briefingKeepsTheSiteAndTimeInlineWhenListRowsMoveThemElsewhere() {
        ReaderAppearance.set("off", for: "st_author")
        ReaderAppearance.set("site", for: "st_meta")
        for (layout, site, time) in [("dateline", "on", "on"), ("dateline", "off", "on"), ("front", "on", "off")] {
            ReaderAppearance.set(site, for: "st_site")
            ReaderAppearance.set(time, for: "st_time")
            ReaderAppearance.set("standard", for: "st_row")
            let standard = renderStoryRow(icon: .systemGreen, briefing: true)
            let height = ReaderAppearance.storyRowHeightAdjustment(river: true)
            ReaderAppearance.set(layout, for: "st_row")
            let briefing = renderStoryRow(icon: .systemGreen, briefing: true)
            XCTAssertEqual(briefing.image.pngData(), standard.image.pngData(), layout)
            XCTAssertEqual(ReaderAppearance.storyRowHeightAdjustment(river: true, layoutActive: false), height)
        }
    }

    func test_siteEmblemsLeaveNoIconOrEmptyColumnWhenSiteIsOff() {
        for layout in ["timeline", "block"] {
            ReaderAppearance.applyPreset(named: layout, area: .titles)
            XCTAssertEqual(ReaderAppearance.value("st_siteicon"), "on", layout)
            XCTAssertEqual(ReaderAppearance.value("st_site"), "off", layout)
            let visible = renderStoryRow(icon: .red)
            XCTAssertNotEqual(visible.image.pngData(), renderStoryRow(icon: .green).image.pngData(), layout)

            ReaderAppearance.set("off", for: "st_siteicon")
            let hidden = renderStoryRow(icon: .red)
            XCTAssertEqual(hidden.image.pngData(), renderStoryRow(icon: .green).image.pngData(), layout)
            XCTAssertLessThan(hidden.leading, visible.leading, layout)
        }
    }

    func test_wireDrawsSiteFaviconWhenSiteIsOnAndHidesItWhenOff() {
        ReaderAppearance.applyPreset(named: "wire", area: .titles)
        XCTAssertEqual(ReaderAppearance.value("st_siteicon"), "on")
        XCTAssertEqual(ReaderAppearance.value("st_site"), "off")
        XCTAssertFalse(StoryRowLayout.hidesBylineFavicon)
        XCTAssertNotEqual(renderStoryRow(icon: .red).image.pngData(),
                          renderStoryRow(icon: .green).image.pngData())

        ReaderAppearance.set("off", for: "st_siteicon")
        XCTAssertEqual(renderStoryRow(icon: .red).image.pngData(),
                       renderStoryRow(icon: .green).image.pngData())
    }

    func test_listRowsRenderAllFourSiteIconAndSiteNameStatesAndSingleFeedFavicon() {
        // River mode: all 4 combinations of (st_siteicon, st_site) must produce 4 distinct renders across
        // Standard, Wire, Block (edge emblem + slim-stripe), Timeline, Chip, and Gazette Front Page.
        let styles: [(String, String)] = [
            ("standard", "default"),
            ("wire", "default"),
            ("block", "default"),
            ("block", "slim-stripe"),
            ("timeline", "default"),
            ("chip", "default"),
            ("gazette", "front-page"),
        ]
        for (style, variant) in styles {
            ReaderAppearance.applyStyle(named: style, area: .titles, variantId: variant)
            var renders: [String: Data?] = [:]
            for iconState in ["on", "off"] {
                for nameState in ["on", "off"] {
                    ReaderAppearance.set(iconState, for: "st_siteicon")
                    ReaderAppearance.set(nameState, for: "st_site")
                    let red = renderStoryRow(icon: .red, river: true).image.pngData()
                    let green = renderStoryRow(icon: .green, river: true).image.pngData()
                    if iconState == "on" {
                        XCTAssertNotEqual(red, green, "\(style):\(variant) (\(iconState),\(nameState)) must draw favicon")
                    } else {
                        XCTAssertEqual(red, green, "\(style):\(variant) (\(iconState),\(nameState)) must hide favicon")
                    }
                    renders["\(iconState)-\(nameState)"] = red
                }
            }
            let uniqueRenders = Set(renders.values.compactMap { $0 })
            XCTAssertEqual(uniqueRenders.count, 4,
                           "\(style):\(variant) must visibly distinguish all 4 (st_siteicon, st_site) combinations")
        }

        // Single-feed mode: st_siteicon controls the favicon cleanly while st_site has no effect.
        for (style, variant) in [("standard", "default"), ("wire", "default"), ("block", "default"), ("block", "slim-stripe"), ("timeline", "default")] {
            ReaderAppearance.applyStyle(named: style, area: .titles, variantId: variant)
            ReaderAppearance.set("on", for: "st_siteicon")
            ReaderAppearance.set("off", for: "st_site")
            let iconOnNameOffRed = renderStoryRow(icon: .red, river: false).image.pngData()
            let iconOnNameOffGreen = renderStoryRow(icon: .green, river: false).image.pngData()
            XCTAssertNotEqual(iconOnNameOffRed, iconOnNameOffGreen,
                              "\(style):\(variant) single-feed with st_siteicon=on must draw favicon")

            ReaderAppearance.set("on", for: "st_site")
            let iconOnNameOnRed = renderStoryRow(icon: .red, river: false).image.pngData()
            XCTAssertEqual(iconOnNameOffRed, iconOnNameOnRed,
                           "\(style):\(variant) single-feed must not show site name when st_site=on")

            ReaderAppearance.set("off", for: "st_siteicon")
            let iconOffRed = renderStoryRow(icon: .red, river: false).image.pngData()
            let iconOffGreen = renderStoryRow(icon: .green, river: false).image.pngData()
            XCTAssertEqual(iconOffRed, iconOffGreen,
                           "\(style):\(variant) single-feed with st_siteicon=off must hide favicon")
            XCTAssertNotEqual(iconOnNameOffRed, iconOffRed,
                              "\(style):\(variant) single-feed must visibly change when st_siteicon flips")
        }
    }

    func test_everyStoryTitleStyleDrawsSiteFaviconAndStandardVariantsSwitchFeedBars() {
        ReaderAppearance.set("on", for: "st_site")
        // Block: Slim stripe loses the edge emblem so it must draw the byline favicon,
        // and no non-emblem row layout should hide favicons.
        let stylesToVerify: [(String, String)] = [
            ("block", "slim-stripe"),
            ("inbox", "default"),
            ("terminal", "default"),
            ("chip", "default"),
            ("duplex", "default"),
            ("gazette", "front-page"),
        ]
        for (style, variant) in stylesToVerify {
            ReaderAppearance.applyStyle(named: style, area: .titles, variantId: variant)
            XCTAssertFalse(StoryRowLayout.hidesBylineFavicon, "\(style):\(variant) must not hide byline favicon")
            XCTAssertNotEqual(renderStoryRow(icon: .red).image.pngData(),
                              renderStoryRow(icon: .green).image.pngData(),
                              "\(style):\(variant) must draw the site favicon")
        }
        // Block default (Edge emblem) draws the favicon in its leading emblem instead of duplicating it in the byline.
        ReaderAppearance.applyStyle(named: "block", area: .titles, variantId: "default")
        XCTAssertTrue(StoryRowLayout.hidesBylineFavicon)

        // Standard's three variants select Inset bar, Full bar, and classic Two-tone feed bars.
        ReaderAppearance.applyStyle(named: "standard", area: .titles, variantId: "default")
        XCTAssertEqual(ReaderAppearance.value("st_bar"), "inset")
        let insetPng = renderStoryRow(icon: .blue).image.pngData()

        ReaderAppearance.applyStyle(named: "standard", area: .titles, variantId: "full-bar")
        XCTAssertEqual(ReaderAppearance.value("st_bar"), "bar")
        let fullPng = renderStoryRow(icon: .blue).image.pngData()

        ReaderAppearance.applyStyle(named: "standard", area: .titles, variantId: "two-tone")
        XCTAssertEqual(ReaderAppearance.value("st_bar"), "two-tone")
        let twoTonePng = renderStoryRow(icon: .blue).image.pngData()

        XCTAssertNotEqual(insetPng, fullPng)
        XCTAssertNotEqual(fullPng, twoTonePng)
        XCTAssertNotEqual(insetPng, twoTonePng)

        // Section variants (Square kicker vs Pill kicker) and Index variants (Default vs Mono bold) must visibly change the row.
        ReaderAppearance.applyStyle(named: "section", area: .titles, variantId: "default")
        let sectionSquarePng = renderStoryRow(icon: .blue, tags: ["Design"]).image.pngData()
        let sectionSiteSquarePng = renderStoryRow(icon: .blue, tags: []).image.pngData()
        ReaderAppearance.applyStyle(named: "section", area: .titles, variantId: "pill-kicker")
        XCTAssertTrue(StoryRowLayout.sectionIsPill)
        let sectionPillPng = renderStoryRow(icon: .blue, tags: ["Design"]).image.pngData()
        let sectionSitePillPng = renderStoryRow(icon: .blue, tags: []).image.pngData()
        XCTAssertNotEqual(sectionSquarePng, sectionPillPng, "Section Pill kicker must visibly differ from Square kicker for tagged stories")
        XCTAssertNotEqual(sectionSiteSquarePng, sectionSitePillPng, "Section Pill kicker must visibly differ from Square kicker for site kickers")

        ReaderAppearance.applyStyle(named: "index", area: .titles, variantId: "default")
        let indexDefaultPng = renderStoryRow(icon: .blue).image.pngData()
        ReaderAppearance.applyStyle(named: "index", area: .titles, variantId: "mono-bold")
        XCTAssertTrue(StoryRowLayout.indexIsMono)
        let indexMonoPng = renderStoryRow(icon: .blue).image.pngData()
        XCTAssertNotEqual(indexDefaultPng, indexMonoPng, "Index Mono bold variant must visibly differ from Default")
    }

    func test_unreadCountBadgesUseWhiteDigitsAndPreservePlainHues() {
        let focusGreen = UIColor(red: 0x6E / 255.0, green: 0xA7 / 255.0, blue: 0x4A / 255.0, alpha: 1)
        let savedBlue = UIColor(red: 0x11 / 255.0, green: 0x44 / 255.0, blue: 0x8B / 255.0, alpha: 1)
        let orangeSite = UIColor(red: 0xE6 / 255.0, green: 0x7E / 255.0, blue: 0x22 / 255.0, alpha: 1)
        let paleYellow = UIColor(red: 0xFE / 255.0, green: 0xF0 / 255.0, blue: 0x8A / 255.0, alpha: 1)

        XCTAssertEqual(FeedListLayout.countInk(badgeColor: focusGreen), .white)
        XCTAssertEqual(FeedListLayout.countInk(badgeColor: savedBlue), .white)
        XCTAssertEqual(FeedListLayout.countInk(badgeColor: orangeSite), .white)
        XCTAssertNotEqual(FeedListLayout.countInk(badgeColor: paleYellow), .white)

        let plainGreen = FeedListLayout.plainCountInk(color: UIColor(red: 0x4F / 255.0, green: 0x8A / 255.0, blue: 0x2C / 255.0, alpha: 1),
                                                      background: .white)
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        plainGreen.getRed(&r, green: &g, blue: &b, alpha: &a)
        XCTAssertGreaterThan(g, 0.45, "Plain focus count must stay green rather than darkening to black")
        XCTAssertGreaterThan(g, r + 0.15)

        // Full strength keeps classic white digits; lighter count strength switches to high-contrast ink.
        let lightNeutral = UIColor(red: 0xB3 / 255.0, green: 0xB6 / 255.0, blue: 0xAD / 255.0, alpha: 1)
        let darkNeutral = UIColor(red: 0x6C / 255.0, green: 0x6E / 255.0, blue: 0x69 / 255.0, alpha: 1)
        let blackNeutral = UIColor(red: 0x52 / 255.0, green: 0x55 / 255.0, blue: 0x50 / 255.0, alpha: 1)
        let themes: [(name: String, ground: UIColor, neutral: UIColor)] = [
            ("light", UIColor(red: 0xF7 / 255.0, green: 0xF8 / 255.0, blue: 0xF5 / 255.0, alpha: 1), lightNeutral),
            ("sepia", UIColor(red: 0xF8 / 255.0, green: 0xEC / 255.0, blue: 0xD8 / 255.0, alpha: 1), lightNeutral),
            ("dark", UIColor(red: 0x48 / 255.0, green: 0x48 / 255.0, blue: 0x4A / 255.0, alpha: 1), darkNeutral),
            ("black", .black, blackNeutral),
        ]
        ReaderAppearance.set("black", for: "fl_ccolor")
        XCTAssertEqual(FeedListLayout.badgeInk(badgeColor: FeedListLayout.countBadge(fillColor: lightNeutral, background: themes[0].ground),
                                               fullStrengthInk: .white), .white)
        ReaderAppearance.set("lighter", for: "fl_ccolor")
        for theme in themes {
            for fill in [theme.neutral, focusGreen, savedBlue] {
                let badge = FeedListLayout.countBadge(fillColor: fill, background: theme.ground)
                let ink = FeedListLayout.badgeInk(badgeColor: badge, fullStrengthInk: .white)
                var alpha: CGFloat = 1
                ink.getWhite(nil, alpha: &alpha)
                let composited = alpha < 0.99 ? ReaderAppearance.mix(badge, .black, amount: alpha) : ink
                let l1 = max(ReaderAppearance.luminance(composited), ReaderAppearance.luminance(badge))
                let l2 = min(ReaderAppearance.luminance(composited), ReaderAppearance.luminance(badge))
                let contrast = (l1 + 0.05) / (l2 + 0.05)
                XCTAssertGreaterThanOrEqual(contrast, 4.5, "Faded badge digits must remain readable in \(theme.name) at lighter count strength")
            }
        }
    }

    func test_datelineHidesClockWhenTimeIsOffWhileKeepingRailAndBead() throws {
        ReaderAppearance.set("dateline", for: "st_row")
        ReaderAppearance.set("off", for: "st_dot")
        ReaderAppearance.set("none", for: "st_bar")
        ReaderAppearance.set("on", for: "st_time")
        let withTime = renderStoryRow()
        ReaderAppearance.set("off", for: "st_time")
        let withoutTime = renderStoryRow()
        let railX = withoutTime.leading + 6
        let height = Int(withTime.image.size.height) - 8
        let clockRect = CGRect(x: 8, y: 4, width: withTime.leading - 12, height: height)
        let hiddenClockRect = CGRect(x: 2, y: 4, width: railX - 8, height: height)
        let railRect = CGRect(x: railX - 6, y: 4, width: 12, height: height)

        XCTAssertGreaterThan(nonBackgroundInkCount(in: withTime.image, rect: clockRect), 10,
                             "Dateline with st_time=on should draw clock ink in the leading column")
        XCTAssertEqual(nonBackgroundInkCount(in: withoutTime.image, rect: hiddenClockRect), 0,
                       "Dateline with st_time=off must not draw the clock")
        XCTAssertEqual(withoutTime.image.pngData(), renderStoryRow(timestamp: 0).image.pngData())
        XCTAssertLessThan(withoutTime.leading, withTime.leading)
        XCTAssertGreaterThan(nonBackgroundInkCount(in: withoutTime.image, rect: railRect), 20,
                             "Dateline with st_time=off must keep the rail and bead visible")
    }

    func test_switchingFeedLayoutsKeepsCountsVisibleAndRespectsLaterShapeChoices() {
        ReaderAppearance.set("round", for: "fl_counts")
        ReaderAppearance.set("dots", for: "fl_list")
        XCTAssertTrue(FeedListLayout.countsAreDots)
        ReaderAppearance.set("plain", for: "fl_counts")
        XCTAssertFalse(FeedListLayout.countsAreDots)

        ReaderAppearance.set("large", for: "fl_list")
        XCTAssertTrue(FeedListLayout.showsUnreadLine)
        ReaderAppearance.set("standard", for: "fl_list")
        XCTAssertNotEqual(ReaderAppearance.countsStyle, "hidden")

        ReaderAppearance.set("large", for: "fl_list")
        ReaderAppearance.set("plain", for: "fl_counts")
        ReaderAppearance.set("standard", for: "fl_list")
        XCTAssertEqual(ReaderAppearance.countsStyle, "plain")
    }

    func test_feedPresetsKeepFolderIconsOnExceptTerminalAndTerminalCanEnableBothIcons() throws {
        // Show row exposes Folder icons right after Site icons with the folder glyph.
        let showSetting = try XCTUnwrap(ReaderAppearance.groups(for: .feeds).first?.settings.first(where: { $0.key == "fl_show" }))
        XCTAssertEqual(showSetting.options.map(\.value), ["fl_favicons", "fl_foldericons", "fl_lines"])
        if #available(iOS 16.0, *) {
            XCTAssertEqual(ReaderAppearanceIcon.name(forSetting: "fl_foldericons"), "folder")
        }

        // Every feed preset except Terminal defaults fl_foldericons on (showing real folder icons, no disclosure).
        for preset in ReaderAppearance.presets(for: .feeds) {
            ReaderAppearance.applyPreset(named: preset.name, area: .feeds)
            if preset.name == "terminal" {
                XCTAssertEqual(ReaderAppearance.value("fl_foldericons"), "off")
                XCTAssertEqual(ReaderAppearance.value("fl_favicons"), "off")
                XCTAssertTrue(FeedListLayout.hidesFolderIcon)
                XCTAssertTrue(FeedListLayout.foldersUseDisclosure)
            } else {
                XCTAssertEqual(ReaderAppearance.value("fl_foldericons"), "on", "\(preset.name) must default fl_foldericons on")
                XCTAssertFalse(FeedListLayout.hidesFolderIcon, "\(preset.name) must show folder icons by default")
                XCTAssertFalse(FeedListLayout.foldersUseDisclosure, "\(preset.name) must draw real folder icons, not disclosure triangles")
            }
        }

        // Turning fl_foldericons off explicitly hides folder icons on non-terminal layouts (including Tree & Ledger).
        for presetName in ["standard", "tree", "ledger", "mail"] {
            ReaderAppearance.applyPreset(named: presetName, area: .feeds)
            ReaderAppearance.set("off", for: "fl_foldericons")
            XCTAssertTrue(FeedListLayout.hidesFolderIcon, "\(presetName) must hide folder icons when explicitly turned off")
            XCTAssertFalse(FeedListLayout.foldersUseDisclosure, "\(presetName) must not fall back to disclosure triangles")
            XCTAssertTrue(ReaderAppearance.isModified(for: .feeds))
        }

        // In Terminal, toggling fl_foldericons and fl_favicons on enables both cleanly and renders favicons on FeedTableCell.
        ReaderAppearance.applyPreset(named: "terminal", area: .feeds)
        XCTAssertTrue(FeedListLayout.hidesFolderIcon)
        XCTAssertTrue(FeedListLayout.foldersUseDisclosure)

        func renderTerminalFeedCell(faviconColor: UIColor) -> Data? {
            let size = CGSize(width: 280, height: 34)
            let app = NewsBlurAppDelegate()
            let cell = FeedTableCell(style: .default, reuseIdentifier: "TerminalFeedCell")
            cell.appDelegate = app
            cell.frame = CGRect(origin: .zero, size: size)
            cell.feedTitle = "Daring Fireball"
            cell.neutralCount = 3
            cell.feedFavicon = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16)).image { ctx in
                faviconColor.setFill()
                ctx.fill(CGRect(x: 0, y: 0, width: 16, height: 16))
            }
            cell.layoutIfNeeded()
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            return UIGraphicsImageRenderer(size: size, format: format).image { ctx in
                cell.layer.render(in: ctx.cgContext)
            }.pngData()
        }

        XCTAssertEqual(renderTerminalFeedCell(faviconColor: .systemRed),
                       renderTerminalFeedCell(faviconColor: .systemGreen),
                       "Terminal defaults fl_favicons off and should not draw site favicons")

        ReaderAppearance.set("on", for: "fl_foldericons")
        ReaderAppearance.set("on", for: "fl_favicons")
        XCTAssertFalse(FeedListLayout.hidesFolderIcon, "Turning fl_foldericons on in Terminal must show real folder icons")
        XCTAssertFalse(FeedListLayout.foldersUseDisclosure, "Turning fl_foldericons on in Terminal must replace disclosure arrows")
        XCTAssertNotEqual(renderTerminalFeedCell(faviconColor: .systemRed),
                          renderTerminalFeedCell(faviconColor: .systemGreen),
                          "Turning fl_favicons on in Terminal must draw site favicons")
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

    private func averageRGB(in image: UIImage, rect: CGRect) -> (r: Double, g: Double, b: Double) {
        let (bytes, width, height) = rgbaPixels(from: image)
        guard width > 0, height > 0 else { return (0, 0, 0) }
        let minX = max(0, Int(rect.minX)), maxX = min(width, Int(rect.maxX))
        let minY = max(0, Int(rect.minY)), maxY = min(height, Int(rect.maxY))
        var sr = 0.0, sg = 0.0, sb = 0.0
        var n = 0.0
        for y in minY..<maxY {
            for x in minX..<maxX {
                let offset = (y * width + x) * 4
                sr += Double(bytes[offset])
                sg += Double(bytes[offset + 1])
                sb += Double(bytes[offset + 2])
                n += 1
            }
        }
        guard n > 0 else { return (0, 0, 0) }
        return (sr / n, sg / n, sb / n)
    }

    private func rgbDistance(_ a: (r: Double, g: Double, b: Double),
                             _ b: (r: Double, g: Double, b: Double)) -> Double {
        let dr = a.r - b.r, dg = a.g - b.g, db = a.b - b.b
        return sqrt(dr * dr + dg * dg + db * db)
    }

    private func rgbTuple(from color: UIColor) -> (r: Double, g: Double, b: Double) {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        color.getRed(&r, green: &g, blue: &b, alpha: &a)
        return (Double(r) * 255.0, Double(g) * 255.0, Double(b) * 255.0)
    }

    // ReaderAppearanceTests.swift: read Cover stories must fade out toward the active theme background
    // color (white in Light, warm parchment in Sepia, medium gray in Medium, dark/black in Dark/Black)
    // across all 5 linear read steps rather than darkening toward charcoal.
    func test_coverReadStoriesFadeTowardThemeBackgroundColorInEveryTheme() {
        let defaults = UserDefaults.standard
        let tracked = ["st_row", "st_read", "st_title", "st_color", "st_mcolor",
                       "theme_style", "theme_light", "theme_dark"]
        var saved: [String: Any] = [:]
        for key in tracked {
            if let value = defaults.object(forKey: key) { saved[key] = value }
        }
        let originalTheme = ThemeManager.shared.theme
        defer {
            for key in tracked {
                if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
            if let originalTheme { ThemeManager.shared.theme = originalTheme }
        }

        // 1. Rendered FeedDetailTableCell in Cover layout must fade the ENTIRE card uniformly toward
        // the active theme list background color across all 4 themes and all 5 read steps (0.88 -> 0.12).
        let orderedSteps = ["weight", "soft", "fade", "dim", "ghost"]
        ReaderAppearance.set("cover", for: "st_row")
        let cardSampleRect = CGRect(x: 24, y: 12, width: 292, height: 48)
        for theme in [ThemeStyleLight, ThemeStyleSepia, ThemeStyleMedium, ThemeStyleDark] {
            ThemeManager.shared.theme = theme
            let target = rgbTuple(from: ThemeManager.shared.storyListBackgroundColor)
            ReaderAppearance.set("dim", for: "st_read")
            let unreadImg = renderStoryRow(isRead: false, siteColor: .systemBlue).image
            let unreadRGB = averageRGB(in: unreadImg, rect: cardSampleRect)
            let unreadDist = rgbDistance(unreadRGB, target)

            var prevDist = unreadDist
            for step in orderedSteps {
                ReaderAppearance.set(step, for: "st_read")
                let readImg = renderStoryRow(isRead: true, siteColor: .systemBlue).image
                let readRGB = averageRGB(in: readImg, rect: cardSampleRect)
                let readDist = rgbDistance(readRGB, target)
                XCTAssertLessThan(
                    readDist, prevDist,
                    "Cover read card in theme=\(theme) step=\(step) must move closer to theme color \(target): unread=\(unreadRGB) read=\(readRGB)"
                )
                if step == "dim" {
                    XCTAssertLessThan(
                        readDist, unreadDist * 0.40,
                        "Cover read card in theme=\(theme) dim must fade to ~30% of unread distance: unread=\(unreadRGB) read=\(readRGB)"
                    )
                }
                prevDist = readDist
            }
        }
    }

    // ReaderAppearanceTests.swift: in Block layout (both Edge Emblem and Slim Stripe), read stories must fade
    // BOTH the colored block AND the site favicon smoothly toward the theme background across Full -> Dim -> Ghost,
    // without a bright white tile bleeding through in Dark mode.
    func test_blockAndFaviconFadeTowardThemeBackgroundWhenRead() {
        let defaults = UserDefaults.standard
        let tracked = ["st_row", "st_variant", "st_read", "st_siteicon", "st_site", "st_dot",
                       "theme_style", "theme_light", "theme_dark"]
        var saved: [String: Any] = [:]
        for key in tracked {
            if let value = defaults.object(forKey: key) { saved[key] = value }
        }
        let originalTheme = ThemeManager.shared.theme
        defer {
            for key in tracked {
                if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
            if let originalTheme { ThemeManager.shared.theme = originalTheme }
        }

        let brightBlue = UIColor(red: 0.05, green: 0.42, blue: 0.98, alpha: 1.0)
        let brightRed = UIColor(red: 0.96, green: 0.08, blue: 0.08, alpha: 1.0)
        let steps = ["weight", "dim", "ghost"]
        let variants: [(id: String, blockRect: CGRect, faviconRect: CGRect)] = [
            // Edge Emblem: 40pt wide colored block at x=0..40, 22pt white tile centered at (20,36), 16pt favicon at (12..28, 28..44).
            ("default", CGRect(x: 4, y: 4, width: 32, height: 16), CGRect(x: 15, y: 31, width: 10, height: 10)),
            // Slim Stripe: 6pt wide stripe at x=0..6, byline favicon at (30..44, 44..58) with comfortable margin.
            ("slim-stripe", CGRect(x: 1, y: 12, width: 4, height: 48), CGRect(x: 33, y: 47, width: 8, height: 8)),
        ]

        for theme in [ThemeStyleLight, ThemeStyleDark] {
            ThemeManager.shared.theme = theme
            let target = rgbTuple(from: ThemeManager.shared.storyListBackgroundColor)

            for variant in variants {
                ReaderAppearance.applyStyle(named: "block", area: .titles, variantId: variant.id)
                ReaderAppearance.set("on", for: "st_siteicon")
                ReaderAppearance.set("off", for: "st_dot")
                ReaderAppearance.set("comfortable", for: ReaderAppearance.titleSpacingKey)

                let unreadImg = renderStoryRow(icon: brightRed, river: true, isRead: false, siteColor: brightBlue).image
                let unreadBlockDist = rgbDistance(averageRGB(in: unreadImg, rect: variant.blockRect), target)
                let unreadFaviconDist = rgbDistance(averageRGB(in: unreadImg, rect: variant.faviconRect), target)
                XCTAssertGreaterThan(unreadBlockDist, 80, "block:\(variant.id) \(theme) unread block must be vivid")
                XCTAssertGreaterThan(unreadFaviconDist, 80, "block:\(variant.id) \(theme) unread favicon must be vivid")

                var prevBlockDist = unreadBlockDist
                var prevFaviconDist = unreadFaviconDist
                for step in steps {
                    ReaderAppearance.set(step, for: "st_read")
                    let readImg = renderStoryRow(icon: brightRed, river: true, isRead: true, siteColor: brightBlue).image
                    let blockRGB = averageRGB(in: readImg, rect: variant.blockRect)
                    let faviconRGB = averageRGB(in: readImg, rect: variant.faviconRect)
                    let blockDist = rgbDistance(blockRGB, target)
                    let faviconDist = rgbDistance(faviconRGB, target)

                    XCTAssertLessThan(
                        blockDist, prevBlockDist,
                        "block:\(variant.id) \(theme) \(step) block must fade closer to theme background \(target): \(blockRGB)"
                    )
                    XCTAssertLessThan(
                        faviconDist, prevFaviconDist,
                        "block:\(variant.id) \(theme) \(step) favicon must fade closer to theme background \(target): \(faviconRGB)"
                    )
                    if step == "dim" {
                        // Single unified row transparency layer at readOpacity=0.30 composites block + tile + favicon
                        // together without a bright white tile bleeding through behind the favicon in Dark mode.
                        XCTAssertLessThan(
                            faviconDist, unreadFaviconDist * 0.40,
                            "block:\(variant.id) \(theme) dim favicon must fade to ~30% of unread contrast (got \(faviconDist) vs unread \(unreadFaviconDist), rgb=\(faviconRGB))"
                        )
                        XCTAssertLessThan(
                            blockDist, unreadBlockDist * 0.40,
                            "block:\(variant.id) \(theme) dim block must fade to ~30% of unread contrast (got \(blockDist) vs unread \(unreadBlockDist), rgb=\(blockRGB))"
                        )
                    }
                    prevBlockDist = blockDist
                    prevFaviconDist = faviconDist
                }
            }
        }
    }

    // ReaderAppearanceTests.swift: rendered Magazine & Grid read cards fade the ENTIRE composited card
    // uniformly toward the active theme canvas across all 5 read steps (0.88 -> 0.68 -> 0.48 -> 0.30 -> 0.12),
    // including Cover and Pull-Card, with zero per-element double-dimming or black veils.
    @MainActor
    func test_magazineAndGridReadCardsFadeWholeCardLinearlyAcrossAllThemes() throws {
        let defaults = UserDefaults.standard
        let tracked = ["sm_layout", "sm_variant", "sm_read", "sm_image", "sm_preview", "sg_card", "sg_read"]
        var saved: [String: Any] = [:]
        for key in tracked {
            if let value = defaults.object(forKey: key) { saved[key] = value }
        }
        defer {
            for key in tracked {
                if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        let testHash = "888888:mag-read-linear-photo"
        let cache = StoryCache()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let vividPhoto = UIGraphicsImageRenderer(size: CGSize(width: 240, height: 160), format: format).image { ctx in
            UIColor(red: 0.92, green: 0.24, blue: 0.16, alpha: 1.0).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 240, height: 160))
        }
        cache.appDelegate.cacheStoryImage(vividPhoto, forStoryHash: testHash)
        defer { cache.appDelegate.removeCachedStoryImage(forStoryHash: testHash) }

        func makeStory(isRead: Bool) -> Story {
            let feed = Feed(dictionary: [
                "id": "42",
                "feed_title": "Serious Eats",
                "feed_link": "https://seriouseats.com",
                "favicon_color": "d64526",
                "favicon_fade": "e57255",
            ])
            feed.name = "Serious Eats"
            feed.isRiverOrSocial = true
            let story = Story(index: 0, dictionary: ["story_hash": testHash, "story_tags": ["Food"]])
            story.hash = testHash
            story.feed = feed
            story.title = "Roast Chicken"
            story.shortContent = "Golden crispy skin with herbs."
            story.longContent = "Golden crispy skin with herbs and lemon."
            story.dateString = "2h"
            story.timestamp = 1_800_000_000
            story.isRead = isRead
            story.isReadAvailable = true
            return story
        }

        let cardSize = CGSize(width: 200, height: 220)
        let sampleRect = CGRect(x: 30, y: 24, width: 140, height: 60)
        let steps = ["weight", "soft", "fade", "dim", "ghost"]

        func render<V: View>(_ view: V) throws -> UIImage {
            let renderer = ImageRenderer(content: view)
            renderer.scale = 1
            return try XCTUnwrap(renderer.uiImage)
        }

        for kind in [StoryCardPalette.ThemeKind.light, .sepia, .dark, .black] {
            let palette = StoryCardPalette(kind: kind)

            // 1. Grid Standard & Cover fade the entire composited card linearly across all 5 steps.
            for cardStyle in ["standard", "cover", "glass", "poster"] {
                ReaderAppearance.applyPreset(named: cardStyle, area: .grid)
                let canvasUI = cardStyle == "borderless" ? palette.canvasUI : palette.gridCanvasUI
                let canvasTarget = rgbTuple(from: canvasUI)

                ReaderAppearance.set("dim", for: "sg_read")
                let unreadConfig = StoryGridConfig.current()
                let unreadImg = try render(
                    StyledGridStoryCard(story: makeStory(isRead: false), cache: cache, config: unreadConfig,
                                        palette: palette, ordinal: 1, isCompact: true)
                        .padding(6)
                        .frame(width: cardSize.width, height: cardSize.height)
                        .background(Color(canvasUI))
                )
                let unreadRGB = averageRGB(in: unreadImg, rect: sampleRect)
                let unreadDist = rgbDistance(unreadRGB, canvasTarget)
                var prevDist = unreadDist

                for step in steps {
                    ReaderAppearance.set(step, for: "sg_read")
                    let cfg = StoryGridConfig.current()
                    let readImg = try render(
                        StyledGridStoryCard(story: makeStory(isRead: true), cache: cache, config: cfg,
                                            palette: palette, ordinal: 1, isCompact: true)
                            .padding(6)
                            .frame(width: cardSize.width, height: cardSize.height)
                            .background(Color(canvasUI))
                    )
                    let rgb = averageRGB(in: readImg, rect: sampleRect)
                    let dist = rgbDistance(rgb, canvasTarget)
                    XCTAssertLessThan(dist, prevDist,
                                      "Grid \(cardStyle) \(kind)/\(step) must fade monotonically toward canvas \(canvasTarget): \(rgb)")
                    if step == "dim" {
                        XCTAssertLessThan(dist, unreadDist * 0.42,
                                          "Grid \(cardStyle) \(kind)/dim must fade to ~30% of unread contrast: \(rgb)")
                    }
                    if step == "ghost" {
                        XCTAssertLessThan(dist, unreadDist * 0.22,
                                          "Grid \(cardStyle) \(kind)/ghost must fade to ~12% of unread contrast: \(rgb)")
                    }
                    prevDist = dist
                }
            }

            // 2. Magazine Cover & Pull-Card rendered via FeedDetailMagazineContentView inside a real UIWindow
            // fade the entire card linearly toward the theme canvas (including the Pull-Card quote panel).
            let stubInteraction = MagazineReadTestInteractionStub()
            let magSize = CGSize(width: 390, height: 380)
            func snapshotMagazine(_ view: AnyView) -> UIImage {
                let host = UIHostingController(rootView: view)
                host.safeAreaRegions = []
                let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
                let window = scene.map { UIWindow(windowScene: $0) } ?? UIWindow(frame: CGRect(origin: .zero, size: magSize))
                window.frame = CGRect(origin: .zero, size: magSize)
                window.rootViewController = host
                window.makeKeyAndVisible()
                window.layoutIfNeeded()
                host.view.frame = window.bounds
                host.view.layoutIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.08))
                let img = UIGraphicsImageRenderer(size: magSize, format: format).image { _ in
                    window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
                }
                window.isHidden = true
                window.rootViewController = nil
                return img
            }

            for magStyle in ["cover", "pullcard"] {
                ReaderAppearance.applyPreset(named: magStyle, area: .magazine)
                let magCanvas = StoryMagazineLayout.canvasColor(for: StoryMagazineStyle(rawValue: magStyle) ?? .cover, palette: palette)
                let magCanvasUI = magStyle == "pullcard" ? palette.gridCanvasUI : palette.canvasUI
                let canvasTarget = rgbTuple(from: magCanvasUI)
                let magSample = CGRect(x: 80, y: 70, width: 200, height: 70)

                func renderMagazine(isRead: Bool, readStyle: String) -> UIImage {
                    ReaderAppearance.set(readStyle, for: "sm_read")
                    let magCache = StoryCache()
                    magCache.motionSession.stopEntrances()
                    magCache.before = [makeStory(isRead: isRead)]
                    magCache.after = []
                    let cfg = StoryMagazineConfig.current()
                    let view = AnyView(
                        GeometryReader { geo in
                            FeedDetailMagazineContentView(
                                interaction: stubInteraction,
                                cache: magCache,
                                config: cfg,
                                palette: palette,
                                reader: geo,
                                storyViewID: "storyViewID",
                                makeNewStoriesRow: { _ in EmptyView() },
                                makeStoryView: { EmptyView() },
                                makeLoadingView: { EmptyView() }
                            )
                        }
                        .frame(width: magSize.width, height: magSize.height)
                        .background(magCanvas)
                    )
                    return snapshotMagazine(view)
                }

                let unreadImg = renderMagazine(isRead: false, readStyle: "dim")
                let unreadRGB = averageRGB(in: unreadImg, rect: magSample)
                let unreadDist = rgbDistance(unreadRGB, canvasTarget)
                XCTAssertGreaterThan(unreadDist, 60, "Magazine \(magStyle) \(kind) unread photo must be vivid (got \(unreadRGB))")
                var prevDist = unreadDist
                for step in steps {
                    let readImg = renderMagazine(isRead: true, readStyle: step)
                    let rgb = averageRGB(in: readImg, rect: magSample)
                    let dist = rgbDistance(rgb, canvasTarget)
                    XCTAssertLessThan(dist, prevDist,
                                      "Magazine \(magStyle) \(kind)/\(step) must fade monotonically toward canvas \(canvasTarget): \(rgb)")
                    if step == "dim" {
                        XCTAssertLessThan(dist, unreadDist * 0.42,
                                          "Magazine \(magStyle) \(kind)/dim must fade to ~30% of unread contrast: \(rgb)")
                    }
                    if step == "ghost" {
                        XCTAssertLessThan(dist, unreadDist * 0.22,
                                          "Magazine \(magStyle) \(kind)/ghost must fade to ~12% of unread contrast: \(rgb)")
                    }
                    prevDist = dist
                }
            }
        }
    }
}

/// ReaderAppearanceTests.swift: independent Grid (`sg_*`) and Magazine (`sm_*`) preset families,
/// viewport preference preservation (`sg_cols`, `sg_height`), legacy fallback, spread chunking math,
/// and `Story` metadata helpers.
final class Test_GridAndMagazineAppearance: XCTestCase {
    private var trackedKeys: [String] {
        ReaderAppearance.presetKeys(for: .titles)
            + ReaderAppearance.presetKeys(for: .grid)
            + ReaderAppearance.presetKeys(for: .magazine)
            + ["sg_cols", "sg_height", "grid_columns", "grid_height"]
    }
    private var saved: [String: Any] = [:]
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        saved = [:]
        for key in trackedKeys {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        for key in trackedKeys {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle {
            group?.set(savedWidgetStyle, forKey: "widget:story_style")
        } else {
            group?.removeObject(forKey: "widget:story_style")
        }
        super.tearDown()
    }

    func test_topLevelTabsStayThreeAndPreserveLegacyAreaRawValues() {
        XCTAssertEqual(ReaderAppearanceArea.feeds.rawValue, 0)
        XCTAssertEqual(ReaderAppearanceArea.titles.rawValue, 1)
        XCTAssertEqual(ReaderAppearanceArea.detail.rawValue, 2)
        XCTAssertEqual(ReaderAppearanceArea.magazine.rawValue, 3)
        XCTAssertEqual(ReaderAppearanceArea.grid.rawValue, 4)
        XCTAssertEqual(ReaderAppearanceArea.topLevelAreas, [.feeds, .titles, .detail])
        XCTAssertEqual(ReaderAppearanceArea.magazine.topLevelArea, .titles)
        XCTAssertEqual(ReaderAppearanceArea.grid.topLevelArea, .titles)
        XCTAssertTrue(ReaderAppearanceArea.magazine.isStoryTitles)
        XCTAssertTrue(ReaderAppearanceArea.grid.isStoryTitles)
        XCTAssertFalse(ReaderAppearanceArea.feeds.isStoryTitles)
        XCTAssertFalse(ReaderAppearanceArea.detail.isStoryTitles)
    }

    func test_allGridAndMagazineStylesAreListedInFamiliesAndRoundTripUniquely() {
        for (area, expectedCount) in [(ReaderAppearanceArea.grid, 15), (ReaderAppearanceArea.magazine, 16)] {
            let presets = ReaderAppearance.presets(for: area)
            XCTAssertEqual(presets.count, expectedCount, "Expected \(expectedCount) styles for \(area)")
            let families = ReaderAppearance.presetFamilies(for: area)
            XCTAssertEqual(families.count, 5, "Expected 5 style families for \(area)")
            let listed = families.flatMap { $0.presets.map(\.name) }
            XCTAssertEqual(listed.sorted(), presets.map(\.name).sorted(), "Every style must appear in one family for \(area)")

            for preset in presets {
                ReaderAppearance.applyPreset(named: preset.name, area: area)
                XCTAssertEqual(ReaderAppearance.currentPreset(for: area)?.name, preset.name,
                               "Applying \(preset.name) in \(area) must make it the active style")
                XCTAssertFalse(ReaderAppearance.isModified(for: area))
            }
        }
    }

    func test_titlesMagazineAndGridPresetsRemainCompletelyIndependent() {
        ReaderAppearance.applyPreset(named: "wire", area: .titles)
        ReaderAppearance.applyPreset(named: "broadsheet", area: .magazine)
        ReaderAppearance.applyPreset(named: "glass", area: .grid)

        XCTAssertEqual(ReaderAppearance.currentPreset(for: .titles)?.name, "wire")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .magazine)?.name, "broadsheet")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "top")
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .grid)?.name, "glass")
        XCTAssertEqual(ReaderAppearance.value("sg_aspect"), "16x10")

        // Changing a Magazine style setting marks Magazine modified while keeping Broadsheet sticky,
        // and leaves Grid and List untouched and unmodified.
        ReaderAppearance.set("tight", for: "sm_spacing")
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .magazine)?.name, "broadsheet")
        XCTAssertTrue(ReaderAppearance.isModified(for: .magazine))
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .grid)?.name, "glass")
        XCTAssertFalse(ReaderAppearance.isModified(for: .grid))
        XCTAssertEqual(ReaderAppearance.currentPreset(for: .titles)?.name, "wire")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        // Resetting Magazine restores Broadsheet defaults without affecting Grid or List.
        ReaderAppearance.resetStyle(for: .magazine)
        XCTAssertFalse(ReaderAppearance.isModified(for: .magazine))
        XCTAssertEqual(ReaderAppearance.value("sm_spacing"), "comfortable")
    }

    func test_gridColumnsAndHeightArePreservedAcrossPresetSwitchesAndNeverTriggerCustom() {
        ReaderAppearance.applyPreset(named: "framed", area: .grid)
        ReaderAppearance.set("3", for: "sg_cols")
        ReaderAppearance.set("short", for: "sg_height")

        XCTAssertEqual(ReaderAppearance.currentPreset(for: .grid)?.name, "framed",
                       "Changing sg_cols/sg_height must not turn the active Grid preset into Custom")

        for preset in ReaderAppearance.presets(for: .grid) {
            ReaderAppearance.applyPreset(named: preset.name, area: .grid)
            XCTAssertEqual(ReaderAppearance.value("sg_cols"), "3", "\(preset.name) must preserve sg_cols")
            XCTAssertEqual(ReaderAppearance.value("sg_height"), "short", "\(preset.name) must preserve sg_height")
            XCTAssertEqual(ReaderAppearance.currentPreset(for: .grid)?.name, preset.name)
        }
    }

    func test_legacyGridColumnsFallbackAndAutoGridHeightDefault() {
        UserDefaults.standard.set("3", forKey: "grid_columns")
        UserDefaults.standard.set("tall", forKey: "grid_height")
        XCTAssertEqual(ReaderAppearance.value("sg_cols"), "3")
        XCTAssertEqual(ReaderAppearance.value("sg_height"), "auto",
                       "Legacy grid_height should not override the refined no-void auto default")
        XCTAssertNil(StoryGridLayout.fixedHeight(preference: ReaderAppearance.value("sg_height")))

        UserDefaults.standard.set("0", forKey: "grid_columns")
        XCTAssertEqual(ReaderAppearance.value("sg_cols"), "auto")

        ReaderAppearance.set("2", for: "sg_cols")
        UserDefaults.standard.set("4", forKey: "grid_columns")
        XCTAssertEqual(ReaderAppearance.value("sg_cols"), "2", "Explicit sg_cols must beat legacy grid_columns")

        XCTAssertNotNil(StoryGridLayout.fixedHeight(preference: "short"))
        XCTAssertNotNil(StoryGridLayout.fixedHeight(preference: "medium"))
        XCTAssertNotNil(StoryGridLayout.fixedHeight(preference: "tall"))
    }

    func test_gridColumnCountUsesTwoColumnsOnPhoneAutoAndClampsCompactExplicitValues() {
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "auto", width: 390, isPhoneOrCompact: true), 2)
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "1", width: 390, isPhoneOrCompact: true), 1)
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "4", width: 390, isPhoneOrCompact: true), 2)

        XCTAssertEqual(StoryGridLayout.columnCount(preference: "auto", width: 700, isPhoneOrCompact: false), 2)
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "auto", width: 1024, isPhoneOrCompact: false), 3)
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "auto", width: 1440, isPhoneOrCompact: false), 4)
        XCTAssertEqual(StoryGridLayout.columnCount(preference: "4", width: 1024, isPhoneOrCompact: false), 4)

        let compactGroup = ReaderAppearance.groups(for: .grid, compactPhone: true).first
        let compactCols = compactGroup?.settings.first(where: { $0.key == "sg_cols" })?.options.map(\.value)
        XCTAssertEqual(compactCols, ["auto", "1", "2"])

        let regularGroup = ReaderAppearance.groups(for: .grid, compactPhone: false).first
        let regularCols = regularGroup?.settings.first(where: { $0.key == "sg_cols" })?.options.map(\.value)
        XCTAssertEqual(regularCols, ["auto", "1", "2", "3", "4"])
    }

    func test_longGridPreviewsAllowMoreTextThanMediumOnCardsWithoutImages() {
        // FeedDetailGridCardStyles.swift reserves seven lines on Gazette and Ledger without an image.
        func lineLimit(_ length: String) -> Int {
            ReaderAppearance.set(length, for: "sg_preview")
            return StoryGridConfig.current().previewLineLimit(hasImage: false, compact: true, noImageDefault: 7)
        }

        XCTAssertGreaterThan(lineLimit("large"), lineLimit("medium"))
    }

    func test_longMagazinePreviewsAllowMoreTextThanMediumOnNarrowRows() {
        ReaderAppearance.set("medium", for: "sm_preview")
        let medium = StoryMagazineConfig.current().previewLineLimit(defaultLines: 2)
        ReaderAppearance.set("large", for: "sm_preview")
        XCTAssertGreaterThan(StoryMagazineConfig.current().previewLineLimit(defaultLines: 2), medium)
    }

    func test_magazineSpreadChunkingAndClusterOrdinalPreservation() {
        struct StubStory: Identifiable {
            let id: String
            let isCluster: Bool
        }
        let eight = (1...8).map { StubStory(id: "s\($0)", isCluster: false) }

        // Broadsheet wide: 6-story spread (1 lead + 2 rail + 3 lower) + 2-story partial tail (1 lead + 1 rail + 0 lower)
        let bsWide = StoryMagazineLayout.chunks(for: eight, isCluster: \.isCluster, style: .broadsheet, isWide: true)
        XCTAssertEqual(bsWide.count, 2)
        if case let .broadsheet(lead, rail, lower, showRule) = bsWide[0] {
            XCTAssertEqual(lead.ordinal, 1)
            XCTAssertEqual(rail.map(\.ordinal), [2, 3])
            XCTAssertEqual(lower.map(\.ordinal), [4, 5, 6])
            XCTAssertTrue(showRule)
        } else { XCTFail("Expected first chunk to be a 6-story broadsheet spread") }
        if case let .broadsheet(lead, rail, lower, showRule) = bsWide[1] {
            XCTAssertEqual(lead.ordinal, 7)
            XCTAssertEqual(rail.map(\.ordinal), [8])
            XCTAssertTrue(lower.isEmpty)
            XCTAssertFalse(showRule)
        } else { XCTFail("Expected second chunk to be a partial broadsheet tail") }

        // Broadsheet Sunday variant wide: 1-2-1-2 repeating cycle (6 stories -> feature, pair, flipped, pair)
        let sun = StoryMagazineLayout.chunks(for: Array(eight.prefix(6)), isCluster: \.isCluster, style: .broadsheet, variant: "sunday", isWide: true)
        XCTAssertEqual(sun.count, 4)
        if case .sundayFeature(let e, let flipped) = sun[0] { XCTAssertEqual(e.ordinal, 1); XCTAssertFalse(flipped) } else { XCTFail() }
        if case .pair(let a, let b) = sun[1] { XCTAssertEqual([a.ordinal, b.ordinal], [2, 3]) } else { XCTFail() }
        if case .sundayFeature(let e, let flipped) = sun[2] { XCTAssertEqual(e.ordinal, 4); XCTAssertTrue(flipped) } else { XCTFail() }
        if case .pair(let a, let b) = sun[3] { XCTAssertEqual([a.ordinal, b.ordinal], [5, 6]) } else { XCTFail() }

        // Swiss Issue wide: alternating full-width architectural hero and 2-column grid pair
        let swiss = StoryMagazineLayout.chunks(for: Array(eight.prefix(4)), isCluster: \.isCluster, style: .swiss, isWide: true)
        XCTAssertEqual(swiss.count, 3)
        if case .hero(let e) = swiss[0] { XCTAssertEqual(e.ordinal, 1) } else { XCTFail() }
        if case .pair(let a, let b) = swiss[1] { XCTAssertEqual([a.ordinal, b.ordinal], [2, 3]) } else { XCTFail() }
        if case .hero(let e) = swiss[2] { XCTAssertEqual(e.ordinal, 4) } else { XCTFail() }

        // Mosaic phone keeps the 2-up visual pair and collapses stories 4..6 into compact horizontal rows.
        let mosaicPhone = StoryMagazineLayout.chunks(for: Array(eight.prefix(6)), isCluster: \.isCluster, style: .mosaic, isWide: false)
        XCTAssertEqual(mosaicPhone.count, 5)
        if case .mosaicHero(let e) = mosaicPhone[0] { XCTAssertEqual(e.ordinal, 1) } else { XCTFail() }
        if case .mosaicPair(let pair) = mosaicPhone[1] { XCTAssertEqual(pair.map(\.ordinal), [2, 3]) } else { XCTFail() }
        for offset in 0..<3 {
            if case .mosaicCompactRow(let e) = mosaicPhone[2 + offset] {
                XCTAssertEqual(e.ordinal, 4 + offset)
            } else { XCTFail("Expected mosaicCompactRow at index \(2 + offset)") }
        }

        // Cluster stories render as standalone full-width chunks without advancing non-cluster ordinals.
        let mixed = [
            StubStory(id: "s1", isCluster: false),
            StubStory(id: "c1", isCluster: true),
            StubStory(id: "s2", isCluster: false),
            StubStory(id: "s3", isCluster: false),
        ]
        let indexChunks = StoryMagazineLayout.chunks(for: mixed, isCluster: \.isCluster, style: .index, isWide: true)
        XCTAssertEqual(indexChunks.count, 4)
        if case .single(let e) = indexChunks[0] { XCTAssertEqual(e.ordinal, 1) } else { XCTFail() }
        if case .cluster(let c) = indexChunks[1] { XCTAssertEqual(c.id, "c1") } else { XCTFail() }
        if case .single(let e) = indexChunks[2] { XCTAssertEqual(e.ordinal, 2) } else { XCTFail() }
        if case .single(let e) = indexChunks[3] { XCTAssertEqual(e.ordinal, 3) } else { XCTFail() }

        // Width clamping
        XCTAssertEqual(StoryMagazineLayout.resolvedColumnWidth(availableWidth: 1200, widthPref: "narrow"), 660)
        XCTAssertEqual(StoryMagazineLayout.resolvedColumnWidth(availableWidth: 1200, widthPref: "standard"), 800)
        XCTAssertEqual(StoryMagazineLayout.resolvedColumnWidth(availableWidth: 1200, widthPref: "wide"), 960)
        XCTAssertEqual(StoryMagazineLayout.resolvedColumnWidth(availableWidth: 390, widthPref: "wide"), 366)
    }

    func test_storyMetadataHelpersExtractTagDomainAndClock() {
        XCTAssertEqual(Story.extractFirstTag(from: ["story_tags": ["  ", "Design", "RSS"]]), "Design")
        XCTAssertEqual(Story.extractFirstTag(from: [:]), "")
        XCTAssertEqual(Story.extractDomain(feedDictionary: ["feed_link": "https://www.TheVerge.com/tech?x=1"], permalink: ""), "theverge.com")
        XCTAssertEqual(Story.extractDomain(feedDictionary: nil, permalink: "http://daringfireball.net/linked/2026"), "daringfireball.net")
        XCTAssertEqual(Story.formatClock(timestamp: 0, fallback: "10m"), "10m")
        XCTAssertEqual(Story.formatClock(timestamp: 1_800_000_000, fallback: "").count, 5)
    }

    func test_blackThemeCardSurfaceIsDistinctFromPureBlackCanvas() {
        let black = StoryCardPalette(kind: .black)
        var cr: CGFloat = 0, cg: CGFloat = 0, cb: CGFloat = 0
        var kr: CGFloat = 0, kg: CGFloat = 0, kb: CGFloat = 0
        black.gridCanvasUI.getRed(&cr, green: &cg, blue: &cb, alpha: nil)
        black.cardUI.getRed(&kr, green: &kg, blue: &kb, alpha: nil)
        XCTAssertEqual(cr + cg + cb, 0, accuracy: 0.001)
        XCTAssertGreaterThan(kr + kg + kb, 0.15, "OLED Black cards must not vanish into #000000 canvas")
    }

    @MainActor
    func test_storyCardImagePlateFillsFullWidthInSingleColumnVStack() {
        // Reproduces 1-column Grid card (e.g. Poster Block on 375pt iPhone SE) where LazyVGrid's
        // placement pass proposes (355, cardHeight) to a VStack containing StoryCardImagePlate plus
        // a flexible body VStack holding Spacer(minLength: 0). With aspectRatio(.fit), VStack splits
        // remaining height across the two flexible children and shrinks the photo width to ~74%.
        let palette = StoryCardPalette(kind: .dark)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let samplePhoto = UIGraphicsImageRenderer(size: CGSize(width: 640, height: 360), format: format).image { ctx in
            UIColor(red: 0.92, green: 0.18, blue: 0.18, alpha: 1).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 640, height: 360))
        }
        let cardWidth: CGFloat = 355
        let card = VStack(alignment: .leading, spacing: 0) {
            StoryCardImagePlate(image: samplePhoto, aspectRatio: 16.0 / 9.0, cornerRadius: 0,
                                palette: palette, primaryColor: .systemRed, isRead: false)
            VStack(alignment: .leading, spacing: 6) {
                Text("Microsoft releases a local AI model that can control your Android phone")
                    .font(.system(size: 15, weight: .bold))
                    .foregroundColor(.white)
                    .fixedSize(horizontal: false, vertical: true)
                Text("Short preview line beneath the headline.")
                    .font(.system(size: 12.5))
                    .foregroundColor(.gray)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(12)
            HStack {
                Text("SiliconANGLE").font(.system(size: 10.5, weight: .semibold)).foregroundColor(.white)
                Spacer()
                Text("5:42 PM").font(.system(size: 10.2)).foregroundColor(.white)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Color.black)
        }
        .background(palette.card)
        .frame(width: cardWidth, height: 322, alignment: .top)

        let host = UIHostingController(rootView: card)
        host.view.frame = CGRect(x: 0, y: 0, width: cardWidth, height: 322)
        host.view.setNeedsLayout()
        host.view.layoutIfNeeded()

        let rendered = UIGraphicsImageRenderer(size: CGSize(width: cardWidth, height: 322), format: format).image { _ in
            host.view.drawHierarchy(in: host.view.bounds, afterScreenUpdates: true)
        }
        guard let cg = rendered.cgImage else {
            return XCTFail("Expected rendered card image")
        }
        var pixel = [UInt8](repeating: 0, count: 4)
        let ctx = CGContext(data: &pixel, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                            space: CGColorSpaceCreateDeviceRGB(),
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        // Sample near the top-right corner of the image area (x=340, y=50); it must be red photo, not dark card bg.
        ctx?.draw(cg.cropping(to: CGRect(x: 340, y: 50, width: 1, height: 1))!, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        XCTAssertGreaterThan(Int(pixel[0]), 180,
                             "StoryCardImagePlate must stretch across the full 355pt card width (got rgb=\(pixel[0]),\(pixel[1]),\(pixel[2]) at x=340,y=50)")
        XCTAssertLessThan(Int(pixel[1]), 90,
                          "Expected solid red photo at right edge of 1-column card (got rgb=\(pixel[0]),\(pixel[1]),\(pixel[2]))")
    }

    @MainActor
    func test_storyCardImagePlateCapsHeightAtShortFixedHeightWhileFillingFullWidth() {
        // On a 1-column 355pt card with an explicit short fixed height (250pt), capping maxHeight to
        // fixedHeight * 0.50 (125pt) keeps the photo spanning 100% width while leaving vertical room
        // below y=125 for the headline and masthead.
        let palette = StoryCardPalette(kind: .dark)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let samplePhoto = UIGraphicsImageRenderer(size: CGSize(width: 640, height: 360), format: format).image { ctx in
            UIColor(red: 0.92, green: 0.18, blue: 0.18, alpha: 1).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 640, height: 360))
        }
        let cardWidth: CGFloat = 355
        let cardHeight: CGFloat = 250
        let cap: CGFloat = (cardHeight * 0.50).rounded(.down)
        let card = VStack(alignment: .leading, spacing: 0) {
            StoryCardImagePlate(image: samplePhoto, aspectRatio: 16.0 / 9.0, cornerRadius: 0,
                                palette: palette, primaryColor: .systemRed, isRead: false,
                                maxHeight: cap)
            VStack(alignment: .leading, spacing: 6) {
                Text("Headline remains visible below capped photo")
                    .font(.system(size: 16, weight: .bold))
                    .foregroundColor(.white)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(12)
        }
        .background(palette.card)
        .frame(width: cardWidth, height: cardHeight, alignment: .top)
        .clipped()

        let host = UIHostingController(rootView: card)
        host.view.frame = CGRect(x: 0, y: 0, width: cardWidth, height: cardHeight)
        host.view.setNeedsLayout()
        host.view.layoutIfNeeded()

        let rendered = UIGraphicsImageRenderer(size: CGSize(width: cardWidth, height: cardHeight), format: format).image { _ in
            host.view.drawHierarchy(in: host.view.bounds, afterScreenUpdates: true)
        }
        guard let cg = rendered.cgImage else {
            return XCTFail("Expected rendered short card image")
        }
        func sample(x: Int, y: Int) -> (Int, Int, Int) {
            var px = [UInt8](repeating: 0, count: 4)
            let ctx = CGContext(data: &px, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                                space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            ctx?.draw(cg.cropping(to: CGRect(x: x, y: y, width: 1, height: 1))!, in: CGRect(x: 0, y: 0, width: 1, height: 1))
            return (Int(px[0]), Int(px[1]), Int(px[2]))
        }
        // Photo fills the full width at right edge inside the 125pt cap.
        let rightEdgePhoto = sample(x: 340, y: 60)
        XCTAssertGreaterThan(rightEdgePhoto.0, 180, "Short fixed-height photo must fill full 355pt width (got \(rightEdgePhoto))")
        XCTAssertLessThan(rightEdgePhoto.1, 90, "Expected red photo pixel at right edge (got \(rightEdgePhoto))")

        // Below y=125 cap (at y=160), card background (not red photo) appears — photo was cropped cleanly to 125pt.
        let bodyArea = sample(x: 340, y: 160)
        XCTAssertLessThan(bodyArea.0, 90, "Photo must stop at 125pt cap so headline room remains (got \(bodyArea))")

        // Verify white headline ink actually painted inside the body region below the photo cap.
        var brightPixels = 0
        for y in 132..<178 {
            for x in 12..<260 {
                let p = sample(x: x, y: y)
                if p.0 > 180 && p.1 > 180 && p.2 > 180 { brightPixels += 1 }
            }
        }
        XCTAssertGreaterThan(brightPixels, 40, "Headline text must be visible below the capped image plate")
    }

    @MainActor
    func test_gridViewControllerExtendsBehindFloatingBottomBarAndUpdatesBottomBarInset() throws {
        let savedPosition = UserDefaults.standard.object(forKey: "story_toolbar_position")
        UserDefaults.standard.set("bottom", forKey: "story_toolbar_position")
        defer {
            if let savedPosition {
                UserDefaults.standard.set(savedPosition, forKey: "story_toolbar_position")
            } else {
                UserDefaults.standard.removeObject(forKey: "story_toolbar_position")
            }
        }

        let controller = GridBottomBarLayoutStub()
        #if targetEnvironment(macCatalyst)
        controller.view = UIView(frame: CGRect(x: 0, y: 0, width: 375, height: 667))
        #else
        // StoryTitlesHeaderBar.swift anchors the floating toolbar to the window's keyboard layout guide.
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        let owner = UIViewController()
        window.rootViewController = owner
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            previousWindow?.makeKey()
        }
        controller.view = UIView(frame: owner.view.bounds)
        owner.view.addSubview(controller.view)
        #endif
        let table = UITableView(frame: controller.view.bounds)
        controller.storyTitlesTable = table
        controller.view.addSubview(table)

        let headerBar = StoryTitlesHeaderBar()
        headerBar.setup(in: controller.view)
        controller.storyTitlesHeaderBar = headerBar

        controller.changedLayout()
        controller.view.setNeedsLayout()
        controller.view.layoutIfNeeded()
        controller.updateGridBottomBarInset()

        let gridView = try XCTUnwrap(controller.gridViewController?.view,
                                     "ReaderAppearanceTests.swift: expected gridViewController to mount in Grid/Magazine mode")
        let pinsToViewBottom = controller.view.constraints.contains { constraint in
            guard constraint.isActive else { return false }
            let firstIsGridBottom = (constraint.firstItem as? UIView) === gridView && constraint.firstAttribute == .bottom
            let secondIsViewBottom = (constraint.secondItem as? UIView) === controller.view && constraint.secondAttribute == .bottom
            let reversedFirst = (constraint.firstItem as? UIView) === controller.view && constraint.firstAttribute == .bottom
            let reversedSecond = (constraint.secondItem as? UIView) === gridView && constraint.secondAttribute == .bottom
            return (firstIsGridBottom && secondIsViewBottom) || (reversedFirst && reversedSecond)
        }
        XCTAssertTrue(pinsToViewBottom, "ReaderAppearanceTests.swift: gridViewController.view must pin to view.bottomAnchor so cards refract behind the floating bottom bar")
        XCTAssertEqual(gridView.frame.maxY, controller.view.bounds.maxY, accuracy: 0.5)

        let gridIndex = try XCTUnwrap(controller.view.subviews.firstIndex(of: gridView))
        let headerIndex = try XCTUnwrap(controller.view.subviews.firstIndex(of: headerBar.headerContainer))
        XCTAssertGreaterThan(headerIndex, gridIndex, "ReaderAppearanceTests.swift: floating headerContainer must stay above gridViewController.view")

        let expectedInset = controller.storyCache.bottomBarInset
        let offersPosition = PreferencesViewModel().shouldShow(key: "story_toolbar_position")
        #if targetEnvironment(macCatalyst)
        XCTAssertFalse(offersPosition)
        XCTAssertFalse(headerBar.usesFloatingBottomBar)
        XCTAssertGreaterThan(headerBar.headerContainer.frame.height, 0)
        XCTAssertEqual(headerBar.headerContainer.frame.minY, controller.view.bounds.minY, accuracy: 0.5)
        XCTAssertEqual(gridView.frame.minY, headerBar.headerContainer.frame.maxY, accuracy: 0.5)
        XCTAssertEqual(expectedInset, 0, accuracy: 0.5)
        #else
        XCTAssertTrue(offersPosition)
        XCTAssertGreaterThan(expectedInset, 40, "ReaderAppearanceTests.swift: bottomBarInset must reserve room for the floating bottom bar")
        let toolbar = headerBar.headerContainer.frame
        XCTAssertGreaterThanOrEqual(toolbar.minY, gridView.frame.minY)
        XCTAssertLessThanOrEqual(toolbar.maxY, controller.view.keyboardLayoutGuide.layoutFrame.minY)
        XCTAssertEqual(expectedInset, gridView.frame.maxY - toolbar.minY, accuracy: 0.5)
        #endif

        // Deltas <= 0.5pt must not publish updates (prevents SwiftUI layout loops).
        var publishCount = 0
        let cancellable = controller.storyCache.objectWillChange.sink { _ in publishCount += 1 }
        controller.storyCache.updateBottomBarInset(expectedInset + 0.4)
        XCTAssertEqual(publishCount, 0)
        XCTAssertEqual(controller.storyCache.bottomBarInset, expectedInset, accuracy: 0.001)
        controller.storyCache.updateBottomBarInset(expectedInset + 2.0)
        XCTAssertEqual(publishCount, 1)
        cancellable.cancel()

        // FeedDetailViewController.swift keeps only the safe area inset when the toolbar is hidden.
        headerBar.headerContainer.isHidden = true
        controller.updateGridBottomBarInset()
        XCTAssertEqual(controller.storyCache.bottomBarInset, controller.view.safeAreaInsets.bottom, accuracy: 0.5)
    }

    @MainActor
    func test_styleSheetConfiguresPeekMediumAndLargeDetentsDefaultingToMedium() throws {
        let controller = UIViewController()
        controller.modalPresentationStyle = .pageSheet
        let sheet = try XCTUnwrap(controller.sheetPresentationController)

        ReaderAppearancePresenter.configureSheet(sheet)

        XCTAssertEqual(
            sheet.detents.map(\.identifier),
            [ReaderAppearancePresenter.peekDetentIdentifier, .medium, .large]
        )
        XCTAssertEqual(sheet.selectedDetentIdentifier, .medium)
        XCTAssertEqual(sheet.largestUndimmedDetentIdentifier, .medium)
        XCTAssertTrue(sheet.prefersGrabberVisible)
        XCTAssertFalse(sheet.prefersScrollingExpandsWhenScrolledToEdge)
        XCTAssertEqual(ReaderAppearancePresenter.peekHeight(forMaximumDetentValue: 500), 150)
        XCTAssertEqual(ReaderAppearancePresenter.peekHeight(forMaximumDetentValue: 800), 200)
    }

    // ReaderAppearanceTests.swift: reproduces the three live-refresh bugs on iOS & Mac Catalyst:
    // (1) Show-row chips in ReaderAppearanceView must re-render their selected state when toggled while the sheet stays open,
    // (2) FeedTableCell & FeedDetailTableCell must forward setNeedsDisplay to their drawing content subview, and
    // (3) storyDetailView.js newsblurLayoutShowsLeadImage() must recognize splithero & overlap on live style switches.
    @MainActor
    func test_liveRefreshUpdatesShowRowChipsTableCellsAndLeadImageLayouts() async throws {
        let defaults = UserDefaults.standard
        let trackedKeys = ["sd_header", "sd_variant", "sd_date", "sd_author", "sd_lede", "sd_sticky", "fl_favicons", "fl_lines"]
        let savedState = Dictionary(uniqueKeysWithValues: trackedKeys.compactMap { key in
            defaults.object(forKey: key).map { (key, $0) }
        })
        defer {
            for key in trackedKeys {
                if let value = savedState[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }

        // 1. Show-row chips (Date, Author, Larger lede, Sticky bar) must update live in an open ReaderAppearanceView.
        // sd_sticky is user-scoped (does not flip Modified/Reset), so the ONLY visible change in ReaderAppearanceView
        // when toggling sd_sticky is the Sticky bar chip inside the Show row.
        ReaderAppearance.applyPreset(named: "standard", area: .detail)
        ReaderAppearance.set("on", for: "sd_sticky")

        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 402, height: 640)
        let model = ReaderAppearanceModel(area: .detail)
        let host = UIHostingController(rootView: ReaderAppearanceView(model: model) {})
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            previousWindow?.makeKey()
        }

        func renderPNG() async -> Data {
            host.view.setNeedsLayout()
            host.view.layoutIfNeeded()
            try? await Task.sleep(nanoseconds: 120_000_000)
            host.view.setNeedsLayout()
            host.view.layoutIfNeeded()
            let renderer = UIGraphicsImageRenderer(bounds: host.view.bounds)
            return renderer.pngData { _ in
                host.view.drawHierarchy(in: host.view.bounds, afterScreenUpdates: true)
            }
        }

        let beforeStickyOff = await renderPNG()
        ReaderAppearance.set("off", for: "sd_sticky")
        let afterStickyOff = await renderPNG()
        XCTAssertNotEqual(beforeStickyOff, afterStickyOff,
                          "Sticky bar chip in Show row must redraw live while Style sheet stays open")

        // 2. FeedTableCell and FeedDetailTableCell must mark their drawing content subview dirty on setNeedsDisplay.
        let feedCell = FeedTableCell(style: .default, reuseIdentifier: "FeedCellTest")
        feedCell.frame = CGRect(x: 0, y: 0, width: 320, height: 36)
        feedCell.layoutIfNeeded()
        let feedContent = try XCTUnwrap(feedCell.contentView.subviews.first)
        feedContent.layer.displayIfNeeded()
        XCTAssertFalse(feedContent.layer.needsDisplay())
        feedCell.setNeedsDisplay()
        XCTAssertTrue(feedContent.layer.needsDisplay(), "FeedTableCell.setNeedsDisplay must invalidate its drawing subview")

        let storyCell = FeedDetailTableCell(style: .default, reuseIdentifier: "StoryCellTest")
        storyCell.frame = CGRect(x: 0, y: 0, width: 320, height: 96)
        storyCell.layoutIfNeeded()
        let storyContent = try XCTUnwrap(storyCell.contentView.subviews.first)
        storyContent.layer.displayIfNeeded()
        XCTAssertFalse(storyContent.layer.needsDisplay())
        storyCell.setNeedsDisplay()
        XCTAssertTrue(storyContent.layer.needsDisplay(), "FeedDetailTableCell.setNeedsDisplay must invalidate its drawing subview")

        // 3. storyDetailView.js must recognize splithero and overlap as lead-image header layouts on live style switches.
        let jsURL = try XCTUnwrap(Bundle.main.url(forResource: "storyDetailView", withExtension: "js"))
        let jsSource = try String(contentsOf: jsURL, encoding: .utf8)
        let webView = WKWebView(frame: CGRect(x: 0, y: 0, width: 400, height: 600))
        let navDelegate = HeaderCSSNavigationDelegate()
        webView.navigationDelegate = navDelegate
        await withCheckedContinuation { continuation in
            navDelegate.onFinish = { continuation.resume() }
            webView.loadHTMLString("<html><head><script>\(jsSource)</script></head><body class=\"NB-sd-header-standard\"></body></html>", baseURL: nil)
        }
        for header in ["splithero", "overlap", "cover", "card"] {
            ReaderAppearance.applyPreset(named: header, area: .detail)
            _ = try await webView.evaluateJavaScript(ReaderAppearance.storyBodyClassScript)
            let showsLead = try await webView.evaluateJavaScript("newsblurLayoutShowsLeadImage()") as? Bool
            XCTAssertEqual(showsLead, true, "storyDetailView.js must treat \(header) as a lead-image layout")
        }
    }

    @MainActor
    func test_storyCardSiteRowRendersAllFourStatesInRiverAndSingleFeedAndConfigsReadSiteIcon() throws {
        let palette = StoryCardPalette(kind: .light)
        let text = StoryCardText(palette: palette, background: palette.cardUI, opacity: 1.0)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1

        func makeStory(faviconColor: UIColor, river: Bool) -> Story {
            let feed = Feed(dictionary: [
                "id": "42",
                "feed_title": "Daring Fireball",
                "feed_link": "https://daringfireball.net",
                "favicon_color": "4a525a",
                "favicon_fade": "6a727a",
            ])
            feed.name = "Daring Fireball"
            feed.isRiverOrSocial = river
            feed.image = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16), format: format).image { ctx in
                faviconColor.setFill()
                ctx.fill(CGRect(x: 0, y: 0, width: 16, height: 16))
            }
            let story = Story(index: 0, dictionary: ["story_tags": ["Apple"]])
            story.feed = feed
            story.title = "Sample headline"
            story.shortContent = "Short excerpt for card rendering."
            story.dateString = "2h"
            story.timestamp = 1_800_000_000
            story.isRead = false
            story.isReadAvailable = true
            story.score = 0
            return story
        }

        func renderView<V: View>(_ view: V) -> Data? {
            let renderer = ImageRenderer(content: view)
            renderer.scale = 1
            return renderer.uiImage?.pngData()
        }

        func renderSiteRow(faviconColor: UIColor, river: Bool, showSiteIcon: Bool, showSite: Bool) -> Data? {
            let story = makeStory(faviconColor: faviconColor, river: river)
            let row = StoryCardSiteRow(
                story: story,
                text: text,
                primaryColor: .systemBlue,
                isRiver: river,
                showSite: showSite,
                showDot: false,
                showTime: true,
                showSiteIcon: showSiteIcon
            )
            .padding(6)
            .frame(width: 240, height: 32, alignment: .leading)
            .background(palette.card)
            return renderView(row)
        }

        // River mode: all 4 combinations of (showSiteIcon, showSite) must produce 4 distinct renders.
        var riverRenders: [String: Data] = [:]
        for showIcon in [true, false] {
            for showName in [true, false] {
                let red = try XCTUnwrap(renderSiteRow(faviconColor: .systemRed, river: true, showSiteIcon: showIcon, showSite: showName))
                let green = try XCTUnwrap(renderSiteRow(faviconColor: .systemGreen, river: true, showSiteIcon: showIcon, showSite: showName))
                if showIcon {
                    XCTAssertNotEqual(red, green, "River StoryCardSiteRow (\(showIcon),\(showName)) must draw favicon")
                } else {
                    XCTAssertEqual(red, green, "River StoryCardSiteRow (\(showIcon),\(showName)) must hide favicon")
                }
                riverRenders["\(showIcon)-\(showName)"] = red
            }
        }
        XCTAssertEqual(Set(riverRenders.values).count, 4,
                       "StoryCardSiteRow must visibly distinguish all 4 (showSiteIcon, showSite) states")

        // Single-feed mode: showSiteIcon controls the favicon cleanly while showSite has no effect.
        let singleOnRed = try XCTUnwrap(renderSiteRow(faviconColor: .systemRed, river: false, showSiteIcon: true, showSite: false))
        let singleOnGreen = try XCTUnwrap(renderSiteRow(faviconColor: .systemGreen, river: false, showSiteIcon: true, showSite: false))
        let singleOnWithSiteFlag = try XCTUnwrap(renderSiteRow(faviconColor: .systemRed, river: false, showSiteIcon: true, showSite: true))
        let singleOffRed = try XCTUnwrap(renderSiteRow(faviconColor: .systemRed, river: false, showSiteIcon: false, showSite: false))
        let singleOffGreen = try XCTUnwrap(renderSiteRow(faviconColor: .systemGreen, river: false, showSiteIcon: false, showSite: false))

        XCTAssertNotEqual(singleOnRed, singleOnGreen, "Single-feed StoryCardSiteRow with showSiteIcon=true must draw favicon")
        XCTAssertEqual(singleOnRed, singleOnWithSiteFlag, "Single-feed StoryCardSiteRow must ignore showSite")
        XCTAssertEqual(singleOffRed, singleOffGreen, "Single-feed StoryCardSiteRow with showSiteIcon=false must hide favicon")
        XCTAssertNotEqual(singleOnRed, singleOffRed, "Single-feed StoryCardSiteRow must visibly change when showSiteIcon flips")

        // Grid custom styles (cover, borderless, gazette, terminal) visibly distinguish all 4 states too.
        let cache = StoryCache()
        for styleName in ["cover", "borderless", "gazette", "terminal"] {
            ReaderAppearance.applyPreset(named: styleName, area: .grid)
            var styleRenders: Set<Data> = []
            for iconState in ["on", "off"] {
                for nameState in ["on", "off"] {
                    ReaderAppearance.set(iconState, for: "sg_siteicon")
                    ReaderAppearance.set(nameState, for: "sg_site")
                    let config = StoryGridConfig.current()
                    let redStory = makeStory(faviconColor: .systemRed, river: true)
                    let greenStory = makeStory(faviconColor: .systemGreen, river: true)
                    let redCard = StyledGridStoryCard(story: redStory, cache: cache, config: config, palette: palette, ordinal: 1, isCompact: false)
                        .frame(width: 240, height: 220)
                    let greenCard = StyledGridStoryCard(story: greenStory, cache: cache, config: config, palette: palette, ordinal: 1, isCompact: false)
                        .frame(width: 240, height: 220)
                    let redPng = try XCTUnwrap(renderView(redCard))
                    let greenPng = try XCTUnwrap(renderView(greenCard))
                    if iconState == "on" {
                        XCTAssertNotEqual(redPng, greenPng, "Grid \(styleName) (\(iconState),\(nameState)) must draw favicon")
                    } else {
                        XCTAssertEqual(redPng, greenPng, "Grid \(styleName) (\(iconState),\(nameState)) must hide favicon")
                    }
                    styleRenders.insert(redPng)
                }
            }
            XCTAssertEqual(styleRenders.count, 4, "Grid \(styleName) must visibly distinguish all 4 (sg_siteicon, sg_site) states")
        }

        // StoryGridConfig and StoryMagazineConfig reflect sg_siteicon / sm_siteicon independently of sg_site / sm_site.
        ReaderAppearance.applyPreset(named: "cover", area: .grid)
        XCTAssertTrue(StoryGridConfig.current().showSiteIcon)
        XCTAssertFalse(StoryGridConfig.current().showSite)
        ReaderAppearance.set("off", for: "sg_siteicon")
        ReaderAppearance.set("on", for: "sg_site")
        XCTAssertFalse(StoryGridConfig.current().showSiteIcon)
        XCTAssertTrue(StoryGridConfig.current().showSite)

        ReaderAppearance.applyPreset(named: "masthead", area: .magazine)
        XCTAssertTrue(StoryMagazineConfig.current().showSiteIcon)
        XCTAssertTrue(StoryMagazineConfig.current().showSite)
        ReaderAppearance.set("off", for: "sm_siteicon")
        XCTAssertFalse(StoryMagazineConfig.current().showSiteIcon)
        XCTAssertTrue(StoryMagazineConfig.current().showSite)
    }

    @MainActor
    func test_storyCardUnreadDotRendersNewsBlurIndicatorsForAllScoresAndHidesWhenRead() throws {
        let palette = StoryCardPalette(kind: .light)

        func makeStory(score: Int, isRead: Bool, isReadAvailable: Bool = true) -> Story {
            let story = Story(index: 0, dictionary: [:])
            story.title = "Indicator test"
            story.score = score
            story.isRead = isRead
            story.isReadAvailable = isReadAvailable
            return story
        }

        func renderDot(score: Int, isRead: Bool, lightOnColor: Bool = false, background: Color = .white) throws -> UIImage {
            let story = makeStory(score: score, isRead: isRead)
            let view = ZStack {
                background
                StoryCardUnreadDot(story: story, palette: palette, size: 7, lightOnColor: lightOnColor)
            }
            .frame(width: 24, height: 24)
            let renderer = ImageRenderer(content: view)
            renderer.scale = 2
            return try XCTUnwrap(renderer.uiImage)
        }

        func countPixels(in image: UIImage, where predicate: (Int, Int, Int) -> Bool) -> Int {
            guard let cg = image.cgImage else { return 0 }
            let width = cg.width
            let height = cg.height
            var bytes = [UInt8](repeating: 0, count: width * height * 4)
            let context = CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8,
                                    bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            context?.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
            var count = 0
            for i in stride(from: 0, to: bytes.count, by: 4) {
                if predicate(Int(bytes[i]), Int(bytes[i + 1]), Int(bytes[i + 2])) {
                    count += 1
                }
            }
            return count
        }

        // Read stories render nothing across every score.
        for score in [-1, 0, 1] {
            let readImage = try renderDot(score: score, isRead: true)
            let nonWhite = countPixels(in: readImage) { r, g, b in r < 245 || g < 245 || b < 245 }
            XCTAssertEqual(nonWhite, 0, "StoryCardUnreadDot must hide when isRead == true (score=\(score))")
        }

        // Unread neutral (score == 0) renders neutral warm-gray hollow ring, NOT amber circle.
        let neutral = try renderDot(score: 0, isRead: false)
        let neutralInk = countPixels(in: neutral) { r, g, b in r < 220 || g < 220 || b < 220 }
        let neutralAmber = countPixels(in: neutral) { r, g, b in r > b + 60 && g > b + 20 }
        XCTAssertGreaterThan(neutralInk, 40, "Neutral StoryCardUnreadDot must draw indicator-unread")
        XCTAssertEqual(neutralAmber, 0, "Neutral StoryCardUnreadDot must not draw an amber dot")

        // Unread focus (score == 1) renders green indicator-focus icon.
        let focus = try renderDot(score: 1, isRead: false)
        let focusGreen = countPixels(in: focus) { r, g, b in g > r + 15 && g > b + 15 }
        XCTAssertGreaterThan(focusGreen, 40, "Focus StoryCardUnreadDot must draw green indicator-focus")

        // Unread hidden (score == -1) renders red indicator-hidden icon (never skipped!).
        let hidden = try renderDot(score: -1, isRead: false)
        let hiddenRed = countPixels(in: hidden) { r, g, b in r > g + 35 && r > b + 35 }
        XCTAssertGreaterThan(hiddenRed, 40, "Hidden StoryCardUnreadDot must draw red indicator-hidden")

        XCTAssertNotEqual(neutral.pngData(), focus.pngData())
        XCTAssertNotEqual(neutral.pngData(), hidden.pngData())
        XCTAssertNotEqual(focus.pngData(), hidden.pngData())

        // lightOnColor keeps neutral indicator-unread crisp white over dark colored surfaces
        // while preserving green focus and red hidden icons.
        let darkBg = Color(StoryCardPalette.rgb(0x182230))
        let lightNeutral = try renderDot(score: 0, isRead: false, lightOnColor: true, background: darkBg)
        let lightFocus = try renderDot(score: 1, isRead: false, lightOnColor: true, background: darkBg)
        let lightHidden = try renderDot(score: -1, isRead: false, lightOnColor: true, background: darkBg)

        let whiteRingPixels = countPixels(in: lightNeutral) { r, g, b in r > 180 && g > 180 && b > 180 }
        let darkCardFocusGreen = countPixels(in: lightFocus) { r, g, b in g > r + 15 && g > b + 15 }
        let darkCardHiddenRed = countPixels(in: lightHidden) { r, g, b in r > g + 35 && r > b + 35 }
        XCTAssertGreaterThan(whiteRingPixels, 40, "lightOnColor neutral indicator-unread must draw bright white ring")
        XCTAssertGreaterThan(darkCardFocusGreen, 40, "lightOnColor focus must preserve green indicator-focus")
        XCTAssertGreaterThan(darkCardHiddenRed, 40, "lightOnColor hidden must preserve red indicator-hidden")

        // StoryCardSiteRow must still render its indicator row for unread hidden stories (score < 0).
        let text = StoryCardText(palette: palette, background: palette.cardUI, opacity: 1.0)
        let hiddenStory = makeStory(score: -1, isRead: false)
        let hiddenSiteRow = StoryCardSiteRow(
            story: hiddenStory,
            text: text,
            primaryColor: .systemBlue,
            isRiver: false,
            showSite: false,
            showDot: true,
            showTime: false,
            showSiteIcon: false
        )
        .frame(width: 40, height: 24)
        .background(Color.white)
        let rowRenderer = ImageRenderer(content: hiddenSiteRow)
        rowRenderer.scale = 2
        let rowImage = try XCTUnwrap(rowRenderer.uiImage)
        let rowRedPixels = countPixels(in: rowImage) { r, g, b in r > g + 35 && r > b + 35 }
        XCTAssertGreaterThan(rowRedPixels, 40,
                             "StoryCardSiteRow must render indicator-hidden even when no other metadata is visible")
    }

    @MainActor
    func test_gridReadStoriesNeverGoBlackAndFadeWholeCardInLightTheme() throws {
        // ReaderAppearanceTests.swift: render all 8 Grid presets across Light, Sepia, Dark, and Black
        // inside a real UIWindow + UIHostingController and flip story.isRead live (matching mark-read-on-scroll)
        // to verify: (1) no Grid preset turns its photo black, (2) the ENTIRE card (surface, border, photo, text)
        // fades cleanly toward the theme canvas, and (3) StoryCardUnreadDot disappears on a live flip.
        let testHash = "999999:grid-read-repro-photo"
        let cache = StoryCache()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let vividPhoto = UIGraphicsImageRenderer(size: CGSize(width: 240, height: 160), format: format).image { ctx in
            UIColor(red: 0.94, green: 0.44, blue: 0.20, alpha: 1.0).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 240, height: 160))
        }
        cache.appDelegate.cacheStoryImage(vividPhoto, forStoryHash: testHash)
        defer { cache.appDelegate.removeCachedStoryImage(forStoryHash: testHash) }

        let styles = ["standard", "framed", "borderless", "cover", "glass", "poster", "colorhead", "sidecar"]
        let cardSize = CGSize(width: 190, height: 256)

        func makeStory(score: Int = 0) -> Story {
            let feed = Feed(dictionary: [
                "id": "42",
                "feed_title": "Serious Eats",
                "feed_link": "https://seriouseats.com",
                "favicon_color": "d64526",
                "favicon_fade": "e57255",
            ])
            feed.name = "Serious Eats"
            feed.isRiverOrSocial = true
            feed.image = UIGraphicsImageRenderer(size: CGSize(width: 16, height: 16), format: format).image { ctx in
                UIColor.systemRed.setFill()
                ctx.fill(CGRect(x: 0, y: 0, width: 16, height: 16))
            }
            let story = Story(index: 0, dictionary: ["story_hash": testHash, "story_tags": ["Cooking"]])
            story.hash = testHash
            story.feed = feed
            story.title = "Crispy Roast Chicken"
            story.shortContent = "Golden skin with herb butter."
            story.dateString = "2h"
            story.timestamp = 1_800_000_000
            story.isRead = false
            story.isReadAvailable = true
            story.score = score
            return story
        }

        let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        let hostWindow = scene.map { UIWindow(windowScene: $0) } ?? UIWindow(frame: CGRect(origin: .zero, size: cardSize))
        hostWindow.frame = CGRect(origin: .zero, size: cardSize)
        defer {
            hostWindow.isHidden = true
            hostWindow.rootViewController = nil
        }

        func snapshotInWindow(_ host: UIHostingController<AnyView>, wait: TimeInterval = 0.05) -> UIImage {
            host.safeAreaRegions = []
            if hostWindow.rootViewController !== host {
                hostWindow.rootViewController = host
                hostWindow.makeKeyAndVisible()
                hostWindow.layoutIfNeeded()
                host.view.frame = hostWindow.bounds
                host.view.layoutIfNeeded()
            }
            RunLoop.main.run(until: Date().addingTimeInterval(wait))
            return UIGraphicsImageRenderer(size: cardSize, format: format).image { _ in
                hostWindow.drawHierarchy(in: hostWindow.bounds, afterScreenUpdates: true)
            }
        }

        func rgbTuple(_ color: UIColor) -> (r: Double, g: Double, b: Double) {
            var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
            color.getRed(&r, green: &g, blue: &b, alpha: &a)
            return (Double(r) * 255.0, Double(g) * 255.0, Double(b) * 255.0)
        }

        func avgRGB(_ image: UIImage, rect: CGRect) -> (r: Double, g: Double, b: Double) {
            guard let cg = image.cgImage else { return (0, 0, 0) }
            let w = cg.width, h = cg.height
            var bytes = [UInt8](repeating: 0, count: w * h * 4)
            let ctx = CGContext(data: &bytes, width: w, height: h, bitsPerComponent: 8,
                                bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            ctx?.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            let x0 = max(0, Int(rect.minX)), x1 = min(w, Int(rect.maxX))
            let y0 = max(0, Int(rect.minY)), y1 = min(h, Int(rect.maxY))
            var sr = 0.0, sg = 0.0, sb = 0.0, n = 0.0
            for y in y0..<y1 {
                for x in x0..<x1 {
                    let i = (y * w + x) * 4
                    sr += Double(bytes[i]); sg += Double(bytes[i + 1]); sb += Double(bytes[i + 2]); n += 1
                }
            }
            return n > 0 ? (sr / n, sg / n, sb / n) : (0, 0, 0)
        }

        func countGreenPixels(_ image: UIImage) -> Int {
            guard let cg = image.cgImage else { return 0 }
            let w = cg.width, h = cg.height
            var bytes = [UInt8](repeating: 0, count: w * h * 4)
            let ctx = CGContext(data: &bytes, width: w, height: h, bitsPerComponent: 8,
                                bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            ctx?.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            var count = 0
            for i in stride(from: 0, to: bytes.count, by: 4) {
                let r = Int(bytes[i]), g = Int(bytes[i + 1]), b = Int(bytes[i + 2])
                if g > r + 15 && g > b + 15 { count += 1 }
            }
            return count
        }

        var sheetPairs: [(String, UIImage, UIImage)] = []
        var failures: [String] = []

        for kind in [StoryCardPalette.ThemeKind.light, .sepia, .dark, .black] {
            let palette = StoryCardPalette(kind: kind)

            for styleName in styles {
                ReaderAppearance.applyPreset(named: styleName, area: .grid)
                ReaderAppearance.set("dim", for: "sg_read")
                ReaderAppearance.set("on", for: "sg_dot")
                let config = StoryGridConfig.current()
                let canvasUI = styleName == "borderless" ? palette.canvasUI : palette.gridCanvasUI
                let canvasRGB = rgbTuple(canvasUI)

                let story = makeStory(score: 0)
                let root = AnyView(
                    StyledGridStoryCard(story: story, cache: cache, config: config,
                                        palette: palette, ordinal: 1, isCompact: true)
                        .padding(6)
                        .frame(width: cardSize.width, height: cardSize.height)
                        .background(Color(canvasUI))
                )
                let host = UIHostingController(rootView: root)
                let unreadImg = snapshotInWindow(host)

                // Flip story.isRead live as mark-read-on-scroll does and wait for the 0.28s smooth fade to finish.
                story.isRead = true
                let photoRect = styleName == "sidecar"
                    ? CGRect(x: 12, y: 24, width: 52, height: 70)
                    : (styleName == "colorhead"
                       ? CGRect(x: 24, y: 80, width: 140, height: 48)
                       : CGRect(x: 24, y: 24, width: 140, height: 60))
                let u = avgRGB(unreadImg, rect: photoRect)
                let uLum = 0.299 * u.r + 0.587 * u.g + 0.114 * u.b
                let uDist = hypot(u.r - canvasRGB.r, hypot(u.g - canvasRGB.g, u.b - canvasRGB.b))
                var readImg = snapshotInWindow(host, wait: StoryReadFade.duration + 0.14)
                var r = avgRGB(readImg, rect: photoRect)
                var rDist = hypot(r.r - canvasRGB.r, hypot(r.g - canvasRGB.g, r.b - canvasRGB.b))
                let fadeDeadline = Date().addingTimeInterval(1.0)
                while rDist >= uDist * 0.55 && Date() < fadeDeadline {
                    readImg = snapshotInWindow(host, wait: 0.06)
                    r = avgRGB(readImg, rect: photoRect)
                    rDist = hypot(r.r - canvasRGB.r, hypot(r.g - canvasRGB.g, r.b - canvasRGB.b))
                }
                if kind == .light {
                    sheetPairs.append((styleName, unreadImg, readImg))
                }
                let rLum = 0.299 * r.r + 0.587 * r.g + 0.114 * r.b

                if kind == .light || kind == .sepia {
                    if rLum < uLum - 5 || rLum < 80 {
                        failures.append("\(kind)/\(styleName) photo darkened/went black: unread=(\(Int(u.r)),\(Int(u.g)),\(Int(u.b))) lum=\(Int(uLum)) -> read=(\(Int(r.r)),\(Int(r.g)),\(Int(r.b))) lum=\(Int(rLum))")
                    }
                }
                if rDist >= uDist * 0.55 {
                    failures.append("\(kind)/\(styleName) photo did not fade cleanly toward canvas \(canvasRGB): dist \(Int(uDist)) -> \(Int(rDist))")
                }

                // Verify white card paper fades toward Light theme canvas (no bright #FFFFFF box left behind).
                if kind == .light && ["standard", "framed", "sidecar"].contains(styleName) {
                    let paperRect = styleName == "sidecar"
                        ? CGRect(x: 88, y: 90, width: 32, height: 10)
                        : CGRect(x: 150, y: 195, width: 20, height: 14)
                    let pu = avgRGB(unreadImg, rect: paperRect)
                    let pr = avgRGB(readImg, rect: paperRect)
                    let puDist = hypot(pu.r - canvasRGB.r, hypot(pu.g - canvasRGB.g, pu.b - canvasRGB.b))
                    let prDist = hypot(pr.r - canvasRGB.r, hypot(pr.g - canvasRGB.g, pr.b - canvasRGB.b))
                    if puDist < 10 {
                        failures.append("light/\(styleName) paper sample missed white card surface: unread=\(pu)")
                    }
                    if prDist >= puDist {
                        failures.append("light/\(styleName) card paper did not fade toward canvas: unread=\(pu) read=\(pr)")
                    }
                }

                // StoryCardPalette.swift fades StoryCardUnreadDot out when story.isRead changes.
                if kind == .light {
                    let focusStory = makeStory(score: 1)
                    let focusRoot = AnyView(
                        StyledGridStoryCard(story: focusStory, cache: cache, config: config,
                                            palette: palette, ordinal: 1, isCompact: true)
                            .padding(6)
                            .frame(width: cardSize.width, height: cardSize.height)
                            .background(Color(canvasUI))
                    )
                    let focusHost = UIHostingController(rootView: focusRoot)
                    let focusUnread = snapshotInWindow(focusHost)
                    let greenUnread = countGreenPixels(focusUnread)
                    focusStory.isRead = true
                    let dotDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
                    var focusRead: UIImage
                    var greenRead: Int
                    repeat {
                        focusRead = snapshotInWindow(focusHost)
                        greenRead = countGreenPixels(focusRead)
                    } while greenRead > 0 && Date() < dotDeadline
                    if greenUnread < 8 || greenRead > 0 {
                        for (state, image) in [("unread", focusUnread), ("read", focusRead)] {
                            let attachment = XCTAttachment(image: image)
                            attachment.name = "light-\(styleName)-focus-\(state)"
                            add(attachment)
                        }
                    }
                    if greenUnread < 8 {
                        failures.append("light/\(styleName) expected visible green focus dot while unread (got \(greenUnread))")
                    }
                    if greenRead > 0 {
                        failures.append("light/\(styleName) StoryCardUnreadDot remained visible after live story.isRead flip (green pixels: \(greenUnread) -> \(greenRead))")
                    }
                }
            }
        }

        // Write contact sheet so we can visually inspect every Grid card unread vs read after the fix.
        let sheetW = Int(cardSize.width) * 4 + 40
        let sheetH = Int(cardSize.height) * 4 + 40
        let sheet = UIGraphicsImageRenderer(size: CGSize(width: sheetW, height: sheetH), format: format).image { ctx in
            UIColor.white.setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: sheetW, height: sheetH))
            for (idx, pair) in sheetPairs.enumerated() {
                let col = (idx % 2) * 2
                let row = idx / 2
                let x = col * Int(cardSize.width) + 10
                let y = row * Int(cardSize.height) + 10
                pair.1.draw(at: CGPoint(x: x, y: y))
                pair.2.draw(at: CGPoint(x: x + Int(cardSize.width), y: y))
                (pair.0 as NSString).draw(at: CGPoint(x: x + 4, y: y + 2),
                                          withAttributes: [.font: UIFont.boldSystemFont(ofSize: 11),
                                                           .foregroundColor: UIColor.black,
                                                           .backgroundColor: UIColor.white.withAlphaComponent(0.85)])
            }
        }
        try? sheet.pngData()?.write(to: URL(fileURLWithPath: "/Users/sclay/.gemini/antigravity-cli/brain/a5466aa7-47f5-42e4-9f8a-c3d06430a5fc/scratch/grid_read_after_light.png"))

        XCTAssertTrue(failures.isEmpty, "Grid read regressions:\n" + failures.joined(separator: "\n"))
    }

    @MainActor
    func test_gridAndMagazineReadCardsPreserveIdentityAndFadeViaStoryCacheRefresh() throws {
        ReaderAppearance.applyPreset(named: "standard", area: .grid)
        ReaderAppearance.set("dim", for: "sg_read")
        ReaderAppearance.applyPreset(named: "cover", area: .magazine)
        ReaderAppearance.set("dim", for: "sm_read")

        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let vividRed = UIGraphicsImageRenderer(size: CGSize(width: 240, height: 160), format: format).image { ctx in
            UIColor(red: 0.92, green: 0.22, blue: 0.15, alpha: 1.0).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 240, height: 160))
        }

        let app = FadeShellTestAppDelegate()
        app.stubImage = vividRed
        app.recentlyReadStories = NSMutableDictionary()
        app.unreadStoryHashes = NSMutableDictionary()
        app.selectedIntelligence = 0
        app.dictFeeds = ["42": ["id": "42", "feed_title": "Serious Eats", "favicon_color": "d64526", "favicon_fade": "e57255"]]
        let collection = StoriesCollection()
        collection.appDelegate = app
        let hash = "42:fade-shell-story"
        collection.setStories([[
            "story_hash": hash,
            "story_feed_id": 42,
            "story_title": "Smooth Fade Story",
            "story_content": "<p>Checking smooth read/unread transitions in Grid and Magazine.</p>",
            "story_timestamp": 1_800_000_000,
            "read_status": 0
        ]])
        app.storiesCollection = collection

        let cache = StoryCache(appDelegate: app)
        cache.motionSession.stopEntrances()
        cache.reload()
        let story = try XCTUnwrap(cache.before.first)
        let originalIdentity = ObjectIdentifier(story)

        let palette = StoryCardPalette(kind: .light)
        let cardSize = CGSize(width: 220, height: 240)
        let interaction = MagazineReadTestInteractionStub()
        let gridConfig = StoryGridConfig.current()

        let gridView = AnyView(
            GeometryReader { geo in
                StoryCardInteractiveShell(story: story,
                                          cache: cache,
                                          interaction: interaction,
                                          reader: geo,
                                          clipRadius: 12,
                                          shadowStyle: .card,
                                          palette: palette,
                                          readStyle: gridConfig.readStyle) {
                    StyledGridStoryCard(story: story, cache: cache, config: gridConfig,
                                        palette: palette, ordinal: 1, isCompact: true)
                }
                .padding(8)
            }
            .frame(width: cardSize.width, height: cardSize.height)
            .background(palette.gridCanvas)
        )

        let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        let window = scene.map { UIWindow(windowScene: $0) } ?? UIWindow(frame: CGRect(origin: .zero, size: cardSize))
        window.frame = CGRect(origin: .zero, size: cardSize)
        let host = UIHostingController(rootView: gridView)
        host.safeAreaRegions = []
        window.rootViewController = host
        window.makeKeyAndVisible()
        window.layoutIfNeeded()
        host.view.frame = window.bounds
        host.view.layoutIfNeeded()
        defer { window.isHidden = true; window.rootViewController = nil }

        func sampleRedDistance() -> Double {
            let img = UIGraphicsImageRenderer(size: cardSize, format: format).image { _ in
                window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
            }
            guard let cg = img.cgImage else { return 0 }
            let w = cg.width, h = cg.height
            var bytes = [UInt8](repeating: 0, count: w * h * 4)
            let ctx = CGContext(data: &bytes, width: w, height: h, bitsPerComponent: 8,
                                bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            ctx?.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            var sr = 0.0, sg = 0.0, sb = 0.0, n = 0.0
            for y in 24..<84 {
                for x in 32..<172 {
                    let i = (y * w + x) * 4
                    sr += Double(bytes[i]); sg += Double(bytes[i + 1]); sb += Double(bytes[i + 2]); n += 1
                }
            }
            let r = sr / n, g = sg / n, b = sb / n
            var cr: CGFloat = 0, cgC: CGFloat = 0, cb: CGFloat = 0, ca: CGFloat = 0
            palette.gridCanvasUI.getRed(&cr, green: &cgC, blue: &cb, alpha: &ca)
            return hypot(r - Double(cr) * 255, hypot(g - Double(cgC) * 255, b - Double(cb) * 255))
        }

        RunLoop.main.run(until: Date().addingTimeInterval(0.08))
        let unreadDist = sampleRedDistance()
        XCTAssertGreaterThan(unreadDist, 120, "Unread Grid card photo must render vividly before transition")

        // Trigger read through StoriesCollection + StoryCache.refreshReadState (exact swipe / scroll / context menu path).
        collection.markStoryRead(collection.activeFeedStories[0] as? [AnyHashable: Any])
        XCTAssertTrue(cache.refreshReadState(forStoryHash: hash))
        XCTAssertEqual(ObjectIdentifier(try XCTUnwrap(cache.before.first)), originalIdentity)
        XCTAssertTrue(story.isRead)

        let readDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        var readDist = sampleRedDistance()
        while readDist >= unreadDist * 0.48 && Date() < readDeadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            readDist = sampleRedDistance()
        }
        XCTAssertLessThan(readDist, unreadDist * 0.48, "Grid card wrapped in StoryCardInteractiveShell must fade to read opacity")

        // Reverse read -> unread through StoryCache.reload() and verify identity stays intact and full opacity returns.
        collection.markStoryUnread(collection.activeFeedStories[0] as? [AnyHashable: Any])
        cache.reload()
        XCTAssertEqual(ObjectIdentifier(try XCTUnwrap(cache.before.first)), originalIdentity)
        XCTAssertFalse(story.isRead)

        let unreadDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        var restoredDist = sampleRedDistance()
        while restoredDist <= unreadDist * 0.85 && Date() < unreadDeadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            restoredDist = sampleRedDistance()
        }
        XCTAssertGreaterThan(restoredDist, unreadDist * 0.85, "Marking unread must fade the preserved card back to full opacity")

        // Magazine layout rendered via FeedDetailMagazineContentView preserves identity and fades read <-> unread too.
        let magSize = CGSize(width: 390, height: 360)
        let magConfig = StoryMagazineConfig.current()
        let magView = AnyView(
            GeometryReader { geo in
                FeedDetailMagazineContentView(
                    interaction: interaction,
                    cache: cache,
                    config: magConfig,
                    palette: palette,
                    reader: geo,
                    storyViewID: "storyViewID",
                    makeNewStoriesRow: { _ in EmptyView() },
                    makeStoryView: { EmptyView() },
                    makeLoadingView: { EmptyView() }
                )
            }
            .frame(width: magSize.width, height: magSize.height)
            .background(palette.canvas)
        )
        window.frame = CGRect(origin: .zero, size: magSize)
        let magHost = UIHostingController(rootView: magView)
        magHost.safeAreaRegions = []
        window.rootViewController = magHost
        window.layoutIfNeeded()
        magHost.view.frame = window.bounds
        magHost.view.layoutIfNeeded()

        func sampleMagazineRedDistance() -> Double {
            let img = UIGraphicsImageRenderer(size: magSize, format: format).image { _ in
                window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
            }
            guard let cg = img.cgImage else { return 0 }
            let w = cg.width, h = cg.height
            var bytes = [UInt8](repeating: 0, count: w * h * 4)
            let ctx = CGContext(data: &bytes, width: w, height: h, bitsPerComponent: 8,
                                bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            ctx?.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
            var sr = 0.0, sg = 0.0, sb = 0.0, n = 0.0
            for y in 70..<140 {
                for x in 80..<280 {
                    let i = (y * w + x) * 4
                    sr += Double(bytes[i]); sg += Double(bytes[i + 1]); sb += Double(bytes[i + 2]); n += 1
                }
            }
            let r = sr / n, g = sg / n, b = sb / n
            var cr: CGFloat = 0, cgC: CGFloat = 0, cb: CGFloat = 0, ca: CGFloat = 0
            palette.canvasUI.getRed(&cr, green: &cgC, blue: &cb, alpha: &ca)
            return hypot(r - Double(cr) * 255, hypot(g - Double(cgC) * 255, b - Double(cb) * 255))
        }

        RunLoop.main.run(until: Date().addingTimeInterval(0.08))
        let magUnreadDist = sampleMagazineRedDistance()
        XCTAssertGreaterThan(magUnreadDist, 80, "Unread Magazine card photo must render vividly")

        collection.markStoryRead(collection.activeFeedStories[0] as? [AnyHashable: Any])
        cache.reload(story: story)
        XCTAssertEqual(ObjectIdentifier(try XCTUnwrap(cache.before.first)), originalIdentity)
        XCTAssertTrue(story.isRead)

        let magDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        var magReadDist = sampleMagazineRedDistance()
        while magReadDist >= magUnreadDist * 0.48 && Date() < magDeadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            magReadDist = sampleMagazineRedDistance()
        }
        XCTAssertLessThan(magReadDist, magUnreadDist * 0.48, "Magazine card must fade to read opacity while preserving Story identity")
    }
}

/// ReaderAppearanceTests.swift: Variant B per-feed/folder style & view scope overrides, Baseline-Delta resolution,
/// server `view_settings` sync, Wire/Quiet `dim` defaults, live Story Detail updates, and 375pt iPhone SE layout.
final class Test_ReaderAppearanceScopeAndSync: XCTestCase {
    private var savedDefaults: [String: Any] = [:]
    private var trackedKeys: [String] = []
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        trackedKeys = Array(Set(
            ReaderAppearanceArea.allCases.flatMap { ReaderAppearance.presetKeys(for: $0) }
                + [
                    ReaderAppearance.viewSettingsCacheKey,
                    ReaderAppearance.pinnedCustomizeKeysDefaultsKey,
                    ReaderAppearance.titleFontSizeKey,
                    ReaderAppearance.splitFontSizeKey,
                    ReaderAppearance.feedFontSizeKey,
                    "story_titles_position",
                    "42:story_titles_position",
                    "99:story_titles_position",
                    "folder:Cooking:story_titles_position",
                    "folder:everything:story_titles_position",
                    "social:123:story_titles_position",
                    "saved:design:story_titles_position",
                    "folder:read_stories:story_titles_position",
                    "folder:daily_briefing:story_titles_position",
                    "folder:trending:well_read:story_titles_position",
                ]
        ))
        savedDefaults = [:]
        for key in trackedKeys {
            if let value = defaults.object(forKey: key) {
                savedDefaults[key] = value
            }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
        ReaderAppearance.viewSettingPoster = nil
        ReaderAppearance.resetViewSettingSyncStateForTests()
    }

    override func tearDown() {
        ReaderAppearance.viewSettingPoster = nil
        ReaderAppearance.resetViewSettingSyncStateForTests()
        let defaults = UserDefaults.standard
        for key in trackedKeys {
            if let value = savedDefaults[key] {
                defaults.set(value, forKey: key)
            } else {
                defaults.removeObject(forKey: key)
            }
        }
        if let savedWidgetStyle {
            group?.set(savedWidgetStyle, forKey: "widget:story_style")
        } else {
            group?.removeObject(forKey: "widget:story_style")
        }
        super.tearDown()
    }

    @MainActor
    func test_canonicalViewSettingsFeedIdsMatchWebAndAndroidAcrossAllCollectionTypes() {
        let app = NewsBlurAppDelegate()
        let detail = DetailViewController()
        detail.appDelegate = app
        app.detailViewController = detail

        func makeCollection() -> StoriesCollection {
            let c = StoriesCollection()
            c.appDelegate = app
            c.reset()
            return c
        }

        // Empty collection -> nil
        XCTAssertNil(makeCollection().readerAppearanceScope)

        // Normal feed -> "42" with default accentHex #4C73D6 and rawFeedId "42"
        let feedCol = makeCollection()
        feedCol.activeFeed = ["id": 42, "feed_title": "Daring Fireball"]
        feedCol.activeFolder = "Tech"
        XCTAssertEqual(feedCol.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "42", name: "Daring Fireball", kind: "feed",
                                             accentHex: "#4C73D6", rawFeedId: "42"))

        // Normal feed with favicon_color -> normalized #RRGGBB accentHex + rawFeedId
        let coloredFeedCol = makeCollection()
        coloredFeedCol.activeFeed = ["id": 77, "feed_title": "Kitchn | Inspiring cooks, nourishing homes", "favicon_color": "d64526"]
        XCTAssertEqual(coloredFeedCol.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "77",
                                             name: "Kitchn | Inspiring cooks, nourishing homes",
                                             kind: "feed",
                                             accentHex: "#D64526",
                                             rawFeedId: "77"))
        XCTAssertFalse(coloredFeedCol.readerAppearanceScope?.name.hasPrefix("Just ") ?? true)
        XCTAssertFalse(coloredFeedCol.readerAppearanceScope?.name.hasPrefix("Only ") ?? true)

        // Folder -> "river:Cooking" with #4C73D6 accentHex and nil rawFeedId
        let folderCol = makeCollection()
        folderCol.isRiverView = true
        folderCol.activeFolder = "Cooking"
        XCTAssertEqual(folderCol.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "river:Cooking", name: "Cooking", kind: "folder",
                                             accentHex: "#4C73D6", rawFeedId: nil))

        // Nested folder -> leaf name "river:Swift"
        let nestedCol = makeCollection()
        nestedCol.isRiverView = true
        nestedCol.activeFolder = "Tech ▸ Swift"
        XCTAssertEqual(nestedCol.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "river:Swift", name: "Swift", kind: "folder",
                                             accentHex: "#4C73D6", rawFeedId: nil))

        // All Site Stories -> "river:" with #3B8A66 view accentHex
        let allCol = makeCollection()
        allCol.isRiverView = true
        allCol.activeFolder = "everything"
        XCTAssertEqual(allCol.readerAppearanceScope?.feedId, "river:")
        XCTAssertEqual(allCol.readerAppearanceScope?.kind, "view")
        XCTAssertEqual(allCol.readerAppearanceScope?.accentHex, "#3B8A66")
        XCTAssertNil(allCol.readerAppearanceScope?.rawFeedId)

        // Infrequent -> "river:infrequent"
        let infCol = makeCollection()
        infCol.isRiverView = true
        infCol.activeFolder = "infrequent"
        XCTAssertEqual(infCol.readerAppearanceScope?.feedId, "river:infrequent")
        XCTAssertEqual(infCol.readerAppearanceScope?.kind, "view")
        XCTAssertEqual(infCol.readerAppearanceScope?.accentHex, "#3B8A66")

        // All Shared Stories -> "river:blurblogs"
        let blurblogsCol = makeCollection()
        blurblogsCol.isRiverView = true
        blurblogsCol.isSocialRiverView = true
        blurblogsCol.activeFolder = "river_blurblogs"
        XCTAssertEqual(blurblogsCol.readerAppearanceScope?.feedId, "river:blurblogs")
        XCTAssertEqual(blurblogsCol.readerAppearanceScope?.accentHex, "#3B8A66")

        // Global Shared Stories -> "river:global"
        let globalCol = makeCollection()
        globalCol.isRiverView = true
        globalCol.isSocialRiverView = true
        globalCol.activeFolder = "river_global"
        XCTAssertEqual(globalCol.readerAppearanceScope?.feedId, "river:global")

        // Single Social feed (already prefixed "social:123" must NOT double-prefix)
        let socialPrefixed = makeCollection()
        socialPrefixed.isSocialView = true
        socialPrefixed.activeFeed = ["id": "social:123", "feed_title": "Sam's Blurblog"]
        XCTAssertEqual(socialPrefixed.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "social:123", name: "Sam's Blurblog", kind: "feed",
                                             accentHex: "#4C73D6", rawFeedId: nil))

        // Single Social feed (numeric user_id -> "social:456")
        let socialBare = makeCollection()
        socialBare.isSocialView = true
        socialBare.activeFeed = ["id": 456, "username": "alice"]
        XCTAssertEqual(socialBare.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "social:456", name: "alice", kind: "feed",
                                             accentHex: "#4C73D6", rawFeedId: nil))

        // Saved Stories (untagged -> "starred", tagged -> "starred:design")
        let savedCol = makeCollection()
        savedCol.isRiverView = true
        savedCol.isSavedView = true
        savedCol.activeFolder = "saved_stories"
        XCTAssertEqual(savedCol.readerAppearanceScope?.feedId, "starred")
        XCTAssertEqual(savedCol.readerAppearanceScope?.kind, "view")
        XCTAssertEqual(savedCol.readerAppearanceScope?.accentHex, "#3B8A66")

        let savedTagCol = makeCollection()
        savedTagCol.isSavedView = true
        savedTagCol.activeSavedStoryTag = "design"
        savedTagCol.activeFeed = ["id": "saved:design", "tag": "design"]
        XCTAssertEqual(savedTagCol.readerAppearanceScope,
                       ReaderAppearanceScope(feedId: "starred:design", name: "design", kind: "view",
                                             accentHex: "#3B8A66", rawFeedId: nil))

        // Read Stories -> "read"
        let readCol = makeCollection()
        readCol.isRiverView = true
        readCol.isReadView = true
        readCol.activeFolder = "read_stories"
        XCTAssertEqual(readCol.readerAppearanceScope?.feedId, "read")
        XCTAssertEqual(readCol.readerAppearanceScope?.accentHex, "#3B8A66")

        // Daily Briefing -> "river:daily-briefing"
        let briefingCol = makeCollection()
        briefingCol.isRiverView = true
        briefingCol.isDailyBriefing = true
        briefingCol.activeFolder = "daily_briefing"
        XCTAssertEqual(briefingCol.readerAppearanceScope?.feedId, "river:daily-briefing")
        XCTAssertEqual(briefingCol.readerAppearanceScope?.accentHex, "#3B8A66")

        // Trending -> "trending:well_read" (no double prefix)
        let trendingCol = makeCollection()
        trendingCol.isRiverView = true
        trendingCol.activeFolder = "trending:well_read"
        XCTAssertEqual(trendingCol.readerAppearanceScope?.feedId, "trending:well_read")
        XCTAssertEqual(trendingCol.readerAppearanceScope?.accentHex, "#3B8A66")

        // Dashboard -> nil
        detail.storyTitlesInDashboard = true
        XCTAssertNil(feedCol.readerAppearanceScope, "Dashboard must never expose a per-feed scope")
        detail.storyTitlesInDashboard = false
        XCTAssertEqual(feedCol.readerAppearanceScope?.feedId, "42")
    }

    func test_autoOverrideStyleAndVariantPromotionAndBaselineDeltaAcrossAllFourAreas() {
        var posted: [(path: String, params: [String: String])] = []
        ReaderAppearance.viewSettingPoster = { path, params, completion in
            posted.append((path, params))
            completion(true)
        }

        // Start with clean Standard globals across all 4 overridable areas while unscoped.
        for area in [ReaderAppearanceArea.titles, .magazine, .grid, .detail] {
            ReaderAppearance.applyGlobalStyle(named: "standard", area: area)
        }

        let feedA = ReaderAppearanceScope(feedId: "42", name: "Daring Fireball", kind: "feed", accentHex: "#4A525A", rawFeedId: "42")
        let feedB = ReaderAppearanceScope(feedId: "99", name: "Stratechery", kind: "feed", accentHex: "#114488", rawFeedId: "99")
        let folderCooking = ReaderAppearanceScope(feedId: "river:Cooking", name: "Cooking", kind: "folder", accentHex: "#4C73D6")

        // 1. Auto-override on Story Detail for Feed A (no separate "pin" step required!).
        ReaderAppearance.activeScopeOverride = feedA
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .detail))

        // Picking a variant on the global style (Standard -> Band) automatically creates an override without mutating global!
        ReaderAppearance.applyVariant("band", area: .detail)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail), "Picking non-global variant while scoped must auto-override")
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .detail).name, "standard")
        XCTAssertEqual(ReaderAppearance.globalVariant(for: .detail).id, "default")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "band")
        XCTAssertEqual(posted.last?.path, "/profile/set_view_setting")
        XCTAssertEqual(posted.last?.params["feed_style_detail_setting"], "standard")
        XCTAssertEqual(posted.last?.params["feed_style_detail_variant_setting"], "band")

        // Picking back the global variant (Classic strip / "default") automatically clears the override!
        posted.removeAll()
        ReaderAppearance.applyVariant("default", area: .detail)
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .detail), "Picking back global (style, variant) via applyVariant must auto-clear")
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "style_detail")

        // Picking Poster + Night automatically creates & updates Feed A's override without mutating global UserDefaults!
        posted.removeAll()
        ReaderAppearance.applyStyle(named: "poster", area: .detail)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail))
        ReaderAppearance.applyVariant("night", area: .detail)

        XCTAssertEqual(posted.last?.path, "/profile/set_view_setting")
        XCTAssertEqual(posted.last?.params["feed_id"], "42")
        XCTAssertEqual(posted.last?.params["feed_style_detail_setting"], "poster")
        XCTAssertEqual(posted.last?.params["feed_style_detail_variant_setting"], "night")

        // Global remains Standard + No tint, while Feed A resolves Poster + Night + dark tint via Baseline-Delta!
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .detail).name, "standard")
        XCTAssertEqual(ReaderAppearance.globalVariant(for: .detail).id, "default")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "night")
        XCTAssertEqual(ReaderAppearance.value("sd_header"), "poster")
        XCTAssertEqual(ReaderAppearance.value("sd_variant"), "night")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "dark", "Overridden Poster must automatically get dark tint")
        XCTAssertEqual(ReaderAppearance.value("sd_tags"), "outline", "Night variant must apply its outline tags")
        XCTAssertEqual(ReaderAppearance.value("sd_tsize"), "l", "Structural key sd_tsize must come from Poster baseline")
        XCTAssertTrue(ReaderAppearance.storyHeaderDrawsSite)
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail), "Freshly overridden Poster+Night must not show as Modified")

        // Tapping `No tint` (sd_tint = "none") on overridden Poster must take immediate effect without sticking!
        ReaderAppearance.set("none", for: "sd_tint")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "none", "Pinned Customize key sd_tint=none must override Poster dark tint immediately")
        XCTAssertTrue(ReaderAppearance.storyBodyClasses.components(separatedBy: " ").contains("NB-sd-tint-none"))
        XCTAssertTrue(ReaderAppearance.isModified(for: .detail))

        // Reset resets Customize back to baseline (restoring Poster's dark tint) while PRESERVING Feed A's Poster+Night override!
        ReaderAppearance.resetStyle(for: .detail)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "night")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "dark")
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail))

        // Feed B has no override -> cleanly gets global Standard + No tint.
        ReaderAppearance.activeScopeOverride = feedB
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .detail))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "standard")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "none")
        XCTAssertFalse(ReaderAppearance.storyHeaderDrawsSite)

        // Give Feed B its own Story Detail override (Gazette) so we can prove promoting Feed A keeps Feed B intact!
        ReaderAppearance.applyStyle(named: "gazette", area: .detail)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "gazette")

        // Promote Feed A's Poster + Night to global default (`Use as default for Stories`):
        // - Global UserDefaults becomes Poster + Night (with dark tint)
        // - Feed A's override is cleared locally & via /profile/clear_view_setting
        // - Feed B's Gazette override stays 100% intact!
        ReaderAppearance.activeScopeOverride = feedA
        posted.removeAll()
        ReaderAppearance.promoteStyleToGlobalDefault(for: .detail)
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .detail), "Promote must clear active feed's override")
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .detail).name, "poster")
        XCTAssertEqual(ReaderAppearance.globalVariant(for: .detail).id, "night")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "night")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "dark")
        XCTAssertFalse(ReaderAppearance.isModified(for: .detail))
        XCTAssertEqual(posted.count, 1)
        XCTAssertEqual(posted[0].path, "/profile/clear_view_setting")
        XCTAssertEqual(posted[0].params["feed_id"], "42")
        XCTAssertEqual(posted[0].params["view_setting_type"], "style_detail")

        // Feed B still keeps its Gazette override!
        ReaderAppearance.activeScopeOverride = feedB
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "gazette")

        // Reset global back to Standard using applyGlobalStyle while scoped (must NOT touch Feed B's override!).
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .detail)
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .detail).name, "standard")
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .detail))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "gazette")

        // Picking back global Standard + default via applyStyle automatically clears Feed B's override!
        posted.removeAll()
        ReaderAppearance.applyStyle(named: "standard", area: .detail)
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .detail), "Picking global style while scoped must auto-clear override")
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["feed_id"], "99")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "style_detail")

        // 2. Folder auto-overrides across List (.titles), Magazine (.magazine), and Grid (.grid).
        ReaderAppearance.activeScopeOverride = folderCooking
        ReaderAppearance.applyStyle(named: "wire", area: .titles)
        ReaderAppearance.applyVariant("titles-only", area: .titles)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .titles))
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .titles).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "wire")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "titles-only")
        XCTAssertEqual(ReaderAppearance.value("st_bar"), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewTextKey), "title")
        XCTAssertEqual(ReaderAppearance.value("st_read"), "dim")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        ReaderAppearance.applyStyle(named: "broadsheet", area: .magazine)
        ReaderAppearance.applyVariant("sunday", area: .magazine)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .magazine))
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .magazine).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .magazine).name, "broadsheet")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .magazine).id, "sunday")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "alt")
        XCTAssertEqual(ReaderAppearance.value("sm_bar"), "rule")
        XCTAssertEqual(ReaderAppearance.value("sm_tag"), "off")
        // Global sm_image="none" hides Magazine images even on overridden Broadsheet.
        ReaderAppearance.set("none", for: "sm_image_toggle")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "none")
        ReaderAppearance.resetStyle(for: .magazine)
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "alt")

        ReaderAppearance.applyStyle(named: "cover", area: .grid)
        ReaderAppearance.applyVariant("duotone", area: .grid)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .grid))
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .grid).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .grid).name, "cover")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .grid).id, "duotone")
        XCTAssertEqual(ReaderAppearance.value("sg_site"), "off")
        XCTAssertEqual(ReaderAppearance.value("sg_bar"), "none")
        XCTAssertEqual(ReaderAppearance.value("sg_size"), "l")

        // Feed B remains untouched on Standard across all three story title areas.
        ReaderAppearance.activeScopeOverride = feedB
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "standard")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "small_right")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .magazine).name, "standard")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "right")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .grid).name, "standard")
        XCTAssertEqual(ReaderAppearance.value("sg_site"), "on")

        // 3. Feeds (.feeds) and unscoped (activeScope == nil) continue editing global UserDefaults directly!
        posted.removeAll()
        ReaderAppearance.applyStyle(named: "ledger", area: .feeds)
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .feeds).name, "ledger")
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .feeds))
        XCTAssertTrue(posted.isEmpty, ".feeds must edit global UserDefaults directly without posting view_settings")

        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.applyStyle(named: "gazette", area: .titles)
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .titles).name, "gazette")
        XCTAssertTrue(posted.isEmpty, "Unscoped applyStyle must edit global UserDefaults directly")
    }

    @MainActor
    func test_syncFromUserProfileAdoptsViewSettingsRespectsInFlightWritesAndMobileLayoutRule() {
        let defaults = UserDefaults.standard
        defaults.set(DetailViewController.LayoutValue.top, forKey: "99:story_titles_position")

        // 1. Adopting server view_settings syncs style overrides AND layout ("l") into storyTitlesPositionKey.
        let serverProfile: [AnyHashable: Any] = [
            "view_settings": [
                "42": [
                    "l": "grid",
                    "st": "gazette",
                    "stv": "front-page",
                    "sd": "tinted",
                    "sdv": "strong-bar",
                ],
                "river:Cooking": [
                    "l": "magazine",
                    "sm": "lead",
                    "smv": "full-hero",
                ],
                "99": [
                    "l": "split",
                ],
            ]
        ]
        ReaderAppearance.syncFromUserProfile(serverProfile)

        XCTAssertEqual(defaults.string(forKey: "42:story_titles_position"), DetailViewController.LayoutValue.grid)
        XCTAssertEqual(defaults.string(forKey: "folder:Cooking:story_titles_position"), DetailViewController.LayoutValue.magazine)
        XCTAssertEqual(defaults.string(forKey: "99:story_titles_position"), DetailViewController.LayoutValue.top,
                       "Server split layout must preserve existing titles_on_top position")

        ReaderAppearance.activeScopeOverride = ReaderAppearanceScope(feedId: "42", name: "Daring Fireball", kind: "feed")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "gazette")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "front-page")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "tinted")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "strong-bar")
        XCTAssertEqual(ReaderAppearance.value("sd_tint"), "light")

        // 2. In-flight write protection: stale /reader/feeds response must NOT clobber a just-made tap.
        var pendingCompletion: ((Bool) -> Void)?
        var posted: [(path: String, params: [String: String])] = []
        ReaderAppearance.viewSettingPoster = { path, params, completion in
            posted.append((path, params))
            pendingCompletion = completion
        }

        let staleSerial = ReaderAppearance.profileRequestStarted()
        ReaderAppearance.applyStyle(named: "poster", area: .detail) // in-flight write
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")

        // Stale server response arrives while write is still in flight -> must keep "poster".
        ReaderAppearance.syncFromUserProfile(serverProfile, requestSerial: staleSerial)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")

        // Complete the write; stale response that started before settle STILL cannot clobber "poster".
        pendingCompletion?(true)
        pendingCompletion = nil
        ReaderAppearance.syncFromUserProfile(serverProfile, requestSerial: staleSerial)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "poster")

        // Fresh request started AFTER write settled adopts the new server value cleanly.
        let freshSerial = ReaderAppearance.profileRequestStarted()
        let updatedProfile: [AnyHashable: Any] = [
            "view_settings": [
                "42": ["sd": "dossier", "sdv": "grid-2x2"]
            ]
        ]
        ReaderAppearance.syncFromUserProfile(updatedProfile, requestSerial: freshSerial)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .detail).name, "dossier")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .detail).id, "grid-2x2")
        XCTAssertNil(defaults.object(forKey: "42:story_titles_position"),
                     "Removing 'l' on server must clear local storyTitlesPositionKey override")

        // 3. Compact iPhone should_save_mobile_layout rule:
        // Feed 99 has desktop "split" stored on server -> tapping List on compact iPhone must NOT overwrite server "split"!
        ReaderAppearance.viewSettingPoster = { path, params, completion in
            posted.append((path, params))
            completion(true)
        }
        let splitServerProfile: [AnyHashable: Any] = ["view_settings": ["99": ["l": "split"]]]
        let serialAfterSplit = ReaderAppearance.profileRequestStarted()
        ReaderAppearance.syncFromUserProfile(splitServerProfile, requestSerial: serialAfterSplit)

        ReaderAppearance.activeScopeOverride = ReaderAppearanceScope(feedId: "99", name: "Stratechery", kind: "feed")
        posted.removeAll()
        ReaderTitlesViewMode.list.applyToActiveFeedIfPossible(compactPhone: true)
        XCTAssertTrue(posted.isEmpty, "Compact iPhone selecting List must NOT overwrite desktop split layout on server")

        // Selecting Magazine on compact iPhone DOES sync "magazine", and then switching back to List DOES sync "list"!
        ReaderTitlesViewMode.magazine.applyToActiveFeedIfPossible(compactPhone: true)
        XCTAssertEqual(posted.last?.path, "/profile/set_view_setting")
        XCTAssertEqual(posted.last?.params["feed_layout_setting"], "magazine")

        ReaderTitlesViewMode.list.applyToActiveFeedIfPossible(compactPhone: true)
        XCTAssertEqual(posted.last?.path, "/profile/set_view_setting")
        XCTAssertEqual(posted.last?.params["feed_layout_setting"], "list")

        // 4. Clear layout override (`×`) and Make default update UserDefaults + call /profile/clear_view_setting.
        ReaderTitlesViewMode.grid.applyToActiveFeedIfPossible(compactPhone: false)
        XCTAssertTrue(ReaderTitlesViewMode.hasLayoutOverride(compactPhone: false))

        posted.removeAll()
        let reverted = ReaderTitlesViewMode.clearLayoutOverrideForActiveFeed(compactPhone: false)
        XCTAssertEqual(reverted, .split)
        XCTAssertFalse(ReaderTitlesViewMode.hasLayoutOverride(compactPhone: false))
        XCTAssertNil(defaults.string(forKey: "99:story_titles_position"))
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "layout_feed")
        XCTAssertEqual(posted.last?.params["feed_id"], "99")

        // Make default promotes Grid to global story_titles_position and clears feed 99's override.
        ReaderTitlesViewMode.grid.applyToActiveFeedIfPossible(compactPhone: false)
        XCTAssertTrue(ReaderTitlesViewMode.hasLayoutOverride(compactPhone: false))
        posted.removeAll()
        ReaderTitlesViewMode.makeLayoutDefaultForActiveFeed(.grid, compactPhone: false)
        XCTAssertEqual(defaults.string(forKey: "story_titles_position"), DetailViewController.LayoutValue.grid)
        XCTAssertNil(defaults.string(forKey: "99:story_titles_position"))
        XCTAssertFalse(ReaderTitlesViewMode.hasLayoutOverride(compactPhone: false))
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "layout_feed")
    }

    func test_wireAndQuietDefaultToDimAndNoStyleDefaultsToWeightOrSoft() {
        ReaderAppearance.applyStyle(named: "wire", area: .titles)
        XCTAssertEqual(ReaderAppearance.value("st_read"), "dim", "Wire must default st_read to dim")

        ReaderAppearance.applyStyle(named: "quiet", area: .magazine)
        XCTAssertEqual(ReaderAppearance.value("sm_read"), "dim", "Quiet Essay must default sm_read to dim")

        let readAreas: [(ReaderAppearanceArea, String)] = [
            (.split, "ss_read"),
            (.titles, "st_read"),
            (.magazine, "sm_read"),
            (.grid, "sg_read"),
        ]
        for (area, key) in readAreas {
            for style in ReaderAppearance.presets(for: area) {
                for variant in style.variants {
                    let baseline = ReaderAppearance.styleBaseline(for: area, style: style, variant: variant)
                    let readVal = baseline[key] ?? ""
                    XCTAssertNotEqual(readVal, "weight", "\(area).\(style.name):\(variant.id) must not default \(key) to weight")
                    XCTAssertNotEqual(readVal, "soft", "\(area).\(style.name):\(variant.id) must not default \(key) to soft")
                    XCTAssertEqual(readVal, "dim", "\(area).\(style.name):\(variant.id) should default \(key) to dim")
                }
            }
        }
    }

    @MainActor
    func test_liveStoryDetailHeaderAndBodyClassesUpdateOnFeedSwitchAndOverride() throws {
        ReaderAppearance.applyStyle(named: "standard", area: .detail)

        let app = NewsBlurAppDelegate()
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.appDelegate = app
        app.storiesCollection.isRiverView = false
        app.dictFeeds = [
            "42": [
                "id": "42",
                "feed_title": "Daring Fireball",
                "favicon_color": "4a525a",
                "favicon_fade": "6a727a",
                "favicon_border": "2a323a",
                "favicon_text_color": "white",
            ],
            "99": [
                "id": "99",
                "feed_title": "Stratechery",
                "favicon_color": "114488",
                "favicon_fade": "225599",
                "favicon_border": "003366",
                "favicon_text_color": "white",
            ],
        ]

        let page = StoryDetailViewController()
        page.appDelegate = app
        page.loadViewIfNeeded()
        page.view.frame = CGRect(x: 0, y: 0, width: 390, height: 700)
        let webView = BandStickyHeaderWebView(frame: page.view.bounds)
        page.webView = webView
        page.view.addSubview(webView)
        page.activeStory = NSMutableDictionary(dictionary: [
            "story_hash": "42:abc",
            "story_feed_id": 42,
            "story_title": "A story",
            "story_timestamp": 1_800_000_000,
            "story_permalink": "https://example.com/story",
            "story_content": "<p>Words</p>",
        ])

        // Feed 42 gets a Story Detail override to Poster (hides native feedTitleGradient; body classes get NB-sd-header-poster & NB-sd-tint-dark).
        ReaderAppearance.setStyleOverride(style: "poster", variant: "default", for: .detail, feedId: "42")
        ReaderAppearance.syncActiveScope(feedId: "42", name: "Daring Fireball", kind: "feed")
        page.drawFeedGradient()
        XCTAssertTrue(try XCTUnwrap(page.feedTitleGradient).isHidden, "Poster override must hide native sticky feed bar")
        XCTAssertTrue(ReaderAppearance.storyBodyClasses.contains("NB-sd-header-poster"))
        XCTAssertTrue(ReaderAppearance.storyBodyClasses.contains("NB-sd-tint-dark"))

        // Switching active scope to Feed 99 (no override -> global Standard) must automatically unhide native feed bar!
        ReaderAppearance.syncActiveScope(feedId: "99", name: "Stratechery", kind: "feed")
        XCTAssertFalse(try XCTUnwrap(page.feedTitleGradient).isHidden,
                       "Switching to a feed without a Story Detail override must restore the native Standard feed bar")
        XCTAssertTrue(ReaderAppearance.storyBodyClasses.contains("NB-sd-header-standard"))
        XCTAssertTrue(ReaderAppearance.storyBodyClasses.contains("NB-sd-tint-none"))
    }

    @MainActor
    func test_parallelH4ScopeBarsAndAccentSpineRenderWithoutClippingAt375pt() async throws {
        guard #available(iOS 16.0, *) else { return }

        let longFeedScope = ReaderAppearanceScope(
            feedId: "42",
            name: "Kitchn | Inspiring cooks, nourishing homes",
            kind: "feed",
            accentHex: "#D64526",
            rawFeedId: "42"
        )
        let shortFeedScope = ReaderAppearanceScope(
            feedId: "99",
            name: "Daring Fireball",
            kind: "feed",
            accentHex: "#4A525A",
            rawFeedId: "99"
        )
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .magazine)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .detail)

        ReaderAppearance.activeScopeOverride = longFeedScope
        // Auto-override Magazine style to Broadsheet & Detail style to Poster, and mark Magazine modified so `↺ Reset` renders too!
        ReaderAppearance.applyStyle(named: "broadsheet", area: .magazine)
        ReaderAppearance.applyStyle(named: "poster", area: .detail)
        ReaderAppearance.set("tight", for: "sm_spacing")
        // Override feed 42's layout to Magazine so BOTH View and Styles H4 bars render in overridden state!
        UserDefaults.standard.set(DetailViewController.LayoutValue.left, forKey: "story_titles_position")
        UserDefaults.standard.set(DetailViewController.LayoutValue.magazine, forKey: "42:story_titles_position")

        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        let width: CGFloat = 375
        let height: CGFloat = 667
        window.frame = CGRect(x: 0, y: 0, width: width, height: height)
        defer {
            window.isHidden = true
            window.rootViewController = nil
            previousWindow?.makeKey()
        }

        func renderAndCollectFrames(area: ReaderAppearanceArea, mode: ReaderTitlesViewMode? = nil) async -> (frames: [String: CGRect], image: UIImage) {
            var collected: [String: CGRect] = [:]
            let model = ReaderAppearanceModel(area: area)
            if let mode {
                model.titlesViewMode = mode
            }
            let host = UIHostingController(rootView: ReaderAppearanceView(model: model, dismiss: {}, onFramesChange: { frames in
                collected = frames
            }))
            host.safeAreaRegions = []
            window.rootViewController = host
            window.makeKeyAndVisible()
            host.view.frame = window.bounds
            host.view.setNeedsLayout()
            host.view.layoutIfNeeded()
            let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while collected.isEmpty && area != .feeds && ReaderAppearance.activeScope != nil && Date() < deadline {
                RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            }
            host.view.setNeedsLayout()
            host.view.layoutIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))

            let image = UIGraphicsImageRenderer(bounds: host.view.bounds).image { _ in
                host.view.drawHierarchy(in: host.view.bounds, afterScreenUpdates: true)
            }
            return (collected, image)
        }

        // 1. Worst-case 375pt iPhone SE with long feed title ("Kitchn | Inspiring cooks, nourishing homes"):
        //    Overridden Magazine View + Overridden Magazine Styles ("Use as default for Magazine") + `↺ Reset`.
        let magResult = await renderAndCollectFrames(area: .magazine, mode: .magazine)
        XCTAssertGreaterThan(magResult.image.size.width, 0)

        let viewBar = try XCTUnwrap(magResult.frames["appearance-view-scope-bar"], "View H4 scope bar must render")
        let viewName = try XCTUnwrap(magResult.frames["appearance-view-scope-name"], "View H4 feed name must render")
        let viewPromote = try XCTUnwrap(magResult.frames["appearance-promote-view"], "View promote button must render")
        let viewClear = try XCTUnwrap(magResult.frames["appearance-clear-view-override"], "View clear button must render")
        let viewSpine = try XCTUnwrap(magResult.frames["appearance-view-accent-spine"], "View accent spine must render when overridden")

        let styleBar = try XCTUnwrap(magResult.frames["appearance-style-scope-bar"], "Styles H4 scope bar must render")
        let styleName = try XCTUnwrap(magResult.frames["appearance-style-scope-name"], "Styles H4 feed name must render")
        let stylePromote = try XCTUnwrap(magResult.frames["appearance-promote-style"], "Styles promote button must render")
        let styleClear = try XCTUnwrap(magResult.frames["appearance-clear-style-override"], "Styles clear button must render")
        let styleSpine = try XCTUnwrap(magResult.frames["appearance-style-accent-spine"], "Styles accent spine must render when overridden")
        let resetBtn = try XCTUnwrap(magResult.frames["appearance-reset-style"], "Compact Reset button must render when modified")

        // Old 2-segment scope pill IDs must be completely gone.
        XCTAssertNil(magResult.frames["appearance-scope-global"])
        XCTAssertNil(magResult.frames["appearance-scope-local"])
        XCTAssertNil(magResult.frames["appearance-scope-pill"])

        for (name, rect) in [
            ("appearance-view-scope-bar", viewBar),
            ("appearance-view-scope-name", viewName),
            ("appearance-promote-view", viewPromote),
            ("appearance-clear-view-override", viewClear),
            ("appearance-view-accent-spine", viewSpine),
            ("appearance-style-scope-bar", styleBar),
            ("appearance-style-scope-name", styleName),
            ("appearance-promote-style", stylePromote),
            ("appearance-clear-style-override", styleClear),
            ("appearance-style-accent-spine", styleSpine),
            ("appearance-reset-style", resetBtn),
        ] {
            XCTAssertGreaterThanOrEqual(rect.minX, -0.5, "\(name) clipped on left at 375pt: \(rect)")
            XCTAssertLessThanOrEqual(rect.maxX, width + 0.5, "\(name) clipped on right at 375pt: \(rect)")
        }

        // Long 42-char title triggers the clean 2-row H4 fallback: name + clear on row 1, promote on row 2, zero overlap & generous name width!
        XCTAssertGreaterThanOrEqual(styleName.width, 150, "Long feed title must not be crushed in H4 bar: \(styleName)")
        XCTAssertLessThanOrEqual(styleName.maxX, styleClear.minX + 1.0, "Styles feed name must not overlap × button")
        XCTAssertLessThanOrEqual(abs(styleName.midY - styleClear.midY), 6.0, "Styles feed name and × button share line 1 in 2-row H4 fallback")
        XCTAssertGreaterThan(stylePromote.minY, styleName.maxY - 1.0, "Styles Promote pill cleanly moves to line 2 when 42-char name won't fit on 1 line")
        XCTAssertGreaterThanOrEqual(viewName.width, 150, "Long feed title must not be crushed in View H4 bar: \(viewName)")
        XCTAssertLessThanOrEqual(viewName.maxX, viewClear.minX + 1.0, "View feed name must not overlap × button")
        XCTAssertGreaterThan(viewPromote.minY, viewName.maxY - 1.0, "View Promote pill cleanly moves to line 2 for 42-char name at 375pt")
        XCTAssertEqual(styleSpine.width, 2.5, accuracy: 0.5, "Left accent spine must be 2.5pt wide")

        // 2. Short feed title ("Daring Fireball") at 375pt stays on ONE crisp ~30pt horizontal row!
        ReaderAppearance.activeScopeOverride = shortFeedScope
        ReaderAppearance.applyStyle(named: "gazette", area: .titles)
        UserDefaults.standard.set(DetailViewController.LayoutValue.grid, forKey: "99:story_titles_position")
        let shortResult = await renderAndCollectFrames(area: .titles, mode: .grid)
        let shortStyleBar = try XCTUnwrap(shortResult.frames["appearance-style-scope-bar"])
        let shortStyleName = try XCTUnwrap(shortResult.frames["appearance-style-scope-name"])
        let shortStylePromote = try XCTUnwrap(shortResult.frames["appearance-promote-style"])
        let shortStyleClear = try XCTUnwrap(shortResult.frames["appearance-clear-style-override"])
        XCTAssertEqual(shortStyleBar.height, 30, accuracy: 2.0, "Short feed title should fit in single-row 30pt H4 bar at 375pt")
        XCTAssertLessThanOrEqual(abs(shortStyleName.midY - shortStylePromote.midY), 3.0, "Name and Promote share one row for short feed title")
        XCTAssertLessThanOrEqual(abs(shortStylePromote.midY - shortStyleClear.midY), 3.0, "Promote and × share one row for short feed title")
        XCTAssertLessThanOrEqual(shortStyleName.maxX, shortStylePromote.minX + 1.0)
        XCTAssertLessThanOrEqual(shortStylePromote.maxX, shortStyleClear.minX + 1.0)
        XCTAssertLessThanOrEqual(shortStyleClear.maxX, width + 0.5)

        // 3. Default (non-overridden) state renders neutral 30pt H4 bars without Promote/Clear buttons or accent spines.
        ReaderAppearance.clearStyleOverrideForActiveFeed(area: .titles)
        UserDefaults.standard.removeObject(forKey: "99:story_titles_position")
        let defaultResult = await renderAndCollectFrames(area: .titles, mode: .list)
        let defaultViewBar = try XCTUnwrap(defaultResult.frames["appearance-view-scope-bar"])
        let defaultStyleBar = try XCTUnwrap(defaultResult.frames["appearance-style-scope-bar"])
        XCTAssertEqual(defaultViewBar.height, 30, accuracy: 2.0)
        XCTAssertEqual(defaultStyleBar.height, 30, accuracy: 2.0)
        XCTAssertNil(defaultResult.frames["appearance-promote-view"])
        XCTAssertNil(defaultResult.frames["appearance-clear-view-override"])
        XCTAssertNil(defaultResult.frames["appearance-promote-style"])
        XCTAssertNil(defaultResult.frames["appearance-clear-style-override"])
        XCTAssertNil(defaultResult.frames["appearance-view-accent-spine"])
        XCTAssertNil(defaultResult.frames["appearance-style-accent-spine"])

        // 4. Story Detail shows Styles H4 scope bar and hides View H4 scope bar.
        ReaderAppearance.activeScopeOverride = longFeedScope
        let detailResult = await renderAndCollectFrames(area: .detail)
        XCTAssertNil(detailResult.frames["appearance-view-scope-bar"])
        XCTAssertNotNil(detailResult.frames["appearance-style-scope-bar"])
        XCTAssertNotNil(detailResult.frames["appearance-promote-style"])
        XCTAssertNotNil(detailResult.frames["appearance-clear-style-override"])
        XCTAssertNotNil(detailResult.frames["appearance-style-accent-spine"])

        // 5. Feeds hides Styles H4 scope bar completely.
        let feedsResult = await renderAndCollectFrames(area: .feeds)
        XCTAssertNil(feedsResult.frames["appearance-style-scope-bar"], "Feeds tab must never show per-feed H4 scope bar")
        XCTAssertNil(feedsResult.frames["appearance-view-scope-bar"])

        // 6. Dashboard (activeScope == nil) hides both View and Styles H4 scope bars.
        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.syncActiveScope(feedId: nil, name: nil, kind: nil)
        let dashResult = await renderAndCollectFrames(area: .titles, mode: .list)
        XCTAssertNil(dashResult.frames["appearance-view-scope-bar"], "Dashboard must hide View H4 scope bar")
        XCTAssertNil(dashResult.frames["appearance-style-scope-bar"], "Dashboard must hide Styles H4 scope bar")
    }

    @MainActor
    func test_splitAndListAreasHaveCompletelyIndependentStylesVariantsAndCustomizeSettings() throws {
        guard #available(iOS 16.0, *) else { return }

        // View modes map Split -> .split and List -> .titles independently.
        XCTAssertEqual(ReaderTitlesViewMode.split.area, .split)
        XCTAssertEqual(ReaderTitlesViewMode.list.area, .titles)
        XCTAssertEqual(ReaderTitlesViewMode.magazine.area, .magazine)
        XCTAssertEqual(ReaderTitlesViewMode.grid.area, .grid)
        XCTAssertTrue(ReaderAppearanceArea.split.isStoryTitles)
        XCTAssertEqual(ReaderAppearanceArea.split.topLevelArea, .titles)

        // Fresh defaults match List cleanly without showing as Modified.
        XCTAssertEqual(ReaderAppearance.value("ss_row"), "standard")
        XCTAssertEqual(ReaderAppearance.value("ss_variant"), "default")
        XCTAssertEqual(ReaderAppearance.value("ss_read"), "dim")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewTextKey), "medium")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "small_right")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitSpacingKey), "comfortable")
        XCTAssertFalse(ReaderAppearance.isModified(for: .split))

        // Global Style + Variant changes in Split never touch List, and vice versa.
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .split)

        ReaderAppearance.applyStyle(named: "duplex", area: .split)
        ReaderAppearance.applyVariant("img-right", area: .split)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "duplex")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .split).id, "img-right")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "default")

        ReaderAppearance.applyStyle(named: "wire", area: .titles)
        ReaderAppearance.applyVariant("titles-only", area: .titles)
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "wire")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "titles-only")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "duplex")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .split).id, "img-right")

        // Every Customize control in Split (ss_*) is completely independent of List (st_* / story_list_*).
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .split)
        ReaderAppearance.set("medium", for: ReaderAppearance.titleFontSizeKey)
        ReaderAppearance.set("medium", for: ReaderAppearance.splitFontSizeKey)

        let independentPairs: [(splitKey: String, listKey: String, splitVal: String, listVal: String)] = [
            ("ss_siteicon", "st_siteicon", "off", "on"),
            ("ss_site", "st_site", "off", "on"),
            ("ss_author", "st_author", "off", "on"),
            ("ss_time", "st_time", "off", "on"),
            ("ss_dot", "st_dot", "off", "on"),
            (ReaderAppearance.splitPreviewTextKey, ReaderAppearance.previewTextKey, "long", "title"),
            ("ss_title", "st_title", "regular", "bold"),
            ("ss_read", "st_read", "ghost", "weight"),
            (ReaderAppearance.splitSpacingKey, ReaderAppearance.titleSpacingKey, "tight", "airy"),
            (ReaderAppearance.splitFontSizeKey, ReaderAppearance.titleFontSizeKey, "xl", "xs"),
        ]
        for pair in independentPairs {
            ReaderAppearance.set(pair.listVal, for: pair.listKey)
            ReaderAppearance.set(pair.splitVal, for: pair.splitKey)
            XCTAssertEqual(ReaderAppearance.value(pair.splitKey), pair.splitVal, "\(pair.splitKey) must keep its Split choice")
            XCTAssertEqual(ReaderAppearance.value(pair.listKey), pair.listVal, "\(pair.listKey) must keep its List choice")
        }

        // Virtual image tier controls operate independently on ss_preview_images/ss_image vs story_list_preview_images_size/st_image.
        ReaderAppearance.set("none", for: "ss_image_tier")
        ReaderAppearance.set("large", for: "st_image_tier")
        XCTAssertEqual(ReaderAppearance.virtualValue(for: "ss_image_tier"), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.virtualValue(for: "st_image_tier"), "large")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "large_right")

        // Resetting Split restores Split defaults while preserving List's customizations intact.
        XCTAssertTrue(ReaderAppearance.isModified(for: .split))
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles))
        ReaderAppearance.resetStyle(for: .split)
        XCTAssertFalse(ReaderAppearance.isModified(for: .split))
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles), "Resetting Split must not reset List")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitSpacingKey), "comfortable")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.titleSpacingKey), "airy")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitFontSizeKey), "xl", "Reset preserves user-scoped ss_font_size")

        // Every Split Customize setting resolves to a dedicated icon matching List (none falls back to generic sliders).
        let splitSettings = ReaderAppearance.groups(for: .split, river: true).flatMap(\.settings)
        for setting in splitSettings {
            XCTAssertNotEqual(ReaderAppearanceIcon.name(forSetting: setting.key), "sliders",
                              "Split setting \(setting.key) must have a dedicated icon")
        }
    }

    func test_splitAndListPerFeedOverridesAndSyncAreIndependent() {
        var posted: [(path: String, params: [String: String])] = []
        ReaderAppearance.viewSettingPoster = { path, params, completion in
            posted.append((path, params))
            completion(true)
        }

        ReaderAppearance.applyGlobalStyle(named: "standard", area: .split)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)

        let feedA = ReaderAppearanceScope(feedId: "42", name: "Daring Fireball", kind: "feed", accentHex: "#4A525A", rawFeedId: "42")
        let feedB = ReaderAppearanceScope(feedId: "99", name: "Stratechery", kind: "feed", accentHex: "#114488", rawFeedId: "99")
        ReaderAppearance.activeScopeOverride = feedA

        // Override Split on Feed A -> posts feed_style_split_setting / feed_style_split_variant_setting (sp/spv).
        ReaderAppearance.applyStyle(named: "gazette", area: .split)
        ReaderAppearance.applyVariant("front-page", area: .split)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .split))
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .titles), "Split override must not create a List override")
        XCTAssertEqual(posted.last?.path, "/profile/set_view_setting")
        XCTAssertEqual(posted.last?.params["feed_style_split_setting"], "gazette")
        XCTAssertEqual(posted.last?.params["feed_style_split_variant_setting"], "front-page")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "gazette")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .split).id, "front-page")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "standard")
        XCTAssertEqual(ReaderAppearance.value("ss_size"), "xl")
        XCTAssertEqual(ReaderAppearance.value("st_size"), "m")

        // Override List on Feed A independently -> posts feed_style_titles_setting / feed_style_titles_variant_setting (st/stv).
        ReaderAppearance.applyStyle(named: "wire", area: .titles)
        ReaderAppearance.applyVariant("titles-only", area: .titles)
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .split))
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .titles))
        XCTAssertEqual(posted.last?.params["feed_style_titles_setting"], "wire")
        XCTAssertEqual(posted.last?.params["feed_style_titles_variant_setting"], "titles-only")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "gazette")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "wire")

        // Feed B remains on global Standard for both Split and List.
        ReaderAppearance.activeScopeOverride = feedB
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .split))
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .titles))
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "standard")

        // Promote Feed A's Split override -> updates global Split, clears style_split, keeps Feed A's List override intact!
        ReaderAppearance.activeScopeOverride = feedA
        posted.removeAll()
        ReaderAppearance.promoteStyleToGlobalDefault(for: .split)
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .split))
        XCTAssertTrue(ReaderAppearance.hasStyleOverride(for: .titles), "Promoting Split must keep List override intact")
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .split).name, "gazette")
        XCTAssertEqual(ReaderAppearance.globalVariant(for: .split).id, "front-page")
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .titles).name, "standard")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "wire")
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "style_split")

        // Clearing List override posts style_titles and does not touch Split.
        posted.removeAll()
        ReaderAppearance.clearStyleOverrideForActiveFeed(area: .titles)
        XCTAssertFalse(ReaderAppearance.hasStyleOverride(for: .titles))
        XCTAssertEqual(ReaderAppearance.globalStyle(for: .split).name, "gazette")
        XCTAssertEqual(posted.last?.path, "/profile/clear_view_setting")
        XCTAssertEqual(posted.last?.params["view_setting_type"], "style_titles")

        // Server view_settings sync adopts sp/spv independently from st/stv.
        let serverProfile: [AnyHashable: Any] = [
            "view_settings": [
                "99": [
                    "sp": "duplex",
                    "spv": "img-right",
                    "st": "inbox",
                    "stv": "no-thumb",
                ]
            ]
        ]
        ReaderAppearance.syncFromUserProfile(serverProfile)
        ReaderAppearance.activeScopeOverride = feedB
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .split).name, "duplex")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .split).id, "img-right")
        XCTAssertEqual(ReaderAppearance.currentStyle(for: .titles).name, "inbox")
        XCTAssertEqual(ReaderAppearance.currentVariant(for: .titles).id, "no-thumb")
    }

    @MainActor
    func test_activeTitlesAreaResolvesSplitOnPadAndListOnCompactPhoneAndStoryRowLayoutFollowsArea() {
        final class TestDetailViewController: DetailViewController {
            var stubIsPhone = false
            override var isPhone: Bool { stubIsPhone }
        }

        let app = NewsBlurAppDelegate()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFeed = ["id": 42, "feed_title": "Daring Fireball"]
        app.storiesCollection = collection

        let detail = TestDetailViewController()
        detail.appDelegate = app

        // iPad / Mac Catalyst (non-compact): left/top/bottom -> .split, list -> .titles, magazine -> .magazine, grid -> .grid, dashboard -> .titles.
        detail.stubIsPhone = false
        detail.isCompact = false
        for splitPos in [DetailViewController.LayoutValue.left, DetailViewController.LayoutValue.top, DetailViewController.LayoutValue.bottom] {
            UserDefaults.standard.set(splitPos, forKey: "42:story_titles_position")
            XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .split, "iPad \(splitPos) must resolve to .split")
        }
        UserDefaults.standard.set(DetailViewController.LayoutValue.list, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .titles, "iPad list must resolve to .titles")
        UserDefaults.standard.set(DetailViewController.LayoutValue.magazine, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .magazine)
        UserDefaults.standard.set(DetailViewController.LayoutValue.grid, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .grid)

        UserDefaults.standard.set(DetailViewController.LayoutValue.left, forKey: "42:story_titles_position")
        detail.storyTitlesInDashboard = true
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .titles, "Dashboard must always resolve to .titles")
        detail.storyTitlesInDashboard = false

        // Compact iPhone: always keeps linear layouts on .titles (List).
        detail.stubIsPhone = true
        detail.isCompact = true
        UserDefaults.standard.set(DetailViewController.LayoutValue.left, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .titles, "Compact iPhone left must stay on .titles")
        UserDefaults.standard.set(DetailViewController.LayoutValue.list, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .titles)
        UserDefaults.standard.set(DetailViewController.LayoutValue.magazine, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .magazine)
        UserDefaults.standard.set(DetailViewController.LayoutValue.grid, forKey: "42:story_titles_position")
        XCTAssertEqual(ReaderAppearance.liveActiveTitlesArea(detail: detail), .grid)

        // StoryRowLayout, StorySettings, and ReaderAppearance linear helpers resolve .split vs .titles cleanly.
        ReaderAppearance.applyGlobalStyle(named: "gazette", area: .split, variantId: "front-page")
        ReaderAppearance.set("ghost", for: "ss_read")
        ReaderAppearance.set("tight", for: ReaderAppearance.splitSpacingKey)
        ReaderAppearance.set("long", for: ReaderAppearance.splitPreviewTextKey)
        ReaderAppearance.set("off", for: "ss_dot")

        ReaderAppearance.applyGlobalStyle(named: "wire", area: .titles, variantId: "titles-only")
        ReaderAppearance.set("weight", for: "st_read")
        ReaderAppearance.set("airy", for: ReaderAppearance.titleSpacingKey)
        ReaderAppearance.set("title", for: ReaderAppearance.previewTextKey)
        ReaderAppearance.set("on", for: "st_dot")

        let settings = StorySettings()
        ReaderAppearance.activeTitlesAreaOverride = .split
        XCTAssertEqual(ReaderAppearance.activeLinearArea, .split)
        XCTAssertEqual(StoryRowLayout.name, "gazette")
        XCTAssertEqual(StoryRowLayout.variant, "front-page")
        XCTAssertTrue(StoryRowLayout.isFrontPage)
        XCTAssertFalse(StoryRowLayout.isWire)
        XCTAssertEqual(Double(ReaderAppearance.readOpacity), 0.12, accuracy: 0.0001)
        XCTAssertEqual(ReaderAppearance.titleComfortMargin, 0)
        XCTAssertEqual(ReaderAppearance.storyDotShift, 14)
        XCTAssertEqual(settings.content, .long)
        XCTAssertEqual(settings.spacing, .tight)

        ReaderAppearance.activeTitlesAreaOverride = .titles
        XCTAssertEqual(ReaderAppearance.activeLinearArea, .titles)
        XCTAssertEqual(StoryRowLayout.name, "wire")
        XCTAssertEqual(StoryRowLayout.variant, "titles-only")
        XCTAssertTrue(StoryRowLayout.isWire)
        XCTAssertFalse(StoryRowLayout.isFrontPage)
        XCTAssertEqual(Double(ReaderAppearance.readOpacity), 0.88, accuracy: 0.0001)
        XCTAssertEqual(ReaderAppearance.titleComfortMargin, 24)
        XCTAssertEqual(ReaderAppearance.storyDotShift, 0)
        XCTAssertEqual(settings.content, .title)
        XCTAssertEqual(settings.spacing, .airy)
    }

    @MainActor
    func test_splitAndListAppearanceViewCopyAndViewSwitcherBinding() {
        guard #available(iOS 16.0, *) else { return }

        XCTAssertEqual(ReaderAppearanceView.stylesSectionTitle(for: .split).uppercased(), "SPLIT STYLES")
        XCTAssertEqual(ReaderAppearanceView.styleGlobalSummary(for: .split, globalStyleTitle: "Standard"), "All Split views (Standard)")
        XCTAssertEqual(ReaderAppearanceView.stylePromoteTitle(for: .split), "Use as default for Split")

        XCTAssertEqual(ReaderAppearanceView.stylesSectionTitle(for: .titles).uppercased(), "LIST STYLES")
        XCTAssertEqual(ReaderAppearanceView.styleGlobalSummary(for: .titles, globalStyleTitle: "Standard"), "All List views (Standard)")
        XCTAssertEqual(ReaderAppearanceView.stylePromoteTitle(for: .titles), "Use as default for List")

        let model = ReaderAppearanceModel(area: .split)
        XCTAssertEqual(model.area, .split)
        model.selectTitlesView(.list, compactPhone: false)
        XCTAssertEqual(model.area, .titles)
        XCTAssertEqual(model.titlesViewMode, .list)
        XCTAssertEqual(model.lastTitlesArea, .titles)

        model.selectTitlesView(.split, compactPhone: false)
        XCTAssertEqual(model.area, .split)
        XCTAssertEqual(model.titlesViewMode, .split)
        XCTAssertEqual(model.lastTitlesArea, .split)
    }

    func test_bylinePositionWorksOnStackedStylesAndWireAndHidesOnFixedLayouts() {
        let defaults = UserDefaults.standard
        let trackedKeys = [
            "st_row", "st_variant", "st_place", "st_siteicon", "st_site", "st_author", "st_time",
            "ss_row", "ss_variant", "ss_place", "ss_siteicon", "ss_site", "ss_author", "ss_time",
            ReaderAppearance.previewTextKey, ReaderAppearance.previewImageKey,
            ReaderAppearance.splitPreviewTextKey, ReaderAppearance.splitPreviewImageKey,
            ReaderAppearance.pinnedCustomizeKeysDefaultsKey,
        ]
        var backup: [String: Any] = [:]
        for k in trackedKeys {
            if let v = defaults.object(forKey: k) { backup[k] = v }
        }
        defer {
            for k in trackedKeys {
                if let v = backup[k] { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
            }
            ReaderAppearance.activeScopeOverride = nil
        }
        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .split)

        func placeSetting(for area: ReaderAppearanceArea, river: Bool = true) -> ReaderAppearanceSetting? {
            let key = (area == .split) ? "ss_place" : "st_place"
            return ReaderAppearance.groups(for: area, river: river).flatMap(\.settings).first { $0.key == key }
        }

        // Standard: Above / Middle / Below / Split shown, Below active, Split & List independent.
        let stdPlace = placeSetting(for: .titles)
        XCTAssertNotNil(stdPlace)
        XCTAssertEqual(stdPlace?.options.map(\.value), ["above", "between", "below", "split"])
        XCTAssertEqual(stdPlace?.displayedValue, "below")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        ReaderAppearance.set("above", for: "st_place")
        XCTAssertEqual(ReaderAppearance.value("st_place"), "above")
        XCTAssertEqual(ReaderAppearance.value("ss_place"), "below")
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles))
        XCTAssertFalse(ReaderAppearance.isModified(for: .split))

        ReaderAppearance.resetStyle(for: .titles)
        XCTAssertEqual(ReaderAppearance.value("st_place"), "below")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        // Wire: shows Start / End (hides Middle), defaults to End, honors Start and hides when site icon & name are off.
        ReaderAppearance.applyGlobalStyle(named: "wire", area: .titles)
        let wirePlace = placeSetting(for: .titles)
        XCTAssertEqual(wirePlace?.options.map(\.value), ["above", "below"])
        XCTAssertEqual(wirePlace?.options.map(\.title), ["Start", "End"])
        XCTAssertEqual(wirePlace?.displayedValue, "below")

        ReaderAppearance.set("above", for: "st_place")
        XCTAssertEqual(ReaderAppearance.value("st_place"), "above")
        XCTAssertEqual(placeSetting(for: .titles)?.displayedValue, "above")

        ReaderAppearance.set("off", for: "st_siteicon")
        ReaderAppearance.set("off", for: "st_site")
        XCTAssertNil(placeSetting(for: .titles), "Wire hides Byline row when neither site icon nor site name is shown")
        ReaderAppearance.set("on", for: "st_site")
        XCTAssertNotNil(placeSetting(for: .titles))

        // Index (baseline st_place=between, preview=title): hides Middle, keeps Split, displays Below, and Above -> Below restores between.
        ReaderAppearance.applyGlobalStyle(named: "index", area: .titles)
        let indexPlace = placeSetting(for: .titles)
        XCTAssertEqual(indexPlace?.options.map(\.value), ["above", "below", "split"])
        XCTAssertEqual(indexPlace?.displayedValue, "below")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))
        ReaderAppearance.set("above", for: "st_place")
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles))
        ReaderAppearance.set("below", for: "st_place")
        XCTAssertEqual(ReaderAppearance.value("st_place"), "between")
        XCTAssertFalse(ReaderAppearance.isModified(for: .titles))

        // Fixed-geometry styles hide Byline; Gazette Broadsheet & Card Side thumb keep it.
        let expectedVisibility: [(String, String, Bool)] = [
            ("gazette", "default", true),
            ("gazette", "front-page", false),
            ("card", "default", true),
            ("card", "banner", false),
            ("timeline", "default", false),
            ("dateline", "default", false),
            ("block", "default", false),
            ("cover", "default", false),
            ("duplex", "default", false),
        ]
        for (style, variant, shouldShow) in expectedVisibility {
            ReaderAppearance.applyGlobalStyle(named: style, area: .titles, variantId: variant)
            XCTAssertEqual(placeSetting(for: .titles) != nil, shouldShow, "\(style):\(variant) Byline visibility")
        }
    }

    @MainActor
    func test_splitBylineAndCustomizableOrderAcrossListAndSplit() {
        let defaults = UserDefaults.standard
        let trackedKeys = [
            "st_row", "st_variant", "st_place", "st_order", "st_meta", "st_siteicon", "st_site", "st_author", "st_time",
            "ss_row", "ss_variant", "ss_place", "ss_order", "ss_meta", "ss_siteicon", "ss_site", "ss_author", "ss_time",
            ReaderAppearance.previewTextKey, ReaderAppearance.splitPreviewTextKey,
            ReaderAppearance.pinnedCustomizeKeysDefaultsKey,
        ]
        var backup: [String: Any] = [:]
        for k in trackedKeys {
            if let v = defaults.object(forKey: k) { backup[k] = v }
        }
        let savedAreaOverride = ReaderAppearance.activeTitlesAreaOverride
        let savedScopeOverride = ReaderAppearance.activeScopeOverride
        defer {
            for k in trackedKeys {
                if let v = backup[k] { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
            }
            ReaderAppearance.activeTitlesAreaOverride = savedAreaOverride
            ReaderAppearance.activeScopeOverride = savedScopeOverride
        }

        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.activeTitlesAreaOverride = .titles
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .split)

        func setting(_ key: String, for area: ReaderAppearanceArea, river: Bool = true) -> ReaderAppearanceSetting? {
            ReaderAppearance.groups(for: area, river: river).flatMap(\.settings).first { $0.key == key }
        }

        // 1. Order control appears directly after Byline when both Author & Date are on, and defaults to Author · Date.
        let listSettings = ReaderAppearance.groups(for: .titles, river: true).flatMap(\.settings).map(\.key)
        let placeIdx = listSettings.firstIndex(of: "st_place")
        let orderIdx = listSettings.firstIndex(of: "st_order")
        XCTAssertNotNil(placeIdx)
        XCTAssertEqual(orderIdx, placeIdx.map { $0 + 1 }, "Order row must sit directly under Byline")
        let orderSetting = setting("st_order", for: .titles)
        XCTAssertEqual(orderSetting?.options.map(\.value), ["author-date", "date-author"])
        XCTAssertEqual(orderSetting?.defaultOptionValue, "author-date")
        XCTAssertFalse(ReaderAppearance.bylineOrderIsDateFirst)

        // Switching Order to date-author stays independent between List (st_order) and Split (ss_order).
        ReaderAppearance.set("date-author", for: "st_order")
        XCTAssertTrue(ReaderAppearance.bylineOrderIsDateFirst)
        XCTAssertEqual(ReaderAppearance.value("st_order"), "date-author")
        XCTAssertEqual(ReaderAppearance.value("ss_order"), "author-date")
        XCTAssertTrue(ReaderAppearance.isModified(for: .titles))
        XCTAssertFalse(ReaderAppearance.isModified(for: .split))

        ReaderAppearance.activeTitlesAreaOverride = .split
        XCTAssertFalse(ReaderAppearance.bylineOrderIsDateFirst)
        ReaderAppearance.set("date-author", for: "ss_order")
        XCTAssertTrue(ReaderAppearance.bylineOrderIsDateFirst)
        ReaderAppearance.resetStyle(for: .split)
        XCTAssertEqual(ReaderAppearance.value("ss_order"), "author-date")
        XCTAssertFalse(ReaderAppearance.bylineOrderIsDateFirst)

        // 2. Order visibility rules: hidden when Author off, Date off, Dateline, or st_meta == time (Inbox/Chip).
        ReaderAppearance.activeTitlesAreaOverride = .titles
        ReaderAppearance.set("off", for: "st_author")
        XCTAssertNil(setting("st_order", for: .titles), "Order must hide when Author is off")
        ReaderAppearance.set("on", for: "st_author")
        ReaderAppearance.set("off", for: "st_time")
        XCTAssertNil(setting("st_order", for: .titles), "Order must hide when Date is off")
        ReaderAppearance.set("on", for: "st_time")
        XCTAssertNotNil(setting("st_order", for: .titles))

        ReaderAppearance.applyGlobalStyle(named: "dateline", area: .titles)
        XCTAssertNil(setting("st_order", for: .titles), "Dateline puts Date in the clock rail so Order hides")
        ReaderAppearance.applyGlobalStyle(named: "inbox", area: .titles)
        ReaderAppearance.set("on", for: "st_author")
        XCTAssertNil(setting("st_order", for: .titles), "Inbox pins Date to trailing edge (st_meta=time) so Order hides")

        // Wire hides Split in Byline and collapses stored "split" to End ("below").
        ReaderAppearance.applyGlobalStyle(named: "wire", area: .titles)
        ReaderAppearance.set("on", for: "st_site")
        ReaderAppearance.set("split", for: "st_place")
        let wirePlace = setting("st_place", for: .titles)
        XCTAssertEqual(wirePlace?.options.map(\.value), ["above", "below"])
        XCTAssertEqual(wirePlace?.displayedValue, "below")

        // 3. Split geometry: river reserves BOTH top site band and bottom author/date band;
        // single-feed and site-name-off omit top band and match Below cleanly.
        ReaderAppearance.applyGlobalStyle(named: "standard", area: .titles)
        let style = NSMutableParagraphStyle()
        style.lineBreakMode = .byWordWrapping
        style.lineHeightMultiple = 0.95

        let belowHeightRiver = StoryTextLayoutRequest(
            title: "Classic NewsBlur layout headline", preview: "Preview text snippet for height check.",
            contentWidth: 280, fontPointSize: 13, textSize: 2, shortTitles: false, river: true,
            comfortMargin: 10, riverPadding: ReaderAppearance.storyRowTopPadding(river: true, comfortMargin: 10),
            hasImage: false, read: false, paragraphStyle: style
        ).measure().fittedHeight

        ReaderAppearance.set("split", for: "st_place")
        XCTAssertTrue(ReaderAppearance.storyRowHasTopByline(river: true, layoutActive: true))
        XCTAssertTrue(ReaderAppearance.storyRowHasBottomByline(river: true, layoutActive: true))
        XCTAssertEqual(ReaderAppearance.storyRowTopPadding(river: true, comfortMargin: 10), 30)
        XCTAssertEqual(ReaderAppearance.storyRowBottomReserve(place: "split", river: true, layoutActive: true), 18)
        XCTAssertEqual(ReaderAppearance.storyRowHeightAdjustment(river: true, layoutActive: true), 20)

        let splitHeightRiver = StoryTextLayoutRequest(
            title: "Classic NewsBlur layout headline", preview: "Preview text snippet for height check.",
            contentWidth: 280, fontPointSize: 13, textSize: 2, shortTitles: false, river: true,
            comfortMargin: 10, riverPadding: ReaderAppearance.storyRowTopPadding(river: true, comfortMargin: 10),
            hasImage: false, read: false, paragraphStyle: style
        ).measure().fittedHeight
        XCTAssertGreaterThan(splitHeightRiver, belowHeightRiver, "Split in river view must reserve space for both top site row and bottom author/date row")

        // Single-feed view in Split mode: NO top band (matches classic NewsBlur).
        XCTAssertFalse(ReaderAppearance.storyRowHasTopByline(river: false, layoutActive: true))
        XCTAssertTrue(ReaderAppearance.storyRowHasBottomByline(river: false, layoutActive: true))
        XCTAssertEqual(ReaderAppearance.storyRowTopPadding(river: false, comfortMargin: 10), 0)
        XCTAssertEqual(ReaderAppearance.storyRowBottomReserve(place: "split", river: false, layoutActive: true), 18)
        XCTAssertEqual(ReaderAppearance.storyRowHeightAdjustment(river: false, layoutActive: true), 0)

        // River view with Site name off in Split mode: NO empty top band.
        ReaderAppearance.set("off", for: "st_site")
        XCTAssertFalse(ReaderAppearance.storyRowHasTopByline(river: true, layoutActive: true))
        XCTAssertTrue(ReaderAppearance.storyRowHasBottomByline(river: true, layoutActive: true))

        // River view with Site name on and Author + Date off: top band only, no empty bottom reserve.
        ReaderAppearance.set("on", for: "st_site")
        ReaderAppearance.set("off", for: "st_author")
        ReaderAppearance.set("off", for: "st_time")
        XCTAssertTrue(ReaderAppearance.storyRowHasTopByline(river: true, layoutActive: true))
        XCTAssertFalse(ReaderAppearance.storyRowHasBottomByline(river: true, layoutActive: true))
        XCTAssertEqual(ReaderAppearance.storyRowBottomReserve(place: "split", river: true, layoutActive: true), 4)
        XCTAssertEqual(ReaderAppearance.storyRowHeightAdjustment(river: true, layoutActive: true), 16)
    }

    func test_splitInheritsExplicitPreviewPreferencesAndPreferencesSyncUpdatesBothAreas() {
        let defaults = UserDefaults.standard
        let trackedKeys = [
            ReaderAppearance.previewTextKey, ReaderAppearance.previewImageKey,
            ReaderAppearance.splitPreviewTextKey, ReaderAppearance.splitPreviewImageKey,
            "st_image", "ss_image", ReaderAppearance.pinnedCustomizeKeysDefaultsKey,
        ]
        var backup: [String: Any] = [:]
        for k in trackedKeys {
            if let v = defaults.object(forKey: k) { backup[k] = v }
        }
        defer {
            for k in trackedKeys {
                if let v = backup[k] { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
            }
            ReaderAppearance.activeScopeOverride = nil
        }
        ReaderAppearance.activeScopeOverride = nil
        defaults.removeObject(forKey: ReaderAppearance.splitPreviewTextKey)
        defaults.removeObject(forKey: ReaderAppearance.splitPreviewImageKey)
        defaults.set("title", forKey: ReaderAppearance.previewTextKey)
        defaults.set("none", forKey: ReaderAppearance.previewImageKey)

        // Split inherits explicitly saved List preview preferences when ss_* keys are unset.
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewTextKey), "title")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.virtualValue(for: "ss_image_tier"), "none")

        // Mutating List image/preview via Style menu pins Split's inherited values first so Split stays independent.
        ReaderAppearance.set("medium", for: "st_image_tier")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "small_right")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")

        ReaderAppearance.set("long", for: ReaderAppearance.previewTextKey)
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewTextKey), "long")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewTextKey), "title")

        // Changing Preview images or Story title preview in Preferences syncs both List and Split.
        ReaderAppearance.syncPreferencesPreviewChange(key: ReaderAppearance.previewImageKey, value: "none")
        ReaderAppearance.syncPreferencesPreviewChange(key: ReaderAppearance.previewTextKey, value: "title")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewTextKey), "title")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewTextKey), "title")
    }

    @MainActor
    func test_duoFullscreenViewSwitcherExitsFullscreenForListMagazineGrid() {
        guard #available(iOS 16.0, *) else { return }
        guard let app = NewsBlurAppDelegate.shared else {
            XCTFail("Expected shared NewsBlurAppDelegate")
            return
        }

        let defaults = UserDefaults.standard
        let feedKey = "duo-switcher-test:story_titles_position"
        let passiveFeedKey = "duo-switcher-passive:story_titles_position"
        let globalPosKey = "story_titles_position"
        let testAccount = "duo-switcher-user"
        let duoFullscreenKey = DetailViewController.Key.duoFullscreenReader(forAccount: testAccount)
        let savedDefaults: [String: Any?] = [
            feedKey: defaults.object(forKey: feedKey),
            passiveFeedKey: defaults.object(forKey: passiveFeedKey),
            globalPosKey: defaults.object(forKey: globalPosKey),
            duoFullscreenKey: defaults.object(forKey: duoFullscreenKey),
        ]

        let savedDetail = app.detailViewController
        let savedSplit = app.splitViewController
        let savedFeeds = app.feedsViewController
        let savedFeedsNav = app.feedsNavigationController
        let savedCollection = app.storiesCollection
        let savedActiveStory = app.activeStory
        let savedUsername = app.activeUsername
        let savedScopeOverride = ReaderAppearance.activeScopeOverride
        let savedAreaOverride = ReaderAppearance.activeTitlesAreaOverride
        let savedPoster = ReaderAppearance.viewSettingPoster

        defer {
            for (k, v) in savedDefaults {
                if let v { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
            }
            app.detailViewController = savedDetail
            app.splitViewController = savedSplit
            app.feedsViewController = savedFeeds
            app.feedsNavigationController = savedFeedsNav
            app.storiesCollection = savedCollection
            app.activeStory = savedActiveStory
            app.activeUsername = savedUsername
            ReaderAppearance.activeScopeOverride = savedScopeOverride
            ReaderAppearance.activeTitlesAreaOverride = savedAreaOverride
            ReaderAppearance.viewSettingPoster = savedPoster
            ReaderAppearance.syncActiveTitlesArea()
            ReaderAppearance.refreshActiveScope()
        }

        ReaderAppearance.activeScopeOverride = nil
        ReaderAppearance.activeTitlesAreaOverride = nil
        ReaderAppearance.viewSettingPoster = { _, _, completion in completion(true) }

        defaults.set(DetailViewController.LayoutValue.left, forKey: globalPosKey)
        defaults.set(DetailViewController.LayoutValue.left, forKey: feedKey)
        defaults.set(DetailViewController.LayoutValue.grid, forKey: passiveFeedKey)
        defaults.removeObject(forKey: duoFullscreenKey)

        let detail = DuoViewSwitcherTestDetailController()
        let split = DuoViewSwitcherTestSplitController(style: .doubleColumn)
        let feeds = DuoViewSwitcherTestFeedsController()
        let titles = DuoViewSwitcherTestFeedDetailController()
        let pages = DuoViewSwitcherTestStoryPagesController()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFeed = ["id": "duo-switcher-test", "feed_title": "Switcher Test"]

        app.activeUsername = testAccount
        app.storiesCollection = collection
        app.activeStory = ["story_hash": "duo-switcher-test:1"]
        app.detailViewController = detail
        app.splitViewController = split
        app.feedsViewController = feeds
        app.feedsNavigationController = UINavigationController(rootViewController: feeds)

        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplit = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        detail.listStoryPagesViewController = pages
        titles.appDelegate = app
        titles.storiesCollection = collection
        feeds.appDelegate = app
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let leftHost = UIView(frame: CGRect(x: 0, y: 0, width: 320, height: 800))
        let topHost = UIView(frame: CGRect(x: 321, y: 0, width: 600, height: 800))
        let bottomHost = UIView(frame: CGRect(x: 0, y: 400, width: 920, height: 400))
        let vDivider = UIView(frame: CGRect(x: 320, y: 0, width: 5, height: 800))
        let hDivider = UIView(frame: CGRect(x: 0, y: 400, width: 920, height: 5))
        for v in [leftHost, topHost, bottomHost, vDivider, hDivider] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = leftHost
        detail.topContainerView = topHost
        detail.bottomContainerView = bottomHost
        detail.verticalDividerView = vDivider
        detail.horizontalDividerView = hDivider
        let vLeading = vDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 320)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topTop = topHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = vLeading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topTop
        NSLayoutConstraint.activate([vLeading, hBottom, topTop])

        detail.addChild(titles)
        leftHost.addSubview(titles.view)
        titles.didMove(toParent: detail)
        detail.addChild(pages)
        topHost.addSubview(pages.view)
        pages.didMove(toParent: detail)

        ReaderAppearance.refreshActiveScope()
        ReaderAppearance.syncActiveTitlesArea()

        // Enter Duo Fullscreen Reader on unfolded Duo.
        var expectedSplitBehavior = split.preferredSplitBehavior
        var expectedPresentsWithGesture = split.presentsWithGesture
        var expectedDisplayModeButtonVisibility = split.displayModeButtonVisibility
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        XCTAssertTrue(defaults.bool(forKey: duoFullscreenKey))
        XCTAssertEqual(detail.layout, .left)
        XCTAssertEqual(split.preferredSplitBehavior, .overlay)
        XCTAssertTrue(split.presentsWithGesture)
        XCTAssertEqual(split.displayModeButtonVisibility, .never)
        XCTAssertTrue(app.feedsNavigationController.viewControllers.contains { $0 === detail.feedDetailViewController },
                      "Entering Duo Fullscreen mounts Story Titles onto the primary overlay stack")

        // Passive feed switch to a feed stored as Grid must NOT exit Duo Fullscreen.
        collection.activeFeed = ["id": "duo-switcher-passive", "feed_title": "Passive Grid Feed"]
        XCTAssertTrue(detail.isDuoFullscreenReader, "Passive feed switch must retain Duo Fullscreen")
        XCTAssertEqual(detail.layout, .left)

        // Switch back to our test feed and explicitly tap Split while in Duo Fullscreen -> stays in Duo Fullscreen.
        collection.activeFeed = ["id": "duo-switcher-test", "feed_title": "Switcher Test"]
        ReaderAppearance.refreshActiveScope()
        ReaderAppearance.syncActiveTitlesArea()
        let model = ReaderAppearanceModel(area: .split)
        XCTAssertEqual(model.titlesViewMode, .split)
        model.selectTitlesView(.split, compactPhone: false)
        XCTAssertTrue(detail.isDuoFullscreenReader, "Tapping Split while in Duo Fullscreen keeps Duo Fullscreen")
        XCTAssertEqual(model.titlesViewMode, .split)

        // Explicitly tapping Magazine, Grid, and List while in Duo Fullscreen MUST exit Duo Fullscreen and switch layout.
        for (mode, expectedLayout, expectedArea) in [
            (ReaderTitlesViewMode.magazine, DetailViewController.Layout.magazine, ReaderAppearanceArea.magazine),
            (ReaderTitlesViewMode.grid, DetailViewController.Layout.grid, ReaderAppearanceArea.grid),
            (ReaderTitlesViewMode.list, DetailViewController.Layout.list, ReaderAppearanceArea.titles),
        ] {
            if !detail.isDuoFullscreenReader {
                defaults.set(DetailViewController.LayoutValue.left, forKey: feedKey)
                detail.updateLayout(reload: false, fetchFeeds: false)
                expectedSplitBehavior = split.preferredSplitBehavior
                expectedPresentsWithGesture = split.presentsWithGesture
                expectedDisplayModeButtonVisibility = split.displayModeButtonVisibility
                detail.toggleTemporaryFullScreen(nil)
                XCTAssertTrue(detail.isDuoFullscreenReader)
            }
            model.selectTitlesView(mode, compactPhone: false)
            XCTAssertFalse(detail.isDuoFullscreenReader, "Selecting \(mode) must exit Duo Fullscreen")
            XCTAssertFalse(defaults.bool(forKey: duoFullscreenKey), "Exiting Duo Fullscreen via \(mode) must persist false")
            XCTAssertEqual(detail.layout, expectedLayout, "Detail layout must become \(expectedLayout) for \(mode)")
            XCTAssertEqual(ReaderAppearance.activeTitlesArea, expectedArea, "activeTitlesArea must become \(expectedArea)")
            XCTAssertEqual(model.titlesViewMode, mode, "Style sheet View switcher must remain on \(mode)")
            XCTAssertEqual(model.area, expectedArea, "Style sheet area must become \(expectedArea)")
            XCTAssertEqual(app.feedsNavigationController.viewControllers.count, 1,
                           "Exiting Duo Fullscreen via \(mode) must clear Story Titles from feedsNavigationController")
            XCTAssertEqual(split.preferredSplitBehavior, expectedSplitBehavior)
            XCTAssertEqual(split.presentsWithGesture, expectedPresentsWithGesture)
            XCTAssertEqual(split.displayModeButtonVisibility, expectedDisplayModeButtonVisibility)
        }

        // Direct DetailViewController.layout setter exits Duo Fullscreen for Grid/Top/Bottom and preserves it for Left.
        for targetLayout in [DetailViewController.Layout.grid, .top, .bottom] {
            defaults.set(DetailViewController.LayoutValue.left, forKey: feedKey)
            detail.updateLayout(reload: false, fetchFeeds: false)
            detail.toggleTemporaryFullScreen(nil)
            XCTAssertTrue(detail.isDuoFullscreenReader)

            detail.layout = .left
            XCTAssertTrue(detail.isDuoFullscreenReader, "Setting layout = .left must keep Duo Fullscreen")

            detail.layout = targetLayout
            XCTAssertFalse(detail.isDuoFullscreenReader, "Setting layout = \(targetLayout) must exit Duo Fullscreen")
            XCTAssertFalse(defaults.bool(forKey: duoFullscreenKey))
            XCTAssertEqual(detail.layout, targetLayout)
        }

        // clearLayoutOverrideForActiveFeed exits Duo Fullscreen when global default is non-left, and keeps it for left.
        defaults.set(DetailViewController.LayoutValue.grid, forKey: globalPosKey)
        defaults.set(DetailViewController.LayoutValue.left, forKey: feedKey)
        detail.updateLayout(reload: false, fetchFeeds: false)
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        model.clearLayoutOverride(compactPhone: false)
        XCTAssertFalse(detail.isDuoFullscreenReader, "Clearing override to a Grid global default must exit Duo Fullscreen")
        XCTAssertEqual(detail.layout, .grid)
        XCTAssertEqual(model.titlesViewMode, .grid)

        defaults.set(DetailViewController.LayoutValue.left, forKey: globalPosKey)
        defaults.set(DetailViewController.LayoutValue.left, forKey: feedKey)
        detail.updateLayout(reload: false, fetchFeeds: false)
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        model.clearLayoutOverride(compactPhone: false)
        XCTAssertTrue(detail.isDuoFullscreenReader, "Clearing override to a Split global default keeps Duo Fullscreen")

        // makeLayoutDefaultForActiveFeed exits Duo Fullscreen for Magazine and keeps it for Split.
        ReaderTitlesViewMode.makeLayoutDefaultForActiveFeed(.split, compactPhone: false)
        XCTAssertTrue(detail.isDuoFullscreenReader, "Promoting Split as default must keep Duo Fullscreen")
        ReaderTitlesViewMode.makeLayoutDefaultForActiveFeed(.magazine, compactPhone: false)
        XCTAssertFalse(detail.isDuoFullscreenReader, "Promoting Magazine as default must exit Duo Fullscreen")
        XCTAssertEqual(detail.layout, .magazine)
        XCTAssertEqual(defaults.string(forKey: globalPosKey), DetailViewController.LayoutValue.magazine)

        // Restore global default to left before testing non-fullscreen live switches.
        defaults.set(DetailViewController.LayoutValue.left, forKey: globalPosKey)

        // Switching across Split -> List -> Magazine -> Grid -> Split outside Duo Fullscreen updates live layout cleanly.
        for (mode, expectedLayout, expectedArea) in [
            (ReaderTitlesViewMode.split, DetailViewController.Layout.left, ReaderAppearanceArea.split),
            (ReaderTitlesViewMode.list, DetailViewController.Layout.list, ReaderAppearanceArea.titles),
            (ReaderTitlesViewMode.magazine, DetailViewController.Layout.magazine, ReaderAppearanceArea.magazine),
            (ReaderTitlesViewMode.grid, DetailViewController.Layout.grid, ReaderAppearanceArea.grid),
            (ReaderTitlesViewMode.split, DetailViewController.Layout.left, ReaderAppearanceArea.split),
        ] {
            model.selectTitlesView(mode, compactPhone: false)
            XCTAssertEqual(detail.layout, expectedLayout, "Non-fullscreen switch to \(mode) must set layout \(expectedLayout)")
            XCTAssertEqual(ReaderAppearance.activeTitlesArea, expectedArea)
            XCTAssertEqual(model.titlesViewMode, mode)
            XCTAssertEqual(model.area, expectedArea)
        }
    }

    func test_imageSideSwitchesLeftRightIndependentlyAndLegacyPreferencesInheritAcrossAllStoryViews() {
        let defaults = UserDefaults.standard
        let trackedKeys = [
            "st_row", "st_variant", "ss_row", "ss_variant", "st_image", "ss_image",
            "sm_preview", "sg_preview", "sm_image", "sg_aspect", "sm_spacing", "sg_spacing",
            ReaderAppearance.feedSpacingKey, ReaderAppearance.titleSpacingKey, ReaderAppearance.splitSpacingKey,
            ReaderAppearance.previewTextKey, ReaderAppearance.previewImageKey,
            ReaderAppearance.splitPreviewTextKey, ReaderAppearance.splitPreviewImageKey,
            ReaderAppearance.pinnedCustomizeKeysDefaultsKey,
        ]
        var backup: [String: Any] = [:]
        for k in trackedKeys {
            if let v = defaults.object(forKey: k) { backup[k] = v }
        }
        defer {
            for k in trackedKeys {
                if let v = backup[k] { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
            }
            ReaderAppearance.activeScopeOverride = nil
        }

        ReaderAppearance.activeScopeOverride = nil
        for k in trackedKeys { defaults.removeObject(forKey: k) }

        // Legacy explicit Preferences (title-only preview, no image, compact spacing) inherit across Split, List, Magazine, and Grid.
        defaults.set("title", forKey: ReaderAppearance.previewTextKey)
        defaults.set("none", forKey: ReaderAppearance.previewImageKey)
        defaults.set("compact", forKey: ReaderAppearance.feedSpacingKey)

        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewTextKey), "title")
        XCTAssertEqual(ReaderAppearance.value("sm_preview"), "title")
        XCTAssertEqual(ReaderAppearance.value("sg_preview"), "title")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "none")
        XCTAssertEqual(ReaderAppearance.value("sg_aspect"), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.titleSpacingKey), "compact")
        XCTAssertEqual(ReaderAppearance.value("sm_spacing"), "compact")
        XCTAssertEqual(ReaderAppearance.value("sg_spacing"), "compact")

        // Changing List image/preview pins Magazine & Grid inherited values before updating List.
        ReaderAppearance.set("medium", for: ReaderAppearance.previewTextKey)
        ReaderAppearance.set("large", for: "st_image_tier")
        XCTAssertEqual(ReaderAppearance.value("sm_preview"), "title")
        XCTAssertEqual(ReaderAppearance.value("sg_preview"), "title")
        XCTAssertEqual(ReaderAppearance.value("sm_image"), "none")
        XCTAssertEqual(ReaderAppearance.value("sg_aspect"), "none")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "large_right")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")

        func sideSetting(for area: ReaderAppearanceArea) -> ReaderAppearanceSetting? {
            let key = (area == .split) ? "ss_image_side" : "st_image_side"
            return ReaderAppearance.groups(for: area).flatMap(\.settings).first { $0.key == key }
        }

        // Image side shows on Standard when Image is visible, switches Left/Right preserving size, and stays independent from Split.
        XCTAssertNotNil(sideSetting(for: .titles))
        XCTAssertNil(sideSetting(for: .split), "Split image is hidden so ss_image_side must hide")
        ReaderAppearance.set("left", for: "st_image_side")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.previewImageKey), "large_left")
        XCTAssertEqual(ReaderAppearance.virtualValue(for: "st_image_side"), "left")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "none")

        // Split image side operates independently.
        ReaderAppearance.set("small", for: "ss_image_tier")
        XCTAssertNotNil(sideSetting(for: .split))
        ReaderAppearance.set("left", for: "ss_image_side")
        XCTAssertEqual(ReaderAppearance.value(ReaderAppearance.splitPreviewImageKey), "small_left")

        // Hiding Image hides Image side.
        ReaderAppearance.set("none", for: "st_image_tier")
        XCTAssertNil(sideSetting(for: .titles))

        // Wire, fixed-frame layouts, Dateline, and Block hide Image side on iOS.
        for (style, variant) in [
            ("wire", "default"),
            ("timeline", "default"),
            ("cover", "default"),
            ("duplex", "default"),
            ("gazette", "front-page"),
            ("card", "banner"),
            ("dateline", "default"),
            ("block", "default"),
        ] {
            ReaderAppearance.applyGlobalStyle(named: style, area: .titles, variantId: variant)
            XCTAssertNil(sideSetting(for: .titles), "\(style):\(variant) must hide Image side")
        }
    }
}

@MainActor private final class DuoViewSwitcherTestSplitController: SplitViewController {
    override var isFeedsListHidden: Bool { true }
    override func show(_ column: UISplitViewController.Column) {}
    override func hide(_ column: UISplitViewController.Column) {}
}

@MainActor private final class DuoViewSwitcherTestDetailController: DetailViewController {
    weak var simulatedSplit: UISplitViewController?
    override var isPhone: Bool { true }
    override var splitViewController: UISplitViewController? { simulatedSplit }
    override func viewDidLoad() {}
    override func updateTheme() {}
}

@MainActor private final class DuoViewSwitcherTestFeedsController: FeedsViewController {
    override func loadOfflineFeeds(_ force: Bool) {}
}

@MainActor private final class DuoViewSwitcherTestFeedDetailController: FeedDetailViewController {
    override func viewDidLoad() {}
    override func changedLayout() {}
    override func reloadWithSizing() {}
    override func updateSidebarButton(for displayMode: UISplitViewController.DisplayMode) {}
    override func updateDuoFullscreenSidebarGestures() {}
    override func ensureStoryTitlesPresentedIfVisible(allowDuringTransitionCompletion: Bool = false) {}
}

@MainActor private final class DuoViewSwitcherTestStoryPagesController: StoryPagesViewController {
    override func viewDidLoad() {}
    override func updateStoryTitleNavigationButtons() {}
    override func updateDuoPagedReaderMode() {}
    override func updateDuoStatusBarAppearance(animated: Bool) {}
    override func setNeedsStatusBarAppearanceUpdate() {}
}

private final class FadeShellTestAppDelegate: NewsBlurAppDelegate {
    var stubImage: UIImage?
    override func cachedImage(forStoryHash storyHash: String!) -> UIImage! { stubImage }
}

@MainActor private final class MagazineReadTestInteractionStub: FeedDetailInteraction {
    var hasNoMoreStories: Bool { true }
    var isPremiumRestriction: Bool { false }
    var isMarkReadOnScroll: Bool { false }
    func pullToRefresh() {}
    func tapped(dash: DashList) {}
    func visible(story: Story) {}
    func tapped(story: Story, in dash: DashList?) {}
    func changeDashboard(dash: DashList) {}
    func addFirstDashboard() {}
    func addDashboard(before: Bool, dash: DashList) {}
    func reloadOneDash(with dash: DashList) {}
    func reading(story: Story) {}
    func read(story: Story) {}
    func unread(story: Story) {}
    func hid(story: Story) {}
    func scrolled(story: Story, offset: CGFloat?) {}
    func openPremiumDialog() {}
}

@MainActor private final class HeaderCSSNavigationDelegate: NSObject, WKNavigationDelegate {
    var onFinish: (() -> Void)?

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let callback = onFinish
        onFinish = nil
        callback?()
    }
}

@MainActor private final class GridBottomBarLayoutStub: FeedDetailViewController {
    override var isLegacyTable: Bool { false }
    override var isDashboard: Bool { false }
    override var isDailyBriefingView: Bool { false }
    override func reload() {}
    override func deferredReload(story: Story? = nil) {}
}

@MainActor private final class BandStickyHeaderWebView: WKWebView {
    private let syntheticScrollView = UIScrollView()

    convenience init(frame: CGRect) {
        self.init(frame: frame, configuration: WKWebViewConfiguration())
    }

    override init(frame: CGRect, configuration: WKWebViewConfiguration) {
        super.init(frame: frame, configuration: configuration)
        syntheticScrollView.frame = bounds
        addSubview(syntheticScrollView)
    }

    required init?(coder: NSCoder) {
        fatalError("BandStickyHeaderWebView is constructed programmatically in ReaderAppearanceTests.swift")
    }

    override var scrollView: UIScrollView { syntheticScrollView }
}
