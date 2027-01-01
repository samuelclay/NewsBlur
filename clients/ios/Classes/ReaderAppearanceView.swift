//
//  ReaderAppearanceView.swift
//  NewsBlur
//
//  The Style screen: presets and every style choice for the feed list, story titles and the story,
//  with tabs to move between the three. It is opened from the Style row of each screen's own menu
//  (FeedsObjCViewController.m, FeedDetailObjCViewController.m, FontSettingsViewController.m) and
//  changes take effect behind it as they are made. The choices themselves live in ReaderAppearance.swift.
//

import SwiftUI
import UIKit

// MARK: - Colors

@available(iOS 16.0, *)
private enum AppearanceColors {
    static var background: Color { WindowLightSheetPalette.background }
    static var chip: Color { WindowLightSheetPalette.surface }
    static var selected: Color { WindowLightSheetPalette.selectionAccent }
    static var selectedChip: Color {
        // ReaderAppearanceView.swift needs a darker fill behind white labels than the accent used for switches.
        guard WindowLightSheetPalette.isDark else { return selected }
        return Color(uiColor: WindowLightSheetPalette.uiColor(hex: 0x4677BC))
    }
    static var text: Color { WindowLightSheetPalette.textPrimary }
    static var secondaryText: Color { WindowLightSheetPalette.textSecondary }
    static var rule: Color { WindowLightSheetPalette.separator }
    static var tabTrack: Color { WindowLightSheetPalette.recessed }
    static var tabActive: Color { WindowLightSheetPalette.surface }
    static var amberText: Color {
        WindowLightSheetPalette.isDark
            ? Color(red: 0.98, green: 0.75, blue: 0.14)
            : Color(red: 0.71, green: 0.33, blue: 0.04)
    }
    static var variantBoxBg: Color {
        WindowLightSheetPalette.isDark ? Color.white.opacity(0.05) : Color.black.opacity(0.03)
    }
    static var variantActiveBg: Color {
        WindowLightSheetPalette.isDark
            ? Color(red: 0.27, green: 0.47, blue: 0.74).opacity(0.30)
            : Color(red: 0.145, green: 0.388, blue: 0.922).opacity(0.11)
    }
    static var variantActiveBorder: Color {
        WindowLightSheetPalette.isDark
            ? Color(red: 0.45, green: 0.66, blue: 0.96).opacity(0.6)
            : Color(red: 0.145, green: 0.388, blue: 0.922).opacity(0.36)
    }
    static var variantActiveText: Color {
        WindowLightSheetPalette.isDark
            ? Color(red: 0.78, green: 0.89, blue: 1.0)
            : Color(red: 0.11, green: 0.30, blue: 0.85)
    }
    static var hideSelectedFill: Color {
        WindowLightSheetPalette.isDark ? Color.white.opacity(0.16) : Color.black.opacity(0.09)
    }
    static var defaultDot: Color {
        WindowLightSheetPalette.isDark ? Color.white.opacity(0.36) : Color.black.opacity(0.28)
    }

    private static func themed(_ light: Int, _ sepia: Int, _ medium: Int, _ dark: Int) -> Color {
        let theme = ThemeManager.shared?.effectiveTheme
        let hex: Int
        if theme == ThemeStyleMedium {
            hex = medium
        } else if theme == ThemeStyleDark {
            hex = dark
        } else if theme == ThemeStyleSepia {
            hex = sepia
        } else {
            hex = light
        }
        return Color(red: Double((hex >> 16) & 0xFF) / 255.0,
                     green: Double((hex >> 8) & 0xFF) / 255.0,
                     blue: Double(hex & 0xFF) / 255.0)
    }
}

/// The sizes every row of the Style screen shares, so names, icons and choices line up down the screen.
@available(iOS 16.0, *)
private enum AppearanceMetrics {
    static let margin: CGFloat = 12
    static let pillHeight: CGFloat = 29
    static let pillSpacing: CGFloat = 4
    static let iconSize: CGFloat = 14
    static let iconGap: CGFloat = 6
    static let labelGap: CGFloat = 7
    static let labelFontSize: CGFloat = 13

    /// ReaderAppearanceView.swift: a size is written at its own size, so XS to XL read smallest to largest
    /// (the web does the same in appearance_popover.css .NB-appearance-size-*).
    static let sizeChipFontSizes: [String: CGFloat] = ["XS": 9.5, "S": 11, "M": 13, "L": 15, "XL": 17, "XXL": 19]

    /// The width of the column of names: wide enough for the short names most rows have (Size, Color,
    /// Weight, Position), so their choices start at the same place all the way down the screen.
    static let standardLabelWidth: CGFloat = 78

    /// The width a name needs with its icon in front.
    static func labelWidth(for title: String) -> CGFloat {
        let font = UIFont.systemFont(ofSize: labelFontSize, weight: .semibold)
        return ceil((title as NSString).size(withAttributes: [.font: font]).width) + iconSize + iconGap + 1
    }

    /// The widest run of choices that should stay on one line: the five colors, Lighter to Black.
    static let fiveChoicesWidth: CGFloat = 268

    /// ReaderAppearanceView.swift: one column of names for the whole screen, so every row's choices start at
    /// the same place from top to bottom. It is as wide as the longest name, up to what leaves five choices
    /// on one line at this screen width; a name longer than that continues on a second line.
    static func labelColumnWidth(for titles: [String], screenWidth: CGFloat) -> CGFloat {
        let needed = titles.map(labelWidth(for:)).max() ?? standardLabelWidth
        let room = screenWidth - margin * 2 - labelGap - fiveChoicesWidth
        return max(standardLabelWidth, min(needed, room))
    }
}

// MARK: - Model

/// Story titles view mode selected in the sticky per-feed/folder `View` switcher inside `ReaderAppearanceView.swift`.
@available(iOS 16.0, *)
enum ReaderTitlesViewMode: String, CaseIterable, Identifiable {
    case split
    case list
    case magazine
    case grid

    var id: String { rawValue }

    var title: String {
        switch self {
        case .split: return NBLocalization.text("Split")
        case .list: return NBLocalization.text("List")
        case .magazine: return NBLocalization.text("Magazine")
        case .grid: return NBLocalization.text("Grid")
        }
    }

    var symbolName: String {
        switch self {
        case .split: return "sidebar.left"
        case .list: return "list.bullet"
        case .magazine: return "newspaper"
        case .grid: return "square.grid.2x2"
        }
    }

    var area: ReaderAppearanceArea {
        switch self {
        case .split: return .split
        case .list: return .titles
        case .magazine: return .magazine
        case .grid: return .grid
        }
    }

    @MainActor static var isCompactPhone: Bool {
        guard let detail = NewsBlurAppDelegate.shared?.detailViewController else {
            return UIDevice.current.userInterfaceIdiom == .phone
        }
        return detail.isPhone && detail.isPhoneOrCompact
    }

    static func modes(compactPhone: Bool) -> [ReaderTitlesViewMode] {
        compactPhone ? [.list, .magazine, .grid] : [.split, .list, .magazine, .grid]
    }

    @MainActor static func current(for area: ReaderAppearanceArea, compactPhone: Bool) -> ReaderTitlesViewMode {
        switch area {
        case .magazine: return .magazine
        case .grid: return .grid
        case .split: return compactPhone ? .list : .split
        case .titles: return .list
        default:
            if compactPhone { return .list }
            let layout = NewsBlurAppDelegate.shared?.detailViewController?.layout ?? .left
            return layout == .list ? .list : .split
        }
    }

    /// True when a feed, folder, river, social, saved, read, or widget list is active (not Dashboard).
    @MainActor static var canSwitchActiveFeedLayout: Bool {
        guard let app = NewsBlurAppDelegate.shared,
              let detail = app.detailViewController,
              !detail.storyTitlesInDashboard,
              let collection = app.storiesCollection else {
            return false
        }
        let hasTarget = collection.activeFeed != nil
            || collection.isRiverView
            || collection.isSocialView
            || collection.isSavedView
            || collection.isReadView
            || collection.isWidgetView
            || collection.activeFolder != nil
        guard hasTarget, let key = collection.storyTitlesPositionKey,
              !key.isEmpty, !key.contains("(null)") else {
            return false
        }
        return true
    }

    static func mode(forPositionValue value: String, compactPhone: Bool) -> ReaderTitlesViewMode {
        switch value {
        case DetailViewController.LayoutValue.grid: return .grid
        case DetailViewController.LayoutValue.magazine: return .magazine
        case DetailViewController.LayoutValue.list: return .list
        default: return compactPhone ? .list : .split
        }
    }

    static func defaultMode(compactPhone: Bool) -> ReaderTitlesViewMode {
        let raw = UserDefaults.standard.string(forKey: "story_titles_position") ?? DetailViewController.LayoutValue.left
        return mode(forPositionValue: raw, compactPhone: compactPhone)
    }

    static func hasLayoutOverride(compactPhone: Bool) -> Bool {
        guard ReaderAppearance.activeScope != nil,
              let key = ReaderAppearance.activeStoryTitlesPositionKey(),
              let explicit = UserDefaults.standard.string(forKey: key),
              !explicit.isEmpty else {
            return false
        }
        return mode(forPositionValue: explicit, compactPhone: compactPhone) != defaultMode(compactPhone: compactPhone)
    }

    func positionValue(existing: String?, compactPhone: Bool) -> String {
        switch self {
        case .split:
            if existing == DetailViewController.LayoutValue.top || existing == DetailViewController.LayoutValue.bottom {
                return existing ?? DetailViewController.LayoutValue.left
            }
            return DetailViewController.LayoutValue.left
        case .list:
            return compactPhone ? DetailViewController.LayoutValue.left : DetailViewController.LayoutValue.list
        case .magazine:
            return DetailViewController.LayoutValue.magazine
        case .grid:
            return DetailViewController.LayoutValue.grid
        }
    }

    func serverLayoutValue() -> String {
        switch self {
        case .split: return "split"
        case .list: return "list"
        case .magazine: return "magazine"
        case .grid: return "grid"
        }
    }

    /// Writes the selected view to the active feed/folder's sticky `storyTitlesPositionKey`, syncs `"l"`
    /// to `/profile/set_view_setting` (respecting compact iPhone's `should_save_mobile_layout` rule), and
    /// updates the live layout without reloading offline feeds or closing the Style sheet.
    @MainActor func applyToActiveFeedIfPossible(compactPhone: Bool) {
        let canLiveSwitch = Self.canSwitchActiveFeedLayout
        guard canLiveSwitch || ReaderAppearance.activeScopeOverride != nil,
              let key = ReaderAppearance.activeStoryTitlesPositionKey() else {
            return
        }
        let previousValue = UserDefaults.standard.string(forKey: key)
        let existing = canLiveSwitch
            ? (NewsBlurAppDelegate.shared?.storiesCollection?.activeStoryTitlesPosition ?? previousValue)
            : previousValue
        let targetValue = positionValue(existing: existing, compactPhone: compactPhone)
        if UserDefaults.standard.string(forKey: key) != targetValue {
            UserDefaults.standard.set(targetValue, forKey: key)
        }
        if let feedId = ReaderAppearance.activeScope?.feedId {
            ReaderAppearance.saveLayoutOverride(serverLayout: serverLayoutValue(),
                                                feedId: feedId,
                                                compactPhone: compactPhone,
                                                previousPositionValue: previousValue)
        }
        if canLiveSwitch {
            // ReaderAppearanceView.swift exits Duo Fullscreen when the reader explicitly selects List, Magazine, or Grid.
            if self != .split {
                NewsBlurAppDelegate.shared?.detailViewController?.exitDuoFullscreenIfNeeded(forExplicitPosition: targetValue)
            }
            NewsBlurAppDelegate.shared?.detailViewController?.updateLayout(reload: true, fetchFeeds: false)
        }
    }

    /// Clears the active feed/folder's per-feed layout override locally and on the server, returning the global default mode.
    @MainActor @discardableResult
    static func clearLayoutOverrideForActiveFeed(compactPhone: Bool) -> ReaderTitlesViewMode {
        if let key = ReaderAppearance.activeStoryTitlesPositionKey() {
            UserDefaults.standard.removeObject(forKey: key)
        }
        if let feedId = ReaderAppearance.activeScope?.feedId {
            ReaderAppearance.clearLayoutOverride(feedId: feedId)
        }
        if Self.canSwitchActiveFeedLayout {
            // ReaderAppearanceView.swift exits Duo Fullscreen when reverting to a non-left global default layout.
            let fallbackPosition = UserDefaults.standard.string(forKey: "story_titles_position")
                ?? DetailViewController.LayoutValue.left
            NewsBlurAppDelegate.shared?.detailViewController?.exitDuoFullscreenIfNeeded(forExplicitPosition: fallbackPosition)
            NewsBlurAppDelegate.shared?.detailViewController?.updateLayout(reload: true, fetchFeeds: false)
        }
        return defaultMode(compactPhone: compactPhone)
    }

