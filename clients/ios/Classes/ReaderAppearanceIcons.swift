//
//  ReaderAppearanceIcons.swift
//  NewsBlur
//
//  The small icons of the Style screen (ReaderAppearanceView.swift): one beside every setting's name and
//  one inside the choices that are easier to recognise as a picture. They are the web's icons, named and
//  drawn as media/js/newsblur/views/appearance_popover.js names and draws them, so a setting looks the
//  same in both places. This file is the one place that says which setting and which choice gets which icon.
//

import SwiftUI

// MARK: - Which icon goes where

@available(iOS 16.0, *)
enum ReaderAppearanceIcon {
    /// The icon beside a setting's name, by the setting's key in ReaderAppearance.swift.
    static func name(forSetting key: String) -> String {
        if let name = settingIcons[key] {
            return name
        }
        // ReaderAppearanceIcons.swift: every Size, Color and Weight row is named by its key's ending
        // (st_size, fl_scolor, sd_mweight), so they are matched by that ending and not listed one by one.
        if key.hasSuffix("size") {
            return "size"
        }
        if key.hasSuffix("color") {
            return "color"
        }
        if key.hasSuffix("weight") {
            return "weight"
        }
        return "sliders"
    }

    /// The icon inside one choice of a setting, or nil for a choice shown by its name alone.
    static func name(forSetting key: String, option value: String) -> String? {
        if key == "fl_counts", value == "square", FeedListLayout.name == "dots" { return "dot" }
        return optionIcons[key]?[value]
    }

    /// The picture on a chip that turns one of a story's buttons on and off (the Buttons and Sharing rows):
    /// the same image the button itself has under a story, by the chip's account preference key, so it is
    /// clear which button each chip is for. Nil for every other choice.
    static func image(forOption value: String) -> ReaderAppearanceChipImage? {
        if let cached = chipImages[value] {
            return cached
        }
        guard let image = loadImage(forOption: value) else { return nil }
        chipImages[value] = image
        return image
    }

    private static var chipImages = [String: ReaderAppearanceChipImage]()

    /// The story's own buttons, drawn in one color. Save, Train and Share are the PNG files
    /// clients/ios/static/storyDetailView.css gives them, read from the bundle by file name. Email, Ask AI and
    /// Listen are SVG files there (static/sharing/email.svg, static/prompt.svg, static/listen.svg), which
    /// UIImage cannot read from a file, so the same files are also in Images.xcassets.
    private static let buttonImages: [String: (name: String, isFile: Bool)] = [
        "show_sideoption_email": ("story-button-email", false),
        "show_sideoption_save": ("saved-stories@2x", true),
        "show_sideoption_train": ("train@2x", true),
        "show_sideoption_share": ("share@2x", true),
        "show_ask_ai": ("story-button-ask-ai", false),
        "show_sideoption_listen": ("story-button-listen", false),
    ]

    /// Sharing services whose mark is plain black, which would vanish on a dark chip: they take the chip's
    /// text color like the story's own buttons. Every other service keeps its brand colors.
    private static let singleColorServices: Set<String> = ["twitter", "buffer", "mastodon", "wallabag"]

    private static func loadImage(forOption value: String) -> ReaderAppearanceChipImage? {
        if let button = buttonImages[value] {
            let image = button.isFile
                ? Bundle.main.path(forResource: button.name, ofType: "png").flatMap(UIImage.init(contentsOfFile:))
                : UIImage(named: button.name)
            return image.map { ReaderAppearanceChipImage(image: $0, isTemplate: true) }
        }
        // StoryActions.swift names each service's file in the bundle's sharing folder
        // (clients/ios/static/sharing). The SVG ones are in Images.xcassets as story-share-<key>.
        guard let service = StoryActions.services.first(where: { $0.preferenceKey == value }) else { return nil }
        let file = service.icon as NSString
        let image: UIImage?
        if file.pathExtension == "svg" {
            image = UIImage(named: "story-share-" + service.key)
        } else {
            image = Bundle.main.path(forResource: file.deletingPathExtension, ofType: file.pathExtension, inDirectory: "sharing")
                .flatMap(UIImage.init(contentsOfFile:))
        }
        return image.map { ReaderAppearanceChipImage(image: $0, isTemplate: singleColorServices.contains(service.key)) }
    }

