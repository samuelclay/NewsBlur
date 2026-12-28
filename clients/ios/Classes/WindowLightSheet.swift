//
//  WindowLightSheet.swift
//  NewsBlur
//
//  Shared Window Light sheet tokens, header, circular close button, card surface, and
//  UISheetPresentationController helpers used across iOS SwiftUI and Objective-C dialogs.
//

import SwiftUI
import UIKit

// MARK: - Semantic Tints

@available(iOS 15.0, *)
struct WindowLightTint {
    let foreground: Color
    let background: Color
    let uiForeground: UIColor
    let uiBackground: UIColor

    init(lightHex: Int, lightAlpha: CGFloat, darkHex: Int, darkAlpha: CGFloat, isDark: Bool) {
        let hex = isDark ? darkHex : lightHex
        let alpha = isDark ? darkAlpha : lightAlpha
        let base = WindowLightSheetPalette.uiColor(hex: hex)
        self.uiForeground = base
        self.uiBackground = base.withAlphaComponent(alpha)
        self.foreground = Color(uiColor: base)
        self.background = Color(uiColor: base.withAlphaComponent(alpha))
    }
}

// MARK: - Palette

@available(iOS 15.0, *)
enum WindowLightSheetPalette {
    static var effectiveTheme: String {
        ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
    }

    static var isDark: Bool {
        let theme = effectiveTheme
        return theme == ThemeStyleMedium || theme == "medium" || theme == ThemeStyleDark || theme == "dark"
    }

    static var isBlack: Bool {
        let theme = effectiveTheme
        return theme == ThemeStyleDark || theme == "dark"
    }

    static var isSepia: Bool {
        let theme = effectiveTheme
        return theme == ThemeStyleSepia || theme == "sepia"
    }

    // Core continuous sheet & raised card surfaces (Light / Sepia / Dark / Black)
    static var uiBackground: UIColor { themedUI(0xF3F4F0, 0xF1E3CE, 0x2C2D30, 0x141416) }
    static var uiSurface: UIColor { themedUI(0xFFFFFF, 0xFBF6EE, 0x3B3C40, 0x222226) }
    static var uiRecessed: UIColor { themedUI(0xECEEE9, 0xE7D6BE, 0x242528, 0x0D0D0F) }
    static var uiBorder: UIColor {
        themedUI(
            rgba(32, 34, 28, 0.09),
            rgba(82, 62, 42, 0.12),
            rgba(255, 255, 255, 0.10),
            rgba(255, 255, 255, 0.11)
        )
    }
    static var uiBorderStrong: UIColor {
        themedUI(
            rgba(32, 34, 28, 0.15),
            rgba(82, 62, 42, 0.19),
            rgba(255, 255, 255, 0.17),
            rgba(255, 255, 255, 0.18)
        )
    }
    static var uiSeparator: UIColor {
        themedUI(
            rgba(32, 34, 28, 0.08),
            rgba(82, 62, 42, 0.11),
            rgba(255, 255, 255, 0.08),
            rgba(255, 255, 255, 0.10)
        )
    }

    // Text hierarchy
    static var uiTextPrimary: UIColor { themedUI(0x2A2C29, 0x3F3124, 0xECEEF0, 0xF2F2F5) }
    static var uiTextSecondary: UIColor { themedUI(0x6F726A, 0x7B6957, 0xA5A8B0, 0x9B9DA6) }
    static var uiTextTertiary: UIColor { themedUI(0x969991, 0x9E8C79, 0x7F838C, 0x6E7078) }