    /// Promotes `mode` to the global `story_titles_position` default and clears the active feed/folder's override locally and on the server.
    @MainActor static func makeLayoutDefaultForActiveFeed(_ mode: ReaderTitlesViewMode, compactPhone: Bool) {
        let existingGlobal = UserDefaults.standard.string(forKey: "story_titles_position")
        let targetGlobal = mode.positionValue(existing: existingGlobal, compactPhone: compactPhone)
        UserDefaults.standard.set(targetGlobal, forKey: "story_titles_position")
        if let key = ReaderAppearance.activeStoryTitlesPositionKey() {
            UserDefaults.standard.removeObject(forKey: key)
        }
        if let feedId = ReaderAppearance.activeScope?.feedId {
            ReaderAppearance.clearLayoutOverride(feedId: feedId)
        }
        if Self.canSwitchActiveFeedLayout {
            // ReaderAppearanceView.swift exits Duo Fullscreen when promoting a non-split layout as default.
            if mode != .split {
                NewsBlurAppDelegate.shared?.detailViewController?.exitDuoFullscreenIfNeeded(forExplicitPosition: targetGlobal)
            }
            NewsBlurAppDelegate.shared?.detailViewController?.updateLayout(reload: true, fetchFeeds: false)
        }
    }
}

/// Republishes whenever a style choice changes, so chips redraw with the new selection.
@available(iOS 16.0, *)
@MainActor final class ReaderAppearanceModel: ObservableObject {
    @Published var area: ReaderAppearanceArea {
        didSet {
            if area.isStoryTitles {
                lastTitlesArea = area
            }
            if oldValue != area {
                anchorOrigins = [:]
            }
        }
    }
    @Published var titlesViewMode: ReaderTitlesViewMode
    @Published private(set) var revision = 0
    @Published private(set) var scrollToAnchorRequestID = 0
    private(set) var anchorOrigins: [String: CGFloat] = [:]
    private(set) var lastTitlesArea: ReaderAppearanceArea
    private var observer: NSObjectProtocol?
    private var accountObserver: NSObjectProtocol?
    private var layoutObserver: NSObjectProtocol?
    private var scopeObserver: NSObjectProtocol?
    private var duoObserver: NSObjectProtocol?
    private var bottomActionsObserver: NSObjectProtocol?

    init(area: ReaderAppearanceArea) {
        let resolved = area.isStoryTitles ? area : area
        self.area = resolved
        self.lastTitlesArea = resolved.isStoryTitles ? resolved : ReaderAppearance.activeTitlesArea
        let compactPhone = ReaderTitlesViewMode.isCompactPhone
        self.titlesViewMode = ReaderTitlesViewMode.current(for: self.lastTitlesArea, compactPhone: compactPhone)
        observer = NotificationCenter.default.addObserver(forName: ReaderAppearance.didChangeNotification,
                                                          object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.revision += 1 }
        }
        // ReaderAppearanceView.swift: the story's Buttons and Sharing chips are account preferences
        // (Listen/ListenPreferences.swift), which also change when another device's choices arrive.
        accountObserver = NotificationCenter.default.addObserver(forName: ListenPreferences.didChange,
                                                                 object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.revision += 1 }
        }
        layoutObserver = NotificationCenter.default.addObserver(forName: DetailViewController.layoutDidChangeNotification,
                                                                object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                let active = ReaderAppearance.activeTitlesArea
                let compact = ReaderTitlesViewMode.isCompactPhone
                self.titlesViewMode = ReaderTitlesViewMode.current(for: active, compactPhone: compact)
                self.lastTitlesArea = active
                if self.area.isStoryTitles, self.area != active {
                    self.area = active
                }
                self.revision += 1
            }
        }
        scopeObserver = NotificationCenter.default.addObserver(forName: ReaderAppearance.scopeDidChangeNotification,
                                                               object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                let active = ReaderAppearance.activeTitlesArea
                let compact = ReaderTitlesViewMode.isCompactPhone
                self.titlesViewMode = ReaderTitlesViewMode.current(for: active, compactPhone: compact)
                self.lastTitlesArea = active
                if self.area.isStoryTitles, self.area != active {
                    self.area = active
                }
                self.revision += 1
            }
        }
        duoObserver = NotificationCenter.default.addObserver(forName: DuoPagedReaderPreferences.didChangeNotification,
                                                             object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.revision += 1 }
        }
        bottomActionsObserver = NotificationCenter.default.addObserver(forName: StoryActions.bottomActionsDidChangeNotification,
                                                                       object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.revision += 1 }
        }
    }

    func selectTitlesView(_ mode: ReaderTitlesViewMode, compactPhone: Bool) {
        titlesViewMode = mode
        area = mode.area
        mode.applyToActiveFeedIfPossible(compactPhone: compactPhone)
        ReaderStyleButton.refreshValues()
        revision += 1
    }

    func clearLayoutOverride(compactPhone: Bool) {
        let fallback = ReaderTitlesViewMode.clearLayoutOverrideForActiveFeed(compactPhone: compactPhone)
        titlesViewMode = fallback
        if area.isStoryTitles {
            area = fallback.area
        }
        ReaderStyleButton.refreshValues()
        revision += 1
    }

    func makeCurrentLayoutDefault(compactPhone: Bool) {
        ReaderTitlesViewMode.makeLayoutDefaultForActiveFeed(titlesViewMode, compactPhone: compactPhone)
        ReaderStyleButton.refreshValues()
        revision += 1
    }

    func bumpRevision() {
        revision += 1
    }

    func updateAnchorOrigins(_ origins: [String: CGFloat]) {
        anchorOrigins = origins
    }

    func requestScrollToAnchor() {
        scrollToAnchorRequestID += 1
    }

    deinit {
        if let observer {
            NotificationCenter.default.removeObserver(observer)
        }
        if let accountObserver {
            NotificationCenter.default.removeObserver(accountObserver)
        }
        if let layoutObserver {
            NotificationCenter.default.removeObserver(layoutObserver)
        }
        if let scopeObserver {
            NotificationCenter.default.removeObserver(scopeObserver)
        }
        if let duoObserver {
            NotificationCenter.default.removeObserver(duoObserver)
        }
        if let bottomActionsObserver {
            NotificationCenter.default.removeObserver(bottomActionsObserver)
        }
    }
}

// MARK: - Layout

/// Lays chips out left to right and starts a new line when the next one does not fit, so a row of
/// choices wider than an iPhone continues under itself instead of being cut off.
@available(iOS 16.0, *)
private struct AppearanceFlow: Layout {
    var spacing: CGFloat = AppearanceMetrics.pillSpacing

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let frames = arrange(subviews, width: proposal.width ?? .infinity)
        return CGSize(width: frames.map(\.maxX).max() ?? 0, height: frames.map(\.maxY).max() ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let frames = arrange(subviews, width: bounds.width)
        for (subview, frame) in zip(subviews, frames) {
            subview.place(at: CGPoint(x: bounds.minX + frame.minX, y: bounds.minY + frame.minY),
                          proposal: ProposedViewSize(frame.size))
        }
    }

    private func arrange(_ subviews: Subviews, width: CGFloat) -> [CGRect] {
        var frames: [CGRect] = []
        var x: CGFloat = 0
        var y: CGFloat = 0
        var lineHeight: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                x = 0
                y += lineHeight + spacing
                lineHeight = 0
            }
            frames.append(CGRect(origin: CGPoint(x: x, y: y), size: size))
            x += size.width + spacing
            lineHeight = max(lineHeight, size.height)
        }
        return frames
    }
}

// MARK: - Views

/// One choice: its icon when it has one, and its name. `dimsWhenOff` is for chips that switch something
/// on and off, which read as off by fading their icon and name.
@available(iOS 16.0, *)
private struct AppearanceChip: View {
    let title: String
    var icon: String?
    /// A story button's own image (ReaderAppearanceIcons.swift), drawn in place of a glyph.
    var image: ReaderAppearanceChipImage?
    var showsTitle = true
    let isSelected: Bool
    var dimsWhenOff = false
    var strikeWhenOff = false
    /// Shows a subtle bottom marker when a per-feed override is active and this chip is the global default style.
    var marksGlobalDefault = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack(alignment: .bottom) {
                HStack(spacing: 5) {
                    if let image {
                        Image(uiImage: image.image)
                            .renderingMode(image.isTemplate ? .template : .original)
                            .resizable()
                            .interpolation(.high)
                            .scaledToFit()
                            .frame(width: AppearanceMetrics.iconSize, height: AppearanceMetrics.iconSize)
                            .clipShape(RoundedRectangle(cornerRadius: image.isTemplate ? 0 : 3, style: .continuous))
                            .accessibilityHidden(true)
                    } else if let icon {
                        ReaderAppearanceGlyph(name: icon)
                            .opacity(isSelected ? 1 : (dimsWhenOff ? 0.55 : 0.8))
                    }
                    if showsTitle {
                        Text(title)
                            .font(.system(size: AppearanceMetrics.sizeChipFontSizes[title] ?? 13,
                                          weight: AppearanceMetrics.sizeChipFontSizes[title] == nil ? .medium : .semibold))
                            .strikethrough(strikeWhenOff && !isSelected, color: AppearanceColors.secondaryText.opacity(0.65))
                            .lineLimit(1)
                            .fixedSize()
                    }
                }
                .padding(.horizontal, 8)
                .frame(height: AppearanceMetrics.pillHeight)

                if marksGlobalDefault {
                    Capsule(style: .continuous)
                        .fill(isSelected ? Color.white.opacity(0.72) : AppearanceColors.defaultDot)
                        .frame(width: 10, height: 2)
                        .padding(.bottom, 2.5)
                        .accessibilityHidden(true)
                }
            }
            .foregroundColor(isSelected ? .white : (dimsWhenOff ? AppearanceColors.secondaryText : AppearanceColors.text))
            .background(RoundedRectangle(cornerRadius: 7, style: .continuous)
                .fill(isSelected ? AppearanceColors.selectedChip : AppearanceColors.chip))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// Theme-adapted accent palette derived from a scope's hex color (`favicon_color`, `#4C73D6`, or `#3B8A66`).
@available(iOS 16.0, *)
private struct AppearanceScopeColors {
    let base: Color
    let ink: Color
    let monogramInk: Color
    let barFill: Color
    let barBorder: Color
    let hairline: Color
    let pillFill: Color
    let pillBorder: Color
    let clearFill: Color

    static func make(for scope: ReaderAppearanceScope) -> AppearanceScopeColors {
        let isDark = WindowLightSheetPalette.isDark
        let rawUI = uiColor(fromHex: scope.resolvedAccentHex)
            ?? WindowLightSheetPalette.uiColor(hex: scope.kind == "view" ? 0x3B8A66 : 0x4C73D6)
        let lum = ReaderAppearance.luminance(rawUI)

        // Keep extreme black/white feed colors clearly visible across Light, Sepia, Medium, and Dark themes.
        let adaptedUI: UIColor
        if isDark {
            if lum < 0.14 {
                adaptedUI = ReaderAppearance.mix(rawUI, .white, amount: 0.48)
            } else if lum < 0.24 {
                adaptedUI = ReaderAppearance.mix(rawUI, .white, amount: 0.24)
            } else {
                adaptedUI = rawUI
            }
        } else {
            if lum > 0.65 {
                adaptedUI = ReaderAppearance.mix(rawUI, .black, amount: 0.42)
            } else {
                adaptedUI = rawUI
            }
        }

        let adaptedLum = ReaderAppearance.luminance(adaptedUI)
        let inkUI: UIColor
        if isDark {
            inkUI = adaptedLum < 0.35 ? ReaderAppearance.mix(adaptedUI, .white, amount: 0.35) : adaptedUI
        } else {
            inkUI = adaptedLum > 0.30 ? ReaderAppearance.mix(adaptedUI, .black, amount: 0.28) : adaptedUI
        }

        let base = Color(uiColor: adaptedUI)
        let monogramInk: Color = adaptedLum > 0.45 ? Color.black.opacity(0.82) : .white
        return AppearanceScopeColors(
            base: base,
            ink: Color(uiColor: inkUI),
            monogramInk: monogramInk,
            barFill: base.opacity(isDark ? 0.16 : 0.11),
            barBorder: base.opacity(0.38),
            hairline: base.opacity(isDark ? 0.26 : 0.20),
            pillFill: AppearanceColors.chip.opacity(isDark ? 0.88 : 0.94),
            pillBorder: base.opacity(isDark ? 0.42 : 0.32),
            clearFill: base.opacity(isDark ? 0.22 : 0.14)
        )
    }

