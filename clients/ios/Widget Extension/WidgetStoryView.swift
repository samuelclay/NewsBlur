//
//  WidgetStoryView.swift
//  Widget Extension
//
//  Created by David Sinclair on 2021-08-11.
//  Copyright © 2021 NewsBlur. All rights reserved.
//

import WidgetKit
import SwiftUI

/// The reader's Story titles choices that a widget row can show: the title's size, color and weight, where the
/// byline sits, how it is written, what it holds, its size, color and weight, and the site color bar. The app copies them to the app group
/// (Classes/ReaderAppearance.swift shareWithWidget); a widget that has none yet uses the app's defaults.
struct WidgetStoryStyle {
    static let key = "widget:story_style"

    var values = [String: String]()

    private func value(_ key: String, _ standard: String) -> String {
        values[key] ?? standard
    }

    var titleFontName: String {
        switch value("st_title", "semibold") {
        case "regular": return "WhitneySSm-Book"
        case "medium": return "WhitneySSm-Medium"
        case "bold": return "WhitneySSm-Bold"
        default: return "WhitneySSm-Semibold"
        }
    }

    var titleScale: CGFloat {
        switch value("st_size", "m") {
        case "xs": return 0.85
        case "s": return 0.9
        case "l": return 1.0
        case "xl": return 1.14
        default: return 0.95
        }
    }

    /// WidgetStoryView.swift: the five colors run lightest to darkest. Black, the title's default, is the
    /// widget's own text color, and Light, the byline's default, is the gray a widget byline has always had.
    private func tone(_ name: String) -> Color {
        switch name {
        case "lighter": return Color.gray.opacity(0.7)
        case "light": return .gray
        case "gray": return .secondary
        case "dark": return Color.primary.opacity(0.82)
        default: return .primary
        }
    }

    private func scale(_ key: String) -> CGFloat {
        switch value(key, "m") {
        case "xs": return 0.82
        case "s": return 0.91
        case "l": return 1.1
        case "xl": return 1.22
        default: return 1
        }
    }

    var titleColor: Color { tone(value("st_color", "black")) }
    var bylineColor: Color { tone(value("st_mcolor", "light")) }
    var bylineScale: CGFloat { scale("st_msize") }
    /// A site name in bold stays a shade darker than a byline in one of the lighter colors.
    var bylineSiteColor: Color {
        ["dark", "black"].contains(value("st_mcolor", "light")) ? bylineColor : .secondary
    }

    /// The byline's face. A widget byline has always been Medium, so that is what Regular draws here; the
    /// site name's `strong` face is one step heavier.
    func bylineFontName(strong: Bool) -> String {
        let steps = ["WhitneySSm-Medium", "WhitneySSm-Semibold", "WhitneySSm-Bold"]
        let step = ["regular": 0, "medium": 0, "semibold": 1, "bold": 2][value("st_mweight", "regular")] ?? 0
        return steps[min(step + (strong ? 1 : 0), steps.count - 1)]
    }

    var bylineAboveTitle: Bool { value("st_place", "below") == "above" }
    var bylineIsSplit: Bool { value("st_place", "below") == "split" }
    var bylineDateFirst: Bool { value("st_order", "author-date") == "date-author" }
    var bylineStyle: String { value("st_meta", "site") }
    var showsSiteIcon: Bool { values["st_siteicon"] != nil ? value("st_siteicon", "on") != "off" : showsSite }
    var showsSite: Bool { value("st_site", "on") != "off" }
    var showsAuthor: Bool { value("st_author", "on") != "off" }
    var showsTime: Bool { value("st_time", "on") != "off" }
    var showsByline: Bool { showsSiteIcon || showsSite || showsAuthor || showsTime }

    /// Width of each color bar, or zero for no bar.
    var barWidth: CGFloat {
        switch value("st_bar", "inset") {
        case "none": return 0
        case "hair": return 1
        case "bar": return 4
        default: return 3
        }
    }

    var barInset: CGFloat { value("st_bar", "inset") == "inset" ? 6 : 0 }
}

struct WidgetStoryView: View {
    var cache: WidgetCache
    
    var story: Story
    
    @Environment(\.widgetFamily) private var family
    
    var isCompact: Bool {
        family != .systemLarge
    }
    
    /// Site, author and time, each only when the reader shows it in story titles.
    private var bylineParts: (site: String, rest: [String], time: String) {
        let style = cache.style
        let site = style.showsSite ? (cache.feed(for: story)?.title ?? "") : ""
        let author = style.showsAuthor ? story.author : ""
        let time = style.showsTime ? story.date : ""
        return (site, [author].filter { !$0.isEmpty }, time)
    }

