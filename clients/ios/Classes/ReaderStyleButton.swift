//
//  ReaderStyleButton.swift
//  NewsBlur
//
//  Created by Samuel Clay on 2026-12-05.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit

/// The Style button that the feed list, the story list and the open story each keep in a toolbar of their own.
/// It opens the Style screen (ReaderAppearanceView.swift) on that screen's area. All three are built here so
/// they share one glyph, one name and one spoken value: the preset in use.
@objcMembers
class ReaderStyleButton: NSObject {
    /// The glyph of the Style rows in the settings menus, so the button and the rows read as the same thing.
    static let symbolName = "slider.horizontal.3"

    /// The glyph as a template image. `pointSize` is the neighboring bar icons' size, or 0 for the bar's own.
    @objc(imageWithPointSize:)
    static func image(pointSize: CGFloat) -> UIImage? {
        guard pointSize > 0 else {
            return UIImage(systemName: symbolName)?.withRenderingMode(.alwaysTemplate)
        }
        let configuration = UIImage.SymbolConfiguration(pointSize: pointSize, weight: .semibold)
        return UIImage(systemName: symbolName, withConfiguration: configuration)?.withRenderingMode(.alwaysTemplate)
    }

    /// A bar item the bar draws itself, for bars whose other items are plain images.
    @MainActor @objc(barButtonItemForArea:target:action:)
    static func barButtonItem(area: ReaderAppearanceArea, target: AnyObject?, action: Selector) -> UIBarButtonItem {
        let item = UIBarButtonItem(image: image(pointSize: 0), style: .plain, target: target, action: action)
        item.title = NBLocalization.text("Style")
        describe(item, area: area)
        return item
    }

    /// A bar item around a button `side` points square, for bars whose other items are buttons of that size
    /// (`UIBarButtonItem+Image.m`). The Style popover points at the button, the item's custom view.
    @MainActor @objc(buttonBarButtonItemForArea:side:target:action:)
    static func buttonBarButtonItem(area: ReaderAppearanceArea, side: CGFloat, target: AnyObject?,
                                    action: Selector) -> UIBarButtonItem {
        let button = UIButton(type: .custom)
        button.setImage(image(pointSize: round(side * 2 / 3)), for: .normal)
        button.addTarget(target, action: action, for: .touchUpInside)
        button.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            button.widthAnchor.constraint(equalToConstant: side),
            button.heightAnchor.constraint(equalToConstant: side)
        ])
        let dot = UIView()
        dot.tag = modifiedDotTag
        dot.isUserInteractionEnabled = false
        dot.backgroundColor = UIColor(red: 0.96, green: 0.62, blue: 0.04, alpha: 1)
        dot.layer.cornerRadius = 3
        dot.translatesAutoresizingMaskIntoConstraints = false
        button.addSubview(dot)
        NSLayoutConstraint.activate([
            dot.widthAnchor.constraint(equalToConstant: 6),
            dot.heightAnchor.constraint(equalToConstant: 6),
            dot.topAnchor.constraint(equalTo: button.topAnchor, constant: 2),
            dot.trailingAnchor.constraint(equalTo: button.trailingAnchor, constant: -2),
        ])
        button.isPointerInteractionEnabled = true
        describe(button, area: area)
        let item = UIBarButtonItem(customView: button)
        describe(item, area: area)
        return item
    }

    /// Opens the Style screen from a Style button. A menu or popover that is in the way closes first, and a
    /// second tap closes the screen the first one opened: on iPhone its half-height sheet leaves the bars in reach.
    /// iPhone gets a sheet whatever the anchor; iPad and the Mac point a popover at the bar item when the bar
    /// draws it, otherwise at `sourceRect` in `sourceView` (a null rect means the whole view).
    @MainActor @objc(openArea:fromViewController:sourceView:sourceRect:barButtonItem:)
    static func open(area: ReaderAppearanceArea, from presenter: UIViewController, sourceView: UIView?,
                     sourceRect: CGRect, barButtonItem: UIBarButtonItem?) {
        let targetArea = ReaderAppearance.resolvedArea(for: area)
        let show = {
            openScreen = ReaderAppearancePresenter.presentAndReturn(area: targetArea, from: presenter, sourceView: sourceView,
                                                                    sourceRect: sourceRect, barButtonItem: barButtonItem)
        }
        let existingOpen = openScreen?.presentingViewController != nil ? openScreen : nil
        guard let presented = existingOpen ?? presenter.presentedViewController else {
            show()
            return
        }
        let isStyleScreen = presented === openScreen
        presented.dismiss(animated: true) {
            if !isStyleScreen { show() }
        }
    }

    /// The Style screen the last button tap opened, while it is up.
    private static weak var openScreen: UIViewController?

    /// Names a Style control for VoiceOver and UI tests, and keeps its value on the preset in use.
    @MainActor @objc(describe:area:)
    static func describe(_ control: NSObject, area: ReaderAppearanceArea) {
        let resolved = ReaderAppearance.resolvedArea(for: area)
        control.accessibilityLabel = NBLocalization.text("Style")
        applyControlState(control, area: resolved)
        (control as? UIAccessibilityIdentification)?.accessibilityIdentifier = identifier(for: area)
        described.setObject(NSNumber(value: area.rawValue), forKey: control)
        if observer == nil {
            observer = NotificationCenter.default.addObserver(forName: ReaderAppearance.didChangeNotification,
                                                              object: nil, queue: .main) { _ in
                MainActor.assumeIsolated { refreshValues() }
            }
        }
        if layoutObserver == nil {
            layoutObserver = NotificationCenter.default.addObserver(forName: DetailViewController.layoutDidChangeNotification,
                                                                    object: nil, queue: .main) { _ in
                MainActor.assumeIsolated { refreshValues() }
            }
        }
    }

    /// UI tests find the three buttons by these, whatever the interface language.
    private static func identifier(for area: ReaderAppearanceArea) -> String {
        switch area {
        case .feeds: return "feed-list-style"
        case .titles, .magazine, .grid: return "story-list-style"
        case .detail: return "story-reader-style"
        }
    }

    /// The live Style controls and the area each one opens. Controls are held weakly.
    private static let described = NSMapTable<NSObject, NSNumber>.weakToStrongObjects()
    private static var observer: NSObjectProtocol?
    private static var layoutObserver: NSObjectProtocol?

    private static let modifiedDotTag = 9412

    @MainActor private static func applyControlState(_ control: NSObject, area: ReaderAppearanceArea) {
        let title = ReaderAppearance.currentPresetTitle(for: area)
        let modified = ReaderAppearance.isModified(for: area)
        control.accessibilityValue = modified ? "\(title) (\(NBLocalization.text("Modified")))" : title
        if let view = control as? UIView, let dot = view.viewWithTag(modifiedDotTag) {
            dot.isHidden = !modified
        } else if let item = control as? UIBarButtonItem, let dot = item.customView?.viewWithTag(modifiedDotTag) {
            dot.isHidden = !modified
        }
    }

    @MainActor @objc static func refreshValues() {
        for control in described.keyEnumerator().allObjects.compactMap({ $0 as? NSObject }) {
            guard let raw = described.object(forKey: control)?.intValue,
                  let area = ReaderAppearanceArea(rawValue: raw) else { continue }
            let resolved = ReaderAppearance.resolvedArea(for: area)
            applyControlState(control, area: resolved)
        }
    }
}