    static func uiColor(fromHex hex: String?) -> UIColor? {
        guard let normalized = ReaderAppearanceScope.normalizedHex(hex) else { return nil }
        let digits = String(normalized.dropFirst())
        guard digits.count == 6, let value = UInt32(digits, radix: 16) else { return nil }
        return UIColor(
            red: CGFloat((value >> 16) & 0xFF) / 255.0,
            green: CGFloat((value >> 8) & 0xFF) / 255.0,
            blue: CGFloat(value & 0xFF) / 255.0,
            alpha: 1.0
        )
    }
}

/// Shared S4/S5 parallel H4 scope bar used identically by View and Styles across Light, Sepia, Medium, and Dark themes.
@available(iOS 16.0, *)
private struct AppearanceH4ScopeBar: View {
    let scope: ReaderAppearanceScope
    let isOverridden: Bool
    let defaultSummary: String
    let globalFallbackLabel: String
    let promoteTitle: String
    let barAccessibilityId: String
    let nameAccessibilityId: String
    let promoteAccessibilityId: String
    let clearAccessibilityId: String
    let reportsFrames: Bool
    let onPromote: () -> Void
    let onClear: () -> Void

    private var savesPerHint: String {
        switch scope.kind {
        case "folder": return NBLocalization.text("Saves per folder")
        case "feed": return NBLocalization.text("Saves per feed")
        default: return NBLocalization.text("Saves per view")
        }
    }

    var body: some View {
        if isOverridden {
            overriddenBar
        } else {
            defaultBar
        }
    }

    private var defaultBar: some View {
        HStack(spacing: 6) {
            Image(systemName: "globe")
                .font(.system(size: 11.5, weight: .medium))
                .foregroundColor(AppearanceColors.secondaryText)
                .accessibilityHidden(true)
            Text(defaultSummary)
                .font(.system(size: 11.5, weight: .medium))
                .foregroundColor(AppearanceColors.text.opacity(0.84))
                .lineLimit(1)
                .truncationMode(.tail)
                .layoutPriority(0)
            Spacer(minLength: 6)
            Text(savesPerHint)
                .font(.system(size: 11, weight: .regular))
                .foregroundColor(AppearanceColors.secondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .layoutPriority(1)
        }
        .padding(.horizontal, 9)
        .frame(maxWidth: .infinity)
        .frame(height: 30)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(AppearanceColors.tabTrack.opacity(0.65))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .strokeBorder(AppearanceColors.rule, lineWidth: 0.75)
        )
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier(barAccessibilityId)
        .reportAppearanceFrame(barAccessibilityId, enabled: reportsFrames)
    }

    private var overriddenBar: some View {
        let colors = AppearanceScopeColors.make(for: scope)
        return ViewThatFits(in: .horizontal) {
            // Single-row H4 bar (fixed 30pt height matching the neutral default bar).
            // Name refuses to crush here so ViewThatFits smoothly moves to the 2-row fallback when tight.
            HStack(spacing: 6) {
                HStack(spacing: 5) {
                    sourceIcon(colors: colors)
                    Text(scope.name)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundColor(AppearanceColors.text)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                        .reportAppearanceFrame(nameAccessibilityId, enabled: reportsFrames)
                }
                Spacer(minLength: 6)
                promoteButton(colors: colors)
                clearButton(colors: colors)
            }
            .padding(.horizontal, 9)
            .frame(height: 30)

            // Narrow-screen / long-feed-title 2-row H4 bar: full-width name + revert on line 1,
            // hairline + Global fallback + Promote pill on line 2 (zero clipping on 375pt iPhone SE).
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 6) {
                    HStack(spacing: 5) {
                        sourceIcon(colors: colors)
                        Text(scope.name)
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(AppearanceColors.text)
                            .lineLimit(1)
                            .truncationMode(.tail)
                            .reportAppearanceFrame(nameAccessibilityId, enabled: reportsFrames)
                    }
                    Spacer(minLength: 6)
                    clearButton(colors: colors)
                }
                .padding(.horizontal, 9)
                .frame(height: 29)

                Rectangle()
                    .fill(colors.hairline)
                    .frame(height: 0.75)

                HStack(spacing: 6) {
                    Text(globalFallbackLabel)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(AppearanceColors.secondaryText)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .layoutPriority(0)
                    Spacer(minLength: 6)
                    promoteButton(colors: colors)
                        .layoutPriority(1)
                }
                .padding(.horizontal, 9)
                .frame(height: 29)
            }
        }
        .frame(maxWidth: .infinity)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(colors.barFill)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .strokeBorder(colors.barBorder, lineWidth: 1)
        )
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(barAccessibilityId)
        .reportAppearanceFrame(barAccessibilityId, enabled: reportsFrames)
    }

    @ViewBuilder
    private func sourceIcon(colors: AppearanceScopeColors) -> some View {
        switch scope.kind {
        case "feed":
            if let rawFeedId = scope.rawFeedId,
               let favicon = NewsBlurAppDelegate.shared?.getFavicon(rawFeedId, isSocial: true) {
                Image(uiImage: favicon)
                    .resizable()
                    .interpolation(.high)
                    .scaledToFit()
                    .frame(width: 14, height: 14)
                    .clipShape(RoundedRectangle(cornerRadius: 3, style: .continuous))
                    .accessibilityHidden(true)
            } else if let initial = scope.name.first(where: { $0.isLetter || $0.isNumber }) {
                Text(String(initial).uppercased())
                    .font(.system(size: 8.5, weight: .bold))
                    .foregroundColor(colors.monogramInk)
                    .frame(width: 14, height: 14)
                    .background(
                        RoundedRectangle(cornerRadius: 3, style: .continuous)
                            .fill(colors.base)
                    )
                    .accessibilityHidden(true)
            } else {
                Image(systemName: "newspaper.fill")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(colors.ink)
                    .frame(width: 14, height: 14)
                    .accessibilityHidden(true)
            }
        case "folder":
            Image(systemName: "folder.fill")
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundColor(colors.ink)
                .frame(width: 14, height: 14)
                .accessibilityHidden(true)
        default:
            Image(systemName: viewSymbolName)
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundColor(colors.ink)
                .frame(width: 14, height: 14)
                .accessibilityHidden(true)
        }
    }

    private var viewSymbolName: String {
        if scope.feedId == "starred" || scope.feedId.hasPrefix("starred:") {
            return "star.fill"
        }
        if scope.feedId == "read" {
            return "clock.fill"
        }
        return "globe"
    }

    private func promoteButton(colors: AppearanceScopeColors) -> some View {
        Button(action: onPromote) {
            Text(promoteTitle)
                .font(.system(size: 11, weight: .semibold))
                .foregroundColor(colors.ink)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .padding(.horizontal, 8)
                .frame(height: 22)
                .background(Capsule().fill(colors.pillFill))
                .overlay(Capsule().strokeBorder(colors.pillBorder, lineWidth: 0.75))
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(promoteTitle)
        .accessibilityIdentifier(promoteAccessibilityId)
        .reportAppearanceFrame(promoteAccessibilityId, enabled: reportsFrames)
    }

    private func clearButton(colors: AppearanceScopeColors) -> some View {
        Button(action: onClear) {
            Image(systemName: "xmark")
                .font(.system(size: 9, weight: .bold))
                .foregroundColor(colors.ink)
                .frame(width: 20, height: 20)
                .background(Circle().fill(colors.clearFill))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(NBLocalization.text("Revert to default"))
        .accessibilityIdentifier(clearAccessibilityId)
        .reportAppearanceFrame(clearAccessibilityId, enabled: reportsFrames)
    }
}

/// Wraps overridden View / Style rows with V2's sleek 2.5pt colored left accent spine and 10pt leading inset.
@available(iOS 16.0, *)
private struct AppearanceAccentSpineContainer<Content: View>: View {
    let isActive: Bool
    let accentColor: Color
    var accessibilityId: String? = nil
    var reportsFrames: Bool = false
    @ViewBuilder let content: () -> Content

    var body: some View {
        content()
            .padding(.leading, isActive ? 10 : 0)
            .overlay(alignment: .leading) {
                if isActive {
                    Capsule(style: .continuous)
                        .fill(accentColor)
                        .frame(width: 2.5)
                        .padding(.vertical, 2)
                        .transition(.opacity)
                        .accessibilityHidden(true)
                        .reportAppearanceFrame(accessibilityId ?? "", enabled: reportsFrames && accessibilityId != nil)
                }
            }
            .animation(.easeOut(duration: 0.18), value: isActive)
    }
}

/// Evenly-weighted segmented spectrum track (`Hide` leftmost where hideable, active Style's default marked by a subtle bottom dot).
@available(iOS 16.0, *)
private struct AppearanceSpectrumTrack: View {
    let setting: ReaderAppearanceSetting
    let selectedValue: String
    let onSelect: (String) -> Void

    var body: some View {
        HStack(spacing: 2) {
            ForEach(setting.options) { option in
                let isSelected = selectedValue == option.value
                let isDefault = setting.defaultOptionValue == option.value
                let isHideSelected = isSelected && option.isHide
                let sizePt = AppearanceMetrics.sizeChipFontSizes[option.title] ?? (setting.options.count >= 5 ? 11.5 : 12.5)
                Button {
                    onSelect(option.value)
                } label: {
                    ZStack(alignment: .bottom) {
                        Text(option.title)
                            .font(.system(size: sizePt,
                                          weight: isSelected ? .semibold : (AppearanceMetrics.sizeChipFontSizes[option.title] != nil ? .semibold : .medium)))
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)
                            .padding(.horizontal, 4)
                            .frame(maxWidth: .infinity)
                            .frame(height: AppearanceMetrics.pillHeight - 2)
                        if isDefault && !isSelected {
                            Circle()
                                .fill(AppearanceColors.defaultDot)
                                .frame(width: 3.5, height: 3.5)
                                .padding(.bottom, 2)
                        }
                    }
                    .foregroundColor(
                        isHideSelected ? AppearanceColors.text :
                        (isSelected ? .white : (option.isHide ? AppearanceColors.secondaryText : AppearanceColors.text))
                    )
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(isHideSelected ? AppearanceColors.hideSelectedFill :
                                  (isSelected ? AppearanceColors.selectedChip : Color.clear))
                    )
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(option.title)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier("appearance-\(setting.key)-\(option.value)")
            }
        }
        .padding(2)
        .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(AppearanceColors.tabTrack))
    }
}

/// The name of a row with its icon in front.
@available(iOS 16.0, *)
private struct AppearanceLabel: View {
    let title: String
    let icon: String

    var body: some View {
        HStack(spacing: AppearanceMetrics.iconGap) {
            ReaderAppearanceGlyph(name: icon, size: AppearanceMetrics.iconSize)
                .foregroundColor(AppearanceColors.secondaryText)
            // ReaderAppearanceView.swift: a name of several words continues on a second line, but one word is
            // never broken in two. On a narrow phone (iPhone SE) the column is too tight for "NewsBlur", so a
            // single word shrinks a little to stay whole.
            Text(title)
                .font(.system(size: AppearanceMetrics.labelFontSize, weight: .semibold))
                .foregroundColor(AppearanceColors.text)
                .lineLimit(title.contains(" ") ? 2 : 1)
                .minimumScaleFactor(title.contains(" ") ? 1 : 0.7)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(minHeight: AppearanceMetrics.pillHeight)
    }
}

/// What one line of a group shows. ReaderAppearance.swift lists every on and off setting on its own; the
/// screen gathers neighbours into one Show row of chips, as the web does, and leaves one alone as a switch.
@available(iOS 16.0, *)
private enum AppearanceRow: Identifiable {
    case choices(ReaderAppearanceSetting)
    case show([ReaderAppearanceSetting])
    case toggle(ReaderAppearanceSetting)

    var id: String {
        switch self {
        case .choices(let setting), .toggle(let setting): return setting.key
        case .show(let settings): return "show-" + (settings.first?.key ?? "")
        }
    }

