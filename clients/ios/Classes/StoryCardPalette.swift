//
//  StoryCardPalette.swift
//  NewsBlur
//
//  Shared 4-theme palette tokens, site-hue mixing helpers, NewsBlur font builders, reusable story atoms,
//  and interactive swipe/context-menu/scroll-read shell for Grid (FeedDetailGridCardStyles.swift) and
//  Magazine (FeedDetailMagazineView.swift) story title layouts.
//

import SwiftUI
import UIKit

/// Four-theme palette tokens matching the shared Grid & Magazine visual contract (`Light`, `Sepia`, `Dark`, `Black`).
struct StoryCardPalette {
    enum ThemeKind: Equatable {
        case light
        case sepia
        case dark
        case black
    }

    let kind: ThemeKind

    static var current: StoryCardPalette {
        let effective = ThemeManager.shared?.effectiveTheme
        if effective == ThemeStyleDark {
            return StoryCardPalette(kind: .black)
        } else if effective == ThemeStyleMedium {
            return StoryCardPalette(kind: .dark)
        } else if effective == ThemeStyleSepia {
            return StoryCardPalette(kind: .sepia)
        } else {
            return StoryCardPalette(kind: .light)
        }
    }

    var isBlack: Bool { kind == .black }
    var isDark: Bool { kind == .dark || kind == .black }
    var isSepia: Bool { kind == .sepia }

    // MARK: - Surface & canvas tokens