    /// WidgetStoryView.swift: renders either the combined byline or, in Split mode, the site header above
    /// and author/date below.
    @ViewBuilder private func bylineView(includeSite: Bool, includeAuthorAndTime: Bool) -> some View {
        let style = cache.style
        let parts = bylineParts
        let site = includeSite ? parts.site : ""
        let author = includeAuthorAndTime ? parts.rest : []
        let time = includeAuthorAndTime ? parts.time : ""
        let capitals = style.bylineStyle == "caps"
        let size: CGFloat = (capitals ? 9 : 10) * style.bylineScale
        let timeOnRight = includeAuthorAndTime && style.bylineStyle == "time"
        // WidgetStoryView.swift: as in FeedDetailTableCell.m, the site is bold unless the byline is all quiet or capitals.
        let boldSite = style.bylineStyle == "site" || style.bylineStyle == "time"
        let trailing: [String] = (timeOnRight || time.isEmpty)
            ? author
            : (style.bylineDateFirst ? ([time] + author) : (author + [time]))
        let lead = site.isEmpty ? trailing.joined(separator: " · ") :
            ([""] + trailing).joined(separator: " · ")

        let siteIconImage = (includeSite && style.showsSiteIcon) ? cache.feed(for: story).flatMap { cache.cachedFeedImage(for: $0.id) } : nil
        let hasBylineText = !(site.isEmpty && trailing.isEmpty && (!timeOnRight || time.isEmpty))

        if style.showsByline && (siteIconImage != nil || hasBylineText) {
            HStack(spacing: 4) {
                if let image = siteIconImage {
                    Image(uiImage: image)
                        .resizable()
                        .frame(width: 12, height: 12)
                }

                if hasBylineText {
                    (Text(capitals ? site.uppercased() : site)
                        .font(.custom(style.bylineFontName(strong: boldSite), size: size))
                        .foregroundColor(boldSite ? style.bylineSiteColor : style.bylineColor)
                     + Text(capitals ? lead.uppercased() : lead)
                        .font(.custom(style.bylineFontName(strong: false), size: size))
                        .foregroundColor(style.bylineColor))
                        .kerning(capitals ? 0.6 : 0)
                        .lineLimit(1)
                }

                if timeOnRight && !time.isEmpty {
                    Spacer(minLength: 4)

                    Text(time)
                        .font(.custom(style.bylineFontName(strong: false), size: size))
                        .foregroundColor(style.bylineColor)
                        .lineLimit(1)
                }
            }
        }
    }

    @ViewBuilder private var byline: some View {
        bylineView(includeSite: true, includeAuthorAndTime: true)
    }

    private var splitHasTopSite: Bool {
        cache.style.bylineIsSplit && cache.style.showsSite && !bylineParts.site.isEmpty
    }

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                if let feed = cache.feed(for: story), cache.style.barWidth > 0 {
                    WidgetBarView(leftColor: feed.leftColor, rightColor: feed.rightColor,
                                  width: cache.style.barWidth, inset: cache.style.barInset)
                }
                HStack {
                    if cache.preview == .largeLeft, let image = story.image {
                        Image(uiImage: image)
                            .resizable()
                            .aspectRatio(contentMode: .fill)
                            .frame(width: 70, height: geometry.size.height)
                            .clipped()
                            .padding([.trailing], -15)
                    }
                    
                    if cache.preview == .smallLeft, let image = story.image {
                        Image(uiImage: image)
                            .resizable()
                            .aspectRatio(contentMode: .fill)
                            .frame(width: 50, height: geometry.size.height - 6)
                            .cornerRadius(8)
                            .clipped()
                            .padding([.leading], 16)
                            .padding([.trailing], -15)
                    }
                    
                    VStack(alignment: .leading, spacing: 3) {
                        if splitHasTopSite {
                            bylineView(includeSite: true, includeAuthorAndTime: false)
                        } else if cache.style.bylineAboveTitle {
                            byline
                        }

                        Text(cache.cleaned(story.title))
                            .font(.custom(cache.style.titleFontName, size: (isCompact ? 11 : 12) * cache.style.titleScale))
                            .foregroundColor(cache.style.titleColor)
                            .lineLimit(2)
                            .frame(maxWidth: .infinity, alignment: .leading)

                        if splitHasTopSite {
                            bylineView(includeSite: false, includeAuthorAndTime: true)
                        } else if !cache.style.bylineAboveTitle {
                            byline
                        }
                    }
                    .padding([.leading, .trailing])
                    
                    if cache.preview == .smallRight, let image = story.image {
                        Image(uiImage: image)
                            .resizable()
                            .aspectRatio(contentMode: .fill)
                            .frame(width: 50, height: geometry.size.height - 6)
                            .cornerRadius(8)
                            .clipped()
                            .padding([.leading], -15)
                            .padding([.trailing], 10)
                    }
                    
                    if cache.preview == .largeRight, let image = story.image {
                        Image(uiImage: image)
                            .resizable()
                            .aspectRatio(contentMode: .fill)
                            .frame(width: 70, height: geometry.size.height)
                            .clipped()
                            .padding([.leading], -15)
                    }
                }
            }
            .frame(minHeight: geometry.size.height, maxHeight: geometry.size.height)
        }
    }
}

struct WidgetStoryView_Previews: PreviewProvider {
    static var previews: some View {
        WidgetStoryView(cache: WidgetCache(), story: Story(sample: "Example", feed: "sample"))
            .previewContext(WidgetPreviewContext(family: .systemMedium))
    }
}