    /// The name in the row's column of names, or nil for a switch, whose name has the whole line.
    var columnTitle: String? {
        switch self {
        case .choices(let setting): return setting.title
        case .show: return NBLocalization.text("Show")
        case .toggle: return nil
        }
    }

    static func rows(for group: ReaderAppearanceGroup) -> [AppearanceRow] {
        var rows: [AppearanceRow] = []
        var toggles: [ReaderAppearanceSetting] = []
        func flush() {
            if toggles.count == 1 {
                rows.append(.toggle(toggles[0]))
            } else if !toggles.isEmpty {
                rows.append(.show(toggles))
            }
            toggles = []
        }
        for setting in group.settings {
            if setting.isToggle {
                toggles.append(setting)
            } else {
                flush()
                rows.append(.choices(setting))
            }
        }
        flush()
        return rows
    }
}

@available(iOS 16.0, *)
private struct AppearanceRowView: View {
    let row: AppearanceRow
    let labelWidth: CGFloat
    let revision: Int

    var body: some View {
        let _ = revision
        switch row {
        case .choices(let setting):
            if setting.isShowRow {
                line(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key)) {
                    ForEach(setting.options) { option in
                        showChip(option: option)
                    }
                }
            } else if setting.isSystemSize {
                HStack(spacing: AppearanceMetrics.labelGap) {
                    AppearanceLabel(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key))
                        .frame(width: labelWidth, alignment: .leading)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 4) {
                            Image(systemName: "checkmark.circle.fill")
                                .accessibilityHidden(true)
                            Text(NBLocalization.text("Use system size"))
                        }
                        .font(.footnote.weight(.semibold))
                        .foregroundColor(AppearanceColors.text)
                        HStack(spacing: 4) {
                            Text(NBLocalization.text("Preferences"))
                            Image(systemName: "chevron.forward")
                                .imageScale(.small)
                                .accessibilityHidden(true)
                            Text(NBLocalization.text("Text Size"))
                        }
                        .font(.caption)
                        .foregroundColor(AppearanceColors.secondaryText)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isSelected)
            } else if setting.isSpectrum {
                HStack(alignment: .center, spacing: AppearanceMetrics.labelGap) {
                    AppearanceLabel(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key))
                        .frame(width: labelWidth, alignment: .leading)
                    let currentValue = setting.isVirtual
                        ? ReaderAppearance.virtualValue(for: setting.key)
                        : (setting.displayedValue ?? ReaderAppearance.value(setting.key))
                    AppearanceSpectrumTrack(setting: setting, selectedValue: currentValue) { picked in
                        ReaderAppearance.set(picked, for: setting.key)
                    }
                    .frame(maxWidth: .infinity)
                }
            } else {
                line(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key)) {
                    ForEach(setting.options) { option in
                        chip(setting: setting, option: option)
                            .accessibilityIdentifier("appearance-\(setting.key)-\(option.value)")
                    }
                }
            }
        case .show(let settings):
            line(title: NBLocalization.text("Show"), icon: "show") {
                ForEach(settings) { setting in
                    legacyShowChip(setting: setting)
                }
            }
        case .toggle(let setting):
            HStack(spacing: AppearanceMetrics.labelGap) {
                AppearanceLabel(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key))
                Spacer(minLength: 0)
                Toggle("", isOn: Binding(
                    get: {
                        if setting.key == ReaderAppearance.bottomActionsKey {
                            return StoryActions.showsBottomActions
                        }
                        return ReaderAppearance.isOn(setting.key)
                    },
                    set: { isOn in
                        if setting.key == ReaderAppearance.bottomActionsKey {
                            StoryActions.setShowsBottomActions(isOn)
                        } else {
                            ReaderAppearance.set(isOn ? "on" : "off", for: setting.key)
                        }
                    }
                ))
                    .labelsHidden()
                    .tint(AppearanceColors.selected)
                    .scaleEffect(0.78, anchor: .trailing)
                    .frame(height: 26)
                    .padding(.trailing, 2)
                    .accessibilityLabel(setting.title)
                    .accessibilityIdentifier("appearance-\(setting.key)")
            }
        }
    }

    /// A name in the column of names with its choices beside it, wrapping under themselves.
    private func line<Chips: View>(title: String, icon: String, @ViewBuilder chips: () -> Chips) -> some View {
        HStack(alignment: .top, spacing: AppearanceMetrics.labelGap) {
            AppearanceLabel(title: title, icon: icon)
                .frame(width: labelWidth, alignment: .leading)
            AppearanceFlow() { chips() }
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    // ReaderAppearanceView.swift: helper methods capture self (and self.revision) so SwiftUI's
    // ForEach re-evaluates Show chips on every live appearance revision instead of memoizing them.
    private func showChip(option: ReaderAppearanceOption) -> some View {
        let _ = revision
        let isOn = ReaderAppearance.value(option.value) == option.onValue
        return AppearanceChip(title: option.title, icon: option.iconName,
                              isSelected: isOn, dimsWhenOff: true, strikeWhenOff: true) {
            let currentlyOn = ReaderAppearance.value(option.value) == option.onValue
            ReaderAppearance.set(currentlyOn ? option.offValue : option.onValue, for: option.value)
        }
        .accessibilityIdentifier("appearance-\(option.value)")
    }

    private func legacyShowChip(setting: ReaderAppearanceSetting) -> some View {
        let _ = revision
        let isOn = ReaderAppearance.isOn(setting.key)
        return AppearanceChip(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key),
                              isSelected: isOn, dimsWhenOff: true) {
            let currentlyOn = ReaderAppearance.isOn(setting.key)
            ReaderAppearance.set(currentlyOn ? "off" : "on", for: setting.key)
        }
        .accessibilityIdentifier("appearance-\(setting.key)")
    }

    @ViewBuilder
    private func chip(setting: ReaderAppearanceSetting, option: ReaderAppearanceOption) -> some View {
        let fixedImage = (setting.key == ReaderAppearance.previewImageKey && StoryRowLayout.imageMode(for: .titles) != "side")
            || (setting.key == ReaderAppearance.splitPreviewImageKey && StoryRowLayout.imageMode(for: .split) != "side")
        let icon = fixedImage ? nil : ReaderAppearanceIcon.name(forSetting: setting.key, option: option.value)
        let showsTitle = fixedImage || !ReaderAppearanceIcon.hidesTitle(forSetting: setting.key, option: option.value)
        if setting.isAccountToggles {
            // ReaderAppearanceView.swift: every chip is its own on and off switch, kept with the account.
            let isOn = ListenPreferences.isActionOn(option.value)
            AppearanceChip(title: option.title, icon: icon, image: ReaderAppearanceIcon.image(forOption: option.value),
                           showsTitle: showsTitle, isSelected: isOn, dimsWhenOff: true) {
                ListenPreferences.setAction(option.value, on: !ListenPreferences.isActionOn(option.value))
            }
        } else {
            AppearanceChip(title: option.title, icon: icon, showsTitle: showsTitle,
                           isSelected: (setting.displayedValue ?? ReaderAppearance.value(setting.key)) == option.value) {
                ReaderAppearance.set(option.value, for: setting.key)
            }
        }
    }
}

@available(iOS 16.0, *)
private struct ReaderAppearanceFramesKey: PreferenceKey {
    static var defaultValue: [String: CGRect] = [:]
    static func reduce(value: inout [String: CGRect], nextValue: () -> [String: CGRect]) {
        value.merge(nextValue()) { _, new in new }
    }
}

@available(iOS 16.0, *)
private struct ReaderAppearanceAnchorOriginsKey: PreferenceKey {
    static var defaultValue: [String: CGFloat] = [:]
    static func reduce(value: inout [String: CGFloat], nextValue: () -> [String: CGFloat]) {
        value.merge(nextValue()) { _, new in new }
    }

    static func value(for key: String, in geometry: GeometryProxy) -> [String: CGFloat] {
        guard geometry.size.height > 0 else { return [:] }
        let minY = geometry.frame(in: .named("ReaderAppearanceScrollContent")).minY
        guard minY.isFinite else { return [:] }
        return [key: minY]
    }
}

@available(iOS 16.0, *)
private extension View {
    @ViewBuilder
    func reportAppearanceFrame(_ id: String, enabled: Bool) -> some View {
        if enabled {
            background(GeometryReader { geo in
                Color.clear.preference(
                    key: ReaderAppearanceFramesKey.self,
                    value: geo.size.width > 0 && geo.size.height > 0
                        ? [id: geo.frame(in: .named("ReaderAppearanceRoot"))]
                        : [:]
                )
            })
        } else {
            self
        }
    }

    /// ReaderAppearanceView.swift records each section group's Y origin inside the ScrollView content space
    /// so post-presentation UIKit fallback scrolling can target any group accurately.
    func reportAppearanceAnchorOrigin(_ key: String) -> some View {
        background(GeometryReader { geo in
            Color.clear.preference(
                key: ReaderAppearanceAnchorOriginsKey.self,
                value: ReaderAppearanceAnchorOriginsKey.value(for: key, in: geo)
            )
        })
    }
}

/// Dedicated Paged Reading customization section rendered inside the Story tab of
/// `ReaderAppearanceView.swift` across iPhone, iPhone Duo, and iPad.
/// Every control updates the live 1-up or 2-up reader behind the sheet in real time.
@available(iOS 16.0, *)
private struct AppearanceDuoSectionView: View {
    let labelWidth: CGFloat
    let revision: Int
    let onRefresh: () -> Void

    static let rowTitles: [String] = [
        NBLocalization.text("Mode"),
        NBLocalization.text("Single page"),
        NBLocalization.text("Two page"),
        NBLocalization.text("Page width"),
        NBLocalization.text("Center gap"),
        NBLocalization.text("Swipe"),
        NBLocalization.text("Animation"),
        NBLocalization.text("Paper"),
        NBLocalization.text("Texture"),
        NBLocalization.text("Show"),
        NBLocalization.text("Footer"),
    ]

    private struct SegmentItem: Identifiable {
        let id: String
        let title: String
        let isDefault: Bool
    }

    var body: some View {
        let _ = revision
        let isDuoDevice = NewsBlurAppDelegate.shared?.detailViewController?.canToggleDuoFullscreenReader == true
        let isPad = UIDevice.current.userInterfaceIdiom == .pad
        let supportsTwoUp = isDuoDevice || isPad
        let singlePagePaged = DuoPagedReaderPreferences.isSinglePagePagedEnabled()
        let twoUpPaged = DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: isDuoDevice)
        let isAnyPaged = singlePagePaged || (supportsTwoUp && twoUpPaged)
        let showsTwoUpOptions = supportsTwoUp && twoUpPaged
        let pageWidth = DuoPagedReaderPreferences.pageWidth()
        let centerGap = DuoPagedReaderPreferences.centerGap()
        let turnAnimation = DuoPagedReaderPreferences.turnAnimation()
        let isHorizontal = NewsBlurAppDelegate.shared?.storyPagesViewController?.isHorizontal ?? true
        let footerEnabled = DuoPagedReaderPreferences.isFooterEnabled()
        let edgeTapEnabled = DuoPagedReaderPreferences.isEdgeTapEnabled()
        let spineEnabled = DuoPagedReaderPreferences.showsSpineLine()
        let textureIntensity = DuoPagedReaderPreferences.paperTextureIntensity()
        let textureStyle = DuoPagedReaderPreferences.paperTextureStyle()
        let leftMetric = DuoPagedReaderPreferences.leftFooterMetric()
        let rightMetric = DuoPagedReaderPreferences.rightFooterMetric()