    /// The icon on each of the top-level tabs (and story title sub-modes).
    static func name(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .feeds: return "list"
        case .titles, .split: return "list-stacked"
        case .magazine: return "magazine"
        case .grid: return "grid"
        case .detail: return "lede"
        }
    }

    /// Choices drawn as their icon alone, as the web draws them. The name is still read out by VoiceOver.
    static func hidesTitle(forSetting key: String, option value: String) -> Bool {
        (key == ReaderAppearance.previewImageKey || key == ReaderAppearance.splitPreviewImageKey) && value != "none"
    }

    private static let settingIcons: [String: String] = [
        // Feeds
        "fl_show": "show",
        "fl_list": "list",
        "fl_lines": "title",
        "fl_favicons": "favicon",
        "fl_foldericons": "folder",
        "fl_folders": "folder",
        "fl_counts": "counts",
        ReaderAppearance.feedFontSizeKey: "size",
        ReaderAppearance.feedSpacingKey: "density",
        // Story titles. Weight is st_title there, which does not end in "weight".
        "st_show": "show",
        "st_image_tier": "image",
        "st_image_side": "image",
        "st_row": "list-stacked",
        "st_title": "weight",
        "st_place": "place",
        "st_order": "byline",
        "st_meta": "byline",
        "st_siteicon": "favicon",
        "st_site": "site",
        "st_author": "author",
        "st_time": "clock",
        "st_dot": "dot",
        ReaderAppearance.previewTextKey: "preview",
        ReaderAppearance.previewImageKey: "image",
        "st_image": "image",
        "st_bar": "bar",
        "st_read": "read",
        ReaderAppearance.titleSpacingKey: "density",
        ReaderAppearance.titleFontSizeKey: "size",
        // Story titles (Split — ss_*)
        "ss_show": "show",
        "ss_image_tier": "image",
        "ss_image_side": "image",
        "ss_row": "list-stacked",
        "ss_title": "weight",
        "ss_place": "place",
        "ss_order": "byline",
        "ss_meta": "byline",
        "ss_siteicon": "favicon",
        "ss_site": "site",
        "ss_author": "author",
        "ss_time": "clock",
        "ss_dot": "dot",
        ReaderAppearance.splitPreviewTextKey: "preview",
        ReaderAppearance.splitPreviewImageKey: "image",
        "ss_image": "image",
        "ss_bar": "bar",
        "ss_read": "read",
        ReaderAppearance.splitSpacingKey: "density",
        ReaderAppearance.splitFontSizeKey: "size",
        // Grid (sg_*)
        "sg_show": "show",
        "sg_card": "grid",
        "sg_cols": "columns",
        "sg_height": "height",
        "sg_spacing": "density",
        "sg_title": "weight",
        "sg_siteicon": "favicon",
        "sg_site": "site",
        "sg_author": "author",
        "sg_time": "clock",
        "sg_dot": "dot",
        "sg_tag": "tags",
        "sg_preview": "preview",
        "sg_aspect": "image",
        "sg_bar": "bar",
        "sg_read": "read",
        // Magazine (sm_*)
        "sm_show": "show",
        "sm_image_toggle": "image",
        "sm_layout": "magazine",
        "sm_width": "width",
        "sm_spacing": "density",
        "sm_title": "weight",
        "sm_siteicon": "favicon",
        "sm_site": "site",
        "sm_author": "author",
        "sm_time": "clock",
        "sm_dot": "dot",
        "sm_tag": "tags",
        "sm_preview": "preview",
        "sm_image": "image",
        "sm_bar": "bar",
        "sm_read": "read",
        // Story
        "sd_show": "show",
        "sd_story_show": "show",
        "sd_bar": "sticky",
        "sd_bar_color": "tint",
        "sd_bar_size": "density",
        "sd_bar_show": "show",
        "sd_bar_icon": "favicon",
        "sd_bar_site": "site",
        "sd_bar_title": "title",
        "sd_bar_date": "clock",
        "sd_tags_tier": "tags",
        "sd_spacing": "density",
        "sd_tint": "tint",
        ReaderAppearance.storyFontKey: "font",
        ReaderAppearance.storyFontSizeKey: "size",
        ReaderAppearance.storyLineSpacingKey: "leading",
        "sd_lede": "lede",
        "sd_header": "title",
        "sd_sticky": "sticky",
        "sd_meta": "byline",
        "sd_date": "clock",
        "sd_author": "author",
        "sd_showtags": "tags",
        "sd_tags": "tags",
        "sd_tagsat": "tagsat",
        "sd_actions": "actions",
        "sd_actionsize": "size",
        "sd_actionrest": "read-fade",
        "sd_labels": "labels",
        ReaderAppearance.bottomActionsKey: "show",
        "story_buttons": "actions",
        "story_sharing": "arrow",
    ]

    private static let densityIcons = ["compact": "density-compact", "comfortable": "density-comfortable"]

    private static let optionIcons: [String: [String: String]] = [
        "fl_lines": ["one": "lines-0", "two": "lines-1"],
        "fl_counts": ["square": "counts-square", "round": "counts-round"],
        ReaderAppearance.feedSpacingKey: densityIcons,
        "st_place": ["below": "place-below", "between": "place-between", "above": "place-above", "split": "place"],
        ReaderAppearance.previewTextKey: ["title": "lines-0", "short": "lines-1", "medium": "lines-2", "long": "lines-3"],
        ReaderAppearance.previewImageKey: ["none": "image-none", "small_left": "image-small-left", "large_left": "image-large-left",
                                           "large_right": "image-large-right", "small_right": "image-small-right"],
        "st_image": ["tall": "image-tall", "square": "image-square", "wide": "image-wide"],
        "st_bar": ["inset": "bar-inset", "bar": "bar-bar", "hair": "bar-hair", "none": "bar-none"],
        "st_read": ["fade": "read-fade", "soft": "read-soft", "weight": "read-weight", "dim": "read-dim", "ghost": "read-ghost"],
        ReaderAppearance.titleSpacingKey: densityIcons,
        "ss_place": ["below": "place-below", "between": "place-between", "above": "place-above", "split": "place"],
        ReaderAppearance.splitPreviewTextKey: ["title": "lines-0", "short": "lines-1", "medium": "lines-2", "long": "lines-3"],
        ReaderAppearance.splitPreviewImageKey: ["none": "image-none", "small_left": "image-small-left", "large_left": "image-large-left",
                                                "large_right": "image-large-right", "small_right": "image-small-right"],
        "ss_image": ["tall": "image-tall", "square": "image-square", "wide": "image-wide"],
        "ss_bar": ["inset": "bar-inset", "bar": "bar-bar", "hair": "bar-hair", "none": "bar-none"],
        "ss_read": ["fade": "read-fade", "soft": "read-soft", "weight": "read-weight", "dim": "read-dim", "ghost": "read-ghost"],
        ReaderAppearance.splitSpacingKey: densityIcons,
        "sg_spacing": densityIcons,
        "sm_spacing": densityIcons,
        "sg_preview": ["title": "lines-0", "small": "lines-1", "medium": "lines-2", "large": "lines-3"],
        "sm_preview": ["title": "lines-0", "small": "lines-1", "medium": "lines-2", "large": "lines-3"],
        "sg_bar": ["inset": "bar-inset", "rail": "bar-hair", "spine": "bar-bar", "none": "bar-none"],
        "sm_bar": ["inset": "bar-inset", "rule": "bar-hair", "spine": "bar-bar", "none": "bar-none"],
        "sg_read": ["fade": "read-fade", "soft": "read-soft", "weight": "read-weight", "dim": "read-dim", "ghost": "read-ghost"],
        "sm_read": ["fade": "read-fade", "soft": "read-soft", "weight": "read-weight", "dim": "read-dim", "ghost": "read-ghost"],
        "sd_tagsat": ["line": "tagsat-line", "inline": "tagsat-inline"],
    ]
}

