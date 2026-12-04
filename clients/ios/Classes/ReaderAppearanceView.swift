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

@available(iOS 15.0, *)
private enum AppearanceColors {
    static var background: Color { themed(0xF0F2ED, 0xF3E2CB, 0x2C2C2E, 0x1C1C1E) }
    static var chip: Color { themed(0xFFFFFF, 0xFAF5ED, 0x3A3A3C, 0x2C2C2E) }
    static var chipBorder: Color { themed(0xD9DBD4, 0xD4C8B8, 0x545458, 0x48484A) }
    static var selected: Color { themed(0x3F6FBF, 0x3F6FBF, 0x4A7FD0, 0x4A7FD0) }
    static var text: Color { themed(0x1C1C1E, 0x3C3226, 0xF2F2F7, 0xF2F2F7) }
    static var secondaryText: Color { themed(0x6E6E73, 0x8B7B6B, 0xAEAEB2, 0x98989D) }
    static var rule: Color { themed(0xDCDED6, 0xD4C8B8, 0x48484A, 0x38383A) }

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

// MARK: - Model

/// Republishes whenever a style choice changes, so chips redraw with the new selection.
@available(iOS 15.0, *)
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

// MARK: - Views

@available(iOS 15.0, *)
private struct AppearanceChip: View {
    let title: String
    let isSelected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 14, weight: isSelected ? .semibold : .regular))
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .foregroundColor(isSelected ? .white : AppearanceColors.text)
                .background(RoundedRectangle(cornerRadius: 8, style: .continuous)
                    .fill(isSelected ? AppearanceColors.selected : AppearanceColors.chip))
                .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous)
                    .stroke(isSelected ? Color.clear : AppearanceColors.chipBorder, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// A row of chips that scrolls sideways when the choices are wider than the screen.
@available(iOS 15.0, *)
private struct AppearanceChipRow<Content: View>: View {
    @ViewBuilder let content: () -> Content

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6, content: content)
                .padding(.horizontal, 16)
                .padding(.vertical, 1)
        }
    }
}

@available(iOS 15.0, *)
private struct AppearanceSettingRow: View {
    let setting: ReaderAppearanceSetting
    let revision: Int

    var body: some View {
        if setting.isToggle {
            Toggle(isOn: Binding(get: { ReaderAppearance.isOn(setting.key) },
                                 set: { ReaderAppearance.set($0 ? "on" : "off", for: setting.key) })) {
                Text(setting.title)
                    .font(.system(size: 15, weight: .medium))
                    .foregroundColor(AppearanceColors.text)
            }
            .tint(AppearanceColors.selected)
            .padding(.horizontal, 16)
            .accessibilityIdentifier("appearance-\(setting.key)")
        } else {
            VStack(alignment: .leading, spacing: 7) {
                Text(setting.title)
                    .font(.system(size: 15, weight: .medium))
                    .foregroundColor(AppearanceColors.text)
                    .padding(.horizontal, 16)
                if setting.isAccountToggles {
                    // ReaderAppearanceView.swift: every chip is its own on and off switch, kept with the account.
                    AppearanceChipRow {
                        ForEach(setting.options) { option in
                            let isOn = ListenPreferences.isActionOn(option.value)
                            AppearanceChip(title: option.title, isSelected: isOn) {
                                ListenPreferences.setAction(option.value, on: !isOn)
                            }
                            .accessibilityIdentifier("appearance-\(setting.key)-\(option.value)")
                        }
                    }
                } else {
                    AppearanceChipRow {
                        ForEach(setting.options) { option in
                            AppearanceChip(title: option.title, isSelected: ReaderAppearance.value(setting.key) == option.value) {
                                ReaderAppearance.set(option.value, for: setting.key)
                            }
                            .accessibilityIdentifier("appearance-\(setting.key)-\(option.value)")
                        }
                    }
                }
            }
        }
    }
}

@available(iOS 15.0, *)
struct ReaderAppearanceView: View {
    @ObservedObject var model: ReaderAppearanceModel
    let dismiss: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    presets
                    ForEach(ReaderAppearance.groups(for: model.area)) { group in
                        Rectangle().fill(AppearanceColors.rule).frame(height: 1).padding(.horizontal, 16)
                        Text(group.title.uppercased())
                            .font(.system(size: 12, weight: .semibold))
                            .kerning(1.1)
                            .foregroundColor(AppearanceColors.secondaryText)
                            .padding(.horizontal, 16)
                        ForEach(group.settings) { setting in
                            AppearanceSettingRow(setting: setting, revision: model.revision)
                        }
                    }
                }
                .padding(.vertical, 16)
            }
        }
        .background(AppearanceColors.background.ignoresSafeArea())
    }

    private var header: some View {
        HStack(spacing: 10) {
            Picker("", selection: $model.area) {
                ForEach(ReaderAppearanceArea.allCases, id: \.self) { area in
                    Text(area.title).tag(area)
                }
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("appearance-areas")
            Button(action: dismiss) {
                Text(NBLocalization.text("Done"))
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundColor(AppearanceColors.selected)
            }
            .accessibilityIdentifier("appearance-done")
        }
        .padding(.horizontal, 16)
        .padding(.top, 14)
        .padding(.bottom, 10)
    }

    private var presets: some View {
        // ReaderAppearanceView.swift: reading the revision makes the preset row follow every change. The row
        // keeps its identity, so a row scrolled sideways stays where it was when a preset is tapped.
        _ = model.revision
        let current = ReaderAppearance.currentPreset(for: model.area)?.name
        return VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 8) {
                Text(NBLocalization.text("Preset"))
                    .font(.system(size: 15, weight: .medium))
                    .foregroundColor(AppearanceColors.text)
                if current == nil {
                    Text(NBLocalization.text("Custom"))
                        .font(.system(size: 13).italic())
                        .foregroundColor(AppearanceColors.secondaryText)
                }
            }
            .padding(.horizontal, 16)
            AppearanceChipRow {
                ForEach(ReaderAppearance.presets(for: model.area)) { preset in
                    AppearanceChip(title: preset.title, isSelected: preset.name == current) {
                        ReaderAppearance.applyPreset(named: preset.name, area: model.area)
                    }
                    .accessibilityIdentifier("appearance-preset-\(preset.name)")
                }
            }
        }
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
        host.preferredContentSize = CGSize(width: 420, height: 640)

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