        return VStack(alignment: .leading, spacing: 0) {
            Rectangle().fill(AppearanceColors.rule).frame(height: 1)
                .padding(.top, 9)
                .padding(.bottom, 9)

            Text(NBLocalization.text("Paged Reading").uppercased())
                .font(.system(size: 10.5, weight: .bold))
                .kerning(0.9)
                .foregroundColor(AppearanceColors.secondaryText)
                .padding(.bottom, 3)

            if supportsTwoUp {
                // Single-page mode (split view, portrait, closed outer display, inline cards): Paged | Scroll
                spectrumRow(
                    title: NBLocalization.text("Single page"),
                    symbol: "doc.text",
                    items: [
                        SegmentItem(id: "paged", title: NBLocalization.text("Paged"), isDefault: false),
                        SegmentItem(id: "scroll", title: NBLocalization.text("Scroll"), isDefault: true),
                    ],
                    selectedId: singlePagePaged ? "paged" : "scroll",
                    accessibilityPrefix: "appearance-paged-single"
                ) { picked in
                    let nextPaged = (picked == "paged")
                    DuoPagedReaderPreferences.setSinglePagePagedEnabled(nextPaged)
                    NewsBlurAppDelegate.shared?.storyPagesViewController?.changedDuoPagedMode()
                    onRefresh()
                }

                // Two-page mode (Duo landscape full-screen / iPad wide landscape): Paged | Scroll
                spectrumRow(
                    title: NBLocalization.text("Two page"),
                    symbol: "book.pages",
                    items: [
                        SegmentItem(id: "paged", title: NBLocalization.text("Paged"), isDefault: isDuoDevice),
                        SegmentItem(id: "scroll", title: NBLocalization.text("Scroll"), isDefault: !isDuoDevice),
                    ],
                    selectedId: twoUpPaged ? "paged" : "scroll",
                    accessibilityPrefix: "appearance-duo-mode"
                ) { picked in
                    let nextPaged = (picked == "paged")
                    DuoPagedReaderPreferences.setTwoUpPagedEnabled(nextPaged, isDuoDevice: isDuoDevice)
                    NewsBlurAppDelegate.shared?.storyPagesViewController?.changedDuoPagedMode()
                    onRefresh()
                }
            } else {
                // Regular iPhone / compact display: Single-page Paged | Scroll
                spectrumRow(
                    title: NBLocalization.text("Mode"),
                    symbol: "book.pages",
                    items: [
                        SegmentItem(id: "paged", title: NBLocalization.text("Paged"), isDefault: false),
                        SegmentItem(id: "scroll", title: NBLocalization.text("Scroll"), isDefault: true),
                    ],
                    selectedId: singlePagePaged ? "paged" : "scroll",
                    accessibilityPrefix: "appearance-paged-single"
                ) { picked in
                    let nextPaged = (picked == "paged")
                    DuoPagedReaderPreferences.setSinglePagePagedEnabled(nextPaged)
                    NewsBlurAppDelegate.shared?.storyPagesViewController?.changedDuoPagedMode()
                    onRefresh()
                }
            }

            if isAnyPaged {
                // Page width (4 levels: Narrow, Default, Wide, Widest)
                spectrumRow(
                    title: NBLocalization.text("Page width"),
                    symbol: "arrow.left.and.right.square",
                    items: DuoPagedPageWidth.allCases.map {
                        SegmentItem(id: $0.rawValue, title: $0.displayName, isDefault: $0 == .standard)
                    },
                    selectedId: pageWidth.rawValue,
                    accessibilityPrefix: "appearance-duo-width"
                ) { picked in
                    if let width = DuoPagedPageWidth(rawValue: picked) {
                        DuoPagedReaderPreferences.setPageWidth(width)
                        onRefresh()
                    }
                }

                if showsTwoUpOptions {
                    // Center gap (3 levels: Tight, Default, Wide — 2-up spreads only)
                    spectrumRow(
                        title: NBLocalization.text("Center gap"),
                        symbol: "rectangle.split.2x1",
                        items: DuoPagedCenterGap.allCases.map {
                            SegmentItem(id: $0.rawValue, title: $0.displayName, isDefault: $0 == .standard)
                        },
                        selectedId: centerGap.rawValue,
                        accessibilityPrefix: "appearance-duo-gap"
                    ) { picked in
                        if let gap = DuoPagedCenterGap(rawValue: picked) {
                            DuoPagedReaderPreferences.setCenterGap(gap)
                            onRefresh()
                        }
                    }
                }

                // Swipe direction (Horizontal | Vertical, synced with scroll_stories_horizontally)
                spectrumRow(
                    title: NBLocalization.text("Swipe"),
                    symbol: "hand.draw",
                    items: [
                        SegmentItem(id: "horizontal", title: NBLocalization.text("Horizontal"), isDefault: true),
                        SegmentItem(id: "vertical", title: NBLocalization.text("Vertical"), isDefault: false),
                    ],
                    selectedId: isHorizontal ? "horizontal" : "vertical",
                    accessibilityPrefix: "appearance-duo-swipe"
                ) { picked in
                    let horizontal = (picked == "horizontal")
                    UserDefaults.standard.set(horizontal, forKey: "scroll_stories_horizontally")
                    UserDefaults.standard.synchronize()
                    NewsBlurAppDelegate.shared?.storyPagesViewController?.changedScrollOrientation()
                    onRefresh()
                }

                // Page turn animation (Swipe | Curl | Book flip)
                spectrumRow(
                    title: NBLocalization.text("Animation"),
                    symbol: "square.on.square",
                    items: DuoPagedTurnAnimation.allCases.map {
                        SegmentItem(id: $0.rawValue, title: $0.displayName, isDefault: $0 == .swipe)
                    },
                    selectedId: turnAnimation.rawValue,
                    accessibilityPrefix: "appearance-duo-animation"
                ) { picked in
                    if let style = DuoPagedTurnAnimation(rawValue: picked) {
                        DuoPagedReaderPreferences.setTurnAnimation(style)
                        onRefresh()
                    }
                }

                // Show toggles: Footer | Edge tap | (Spine for 2-up)
                HStack(alignment: .top, spacing: AppearanceMetrics.labelGap) {
                    rowLabel(title: NBLocalization.text("Show"), symbol: "eye")
                        .frame(width: labelWidth, alignment: .leading)
                    AppearanceFlow {
                        duoToggleChip(
                            title: NBLocalization.text("Footer"),
                            isOn: footerEnabled,
                            accessibilityId: "appearance-duo-footer-toggle"
                        ) {
                            DuoPagedReaderPreferences.setFooterEnabled(!footerEnabled)
                            onRefresh()
                        }
                        duoToggleChip(
                            title: NBLocalization.text("Edge tap"),
                            isOn: edgeTapEnabled,
                            accessibilityId: "appearance-duo-edgetap-toggle"
                        ) {
                            DuoPagedReaderPreferences.setEdgeTapEnabled(!edgeTapEnabled)
                            onRefresh()
                        }
                        if showsTwoUpOptions {
                            duoToggleChip(
                                title: NBLocalization.text("Spine"),
                                isOn: spineEnabled,
                                accessibilityId: "appearance-duo-spine-toggle"
                            ) {
                                DuoPagedReaderPreferences.setShowsSpineLine(!spineEnabled)
                                onRefresh()
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 2.5)

                if footerEnabled {
                    // Left & Right footer metric pickers inline via native menus.
                    HStack(alignment: .center, spacing: AppearanceMetrics.labelGap) {
                        rowLabel(title: NBLocalization.text("Footer"), symbol: "dock.rectangle")
                            .frame(width: labelWidth, alignment: .leading)
                        HStack(spacing: 6) {
                            footerMenuPill(
                                prefix: NBLocalization.text("L"),
                                metric: leftMetric,
                                accessibilityId: "appearance-duo-footer-left"
                            ) { chosen in
                                DuoPagedReaderPreferences.setLeftFooterMetric(chosen)
                                onRefresh()
                            }
                            footerMenuPill(
                                prefix: NBLocalization.text("R"),
                                metric: rightMetric,
                                accessibilityId: "appearance-duo-footer-right"
                            ) { chosen in
                                DuoPagedReaderPreferences.setRightFooterMetric(chosen)
                                onRefresh()
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .padding(.vertical, 2.5)
                }
            }

            // Paper surface style (Cotton | Linen | Watercolor) + intensity slider (0% Off ... 100%).
            spectrumRow(
                title: NBLocalization.text("Paper"),
                symbol: "doc.plaintext",
                items: DuoPagedPaperTextureStyle.allCases.map {
                    SegmentItem(id: $0.rawValue, title: $0.displayName, isDefault: $0 == .cotton)
                },
                selectedId: textureStyle.rawValue,
                accessibilityPrefix: "appearance-duo-paper-style"
            ) { picked in
                if let style = DuoPagedPaperTextureStyle(rawValue: picked) {
                    DuoPagedReaderPreferences.setPaperTextureStyle(style)
                    if DuoPagedReaderPreferences.paperTextureIntensity() < 0.01 {
                        DuoPagedReaderPreferences.setPaperTextureIntensity(0.55)
                    }
                    onRefresh()
                }
            }

            HStack(alignment: .center, spacing: AppearanceMetrics.labelGap) {
                rowLabel(title: NBLocalization.text("Texture"), symbol: "sparkles")
                    .frame(width: labelWidth, alignment: .leading)
                HStack(spacing: 8) {
                    Slider(
                        value: Binding(
                            get: { DuoPagedReaderPreferences.paperTextureIntensity() },
                            set: { newValue in
                                DuoPagedReaderPreferences.setPaperTextureIntensity(newValue)
                                onRefresh()
                            }
                        ),
                        in: 0...1,
                        step: 0.05
                    )
                    .tint(AppearanceColors.selected)
                    .accessibilityLabel(NBLocalization.text("Paper texture"))
                    .accessibilityIdentifier("appearance-duo-texture-slider")

                    let pct = Int((textureIntensity * 100).rounded())
                    Text(pct == 0 ? NBLocalization.text("Off") : "\(pct)%")
                        .font(.system(size: 11.5, weight: .medium).monospacedDigit())
                        .foregroundColor(pct == 0 ? AppearanceColors.secondaryText : AppearanceColors.text)
                        .frame(width: 34, alignment: .trailing)
                }
                .frame(maxWidth: .infinity)
            }
            .padding(.vertical, 2.5)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("appearance-duo-section")
    }

    private func rowLabel(title: String, symbol: String) -> some View {
        HStack(spacing: AppearanceMetrics.iconGap) {
            Image(systemName: symbol)
                .font(.system(size: AppearanceMetrics.iconSize - 1, weight: .medium))
                .frame(width: AppearanceMetrics.iconSize, height: AppearanceMetrics.iconSize)
                .foregroundColor(AppearanceColors.secondaryText)
                .accessibilityHidden(true)
            Text(title)
                .font(.system(size: AppearanceMetrics.labelFontSize, weight: .semibold))
                .foregroundColor(AppearanceColors.text)
                .lineLimit(title.contains(" ") ? 2 : 1)
                .minimumScaleFactor(title.contains(" ") ? 1 : 0.7)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(minHeight: AppearanceMetrics.pillHeight)
    }

    private func spectrumRow(title: String,
                             symbol: String,
                             items: [SegmentItem],
                             selectedId: String,
                             accessibilityPrefix: String,
                             onSelect: @escaping (String) -> Void) -> some View {
        HStack(alignment: .center, spacing: AppearanceMetrics.labelGap) {
            rowLabel(title: title, symbol: symbol)
                .frame(width: labelWidth, alignment: .leading)
            HStack(spacing: 2) {
                ForEach(items) { item in
                    let isSelected = item.id == selectedId
                    Button {
                        onSelect(item.id)
                    } label: {
                        ZStack(alignment: .bottom) {
                            Text(item.title)
                                .font(.system(size: items.count >= 4 ? 12 : 12.5,
                                              weight: isSelected ? .semibold : .medium))
                                .lineLimit(1)
                                .minimumScaleFactor(0.75)
                                .padding(.horizontal, 4)
                                .frame(maxWidth: .infinity)
                                .frame(height: AppearanceMetrics.pillHeight - 2)
                            if item.isDefault && !isSelected {
                                Circle()
                                    .fill(AppearanceColors.defaultDot)
                                    .frame(width: 3.5, height: 3.5)
                                    .padding(.bottom, 2)
                            }
                        }
                        .foregroundColor(isSelected ? .white : AppearanceColors.text)
                        .background(
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .fill(isSelected ? AppearanceColors.selectedChip : Color.clear)
                        )
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(item.title)
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                    .accessibilityIdentifier("\(accessibilityPrefix)-\(item.id)")
                }
            }
            .padding(2)
            .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(AppearanceColors.tabTrack))
            .frame(maxWidth: .infinity)
        }
        .padding(.vertical, 2.5)
    }

    private func duoToggleChip(title: String,
                               isOn: Bool,
                               accessibilityId: String,
                               action: @escaping () -> Void) -> some View {
        AppearanceChip(
            title: title,
            isSelected: isOn,
            dimsWhenOff: true,
            strikeWhenOff: true,
            action: action
        )
        .accessibilityIdentifier(accessibilityId)
    }

    private func footerMenuPill(prefix: String,
                                metric: DuoPagedFooterMetric,
                                accessibilityId: String,
                                onSelect: @escaping (DuoPagedFooterMetric) -> Void) -> some View {
        Menu {
            ForEach(DuoPagedFooterMetric.allCases, id: \.rawValue) { option in
                Button {
                    onSelect(option)
                } label: {
                    if option == metric {
                        Label(option.displayName, systemImage: "checkmark")
                    } else {
                        Text(option.displayName)
                    }
                }
            }
        } label: {
            HStack(spacing: 4) {
                Text("\(prefix):")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundColor(AppearanceColors.secondaryText)
                Text(metric.shortName)
                    .font(.system(size: 12, weight: .medium))
                    .foregroundColor(AppearanceColors.text)
                    .lineLimit(1)
                Image(systemName: "chevron.up.chevron.down")
                    .font(.system(size: 9, weight: .semibold))
                    .foregroundColor(AppearanceColors.secondaryText)
            }
            .padding(.horizontal, 8)
            .frame(maxWidth: .infinity)
            .frame(height: AppearanceMetrics.pillHeight)
            .background(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .fill(AppearanceColors.chip)
            )
            .contentShape(Rectangle())
        }
        .accessibilityLabel("\(prefix) footer: \(metric.displayName)")
        .accessibilityIdentifier(accessibilityId)
    }
}

@available(iOS 16.0, *)
struct ReaderAppearanceView: View {
    @ObservedObject var model: ReaderAppearanceModel
    let dismiss: () -> Void
    var initialScrollAnchorKey: String? = nil
    var onFramesChange: (([String: CGRect]) -> Void)? = nil

    @State private var didPerformInitialScroll = false
    @State private var didScrollForMeasuredAnchor = false

    private var reportsFrames: Bool { onFramesChange != nil }

    var body: some View {
        let _ = model.revision
        GeometryReader { geometry in
            content(screenWidth: geometry.size.width)
                .coordinateSpace(name: "ReaderAppearanceRoot")
                .onPreferenceChange(ReaderAppearanceFramesKey.self) { frames in
                    onFramesChange?(frames)
                }
        }
    }

    private func content(screenWidth: CGFloat) -> some View {
        let revision = model.revision
        let compactPhone = ReaderTitlesViewMode.isCompactPhone
        let collection = NewsBlurAppDelegate.shared?.storiesCollection
        let river = collection?.isRiverOrSocial == true || collection?.isTrending == true
        // ReaderAppearance.swift offers the full byline when editing Story titles before opening a feed.
        let showSites = river || (model.area.isStoryTitles && collection?.activeFeed == nil)
        let grouped = ReaderAppearance.groups(for: model.area, compactPhone: compactPhone, river: showSites)
            .map { (group: $0, rows: AppearanceRow.rows(for: $0)) }
        let showDuoSection: Bool
        #if targetEnvironment(macCatalyst)
        showDuoSection = false
        #else
        showDuoSection = (model.area == .detail)
        #endif
        let duoTitles = showDuoSection ? AppearanceDuoSectionView.rowTitles : []
        let titles = grouped.flatMap { $0.rows.compactMap(\.columnTitle) } + duoTitles + [NBLocalization.text("Preset")]
            + ReaderAppearance.presetFamilies(for: model.area).map(\.title)
        let labelWidth = AppearanceMetrics.labelColumnWidth(for: titles, screenWidth: screenWidth)
        let groups = grouped.map { entry in (group: entry.group, rows: entry.rows.map { ($0, labelWidth) }) }
        return VStack(spacing: 0) {
            header
            ScrollViewReader { scrollProxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if model.area.isStoryTitles {
                            viewSwitcher(compactPhone: compactPhone)
                        }
                        presets(labelWidth: labelWidth, screenWidth: screenWidth)
                        if showDuoSection {
                            AppearanceDuoSectionView(
                                labelWidth: labelWidth,
                                revision: revision,
                                onRefresh: { model.bumpRevision() }
                            )
                            .padding(.horizontal, AppearanceMetrics.margin)
                        }
                        ForEach(groups, id: \.group.id) { entry in
                            VStack(alignment: .leading, spacing: 0) {
                                Rectangle().fill(AppearanceColors.rule).frame(height: 1)
                                    .padding(.top, 9)
                                    .padding(.bottom, 9)
                                Text(entry.group.title.uppercased())
                                    .font(.system(size: 10.5, weight: .bold))
                                    .kerning(0.9)
                                    .foregroundColor(AppearanceColors.secondaryText)
                                    .padding(.bottom, 3)
                                ForEach(entry.rows, id: \.0.id) { row, labelWidth in
                                    AppearanceRowView(row: row, labelWidth: labelWidth, revision: revision)
                                        .padding(.vertical, 2.5)
                                }
                            }
                            .padding(.horizontal, AppearanceMetrics.margin)
                            .reportAppearanceAnchorOrigin(entry.group.scrollAnchorKey)
                            .id(Self.scrollTargetId(for: entry.group.scrollAnchorKey))
                        }
                    }
                    .padding(.top, 2)
                    .padding(.bottom, 16)
                    .coordinateSpace(name: "ReaderAppearanceScrollContent")
                }
                .onPreferenceChange(ReaderAppearanceAnchorOriginsKey.self) { origins in
                    guard !origins.isEmpty else { return }
                    let targetKey = initialScrollAnchorKey
                    let hadTargetOrigin = targetKey.flatMap { model.anchorOrigins[$0] } != nil
                    model.updateAnchorOrigins(origins)
                    guard let targetKey,
                          !didScrollForMeasuredAnchor,
                          !hadTargetOrigin,
                          origins[targetKey] != nil else { return }
                    didScrollForMeasuredAnchor = true
                    let targetId = Self.scrollTargetId(for: targetKey)
                    DispatchQueue.main.async {
                        scrollProxy.scrollTo(targetId, anchor: .top)
                    }
                }
                .onAppear {
                    guard !didPerformInitialScroll, let targetKey = initialScrollAnchorKey else { return }
                    didPerformInitialScroll = true
                    let targetId = Self.scrollTargetId(for: targetKey)
                    DispatchQueue.main.async {
                        scrollProxy.scrollTo(targetId, anchor: .top)
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
                            withAnimation(.easeOut(duration: 0.22)) {
                                scrollProxy.scrollTo(targetId, anchor: .top)
                            }
                        }
                    }
                }
                .onChange(of: model.scrollToAnchorRequestID) { _ in
                    guard let targetKey = initialScrollAnchorKey,
                          groups.contains(where: { $0.group.scrollAnchorKey == targetKey }) else { return }
                    let targetId = Self.scrollTargetId(for: targetKey)
                    withAnimation(.easeOut(duration: 0.22)) {
                        scrollProxy.scrollTo(targetId, anchor: .top)
                    }
                }
            }
        }
        .background(AppearanceColors.background.ignoresSafeArea())
    }

    static func scrollTargetId(for anchorKey: String) -> String {
        "appearance-group-\(anchorKey)"
    }

    /// ReaderAppearanceView.swift: sticky per-feed/folder View switcher shown at the top of `Story titles`,
    /// paired with the parallel H4 scope bar and left accent spine when overridden.
    private func viewSwitcher(compactPhone: Bool) -> some View {
        let modes = ReaderTitlesViewMode.modes(compactPhone: compactPhone)
        let selectedMode = model.titlesViewMode
        let defaultMode = ReaderTitlesViewMode.defaultMode(compactPhone: compactPhone)
        let activeScope = ReaderAppearance.activeScope
        let hasOverride = activeScope != nil && ReaderTitlesViewMode.hasLayoutOverride(compactPhone: compactPhone)
        let accentColor = activeScope.map { AppearanceScopeColors.make(for: $0).base } ?? AppearanceColors.selected
        return VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .center, spacing: 6) {
                Text(NBLocalization.text("View").uppercased())
                    .font(.system(size: 10.5, weight: .bold))
                    .kerning(0.9)
                    .foregroundColor(AppearanceColors.secondaryText)
                Spacer(minLength: 0)
            }
            .frame(height: 24)
            .padding(.bottom, 3)

            if let scope = activeScope {
                AppearanceH4ScopeBar(
                    scope: scope,
                    isOverridden: hasOverride,
                    defaultSummary: String(format: NBLocalization.text("All feeds (%@)"), defaultMode.title),
                    globalFallbackLabel: String(format: NBLocalization.text("Global: %@"), defaultMode.title),
                    promoteTitle: NBLocalization.text("Use as default"),
                    barAccessibilityId: "appearance-view-scope-bar",
                    nameAccessibilityId: "appearance-view-scope-name",
                    promoteAccessibilityId: "appearance-promote-view",
                    clearAccessibilityId: "appearance-clear-view-override",
                    reportsFrames: reportsFrames,
                    onPromote: { model.makeCurrentLayoutDefault(compactPhone: compactPhone) },
                    onClear: { model.clearLayoutOverride(compactPhone: compactPhone) }
                )
                .padding(.bottom, 6)
            }

            AppearanceAccentSpineContainer(
                isActive: hasOverride,
                accentColor: accentColor,
                accessibilityId: "appearance-view-accent-spine",
                reportsFrames: reportsFrames
            ) {
                HStack(spacing: 2) {
                    ForEach(modes) { mode in
                        let isSelected = selectedMode == mode
                        let isDefaultMarker = hasOverride && mode == defaultMode && !isSelected
                        Button {
                            model.selectTitlesView(mode, compactPhone: compactPhone)
                        } label: {
                            ZStack(alignment: .bottom) {
                                HStack(spacing: 5) {
                                    Image(systemName: mode.symbolName)
                                        .font(.system(size: 11.5, weight: .semibold))
                                    Text(mode.title)
                                        .font(.system(size: 12.5, weight: .semibold))
                                        .lineLimit(1)
                                        .minimumScaleFactor(0.8)
                                }
                                .padding(.horizontal, 6)
                                .frame(maxWidth: .infinity)
                                .frame(height: 30)

                                if isDefaultMarker {
                                    Capsule(style: .continuous)
                                        .fill(AppearanceColors.defaultDot)
                                        .frame(width: 10, height: 2)
                                        .padding(.bottom, 2.5)
                                        .accessibilityHidden(true)
                                }
                            }
                            .foregroundColor(isSelected ? AppearanceColors.text : AppearanceColors.secondaryText)
                            .background(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .fill(isSelected ? AppearanceColors.tabActive : Color.clear)
                                    .shadow(color: Color.black.opacity(isSelected ? 0.14 : 0), radius: 1, y: 1)
                            )
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(mode.title)
                        .accessibilityAddTraits(isSelected ? .isSelected : [])
                        .accessibilityIdentifier("appearance-view-\(mode.rawValue)")
                    }
                }
                .padding(2)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(AppearanceColors.tabTrack))
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("appearance-view-switcher")
            }

            Rectangle().fill(AppearanceColors.rule).frame(height: 1)
                .padding(.top, 9)
        }
        .padding(.horizontal, AppearanceMetrics.margin)
        .padding(.top, 2)
        .padding(.bottom, 4)
    }

    // ReaderAppearanceView.swift: the tab's own name sits left of the tabs where there is room for it (an
    // iPad's popover); on an iPhone the tabs take the whole line and the raised tab says where you are.
    // Room is kept for the longest of the three names, so the tabs stay put when the tab changes.
    private var header: some View {
        let activeTopLevel = model.area.topLevelArea
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                ZStack(alignment: .leading) {
                    ForEach(ReaderAppearanceArea.topLevelAreas, id: \.self) { area in
                        Text(area.title)
                            .opacity(area == activeTopLevel ? 1 : 0)
                            .accessibilityHidden(area != activeTopLevel)
                    }
                }
                .font(.system(size: 18, weight: .bold))
                .tracking(-0.3)
                .foregroundColor(AppearanceColors.text)
                .lineLimit(1)
                .fixedSize()
                Spacer(minLength: 0)
                tabs(filling: false)
                done
            }
            HStack(spacing: 10) {
                tabs(filling: true)
                done
            }
        }
        .padding(.horizontal, AppearanceMetrics.margin)
        .padding(.top, WindowLightSheetMetrics.headerTopPadding)
        .padding(.bottom, WindowLightSheetMetrics.headerBottomPadding)
    }