/// A story button's own image for its chip on the Style screen. A template image takes the chip's text
/// color; the others are brand marks and keep their colors.
struct ReaderAppearanceChipImage {
    let image: UIImage
    let isTemplate: Bool
}

// MARK: - Drawing

/// One piece of an icon on the web's 16 point grid.
@available(iOS 16.0, *)
private enum GlyphPart {
    /// A filled bar with rounded corners: the web's shapes() rows.
    case bar(CGFloat, CGFloat, CGFloat, CGFloat, CGFloat, Double)
    case circle(CGFloat, CGFloat, CGFloat, Double)
    /// A rounded rectangle drawn as a line, dashed for a count that is hidden.
    case outline(CGFloat, CGFloat, CGFloat, CGFloat, CGFloat, Bool)

    static func bars(_ rows: [[Double]]) -> [GlyphPart] {
        rows.map { row in
            .bar(row[0], row[1], row[2], row[3], row.count > 4 ? row[4] : 0, row.count > 5 ? row[5] : 1)
        }
    }
}

/// A letter of the icons that are made of type: Size, Weight, Font and the plain count.
@available(iOS 16.0, *)
private struct GlyphLetter {
    let text: String
    let size: CGFloat
    let weight: Font.Weight
    var design: Font.Design = .default
}

