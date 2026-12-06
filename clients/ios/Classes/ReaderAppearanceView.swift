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
    static var background: Color { themed(0xFFFFFF, 0xFAF5ED, 0x333333, 0x1C1C1E) }
    static var chip: Color { themed(0xF0F1EE, 0xEFE5D6, 0x444446, 0x2E2E30) }
    static var selected: Color { themed(0x3B6FB8, 0x3B6FB8, 0x4A7FD0, 0x4A7FD0) }
    static var text: Color { themed(0x33322E, 0x3C3226, 0xF2F2F7, 0xECEAE3) }
    static var secondaryText: Color { themed(0x8A8880, 0x8B7B6B, 0xAEAEB2, 0x98989D) }
    static var rule: Color { themed(0xE6E7E2, 0xE2D6C4, 0x4A4A4C, 0x343436) }
    static var tabTrack: Color { themed(0xECEDE9, 0xEBDFCD, 0x444446, 0x2E2E30) }
    static var tabActive: Color { themed(0xFFFFFF, 0xFDFAF4, 0x636366, 0x505054) }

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

/// Republishes whenever a style choice changes, so chips redraw with the new selection.
@available(iOS 16.0, *)
final class ReaderAppearanceModel: ObservableObject {
    @Published var area: ReaderAppearanceArea
    @Published private(set) var revision = 0
    private var observer: NSObjectProtocol?
    private var accountObserver: NSObjectProtocol?

    init(area: ReaderAppearanceArea) {
        self.area = area
        observer = NotificationCenter.default.addObserver(forName: ReaderAppearance.didChangeNotification,
                                                          object: nil, queue: .main) { [weak self] _ in
            self?.revision += 1
        }
        // ReaderAppearanceView.swift: the story's Buttons and Sharing chips are account preferences
        // (Listen/ListenPreferences.swift), which also change when another device's choices arrive.
        accountObserver = NotificationCenter.default.addObserver(forName: ListenPreferences.didChange,
                                                                 object: nil, queue: .main) { [weak self] _ in
            self?.revision += 1
        }
    }

