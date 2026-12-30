//
//  ReorganizeTheme.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// ReorganizeTheme.swift holds Reorganize with AI's colors for every iOS theme, following the web dialog's
/// --nb-reorg-* palette in media/css/reader/reader.css (light), the sepia block, and darkmode.css.
enum ReorganizeColors {
    static var canvas: Color { themed(light: 0xECEEEA, sepia: 0xF3E8D6, medium: 0x333333, dark: 0x111111) }
    static var surface: Color { themed(light: 0xFFFFFF, sepia: 0xFAF5ED, medium: 0x404040, dark: 0x1E1E1E) }
    static var wash: Color { themed(light: 0xF7F8F5, sepia: 0xF8ECD8, medium: 0x494949, dark: 0x282828) }
    static var control: Color { themed(light: 0xE6E8E2, sepia: 0xEBDDCC, medium: 0x2E2E2E, dark: 0x2A2A2A) }
    static var controlSelected: Color { themed(light: 0xFFFFFF, sepia: 0xFAF5ED, medium: 0x5A5A5A, dark: 0x464646) }
    static var border: Color { themed(light: 0xCFD1CA, sepia: 0xD4C8B8, medium: 0x5E5E5E, dark: 0x3A3A3A) }
    static var line: Color { themed(light: 0xECEEE7, sepia: 0xEBDDCC, medium: 0x4E4E4E, dark: 0x2C2C2C) }
    static var textStrong: Color { themed(light: 0x202020, sepia: 0x3C3226, medium: 0xEEEEEE, dark: 0xEEEEEE) }
    static var text: Color { themed(light: 0x303030, sepia: 0x3C3226, medium: 0xD6D6D6, dark: 0xD8D8D8) }
    static var textMuted: Color { themed(light: 0x707070, sepia: 0x6B5A4B, medium: 0xB0B0B0, dark: 0xA6A6A6) }
    static var textQuiet: Color { themed(light: 0x909090, sepia: 0x8B7B6B, medium: 0x949494, dark: 0x8A8A8A) }
    static var link: Color { themed(light: 0x405BA8, sepia: 0x1D4BA6, medium: 0x8FBDE8, dark: 0x8FBDE8) }
    static var lockFill: Color { themed(light: 0xE9EDF3, sepia: 0xE0D4C3, medium: 0x46535F, dark: 0x2B3743) }
    static var lockText: Color { themed(light: 0x56606E, sepia: 0x6B5A4B, medium: 0xD0D8E0, dark: 0xC5D0DA) }

    static var green: Color { themed(light: 0x3F7426, sepia: 0x3F7426, medium: 0x9ACD7E, dark: 0x85BD67) }
    static var greenWash: Color { themed(light: 0xE6F1DD, sepia: 0xE8EDD3, medium: 0x3D4B36, dark: 0x1F2B19) }
    static var greenSolid: Color { themed(light: 0x4F8A35, sepia: 0x4F8A35, medium: 0x3E7A45, dark: 0x32673C) }
    static var amber: Color { themed(light: 0x8A5A06, sepia: 0x8A5A06, medium: 0xFCD34D, dark: 0xFCD34D) }
    static var amberWash: Color { themed(light: 0xFBF0D9, sepia: 0xF6E5C6, medium: 0x52472C, dark: 0x332A14) }
    static var red: Color { themed(light: 0xA2342B, sepia: 0xA2342B, medium: 0xF2AAAA, dark: 0xEF9A9A) }
    static var redWash: Color { themed(light: 0xF7E3DF, sepia: 0xF3DDD3, medium: 0x553C3C, dark: 0x3A2222) }
    static var redSolid: Color { themed(light: 0xB23A30, sepia: 0xB23A30, medium: 0x8C3341, dark: 0x8C3341) }
    static var purple: Color { themed(light: 0x6A47A6, sepia: 0x6A47A6, medium: 0xD2C7FD, dark: 0xC4B5FD) }
    static var purpleWash: Color { themed(light: 0xECE4F7, sepia: 0xEADFF0, medium: 0x4A4260, dark: 0x2C2440) }
    // The upgrade button's fill under white text: the web's archive badge stays deep purple in every theme.
    static var purpleSolid: Color { themed(light: 0x6A47A6, sepia: 0x6A47A6, medium: 0x7B5BD6, dark: 0x7B5BD6) }
    static var error: Color { themed(light: 0x7F080A, sepia: 0x7F080A, medium: 0xF2AAAA, dark: 0xEF9A9A) }
    static var errorWash: Color { themed(light: 0xFBF3F1, sepia: 0xF8E9E2, medium: 0x4E3A3A, dark: 0x2E1C1C) }
    static var staleDot: Color { colorFromHex(0xF9A825) }
    static var staleText: Color { themed(light: 0xB8860B, sepia: 0xB8860B, medium: 0xFFB74D, dark: 0xFFB74D) }
    static var noStoriesDot: Color { colorFromHex(0x90A4AE) }

    static var isDark: Bool {
        let theme = ThemeManager.shared?.effectiveTheme
        return theme == ThemeStyleDark || theme == ThemeStyleMedium
    }