    // Controls & accents (NewsBlur green primary CTA)
    static var uiCloseFill: UIColor {
        themedUI(
            rgba(42, 44, 41, 0.08),
            rgba(63, 49, 36, 0.09),
            rgba(255, 255, 255, 0.11),
            rgba(255, 255, 255, 0.12)
        )
    }
    static var uiPrimaryAction: UIColor { themedUI(0x588B43, 0x54833F, 0x6AA84F, 0x6AA84F) }
    static var uiSelectionAccent: UIColor { themedUI(0x3B6FB8, 0x3F629A, 0x4F86D4, 0x4F86D4) }
    static var uiDisabledActionBackground: UIColor {
        themedUI(
            rgba(42, 44, 41, 0.09),
            rgba(63, 49, 36, 0.10),
            rgba(255, 255, 255, 0.10),
            rgba(255, 255, 255, 0.10)
        )
    }
    static var uiDisabledActionForeground: UIColor {
        themedUI(
            rgba(42, 44, 41, 0.36),
            rgba(63, 49, 36, 0.36),
            rgba(255, 255, 255, 0.36),
            rgba(255, 255, 255, 0.34)
        )
    }
    static var uiErrorForeground: UIColor { themedUI(0xB91C1C, 0xA61B1B, 0xFCA5A5, 0xFCA5A5) }
    static var uiErrorBackground: UIColor {
        themedUI(
            rgba(204, 38, 38, 0.09),
            rgba(185, 28, 28, 0.10),
            rgba(248, 113, 113, 0.15),
            rgba(248, 113, 113, 0.16)
        )
    }
    static var uiFresh: UIColor { themedUI(0x3B8C40, 0x407C38, 0x6FD374, 0x6FD374) }
    static var uiStale: UIColor { themedUI(0xC96F16, 0xB45D0E, 0xF5A64B, 0xF5A64B) }
    static var uiShadow: UIColor {
        themedUI(
            rgba(20, 24, 18, 0.055),
            rgba(63, 49, 36, 0.065),
            rgba(0, 0, 0, 0.28),
            rgba(0, 0, 0, 0.45)
        )
    }

    // SwiftUI bridges
    static var background: Color { Color(uiColor: uiBackground) }
    static var surface: Color { Color(uiColor: uiSurface) }
    static var recessed: Color { Color(uiColor: uiRecessed) }
    static var border: Color { Color(uiColor: uiBorder) }
    static var borderStrong: Color { Color(uiColor: uiBorderStrong) }
    static var separator: Color { Color(uiColor: uiSeparator) }
    static var textPrimary: Color { Color(uiColor: uiTextPrimary) }
    static var textSecondary: Color { Color(uiColor: uiTextSecondary) }
    static var textTertiary: Color { Color(uiColor: uiTextTertiary) }
    static var closeFill: Color { Color(uiColor: uiCloseFill) }
    static var primaryAction: Color { Color(uiColor: uiPrimaryAction) }
    static var selectionAccent: Color { Color(uiColor: uiSelectionAccent) }
    static var link: Color { Color(uiColor: uiSelectionAccent) }
    static var disabledActionBackground: Color { Color(uiColor: uiDisabledActionBackground) }
    static var disabledActionForeground: Color { Color(uiColor: uiDisabledActionForeground) }
    static var errorForeground: Color { Color(uiColor: uiErrorForeground) }
    static var errorBackground: Color { Color(uiColor: uiErrorBackground) }
    static var fresh: Color { Color(uiColor: uiFresh) }
    static var stale: Color { Color(uiColor: uiStale) }
    static var shadow: Color { Color(uiColor: uiShadow) }
    static var primaryActionShadow: Color {
        Color(uiColor: uiPrimaryAction.withAlphaComponent(isDark ? 0.34 : 0.28))
    }

    // Semantic icon tints (aligned across Add Site, Discover, Ask AI, and Android)
    static var describeTint: WindowLightTint {
        WindowLightTint(lightHex: 0x5B5BD6, lightAlpha: 0.11, darkHex: 0x9E9EFF, darkAlpha: 0.15, isDark: isDark)
    }
    static var webFeedTint: WindowLightTint {
        WindowLightTint(lightHex: 0x468630, lightAlpha: 0.12, darkHex: 0x86CA6D, darkAlpha: 0.15, isDark: isDark)
    }
    static var popularTint: WindowLightTint {
        WindowLightTint(lightHex: 0xD9621C, lightAlpha: 0.12, darkHex: 0xFB923C, darkAlpha: 0.15, isDark: isDark)
    }
    static var youtubeTint: WindowLightTint {
        WindowLightTint(lightHex: 0xD12C2C, lightAlpha: 0.11, darkHex: 0xF87171, darkAlpha: 0.15, isDark: isDark)
    }
    static var redditTint: WindowLightTint {
        WindowLightTint(lightHex: 0xDC4C14, lightAlpha: 0.11, darkHex: 0xFB8152, darkAlpha: 0.15, isDark: isDark)
    }
    static var newslettersTint: WindowLightTint {
        WindowLightTint(lightHex: 0x2B6CB0, lightAlpha: 0.11, darkHex: 0x60A5FA, darkAlpha: 0.15, isDark: isDark)
    }
    static var podcastsTint: WindowLightTint {
        WindowLightTint(lightHex: 0x7C3AED, lightAlpha: 0.11, darkHex: 0xC084FC, darkAlpha: 0.15, isDark: isDark)
    }
    static var googleNewsTint: WindowLightTint {
        WindowLightTint(lightHex: 0x0F766E, lightAlpha: 0.11, darkHex: 0x5EEAD4, darkAlpha: 0.14, isDark: isDark)
    }