    var canvasUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0xF4F4F1)
        case .sepia: return Self.rgb(0xF3E2CB)
        case .dark: return Self.rgb(0x252528)
        case .black: return Self.rgb(0x000000)
        }
    }

    var gridCanvasUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0xECECE8)
        case .sepia: return Self.rgb(0xEAD5B8)
        case .dark: return Self.rgb(0x1D1D20)
        case .black: return Self.rgb(0x000000)
        }
    }

    /// OLED Black uses `#121214` (never `#000000` on `#000000`) so cards stay unmistakably distinct.
    var cardUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0xFFFFFF)
        case .sepia: return Self.rgb(0xFAF2E6)
        case .dark: return Self.rgb(0x2F2F33)
        case .black: return Self.rgb(0x121214)
        }
    }

    var softUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0xF7F7F4)
        case .sepia: return Self.rgb(0xF1E0C9)
        case .dark: return Self.rgb(0x2A2A2E)
        case .black: return Self.rgb(0x0C0C0E)
        }
    }

    var tintBaseUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0xFFFFFF)
        case .sepia: return Self.rgb(0xFAF2E6)
        case .dark: return Self.rgb(0x2D2D31)
        case .black: return Self.rgb(0x111113)
        }
    }

    var canvas: Color { Color(canvasUI) }
    var gridCanvas: Color { Color(gridCanvasUI) }
    var card: Color { Color(cardUI) }
    var soft: Color { Color(softUI) }

    // MARK: - Text tokens

    var textUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0x1B1B1D)
        case .sepia: return Self.rgb(0x2D2318)
        case .dark: return Self.rgb(0xECECEE)
        case .black: return Self.rgb(0xF0F0F2)
        }
    }

    var textSecUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0x494843)
        case .sepia: return Self.rgb(0x564635)
        case .dark: return Self.rgb(0xB9B9C0)
        case .black: return Self.rgb(0xB2B2B8)
        }
    }

    var textMutedUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0x78766E)
        case .sepia: return Self.rgb(0x826E58)
        case .dark: return Self.rgb(0x8B8B93)
        case .black: return Self.rgb(0x818189)
        }
    }

    var textFaintUI: UIColor {
        switch kind {
        case .light: return Self.rgb(0x9A988F)
        case .sepia: return Self.rgb(0x9E8A73)
        case .dark: return Self.rgb(0x6B6B73)
        case .black: return Self.rgb(0x606068)
        }
    }

    var text: Color { Color(textUI) }
    var textSec: Color { Color(textSecUI) }
    var textMuted: Color { Color(textMutedUI) }
    var textFaint: Color { Color(textFaintUI) }

    /// Resolves one of the 5 appearance color tones (`lighter`, `light`, `gray`, `dark`, `black`).
    fileprivate func toneUI(_ name: String) -> UIColor {
        switch name {
        case "lighter":
            return textFaintUI
        case "light":
            return textMutedUI
        case "gray":
            return ReaderAppearance.mix(textMutedUI, textSecUI, amount: 0.72)
        case "dark":
            return ReaderAppearance.mix(textSecUI, textUI, amount: 0.45)
        default:
            return textUI
        }
    }

    // MARK: - Borders, rules, image outline & pills

    var border: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x1B1B1D, alpha: 0.09))
        case .sepia: return Color(Self.rgb(0x4A361C, alpha: 0.13))
        case .dark: return Color.white.opacity(0.09)
        case .black: return Color.white.opacity(0.11)
        }
    }

    var borderStrong: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x1B1B1D, alpha: 0.18))
        case .sepia: return Color(Self.rgb(0x4A361C, alpha: 0.25))
        case .dark: return Color.white.opacity(0.18)
        case .black: return Color.white.opacity(0.22)
        }
    }

    var rule: Color {
        switch kind {
        case .light: return Color(Self.rgb(0xDEDCD4))
        case .sepia: return Color(Self.rgb(0xDCC8AC))
        case .dark: return Color.white.opacity(0.09)
        case .black: return Color.white.opacity(0.10)
        }
    }

    var ruleStrong: Color {
        switch kind {
        case .light: return Color(Self.rgb(0xC6C3B7))
        case .sepia: return Color(Self.rgb(0xC2A884))
        case .dark: return Color.white.opacity(0.22)
        case .black: return Color.white.opacity(0.24)
        }
    }

    var imgOutline: Color {
        switch kind {
        case .light: return Color.black.opacity(0.08)
        case .sepia: return Color(Self.rgb(0x3A2812, alpha: 0.12))
        case .dark: return Color.white.opacity(0.10)
        case .black: return Color.white.opacity(0.11)
        }
    }

    var pillBg: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x1B1B1D, alpha: 0.06))
        case .sepia: return Color(Self.rgb(0x4A361C, alpha: 0.08))
        case .dark: return Color.white.opacity(0.08)
        case .black: return Color.white.opacity(0.09)
        }
    }

    // MARK: - Split Glass drawer tokens

    var glassBg: Color {
        switch kind {
        case .light: return Color(Self.rgb(0xFCFCFA, alpha: 0.82))
        case .sepia: return Color(Self.rgb(0xFAF1E4, alpha: 0.84))
        case .dark: return Color(Self.rgb(0x222226, alpha: 0.80))
        case .black: return Color(Self.rgb(0x101012, alpha: 0.82))
        }
    }

    var glassText: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x18181A))
        case .sepia: return Color(Self.rgb(0x2A2016))
        case .dark: return Color(Self.rgb(0xF2F2F4))
        case .black: return Color(Self.rgb(0xF4F4F6))
        }
    }

    func glassTone(_ name: String, overGradient: Bool = false) -> Color {
        // FeedDetailGridCardStyles.swift uses small regular type over a translucent drawer.
        // Limit the transparency of each tone so even the lightest remains legible.
        let transparency = 1 - Double(ReaderAppearance.overlayColor(name).cgColor.alpha)
        let scale = isSepia && !overGradient ? 0.50 : 2.0 / 3.0
        return (overGradient ? Color.white : glassText).opacity(1 - transparency * scale)
    }

    var glassBorder: Color {
        switch kind {
        case .light: return Color.white.opacity(0.55)
        case .sepia: return Color(Self.rgb(0xFFF8EE, alpha: 0.55))
        case .dark: return Color.white.opacity(0.14)
        case .black: return Color.white.opacity(0.15)
        }
    }

    // MARK: - Semantic dots & badges

    var unreadDot: Color {
        switch kind {
        case .light: return Color(Self.rgb(0xD98E2B))
        case .sepia: return Color(Self.rgb(0xC67D20))
        case .dark: return Color(Self.rgb(0xE5A03D))
        case .black: return Color(Self.rgb(0xEAA644))
        }
    }

    var focusDot: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x4C9440))
        case .sepia: return Color(Self.rgb(0x458238))
        case .dark: return Color(Self.rgb(0x63B355))
        case .black: return Color(Self.rgb(0x68BE5A))
        }
    }

    var savedColor: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x2B8A9C))
        case .sepia: return Color(Self.rgb(0x257584))
        case .dark: return Color(Self.rgb(0x40AEC2))
        case .black: return Color(Self.rgb(0x42B6CB))
        }
    }

    var sharedColor: Color {
        switch kind {
        case .light: return Color(Self.rgb(0x528A3F))
        case .sepia: return Color(Self.rgb(0x4C7C3B))
        case .dark: return Color(Self.rgb(0x72B35B))
        case .black: return Color(Self.rgb(0x74BE5B))
        }
    }

    func readOpacity(style: String, isRead: Bool) -> Double {
        guard isRead else { return 1 }
        return Double(ReaderAppearance.readOpacity(forStyle: style))
    }

    // MARK: - Site color mixing (`color-mix(in srgb, ...)` parity with build_grid_magazine_gallery.py)

    @MainActor func siteColors(for story: Story) -> (primary: UIColor, secondary: UIColor) {
        let primary = story.feed?.colorBarRight ?? Self.rgb(0x548940)
        let secondary = story.feed?.colorBarLeft ?? ReaderAppearance.mix(primary, .black, amount: 0.28)
        return (primary, secondary)
    }

    fileprivate func siteInkUI(_ primary: UIColor) -> UIColor {
        switch kind {
        case .light:
            return ReaderAppearance.mix(primary, .black, amount: 0.26)
        case .sepia:
            return ReaderAppearance.mix(primary, Self.rgb(0x2B1F12), amount: 0.30)
        case .dark:
            return ReaderAppearance.mix(primary, .white, amount: 0.38)
        case .black:
            return ReaderAppearance.mix(primary, .white, amount: 0.42)
        }
    }

    func siteTint(_ primary: UIColor) -> Color {
        Color(siteTintUI(primary))
    }

    func siteTintUI(_ primary: UIColor) -> UIColor {
        let pct: CGFloat
        switch kind {
        case .light: pct = 0.08
        case .sepia: pct = 0.09
        case .dark: pct = 0.12
        case .black: pct = 0.14
        }
        return ReaderAppearance.mix(tintBaseUI, primary, amount: pct)
    }

    func siteTintBorder(_ primary: UIColor) -> Color {
        let alpha: CGFloat
        switch kind {
        case .light: alpha = 0.20
        case .sepia: alpha = 0.22
        case .dark: alpha = 0.28
        case .black: alpha = 0.32
        }
        return Color(primary.withAlphaComponent(alpha))
    }

    func mastheadFill(_ primary: UIColor) -> Color {
        let site = ReaderAppearance.overlayBackground(primary)
        return Color(ReaderAppearance.mix(site, Self.rgb(0x111111), amount: 0.12))
    }

    /// StoryRowLayout.swift and the Grid and Magazine cards fade backgrounds toward charcoal.
    /// Lift only very dark fallback colors so adjacent read strengths remain distinct without a photo.
    static func fallbackColor(_ color: UIColor) -> UIColor {
        guard ReaderAppearance.luminance(color) < 0.032 else { return color }
        return ReaderAppearance.mix(color, toward: .white) { ReaderAppearance.luminance($0) >= 0.032 }
    }

    func posterGradient(primary: UIColor, secondary: UIColor) -> LinearGradient {
        let start = Self.fallbackColor(ReaderAppearance.overlayBackground(primary))
        let end = Self.fallbackColor(ReaderAppearance.overlayBackground(secondary))
        let top = Color(ReaderAppearance.mix(start, Self.rgb(0x181818), amount: 0.08))
        let bottom = Color(ReaderAppearance.mix(end, .black, amount: 0.16))
        return LinearGradient(colors: [top, bottom], startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    func coverGradient(primary: UIColor) -> LinearGradient {
        let top = Color(ReaderAppearance.mix(Self.fallbackColor(primary), Self.rgb(0x1A1A1E), amount: 0.12))
        let bottom = Color(Self.rgb(0x121216))
        return LinearGradient(colors: [top, bottom], startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    func glassNoImageGradient(primary: UIColor, secondary: UIColor) -> LinearGradient {
        let start = Self.fallbackColor(ReaderAppearance.overlayBackground(primary))
        let end = Self.fallbackColor(ReaderAppearance.overlayBackground(secondary))
        let top = Color(ReaderAppearance.mix(start, Self.rgb(0x202226), amount: 0.35))
        let bottom = Color(ReaderAppearance.mix(end, Self.rgb(0x0E1012), amount: 0.20))
        return LinearGradient(colors: [top, bottom], startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    func spineTintUI(_ primary: UIColor) -> UIColor {
        ReaderAppearance.mix(cardUI, primary, amount: 0.18)
    }

    func spineNoImageBackground(primary: UIColor) -> LinearGradient {
        let top = Color(spineTintUI(primary))
        return LinearGradient(colors: [top, card], startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    func imagePlaceholder(primary: UIColor) -> Color {
        Color(ReaderAppearance.mix(softUI, primary, amount: 0.14))
    }

    // MARK: - Ambient shadows (subtle layered depth; OLED Black uses crisp hairline ring instead of dark blur)

    var cardShadowPrimary: (color: Color, radius: CGFloat, y: CGFloat) {
        switch kind {
        case .light: return (Color(Self.rgb(0x141412, alpha: 0.06)), 2, 1)
        case .sepia: return (Color(Self.rgb(0x3C2A12, alpha: 0.07)), 2, 1)
        case .dark: return (Color.black.opacity(0.28), 2, 1)
        case .black: return (.clear, 0, 0)
        }
    }

    var cardShadowAmbient: (color: Color, radius: CGFloat, y: CGFloat) {
        switch kind {
        case .light: return (Color(Self.rgb(0x141412, alpha: 0.05)), 8, 4)
        case .sepia: return (Color(Self.rgb(0x3C2A12, alpha: 0.06)), 8, 4)
        case .dark: return (Color.black.opacity(0.22), 10, 5)
        case .black: return (.clear, 0, 0)
        }
    }

    var floatShadowAmbient: (color: Color, radius: CGFloat, y: CGFloat) {
        switch kind {
        case .light: return (Color(Self.rgb(0x141412, alpha: 0.08)), 14, 7)
        case .sepia: return (Color(Self.rgb(0x3C2A12, alpha: 0.10)), 14, 7)
        case .dark: return (Color.black.opacity(0.32), 16, 8)
        case .black: return (Color.black.opacity(0.65), 14, 7)
        }
    }

    static func rgb(_ hex: Int, alpha: CGFloat = 1) -> UIColor {
        UIColor(red: CGFloat((hex >> 16) & 0xFF) / 255.0,
                green: CGFloat((hex >> 8) & 0xFF) / 255.0,
                blue: CGFloat(hex & 0xFF) / 255.0,
                alpha: alpha)
    }
}

// MARK: - Fonts

enum StoryCardFonts {
    private static let availableLock = NSLock()
    private static var availabilityCache: [String: Bool] = [:]

    private static func isFontAvailable(_ name: String) -> Bool {
        availableLock.lock()
        if let cached = availabilityCache[name] {
            availableLock.unlock()
            return cached
        }
        availableLock.unlock()
        let exists = UIFont(name: name, size: 12) != nil
        availableLock.lock()
        availabilityCache[name] = exists
        availableLock.unlock()
        return exists
    }

    static func sans(weight: String, size: CGFloat) -> Font {
        let clamped = max(8.5, (size * 2).rounded() / 2)
        let name: String
        let fallback: Font.Weight
        switch weight {
        case "medium":
            name = "WhitneySSm-Medium"
            fallback = .medium
        case "semibold", "bold":
            name = "WhitneySSm-Bold"
            fallback = .bold
        default:
            name = "WhitneySSm-Book"
            fallback = .regular
        }
        if isFontAvailable(name) {
            return .custom(name, fixedSize: clamped)
        }
        return .system(size: clamped, weight: fallback, design: .default)
    }

    static func serif(weight: String, italic: Bool = false, size: CGFloat) -> Font {
        let clamped = max(8.5, (size * 2).rounded() / 2)
        let candidates: [String]
        let fallbackWeight: Font.Weight
        if italic {
            switch weight {
            case "semibold", "bold":
                candidates = ["ChronicleSSm-BoldItalic", "ChronicleSSm-MediumItalic", "ChronicleSSm-BookItalic", "Georgia-BoldItalic"]
                fallbackWeight = .bold
            case "medium":
                candidates = ["ChronicleSSm-MediumItalic", "ChronicleSSm-BookItalic", "Georgia-Italic"]
                fallbackWeight = .medium
            default:
                candidates = ["ChronicleSSm-BookItalic", "Georgia-Italic"]
                fallbackWeight = .regular
            }
        } else {
            switch weight {
            case "semibold", "bold":
                candidates = ["ChronicleSSm-Bold", "ChronicleSSm-Medium", "Georgia-Bold", "Palatino-Bold"]
                fallbackWeight = .bold
            case "medium":
                candidates = ["ChronicleSSm-Medium", "ChronicleSSm-Book", "Georgia"]
                fallbackWeight = .medium
            default:
                candidates = ["ChronicleSSm-Book", "Georgia", "Palatino-Roman"]
                fallbackWeight = .regular
            }
        }
        for candidate in candidates where isFontAvailable(candidate) {
            return .custom(candidate, fixedSize: clamped)
        }
        let base = Font.system(size: clamped, weight: fallbackWeight, design: .serif)
        return italic ? base.italic() : base
    }

    static func mono(bold: Bool = false, size: CGFloat) -> Font {
        let clamped = max(8.5, (size * 2).rounded() / 2)
        let name = bold ? "Menlo-Bold" : "Menlo-Regular"
        if isFontAvailable(name) {
            return .custom(name, fixedSize: clamped)
        }
        return .system(size: clamped, weight: bold ? .bold : .regular, design: .monospaced)
    }

    static func scaleFactor(for choice: String) -> CGFloat {
        switch choice {
        case "xs": return 0.84
        case "s": return 0.92
        case "l": return 1.10
        case "xl": return 1.22
        default: return 1.0
        }
    }

    /// Leave room for XS at the 8.5 pt font minimum. The smallest bylines in
    /// FeedDetailGridCardStyles.swift and FeedDetailMagazineView.swift otherwise round S to 8.5 too.
    static func bylineSize(_ base: CGFloat, choice: String) -> CGFloat {
        let scaled = base * scaleFactor(for: choice)
        switch choice {
        case "s": return max(9, scaled)
        case "m": return max(9.5, scaled)
        default: return scaled
        }
    }

    /// Returns the configured title weight without changing font weight on read cards.
    static func effectiveTitleWeight(_ weight: String, isRead: Bool, readStyle: String) -> String {
        weight
    }

    /// Pulls a concise excerpt quote for no-image pull-quote plates (`M13`, `G5`, `G15`).
    static func pullQuote(from text: String) -> String {
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else { return "" }
        if cleaned.count <= 180 { return cleaned }
        let prefix = String(cleaned.prefix(180))
        if let endSentence = prefix.lastIndex(where: { $0 == "." || $0 == "!" || $0 == "?" }),
           prefix.distance(from: prefix.startIndex, to: endSentence) >= 60 {
            return String(prefix[...endSentence])
        }
        if let space = prefix.lastIndex(of: " ") {
            return String(prefix[..<space]) + "…"
        }
        return prefix + "…"
    }

    /// Localized "By <author>" string, or empty when author is blank.
    static func byAuthor(_ author: String) -> String {
        let trimmed = author.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        return String(format: NBLocalization.text("By %@"), trimmed)
    }
}

// MARK: - Shadow & Inset Outline Helpers

extension View {
    /// For cards without built-in site accents, reserve room beside the card so the color
    /// doesn't cover a headline or photo (FeedDetailGridCardStyles.swift, FeedDetailMagazineView.swift).
    @ViewBuilder
    func storySiteBar(_ style: String, colors: (primary: UIColor, secondary: UIColor)) -> some View {
        let primary = Color(colors.primary)
        let secondary = Color(colors.secondary)
        switch style {
        case "inset":
            padding(.leading, 8).overlay(alignment: .leading) {
                Capsule().fill(primary).frame(width: 3).padding(.vertical, 5)
            }
        case "spine":
            padding(.leading, 10).overlay(alignment: .leading) {
                LinearGradient(colors: [primary, secondary], startPoint: .top, endPoint: .bottom)
                    .frame(width: 5)
            }
        case "rail":
            padding(.top, 6).overlay(alignment: .top) {
                LinearGradient(colors: [primary, secondary], startPoint: .leading, endPoint: .trailing)
                    .frame(height: 3.5)
            }
        case "rule":
            padding(.top, 7).overlay(alignment: .topLeading) {
                Capsule().fill(primary).frame(width: 28, height: 3)
            }
        default:
            self
        }
    }

    func storyCardShadow(_ palette: StoryCardPalette, floating: Bool = false, opacity: Double = 1.0) -> some View {
        let scale = max(0, min(1, opacity))
        let p = palette.cardShadowPrimary
        let a = floating ? palette.floatShadowAmbient : palette.cardShadowAmbient
        return self
            .shadow(color: p.color.opacity(scale), radius: p.radius, x: 0, y: p.y)
            .shadow(color: a.color.opacity(scale), radius: a.radius, x: 0, y: a.y)
    }

    func storySelectionRing(selected: Bool, color: UIColor, cornerRadius: CGFloat) -> some View {
        overlay {
            if selected {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(Color(StoryRowLayout.selectionRing(siteColor: color)), lineWidth: 2)
            }
        }
    }
}

// MARK: - Shared Story Atoms

struct StoryCardFavicon: View {
    let story: Story
    let primaryColor: UIColor
    var size: CGFloat = 14
    var readOpacity: Double = 1.0

    var body: some View {
        let radius = max(2.5, size * 0.25)
        Group {
            if let favicon = story.feed?.image {
                Image(uiImage: favicon)
                    .resizable()
                    .interpolation(.high)
                    .scaledToFill()
            } else {
                ZStack {
                    Color(primaryColor)
                    Text(story.siteInitial)
                        .font(StoryCardFonts.sans(weight: "bold", size: size * 0.6))
                        .foregroundColor(.white)
                }
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: radius, style: .continuous)
                .strokeBorder(Color.black.opacity(0.18), lineWidth: 0.5)
        )
        .opacity(readOpacity)
    }
}

struct StoryCardUnreadDot: View {
    @ObservedObject var story: Story
    let palette: StoryCardPalette
    var size: CGFloat = 10
    var lightOnColor: Bool = false

    private var indicatorName: String {
        StoryClusterDisplayDecision.indicatorImageName(forScore: story.score)
    }

    private var iconSize: CGFloat {
        story.score > 0 ? max(size, 11) : max(size, 10)
    }

    var body: some View {
        if story.isReadAvailable, !story.isRead {
            Group {
                if lightOnColor && story.score == 0 {
                    Image(indicatorName)
                        .renderingMode(.template)
                        .resizable()
                        .interpolation(.high)
                        .aspectRatio(contentMode: .fit)
                        .foregroundColor(.white.opacity(0.88))
                        .frame(width: iconSize, height: iconSize)
                } else {
                    Image(indicatorName)
                        .renderingMode(.original)
                        .resizable()
                        .interpolation(.high)
                        .aspectRatio(contentMode: .fit)
                        .brightness(lightOnColor ? 0.08 : 0)
                        .frame(width: iconSize, height: iconSize)
                }
            }
            .transition(.opacity)
        }
    }
}

struct StoryCardSavedBadges: View {
    @ObservedObject var story: Story
    let palette: StoryCardPalette
    var size: CGFloat = 10
    var lightOnDark: Bool = false

    var body: some View {
        if story.isSaved {
            Image(systemName: "bookmark.fill")
                .font(.system(size: size, weight: .semibold))
                .foregroundColor(lightOnDark ? Color(StoryCardPalette.rgb(0x8CE7F5)) : palette.savedColor)
        }
        if story.isShared {
            Image(systemName: "bubble.left.fill")
                .font(.system(size: size * 0.92, weight: .semibold))
                .foregroundColor(lightOnDark ? Color(StoryCardPalette.rgb(0xA3F79A)) : palette.sharedColor)
        }
    }
}

struct StoryCardTagPill: View {
    let text: String
    let background: Color
    let foreground: Color
    var border: Color = .clear
    var fontSize: CGFloat = 9.5
    var cornerRadius: CGFloat = 4
    var horizontalPadding: CGFloat = 6
    var verticalPadding: CGFloat = 2

    var body: some View {
        if !text.isEmpty {
            Text(text.uppercased())
                .font(StoryCardFonts.sans(weight: "bold", size: fontSize))
                .kerning(0.55)
                .foregroundColor(foreground)
                .lineLimit(1)
                .padding(.horizontal, horizontalPadding)
                .padding(.vertical, verticalPadding)
                .background(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .fill(background)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .strokeBorder(border, lineWidth: border == .clear ? 0 : 1)
                )
        }
    }
}

/// FeedDetailGridCardStyles.swift and FeedDetailMagazineView.swift resolve each text tone
/// against the surface beneath it. Fading a whole card also fades the letters into that surface.
struct StoryCardText {
    let palette: StoryCardPalette
    let background: UIColor
    let opacity: Double

    func on(_ surface: UIColor) -> Self {
        Self(palette: palette, background: surface, opacity: opacity)
    }

    private func color(_ source: UIColor, tone: String) -> Color {
        Color(ReaderAppearance.storyInk(source, tone: tone, opacity: opacity, background: background))
    }

    func tone(_ name: String) -> Color {
        color(palette.toneUI(name), tone: name)
    }

    func badge(_ tint: Color) -> Color { color(UIColor(tint), tone: "gray") }

    var secondary: Color { color(palette.textSecUI, tone: "gray") }

    func site(_ primary: UIColor) -> Color {
        color(palette.siteInkUI(primary), tone: "gray")
    }
}

/// StoryCardPalette.swift keeps a long localized date from pushing the site or author out of the card.
struct StoryCardDate: View {
    let story: Story

    var body: some View {
        ViewThatFits(in: .horizontal) {
            Text(story.dateString)
            if story.timestamp > 0 {
                Text(Utilities.formatClusterDate(fromTimestamp: story.timestamp) ?? story.dateString)
                    .allowsTightening(true)
                    .minimumScaleFactor(0.72)
            }
        }
        .lineLimit(1)
        .monospacedDigit()
    }
}

struct StoryCardSiteRow: View {
    @ObservedObject var story: Story
    let text: StoryCardText
    let primaryColor: UIColor
    let isRiver: Bool
    let showSite: Bool
    let showDot: Bool
    let showTime: Bool
    var showSiteIcon: Bool = true
    var faviconSize: CGFloat = 14
    var siteFontSize: CGFloat = 11.5
    var siteWeight: String = "medium"
    var siteColor: Color?
    var uppercaseSite: Bool = false
    var timeFontSize: CGFloat = 11
    var timeColor: Color?
    var lightOnColor: Bool = false
    var faviconOpacity: Double? = nil

    private var hasSiteIcon: Bool { showSiteIcon && story.feed != nil }
    private var hasSiteName: Bool { isRiver && showSite && !(story.feed?.name ?? "").isEmpty }
    private var hasDot: Bool { showDot && story.isReadAvailable && !story.isRead }
    private var hasBadges: Bool { story.isSaved || story.isShared }
    private var hasTime: Bool { showTime && !story.dateString.isEmpty }

    @ViewBuilder
    private var siteAndBadges: some View {
        if showDot {
            StoryCardUnreadDot(story: story, palette: text.palette, size: 10, lightOnColor: lightOnColor)
        }
        if hasSiteIcon {
            StoryCardFavicon(story: story, primaryColor: primaryColor, size: faviconSize,
                             readOpacity: faviconOpacity ?? text.opacity)
        }
        if hasSiteName {
            let rawName = story.feed?.name ?? ""
            Text(uppercaseSite ? rawName.uppercased() : rawName)
                .font(StoryCardFonts.sans(weight: siteWeight, size: siteFontSize))
                .kerning(uppercaseSite ? 0.4 : 0)
                .foregroundColor(siteColor ?? text.secondary)
                .lineLimit(1)
                .truncationMode(.tail)
                .frame(idealWidth: siteFontSize * 3.5)
        }
        StoryCardSavedBadges(story: story, palette: text.palette, size: max(9, siteFontSize - 1))
            .opacity(text.opacity)
    }

    private var date: some View {
        StoryCardDate(story: story)
            .font(StoryCardFonts.sans(weight: "regular", size: timeFontSize))
            .foregroundColor(timeColor ?? text.tone("light"))
    }

    private var singleLine: some View {
        HStack(spacing: 5) {
            siteAndBadges
            if hasTime {
                Spacer(minLength: 4)
                date.frame(idealWidth: hasSiteName ? timeFontSize * 4.5 : nil)
            }
        }
    }

    var body: some View {
        if hasSiteName {
            // StoryCardPalette.swift lets a long site truncate before moving the date to its own line.
            ViewThatFits(in: .horizontal) {
                singleLine
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: hasSiteIcon ? 4 : 2) { siteAndBadges }
                    if hasTime { date }
                }
            }
        } else if hasSiteIcon || hasDot || hasBadges || hasTime {
            singleLine
        }
    }
}

/// StoryCardPalette.swift: sizes a plate strictly from its proposed width (`width / aspectRatio`) and never
/// shrinks width when a shorter height is proposed (e.g. `VStack` placement alongside a `Spacer(minLength: 0)`
/// inside `LazyVGrid`). By default `VStack` sizes image plates first at full column width and lets flexible
/// body spacers absorb remaining room. Fixed-height cards can opt into a shorter crop to fit their text.
struct WidthDrivenAspectLayout: Layout {
    let aspectRatio: CGFloat
    var maxHeight: CGFloat? = nil
    var fitsAvailableHeight = false
    var fitsContentHeight = false

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let safeRatio = max(aspectRatio, 0.2)
        let width: CGFloat
        if let proposedWidth = proposal.width, proposedWidth.isFinite {
            width = max(0, proposedWidth)
        } else if let proposedHeight = proposal.height, proposedHeight.isFinite {
            width = max(0, proposedHeight * safeRatio)
        } else {
            width = 200
        }
        var height = (width / safeRatio).rounded(.toNearestOrAwayFromZero)
        if let maxHeight, maxHeight.isFinite {
            height = min(height, max(0, maxHeight))
        }
        // FeedDetailGridCardStyles.swift lets a fixed-height Gazette shorten its photo after sizing the text.
        if fitsAvailableHeight, let proposedHeight = proposal.height, proposedHeight.isFinite {
            height = min(height, max(0, proposedHeight))
        }
        // FeedDetailGridCardStyles.swift uses a minimum aspect height for the text over Cover and Glass.
        if fitsContentHeight, let content = subviews.first {
            height = max(height, content.sizeThatFits(ProposedViewSize(width: width, height: nil)).height)
        }
        return CGSize(width: width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let childProposal = ProposedViewSize(width: bounds.width, height: bounds.height)
        for subview in subviews {
            subview.place(at: bounds.origin, anchor: .topLeading, proposal: childProposal)
        }
    }
}

/// StoryCardPalette.swift clips each image or overlay to the bounds computed by WidthDrivenAspectLayout.
struct StoryCardAspectBox<Content: View>: View {
    let aspectRatio: CGFloat
    var maxHeight: CGFloat? = nil
    var fitsAvailableHeight = false
    var fitsContentHeight = false
    @ViewBuilder let content: () -> Content

    var body: some View {
        WidthDrivenAspectLayout(aspectRatio: aspectRatio, maxHeight: maxHeight,
                                fitsAvailableHeight: fitsAvailableHeight, fitsContentHeight: fitsContentHeight) {
            content()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .clipped()
    }
}

/// Aspect-ratio image container that guarantees full column width and `.scaledToFill()` + `.clipped()` without
/// ever shrinking horizontally under `VStack` height splitting or bleeding into adjacent text, finished with a 1px inset outline.
struct StoryCardImagePlate: View {
    let image: UIImage
    let aspectRatio: CGFloat
    let cornerRadius: CGFloat
    let palette: StoryCardPalette
    let primaryColor: UIColor
    var isRead: Bool = false
    var readOpacity: Double = 1.0
    var mutedWireStyle: Bool = false
    var topBorderOnly: Bool = false
    var maxHeight: CGFloat? = nil
    var fitsAvailableHeight = false

    var body: some View {
        StoryCardAspectBox(aspectRatio: aspectRatio, maxHeight: maxHeight,
                           fitsAvailableHeight: fitsAvailableHeight) {
            ZStack {
                palette.imagePlaceholder(primary: primaryColor)
                GeometryReader { proxy in
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                        .frame(width: proxy.size.width, height: proxy.size.height)
                        .saturation(mutedWireStyle ? 0.84 : 1.0)
                        .contrast(mutedWireStyle ? 1.04 : 1.0)
                        .clipped()
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
        .overlay {
            if topBorderOnly {
                VStack(spacing: 0) {
                    palette.border.frame(height: 1)
                    Spacer(minLength: 0)
                }
            } else {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(palette.imgOutline, lineWidth: 1)
            }
        }
    }
}

/// FeedDetailGridCardStyles.swift and FeedDetailMagazineView.swift attach this fade to the
/// text block so a long headline still starts on a dark background over a bright photo.
struct StoryCardCoverFade: View {
    private let headlineShade = Color.black.opacity(0.72)

    var body: some View {
        LinearGradient(colors: [headlineShade, .black.opacity(0.88)], startPoint: .top, endPoint: .bottom)
            .overlay(alignment: .top) {
                LinearGradient(colors: [.clear, headlineShade], startPoint: .top, endPoint: .bottom)
                    .frame(height: 60)
                    .offset(y: -60)
            }
            .allowsHitTesting(false)
    }
}

/// Full-bleed filling image (used inside Cover, Split Glass, and full-height Pull-Card side panels).
struct StoryCardFillImage: View {
    let image: UIImage
    var isRead: Bool = false
    var readSaturation: Double = 1.0
    var readOpacity: Double = 1.0

    var body: some View {
        GeometryReader { proxy in
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
                .frame(width: proxy.size.width, height: proxy.size.height)
                .clipped()
        }
    }
}

/// Full-width cluster story bar rendered cleanly in both Grid and Magazine layouts without shifting spread slots.
struct StoryCardClusterRow: View {
    @ObservedObject var story: Story
    let palette: StoryCardPalette
    let cache: StoryCache
    let isCompact: Bool
    let readStyle: String
    @Environment(\.accessibilityReduceMotion) private var accessibilityReduceMotion

    private var readFadeAnimation: Animation? {
        StoryReadFade.animation(reduceMotion: accessibilityReduceMotion)
    }

    var body: some View {
        let colors = palette.siteColors(for: story)
        let readOpacity = palette.readOpacity(style: readStyle, isRead: story.isRead)
        let text = StoryCardText(palette: palette, background: palette.softUI, opacity: 1.0)
        let weight = StoryCardFonts.effectiveTitleWeight("medium", isRead: story.isRead, readStyle: readStyle)
        HStack(spacing: 8) {
            RoundedRectangle(cornerRadius: 2, style: .continuous)
                .fill(LinearGradient(colors: [Color(colors.primary), Color(colors.secondary)],
                                     startPoint: .top, endPoint: .bottom))
                .frame(width: 3, height: isCompact ? 18 : 22)
            StoryCardUnreadDot(story: story, palette: palette, size: 6)
            StoryCardFavicon(story: story, primaryColor: colors.primary, size: 14)
            HStack(spacing: 8) {
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: weight, size: 12.5))
                    .foregroundColor(text.tone("dark"))
                    .lineLimit(1)
                    .truncationMode(.tail)
                let badge = StoryClusterDisplayDecision.clusterTierBadgeText(forValue: story.clusterTier)
                if !badge.isEmpty {
                    let badgeColor = story.clusterTier == "title" ? palette.focusDot : palette.unreadDot
                    StoryCardTagPill(text: badge, background: .clear, foreground: text.badge(badgeColor),
                                     border: badgeColor, fontSize: 8.5, cornerRadius: 99,
                                     horizontalPadding: 6, verticalPadding: 1.5)
                        .layoutPriority(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let img = cache.appDelegate.cachedImage(forStoryHash: story.hash), img.isKind(of: UIImage.self) {
                Image(uiImage: img)
                    .resizable()
                    .scaledToFill()
                    .frame(width: 22, height: 22)
                    .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
            }
            Text(story.dateString)
                .font(StoryCardFonts.sans(weight: "medium", size: 10))
                .monospacedDigit()
                .foregroundColor(text.tone("light"))
                .lineLimit(1)
                .layoutPriority(1)
        }
        .padding(.horizontal, 10)
        .frame(height: isCompact ? 34 : 40)
        .background(
            RoundedRectangle(cornerRadius: isCompact ? 7 : 9, style: .continuous)
                .fill(palette.soft)
        )
        .overlay(
            RoundedRectangle(cornerRadius: isCompact ? 7 : 9, style: .continuous)
                .strokeBorder(palette.border, lineWidth: 1)
        )
        .compositingGroup()
        .opacity(readOpacity)
        .animation(readFadeAnimation, value: readOpacity)
        .animation(readFadeAnimation, value: story.isRead)
    }
}

enum StoryCardShadowStyle {
    case none
    case card
    case floating
}

/// StoryCardPalette.swift scopes read-state shadow fading so it never interferes with swipe drag offsets.
private struct StoryCardAnimatedShadowModifier: ViewModifier {
    let palette: StoryCardPalette
    let style: StoryCardShadowStyle
    let opacity: Double
    let animation: Animation?

    func body(content: Content) -> some View {
        switch style {
        case .none:
            content
        case .card:
            content.animation(animation) { view in
                view.storyCardShadow(palette, floating: false, opacity: opacity)
            }
        case .floating:
            content.animation(animation) { view in
                view.storyCardShadow(palette, floating: true, opacity: opacity)
            }
        }
    }
}

/// Wraps any styled Grid or Magazine story card with tap, swipe actions, context menu, long-press shortcut,
/// VoiceOver actions, `story-row-<hash>` identifier, mark-read-on-scroll preference, pagination, and entrance motion.
struct StoryCardInteractiveShell<Content: View>: View {
    @ObservedObject var story: Story
    let cache: StoryCache
    let interaction: FeedDetailInteraction
    let reader: GeometryProxy
    var clipRadius: CGFloat = 0
    var shadowStyle: StoryCardShadowStyle = .none
    var palette: StoryCardPalette = .current
    var readStyle: String = "dim"
    var allowSwipe: Bool = true
    var fillHeight: Bool = false
    @ViewBuilder let content: () -> Content

    @Environment(\.accessibilityReduceMotion) private var accessibilityReduceMotion
    @AppStorage("story_title_swipe_right") private var rightSwipe = "back"
    @AppStorage("story_title_swipe_left") private var leftSwipe = "read"
    @AppStorage("enable_story_swipes") private var swipeActionsEnabled = true
    @AppStorage("long_press_story_title") private var longPressAction = "show_actions"

    private var rightAction: StoryTitleSwipeAction { StoryTitleSwipePreference.action(rightSwipe, fallback: .back) }
    private var leftAction: StoryTitleSwipeAction { StoryTitleSwipePreference.action(leftSwipe, fallback: .read) }
    private var usesCustomSwipes: Bool { allowSwipe && swipeActionsEnabled && (rightAction != .back || leftAction != .menu) }
    private var accessibilityId: String { "story-row-\(story.hash.isEmpty ? story.id : story.hash)" }
    private var shadowOpacity: Double { story.isRead ? palette.readOpacity(style: readStyle, isRead: true) : 1.0 }
    private var readFadeAnimation: Animation? { StoryReadFade.animation(reduceMotion: accessibilityReduceMotion) }

    var body: some View {
        Group {
            if story.isClusterStory {
                content()
                    .contentShape(Rectangle())
                    .onTapGesture { interaction.tapped(story: story, in: nil) }
            } else if usesCustomSwipes {
                StoryTitleSwipeView(cache: cache,
                                    storyID: story.id,
                                    rightAction: rightAction,
                                    leftAction: leftAction,
                                    isSaved: story.isSaved,
                                    isRead: story.isRead,
                                    canMarkRead: story.isReadAvailable,
                                    perform: performSwipeAction,
                                    open: { interaction.tapped(story: story, in: nil) }) {
                    content()
                        .id(ObjectIdentifier(story))
                        .withoutNewStoryArrivalAnimation()
                }
                .if(clipRadius > 0) { view in
                    view.clipShape(RoundedRectangle(cornerRadius: clipRadius, style: .continuous))
                }
            } else {
                content()
                    .contentShape(Rectangle())
                    .onTapGesture { interaction.tapped(story: story, in: nil) }
            }
        }
        .modifier(StoryCardAnimatedShadowModifier(palette: palette,
                                                  style: shadowStyle,
                                                  opacity: shadowOpacity,
                                                  animation: readFadeAnimation))
        .if(fillHeight) { view in
            view.frame(maxHeight: .infinity, alignment: .top)
        }
        .accessibilityElement(children: .combine)
        .accessibilityValue(String(format: NBLocalization.text("%1$@, %2$@"),
                                   story.isRead ? NBLocalization.text("Read") : NBLocalization.text("Unread"),
                                   story.isSaved ? NBLocalization.text("Saved") : NBLocalization.text("Unsaved")))
        .if(!story.isClusterStory) { view in
            view
                .accessibilityAction(named: Text(story.isSaved ? NBLocalization.text("Unsave") : NBLocalization.text("Save")), toggleSavedState)
                .accessibilityAction(named: Text(story.isRead ? NBLocalization.text("Mark Unread") : NBLocalization.text("Mark Read")), toggleReadState)
        }
        .modifier(ReaderEntrance(session: cache.motionSession, key: story.hash))
        .if(!story.isClusterStory && (longPressAction == "show_actions" || cache.appDelegate.isMac)) { view in
            view.contextMenu {
                if let controller = cache.appDelegate.feedDetailViewController {
                    RowMenuContent(groups: RowActionMenus.story(story,
                                                                controller: controller,
                                                                source: controller.view,
                                                                dashboard: cache.isDashboard))
                }
            }
        }
        .if(!story.isClusterStory && longPressAction != "show_actions" && !cache.appDelegate.isMac) { view in
            // StoryCardPalette.swift keeps the same shortcut priority as FeedDetailCardView.swift.
            view.highPriorityGesture(LongPressGesture().onEnded { _ in
                RowActionMenus.performStoryShortcut(story, controller: cache.appDelegate.feedDetailViewController)
            })
        }
        .transformAnchorPreference(key: CardKey.self, value: .bounds) {
            $0.append(CardFrame(id: "\(story.id)", frame: reader[$1]))
        }
        .onPreferenceChange(CardKey.self) { frames in
            if !story.isClusterStory,
               interaction.isMarkReadOnScroll,
               !cache.newStoryArrivals.isSettling,
               StoryScrollReadDecision.shouldMarkRead(storyID: "\(story.id)", frames: frames) {
                interaction.read(story: story)
            }
        }
        .onAppear {
            if !story.isClusterStory {
                interaction.visible(story: story)
            }
        }
        .modifier(NewStoryArrivalModifier(arrivals: cache.newStoryArrivals, hash: story.hash))
        .accessibilityIdentifier(accessibilityId)
    }

    private func performSwipeAction(_ action: StoryTitleSwipeAction) {
        switch action {
        case .read: toggleReadState()
        case .save: toggleSavedState()
        case .share: shareStory()
        case .back: cache.appDelegate.showFeedsList(animated: true)
        case .menu: break
        }
    }

    private func toggleReadState() {
        cache.appDelegate.storiesCollection.toggleStoryUnread(story.dictionary)
        let hash = story.hash.isEmpty ? story.id : story.hash
        // StoryCardPalette.swift refreshes the existing Story in place so the read fade starts immediately.
        let refreshed = cache.appDelegate.feedDetailViewController?.refreshVisibleReadState(forStoryHash: hash)
            ?? cache.refreshReadState(forStoryHash: hash)
        if !refreshed {
            cache.appDelegate.feedDetailViewController?.reload()
        }
    }

    private func toggleSavedState() {
        cache.appDelegate.storiesCollection.toggleStorySaved(story.dictionary)
        cache.appDelegate.feedDetailViewController.reload()
    }

    private func shareStory() {
        cache.appDelegate.activeStory = story.dictionary
        cache.appDelegate.showSend(to: cache.appDelegate.feedDetailViewController,
                                   sender: cache.appDelegate.feedDetailViewController.view)
    }
}
