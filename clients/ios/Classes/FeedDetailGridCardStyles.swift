//
//  FeedDetailGridCardStyles.swift
//  NewsBlur
//
//  All 16 independent Grid (`sg_*`) story card presets matching build_grid_magazine_gallery.py (G1–G16)
//  across Light, Sepia, Dark, and OLED Black themes.
//

import SwiftUI
import UIKit

/// Renders a single Grid story card styled according to `StoryGridConfig` (`sg_*`).
struct StyledGridStoryCard: View {
    @ObservedObject var story: Story
    let cache: StoryCache
    let config: StoryGridConfig
    let palette: StoryCardPalette
    let ordinal: Int
    let isCompact: Bool

    private var colors: (primary: UIColor, secondary: UIColor) {
        palette.siteColors(for: story)
    }

    private var isRiver: Bool {
        story.feed?.isRiverOrSocial == true
    }

    private var previewImage: UIImage? {
        guard config.showsImages,
              let image = cache.appDelegate.cachedImage(forStoryHash: story.hash),
              image.isKind(of: UIImage.self) else {
            return nil
        }
        return image
    }

    private var fadeOpacity: Double {
        palette.readOpacity(style: config.readStyle, isRead: story.isRead)
    }

    private var effectiveWeight: String {
        StoryCardFonts.effectiveTitleWeight(config.titleWeight, isRead: story.isRead, readStyle: config.readStyle)
    }

    private var text: StoryCardText {
        let surface: UIColor
        switch config.card {
        case .borderless, .gazette: surface = palette.canvasUI
        case .terminal: surface = palette.softUI
        case .tinted: surface = palette.siteTintUI(colors.primary)
        default: surface = palette.cardUI
        }
        return StoryCardText(palette: palette, background: surface, opacity: config.card == .glass ? 1 : fadeOpacity)
    }

    private var titleColor: Color { text.tone(config.titleColor) }
    private var previewColor: Color { text.tone(config.previewColor) }
    private var metaColor: Color {
        config.card == .glass ? palette.glassTone(config.metaColor) : text.tone(config.metaColor)
    }
    private var overlayTitle: Color { Color(ReaderAppearance.overlayColor(config.titleColor)) }
    private var overlayMeta: Color { Color(ReaderAppearance.overlayColor(config.metaColor)) }
    private var overlayPreview: Color { Color(ReaderAppearance.overlayColor(config.previewColor)) }
    private var fontOffset: CGFloat { cache.settings.fontSize.offset * 0.7 }

    private var baseTitleSize: CGFloat { (isCompact ? 13.0 : 15.0) * config.titleScale + fontOffset }
    private var basePreviewSize: CGFloat { (isCompact ? 11.0 : 12.5) * config.previewScale + fontOffset * 0.6 }
    private var baseSiteSize: CGFloat { (isCompact ? 10.0 : 11.5) * config.metaScale }
    private var baseMetaSize: CGFloat { metadataSize(11) }

    private func metadataSize(_ regular: CGFloat) -> CGFloat {
        StoryCardFonts.bylineSize(isCompact ? 9.8 : regular, choice: config.metaSize)
    }

    private var faviconSize: CGFloat { isCompact ? 12 : 14 }
    private var compactFactor: CGFloat { config.spacingScale }

    private var cardRadius: CGFloat {
        StoryGridLayout.cornerRadius(for: config.card, compact: isCompact)
    }