    static func uiColor(hex: Int) -> UIColor {
        UIColor(
            red: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )
    }

    private static func rgba(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat) -> UIColor {
        UIColor(red: r / 255.0, green: g / 255.0, blue: b / 255.0, alpha: a)
    }

    private static func themedUI(_ light: Int, _ sepia: Int, _ dark: Int, _ black: Int) -> UIColor {
        themedUI(uiColor(hex: light), uiColor(hex: sepia), uiColor(hex: dark), uiColor(hex: black))
    }

    private static func themedUI(_ light: UIColor, _ sepia: UIColor, _ dark: UIColor, _ black: UIColor) -> UIColor {
        let theme = effectiveTheme
        if theme == ThemeStyleMedium || theme == "medium" {
            return dark
        } else if theme == ThemeStyleDark || theme == "dark" {
            return black
        } else if theme == ThemeStyleSepia || theme == "sepia" {
            return sepia
        } else {
            return light
        }
    }
}

// MARK: - Metrics

enum WindowLightSheetMetrics {
    static let horizontalPadding: CGFloat = 16
    static let headerTitleInset: CGFloat = 4
    static let headerTopPadding: CGFloat = 12
    static let headerBottomPadding: CGFloat = 6
    static let heroCornerRadius: CGFloat = 14
    static let cardCornerRadius: CGFloat = 13
    static let controlCornerRadius: CGFloat = 11
    static let iconChipSize: CGFloat = 28
    static let iconChipCornerRadius: CGFloat = 8
    static let closeCircleSize: CGFloat = 30
    static let minTapSize: CGFloat = 44
    static let inputHeight: CGFloat = 44
    static let controlHeight: CGFloat = 41
    static let sectionHeaderTop: CGFloat = 14
    static let sectionHeaderBottom: CGFloat = 7
    static let gridSpacing: CGFloat = 8
}

// MARK: - Press Button Style

@available(iOS 15.0, *)
struct WindowLightPressButtonStyle: ButtonStyle {
    var pressedScale: CGFloat = 0.96

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? pressedScale : 1.0)
            .opacity(configuration.isPressed ? 0.92 : 1.0)
            .animation(.easeOut(duration: 0.14), value: configuration.isPressed)
    }
}

// MARK: - Card Modifier

@available(iOS 15.0, *)
struct WindowLightCardModifier: ViewModifier {
    var cornerRadius: CGFloat = WindowLightSheetMetrics.cardCornerRadius
    var fill: Color? = nil
    var strokeColor: Color? = nil
    var strokeWidth: CGFloat = 0.75
    var showShadow: Bool = true

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
        content
            .background(
                shape.fill(fill ?? WindowLightSheetPalette.surface)
                    .shadow(
                        color: showShadow ? WindowLightSheetPalette.shadow : .clear,
                        radius: WindowLightSheetPalette.isDark ? 3 : 2,
                        x: 0,
                        y: 1
                    )
            )
            .overlay(
                shape.stroke(strokeColor ?? WindowLightSheetPalette.border, lineWidth: strokeWidth)
            )
            .contentShape(shape)
    }
}

@available(iOS 15.0, *)
extension View {
    func windowLightCard(
        cornerRadius: CGFloat = WindowLightSheetMetrics.cardCornerRadius,
        fill: Color? = nil,
        strokeColor: Color? = nil,
        strokeWidth: CGFloat = 0.75,
        showShadow: Bool = true
    ) -> some View {
        modifier(
            WindowLightCardModifier(
                cornerRadius: cornerRadius,
                fill: fill,
                strokeColor: strokeColor,
                strokeWidth: strokeWidth,
                showShadow: showShadow
            )
        )
    }
}

// MARK: - Circular Close Button

@available(iOS 15.0, *)
struct WindowLightCloseButton: View {
    var action: () -> Void
    var accessibilityId: String? = nil
    var label: String = NBLocalization.text("Close")

