//
//  WidgetStoryView.swift
//  Widget Extension
//
//  Created by David Sinclair on 2021-08-11.
//  Copyright © 2021 NewsBlur. All rights reserved.
//

import WidgetKit
import SwiftUI

/// The reader's Story titles choices that a widget row can show: title weight, where the byline sits,
/// how it is written, what it holds, and the site color bar. The app copies them to the app group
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

    var bylineAboveTitle: Bool { value("st_place", "below") == "above" }
    var bylineStyle: String { value("st_meta", "site") }
    var showsSite: Bool { value("st_site", "on") != "off" }
    var showsAuthor: Bool { value("st_author", "on") != "off" }
    var showsTime: Bool { value("st_time", "on") != "off" }
    var showsByline: Bool { showsSite || showsAuthor || showsTime }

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

    /// WidgetStoryView.swift: one line of site, author and time, written the way the Story titles
    /// "Style" choice asks: site in bold, all quiet, time on the right, or capitals.
    @ViewBuilder private var byline: some View {
        let style = cache.style
        let parts = bylineParts
        let capitals = style.bylineStyle == "caps"
        let size: CGFloat = capitals ? 9 : 10
        let timeOnRight = style.bylineStyle == "time"
        // WidgetStoryView.swift: as in FeedDetailTableCell.m, the site is bold unless the byline is all quiet or capitals.
        let boldSite = style.bylineStyle == "site" || style.bylineStyle == "time"
        let trailing = parts.rest + (timeOnRight || parts.time.isEmpty ? [] : [parts.time])
        let lead = parts.site.isEmpty ? trailing.joined(separator: " · ") :
            ([""] + trailing).joined(separator: " · ")

        if style.showsByline && !(parts.site.isEmpty && trailing.isEmpty && (!timeOnRight || parts.time.isEmpty)) {
            HStack(spacing: 4) {
                if style.showsSite, let feed = cache.feed(for: story), let image = cache.cachedFeedImage(for: feed.id) {
                    Image(uiImage: image)
                        .resizable()
                        .frame(width: 12, height: 12)
                }

                (Text(capitals ? parts.site.uppercased() : parts.site)
                    .font(.custom(boldSite ? "WhitneySSm-Semibold" : "WhitneySSm-Medium", size: size))
                    .foregroundColor(boldSite ? .secondary : .gray)
                 + Text(capitals ? lead.uppercased() : lead)
                    .font(.custom("WhitneySSm-Medium", size: size))
                    .foregroundColor(.gray))
                    .kerning(capitals ? 0.6 : 0)
                    .lineLimit(1)

                if timeOnRight && !parts.time.isEmpty {
                    Spacer(minLength: 4)

                    Text(parts.time)
                        .font(.custom("WhitneySSm-Medium", size: size))
                        .foregroundColor(.gray)
                        .lineLimit(1)
                }
            }
        }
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
                        if cache.style.bylineAboveTitle {
                            byline
                        }

                        Text(cache.cleaned(story.title))
                            .font(.custom(cache.style.titleFontName, size: (isCompact ? 11 : 12) * cache.style.titleScale))
                            .lineLimit(2)
                            .frame(maxWidth: .infinity, alignment: .leading)

                        if !cache.style.bylineAboveTitle {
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