    private var previewText: String {
        story.shortContent.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var tagText: String {
        config.showTag ? story.firstTag : ""
    }

    private var authorText: String {
        config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : ""
    }

    /// Caps image height vertically on explicit fixed-height cards (e.g. 1-col `Short`) while preserving 100% column width.
    private var imageMaxHeight: CGFloat? {
        config.fixedHeight.map { ($0 * 0.50).rounded(.down) }
    }

    /// Photo-first `G16 Gallery Mat` allows a slightly taller plate cap when an explicit fixed card height is set.
    private var galleryPlateMaxHeight: CGFloat? {
        config.fixedHeight.map { ($0 * 0.62).rounded(.down) }
    }

    private var outerBar: String {
        switch config.card {
        case .gazette, .folio, .terminal, .poster, .cover, .glass, .polaroid: return config.bar
        default: return "none"
        }
    }

    var body: some View {
        if story.isClusterStory {
            StoryCardClusterRow(story: story, palette: palette, cache: cache,
                                isCompact: isCompact, readStyle: config.readStyle)
        } else {
            cardContent
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                .storySelectionRing(selected: story.isSelected, color: colors.primary, cornerRadius: cardRadius)
                .storySiteBar(outerBar, colors: colors)
        }
    }

    @ViewBuilder
    private var cardContent: some View {
        switch config.card {
        case .standard:
            if config.variant == "top-rail" { topRailCard } else { standardCard }
        case .sidecar: sidecarCard
        case .framed:
            if config.variant == "gallery-mat" { galleryCard } else { framedCard }
        case .borderless: borderlessCard
        case .bento: bentoCard
        case .gazette: gazetteCard
        case .folio: folioCard
        case .ledger: ledgerCard
        case .terminal: terminalCard
        case .tinted: tintedCard
        case .poster: posterCard
        case .colorhead: colorheadCard
        case .cover: coverCard
        case .glass: glassCard
        case .polaroid: polaroidCard
        }
    }

    // MARK: - Optional `sg_bar` decoration shared across presets

    @ViewBuilder
    private var topRailBar: some View {
        GeometryReader { geo in
            HStack(spacing: 0) {
                Color(colors.primary).frame(width: geo.size.width * 0.58)
                Color(colors.secondary)
            }
        }
        .frame(height: 3.5)
    }

    private var insetBar: some View {
        Capsule()
            .fill(Color(colors.primary))
            .frame(width: 3)
            .opacity(fadeOpacity)
    }

    private var spineBar: some View {
        Capsule()
            .fill(LinearGradient(colors: [Color(colors.primary), Color(colors.secondary)],
                                 startPoint: .top, endPoint: .bottom))
            .frame(width: isCompact ? 3.5 : 4.5)
            .opacity(fadeOpacity)
    }

    @ViewBuilder
    private func optionalOuterRail(excludedStyle: Bool = false) -> some View {
        if !excludedStyle && config.bar == "rail" {
            topRailBar
        }
    }

    @ViewBuilder
    private func footerAuthorTime(showRule: Bool = false, trailingTag: Bool = false) -> some View {
        let author = authorText
        let time = config.showTime && !trailingTag ? story.dateString : ""
        let tag = trailingTag ? tagText : ""
        if !author.isEmpty || !time.isEmpty || !tag.isEmpty {
            VStack(spacing: 0) {
                if showRule {
                    palette.border.opacity(fadeOpacity).frame(height: 1)
                        .padding(.bottom, (isCompact ? 6 : 8) * compactFactor)
                }
                GridCreditRow(minimumWidth: baseMetaSize * 8 + 12, spacing: 6) {
                    if !author.isEmpty {
                        Text(author)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                } trailing: {
                    if !tag.isEmpty {
                        StoryCardTagPill(text: tag, background: palette.pillBg.opacity(text.opacity), foreground: text.secondary,
                                         fontSize: isCompact ? 8.5 : 9.5)
                    } else if !time.isEmpty {
                        StoryCardDate(story: story)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .foregroundColor(metaColor)
                    }
                }
            }
        }
    }

    // MARK: - G1 Standard (NewsBlur)

    private var standardCard: some View {
        let img = previewImage
        let padH: CGFloat = (isCompact ? 10 : 14) * compactFactor
        let padV: CGFloat = (isCompact ? 9 : 12) * compactFactor
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        return VStack(alignment: .leading, spacing: 0) {
            if config.bar == "rail" {
                topRailBar
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            } else if config.bar != "none" {
                LinearGradient(colors: [Color(colors.primary), Color(colors.secondary)],
                               startPoint: .leading, endPoint: .trailing)
                    .opacity(0.85)
                    .frame(height: 4)
            }
            HStack(alignment: .top, spacing: isCompact ? 7 : 9) {
                if config.bar == "spine" {
                    spineBar
                }
                VStack(alignment: .leading, spacing: (isCompact ? 5 : 7) * compactFactor) {
                    HStack(alignment: .center, spacing: isCompact ? 6 : 8) {
                        if config.bar == "inset" {
                            insetBar
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                             isRiver: isRiver, showSite: config.showSite,
                                             showDot: config.showDot, showTime: false,
                                             showSiteIcon: config.showSiteIcon,
                                             faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                             timeFontSize: baseMetaSize, timeColor: metaColor)
                            Text(story.title)
                                .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                                .foregroundColor(titleColor)
                                .lineSpacing(1.5)
                                .lineLimit(3)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .fixedSize(horizontal: false, vertical: true)

                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular",
                                                      size: img == nil && !isCompact ? basePreviewSize + 0.5 : basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(img == nil ? 2.6 : 2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText, background: palette.pillBg.opacity(fadeOpacity), foreground: text.secondary,
                                         fontSize: isCompact ? 8.5 : 9.5)
                    }

                    Spacer(minLength: 0)
                    footerAuthorTime(showRule: true)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G2 Top Rail (NewsBlur)

    private var topRailCard: some View {
        let img = previewImage
        let padH: CGFloat = (isCompact ? 10 : 14) * compactFactor
        let padV: CGFloat = (isCompact ? 8 : 12) * compactFactor
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let headlineSize = img == nil ? (isCompact ? 13.5 : 17.0) * config.titleScale + fontOffset : baseTitleSize
        return VStack(alignment: .leading, spacing: 0) {
            if config.bar != "none" {
                topRailBar
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.0),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            HStack(alignment: .top, spacing: 8) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                     timeFontSize: baseMetaSize, timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: headlineSize))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.5)
                        .lineLimit(img == nil ? 4 : 3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                    footerAuthorTime(trailingTag: true)
                        .padding(.top, 2)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - Sidecar (NewsBlur · horizontal split card, straight clipped left bar on no-image cards)

    private var sidecarCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 4)
        let radius: CGFloat = 11
        let padH: CGFloat = (isCompact ? 9 : 12) * min(1.3, compactFactor)
        let padV: CGFloat = (isCompact ? 8 : 11) * min(1.3, compactFactor)
        return HStack(alignment: .top, spacing: 0) {
            if let img {
                StoryCardFillImage(image: img, isRead: story.isRead)
                    .frame(width: isCompact ? 68 : 108)
                    .frame(minHeight: isCompact ? 98 : 126, maxHeight: .infinity)
                    .clipped()
            } else {
                // Straight vertical site bar clipped cleanly on the outer rounded corners only (zero inner curve).
                Color(colors.primary)
                    .opacity(fadeOpacity)
                    .frame(width: 4.5)
                    .frame(maxHeight: .infinity)
            }
            VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * min(1.3, compactFactor)) {
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: false,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                 timeFontSize: baseMetaSize, timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: (isCompact ? 12.2 : 14.2) * config.titleScale + fontOffset * 0.7))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.4)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.6 : 12.0) * config.previewScale))
                        .foregroundColor(previewColor)
                        .lineSpacing(1.8)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 2)
                footerAuthorTime(showRule: false)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(minHeight: isCompact ? 102 : 132)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - Color Header (Site color · saturated brand header banner above photo)

    private var colorheadCard: some View {
        let img = previewImage
        let softTint = config.variant != "solid-top"
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 5)
        let padH: CGFloat = (isCompact ? 10 : 14) * min(1.3, compactFactor)
        let padV: CGFloat = (isCompact ? 8 : 11) * min(1.3, compactFactor)
        let headerBg: AnyView = softTint
            ? AnyView(palette.siteTint(colors.primary))
            : AnyView(palette.posterGradient(primary: colors.primary, secondary: colors.secondary))
        return VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 5) {
                StoryCardSiteRow(story: story, text: softTint ? text : text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                 siteWeight: "bold", siteColor: softTint ? text.site(colors.primary) : Color.white.opacity(0.9),
                                 timeFontSize: baseMetaSize, timeColor: softTint ? metaColor : Color.white.opacity(0.84),
                                 lightOnColor: !softTint)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                    .foregroundColor(softTint ? titleColor : .white)
                    .lineSpacing(1.5)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(headerBg)
            .overlay(alignment: .bottom) {
                if softTint { palette.siteTintBorder(colors.primary).frame(height: 1) }
            }

            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }

            VStack(alignment: .leading, spacing: 6) {
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.0)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                footerAuthorTime(showRule: true)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - Polaroid (Picture · instant exhibition print + thick serif caption chin)

    private var polaroidCard: some View {
        let img = previewImage
        let ratio = config.imageAspectRatio(presetDefault: 4.0 / 3.4)
        let titlePt = (isCompact ? 12.6 : 15.0) * config.titleScale + fontOffset * 0.7
        let tiltDegrees: Double = config.variant == "tilted" ? (ordinal % 2 == 0 ? 0.8 : -0.8) : 0
        return VStack(alignment: .leading, spacing: 0) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: 2,
                                    palette: palette, primaryColor: colors.primary, isRead: story.isRead,
                                    maxHeight: galleryPlateMaxHeight)
            }
            VStack(alignment: .leading, spacing: 8) {
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.5)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: isCompact ? 11 : 13,
                                 siteFontSize: metadataSize(10.6),
                                 timeFontSize: metadataSize(9.8),
                                 timeColor: metaColor)
            }
            .padding(.horizontal, 6)
            .padding(.top, 11)
            .padding(.bottom, 6)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .padding(.top, 8)
        .padding(.horizontal, 8)
        .padding(.bottom, 12)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 5, style: .continuous).strokeBorder(palette.borderStrong, lineWidth: 1))
        .rotationEffect(.degrees(tiltDegrees))
    }

    // MARK: - G4 Framed (Plain · concentric outer 16 / pad 8 / inner 8)

    private var framedCard: some View {
        let img = previewImage
        let outerR: CGFloat = isCompact ? 14 : 16
        let pad: CGFloat = isCompact ? 6 : 8
        let innerR: CGFloat = max(4, outerR - pad)
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let titlePt = (isCompact ? 12.8 : 15.5) * config.titleScale + fontOffset
        return VStack(alignment: .leading, spacing: isCompact ? 7 : 10) {
            if config.bar == "rail" {
                topRailBar.clipShape(Capsule())
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                    cornerRadius: innerR, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            HStack(alignment: .top, spacing: 7) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: false,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                     timeFontSize: baseMetaSize, timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.6)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText, background: palette.pillBg.opacity(fadeOpacity),
                                         foreground: text.secondary, fontSize: 8.5)
                    }
                    Spacer(minLength: 0)
                    footerAuthorTime(showRule: false)
                        .padding(.top, 2)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, isCompact ? 4 : 6)
            .padding(.top, img == nil ? (isCompact ? 6 : 10) : 1)
            .padding(.bottom, isCompact ? 4 : 6)
        }
        .padding(pad)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: outerR, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G5 Borderless (Plain · floating photos on canvas + italic quote plate when no image)

    private var borderlessCard: some View {
        let img = previewImage
        let ratio = config.imageAspectRatio(presetDefault: 16.0 / 10.0)
        let pLines = config.previewLineLimit(hasImage: true, compact: isCompact, withImageDefault: 2, noImageDefault: 4)
        let quote = StoryCardFonts.pullQuote(from: previewText.isEmpty ? story.title : previewText)
        return VStack(alignment: .leading, spacing: isCompact ? 6 : 8) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: config.variant == "square" ? 0 : 10,
                                    palette: palette, primaryColor: colors.primary, isRead: story.isRead,
                                    maxHeight: imageMaxHeight)
            } else if config.showsImages, pLines > 0, !previewText.isEmpty {
                StoryCardAspectBox(aspectRatio: ratio, maxHeight: imageMaxHeight) {
                    VStack(alignment: .leading, spacing: 6) {
                        Spacer(minLength: 2)
                        Text("“\(quote)”")
                            .font(StoryCardFonts.serif(weight: "regular", italic: true, size: (isCompact ? 10.2 : 12.5) * config.previewScale))
                            .foregroundColor(text.on(palette.softUI).tone(config.previewColor))
                            .lineSpacing(isCompact ? 1.5 : 2.2)
                            .lineLimit(pLines)
                    }
                    .padding(isCompact ? 9 : 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .background(palette.soft.opacity(fadeOpacity))
                }
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(palette.border.opacity(fadeOpacity), lineWidth: 1))
            }
            HStack(alignment: .top, spacing: 6) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: 4) {
                    if config.bar == "rail" {
                        topRailBar.opacity(fadeOpacity).clipShape(Capsule()).padding(.bottom, 2)
                    }
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                     timeFontSize: baseMetaSize, timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.4)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if (img != nil || !config.showsImages), pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.6 : 12.0) * config.previewScale))
                            .foregroundColor(previewColor)
                            .lineSpacing(1.8)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    footerAuthorTime(trailingTag: true)
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, 1)
        }
    }

    // MARK: - G6 Bento Tile (Plain · top-right square thumb for mixed RSS density)

    private var bentoCard: some View {
        let img = previewImage
        let thumbSide: CGFloat = isCompact ? 46 : 68
        let thumbRadius: CGFloat = isCompact ? 7 : 9
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 3, noImageDefault: 5)
        let radius: CGFloat = isCompact ? 12 : 14
        return VStack(alignment: .leading, spacing: (isCompact ? 7 : 10) * compactFactor) {
            if config.bar == "rail" {
                topRailBar.opacity(fadeOpacity).clipShape(Capsule())
            }
            HStack(alignment: .top, spacing: isCompact ? 7 : 10) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                let heading = VStack(alignment: .leading, spacing: 5) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: false,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                     timeFontSize: baseMetaSize, timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight,
                                                  size: (isCompact ? 12.5 : 15.0) * config.titleScale + fontOffset))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.4)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if let img {
                    let thumbnail = Image(uiImage: img)
                        .resizable()
                        .scaledToFill()
                        .frame(width: thumbSide, height: thumbSide)
                        .saturation(story.isRead ? 0.72 : 1.0)
                        .clipped()
                        .clipShape(RoundedRectangle(cornerRadius: thumbRadius, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: thumbRadius, style: .continuous).strokeBorder(palette.imgOutline, lineWidth: 1))
                        .opacity(fadeOpacity)
                    ViewThatFits(in: .horizontal) {
                        HStack(alignment: .top, spacing: isCompact ? 7 : 10) {
                            if config.variant == "left-thumb" { thumbnail }
                            heading
                            if config.variant != "left-thumb" { thumbnail }
                        }
                        .frame(idealWidth: thumbSide + 90)
                        VStack(alignment: .leading, spacing: 5) {
                            heading
                            thumbnail
                        }
                    }
                } else {
                    heading
                }
            }
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.0)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !tagText.isEmpty {
                StoryCardTagPill(text: tagText, background: palette.pillBg.opacity(fadeOpacity),
                                 foreground: text.secondary, fontSize: 8.5)
            }
            Spacer(minLength: 0)
            footerAuthorTime(showRule: false)
                .padding(.top, 2)
        }
        .padding((isCompact ? 10 : 14) * compactFactor)
        .frame(minHeight: isCompact ? 142 : 176, alignment: .topLeading)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G7 Gazette (Print · Chronicle serif + double top rule)

    private func gazetteLabel(_ label: String) -> some View {
        Text(label.uppercased())
            .font(StoryCardFonts.sans(weight: "bold", size: metadataSize(10.0)))
            .kerning(isCompact ? 0.35 : 0.85)
            .foregroundColor(metaColor)
            .lineLimit(1)
            .truncationMode(.tail)
    }

    private func gazetteHeading(_ label: String) -> some View {
        let showIcon = config.showSiteIcon && story.feed != nil
        return HStack(spacing: isCompact ? 3 : 5) {
            if showIcon {
                StoryCardFavicon(story: story, primaryColor: colors.primary, size: isCompact ? 11 : 13)
                    .opacity(fadeOpacity)
            }
            if !label.isEmpty {
                gazetteLabel(label)
            }
            Spacer(minLength: isCompact ? 0 : 4)
            if config.showDot {
                StoryCardUnreadDot(story: story, palette: palette, size: 6)
            }
            if config.showTime && !story.dateString.isEmpty {
                StoryCardDate(story: story)
                    .font(StoryCardFonts.sans(weight: "semibold", size: metadataSize(9.8)))
                    .foregroundColor(metaColor)
            }
        }
    }

    private var gazetteCard: some View {
        let img = previewImage
        let fixedHeight = config.fixedHeight != nil
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 7)
        let titlePt = (isCompact ? 13.0 : 16.5) * config.titleScale + fontOffset
        let showIcon = config.showSiteIcon && story.feed != nil
        let site = isRiver && config.showSite ? (story.feed?.name ?? "") : ""
        let tag = tagText
        let hasDot = config.showDot && story.isReadAvailable && !story.isRead
        let hasHeading = showIcon || !site.isEmpty || !tag.isEmpty || hasDot || (config.showTime && !story.dateString.isEmpty)
        return VStack(alignment: .leading, spacing: 0) {
            // Double top hairline rule (`border-top: 3px double`)
            VStack(spacing: 1.5) {
                palette.ruleStrong.frame(height: 1)
                palette.ruleStrong.frame(height: 1)
            }
            .padding(.bottom, isCompact ? 7 : 10)

            VStack(alignment: .leading, spacing: (isCompact ? 6 : 8) * compactFactor) {
                if hasHeading {
                    if !site.isEmpty && !tag.isEmpty {
                        // FeedDetailGridCardStyles.swift keeps the date beside the site when the tag needs its own line.
                        ViewThatFits(in: .horizontal) {
                            gazetteHeading("\(site) · \(tag)")
                            VStack(alignment: .leading, spacing: 2) {
                                gazetteHeading(site)
                                gazetteLabel(tag)
                            }
                        }
                    } else {
                        gazetteHeading(site.isEmpty ? tag : site)
                    }
                }
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.5)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: !fixedHeight)
                if let img {
                    StoryCardImagePlate(image: img,
                                        aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                        cornerRadius: 2, palette: palette, primaryColor: colors.primary,
                                        isRead: story.isRead, maxHeight: imageMaxHeight,
                                        fitsAvailableHeight: fixedHeight)
                        .opacity(fadeOpacity)
                }
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.serif(weight: "regular", size: (isCompact ? 10.8 : 12.2) * config.previewScale))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.4)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: !fixedHeight)
                }
                // FeedDetailGridCardStyles.swift gives the photo its space before the byline spacer.
                Spacer(minLength: 0)
                    .layoutPriority(fixedHeight ? -1 : 0)
                let byline = config.showAuthor ? StoryCardFonts.byAuthor(story.author) : ""
                if !byline.isEmpty || story.isSaved || story.isShared {
                    HStack(spacing: 6) {
                        if !byline.isEmpty {
                            Text(byline)
                                .font(StoryCardFonts.serif(weight: "regular", italic: true, size: metadataSize(10.5)))
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        Spacer(minLength: 4)
                        StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                            .opacity(fadeOpacity)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.bottom, isCompact ? 9 : 12)

            palette.rule.frame(height: 1)
        }
        .if(config.variant == "boxed") { view in
            view
                .padding(isCompact ? 9 : 12)
                .background(palette.card)
                .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 6, style: .continuous).strokeBorder(palette.borderStrong, lineWidth: 1))
        }
    }

    // MARK: - G8 Folio (Print · Swiss zero-gap shared hairline table + numerals)

    private var folioCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let showIcon = config.showSiteIcon && story.feed != nil
        let kicker = (isRiver && config.showSite) ? (story.feed?.name ?? "") : ""
        let compactPair = isCompact && !authorText.isEmpty && !tagText.isEmpty
        return VStack(alignment: .leading, spacing: (isCompact ? 6 : 9) * compactFactor) {
            VStack(spacing: 0) {
                HStack(alignment: .center, spacing: 6) {
                    Text(String(format: "%02d", ordinal))
                        .font(StoryCardFonts.mono(bold: true, size: isCompact ? 14 : 18))
                        .monospacedDigit()
                        .foregroundColor(config.variant == "tinted-num" ? text.site(colors.primary) : text.tone("lighter"))
                    Spacer(minLength: 4)
                    if showIcon || !kicker.isEmpty {
                        HStack(spacing: isCompact ? 3 : 5) {
                            if showIcon {
                                StoryCardFavicon(story: story, primaryColor: colors.primary, size: isCompact ? 11 : 13)
                                    .opacity(fadeOpacity)
                            }
                            if !kicker.isEmpty {
                                Text(kicker.uppercased())
                                    .font(StoryCardFonts.sans(weight: "bold", size: metadataSize(9.5)))
                                    .kerning(0.75)
                                    .foregroundColor(text.site(colors.primary))
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                            }
                        }
                    }
                }
                .padding(.bottom, 5)
                palette.rule.opacity(fadeOpacity).frame(height: 1)
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 4.0 / 2.7),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
                    .opacity(fadeOpacity)
            }
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                .kerning(-0.2)
                .foregroundColor(titleColor)
                .lineSpacing(1.4)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.6 : 11.8) * config.previewScale))
                    .foregroundColor(previewColor)
                    .lineSpacing(1.8)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            GridCreditRow(minimumWidth: baseMetaSize * 9 + 30,
                          spacing: compactPair ? 3 : 5, gap: compactPair ? 0 : 4) {
                if !authorText.isEmpty {
                    Text(authorText)
                        .allowsTightening(true)
                        .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                }
                if !tagText.isEmpty {
                    Text(tagText.uppercased())
                        .font(StoryCardFonts.mono(size: metadataSize(10.0)))
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 9)
                    .opacity(fadeOpacity)
            } trailing: {
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6)
                }
                if config.showTime && !story.clockString.isEmpty {
                    Text(story.clockString)
                        .font(StoryCardFonts.mono(size: metadataSize(10.0)))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(isCompact ? 9 : 14)
        .background(palette.card)
        .overlay(alignment: .trailing) { palette.ruleStrong.frame(width: 1) }
        .overlay(alignment: .bottom) { palette.ruleStrong.frame(height: 1) }
    }

    // MARK: - G9 Ledger (Print · ruled bands, bottom-anchored photo so headlines align horizontally)

    private var ledgerCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 7)
        let hasLedgerBand = (config.showSiteIcon && story.feed != nil)
            || (isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty)
            || (config.showDot && story.isReadAvailable && !story.isRead)
            || story.isSaved || story.isShared
            || (config.showTime && !story.dateString.isEmpty)
        return VStack(alignment: .leading, spacing: 0) {
            optionalOuterRail()
            if hasLedgerBand {
                StoryCardSiteRow(story: story, text: text.on(palette.softUI), primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                 timeFontSize: baseMetaSize, timeColor: text.on(palette.softUI).tone(config.metaColor))
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, isCompact ? 8 : 12)
                    .padding(.vertical, isCompact ? 6 : 8)
                    .background((config.variant == "tinted-band" ? palette.siteTint(colors.primary) : palette.soft).opacity(fadeOpacity))
                    .overlay(alignment: .bottom) { palette.border.opacity(fadeOpacity).frame(height: 1) }
            }

            HStack(alignment: .top, spacing: 7) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.5)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if config.showAuthor && !story.author.isEmpty {
                        Text(story.author)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText, background: palette.pillBg.opacity(fadeOpacity),
                                         foreground: text.secondary, fontSize: 8.5)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, isCompact ? 8 : 12)
            .padding(.top, isCompact ? 8 : 11)
            .padding(.bottom, isCompact ? 8 : 12)

            Spacer(minLength: 0)

            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.0),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, topBorderOnly: true, maxHeight: imageMaxHeight)
            }
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(palette.borderStrong, lineWidth: 1))
    }

    // MARK: - G10 Terminal (Print · dashed hairline wire-service card)

    private var terminalCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let showIcon = config.showSiteIcon && story.feed != nil
        let termTag = tagText.isEmpty ? (isRiver && config.showSite ? (story.feed?.name ?? "") : "") : tagText
        let domainText = (isRiver && config.showSite) ? story.domain : ""
        let authorText = config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : ""
        return VStack(alignment: .leading, spacing: (isCompact ? 6 : 8) * compactFactor) {
            GridCreditRow(minimumWidth: metadataSize(10) * 7 + 32, spacing: 4) {
                if showIcon {
                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: isCompact ? 11 : 12)
                        .opacity(fadeOpacity)
                }
                if !termTag.isEmpty {
                    Text("[\(termTag.uppercased())]")
                        .font(StoryCardFonts.mono(bold: true, size: metadataSize(10.0)))
                        .foregroundColor(text.site(colors.primary))
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 8.8)
                    .opacity(fadeOpacity)
            } trailing: {
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6)
                }
                if config.showTime && !story.clockString.isEmpty {
                    Text(story.clockString)
                        .font(StoryCardFonts.mono(size: metadataSize(10.0)))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight,
                                          size: (isCompact ? 12.2 : 14.0) * config.titleScale + fontOffset * 0.7))
                .foregroundColor(titleColor)
                .lineSpacing(1.4)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.0),
                                    cornerRadius: 2, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, mutedWireStyle: true, maxHeight: imageMaxHeight)
                    .opacity(fadeOpacity)
            }
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.4 : 11.8) * config.previewScale))
                    .foregroundColor(previewColor)
                    .lineSpacing(1.8)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            if !domainText.isEmpty || !authorText.isEmpty {
                VStack(spacing: 5) {
                    DashedRuleLine(color: palette.rule.opacity(fadeOpacity))
                    HStack(spacing: 6) {
                        if !domainText.isEmpty {
                            Text(domainText)
                                .font(StoryCardFonts.mono(size: metadataSize(9.8)))
                                .foregroundColor(text.tone("lighter"))
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        Spacer(minLength: 4)
                        if !authorText.isEmpty {
                            Text(authorText)
                                .font(StoryCardFonts.mono(size: metadataSize(9.8)))
                                .foregroundColor(text.tone("lighter"))
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(isCompact ? 8 : 12)
        .background(palette.soft)
        .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .stroke(palette.ruleStrong, style: StrokeStyle(lineWidth: 1, dash: config.variant == "solid" ? [] : [4, 3]))
        )
    }

    // MARK: - G11 Tinted (Site color · soft hue wash + tinted hairline + concentric 14/8/7)

    private var tintedCard: some View {
        let img = previewImage
        let outerR: CGFloat = isCompact ? 12 : 14
        let pad: CGFloat = isCompact ? 6 : 8
        let innerR: CGFloat = isCompact ? 6 : 7
        let ink = text.site(colors.primary)
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        return VStack(alignment: .leading, spacing: isCompact ? 6 : 9) {
            if config.bar == "rail" {
                topRailBar.clipShape(Capsule())
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                    cornerRadius: innerR, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            HStack(alignment: .top, spacing: 7) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: faviconSize, siteFontSize: baseSiteSize,
                                     siteWeight: "bold", siteColor: ink,
                                     timeFontSize: baseMetaSize, timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: baseTitleSize))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.5)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                    let author = config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : ""
                    if !author.isEmpty || !tagText.isEmpty {
                        GridCreditRow(minimumWidth: baseMetaSize * 8 + 12, spacing: 6) {
                            if !author.isEmpty {
                                Text(author)
                                    .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                    .foregroundColor(metaColor)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                            }
                        } trailing: {
                            if !tagText.isEmpty {
                                Text(tagText)
                                    .font(StoryCardFonts.sans(weight: "medium", size: baseMetaSize))
                                    .foregroundColor(ink)
                                    .lineLimit(1)
                            }
                        }
                        .padding(.top, 2)
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, isCompact ? 4 : 6)
            .padding(.bottom, isCompact ? 4 : 6)
            .padding(.top, img == nil ? 6 : 1)
        }
        .padding(pad)
        .background(palette.siteTint(colors.primary))
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: outerR, style: .continuous)
                .strokeBorder(config.variant == "accent-border" ? Color(colors.primary).opacity(0.65) : palette.siteTintBorder(colors.primary),
                              lineWidth: config.variant == "accent-border" ? 1.5 : 1)
        )
    }

    // MARK: - G12 Spine (Site color · 4.5pt vertical gradient book spine + tinted site chip)

    private var spineCard: some View {
        let img = previewImage
        let ink = text.on(palette.siteTintUI(colors.primary)).site(colors.primary)
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let headlineSize = img == nil ? (isCompact ? 13.5 : 17.0) * config.titleScale + fontOffset : baseTitleSize
        return VStack(alignment: .leading, spacing: 0) {
            if config.bar == "rail" {
                topRailBar
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.5),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            HStack(alignment: .top, spacing: isCompact ? 7 : 10) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    let showSpineIcon = config.showSiteIcon && story.feed != nil
                    let showSpineName = isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty
                    if showSpineIcon || showSpineName {
                        HStack(spacing: 5) {
                            if showSpineIcon {
                                StoryCardFavicon(story: story, primaryColor: colors.primary, size: faviconSize)
                                    .opacity(fadeOpacity)
                            }
                            if showSpineName {
                                Text(story.feed?.name ?? "")
                                    .font(StoryCardFonts.sans(weight: "semibold", size: metadataSize(10.5)))
                                    .foregroundColor(ink)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                            }
                        }
                        .padding(.leading, showSpineName ? (showSpineIcon ? 4 : 7) : 3)
                        .padding(.trailing, showSpineName ? 7 : 3)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(palette.siteTint(colors.primary).opacity(fadeOpacity)))
                        .overlay(Capsule().strokeBorder(palette.siteTintBorder(colors.primary).opacity(fadeOpacity), lineWidth: 1))
                    }
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: headlineSize))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.5)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                            .foregroundColor(previewColor)
                            .lineSpacing(2.0)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText, background: palette.pillBg,
                                         foreground: text.secondary, fontSize: 8.5)
                    }
                    Spacer(minLength: 0)
                    GridCreditRow(minimumWidth: baseMetaSize * 8 + 36) {
                        if config.showDot {
                            StoryCardUnreadDot(story: story, palette: palette, size: 6.5)
                        }
                        StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                            .opacity(fadeOpacity)
                        if config.showAuthor && !story.author.isEmpty {
                            Text(story.author)
                                .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                    } trailing: {
                        if config.showTime && !story.dateString.isEmpty {
                            StoryCardDate(story: story)
                                .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                .foregroundColor(metaColor)
                        }
                    }
                    .padding(.top, 2)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.leading, isCompact ? 7 : 10)
            .padding(.trailing, isCompact ? 9 : 14)
            .padding(.vertical, (isCompact ? 9 : 12) * compactFactor)
        }
        .background {
            if img == nil {
                palette.spineNoImageBackground(primary: colors.primary)
            } else {
                palette.card
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G13 Poster Block (Site color · saturated masthead strip + full color no-image card)

    private var posterCard: some View {
        let img = previewImage
        let isColorPoster = img == nil || config.variant == "full-poster"
        let pLines = config.previewLineLimit(hasImage: !isColorPoster, compact: isCompact, withImageDefault: 2, noImageDefault: 4)
        let titlePt = isColorPoster
            ? (isCompact ? 14.0 : 18.0) * config.titleScale + fontOffset
            : baseTitleSize
        let mastLabel = (isRiver && config.showSite) ? (story.feed?.name ?? "") : ""
        return VStack(alignment: .leading, spacing: 0) {
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.5),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                if !tagText.isEmpty {
                    StoryCardTagPill(text: tagText,
                                     background: isColorPoster ? Color.white.opacity(0.18) : palette.pillBg,
                                     foreground: isColorPoster ? .white : text.secondary,
                                     fontSize: isCompact ? 8.5 : 9.5)
                        .padding(.bottom, 2)
                }
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(isColorPoster ? overlayTitle : titleColor)
                    .lineSpacing(1.5)
                    .lineLimit(isColorPoster ? 4 : 3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                        .foregroundColor(isColorPoster ? overlayPreview : previewColor)
                        .lineSpacing(2.0)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if config.showAuthor && !story.author.isEmpty {
                    Text(story.author)
                        .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                        .foregroundColor(isColorPoster ? overlayMeta : metaColor)
                        .lineLimit(1)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.horizontal, isCompact ? 10 : 14)
            .padding(.vertical, (isCompact ? 9 : 12) * compactFactor)

            GridCreditRow(minimumWidth: metadataSize(10.5) * 8 + 36) {
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6.5, lightOnColor: true)
                }
                if config.showSiteIcon && story.feed != nil {
                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: isCompact ? 12 : 14)
                        .opacity(fadeOpacity)
                }
                if !mastLabel.isEmpty {
                    Text(mastLabel)
                        .font(StoryCardFonts.sans(weight: "semibold", size: metadataSize(10.5)))
                        .foregroundColor(.white)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 9, lightOnDark: true)
            } trailing: {
                if config.showTime && !story.dateString.isEmpty {
                    StoryCardDate(story: story)
                        .font(StoryCardFonts.sans(weight: "medium", size: metadataSize(10.2)))
                        .foregroundColor(overlayMeta)
                }
            }
            .padding(.horizontal, isCompact ? 9 : 14)
            .padding(.vertical, isCompact ? 5.5 : 7.5)
            .background(isColorPoster ? Color.black.opacity(0.24) : palette.mastheadFill(colors.primary))
        }
        .background {
            if isColorPoster {
                palette.posterGradient(primary: colors.primary, secondary: colors.secondary)
                    .overlay(Color(palette.coverReadShade(style: config.readStyle, isRead: story.isRead)))
            } else {
                palette.card
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G14 Cover (Picture · full-bleed dark gradient scrim + frosted top site pill)

    private var coverCard: some View {
        let img = previewImage
        let padH: CGFloat = isCompact ? 9 : 13
        let padV: CGFloat = isCompact ? 8 : 12
        let titlePt = (isCompact ? 12.6 : 16.0) * config.titleScale + fontOffset
        let showBodyPreview = config.showsPreview && !previewText.isEmpty
        let author = authorText
        let showsTime = config.showTime && !story.dateString.isEmpty
        let cardSurface = ZStack {
            palette.coverGradient(primary: colors.primary)
            if let img {
                StoryCardFillImage(image: img, isRead: story.isRead)
                if config.variant == "duotone" {
                    Color(colors.primary).opacity(0.45)
                }
            }
            Color(palette.coverReadShade(style: config.readStyle, isRead: story.isRead))
            LinearGradient(
                stops: [
                    .init(color: Color.black.opacity(0.30), location: 0.0),
                    .init(color: .clear, location: 0.34),
                ],
                startPoint: .top,
                endPoint: .bottom
            )
            VStack(alignment: .leading, spacing: 0) {
                GridCreditRow(minimumWidth: metadataSize(10.5) * 8 + 36,
                              spacing: isCompact ? 3 : 6, gap: 0) {
                    let showCoverIcon = config.showSiteIcon && story.feed != nil
                    let showCoverName = isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty
                    if showCoverIcon || showCoverName {
                        HStack(spacing: isCompact ? 3 : 5) {
                            if showCoverIcon {
                                StoryCardFavicon(story: story, primaryColor: colors.primary, size: faviconSize)
                            }
                            if showCoverName {
                                Text(story.feed?.name ?? "")
                                    .font(StoryCardFonts.sans(weight: "semibold", size: metadataSize(10.5)))
                                    .foregroundColor(.white)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                                    .allowsTightening(true)
                                    .minimumScaleFactor(0.85)
                            }
                        }
                        .padding(.leading, showCoverName ? (showCoverIcon ? (isCompact ? 3 : 4) : (isCompact ? 6 : 8)) : (isCompact ? 3 : 4))
                        .padding(.trailing, showCoverName ? (isCompact ? 6 : 8) : (isCompact ? 3 : 4))
                        .padding(.vertical, showCoverName ? (isCompact ? 2 : 3) : (isCompact ? 3 : 4))
                        .background(
                            Capsule()
                                .fill(Color(StoryCardPalette.rgb(0x0F0F12, alpha: 0.62)))
                                .background(.ultraThinMaterial, in: Capsule())
                        )
                        .overlay(Capsule().strokeBorder(Color.white.opacity(0.18), lineWidth: 1))
                    }
                } trailing: {
                    if config.showDot {
                        StoryCardUnreadDot(story: story, palette: palette, size: 7, lightOnColor: true)
                    }
                    StoryCardSavedBadges(story: story, palette: palette, size: 10, lightOnDark: true)
                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText,
                                         background: Color(StoryCardPalette.rgb(0x0F0F12, alpha: 0.62)),
                                         foreground: .white,
                                         border: Color.white.opacity(0.18),
                                         fontSize: isCompact ? 8 : 9)
                    }
                }
                .padding(.horizontal, padH)
                .padding(.top, padV)

                Spacer(minLength: 8)

                VStack(alignment: .leading, spacing: isCompact ? 3.5 : 5) {
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                        .foregroundColor(overlayTitle)
                        .lineSpacing(1.2)
                        .lineLimit(3)
                        .shadow(color: Color.black.opacity(0.38), radius: 4, x: 0, y: 1)
                        .fixedSize(horizontal: false, vertical: true)
                    if showBodyPreview {
                        let lines = config.previewLineLimit(hasImage: true, compact: isCompact)
                        if lines > 0 {
                            Text(previewText)
                                .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.2 : 12.0) * config.previewScale))
                                .foregroundColor(overlayPreview)
                                .lineSpacing(1.5)
                                .lineLimit(lines)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if !author.isEmpty || showsTime {
                        GridCreditRow(minimumWidth: metadataSize(10.5) * 8 + 12, spacing: 3,
                                      inlineDot: !author.isEmpty && showsTime) {
                            if !author.isEmpty { Text(author).lineLimit(1) }
                        } trailing: {
                            if showsTime { StoryCardDate(story: story) }
                        }
                        .font(StoryCardFonts.sans(weight: "regular", size: metadataSize(10.5)))
                        .foregroundColor(overlayMeta)
                    }
                }
                .padding(.horizontal, padH)
                .padding(.bottom, padV)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(StoryCardCoverFade())
            }
        }
        return Group {
            if config.fixedHeight != nil {
                cardSurface
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                StoryCardAspectBox(aspectRatio: 4.0 / 4.6, fitsContentHeight: true) {
                    cardSurface
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).strokeBorder(Color.white.opacity(0.14), lineWidth: 1))
    }

    // MARK: - G15 Split Glass (Picture · translucent concentric frosted bottom drawer)

    private var glassCard: some View {
        let img = previewImage
        let drawerMargin: CGFloat = isCompact ? 5 : 7
        let drawerRadius: CGFloat = 10
        let quote = StoryCardFonts.pullQuote(from: previewText.isEmpty ? story.title : previewText)
        let titlePt = (isCompact ? 11.8 : 14.0) * config.titleScale + fontOffset * 0.7
        let pLines = config.previewLineLimit(hasImage: true, compact: isCompact)
        let cardSurface = ZStack(alignment: .bottom) {
            palette.glassNoImageGradient(primary: colors.primary, secondary: colors.secondary)
            if let img {
                StoryCardFillImage(image: img, isRead: story.isRead, readSaturation: 0.5)
            }
            Color(palette.coverReadShade(style: config.readStyle, isRead: story.isRead))
            VStack(alignment: .leading, spacing: 0) {
                if img == nil, pLines > 0, !previewText.isEmpty {
                    Text("“\(quote)”")
                        .font(StoryCardFonts.serif(weight: "regular", italic: true, size: (isCompact ? 9.8 : 13.0) * config.previewScale))
                        .foregroundColor(palette.glassTone(config.previewColor, overGradient: true))
                        .lineSpacing(isCompact ? 1.5 : 2.3)
                        .lineLimit(pLines)
                        .truncationMode(.tail)
                        .padding(.horizontal, isCompact ? 9 : 14)
                        .padding(.top, isCompact ? 9 : 15)
                        .padding(.bottom, isCompact ? 4 : 6)
                }
                Spacer(minLength: 4)
                VStack(alignment: .leading, spacing: isCompact ? 3 : 4.5) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: isCompact ? 11 : 13,
                                     siteFontSize: metadataSize(10.5),
                                     siteColor: palette.glassTone(config.metaColor),
                                     timeFontSize: metadataSize(10.0),
                                     timeColor: palette.glassTone(config.metaColor),
                                     lightOnColor: config.variant == "dark-glass")
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                        .foregroundColor(palette.glassTone(config.titleColor))
                        .lineSpacing(1.2)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if img != nil, pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 9.8 : 11.0) * config.previewScale))
                            .foregroundColor(palette.glassTone(config.previewColor))
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    footerAuthorTime(trailingTag: true)
                }
                .padding(.horizontal, isCompact ? 8 : 12)
                .padding(.vertical, isCompact ? 7 : 10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    ZStack {
                        RoundedRectangle(cornerRadius: drawerRadius, style: .continuous)
                            .fill(.ultraThinMaterial)
                        RoundedRectangle(cornerRadius: drawerRadius, style: .continuous)
                            .fill(config.variant == "dark-glass" ? Color(StoryCardPalette.rgb(0x101014, alpha: 0.78)) : palette.glassBg)
                    }
                )
                .overlay(
                    RoundedRectangle(cornerRadius: drawerRadius, style: .continuous)
                        .strokeBorder(palette.glassBorder, lineWidth: 1)
                )
                .padding(drawerMargin)
            }
        }
        return Group {
            if config.fixedHeight != nil {
                cardSurface
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                StoryCardAspectBox(aspectRatio: 4.0 / 4.7, fitsContentHeight: true) {
                    cardSurface
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G16 Gallery Mat (Picture · photo-first exhibition mat frame)

    private var galleryCard: some View {
        let img = previewImage
        let outerR: CGFloat = isCompact ? 12 : 14
        let padSide: CGFloat = isCompact ? 5 : 7
        let innerR: CGFloat = isCompact ? 7 : 8
        let ratio = config.imageAspectRatio(presetDefault: 4.0 / 3.2)
        let titlePt = (isCompact ? 11.8 : 13.8) * config.titleScale + fontOffset * 0.7
        let lines = config.previewLineLimit(hasImage: true, compact: isCompact)
        return VStack(alignment: .leading, spacing: isCompact ? 6 : 9) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: innerR,
                                    palette: palette, primaryColor: colors.primary, isRead: story.isRead,
                                    maxHeight: galleryPlateMaxHeight)
            } else if config.showsImages, lines > 0, !previewText.isEmpty {
                let tint = palette.siteTintUI(colors.primary)
                let background = ReaderAppearance.mix(palette.cardUI, tint, amount: CGFloat(fadeOpacity))
                StoryCardAspectBox(aspectRatio: ratio, maxHeight: galleryPlateMaxHeight) {
                    Text(previewText)
                        .font(StoryCardFonts.serif(weight: "regular", size: (isCompact ? 10.0 : 12.4) * config.previewScale))
                        .foregroundColor(text.on(background).tone(config.previewColor))
                        .lineSpacing(isCompact ? 1.5 : 2.3)
                        .lineLimit(lines)
                        .padding(isCompact ? 8 : 14)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                        .background(Color(background))
                }
                .clipShape(RoundedRectangle(cornerRadius: innerR, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: innerR, style: .continuous)
                        .strokeBorder(palette.siteTintBorder(colors.primary).opacity(fadeOpacity), lineWidth: 1)
                )
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.2)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
                if (img != nil || !config.showsImages), lines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.0 : 11.2) * config.previewScale))
                        .foregroundColor(previewColor)
                        .lineLimit(lines)
                }
                footerAuthorTime(trailingTag: true)
                Spacer(minLength: 0)
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: isCompact ? 11 : 13,
                                 siteFontSize: metadataSize(10.8),
                                 timeFontSize: metadataSize(10.2),
                                 timeColor: metaColor)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.horizontal, isCompact ? 4 : 5)
        }
        .padding(.top, padSide)
        .padding(.horizontal, padSide)
        .padding(.bottom, isCompact ? 8 : 11)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: outerR, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }
}

/// FeedDetailGridCardStyles.swift keeps short credits inline. For longer labels, reserve enough
/// width for both labels and any badges before allowing truncation, then use two lines if needed.
private struct GridCreditRow<Leading: View, Trailing: View>: View {
    let minimumWidth: CGFloat
    var spacing: CGFloat = 5
    var gap: CGFloat = 4
    var inlineDot: Bool?
    @ViewBuilder var leading: () -> Leading
    @ViewBuilder var trailing: () -> Trailing

    private var singleLine: some View {
        HStack(spacing: spacing) {
            leading()
            if let inlineDot {
                if inlineDot { Text("·") }
            } else {
                Spacer(minLength: gap)
            }
            trailing()
        }
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            singleLine
            singleLine.frame(minWidth: minimumWidth, idealWidth: minimumWidth, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 2) { leading() }
                HStack(spacing: 2) { trailing() }
            }
        }
    }
}

private struct DashedRuleLine: View {
    let color: Color

    var body: some View {
        GeometryReader { proxy in
            Path { path in
                path.move(to: CGPoint(x: 0, y: 0.5))
                path.addLine(to: CGPoint(x: proxy.size.width, y: 0.5))
            }
            .stroke(color, style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        }
        .frame(height: 1)
    }
}