    var body: some View {
        Button(action: action) {
            ZStack {
                Circle()
                    .fill(WindowLightSheetPalette.closeFill)
                    .frame(
                        width: WindowLightSheetMetrics.closeCircleSize,
                        height: WindowLightSheetMetrics.closeCircleSize
                    )
                Image(systemName: "xmark")
                    .font(.system(size: 12, weight: .bold))
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
            }
            .frame(width: WindowLightSheetMetrics.minTapSize, height: WindowLightSheetMetrics.minTapSize)
            .contentShape(Circle())
        }
        .buttonStyle(WindowLightPressButtonStyle())
        .accessibilityLabel(label)
        .help(label)
        .modifier(OptionalAccessibilityIdentifier(id: accessibilityId))
    }
}

@available(iOS 15.0, *)
private struct OptionalAccessibilityIdentifier: ViewModifier {
    let id: String?

    @ViewBuilder
    func body(content: Content) -> some View {
        if let id {
            content.accessibilityIdentifier(id)
        } else {
            content
        }
    }
}

// MARK: - Unified Sheet Header

/// WindowLightSheet.swift: continuous sheet header sitting directly on the sheet background
/// with left-aligned bold 19pt title, optional trailing accessory, and circular × close button.
@available(iOS 15.0, *)
struct WindowLightSheetHeader<Leading: View, Trailing: View>: View {
    let title: String
    var subtitle: String? = nil
    var horizontalPadding: CGFloat = WindowLightSheetMetrics.horizontalPadding
    var topPadding: CGFloat = WindowLightSheetMetrics.headerTopPadding
    var bottomPadding: CGFloat = WindowLightSheetMetrics.headerBottomPadding
    var closeAccessibilityId: String? = nil
    var onClose: (() -> Void)?
    @ViewBuilder var leading: () -> Leading
    @ViewBuilder var trailing: () -> Trailing

    init(
        title: String,
        subtitle: String? = nil,
        horizontalPadding: CGFloat = WindowLightSheetMetrics.horizontalPadding,
        topPadding: CGFloat = WindowLightSheetMetrics.headerTopPadding,
        bottomPadding: CGFloat = WindowLightSheetMetrics.headerBottomPadding,
        closeAccessibilityId: String? = nil,
        onClose: (() -> Void)?,
        @ViewBuilder leading: @escaping () -> Leading = { EmptyView() },
        @ViewBuilder trailing: @escaping () -> Trailing = { EmptyView() }
    ) {
        self.title = title
        self.subtitle = subtitle
        self.horizontalPadding = horizontalPadding
        self.topPadding = topPadding
        self.bottomPadding = bottomPadding
        self.closeAccessibilityId = closeAccessibilityId
        self.onClose = onClose
        self.leading = leading
        self.trailing = trailing
    }

    var body: some View {
        HStack(spacing: 8) {
            leading()

            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.system(size: 19, weight: .bold))
                    .tracking(-0.35)
                    .foregroundColor(WindowLightSheetPalette.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.82)

                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle)
                        .font(.system(size: 12.5, weight: .regular))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                        .lineLimit(1)
                }
            }
            .padding(.leading, WindowLightSheetMetrics.headerTitleInset)

            Spacer(minLength: 8)

            trailing()

            if let onClose {
                WindowLightCloseButton(
                    action: onClose,
                    accessibilityId: closeAccessibilityId
                )
                .padding(.trailing, -7)
            }
        }
        .padding(.horizontal, horizontalPadding)
        .padding(.top, topPadding)
        .padding(.bottom, bottomPadding)
    }
}

// MARK: - Section Label

@available(iOS 15.0, *)
struct WindowLightSectionLabel: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        Text(text)
            .font(.system(size: 12, weight: .semibold))
            .foregroundColor(WindowLightSheetPalette.textSecondary)
            .padding(.leading, WindowLightSheetMetrics.headerTitleInset)
    }
}

// MARK: - Objective-C / UIKit Bridge