    private var done: some View {
        WindowLightCloseButton(
            action: dismiss,
            accessibilityId: "appearance-done"
        )
        .padding(.trailing, -7)
    }

    /// The three screens as tabs on one track, the open one raised, as media/css/reader/appearance_popover.css
    /// draws them. Magazine and Grid map under the `Story titles` tab.
    private func tabs(filling: Bool) -> some View {
        let activeTopLevel = model.area.topLevelArea
        return HStack(spacing: 2) {
            ForEach(ReaderAppearanceArea.topLevelAreas, id: \.self) { area in
                let isSelected = area == activeTopLevel
                Button {
                    if area == .titles {
                        model.area = model.lastTitlesArea
                    } else {
                        model.area = area
                    }
                } label: {
                    HStack(spacing: 5) {
                        ReaderAppearanceGlyph(name: ReaderAppearanceIcon.name(for: area), size: 12)
                        Text(area.title)
                            .font(.system(size: 12.5, weight: .semibold))
                            .lineLimit(1)
                            .fixedSize()
                    }
                    .padding(.horizontal, 9)
                    .frame(maxWidth: filling ? .infinity : nil)
                    .frame(height: 28)
                    .foregroundColor(isSelected ? AppearanceColors.text : AppearanceColors.secondaryText)
                    .background(RoundedRectangle(cornerRadius: 7, style: .continuous)
                        .fill(isSelected ? AppearanceColors.tabActive : Color.clear)
                        .shadow(color: Color.black.opacity(isSelected ? 0.14 : 0), radius: 1, y: 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier("appearance-area-\(area.rawValue)")
            }
        }
        .padding(2)
        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(AppearanceColors.tabTrack))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("appearance-areas")
    }

    @ViewBuilder
    private func presets(labelWidth: CGFloat, screenWidth: CGFloat) -> some View {
        let families = ReaderAppearance.presetFamilies(for: model.area)
        if families.isEmpty {
            presetRow(labelWidth: labelWidth)
        } else {
            presetFamilies(families, labelWidth: labelWidth, screenWidth: screenWidth)
        }
    }

    static func stylesSectionTitle(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .split: return NBLocalization.text("Split styles")
        case .titles: return NBLocalization.text("List styles")
        case .magazine: return NBLocalization.text("Magazine styles")
        case .grid: return NBLocalization.text("Grid styles")
        case .detail: return NBLocalization.text("Story styles")
        case .feeds: return NBLocalization.text("Styles")
        }
    }

    static func styleGlobalSummary(for area: ReaderAppearanceArea, globalStyleTitle: String) -> String {
        switch area {
        case .split:
            return String(format: NBLocalization.text("All Split views (%@)"), globalStyleTitle)
        case .titles:
            return String(format: NBLocalization.text("All List views (%@)"), globalStyleTitle)
        case .magazine:
            return String(format: NBLocalization.text("All Magazine views (%@)"), globalStyleTitle)
        case .grid:
            return String(format: NBLocalization.text("All Grid views (%@)"), globalStyleTitle)
        case .detail:
            return String(format: NBLocalization.text("All Stories (%@)"), globalStyleTitle)
        case .feeds:
            return String(format: NBLocalization.text("All Feeds (%@)"), globalStyleTitle)
        }
    }

    static func stylePromoteTitle(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .split: return NBLocalization.text("Use as default for Split")
        case .titles: return NBLocalization.text("Use as default for List")
        case .magazine: return NBLocalization.text("Use as default for Magazine")
        case .grid: return NBLocalization.text("Use as default for Grid")
        case .detail: return NBLocalization.text("Use as default for Stories")
        case .feeds: return NBLocalization.text("Use as default")
        }
    }