    deinit {
        if let observer {
            NotificationCenter.default.removeObserver(observer)
        }
        if let accountObserver {
            NotificationCenter.default.removeObserver(accountObserver)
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
    let action: () -> Void

    var body: some View {
        Button(action: action) {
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
                        .opacity(isSelected ? 1 : 0.8)
                }
                if showsTitle {
                    Text(title)
                        .font(.system(size: AppearanceMetrics.sizeChipFontSizes[title] ?? 13,
                                      weight: AppearanceMetrics.sizeChipFontSizes[title] == nil ? .medium : .semibold))
                        .lineLimit(1)
                        .fixedSize()
                }
            }
            .padding(.horizontal, 8)
            .frame(height: AppearanceMetrics.pillHeight)
            .foregroundColor(isSelected ? .white : (dimsWhenOff ? AppearanceColors.secondaryText : AppearanceColors.text))
            .background(RoundedRectangle(cornerRadius: 7, style: .continuous)
                .fill(isSelected ? AppearanceColors.selected : AppearanceColors.chip))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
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
        switch row {
        case .choices(let setting):
            line(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key)) {
                ForEach(setting.options) { option in
                    chip(setting: setting, option: option)
                        .accessibilityIdentifier("appearance-\(setting.key)-\(option.value)")
                }
            }
        case .show(let settings):
            line(title: NBLocalization.text("Show"), icon: "show") {
                ForEach(settings) { setting in
                    let isOn = ReaderAppearance.isOn(setting.key)
                    AppearanceChip(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key),
                                   isSelected: isOn, dimsWhenOff: true) {
                        ReaderAppearance.set(isOn ? "off" : "on", for: setting.key)
                    }
                    .accessibilityIdentifier("appearance-\(setting.key)")
                }
            }
        case .toggle(let setting):
            HStack(spacing: AppearanceMetrics.labelGap) {
                AppearanceLabel(title: setting.title, icon: ReaderAppearanceIcon.name(forSetting: setting.key))
                Spacer(minLength: 0)
                Toggle("", isOn: Binding(get: { ReaderAppearance.isOn(setting.key) },
                                         set: { ReaderAppearance.set($0 ? "on" : "off", for: setting.key) }))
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

    @ViewBuilder
    private func chip(setting: ReaderAppearanceSetting, option: ReaderAppearanceOption) -> some View {
        let icon = ReaderAppearanceIcon.name(forSetting: setting.key, option: option.value)
        let showsTitle = !ReaderAppearanceIcon.hidesTitle(forSetting: setting.key, option: option.value)
        if setting.isAccountToggles {
            // ReaderAppearanceView.swift: every chip is its own on and off switch, kept with the account.
            let isOn = ListenPreferences.isActionOn(option.value)
            AppearanceChip(title: option.title, icon: icon, image: ReaderAppearanceIcon.image(forOption: option.value),
                           showsTitle: showsTitle, isSelected: isOn, dimsWhenOff: true) {
                ListenPreferences.setAction(option.value, on: !isOn)
            }
        } else {
            AppearanceChip(title: option.title, icon: icon, showsTitle: showsTitle,
                           isSelected: ReaderAppearance.value(setting.key) == option.value) {
                ReaderAppearance.set(option.value, for: setting.key)
            }
        }
    }
}

@available(iOS 16.0, *)
struct ReaderAppearanceView: View {
    @ObservedObject var model: ReaderAppearanceModel
    let dismiss: () -> Void

    var body: some View {
        GeometryReader { geometry in
            content(screenWidth: geometry.size.width)
        }
    }

    private func content(screenWidth: CGFloat) -> some View {
        let grouped = ReaderAppearance.groups(for: model.area).map { (group: $0, rows: AppearanceRow.rows(for: $0)) }
        let titles = grouped.flatMap { $0.rows.compactMap(\.columnTitle) } + [NBLocalization.text("Preset")]
            + ReaderAppearance.presetFamilies(for: model.area).map(\.title)
        let labelWidth = AppearanceMetrics.labelColumnWidth(for: titles, screenWidth: screenWidth)
        let groups = grouped.map { entry in (group: entry.group, rows: entry.rows.map { ($0, labelWidth) }) }
        return VStack(spacing: 0) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    presets(labelWidth: labelWidth)
                    ForEach(groups, id: \.group.id) { entry in
                        Rectangle().fill(AppearanceColors.rule).frame(height: 1)
                            .padding(.top, 9)
                            .padding(.bottom, 9)
                        Text(entry.group.title.uppercased())
                            .font(.system(size: 10.5, weight: .bold))
                            .kerning(0.9)
                            .foregroundColor(AppearanceColors.secondaryText)
                            .padding(.bottom, 3)
                        ForEach(entry.rows, id: \.0.id) { row, labelWidth in
                            AppearanceRowView(row: row, labelWidth: labelWidth, revision: model.revision)
                                .padding(.vertical, 2.5)
                        }
                    }
                    .padding(.horizontal, AppearanceMetrics.margin)
                }
                .padding(.top, 2)
                .padding(.bottom, 16)
            }
        }
        .background(AppearanceColors.background.ignoresSafeArea())
    }

    // ReaderAppearanceView.swift: the tab's own name sits left of the tabs where there is room for it (an
    // iPad's popover); on an iPhone the tabs take the whole line and the raised tab says where you are.
    // Room is kept for the longest of the three names, so the tabs stay put when the tab changes.
    private var header: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                ZStack(alignment: .leading) {
                    ForEach(ReaderAppearanceArea.allCases, id: \.self) { area in
                        Text(area.title)
                            .opacity(area == model.area ? 1 : 0)
                            .accessibilityHidden(area != model.area)
                    }
                }
                .font(.system(size: 16, weight: .bold))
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
        .padding(.top, 14)
        .padding(.bottom, 8)
    }

    private var done: some View {
        Button(action: dismiss) {
            Text(NBLocalization.text("Done"))
                .font(.system(size: 15, weight: .semibold))
                .foregroundColor(AppearanceColors.selected)
                .fixedSize()
        }
        .accessibilityIdentifier("appearance-done")
    }

    /// The three screens as tabs on one track, the open one raised, as media/css/reader/appearance_popover.css
    /// draws them.
    private func tabs(filling: Bool) -> some View {
        HStack(spacing: 2) {
            ForEach(ReaderAppearanceArea.allCases, id: \.self) { area in
                let isSelected = area == model.area
                Button {
                    model.area = area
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
    private func presets(labelWidth: CGFloat) -> some View {
        let families = ReaderAppearance.presetFamilies(for: model.area)
        if families.isEmpty {
            presetRow(labelWidth: labelWidth)
        } else {
            presetFamilies(families, labelWidth: labelWidth)
        }
    }

    /// The presets of all three areas in families, as the web menus list them (appearance_popover.js
    /// `preset_groups`): a Presets heading with Custom beside it, then one row for each family under its own name.
    private func presetFamilies(_ families: [(title: String, presets: [ReaderAppearancePreset])],
                                labelWidth: CGFloat) -> some View {
        // ReaderAppearanceView.swift: reading the revision makes the preset rows follow every change.
        _ = model.revision
        let current = ReaderAppearance.currentPreset(for: model.area)?.name
        return VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(NBLocalization.text("Presets").uppercased())
                    .font(.system(size: 10.5, weight: .bold))
                    .kerning(0.9)
                    .foregroundColor(AppearanceColors.secondaryText)
                if current == nil {
                    Text(ReaderAppearance.currentPresetTitle(for: model.area))
                        .font(.system(size: 12, weight: .medium).italic())
                        .foregroundColor(AppearanceColors.secondaryText)
                        .lineLimit(1)
                }
            }
            .padding(.top, 6)
            .padding(.bottom, 3)
            ForEach(families, id: \.title) { family in
                HStack(alignment: .top, spacing: AppearanceMetrics.labelGap) {
                    AppearanceLabel(title: family.title, icon: "preset")
                        .frame(width: labelWidth, alignment: .leading)
                    AppearanceFlow() {
                        ForEach(family.presets) { preset in
                            AppearanceChip(title: preset.title, isSelected: preset.name == current) {
                                ReaderAppearance.applyPreset(named: preset.name, area: model.area)
                            }
                            .accessibilityIdentifier("appearance-preset-\(preset.name)")
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 2.5)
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

/// Presents the Style screen. On an iPhone it is a half-height sheet, so the list or story being styled
/// stays visible above it; on iPad and Mac it is a popover from the control that opened it.
@objcMembers
class ReaderAppearancePresenter: NSObject {
    @objc(presentArea:fromViewController:sourceView:barButtonItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                        barButtonItem: UIBarButtonItem?) {
        present(area: area, from: presenter, sourceView: sourceView, sourceRect: .null, barButtonItem: barButtonItem)
    }

    /// `sourceRect` is the spot in `sourceView` the popover points at; a null rect means the whole view.
    @objc(presentArea:fromViewController:sourceView:sourceRect:barButtonItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                        sourceRect: CGRect, barButtonItem: UIBarButtonItem?) {
        present(area: area, from: presenter, sourceView: sourceView, sourceRect: sourceRect,
                barButtonItem: barButtonItem, sourceItem: nil)
    }

    /// Points the popover at the control that was clicked, when it is neither a view nor a bar button item:
    /// the Mac's window toolbar items.
    @objc(presentArea:fromViewController:sourceItem:)
    static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceItem: AnyObject) {
        present(area: area, from: presenter, sourceView: nil, sourceRect: .null, barButtonItem: nil, sourceItem: sourceItem)
    }

    private static func present(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                                sourceRect: CGRect, barButtonItem: UIBarButtonItem?, sourceItem: AnyObject?) {
        guard #available(iOS 16.0, *) else { return }
        let sourceItem = sourceItem as? UIPopoverPresentationControllerSourceItem
        let sourceView = sourceView?.window == nil ? nil : sourceView
        #if targetEnvironment(macCatalyst)
        // ReaderAppearanceView.swift: the Mac's toolbar items are AppKit's, and a popover asked to point at a
        // bar button item there never appears. Callers pass the clicked item or a spot in a view; without
        // either the screen opens as a sheet.
        let barButtonItem: UIBarButtonItem? = nil
        #endif
        let model = ReaderAppearanceModel(area: area)
        let host = UIHostingController(rootView: AnyView(EmptyView()))
        host.rootView = AnyView(ReaderAppearanceView(model: model) { [weak host] in
            host?.dismiss(animated: true)
        })
        host.preferredContentSize = CGSize(width: 440, height: 640)

        let isPhone = UIDevice.current.userInterfaceIdiom == .phone
        if !isPhone, let sourceItem {
            host.modalPresentationStyle = .popover
            host.popoverPresentationController?.sourceItem = sourceItem
        } else if !isPhone, sourceView != nil || barButtonItem != nil {
            host.modalPresentationStyle = .popover
            host.popoverPresentationController?.sourceView = sourceView
            if let sourceView {
                host.popoverPresentationController?.sourceRect = sourceRect.isNull ? sourceView.bounds : sourceRect
            }
            host.popoverPresentationController?.barButtonItem = barButtonItem
        } else {
            host.modalPresentationStyle = isPhone ? .pageSheet : .formSheet
            if let sheet = host.sheetPresentationController {
                sheet.detents = [.medium(), .large()]
                sheet.prefersGrabberVisible = true
                sheet.largestUndimmedDetentIdentifier = .medium
                sheet.prefersScrollingExpandsWhenScrolledToEdge = false
            }
        }
        presenter.present(host, animated: true)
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
        let isStory = key.hasPrefix("sd_")
        let isFeeds = key.hasPrefix("fl_") || key == ReaderAppearance.feedFontSizeKey || key == ReaderAppearance.feedSpacingKey

        if all || isFeeds {
            // FeedsObjCViewController.m resizeFontSize clears the cached fonts and row heights, then reloads.
            appDelegate.resizeFontSize()
        }
        if all || !isStory {
            appDelegate.feedDetailViewController?.reloadWithSizing()
        }
        if all || isStory {
            appDelegate.storyPagesViewController?.applyReaderAppearance()
        }
    }
}