/// WindowLightSheet.swift: exposes sheet palette, presentation configuration, circular × close buttons,
/// and continuous inline headers to Objective-C and UIKit view controllers.
@available(iOS 15.0, *)
@objcMembers
final class WindowLightSheetHelper: NSObject {
    static var backgroundColor: UIColor { WindowLightSheetPalette.uiBackground }
    static var surfaceColor: UIColor { WindowLightSheetPalette.uiSurface }
    static var recessedColor: UIColor { WindowLightSheetPalette.uiRecessed }
    static var borderColor: UIColor { WindowLightSheetPalette.uiBorder }
    static var separatorColor: UIColor { WindowLightSheetPalette.uiSeparator }
    static var textPrimaryColor: UIColor { WindowLightSheetPalette.uiTextPrimary }
    static var textSecondaryColor: UIColor { WindowLightSheetPalette.uiTextSecondary }
    static var textTertiaryColor: UIColor { WindowLightSheetPalette.uiTextTertiary }
    static var closeFillColor: UIColor { WindowLightSheetPalette.uiCloseFill }
    static var primaryActionColor: UIColor { WindowLightSheetPalette.uiPrimaryAction }
    static var selectionAccentColor: UIColor { WindowLightSheetPalette.uiSelectionAccent }
    static var disabledActionBackgroundColor: UIColor { WindowLightSheetPalette.uiDisabledActionBackground }
    static var disabledActionForegroundColor: UIColor { WindowLightSheetPalette.uiDisabledActionForeground }

    /// Clears hardcoded corner radii so iOS uses its native concentric sheet radius (incl. iOS 26+).
    static func configureSheet(
        _ sheet: UISheetPresentationController?,
        halfHeight: Bool,
        undimmedMedium: Bool,
        scrollsExpand: Bool
    ) {
        guard let sheet else { return }
        sheet.detents = halfHeight ? [.medium(), .large()] : [.large()]
        sheet.selectedDetentIdentifier = halfHeight ? .medium : .large
        sheet.prefersGrabberVisible = true
        sheet.prefersScrollingExpandsWhenScrolledToEdge = scrollsExpand
        sheet.largestUndimmedDetentIdentifier = (halfHeight && undimmedMedium) ? .medium : nil
        sheet.preferredCornerRadius = nil
    }

    static func configureMediumSheet(_ sheet: UISheetPresentationController?) {
        configureSheet(sheet, halfHeight: true, undimmedMedium: false, scrollsExpand: true)
    }

    static func configureLargeSheet(_ sheet: UISheetPresentationController?) {
        configureSheet(sheet, halfHeight: false, undimmedMedium: false, scrollsExpand: true)
    }

    static func styleNavigationBar(_ navigationBar: UINavigationBar?) {
        guard let navigationBar else { return }
        let appearance = UINavigationBarAppearance()
        appearance.configureWithOpaqueBackground()
        appearance.backgroundColor = WindowLightSheetPalette.uiBackground
        appearance.shadowColor = .clear
        appearance.titleTextAttributes = [
            .foregroundColor: WindowLightSheetPalette.uiTextPrimary,
            .font: UIFont.systemFont(ofSize: 18, weight: .bold),
        ]
        navigationBar.standardAppearance = appearance
        navigationBar.scrollEdgeAppearance = appearance
        navigationBar.compactAppearance = appearance
        navigationBar.tintColor = WindowLightSheetPalette.uiPrimaryAction
        navigationBar.isTranslucent = false
    }

    static func makeCloseButton(target: Any?, action: Selector) -> UIButton {
        let button = UIButton(type: .system)
        button.translatesAutoresizingMaskIntoConstraints = false
        let circle = UIView()
        circle.translatesAutoresizingMaskIntoConstraints = false
        circle.backgroundColor = WindowLightSheetPalette.uiCloseFill
        circle.layer.cornerRadius = WindowLightSheetMetrics.closeCircleSize / 2.0
        circle.isUserInteractionEnabled = false
        button.addSubview(circle)

        let config = UIImage.SymbolConfiguration(pointSize: 12, weight: .bold)
        let imageView = UIImageView(image: UIImage(systemName: "xmark", withConfiguration: config))
        imageView.translatesAutoresizingMaskIntoConstraints = false
        imageView.tintColor = WindowLightSheetPalette.uiTextSecondary
        imageView.contentMode = .scaleAspectFit
        imageView.isUserInteractionEnabled = false
        circle.addSubview(imageView)

        NSLayoutConstraint.activate([
            button.widthAnchor.constraint(equalToConstant: WindowLightSheetMetrics.minTapSize),
            button.heightAnchor.constraint(equalToConstant: WindowLightSheetMetrics.minTapSize),
            circle.widthAnchor.constraint(equalToConstant: WindowLightSheetMetrics.closeCircleSize),
            circle.heightAnchor.constraint(equalToConstant: WindowLightSheetMetrics.closeCircleSize),
            circle.centerXAnchor.constraint(equalTo: button.centerXAnchor),
            circle.centerYAnchor.constraint(equalTo: button.centerYAnchor),
            imageView.centerXAnchor.constraint(equalTo: circle.centerXAnchor),
            imageView.centerYAnchor.constraint(equalTo: circle.centerYAnchor),
        ])

        button.accessibilityLabel = NBLocalization.text("Close")
        button.addTarget(target, action: action, for: .touchUpInside)
        return button
    }