    /// The styles of all five areas in families, with a compact 24pt `<VIEW> STYLES` header row (`↺ Reset` on the right),
    /// the parallel fixed-height H4 scope bar directly below (when scoped on overridable areas), and V2's 2.5pt colored
    /// left accent spine wrapping the style family rows and Per-Style Variant bar (never Customize) when overridden.
    private func presetFamilies(_ families: [(title: String, presets: [ReaderAppearancePreset])],
                                labelWidth: CGFloat,
                                screenWidth: CGFloat) -> some View {
        // ReaderAppearanceView.swift: reading the revision makes the style & variant rows follow every change.
        _ = model.revision
        let activeStyle = ReaderAppearance.currentStyle(for: model.area)
        let activeVariant = ReaderAppearance.currentVariant(for: model.area)
        let globalStyle = ReaderAppearance.globalStyle(for: model.area)
        let globalVariant = ReaderAppearance.globalVariant(for: model.area)
        let modified = ReaderAppearance.isModified(for: model.area)
        let activeScope = model.area == .feeds ? nil : ReaderAppearance.activeScope
        let hasStyleOverride = activeScope != nil && ReaderAppearance.hasStyleOverride(for: model.area)
        let accentColor = activeScope.map { AppearanceScopeColors.make(for: $0).base } ?? AppearanceColors.selected
        return VStack(alignment: .leading, spacing: 0) {
            // Compact 24pt section header: `<VIEW> STYLES` on left, compact `↺ Reset` capsule on right when modified.
            HStack(alignment: .center, spacing: 6) {
                Text(Self.stylesSectionTitle(for: model.area).uppercased())
                    .font(.system(size: 10.5, weight: .bold))
                    .kerning(0.9)
                    .foregroundColor(AppearanceColors.secondaryText)
                    .lineLimit(1)
                    .fixedSize()
                Spacer(minLength: 4)
                if modified {
                    Button {
                        ReaderAppearance.resetStyle(for: model.area)
                    } label: {
                        HStack(spacing: 3) {
                            Image(systemName: "arrow.counterclockwise")
                                .font(.system(size: 9.5, weight: .bold))
                            Text(NBLocalization.text("Reset"))
                                .font(.system(size: 11, weight: .semibold))
                                .lineLimit(1)
                                .fixedSize()
                        }
                        .padding(.horizontal, 7)
                        .frame(height: 21)
                        .foregroundColor(AppearanceColors.variantActiveText)
                        .background(Capsule().fill(AppearanceColors.variantActiveBg))
                    }
                    .buttonStyle(.plain)
                    .fixedSize()
                    .accessibilityLabel(String(format: NBLocalization.text("Reset to %@"), activeStyle.title))
                    .accessibilityIdentifier("appearance-reset-style")
                    .reportAppearanceFrame("appearance-reset-style", enabled: reportsFrames)
                }
            }
            .frame(height: 24)
            .padding(.top, 4)
            .padding(.bottom, 4)

            if let scope = activeScope {
                AppearanceH4ScopeBar(
                    scope: scope,
                    isOverridden: hasStyleOverride,
                    defaultSummary: Self.styleGlobalSummary(for: model.area, globalStyleTitle: globalStyle.title),
                    globalFallbackLabel: String(format: NBLocalization.text("Global: %@"), globalStyle.title),
                    promoteTitle: Self.stylePromoteTitle(for: model.area),
                    barAccessibilityId: "appearance-style-scope-bar",
                    nameAccessibilityId: "appearance-style-scope-name",
                    promoteAccessibilityId: "appearance-promote-style",
                    clearAccessibilityId: "appearance-clear-style-override",
                    reportsFrames: reportsFrames,
                    onPromote: { ReaderAppearance.promoteStyleToGlobalDefault(for: model.area) },
                    onClear: { ReaderAppearance.clearStyleOverrideForActiveFeed(area: model.area) }
                )
                .padding(.bottom, 6)
            }

            AppearanceAccentSpineContainer(
                isActive: hasStyleOverride,
                accentColor: accentColor,
                accessibilityId: "appearance-style-accent-spine",
                reportsFrames: reportsFrames
            ) {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(families, id: \.title) { family in
                        HStack(alignment: .top, spacing: AppearanceMetrics.labelGap) {
                            AppearanceLabel(title: family.title, icon: "preset")
                                .frame(width: labelWidth, alignment: .leading)
                            AppearanceFlow() {
                                ForEach(family.presets) { preset in
                                    let isSelected = preset.name == activeStyle.name
                                    let marksGlobal = hasStyleOverride && preset.name == globalStyle.name
                                    AppearanceChip(title: preset.title,
                                                   isSelected: isSelected,
                                                   marksGlobalDefault: marksGlobal) {
                                        ReaderAppearance.applyPreset(named: preset.name, area: model.area)
                                    }
                                    .accessibilityIdentifier("appearance-preset-\(preset.name)")
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .padding(.vertical, 2.5)
                    }

                    if activeStyle.variants.count > 1 {
                        HStack(alignment: .center, spacing: AppearanceMetrics.labelGap) {
                            Text(NBLocalization.text("Variant"))
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundColor(AppearanceColors.secondaryText)
                                .frame(width: labelWidth, alignment: .leading)
                            AppearanceFlow(spacing: 5) {
                                ForEach(activeStyle.variants) { variant in
                                    let isSelected = variant.id == activeVariant.id
                                    let isGlobalVariantMarker = hasStyleOverride
                                        && activeStyle.name == globalStyle.name
                                        && variant.id == globalVariant.id
                                        && !isSelected
                                    Button {
                                        ReaderAppearance.applyVariant(variant.id, area: model.area)
                                    } label: {
                                        ZStack(alignment: .bottom) {
                                            Text(variant.title)
                                                .font(.system(size: 12, weight: isSelected ? .semibold : .medium))
                                                .lineLimit(1)
                                                .padding(.horizontal, 9)
                                                .frame(height: 26)

                                            if isGlobalVariantMarker {
                                                Capsule(style: .continuous)
                                                    .fill(AppearanceColors.defaultDot)
                                                    .frame(width: 10, height: 2)
                                                    .padding(.bottom, 2)
                                                    .accessibilityHidden(true)
                                            }
                                        }
                                        .foregroundColor(isSelected ? AppearanceColors.variantActiveText : AppearanceColors.text)
                                        .background(
                                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                                .fill(isSelected ? AppearanceColors.variantActiveBg : AppearanceColors.chip)
                                        )
                                        .overlay(
                                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                                .strokeBorder(isSelected ? AppearanceColors.variantActiveBorder : AppearanceColors.rule, lineWidth: 1)
                                        )
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                                    .accessibilityIdentifier("appearance-variant-\(variant.id)")
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 6)
                        .background(
                            RoundedRectangle(cornerRadius: 9, style: .continuous)
                                .fill(AppearanceColors.variantBoxBg)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 9, style: .continuous)
                                .strokeBorder(AppearanceColors.rule.opacity(0.7), lineWidth: 1)
                        )
                        .padding(.top, 6)
                        .accessibilityIdentifier("appearance-variant-box")
                    }
                }
            }
        }
        .padding(.horizontal, AppearanceMetrics.margin)
    }

    private func presetRow(labelWidth: CGFloat) -> some View {
        // ReaderAppearanceView.swift: reading the revision makes the preset row follow every change.
        _ = model.revision
        let current = ReaderAppearance.currentPreset(for: model.area)?.name
        // The presets share the column of names with every row below and wrap onto a second line, as on the
        // web (appearance_popover.js). Once a setting differs from every preset, Custom shows under the word Preset.
        return HStack(alignment: .top, spacing: AppearanceMetrics.labelGap) {
            VStack(alignment: .leading, spacing: 0) {
                AppearanceLabel(title: NBLocalization.text("Preset"), icon: "preset")
                if current == nil {
                    Text(ReaderAppearance.currentPresetTitle(for: model.area))
                        .font(.system(size: 12, weight: .medium).italic())
                        .foregroundColor(AppearanceColors.secondaryText)
                        .lineLimit(1)
                        .padding(.leading, AppearanceMetrics.iconSize + AppearanceMetrics.iconGap)
                }
            }
            .frame(width: labelWidth, alignment: .leading)
            AppearanceFlow() {
                ForEach(ReaderAppearance.presets(for: model.area)) { preset in
                    AppearanceChip(title: preset.title, isSelected: preset.name == current) {
                        ReaderAppearance.applyPreset(named: preset.name, area: model.area)
                    }
                    .accessibilityIdentifier("appearance-preset-\(preset.name)")
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.horizontal, AppearanceMetrics.margin)
        .padding(.vertical, 2.5)
    }
}

// MARK: - Presentation

/// ReaderAppearanceView.swift tracks whether the user starts dragging the hosted Style ScrollView
/// during the brief post-presentation anchor scroll window, so fallback scrolling never fights manual input.
@MainActor
private final class ReaderAppearanceAnchorScrollTracker: NSObject {
    private(set) var userDidManuallyScroll = false
    private weak var observedPanGesture: UIPanGestureRecognizer?

    func attachIfNeeded(to scrollView: UIScrollView) {
        let pan = scrollView.panGestureRecognizer
        guard observedPanGesture !== pan else { return }
        observedPanGesture?.removeTarget(self, action: #selector(handleUserPan(_:)))
        pan.addTarget(self, action: #selector(handleUserPan(_:)))
        observedPanGesture = pan
    }

    func detach() {
        observedPanGesture?.removeTarget(self, action: #selector(handleUserPan(_:)))
        observedPanGesture = nil
    }

    @objc private func handleUserPan(_ gesture: UIPanGestureRecognizer) {
        switch gesture.state {
        case .began, .changed, .ended:
            userDidManuallyScroll = true
        default:
            break
        }
    }
}

/// Presents the Style screen. On an iPhone it is a half-height sheet, so the list or story being styled
/// stays visible above it; on iPad and Mac it is a popover from the control that opened it.
@objcMembers
class ReaderAppearancePresenter: NSObject {
    @MainActor @objc(presentArea:fromViewController:sourceView:barButtonItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                        barButtonItem: UIBarButtonItem?) {
        _ = present(area: area, from: presenter, sourceView: sourceView, sourceRect: .null,
                    barButtonItem: barButtonItem, sourceItem: nil)
    }

    /// `sourceRect` is the spot in `sourceView` the popover points at; a null rect means the whole view.
    @MainActor @objc(presentArea:fromViewController:sourceView:sourceRect:barButtonItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                        sourceRect: CGRect, barButtonItem: UIBarButtonItem?) {
        _ = present(area: area, from: presenter, sourceView: sourceView, sourceRect: sourceRect,
                    barButtonItem: barButtonItem, sourceItem: nil)
    }

    @MainActor static func presentAndReturn(area: ReaderAppearanceArea, from presenter: UIViewController,
                                            sourceView: UIView?, sourceRect: CGRect,
                                            barButtonItem: UIBarButtonItem?,
                                            scrollToAnchorKey: String? = nil) -> UIViewController? {
        present(area: area, from: presenter, sourceView: sourceView, sourceRect: sourceRect,
                barButtonItem: barButtonItem, sourceItem: nil, scrollToAnchorKey: scrollToAnchorKey)
    }

    /// Points the popover at the control that was clicked, when it is neither a view nor a bar button item:
    /// the Mac's window toolbar items.
    @MainActor @objc(presentArea:fromViewController:sourceItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceItem: AnyObject) {
        _ = present(area: area, from: presenter, sourceView: nil, sourceRect: .null,
                    barButtonItem: nil, sourceItem: sourceItem)
    }

    @MainActor private static func present(area: ReaderAppearanceArea, from presenter: UIViewController,
                                           sourceView: UIView?, sourceRect: CGRect,
                                           barButtonItem: UIBarButtonItem?,
                                           sourceItem: AnyObject?,
                                           scrollToAnchorKey: String? = nil) -> UIViewController? {
        guard #available(iOS 16.0, *) else { return nil }
        let sourceItem = sourceItem as? UIPopoverPresentationControllerSourceItem
        let sourceView = sourceView?.window == nil ? nil : sourceView
        #if targetEnvironment(macCatalyst)
        // ReaderAppearanceView.swift: the Mac's toolbar items are AppKit's, and a popover asked to point at a
        // bar button item there never appears. Callers pass the clicked item or a spot in a view; without
        // either the screen opens as a sheet.
        let barButtonItem: UIBarButtonItem? = nil
        #endif
        // ReaderAppearanceView.swift: switching between Split/List and Magazine/Grid inside the Style sheet can
        // replace FeedDetailViewController (DetailViewController.addResetFeedDetail) or swap StoryPagesObjCViewController
        // (DetailViewController.checkViewControllers). Hosting the sheet/popover on the stable window root keeps
        // it open smoothly while the live reader view switches right behind it.
        let hostPresenter: UIViewController
        if (presenter is FeedDetailObjCViewController || presenter is StoryPagesObjCViewController),
           let root = presenter.viewIfLoaded?.window?.rootViewController,
           root.presentedViewController == nil {
            hostPresenter = root
        } else {
            hostPresenter = presenter
        }
        let resolvedArea = ReaderAppearance.resolvedArea(for: area)
        let model = ReaderAppearanceModel(area: resolvedArea)
        let host = UIHostingController(rootView: AnyView(EmptyView()))
        host.rootView = AnyView(ReaderAppearanceView(model: model, dismiss: { [weak host] in
            host?.dismiss(animated: true)
        }, initialScrollAnchorKey: scrollToAnchorKey))
        #if targetEnvironment(macCatalyst)
        // ReaderAppearanceView.swift: keep Mac Style popovers compact so the feed list, story titles,
        // and open story stay visible underneath while adjusting styles.
        host.preferredContentSize = CGSize(width: 440, height: 320)
        #else
        // ReaderAppearanceView.swift: keep iPad Style popovers shorter so the content being restyled stays visible underneath.
        host.preferredContentSize = CGSize(width: 440, height: 400)
        #endif

        let isPhone = UIDevice.current.userInterfaceIdiom == .phone
        if !isPhone, let sourceItem {
            host.modalPresentationStyle = .popover
            host.popoverPresentationController?.sourceItem = sourceItem
        } else if !isPhone, sourceView != nil || barButtonItem != nil {
            host.modalPresentationStyle = .popover
            if let sourceView, hostPresenter !== presenter, let hostView = hostPresenter.view {
                let rect = sourceRect.isNull ? sourceView.bounds : sourceRect
                host.popoverPresentationController?.sourceView = hostView
                host.popoverPresentationController?.sourceRect = sourceView.convert(rect, to: hostView)
            } else {
                host.popoverPresentationController?.sourceView = sourceView
                if let sourceView {
                    host.popoverPresentationController?.sourceRect = sourceRect.isNull ? sourceView.bounds : sourceRect
                }
                host.popoverPresentationController?.barButtonItem = barButtonItem
            }
        } else {
            host.modalPresentationStyle = isPhone ? .pageSheet : .formSheet
            if let sheet = host.sheetPresentationController {
                configureSheet(sheet)
            }
        }
        if let targetKey = scrollToAnchorKey {
            let tracker = ReaderAppearanceAnchorScrollTracker()
            hostPresenter.present(host, animated: true) { [weak host] in
                guard let host,
                      host.presentingViewController != nil,
                      model.area == resolvedArea else {
                    tracker.detach()
                    return
                }
                // ReaderAppearanceView.swift: on iOS 27.2, UISheetPresentationController can drop or reset
                // ScrollViewReader.scrollTo calls fired during onAppear while the sheet is still presenting.
                // Re-apply via both SwiftUI and the hosted UIScrollView once presentation completes, then do
                // one safety re-check after sheet detent layout settles.
                Self.scrollToAnchorIfNeeded(in: host, model: model, anchorKey: targetKey,
                                            tracker: tracker, requestSwiftUI: true)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak host] in
                    defer { tracker.detach() }
                    guard let host,
                          host.presentingViewController != nil,
                          model.area == resolvedArea else { return }
                    Self.scrollToAnchorIfNeeded(in: host, model: model, anchorKey: targetKey,
                                                tracker: tracker, requestSwiftUI: false)
                }
            }
        } else {
            hostPresenter.present(host, animated: true)
        }
        return host
    }

    @available(iOS 16.0, *)
    @MainActor private static func scrollToAnchorIfNeeded(in host: UIViewController,
                                                          model: ReaderAppearanceModel,
                                                          anchorKey: String,
                                                          tracker: ReaderAppearanceAnchorScrollTracker,
                                                          requestSwiftUI: Bool) {
        guard let rootView = host.viewIfLoaded else { return }
        rootView.layoutIfNeeded()

        guard let scrollView = findVerticalScrollView(in: rootView) else {
            if requestSwiftUI, !tracker.userDidManuallyScroll {
                model.requestScrollToAnchor()
            }
            return
        }

        tracker.attachIfNeeded(to: scrollView)
        guard !tracker.userDidManuallyScroll,
              !scrollView.isTracking,
              !scrollView.isDragging,
              !scrollView.isDecelerating else { return }

        guard scrollView.bounds.height > 0,
              scrollView.contentSize.height > 0,
              let targetY = model.anchorOrigins[anchorKey] else {
            if requestSwiftUI {
                model.requestScrollToAnchor()
            }
            return
        }

        let minOffsetY = -scrollView.adjustedContentInset.top
        let maxOffsetY = max(
            minOffsetY,
            scrollView.contentSize.height - scrollView.bounds.height + scrollView.adjustedContentInset.bottom
        )
        let clampedY = min(
            maxOffsetY,
            max(minOffsetY, targetY - scrollView.adjustedContentInset.top - 4)
        )
        guard abs(scrollView.contentOffset.y - clampedY) > 12 else { return }

        if requestSwiftUI {
            model.requestScrollToAnchor()
        }
        scrollView.setContentOffset(CGPoint(x: scrollView.contentOffset.x, y: clampedY), animated: true)
    }

    @MainActor private static func findVerticalScrollView(in rootView: UIView) -> UIScrollView? {
        var firstScrollView: UIScrollView?
        var queue: [UIView] = [rootView]
        var index = 0
        while index < queue.count {
            let current = queue[index]
            index += 1
            if let scrollView = current as? UIScrollView {
                if firstScrollView == nil {
                    firstScrollView = scrollView
                }
                if scrollView.contentSize.height > scrollView.bounds.height + 1 {
                    return scrollView
                }
            }
            queue.append(contentsOf: current.subviews)
        }
        return firstScrollView
    }

    static let peekDetentIdentifier = UISheetPresentationController.Detent.Identifier("readerAppearancePeek")

    static func peekHeight(forMaximumDetentValue maximumDetentValue: CGFloat) -> CGFloat {
        max(150, (maximumDetentValue * 0.25).rounded())
    }

    static func configureSheet(_ sheet: UISheetPresentationController) {
        // ReaderAppearanceView.swift adds a 25% peek detent so readers can slide the Style sheet down to preview more story titles.
        let peekDetent = UISheetPresentationController.Detent.custom(identifier: peekDetentIdentifier) { context in
            peekHeight(forMaximumDetentValue: context.maximumDetentValue)
        }
        sheet.detents = [peekDetent, .medium(), .large()]
        sheet.selectedDetentIdentifier = .medium
        sheet.prefersGrabberVisible = true
        sheet.largestUndimmedDetentIdentifier = .medium
        sheet.prefersScrollingExpandsWhenScrolledToEdge = false
    }
}

// MARK: - Applying changes

/// Redraws the reader when a style choice changes. Started once from NewsBlurAppDelegate.m.
@objcMembers
class ReaderAppearanceRefresher: NSObject {
    static let shared = ReaderAppearanceRefresher()
    private var observer: NSObjectProtocol?

    func start() {
        guard observer == nil else { return }
        // ReaderAppearanceView.swift: widgets installed before this version get the choices at first launch.
        ReaderAppearance.shareWithWidget()
        observer = NotificationCenter.default.addObserver(forName: ReaderAppearance.didChangeNotification,
                                                          object: nil, queue: .main) { notification in
            ReaderAppearanceRefresher.refresh(changedKey: notification.object as? String)
        }
    }

    /// A preset (nil key) can touch every screen. A single choice redraws only the screen it belongs to.
    static func refresh(changedKey: String?) {
        guard let appDelegate = NewsBlurAppDelegate.shared else { return }
        let key = changedKey ?? ""
        let all = changedKey == nil
        let isScopeChange = key == ReaderAppearance.scopeChangeKey
        let isStoryFont = key == ReaderAppearance.storyFontKey
        let isStoryFontSize = key == ReaderAppearance.storyFontSizeKey
        let isStoryLineSpacing = key == ReaderAppearance.storyLineSpacingKey
        let isStory = key.hasPrefix("sd_") || isStoryFont || isStoryFontSize || isStoryLineSpacing
        let isFeeds = key.hasPrefix("fl_") || key == ReaderAppearance.feedFontSizeKey || key == ReaderAppearance.feedSpacingKey

        if all || isFeeds {
            // FeedsObjCViewController.m resizeFontSize clears the cached fonts and row heights, then reloads.
            appDelegate.resizeFontSize()
        }
        if all || isScopeChange || !isStory {
            appDelegate.feedDetailViewController?.reloadWithSizing()
        }
        if isStoryFont {
            appDelegate.storyPagesViewController?.setFontStyle(ReaderAppearance.value(ReaderAppearance.storyFontKey))
        } else if isStoryFontSize {
            appDelegate.storyPagesViewController?.changeFontSize(ReaderAppearance.value(ReaderAppearance.storyFontSizeKey))
        } else if isStoryLineSpacing {
            appDelegate.storyPagesViewController?.changeLineSpacing(ReaderAppearance.value(ReaderAppearance.storyLineSpacingKey))
        } else if all || isScopeChange || isStory {
            appDelegate.storyPagesViewController?.applyReaderAppearance()
        }
    }
}