    static func themed(light: Int, sepia: Int, medium: Int, dark: Int) -> Color {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleMedium { return colorFromHex(medium) }
        if theme == ThemeStyleDark { return colorFromHex(dark) }
        if theme == ThemeStyleSepia { return colorFromHex(sepia) }
        return colorFromHex(light)
    }

    static func colorFromHex(_ hex: Int) -> Color {
        Color(red: Double((hex >> 16) & 0xFF) / 255.0,
              green: Double((hex >> 8) & 0xFF) / 255.0,
              blue: Double(hex & 0xFF) / 255.0)
    }
}

/// ReorganizeTheme.swift draws site and folder icons from the app's own feed and folder data
/// (NewsBlurAppDelegate.m), since the review names sites and folders only by id.
enum ReorganizeIcons {
    private static var appDelegate: NewsBlurAppDelegate? { NewsBlurAppDelegate.shared() }

    static func siteIcon(_ feedId: String) -> UIImage? {
        appDelegate?.getFavicon(feedId)
    }

    /// A folder's icon now (make_folder_icon in reader_organizer_ai.js): the top level's tray, the
    /// reader's own icon for a folder that is there today, and a plain folder for a new one.
    static func folderIcon(_ folder: ReorganizeFolder?) -> UIImage? {
        guard let folder else { return UIImage(named: "folder-open") }
        if folder.isTopLevel { return UIImage(systemName: "tray.full") }
        guard !folder.isNew, let name = folder.nameBefore else { return UIImage(named: "folder-open") }
        return appDelegate?.folderIcon(name) ?? UIImage(named: "folder-open")
    }

    /// A folder's icon as it will be (make_review_folder_icon), for card headers and Final preview's
    /// folders: the preset the proposal gives it while one is on offer and not skipped, else its icon now.
    static func reviewFolderIcon(_ folder: ReorganizeFolder?, skipped: Bool) -> UIImage? {
        if let folder, let icon = folder.icon, icon.state != nil, !skipped, !icon.icon.isEmpty {
            let color = icon.color.flatMap { CustomIconRenderer.colorFromHex($0) }
            if let image = CustomIconRenderer.presetIcon(icon.icon, iconSet: icon.set, size: CGSize(width: 20, height: 20), color: color) {
                return image
            }
        }
        return folderIcon(folder)
    }

    /// A folder on the setup screen, by its name now.
    static func setupFolderIcon(_ name: String) -> UIImage? {
        appDelegate?.folderIcon(name) ?? UIImage(named: "folder-open")
    }

    /// The team's top level folder on a teammate's own Set up, as their feed list draws it (FolderTitleView.m): its
    /// own icon when the team gave it one, else nil, for the team glyph in the team's blue (ReorganizeTeamGlyph).
    static func teamFolderIcon(_ name: String) -> UIImage? {
        if let custom = appDelegate?.dictFolderIcons?[name] as? [String: Any], (custom["icon_type"] as? String) != "none" {
            return setupFolderIcon(name)
        }
        return nil
    }
}

/// The team glyph in the team's blue (TeamFeedListLook.teamGlyph in TeamFeedList.swift), drawn by SwiftUI, which
/// draws a symbol image handed to it in the text color.
struct ReorganizeTeamGlyph: View {
    var body: some View {
        Image(systemName: "person.3.fill")
            .font(.system(size: 11, weight: .semibold))
            .foregroundColor(Color(uiColor: TeamFeedListLook.accentText))
            .frame(width: 16, height: 16)
            .accessibilityHidden(true)
    }
}

/// A site's favicon in a review row: the app's own for a site the reader follows, or the suggested
/// site's favicon_url, with its favicon_color behind it while it loads.
struct ReorganizeSiteIcon: View {
    let feedId: String
    var suggested: ReorganizeSuggestedFeed?
    var size: CGFloat = 16

    var body: some View {
        Group {
            if let suggested {
                AsyncImage(url: suggested.faviconURL.flatMap(URL.init(string:))) { image in
                    image.resizable().interpolation(.high)
                } placeholder: {
                    RoundedRectangle(cornerRadius: 3)
                        .fill(suggested.faviconColor.flatMap { CustomIconRenderer.colorFromHex($0) }.map(Color.init) ?? ReorganizeColors.line)
                }
            } else if let image = ReorganizeIcons.siteIcon(feedId) {
                Image(uiImage: image).resizable().interpolation(.high)
            } else {
                Image(systemName: "globe").resizable()
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: 3))
        .accessibilityHidden(true)
    }
}

struct ReorganizeFolderIconView: View {
    let folder: ReorganizeFolder?
    /// Draws the new icon the proposal offers (card headers and Final preview), unless it is skipped;
    /// nil draws the folder's icon now, as every other place does.
    var proposedSkipped: Bool? = nil
    var size: CGFloat = 16

    var body: some View {
        Group {
            if let image = proposedSkipped.map({ ReorganizeIcons.reviewFolderIcon(folder, skipped: $0) }) ?? ReorganizeIcons.folderIcon(folder) {
                Image(uiImage: image).resizable().renderingMode(image.isSymbolImage ? .template : .original).scaledToFit()
            }
        }
        .foregroundColor(ReorganizeColors.textMuted)
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