/// Draws the icon with the given web name in the current foreground color.
@available(iOS 16.0, *)
struct ReaderAppearanceGlyph: View {
    let name: String
    var size: CGFloat = 14

    var body: some View {
        Group {
            if let symbol = Self.symbols[name] {
                Image(systemName: symbol)
                    .font(.system(size: size * 0.82, weight: .semibold))
            } else if let letters = Self.letters[name] {
                HStack(alignment: .firstTextBaseline, spacing: 0) {
                    ForEach(letters.indices, id: \.self) { index in
                        Text(letters[index].text)
                            .font(.system(size: letters[index].size * size / 16, weight: letters[index].weight, design: letters[index].design))
                    }
                }
                .fixedSize()
            } else {
                drawing(Self.parts[name] ?? [])
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }

    private func drawing(_ parts: [GlyphPart]) -> some View {
        let scale = size / 16
        return ZStack {
            ForEach(parts.indices, id: \.self) { index in
                switch parts[index] {
                case let .bar(x, y, width, height, radius, opacity):
                    Path(roundedRect: CGRect(x: x * scale, y: y * scale, width: width * scale, height: height * scale),
                         cornerRadius: min(radius, height / 2, width / 2) * scale)
                        .fill()
                        .opacity(opacity)
                case let .circle(x, y, radius, opacity):
                    Path(ellipseIn: CGRect(x: (x - radius) * scale, y: (y - radius) * scale,
                                           width: radius * 2 * scale, height: radius * 2 * scale))
                        .fill()
                        .opacity(opacity)
                case let .outline(x, y, width, height, radius, dashed):
                    Path(roundedRect: CGRect(x: x * scale, y: y * scale, width: width * scale, height: height * scale),
                         cornerRadius: radius * scale)
                        .stroke(style: StrokeStyle(lineWidth: 1.3 * scale, lineCap: .round,
                                                   dash: dashed ? [2 * scale, 1.8 * scale] : []))
                }
            }
        }
    }

    /// Icons that an SF Symbol already draws the way the web does.
    private static let symbols: [String: String] = [
        "preset": "star.fill",
        "show": "eye",
        "image": "photo",
        "read": "checkmark",
        "tags": "tag",
        "search": "magnifyingglass",
        "arrow": "arrow.right",
        "folder": "folder.fill",
        "clock": "clock",
        "author": "person.fill",
        "sliders": "slider.horizontal.3",
        "grid": "square.grid.2x2",
        "magazine": "newspaper",
        "columns": "rectangle.split.3x1",
        "height": "arrow.up.and.down",
        "width": "arrow.left.and.right",
        "sticky": "pin",
        "tint": "drop.halffull",
        "site": "textformat",
    ]

    private static let letters: [String: [GlyphLetter]] = [
        "font": [GlyphLetter(text: "A", size: 12, weight: .bold, design: .serif), GlyphLetter(text: "a", size: 12, weight: .bold, design: .serif)],
        "size": [GlyphLetter(text: "A", size: 9, weight: .bold), GlyphLetter(text: "A", size: 13.5, weight: .bold)],
        "weight": [GlyphLetter(text: "A", size: 12.5, weight: .light), GlyphLetter(text: "A", size: 12.5, weight: .black)],
    ]

    // ReaderAppearanceIcons.swift: the numbers below are appearance_popover.js's own, as
    // [x, y, width, height, corner radius, opacity] on a 16 point grid.
    private static let rows: [[Double]] = [[6, 4, 8, 1.6, 0.8, 0.45], [6, 7.2, 8, 1.6, 0.8, 0.45], [6, 10.4, 5, 1.6, 0.8, 0.45]]
    private static let text: [[Double]] = [[2, 4, 6.5, 1.6, 0.8, 0.4], [2, 7.2, 6.5, 1.6, 0.8, 0.4], [2, 10.4, 4.5, 1.6, 0.8, 0.4]]

    private static let parts: [String: [GlyphPart]] = [
        "title": GlyphPart.bars([[2, 3, 12, 3.2, 1], [2, 8.5, 9, 1.6, 0.8, 0.45], [2, 11.5, 6, 1.6, 0.8, 0.45]]),
        "byline": GlyphPart.bars([[2, 7, 3, 2, 1], [6, 7, 4, 2, 1, 0.5], [11, 7, 3, 2, 1, 0.5]]),
        "place": GlyphPart.bars([[2, 3, 12, 2, 1, 0.4], [2, 7, 12, 2, 1, 0.4], [2, 11, 7, 2, 1]]),
        "place-below": GlyphPart.bars([[2, 3, 12, 2, 1, 0.4], [2, 7, 12, 2, 1, 0.4], [2, 11, 7, 2, 1]]),
        "place-between": GlyphPart.bars([[2, 3, 12, 2, 1, 0.4], [2, 7, 7, 2, 1], [2, 11, 12, 2, 1, 0.4]]),
        "place-above": GlyphPart.bars([[2, 3, 7, 2, 1], [2, 7, 12, 2, 1, 0.4], [2, 11, 12, 2, 1, 0.4]]),
        "preview": GlyphPart.bars([[2, 3, 12, 1.6, 0.8], [2, 6, 12, 1.6, 0.8, 0.5], [2, 9, 12, 1.6, 0.8, 0.5], [2, 12, 8, 1.6, 0.8, 0.5]]),
        "lines-0": GlyphPart.bars([[2, 7, 12, 2.2, 1]]),
        "lines-1": GlyphPart.bars([[2, 4.5, 12, 2.2, 1], [2, 9, 12, 1.6, 0.8, 0.5]]),
        "lines-2": GlyphPart.bars([[2, 3, 12, 2.2, 1], [2, 7.5, 12, 1.6, 0.8, 0.5], [2, 10.5, 9, 1.6, 0.8, 0.5]]),
        "lines-3": GlyphPart.bars([[2, 2, 12, 2.2, 1], [2, 6, 12, 1.4, 0.7, 0.5], [2, 8.6, 12, 1.4, 0.7, 0.5], [2, 11.2, 12, 1.4, 0.7, 0.5],
                                   [2, 13.8, 7, 1.4, 0.7, 0.5]]),
        "image-none": GlyphPart.bars([[2, 4, 12, 1.6, 0.8, 0.4], [2, 7.2, 12, 1.6, 0.8, 0.4], [2, 10.4, 8, 1.6, 0.8, 0.4]]),
        "image-small-left": GlyphPart.bars([[2, 4.5, 4.5, 7, 1], [8, 4, 6, 1.6, 0.8, 0.4], [8, 7.2, 6, 1.6, 0.8, 0.4], [8, 10.4, 4, 1.6, 0.8, 0.4]]),
        "image-large-left": GlyphPart.bars([[2, 3, 7, 10, 1], [10.5, 4, 3.5, 1.6, 0.8, 0.4], [10.5, 7.2, 3.5, 1.6, 0.8, 0.4],
                                            [10.5, 10.4, 2.5, 1.6, 0.8, 0.4]]),
        "image-large-right": GlyphPart.bars([[7, 3, 7, 10, 1], [2, 4, 3.5, 1.6, 0.8, 0.4], [2, 7.2, 3.5, 1.6, 0.8, 0.4], [2, 10.4, 2.5, 1.6, 0.8, 0.4]]),
        "image-small-right": GlyphPart.bars(text + [[9.5, 4.5, 4.5, 7, 1]]),
        "image-tall": GlyphPart.bars(text + [[10, 2.5, 4, 11, 1]]),
        "image-square": GlyphPart.bars(text + [[9.5, 3.5, 4.5, 4.5, 1]]),
        "image-wide": GlyphPart.bars(text + [[9, 3.5, 5, 3.4, 1]]),
        "bar": GlyphPart.bars([[2, 2, 2.2, 12, 1]] + rows),
        "bar-bar": GlyphPart.bars([[2, 1.5, 2.2, 13, 0]] + rows),
        "bar-inset": GlyphPart.bars([[2.4, 3.5, 2.2, 9, 1.1]] + rows),
        "bar-hair": GlyphPart.bars([[2.6, 1.5, 1, 13, 0]] + rows),
        "bar-none": GlyphPart.bars([[1.6, 6.2, 3.4, 3.4, 1]] + rows),
        "color": [.circle(5, 8, 3.4, 0.3), .circle(11, 8, 3.4, 1)],
        "read-weight": GlyphPart.bars([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, 0.88]]),
        "read-soft": GlyphPart.bars([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, 0.70]]),
        "read-fade": GlyphPart.bars([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, 0.52]]),
        "read-dim": GlyphPart.bars([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, 0.35]]),
        "read-ghost": GlyphPart.bars([[2, 4, 12, 2.6, 1], [2, 9.4, 12, 2.6, 1, 0.18]]),
        "density": GlyphPart.bars([[2, 3, 12, 2, 1], [2, 7, 12, 2, 1], [2, 11, 12, 2, 1]]),
        "leading": GlyphPart.bars([[2, 3, 12, 1.6, 0.8], [2, 7.2, 12, 1.6, 0.8], [2, 11.4, 12, 1.6, 0.8]]),
        "density-compact": GlyphPart.bars([[2, 3.5, 12, 1.8, 0.9], [2, 6.2, 12, 1.8, 0.9], [2, 8.9, 12, 1.8, 0.9], [2, 11.6, 12, 1.8, 0.9]]),
        "density-comfortable": GlyphPart.bars([[2, 3, 12, 2, 1], [2, 7, 12, 2, 1], [2, 11, 12, 2, 1]]),
        "list": GlyphPart.bars([[2, 4, 12, 1.6, 0.8], [2, 7.2, 12, 1.6, 0.8], [2, 10.4, 12, 1.6, 0.8]]),
        "list-stacked": GlyphPart.bars([[2, 3, 9, 2, 1], [2, 6.2, 12, 1.4, 0.7, 0.45], [2, 10, 9, 2, 1], [2, 13.2, 12, 1.4, 0.7, 0.45]]),
        "tagsat": GlyphPart.bars([[2, 3.5, 9, 2, 1, 0.4], [2, 8.5, 4, 3, 1.5], [7, 8.5, 4, 3, 1.5]]),
        "tagsat-line": GlyphPart.bars([[2, 3.5, 9, 2, 1, 0.4], [2, 8.5, 4, 3, 1.5], [7, 8.5, 4, 3, 1.5]]),
        "tagsat-inline": GlyphPart.bars([[1.5, 7, 5, 2, 1, 0.4], [7.5, 6.5, 3.2, 3, 1.5], [11.3, 6.5, 3.2, 3, 1.5]]),
        "lede": GlyphPart.bars([[2, 2.5, 12, 3, 1], [2, 7.5, 12, 1.4, 0.7, 0.45], [2, 10, 12, 1.4, 0.7, 0.45], [2, 12.5, 7, 1.4, 0.7, 0.45]]),
        "actions": GlyphPart.bars([[1.5, 6, 3.6, 4, 1.2], [6.2, 6, 3.6, 4, 1.2], [10.9, 6, 3.6, 4, 1.2]]),
        "labels": GlyphPart.bars([[2, 5, 4, 6, 1.2], [7.5, 7.2, 6.5, 1.6, 0.8]]),
        "counts": GlyphPart.bars([[3, 4, 10, 8, 2.4]]),
        "counts-square": GlyphPart.bars([[3, 4, 10, 8, 2]]),
        "counts-round": GlyphPart.bars([[2.5, 4, 11, 8, 4]]),
        "favicon": [.outline(3, 3, 10, 10, 2.5, false), .circle(8, 8, 2, 1)],
        "dot": [.circle(8, 8, 3.2, 1)],
    ]
}
