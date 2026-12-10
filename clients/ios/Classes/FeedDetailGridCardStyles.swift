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

    private var titleColor: Color {
        if story.isRead && config.readStyle == "weight" {
            return palette.textSec
        }
        return palette.tone(config.titleColor)
    }

    private var metaColor: Color { palette.tone(config.metaColor) }
    private var previewColor: Color { palette.tone(config.previewColor) }
    private var fontOffset: CGFloat { cache.settings.fontSize.offset * 0.7 }

    private var baseTitleSize: CGFloat { (isCompact ? 13.0 : 15.0) * config.titleScale + fontOffset }
    private var basePreviewSize: CGFloat { (isCompact ? 11.0 : 12.5) * config.previewScale + fontOffset * 0.6 }
    private var baseSiteSize: CGFloat { (isCompact ? 10.0 : 11.5) * config.metaScale }
    private var baseMetaSize: CGFloat { (isCompact ? 9.8 : 11.0) * config.metaScale }
    private var faviconSize: CGFloat { isCompact ? 12 : 14 }
    private var compactFactor: CGFloat { config.isCompactSpacing ? 0.78 : 1.0 }

    private var cardRadius: CGFloat {
        StoryGridLayout.cornerRadius(for: config.card, compact: isCompact)
    }

    private var previewText: String {
        story.shortContent.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var tagText: String {
        config.showTag ? story.firstTag : ""
    }

    /// Caps image height vertically on explicit fixed-height cards (e.g. 1-col `Short`) while preserving 100% column width.
    private var imageMaxHeight: CGFloat? {
        config.fixedHeight.map { ($0 * 0.50).rounded(.down) }
    }

    /// Photo-first `G16 Gallery Mat` allows a slightly taller plate cap when an explicit fixed card height is set.
    private var galleryPlateMaxHeight: CGFloat? {
        config.fixedHeight.map { ($0 * 0.62).rounded(.down) }
    }

    var body: some View {
        if story.isClusterStory {
            StoryCardClusterRow(story: story, palette: palette, cache: cache, isCompact: isCompact)
        } else {
            cardContent
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                .storySelectionRing(selected: story.isSelected, color: colors.primary, cornerRadius: cardRadius)
        }
    }

    @ViewBuilder
    private var cardContent: some View {
        switch config.card {
        case .standard: standardCard
        case .topRail: topRailCard
        case .compact: compactCard
        case .framed: framedCard
        case .borderless: borderlessCard
        case .bento: bentoCard
        case .gazette: gazetteCard
        case .folio: folioCard
        case .ledger: ledgerCard
        case .terminal: terminalCard
        case .tinted: tintedCard
        case .spine: spineCard
        case .poster: posterCard
        case .cover: coverCard
        case .glass: glassCard
        case .gallery: galleryCard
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
    }

    private var spineBar: some View {
        Capsule()
            .fill(LinearGradient(colors: [Color(colors.primary), Color(colors.secondary)],
                                 startPoint: .top, endPoint: .bottom))
            .frame(width: isCompact ? 3.5 : 4.5)
    }

    @ViewBuilder
    private func optionalOuterRail(excludedStyle: Bool = false) -> some View {
        if !excludedStyle && config.bar == "rail" {
            topRailBar
        }
    }

    @ViewBuilder
    private func footerAuthorTime(showRule: Bool = false, trailingTag: Bool = false) -> some View {
        let author = config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : ""
        let time = config.showTime ? story.dateString : ""
        let tag = trailingTag ? tagText : ""
        if !author.isEmpty || !time.isEmpty || !tag.isEmpty {
            VStack(spacing: 0) {
                if showRule {
                    palette.border.frame(height: 1)
                        .padding(.bottom, (isCompact ? 6 : 8) * compactFactor)
                }
                HStack(spacing: 6) {
                    if !author.isEmpty {
                        Text(author)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    Spacer(minLength: 4)
                    if !tag.isEmpty {
                        StoryCardTagPill(text: tag, background: palette.pillBg, foreground: palette.textSec,
                                         fontSize: isCompact ? 8.5 : 9.5)
                    } else if !time.isEmpty {
                        Text(time)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .monospacedDigit()
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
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
                            StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                             isRiver: isRiver, showSite: config.showSite,
                                             showDot: config.showDot, showTime: false,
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
                        StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec,
                                         fontSize: isCompact ? 8.5 : 9.5)
                    }

                    Spacer(minLength: 0)
                    footerAuthorTime(showRule: true)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
            .opacity(fadeOpacity)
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
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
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
                    footerAuthorTime(showRule: false, trailingTag: !tagText.isEmpty)
                        .padding(.top, 2)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, padH)
            .padding(.vertical, padV)
            .opacity(fadeOpacity)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G3 Compact (NewsBlur)

    private var compactCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 1, noImageDefault: 4)
        let titlePt = (isCompact ? 12.0 : 13.5) * config.titleScale + fontOffset * 0.6
        return VStack(alignment: .leading, spacing: 0) {
            optionalOuterRail()
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 8.5),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            HStack(alignment: .top, spacing: 6) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: 4) {
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showFavicon: false, faviconSize: 10,
                                     siteFontSize: (isCompact ? 9.0 : 10.0) * config.metaScale,
                                     siteWeight: "semibold", siteColor: metaColor,
                                     uppercaseSite: true,
                                     timeFontSize: (isCompact ? 9.2 : 10.0) * config.metaScale,
                                     timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.0)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.5 : 11.5) * config.previewScale))
                            .foregroundColor(palette.tone(config.previewColor == "gray" ? "light" : config.previewColor))
                            .lineSpacing(1.4)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if config.showAuthor && !story.author.isEmpty {
                        Spacer(minLength: 0)
                        Text(story.author)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 9.0 : 9.8) * config.metaScale))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    if !tagText.isEmpty {
                        StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec, fontSize: 8.5)
                    }
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, isCompact ? 8 : 10)
            .padding(.top, 8)
            .padding(.bottom, 9)
            .opacity(fadeOpacity)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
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
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: false,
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
                        StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec, fontSize: 8.5)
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
            .opacity(fadeOpacity)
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
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: 10,
                                    palette: palette, primaryColor: colors.primary, isRead: story.isRead,
                                    maxHeight: imageMaxHeight)
            } else if config.showsImages {
                StoryCardAspectBox(aspectRatio: ratio, maxHeight: imageMaxHeight) {
                    VStack(alignment: .leading, spacing: 6) {
                        if !story.firstTag.isEmpty {
                            StoryCardTagPill(text: story.firstTag, background: palette.pillBg,
                                             foreground: palette.textSec, fontSize: isCompact ? 8 : 9)
                        }
                        Spacer(minLength: 2)
                        Text("“\(quote)”")
                            .font(StoryCardFonts.serif(weight: "regular", italic: true, size: isCompact ? 10.2 : 12.5))
                            .foregroundColor(palette.textSec)
                            .lineSpacing(isCompact ? 1.5 : 2.2)
                            .lineLimit(isCompact ? 3 : 4)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(isCompact ? 9 : 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .background(palette.soft)
                }
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
                .opacity(fadeOpacity)
            }
            HStack(alignment: .top, spacing: 6) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: 4) {
                    if config.bar == "rail" {
                        topRailBar.clipShape(Capsule()).padding(.bottom, 2)
                    }
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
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
                    if config.showAuthor && !story.author.isEmpty {
                        Text(story.author)
                            .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.horizontal, 1)
            .opacity(fadeOpacity)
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
                topRailBar.clipShape(Capsule())
            }
            HStack(alignment: .top, spacing: isCompact ? 7 : 10) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: 5) {
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: false,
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
                    Image(uiImage: img)
                        .resizable()
                        .scaledToFill()
                        .frame(width: thumbSide, height: thumbSide)
                        .saturation(story.isRead ? 0.72 : 1.0)
                        .clipped()
                        .clipShape(RoundedRectangle(cornerRadius: thumbRadius, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: thumbRadius, style: .continuous).strokeBorder(palette.imgOutline, lineWidth: 1))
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
                StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec, fontSize: 8.5)
            }
            Spacer(minLength: 0)
            footerAuthorTime(showRule: false)
                .padding(.top, 2)
        }
        .padding((isCompact ? 10 : 14) * compactFactor)
        .frame(minHeight: isCompact ? 142 : 176, alignment: .topLeading)
        .opacity(fadeOpacity)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - G7 Gazette (Print · Chronicle serif + double top rule)

    private var gazetteCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 7)
        let titlePt = (isCompact ? 13.0 : 16.5) * config.titleScale + fontOffset
        let kickerParts = [
            isRiver && config.showSite ? (story.feed?.name ?? "") : "",
            tagText,
        ].filter { !$0.isEmpty }
        return VStack(alignment: .leading, spacing: 0) {
            // Double top hairline rule (`border-top: 3px double`)
            VStack(spacing: 1.5) {
                palette.ruleStrong.frame(height: 1)
                palette.ruleStrong.frame(height: 1)
            }
            .padding(.bottom, isCompact ? 7 : 10)

            VStack(alignment: .leading, spacing: (isCompact ? 6 : 8) * compactFactor) {
                HStack(spacing: 5) {
                    if !kickerParts.isEmpty {
                        Text(kickerParts.joined(separator: " · ").uppercased())
                            .font(StoryCardFonts.sans(weight: "bold", size: (isCompact ? 8.5 : 10.0) * config.metaScale))
                            .kerning(isCompact ? 0.35 : 0.85)
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    Spacer(minLength: 4)
                    if config.showDot {
                        StoryCardUnreadDot(story: story, palette: palette, size: 6)
                    }
                    if config.showTime && !story.dateString.isEmpty {
                        Text(story.dateString)
                            .font(StoryCardFonts.sans(weight: "semibold", size: (isCompact ? 8.5 : 9.8) * config.metaScale))
                            .monospacedDigit()
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
                    }
                }
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.5)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if let img {
                    StoryCardImagePlate(image: img,
                                        aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 10.0),
                                        cornerRadius: 2, palette: palette, primaryColor: colors.primary,
                                        isRead: story.isRead, maxHeight: imageMaxHeight)
                }
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.serif(weight: "regular", size: (isCompact ? 10.8 : 12.2) * config.previewScale))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.4)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                let byline = config.showAuthor ? StoryCardFonts.byAuthor(story.author) : ""
                if !byline.isEmpty || story.isSaved || story.isShared {
                    HStack(spacing: 6) {
                        if !byline.isEmpty {
                            Text(byline)
                                .font(StoryCardFonts.serif(weight: "regular", italic: true, size: (isCompact ? 9.5 : 10.5) * config.metaScale))
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        Spacer(minLength: 4)
                        StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.bottom, isCompact ? 9 : 12)
            .opacity(fadeOpacity)

            palette.rule.frame(height: 1)
        }
    }

    // MARK: - G8 Folio (Print · Swiss zero-gap shared hairline table + numerals)

    private var folioCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 6)
        let kicker = (isRiver && config.showSite) ? (story.feed?.name ?? "") : story.firstTag
        return VStack(alignment: .leading, spacing: (isCompact ? 6 : 9) * compactFactor) {
            VStack(spacing: 0) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(String(format: "%02d", ordinal))
                        .font(StoryCardFonts.mono(bold: true, size: isCompact ? 14 : 18))
                        .monospacedDigit()
                        .foregroundColor(palette.textFaint)
                    Spacer(minLength: 4)
                    if !kicker.isEmpty {
                        Text(kicker.uppercased())
                            .font(StoryCardFonts.sans(weight: "bold", size: (isCompact ? 8.5 : 9.5) * config.metaScale))
                            .kerning(0.75)
                            .foregroundColor(palette.siteInk(colors.primary))
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                }
                .padding(.bottom, 5)
                palette.rule.frame(height: 1)
            }
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 4.0 / 2.7),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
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
            HStack(spacing: 5) {
                if !tagText.isEmpty {
                    Text(tagText.uppercased())
                        .font(StoryCardFonts.mono(size: (isCompact ? 8.8 : 10.0) * config.metaScale))
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 9)
                Spacer(minLength: 4)
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6)
                }
                if config.showTime && !story.clockString.isEmpty {
                    Text(story.clockString)
                        .font(StoryCardFonts.mono(size: (isCompact ? 8.8 : 10.0) * config.metaScale))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(isCompact ? 9 : 14)
        .opacity(fadeOpacity)
        .background(palette.card)
        .overlay(alignment: .trailing) { palette.ruleStrong.frame(width: 1) }
        .overlay(alignment: .bottom) { palette.ruleStrong.frame(height: 1) }
    }

    // MARK: - G9 Ledger (Print · ruled bands, bottom-anchored photo so headlines align horizontally)

    private var ledgerCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(hasImage: img != nil, compact: isCompact, withImageDefault: 2, noImageDefault: 7)
        return VStack(alignment: .leading, spacing: 0) {
            optionalOuterRail()
            StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                             isRiver: isRiver, showSite: config.showSite,
                             showDot: config.showDot, showTime: config.showTime,
                             faviconSize: faviconSize, siteFontSize: baseSiteSize,
                             timeFontSize: baseMetaSize, timeColor: metaColor)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, isCompact ? 8 : 12)
                .padding(.vertical, isCompact ? 6 : 8)
                .background(palette.soft)
                .overlay(alignment: .bottom) { palette.border.frame(height: 1) }
                .opacity(fadeOpacity)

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
                        StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec, fontSize: 8.5)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, isCompact ? 8 : 12)
            .padding(.top, isCompact ? 8 : 11)
            .padding(.bottom, isCompact ? 8 : 12)
            .opacity(fadeOpacity)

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
        let termTag = tagText.isEmpty ? (isRiver && config.showSite ? (story.feed?.name ?? "") : "") : tagText
        let domainText = (isRiver && config.showSite) ? story.domain : ""
        let authorText = config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : ""
        return VStack(alignment: .leading, spacing: (isCompact ? 6 : 8) * compactFactor) {
            HStack(spacing: 4) {
                if !termTag.isEmpty {
                    Text("[\(termTag.uppercased())]")
                        .font(StoryCardFonts.mono(bold: true, size: (isCompact ? 8.8 : 10.0) * config.metaScale))
                        .foregroundColor(palette.siteInk(colors.primary))
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 8.8)
                Spacer(minLength: 4)
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6)
                }
                if config.showTime && !story.clockString.isEmpty {
                    Text(story.clockString)
                        .font(StoryCardFonts.mono(size: (isCompact ? 8.8 : 10.0) * config.metaScale))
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
                    DashedRuleLine(color: palette.rule)
                    HStack(spacing: 6) {
                        if !domainText.isEmpty {
                            Text(domainText)
                                .font(StoryCardFonts.mono(size: (isCompact ? 8.5 : 9.8) * config.metaScale))
                                .foregroundColor(palette.textFaint)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        Spacer(minLength: 4)
                        if !authorText.isEmpty {
                            Text(authorText)
                                .font(StoryCardFonts.mono(size: (isCompact ? 8.5 : 9.8) * config.metaScale))
                                .foregroundColor(palette.textFaint)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(isCompact ? 8 : 12)
        .opacity(fadeOpacity)
        .background(palette.soft)
        .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .stroke(palette.ruleStrong, style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        )
    }

    // MARK: - G11 Tinted (Site color · soft hue wash + tinted hairline + concentric 14/8/7)

    private var tintedCard: some View {
        let img = previewImage
        let outerR: CGFloat = isCompact ? 12 : 14
        let pad: CGFloat = isCompact ? 6 : 8
        let innerR: CGFloat = isCompact ? 6 : 7
        let ink = palette.siteInk(colors.primary)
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
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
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
                        HStack(spacing: 6) {
                            if !author.isEmpty {
                                Text(author)
                                    .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                    .foregroundColor(metaColor)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                            }
                            Spacer(minLength: 4)
                            if !tagText.isEmpty {
                                Text(tagText)
                                    .font(StoryCardFonts.sans(weight: "medium", size: baseMetaSize))
                                    .foregroundColor(ink.opacity(0.9))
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
            .opacity(fadeOpacity)
        }
        .padding(pad)
        .background(palette.siteTint(colors.primary))
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: outerR, style: .continuous)
                .strokeBorder(palette.siteTintBorder(colors.primary), lineWidth: 1)
        )
    }

    // MARK: - G12 Spine (Site color · 4.5pt vertical gradient book spine + tinted site chip)

    private var spineCard: some View {
        let img = previewImage
        let ink = palette.siteInk(colors.primary)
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
                if config.bar != "none" && config.bar != "rail" {
                    spineBar
                }
                VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                    if isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty {
                        HStack(spacing: 5) {
                            StoryCardFavicon(story: story, primaryColor: colors.primary, size: faviconSize)
                            Text(story.feed?.name ?? "")
                                .font(StoryCardFonts.sans(weight: "semibold", size: (isCompact ? 9.5 : 10.5) * config.metaScale))
                                .foregroundColor(ink)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        .padding(.leading, 4)
                        .padding(.trailing, 7)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(palette.siteTint(colors.primary)))
                        .overlay(Capsule().strokeBorder(palette.siteTintBorder(colors.primary), lineWidth: 1))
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
                        StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: palette.textSec, fontSize: 8.5)
                    }
                    Spacer(minLength: 0)
                    HStack(spacing: 5) {
                        if config.showDot {
                            StoryCardUnreadDot(story: story, palette: palette, size: 6.5)
                        }
                        StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                        if config.showAuthor && !story.author.isEmpty {
                            Text(story.author)
                                .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        Spacer(minLength: 4)
                        if config.showTime && !story.dateString.isEmpty {
                            Text(story.dateString)
                                .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                                .monospacedDigit()
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                    }
                    .padding(.top, 2)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
            .padding(.leading, isCompact ? 7 : 10)
            .padding(.trailing, isCompact ? 9 : 14)
            .padding(.vertical, (isCompact ? 9 : 12) * compactFactor)
            .opacity(fadeOpacity)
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
        let isColorPoster = img == nil
        let pLines = config.previewLineLimit(hasImage: !isColorPoster, compact: isCompact, withImageDefault: 2, noImageDefault: 4)
        let titlePt = isColorPoster
            ? (isCompact ? 14.0 : 18.0) * config.titleScale + fontOffset
            : baseTitleSize
        let mastLabel = (isRiver && config.showSite) ? (story.feed?.name ?? "") : story.firstTag
        return VStack(alignment: .leading, spacing: 0) {
            if let img {
                StoryCardImagePlate(image: img,
                                    aspectRatio: config.imageAspectRatio(presetDefault: 16.0 / 9.5),
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: story.isRead, maxHeight: imageMaxHeight)
            }
            VStack(alignment: .leading, spacing: (isCompact ? 4 : 6) * compactFactor) {
                if isColorPoster && !story.firstTag.isEmpty {
                    StoryCardTagPill(text: story.firstTag,
                                     background: Color.white.opacity(0.18),
                                     foreground: .white,
                                     fontSize: isCompact ? 8.5 : 9.5)
                        .padding(.bottom, 2)
                }
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(isColorPoster ? .white : titleColor)
                    .lineSpacing(1.5)
                    .lineLimit(isColorPoster ? 4 : 3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: basePreviewSize))
                        .foregroundColor(isColorPoster ? Color.white.opacity(0.84) : previewColor)
                        .lineSpacing(2.0)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if config.showAuthor && !story.author.isEmpty {
                    Text(story.author)
                        .font(StoryCardFonts.sans(weight: "regular", size: baseMetaSize))
                        .foregroundColor(isColorPoster ? Color.white.opacity(0.75) : metaColor)
                        .lineLimit(1)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.horizontal, isCompact ? 10 : 14)
            .padding(.vertical, (isCompact ? 9 : 12) * compactFactor)
            .opacity(fadeOpacity)

            HStack(spacing: 5) {
                if config.showDot {
                    StoryCardUnreadDot(story: story, palette: palette, size: 6.5, lightOnColor: true)
                }
                if !mastLabel.isEmpty {
                    Text(mastLabel)
                        .font(StoryCardFonts.sans(weight: "semibold", size: (isCompact ? 9.5 : 10.5) * config.metaScale))
                        .foregroundColor(.white)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                StoryCardSavedBadges(story: story, palette: palette, size: 9, lightOnDark: true)
                Spacer(minLength: 4)
                if config.showTime && !story.dateString.isEmpty {
                    Text(story.dateString)
                        .font(StoryCardFonts.sans(weight: "medium", size: (isCompact ? 9.2 : 10.2) * config.metaScale))
                        .monospacedDigit()
                        .foregroundColor(Color.white.opacity(0.86))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
            .padding(.horizontal, isCompact ? 9 : 14)
            .padding(.vertical, isCompact ? 5.5 : 7.5)
            .background(isColorPoster ? Color.black.opacity(0.24) : palette.mastheadFill(colors.primary))
            .opacity(fadeOpacity)
        }
        .background {
            if isColorPoster {
                palette.posterGradient(primary: colors.primary, secondary: colors.secondary)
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
        let showBodyPreview = (img == nil || config.showsPreview) && !previewText.isEmpty
        let metaItems = [
            config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : "",
            config.showTime ? story.dateString : "",
        ].filter { !$0.isEmpty }
        let cardSurface = ZStack {
            palette.coverGradient(primary: colors.primary)
            if let img {
                StoryCardFillImage(image: img, isRead: story.isRead)
            }
            LinearGradient(
                stops: [
                    .init(color: Color.black.opacity(0.30), location: 0.0),
                    .init(color: Color.black.opacity(0.03), location: 0.34),
                    .init(color: Color.black.opacity(0.46), location: 0.60),
                    .init(color: Color.black.opacity(0.88), location: 1.0),
                ],
                startPoint: .top,
                endPoint: .bottom
            )
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 6) {
                    if isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty {
                        HStack(spacing: 5) {
                            StoryCardFavicon(story: story, primaryColor: colors.primary, size: faviconSize)
                            Text(story.feed?.name ?? "")
                                .font(StoryCardFonts.sans(weight: "semibold", size: (isCompact ? 9.5 : 10.5) * config.metaScale))
                                .foregroundColor(.white)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        .padding(.leading, isCompact ? 3 : 4)
                        .padding(.trailing, isCompact ? 6 : 8)
                        .padding(.vertical, isCompact ? 2 : 3)
                        .background(
                            Capsule()
                                .fill(Color(StoryCardPalette.rgb(0x0F0F12, alpha: 0.62)))
                                .background(.ultraThinMaterial, in: Capsule())
                        )
                        .overlay(Capsule().strokeBorder(Color.white.opacity(0.18), lineWidth: 1))
                    }
                    Spacer(minLength: 4)
                    if config.showDot {
                        StoryCardUnreadDot(story: story, palette: palette, size: 7)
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
                        .foregroundColor(.white)
                        .lineSpacing(1.2)
                        .lineLimit(3)
                        .shadow(color: Color.black.opacity(0.38), radius: 4, x: 0, y: 1)
                        .fixedSize(horizontal: false, vertical: true)
                    if showBodyPreview {
                        let lines = img == nil ? (isCompact ? 2 : 3) : config.previewLineLimit(hasImage: true, compact: isCompact, withImageDefault: 2)
                        if lines > 0 {
                            Text(previewText)
                                .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.2 : 12.0) * config.previewScale))
                                .foregroundColor(Color.white.opacity(0.80))
                                .lineSpacing(1.5)
                                .lineLimit(lines)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if !metaItems.isEmpty {
                        Text(metaItems.joined(separator: " · "))
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 9.2 : 10.5) * config.metaScale))
                            .monospacedDigit()
                            .foregroundColor(Color.white.opacity(0.76))
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                }
                .padding(.horizontal, padH)
                .padding(.bottom, padV)
            }
        }
        return Group {
            if config.fixedHeight != nil {
                cardSurface
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                StoryCardAspectBox(aspectRatio: 4.0 / 4.6) {
                    cardSurface
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).strokeBorder(Color.white.opacity(0.14), lineWidth: 1))
        .opacity(story.isRead ? max(fadeOpacity, 0.22) : 1)
    }

    // MARK: - G15 Split Glass (Picture · translucent concentric frosted bottom drawer)

    private var glassCard: some View {
        let img = previewImage
        let drawerMargin: CGFloat = isCompact ? 5 : 7
        let drawerRadius: CGFloat = 10
        let quote = StoryCardFonts.pullQuote(from: previewText.isEmpty ? story.title : previewText)
        let titlePt = (isCompact ? 11.8 : 14.0) * config.titleScale + fontOffset * 0.7
        let pLines = config.previewLineLimit(hasImage: true, compact: isCompact, withImageDefault: 1, noImageDefault: 2)
        let cardSurface = ZStack(alignment: .bottom) {
            palette.glassNoImageGradient(primary: colors.primary, secondary: colors.secondary)
            if let img {
                StoryCardFillImage(image: img, isRead: story.isRead, readOpacity: 0.45, readSaturation: 0.5)
            }
            VStack(alignment: .leading, spacing: 0) {
                if img == nil {
                    Text("“\(quote)”")
                        .font(StoryCardFonts.serif(weight: "regular", italic: true, size: isCompact ? 9.8 : 13.0))
                        .foregroundColor(Color.white.opacity(story.isRead ? 0.52 : 0.88))
                        .lineSpacing(isCompact ? 1.5 : 2.3)
                        .lineLimit(isCompact ? 3 : 5)
                        .truncationMode(.tail)
                        .padding(.horizontal, isCompact ? 9 : 14)
                        .padding(.top, isCompact ? 9 : 15)
                        .padding(.bottom, isCompact ? 4 : 6)
                }
                Spacer(minLength: 4)
                VStack(alignment: .leading, spacing: isCompact ? 3 : 4.5) {
                    StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     faviconSize: isCompact ? 11 : 13,
                                     siteFontSize: (isCompact ? 9.2 : 10.5) * config.metaScale,
                                     siteColor: palette.glassSub,
                                     timeFontSize: (isCompact ? 8.8 : 10.0) * config.metaScale,
                                     timeColor: palette.glassSub)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                        .foregroundColor(palette.glassText)
                        .lineSpacing(1.2)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                        .opacity(story.isRead ? 0.58 : 1)
                    if img != nil, pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 9.8 : 11.0) * config.previewScale))
                            .foregroundColor(palette.glassSub)
                            .lineLimit(min(pLines, 2))
                            .fixedSize(horizontal: false, vertical: true)
                            .opacity(story.isRead ? 0.58 : 1)
                    }
                    if config.showAuthor && !story.author.isEmpty {
                        Text(story.author)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 8.8 : 9.8) * config.metaScale))
                            .foregroundColor(palette.glassSub)
                            .lineLimit(1)
                            .opacity(story.isRead ? 0.58 : 1)
                    }
                }
                .padding(.horizontal, isCompact ? 8 : 12)
                .padding(.vertical, isCompact ? 7 : 10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    ZStack {
                        RoundedRectangle(cornerRadius: drawerRadius, style: .continuous)
                            .fill(.ultraThinMaterial)
                        RoundedRectangle(cornerRadius: drawerRadius, style: .continuous)
                            .fill(palette.glassBg)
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
                StoryCardAspectBox(aspectRatio: 4.0 / 4.7) {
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
        return VStack(alignment: .leading, spacing: isCompact ? 6 : 9) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: innerR,
                                    palette: palette, primaryColor: colors.primary, isRead: story.isRead,
                                    maxHeight: galleryPlateMaxHeight)
            } else {
                StoryCardAspectBox(aspectRatio: ratio, maxHeight: galleryPlateMaxHeight) {
                    VStack(alignment: .leading, spacing: 5) {
                        if !story.firstTag.isEmpty {
                            StoryCardTagPill(text: story.firstTag, background: palette.pillBg,
                                             foreground: palette.siteInk(colors.primary),
                                             fontSize: isCompact ? 8 : 9)
                        }
                        Text(previewText.isEmpty ? story.title : previewText)
                            .font(StoryCardFonts.serif(weight: "regular", size: isCompact ? 10.0 : 12.4))
                            .foregroundColor(palette.textSec)
                            .lineSpacing(isCompact ? 1.5 : 2.3)
                            .lineLimit(isCompact ? 3 : 4)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(isCompact ? 8 : 14)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                    .background(palette.siteTint(colors.primary))
                }
                .clipShape(RoundedRectangle(cornerRadius: innerR, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: innerR, style: .continuous)
                        .strokeBorder(palette.siteTintBorder(colors.primary), lineWidth: 1)
                )
                .opacity(fadeOpacity)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: titlePt))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.2)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
                if config.showsPreview, img != nil, !previewText.isEmpty {
                    let lines = config.previewLineLimit(hasImage: true, compact: isCompact, withImageDefault: 1)
                    if lines > 0 {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: (isCompact ? 10.0 : 11.2) * config.previewScale))
                            .foregroundColor(previewColor)
                            .lineLimit(lines)
                    }
                }
                Spacer(minLength: 0)
                StoryCardSiteRow(story: story, palette: palette, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 faviconSize: isCompact ? 11 : 13,
                                 siteFontSize: (isCompact ? 9.5 : 10.8) * config.metaScale,
                                 timeFontSize: (isCompact ? 9.2 : 10.2) * config.metaScale,
                                 timeColor: metaColor)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(.horizontal, isCompact ? 4 : 5)
            .opacity(fadeOpacity)
        }
        .padding(.top, padSide)
        .padding(.horizontal, padSide)
        .padding(.bottom, isCompact ? 8 : 11)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: outerR, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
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