    static func makeCloseBarButtonItem(target: Any?, action: Selector) -> UIBarButtonItem {
        let button = makeCloseButton(target: target, action: action)
        let item = UIBarButtonItem(customView: button)
        // WindowLightSheet.swift disables the outer iOS 26 shared glass capsule so circular close buttons do not render a double ring.
        if #available(iOS 26.0, *) {
            item.hidesSharedBackground = true
        }
        return item
    }

    /// Creates a continuous sheet header matching SwiftUI's WindowLightSheetHeader (no card band).
    static func makeHeaderView(
        title: String,
        subtitle: String?,
        target: Any?,
        closeAction: Selector
    ) -> UIView {
        let container = UIView()
        container.translatesAutoresizingMaskIntoConstraints = false
        container.backgroundColor = .clear

        let titleLabel = UILabel()
        titleLabel.translatesAutoresizingMaskIntoConstraints = false
        titleLabel.text = title
        titleLabel.font = UIFont.systemFont(ofSize: 19, weight: .bold)
        titleLabel.textColor = WindowLightSheetPalette.uiTextPrimary
        titleLabel.adjustsFontSizeToFitWidth = true
        titleLabel.minimumScaleFactor = 0.82
        titleLabel.tag = 9101

        let textStack = UIStackView(arrangedSubviews: [titleLabel])
        textStack.translatesAutoresizingMaskIntoConstraints = false
        textStack.axis = .vertical
        textStack.spacing = 2
        textStack.alignment = .leading

        if let subtitle, !subtitle.isEmpty {
            let subLabel = UILabel()
            subLabel.translatesAutoresizingMaskIntoConstraints = false
            subLabel.text = subtitle
            subLabel.font = UIFont.systemFont(ofSize: 12.5, weight: .regular)
            subLabel.textColor = WindowLightSheetPalette.uiTextSecondary
            subLabel.numberOfLines = 1
            subLabel.tag = 9102
            textStack.addArrangedSubview(subLabel)
        }

        let closeButton = makeCloseButton(target: target, action: closeAction)
        closeButton.tag = 9103

        container.addSubview(textStack)
        container.addSubview(closeButton)

        NSLayoutConstraint.activate([
            textStack.leadingAnchor.constraint(equalTo: container.leadingAnchor, constant: 20),
            textStack.trailingAnchor.constraint(lessThanOrEqualTo: closeButton.leadingAnchor, constant: -8),
            textStack.topAnchor.constraint(equalTo: container.topAnchor, constant: 18),
            textStack.bottomAnchor.constraint(equalTo: container.bottomAnchor, constant: -10),

            closeButton.trailingAnchor.constraint(equalTo: container.trailingAnchor, constant: -9),
            closeButton.centerYAnchor.constraint(equalTo: textStack.centerYAnchor),
        ])

        return container
    }

    static func refreshHeaderTheme(_ header: UIView?, title: String? = nil, subtitle: String? = nil) {
        guard let header else { return }
        if let titleLabel = header.viewWithTag(9101) as? UILabel {
            titleLabel.textColor = WindowLightSheetPalette.uiTextPrimary
            if let title { titleLabel.text = title }
        }
        if let subLabel = header.viewWithTag(9102) as? UILabel {
            subLabel.textColor = WindowLightSheetPalette.uiTextSecondary
            if let subtitle { subLabel.text = subtitle }
        }
        if let closeButton = header.viewWithTag(9103) as? UIButton,
           let circle = closeButton.subviews.first {
            circle.backgroundColor = WindowLightSheetPalette.uiCloseFill
            if let imageView = circle.subviews.first as? UIImageView {
                imageView.tintColor = WindowLightSheetPalette.uiTextSecondary
            }
        }
    }
}
