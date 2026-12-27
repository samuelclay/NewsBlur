//
//  StoryHeaderLayout.swift
//  NewsBlur
//
//  The pieces of a story's header that the Header layouts of the Style screen draw beyond the title, date,
//  author and tags (ReaderAppearance.swift `headerLayouts`): the site inside the header, the date in four more
//  forms, the minutes to read and the lead image. StoryDetailObjCViewController.m getHeader places them, and
//  clients/ios/static/storyDetailView.css ("Header layouts") hides every one until a layout shows it. The
//  class names are the web's (media/js/newsblur/views/story_detail_view.js story_header_template).
//

import Foundation
import UIKit

@objcMembers
final class StoryHeaderLayout: NSObject {
    /// Added to the header's class: NB-has-lead when the story has a lead image.
    let headerClass: String
    /// The header's style and data attributes: the site's color as --sd-site and the lead image as --sd-lead.
    let headerAttributes: String
    /// The site's bar with the date, which only the Band layout shows. Empty outside a list of several sites.
    let band: String
    /// What sits above the title: the site, a section label and a calendar leaf.
    let preface: String
    /// The site inside the byline.
    let siteInline: String
    /// The date's forms, each in its own span, for inside the date's element.
    let dates: String
    /// Minutes to read.
    let readTime: String

    /// `favicon` is the site icon as a data URL, `longDate` the date as the Standard header writes it, and
    /// `river` whether the story is open in a list of several sites, where the site's name opens the site.
    @objc(initWithStory:feed:favicon:longDate:river:)
    init(story: [AnyHashable: Any]?, feed: [AnyHashable: Any]?, favicon: String?, longDate: String, river: Bool) {
        let story = story ?? [:]
        let timestamp = (story["story_timestamp"] as? NSNumber)?.doubleValue
            ?? Double(story["story_timestamp"] as? String ?? "") ?? 0
        let date = timestamp > 0 ? Date(timeIntervalSince1970: timestamp) : Date()
        let forms = StoryHeaderLayout.dateForms(for: date, now: Date())
        let escape = StoryHeaderLayout.escape

        // StoryHeaderLayout.swift: match StoryDetailObjCViewController.m by adding dir="auto" only in RTL
        // interfaces, and isolate feed titles/tags with <bdi> so RTL feeds keep punctuation order in LTR UI.
        let dirAuto = NBLocalization.isRightToLeft ? " dir=\"auto\"" : ""
        let siteTitle = (feed?["feed_title"] as? String) ?? ""
        let hasSite = !siteTitle.isEmpty
        let siteTitleMarkup = "<bdi>\(escape(siteTitle))</bdi>"
        let icon = (favicon ?? "").isEmpty ? "" : "<img class=\"feed_favicon\" src=\"\(escape(favicon ?? ""))\" alt=\"\">"
        let siteName = river
            ? "<a class=\"NB-feed-story-site-name\" href=\"http://ios.newsblur.com/open-site\"\(dirAuto)>\(siteTitleMarkup)</a>"
            : "<span class=\"NB-feed-story-site-name\"\(dirAuto)>\(siteTitleMarkup)</span>"

        var style = ""
        if let color = StoryHeaderLayout.siteColor(feed: feed) {
            style += "--sd-site: #\(color);"
            let background = ReaderAppearance.overlayBackground(StoryBandFeedBarView.color(fromHex: color))
            var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0
            background.getRed(&red, green: &green, blue: &blue, alpha: nil)
            style += "--sd-dark-site: rgb(\(Int(red * 255)), \(Int(green * 255)), \(Int(blue * 255)));"
        }
        let candidates = StoryHeaderLayout.leadImageCandidates(story: story)
        let lead = candidates.first
        var attributes = ""
        if let lead {
            // storyDetailView.js newsblurMarkLeadImage validates intrinsic dimensions (250x120 minimum),
            // finds the story's own copy of the image by either address, falls back to later candidates
            // in data-lead-candidates if too small or broken, and uses data-lead-label as the fallback name.
            style += "--sd-lead: url(&quot;\(escape(StoryHeaderLayout.cssURL(lead.drawn)))&quot;);"
            attributes += " data-lead=\"\(escape(lead.drawn))\" data-lead-source=\"\(escape(lead.named))\""
                + " data-lead-label=\"\(escape(NBLocalization.text("Open lead image")))\""
            if !candidates.isEmpty {
                attributes += " data-lead-candidates=\"\(escape(StoryHeaderLayout.leadImageCandidatesJSON(candidates)))\""
            }
        }
        if !style.isEmpty {
            attributes += " style=\"\(style)\""
        }
        headerClass = lead == nil ? "" : " NB-has-lead"
        headerAttributes = attributes

        if hasSite && river {
            let ink = (feed?["favicon_text_color"] as? String) == "black" ? "#000" : "#fff"
            band = "<div class=\"NB-feed-story-header-feed\">"
                + "<a class=\"NB-feed-story-feed\" href=\"http://ios.newsblur.com/open-site\" style=\"color: \(ink);\">"
                + "\(icon)<span class=\"NB-feed-story-header-title\"\(dirAuto)>\(siteTitleMarkup)</span>"
                + "<span class=\"NB-feed-story-feed-date\"\(dirAuto)>\(escape(longDate))</span>"
                + "</a></div>"
        } else {
            band = ""
        }

        let minutes = StoryHeaderLayout.readingMinutes(html: story["story_content"] as? String)
        let readTimeText = NBLocalization.plural("%@ min read", count: NSNumber(value: minutes))
        readTime = "<span class=\"NB-feed-story-readtime\">"
            + escape(readTimeText) + "</span>"

        var above = "<div class=\"NB-feed-story-preface\">"
        if hasSite {
            above += "<div class=\"NB-feed-story-site\"><span class=\"NB-feed-story-site-mark\">\(icon)\(siteName)</span>"
                + "<span class=\"NB-feed-story-site-ago\"\(dirAuto)>\(escape(forms.ago))</span></div>"
        }
        let firstTag = (story["story_tags"] as? [Any])?.first as? String ?? ""
        let kicker = firstTag.isEmpty ? siteTitle : firstTag
        if !kicker.isEmpty {
            let kickerClass = firstTag.isEmpty ? " NB-kicker-is-site" : ""
            let kickerIcon = (firstTag.isEmpty && hasSite) ? icon : ""
            above += "<div class=\"NB-feed-story-kicker\(kickerClass)\"\(dirAuto)>\(kickerIcon)<span class=\"NB-feed-story-kicker-text\"><bdi>\(escape(kicker))</bdi></span></div>"
        }
        let rawAuthor = ((story["story_authors"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let dossierAuthor = rawAuthor.isEmpty ? "—" : rawAuthor
        let dossierSourceVal = hasSite
            ? "\(icon)<span class=\"NB-feed-story-dossier-source-name\">\(siteTitleMarkup)</span>"
            : "—"
        above += "<div class=\"NB-feed-story-dossier\">"
            + "<div class=\"NB-feed-story-dossier-cell NB-feed-story-dossier-source\">"
            + "<span class=\"NB-feed-story-dossier-k\">\(escape(NBLocalization.text("Source")))</span>"
            + "<span class=\"NB-feed-story-dossier-v\"\(dirAuto)>\(dossierSourceVal)</span></div>"
            + "<div class=\"NB-feed-story-dossier-cell NB-feed-story-dossier-author\">"
            + "<span class=\"NB-feed-story-dossier-k\">\(escape(NBLocalization.text("Author")))</span>"
            + "<span class=\"NB-feed-story-dossier-v\"\(dirAuto)>\(escape(dossierAuthor))</span></div>"
            + "<div class=\"NB-feed-story-dossier-cell NB-feed-story-dossier-date\">"
            + "<span class=\"NB-feed-story-dossier-k\">\(escape(NBLocalization.text("Date")))</span>"
            + "<span class=\"NB-feed-story-dossier-v\"\(dirAuto)>\(escape(forms.short))</span></div>"
            + "<div class=\"NB-feed-story-dossier-cell NB-feed-story-dossier-length\">"
            + "<span class=\"NB-feed-story-dossier-k\">\(escape(NBLocalization.text("Length")))</span>"
            + "<span class=\"NB-feed-story-dossier-v\">\(escape(readTimeText))</span></div>"
            + "</div>"
        above += "<div class=\"NB-feed-story-leaf\"\(dirAuto)>"
            + "<span class=\"NB-feed-story-leaf-month\">\(escape(forms.month))</span>"
            + "<span class=\"NB-feed-story-leaf-day\">\(escape(forms.day))</span>"
            + "<span class=\"NB-feed-story-leaf-weekday\">\(escape(forms.weekday))</span>"
            + "</div></div>"
        preface = above

        if hasSite {
            siteInline = "<span class=\"NB-feed-story-site-inline\">\(icon)\(siteName)"
                + "<span class=\"NB-feed-story-site-domain\" dir=\"ltr\">\(escape(StoryHeaderLayout.siteDomain(feed: feed)))</span></span>"
        } else {
            siteInline = ""
        }

        dates = "<span class=\"NB-feed-story-date-long\">\(escape(longDate))</span>"
            + "<span class=\"NB-feed-story-date-short\">\(escape(forms.short))</span>"
            + "<span class=\"NB-feed-story-date-ago\">\(escape(forms.ago))</span>"
            + "<span class=\"NB-feed-story-date-sortable\">\(escape(forms.sortable))</span>"
            + "<span class=\"NB-feed-story-date-time\">\(escape(forms.time))</span>"
        super.init()
    }

    // MARK: - Reading time

    /// Minutes to read the story at 240 words a minute, never less than one (stories.js reading_minutes).
    static func readingMinutes(html: String?) -> Int {
        let text = (html ?? "").replacingOccurrences(of: "<[^>]*>", with: " ", options: .regularExpression)
        let words = text.split(whereSeparator: { $0.isWhitespace }).count
        return max(1, Int((Double(words) / 240).rounded()))
    }

    // MARK: - Dates

    struct DateForms {
        let short: String
        let ago: String
        let sortable: String
        let time: String
        let month: String
        let day: String
        let weekday: String
    }

    /// The other ways a header can write its date (stories.js header_dates): a short date, how long ago, a
    /// sortable one, the time alone, and the parts of a calendar leaf. All but the sortable one are in the
    /// interface language (NBLocalization.swift).
    static func dateForms(for date: Date, now: Date) -> DateForms {
        let locale = NBLocalization.formattingLocale
        func localized(_ template: String) -> String {
            let formatter = DateFormatter()
            formatter.locale = locale
            formatter.setLocalizedDateFormatFromTemplate(template)
            return formatter.string(from: date)
        }
        let sortable = DateFormatter()
        sortable.locale = Locale(identifier: "en_US_POSIX")
        sortable.dateFormat = "yyyy-MM-dd HH:mm"
        return DateForms(short: localized("dMMMy"), ago: timeAgo(from: date, now: now), sortable: sortable.string(from: date),
                         time: localized("jmm"), month: localized("MMM"), day: localized("d"), weekday: localized("EEE"))
    }

    /// How long ago, in the largest unit that fits, as the web's Intl.RelativeTimeFormat writes it: a story
    /// under an hour old counts minutes, under a day hours, then days, 30 day months and 365 day years.
    static func timeAgo(from date: Date, now: Date) -> String {
        let seconds = date.timeIntervalSince(now).rounded()
        let units: [(Calendar.Component, Double)] = [(.year, 31_536_000), (.month, 2_592_000), (.day, 86_400), (.hour, 3_600),
                                                     (.minute, 60)]
        let unit = units.first { abs(seconds) >= $0.1 } ?? (.minute, 60)
        let count = Int((seconds / unit.1 + 0.5).rounded(.down))
        var components = DateComponents()
        components.setValue(count, for: unit.0)
        let formatter = RelativeDateTimeFormatter()
        formatter.dateTimeStyle = .named
        formatter.unitsStyle = .full
        // StoryHeaderLayout.swift: these are words, so they follow the interface language even where the dates
        // beside them keep the device's own format (NBLocalization.formattingLocale).
        let code = NBLocalization.resolvedLanguage
        formatter.locale = Locale(identifier: code.hasPrefix("en") ? "en" : "\(code)@numbers=latn")
        return formatter.localizedString(from: components)
    }

    // MARK: - Site

    /// The site's address without its scheme or www, for the Terminal layout (story_detail_view.js site_domain).
    static func siteDomain(feed: [AnyHashable: Any]?) -> String {
        var link = (feed?["feed_link"] as? String) ?? ""
        if link.isEmpty {
            link = (feed?["feed_address"] as? String) ?? ""
        }
        link = link.replacingOccurrences(of: "^[a-z]+://", with: "", options: [.regularExpression, .caseInsensitive])
        link = link.replacingOccurrences(of: "^www\\.", with: "", options: [.regularExpression, .caseInsensitive])
        return link.components(separatedBy: CharacterSet(charactersIn: "/?#")).first ?? ""
    }

    /// NewsBlurAppDelegate.m draws the translucent site gradient over the theme paper. The server's
    /// suggested ink accounts for the original site color, so check both rendered ends before using it.
    @objc(feedTitleInkForBar:paper:prefersBlack:)
    static func feedTitleInk(for bar: UIView, paper: UIColor, prefersBlack: Bool) -> UIColor {
        guard let gradient = bar.layer.sublayers?.compactMap({ $0 as? CAGradientLayer }).first,
              let colors = gradient.colors as? [CGColor], colors.count == 2 else {
            return prefersBlack ? .black : .white
        }

        // StoryHeaderLayout.swift: CAGradientLayer renders saturated stops in generic RGB before compositing.
        let space = CGColorSpace(name: CGColorSpace.genericRGBLinear)
        func brightness(_ color: UIColor) -> CGFloat {
            let stop = space.flatMap { color.cgColor.converted(to: $0, intent: .defaultIntent, options: nil) }
            let rendered = stop.map { UIColor(cgColor: $0) } ?? color
            let fill = ReaderAppearance.mix(paper, rendered, amount: CGFloat(gradient.opacity))
            return ReaderAppearance.luminance(fill) + 0.05
        }

        let stops = colors.map { UIColor(cgColor: $0) }
        let start = brightness(stops[0])
        let end = brightness(stops[1])
        let blackContrast = min(start, end) / 0.05
        let whiteContrast = 1.05 / max(start, end)
        // StoryHeaderLayout.swift: allow for 8-bit rounding of the final 4.5:1 foreground.
        let target: CGFloat = 4.6
        if prefersBlack && blackContrast >= target { return .black }
        if !prefersBlack && whiteContrast >= target { return .white }
        let useBlack = blackContrast > whiteContrast

        // StoryHeaderLayout.swift: if the gradient crosses the contrast threshold, shift only the failing stop.
        if max(blackContrast, whiteContrast) < target {
            func contrast(_ color: UIColor) -> CGFloat {
                useBlack ? brightness(color) / 0.05 : 1.05 / brightness(color)
            }
            gradient.colors = stops.map { stop in
                guard contrast(stop) < target else { return stop.cgColor }
                return ReaderAppearance.mix(stop, toward: useBlack ? .white : .black) {
                    contrast($0) >= target
                }.cgColor
            }
        }
        return useBlack ? .black : .white
    }

    /// The site's color as hex digits, or nil when the feed has none, so the page's own gray stands in.
    static func siteColor(feed: [AnyHashable: Any]?) -> String? {
        guard let color = feed?["favicon_color"] as? String,
              color.range(of: "^[0-9a-fA-F]{3,8}$", options: .regularExpression) != nil else { return nil }
        return color
    }

    // MARK: - Lead image

    /// Minimum original pixel dimensions required before an image is used as a Story Detail hero
    /// (Overlap, Cover, Card, Split Hero, Front, Longform).
    static let minLeadImageWidth = 250
    static let minLeadImageHeight = 120

    /// Deduplicated safe candidate images from `story["image_urls"]` in API order: the address the story
    /// names each image by, and the one the header draws (upgraded via `secure_image_urls` for plain http).
    static func leadImageCandidates(story: [AnyHashable: Any]) -> [(named: String, drawn: String)] {
        guard let rawURLs = story["image_urls"] as? [Any], !rawURLs.isEmpty else { return [] }
        let secureMap = story["secure_image_urls"] as? [AnyHashable: Any]
        var seen = Set<String>()
        var candidates: [(named: String, drawn: String)] = []
        for item in rawURLs {
            guard let raw = (item as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
                continue
            }
            var drawn = raw
            if drawn.hasPrefix("http://"), let secure = secureMap?[raw] as? String, !secure.isEmpty {
                drawn = secure
            }
            guard let scheme = URL(string: drawn)?.scheme?.lowercased(), ["http", "https", "file"].contains(scheme) else {
                continue
            }
            if seen.insert(drawn).inserted {
                candidates.append((named: raw, drawn: drawn))
            }
        }
        return candidates
    }

    /// Serializes candidate `[drawn, named]` pairs for `.NB-header[data-lead-candidates]`.
    static func leadImageCandidatesJSON(_ candidates: [(named: String, drawn: String)]) -> String {
        let pairs = candidates.map { [$0.drawn, $0.named] }
        guard let data = try? JSONSerialization.data(withJSONObject: pairs, options: [.withoutEscapingSlashes]),
              let json = String(data: data, encoding: .utf8) else {
            return "[]"
        }
        return json
    }

    /// The story's first valid image, which a layout can draw as its lead (stories.js image_url): the address the
    /// story names it by, and the one the header draws. A plain http address is drawn from its secure copy,
    /// since the story page is served as https.
    static func leadImageURL(story: [AnyHashable: Any]) -> (named: String, drawn: String)? {
        leadImageCandidates(story: story).first
    }

    /// An address safe inside url("...") in a style attribute that is also sent through a JavaScript string
    /// (StoryDetailObjCViewController.m refreshHeader): nothing in it can close the quotes or the parenthesis.
    static func cssURL(_ url: String) -> String {
        var escaped = url
        for (character, replacement) in [("\\", "%5C"), ("\"", "%22"), ("'", "%27"), ("(", "%28"), (")", "%29"), (" ", "%20"),
                                         ("\n", ""), ("\r", "")] {
            escaped = escaped.replacingOccurrences(of: character, with: replacement)
        }
        return escaped
    }

    /// StoryHeaderLayout.swift: resolves the active feed's Band site color as a UIColor, falling back to
    /// storyDetailView.css `--sd-site` when the feed has no valid hex color.
    @objc(siteUIColorForFeed:)
    static func siteUIColor(feed: [AnyHashable: Any]?) -> UIColor {
        StoryBandFeedBarView.color(fromHex: siteColor(feed: feed))
    }

    static func escape(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
            .replacingOccurrences(of: "'", with: "&#39;")
            .replacingOccurrences(of: "\\", with: "&#92;")
    }
}

/// StoryHeaderLayout.swift: resolved visual specification for the story Feed bar shared by both the
/// native UIKit scroll bar (StoryBandFeedBarView) and SwiftUI inline pinned bar (FeedDetailStoryView.swift).
struct StoryFeedBarSpec {
    enum BottomRule {
        case none
        case hairline
        case thick
        case doubleRule
        case dashed
    }

    enum LeadingAccent {
        case none
        case bar(width: CGFloat)
        case insetPill(width: CGFloat)
    }

    enum DateStyle {
        case plain
        case uppercase
        case outlinedPill
        case filledPill
    }

    let backgroundColor: UIColor
    let gradientColors: [UIColor]?
    let siteInk: UIColor
    let titleInk: UIColor
    let textShadowColor: UIColor?
    let ruleColor: UIColor
    let siteAccentColor: UIColor
    let barHeight: CGFloat
    let slimStripHeight: CGFloat
    let slimStripColor: UIColor
    let iconSize: CGFloat
    let iconCornerRadius: CGFloat
    let siteFont: UIFont
    let titleFont: UIFont
    let dateFont: UIFont
    let uppercaseSite: Bool
    let centered: Bool
    let titleSeparator: String
    let topAccentHeight: CGFloat
    let bottomRule: BottomRule
    let leadingAccent: LeadingAccent
    let dateStyle: DateStyle
    let pillSiteBackground: UIColor?

    static func resolve(
        feed: [AnyHashable: Any]?,
        headerStyle: String = ReaderAppearance.value("sd_header"),
        headerVariant: String = ReaderAppearance.value("sd_variant"),
        colorIntensity: String = ReaderAppearance.storyHeaderFeedBarColor,
        barSize: String = ReaderAppearance.storyHeaderFeedBarSize
    ) -> StoryFeedBarSpec {
        let theme = ThemeManager.shared
        let isDarkTheme = theme?.isDarkTheme == true
        let paper = theme?.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFBF5E8, mediumRGB: 0x2E2E2E, darkRGB: 0x1E1E1E) ?? .systemBackground
        let themeInk = theme?.color(fromLightRGB: 0x1B1A18, sepiaRGB: 0x2B2318, mediumRGB: 0xECEAE3, darkRGB: 0xECEAE3) ?? .label
        let themeRule = theme?.color(fromLightRGB: 0xE2E0D8, sepiaRGB: 0xDDD2BD, mediumRGB: 0x454542, darkRGB: 0x3A3936) ?? .separator
        let nightBase = theme?.color(fromLightRGB: 0x1D1C1A, sepiaRGB: 0x2B2318, mediumRGB: 0x181817, darkRGB: 0x0F0F0E) ?? UIColor(white: 0.1, alpha: 1)

        let siteColor = StoryBandFeedBarView.color(fromHex: StoryHeaderLayout.siteColor(feed: feed))
        let siteAccent: UIColor
        if isDarkTheme {
            siteAccent = ReaderAppearance.mix(siteColor, toward: .white) { color in
                (ReaderAppearance.luminance(color) + 0.05) / (ReaderAppearance.luminance(paper) + 0.05) >= 3.2
            }
        } else {
            siteAccent = ReaderAppearance.mix(siteColor, toward: .black) { color in
                (ReaderAppearance.luminance(paper) + 0.05) / (ReaderAppearance.luminance(color) + 0.05) >= 3.2
            }
        }

        func legibleInk(on bg: UIColor, prefersBlack: Bool? = nil) -> UIColor {
            let bgL = ReaderAppearance.luminance(bg) + 0.05
            let blackC = bgL / 0.05
            let whiteC = 1.05 / bgL
            if let prefersBlack {
                if prefersBlack && blackC >= 4.5 { return UIColor(white: 0.07, alpha: 1) }
                if !prefersBlack && whiteC >= 4.5 { return .white }
            }
            return blackC >= whiteC ? UIColor(white: 0.07, alpha: 1) : .white
        }

        let bg: UIColor
        var gradient: [UIColor]? = nil
        let siteInk: UIColor
        let titleInk: UIColor
        var textShadowColor: UIColor? = nil
        let ruleColor: UIColor
        let isClassicStandard = (headerStyle == "standard" && headerVariant == "default")

        let fadeHex = (feed?["favicon_fade"] as? String)
        let borderHex = (feed?["favicon_border"] as? String)
        let hasValidFade = fadeHex != nil && fadeHex!.range(of: "^[0-9a-fA-F]{6}$", options: .regularExpression) != nil
        let hasValidBorder = borderHex != nil && borderHex!.range(of: "^[0-9a-fA-F]{6}$", options: .regularExpression) != nil
        let fadeColor = hasValidFade ? StoryBandFeedBarView.color(fromHex: fadeHex) : ReaderAppearance.mix(siteColor, .white, amount: 0.24)
        let borderColor = hasValidBorder ? StoryBandFeedBarView.color(fromHex: borderHex) : nil

        switch colorIntensity {
        case "soft":
            let washAmount: CGFloat = isDarkTheme ? 0.20 : 0.14
            bg = ReaderAppearance.mix(paper, siteColor, amount: washAmount)
            if isDarkTheme {
                siteInk = ReaderAppearance.mix(siteColor, toward: .white) { color in
                    (ReaderAppearance.luminance(color) + 0.05) / (ReaderAppearance.luminance(bg) + 0.05) >= 4.8
                }
            } else {
                siteInk = ReaderAppearance.mix(siteColor, toward: .black) { color in
                    (ReaderAppearance.luminance(bg) + 0.05) / (ReaderAppearance.luminance(color) + 0.05) >= 4.8
                }
            }
            titleInk = ReaderAppearance.mix(bg, themeInk, amount: 0.74)
            ruleColor = ReaderAppearance.mix(themeRule, siteAccent, amount: 0.45)
            if isClassicStandard {
                gradient = [ReaderAppearance.mix(bg, .white, amount: 0.14), bg]
            }
        case "medium":
            let raw = ReaderAppearance.mix(paper, siteColor, amount: isDarkTheme ? 0.38 : 0.32)
            if isDarkTheme {
                bg = ReaderAppearance.mix(raw, toward: .black) { color in
                    1.05 / (ReaderAppearance.luminance(color) + 0.05) >= 6.5
                }
                siteInk = UIColor(red: 0.96, green: 0.955, blue: 0.935, alpha: 1)
                titleInk = siteInk.withAlphaComponent(0.78)
            } else {
                bg = ReaderAppearance.mix(raw, toward: .white) { color in
                    (ReaderAppearance.luminance(color) + 0.05) / 0.05 >= 8.0
                }
                siteInk = UIColor(red: 0.095, green: 0.09, blue: 0.082, alpha: 1)
                titleInk = siteInk.withAlphaComponent(0.72)
            }
            ruleColor = ReaderAppearance.mix(bg, siteAccent, amount: 0.50)
            if isClassicStandard {
                gradient = [ReaderAppearance.mix(bg, .white, amount: 0.14), bg]
            }
        case "dark":
            if headerStyle == "poster" && headerVariant == "night" {
                let hi = ReaderAppearance.mix(nightBase, siteColor, amount: 0.28)
                bg = nightBase
                gradient = [nightBase, hi]
            } else {
                let posterHi = ReaderAppearance.mix(siteColor, toward: .black) { color in
                    1.05 / (ReaderAppearance.luminance(color) + 0.05) >= 6.5
                }
                let posterLo = ReaderAppearance.mix(posterHi, UIColor(red: 0.035, green: 0.035, blue: 0.043, alpha: 1), amount: 0.38)
                bg = posterHi
                gradient = isClassicStandard
                    ? [ReaderAppearance.mix(posterHi, .white, amount: 0.18), posterLo]
                    : [posterHi, posterLo]
            }
            siteInk = .white
            titleInk = UIColor.white.withAlphaComponent(0.78)
            ruleColor = ReaderAppearance.mix(UIColor.white.withAlphaComponent(0.22), siteColor, amount: 0.45)
        default: // "rich"
            bg = siteColor
            let prefersBlack = (feed?["favicon_text_color"] as? String) == "black"
            let ink = legibleInk(on: siteColor, prefersBlack: prefersBlack)
            siteInk = ink
            let muted = ReaderAppearance.mix(siteColor, ink, amount: 0.88)
            let bgL = ReaderAppearance.luminance(siteColor) + 0.05
            let mutedL = ReaderAppearance.luminance(muted) + 0.05
            let ratio = max(bgL, mutedL) / min(bgL, mutedL)
            titleInk = ratio >= 4.5 ? ink.withAlphaComponent(0.84) : ink
            if isClassicStandard {
                // Classic gradient restores the NewsBlur favicon_fade -> favicon_color gradient + engraved shadow.
                gradient = [fadeColor, siteColor]
                ruleColor = borderColor ?? (ink == .white ? UIColor.black.withAlphaComponent(0.18) : UIColor.black.withAlphaComponent(0.16))
                textShadowColor = ink == .white
                    ? (borderColor ?? UIColor.black.withAlphaComponent(0.28))
                    : fadeColor.withAlphaComponent(0.55)
            } else {
                ruleColor = ink == .white ? UIColor.black.withAlphaComponent(0.16) : UIColor.black.withAlphaComponent(0.18)
            }
        }

        let barHeight: CGFloat
        let baseFontSize: CGFloat
        let iconSize: CGFloat
        switch barSize {
        case "slim":
            barHeight = 26
            baseFontSize = 12.5
            iconSize = 14
        case "tall":
            barHeight = 36
            baseFontSize = 14
            iconSize = 16
        default: // "regular"
            barHeight = 34
            baseFontSize = 13
            iconSize = 16
        }

        var iconRadius: CGFloat = 2
        var siteFont = UIFont(name: "WhitneySSm-Semibold", size: baseFontSize)
            ?? UIFont(name: "WhitneySSm-Medium", size: baseFontSize)
            ?? .systemFont(ofSize: baseFontSize, weight: .semibold)
        var titleFont = UIFont(name: "WhitneySSm-Book", size: max(11.5, baseFontSize - 0.5))
            ?? .systemFont(ofSize: max(11.5, baseFontSize - 0.5), weight: .regular)
        var dateFont = UIFont(name: "WhitneySSm-Book", size: max(11, baseFontSize - 1.5))
            ?? .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .regular)
        var uppercaseSite = false
        var centered = false
        var separator = "·"
        var topAccentHeight: CGFloat = 0
        var bottomRule: BottomRule = (colorIntensity == "rich" && !isClassicStandard) ? .none : .hairline
        var leadingAccent: LeadingAccent = .none
        var dateStyle: DateStyle = .plain
        var pillSiteBg: UIColor? = nil

        switch headerStyle {
        case "reader":
            uppercaseSite = true
            siteFont = .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .bold)
            if headerVariant == "ledger" {
                dateFont = .monospacedDigitSystemFont(ofSize: max(11, baseFontSize - 1.5), weight: .regular)
            }
        case "byline":
            iconRadius = (headerVariant == "emblem") ? 4 : (iconSize / 2)
        case "quiet":
            centered = (headerVariant != "left-aligned")
            titleFont = UIFont(name: "Georgia-Italic", size: baseFontSize) ?? .italicSystemFont(ofSize: baseFontSize)
        case "terminal":
            siteFont = .monospacedSystemFont(ofSize: max(11, baseFontSize - 0.5), weight: .semibold)
            titleFont = .monospacedSystemFont(ofSize: max(11, baseFontSize - 1), weight: .regular)
            dateFont = .monospacedSystemFont(ofSize: max(10.5, baseFontSize - 1.5), weight: .regular)
            separator = "/"
            bottomRule = .dashed
        case "gazette":
            uppercaseSite = true
            siteFont = UIFont(name: "Georgia-Bold", size: max(11, baseFontSize - 1.5)) ?? .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .bold)
            titleFont = UIFont(name: "Georgia", size: baseFontSize) ?? titleFont
            dateStyle = .uppercase
            bottomRule = (headerVariant == "single-rule") ? .thick : .doubleRule
        case "section":
            uppercaseSite = true
            siteFont = .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .bold)
            if headerVariant == "pill" {
                pillSiteBg = siteInk.withAlphaComponent(0.11)
            }
        case "margin":
            uppercaseSite = true
            siteFont = .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .bold)
            if headerVariant != "no-rule" {
                leadingAccent = .bar(width: 3)
            }
        case "dateline":
            dateStyle = (headerVariant == "filled-leaf") ? .filledPill : .outlinedPill
        case "dossier":
            uppercaseSite = true
            siteFont = .monospacedSystemFont(ofSize: max(10.5, baseFontSize - 2), weight: .bold)
            dateFont = .monospacedSystemFont(ofSize: max(10.5, baseFontSize - 2), weight: .regular)
            separator = "|"
            bottomRule = .thick
        case "tinted":
            topAccentHeight = (headerVariant == "strong-bar") ? 5 : 3
        case "spine":
            leadingAccent = (headerVariant == "inset") ? .insetPill(width: 5) : .bar(width: 6)
        case "card", "overlap":
            iconRadius = 4
        case "splithero":
            uppercaseSite = true
            siteFont = .systemFont(ofSize: max(11, baseFontSize - 1.5), weight: .bold)
            titleFont = UIFont(name: "Georgia", size: baseFontSize) ?? titleFont
        default:
            break
        }

        let slimStripColor = (colorIntensity == "soft" || colorIntensity == "medium") ? siteAccent : bg

        return StoryFeedBarSpec(
            backgroundColor: bg,
            gradientColors: gradient,
            siteInk: siteInk,
            titleInk: titleInk,
            textShadowColor: textShadowColor,
            ruleColor: ruleColor,
            siteAccentColor: siteAccent,
            barHeight: barHeight,
            slimStripHeight: 10,
            slimStripColor: slimStripColor,
            iconSize: iconSize,
            iconCornerRadius: iconRadius,
            siteFont: siteFont,
            titleFont: titleFont,
            dateFont: dateFont,
            uppercaseSite: uppercaseSite,
            centered: centered,
            titleSeparator: separator,
            topAccentHeight: topAccentHeight,
            bottomRule: bottomRule,
            leadingAccent: leadingAccent,
            dateStyle: dateStyle,
            pillSiteBackground: pillSiteBg
        )
    }

    static func formattedDate(forTimestamp timestamp: TimeInterval, headerStyle: String) -> String {
        let date = Date(timeIntervalSince1970: timestamp)
        let forms = StoryHeaderLayout.dateForms(for: date, now: Date())
        switch headerStyle {
        case "terminal":
            return forms.sortable
        case "reader", "gazette", "margin", "dateline", "dossier", "splithero":
            return forms.short
        default:
            return Utilities.formatLongDate(fromTimestamp: Int(timestamp)) ?? forms.short
        }
    }

    static func plainStoryTitle(from rawHTML: String?) -> String {
        guard let raw = rawHTML, !raw.isEmpty else { return "" }
        let stripped = raw.replacingOccurrences(of: "<[^>]+>", with: "", options: .regularExpression)
        return stripped
            .replacingOccurrences(of: "&amp;", with: "&")
            .replacingOccurrences(of: "&lt;", with: "<")
            .replacingOccurrences(of: "&gt;", with: ">")
            .replacingOccurrences(of: "&quot;", with: "\"")
            .replacingOccurrences(of: "&#39;", with: "'")
            .replacingOccurrences(of: "&#8217;", with: "’")
            .replacingOccurrences(of: "&#8216;", with: "‘")
            .replacingOccurrences(of: "&#8220;", with: "“")
            .replacingOccurrences(of: "&#8221;", with: "”")
            .replacingOccurrences(of: "&nbsp;", with: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

/// StoryHeaderLayout.swift: unified sticky site-colored feed bar pinned over the top of a story
/// (StoryDetailObjCViewController.m drawFeedGradient) across all 17 Story Detail styles.
/// Supports Soft/Medium/Rich/Dark color intensities, Slim/Regular/Tall heights, Top & On scroll modes,
/// optional favicon/site/scrolled story title/date, and per-style rules/accents.
/// Uses pure manual frame layout in layoutSubviews() so moving the bar inside WKWebView during scroll never
/// dirties Auto Layout on StoryDetailObjCViewController.
@objcMembers
final class StoryBandFeedBarView: UIView {
    /// StoryHeaderLayout.swift: matches storyDetailView.css `--sd-site` fallback when a feed has no valid hex color.
    private static let fallbackSiteColor = UIColor(
        red: CGFloat(0x6F) / 255.0,
        green: CGFloat(0x6E) / 255.0,
        blue: CGFloat(0x68) / 255.0,
        alpha: 1.0
    )

    private static let faviconSpacing: CGFloat = 7
    private static let dateSpacing: CGFloat = 12
    private static let titleSpacing: CGFloat = 8

    private let spec: StoryFeedBarSpec
    private let horizontalPadding: CGFloat
    private let river: Bool
    private let barMode: String
    private let showsIcon: Bool
    private let showsSite: Bool
    private let showsTitleOption: Bool
    private let showsDateOption: Bool
    private let rawSiteTitle: String
    private let rawStoryTitle: String
    private let rawDateText: String

    private let backgroundFillView: UIView
    private let gradientLayer: CAGradientLayer?
    private let topAccentLayer: CALayer?
    private let leadingAccentLayer: CALayer?
    private let bottomRuleLayer: CAShapeLayer?
    private let bottomRuleSecondLayer: CALayer?
    private let sitePillBackgroundLayer: CALayer?
    private let faviconView: UIImageView?
    private let titleLabel: UILabel?
    private let storyTitleLabel: UILabel?
    private let dateLabel: UILabel?

    private let curtainMaskLayer: CALayer = {
        let mask = CALayer()
        mask.backgroundColor = UIColor.black.cgColor
        return mask
    }()
    private var currentCoverY: CGFloat = 0

    private(set) var isHeaderScrolled: Bool = false

    @objc var isOnScrollMode: Bool { barMode == "scroll" }

    /// Full height of the bar when showing text (vs slim strip height in single-feed Top mode at rest).
    @objc var expandedBarHeight: CGFloat { spec.barHeight }

    /// Current height accounting for single-feed slim accent strip vs expanded content bar.
    @objc var currentBarHeight: CGFloat {
        showsDetailsCurrently ? spec.barHeight : spec.slimStripHeight
    }

    private var showsDetailsCurrently: Bool {
        if barMode == "scroll" {
            return showsSite || showsIcon || showsTitleOption || showsDateOption
        }
        if river {
            return !rawSiteTitle.isEmpty || showsTitleOption || showsDateOption
        }
        // Single-feed Top mode: slim colored strip at rest; expands when scrolled if Story title or Date is enabled.
        return isHeaderScrolled && barMode == "top" && (showsTitleOption || showsDateOption)
    }

    /// Legacy Band initializer kept for compatibility with StoryDetailObjCViewController & ReaderAppearanceTests.
    @objc(initWithFrame:feed:favicon:dateText:showsDate:river:horizontalPadding:)
    convenience init(frame: CGRect,
                     feed: [AnyHashable: Any]?,
                     favicon: UIImage?,
                     dateText: String?,
                     showsDate: Bool,
                     river: Bool,
                     horizontalPadding: CGFloat) {
        self.init(
            frame: frame,
            feed: feed,
            favicon: favicon,
            storyTitle: nil,
            dateText: dateText,
            headerStyle: ReaderAppearance.value("sd_header"),
            headerVariant: ReaderAppearance.value("sd_variant"),
            barMode: ReaderAppearance.storyHeaderFeedBarMode,
            barColor: ReaderAppearance.storyHeaderFeedBarColor,
            barSize: ReaderAppearance.storyHeaderFeedBarSize,
            showsIcon: ReaderAppearance.storyHeaderFeedBarShowsIcon,
            showsSite: ReaderAppearance.storyHeaderFeedBarShowsSite,
            showsTitle: ReaderAppearance.storyHeaderFeedBarShowsTitle,
            showsDate: showsDate,
            river: river,
            horizontalPadding: horizontalPadding
        )
    }

    /// Full Feed bar initializer used across all 17 Story Detail styles.
    @objc(initWithFrame:feed:favicon:storyTitle:timestamp:river:horizontalPadding:)
    convenience init(frame: CGRect,
                     feed: [AnyHashable: Any]?,
                     favicon: UIImage?,
                     storyTitle: String?,
                     timestamp: TimeInterval,
                     river: Bool,
                     horizontalPadding: CGFloat) {
        let headerStyle = ReaderAppearance.value("sd_header")
        let formattedDate = StoryFeedBarSpec.formattedDate(forTimestamp: timestamp, headerStyle: headerStyle)
        self.init(
            frame: frame,
            feed: feed,
            favicon: favicon,
            storyTitle: storyTitle,
            dateText: formattedDate,
            headerStyle: headerStyle,
            headerVariant: ReaderAppearance.value("sd_variant"),
            barMode: ReaderAppearance.storyHeaderFeedBarMode,
            barColor: ReaderAppearance.storyHeaderFeedBarColor,
            barSize: ReaderAppearance.storyHeaderFeedBarSize,
            showsIcon: ReaderAppearance.storyHeaderFeedBarShowsIcon,
            showsSite: ReaderAppearance.storyHeaderFeedBarShowsSite,
            showsTitle: ReaderAppearance.storyHeaderFeedBarShowsTitle,
            showsDate: ReaderAppearance.storyHeaderFeedBarShowsDate,
            river: river,
            horizontalPadding: horizontalPadding
        )
    }

    init(frame: CGRect,
         feed: [AnyHashable: Any]?,
         favicon: UIImage?,
         storyTitle: String?,
         dateText: String?,
         headerStyle: String,
         headerVariant: String,
         barMode: String,
         barColor: String,
         barSize: String,
         showsIcon: Bool,
         showsSite: Bool,
         showsTitle: Bool,
         showsDate: Bool,
         river: Bool,
         horizontalPadding: CGFloat) {
        let resolvedSpec = StoryFeedBarSpec.resolve(
            feed: feed,
            headerStyle: headerStyle,
            headerVariant: headerVariant,
            colorIntensity: barColor,
            barSize: barSize
        )
        self.spec = resolvedSpec
        self.horizontalPadding = horizontalPadding
        self.river = river
        self.barMode = barMode
        self.showsIcon = showsIcon
        self.showsSite = showsSite
        self.showsTitleOption = showsTitle
        self.showsDateOption = showsDate
        let siteTitle = (feed?["feed_title"] as? String) ?? ""
        self.rawSiteTitle = siteTitle
        self.rawStoryTitle = StoryFeedBarSpec.plainStoryTitle(from: storyTitle)
        self.rawDateText = dateText ?? ""

        let initialShowsDetails = (barMode == "scroll") || (river && !siteTitle.isEmpty)
        let initialHeight = initialShowsDetails ? resolvedSpec.barHeight : resolvedSpec.slimStripHeight

        let bgView = UIView(frame: CGRect(x: 0, y: 0, width: frame.size.width, height: initialHeight))
        bgView.backgroundColor = initialShowsDetails ? resolvedSpec.backgroundColor : resolvedSpec.slimStripColor
        bgView.isOpaque = true
        bgView.isUserInteractionEnabled = false
        self.backgroundFillView = bgView

        if let gradColors = resolvedSpec.gradientColors, gradColors.count >= 2 {
            let gl = CAGradientLayer()
            gl.colors = gradColors.map(\.cgColor)
            if headerStyle == "standard" {
                gl.startPoint = CGPoint(x: 0.5, y: 0)
                gl.endPoint = CGPoint(x: 0.5, y: 1)
            } else {
                gl.startPoint = CGPoint(x: 0, y: 0)
                gl.endPoint = CGPoint(x: 1, y: 1)
            }
            bgView.layer.addSublayer(gl)
            self.gradientLayer = gl
        } else {
            self.gradientLayer = nil
        }

        if resolvedSpec.topAccentHeight > 0 {
            let layer = CALayer()
            layer.backgroundColor = resolvedSpec.siteAccentColor.cgColor
            self.topAccentLayer = layer
        } else {
            self.topAccentLayer = nil
        }

        switch resolvedSpec.leadingAccent {
        case .none:
            self.leadingAccentLayer = nil
        case .bar, .insetPill:
            let layer = CALayer()
            layer.backgroundColor = resolvedSpec.siteAccentColor.cgColor
            self.leadingAccentLayer = layer
        }

        switch resolvedSpec.bottomRule {
        case .none:
            self.bottomRuleLayer = nil
            self.bottomRuleSecondLayer = nil
        case .hairline, .thick:
            let layer = CAShapeLayer()
            layer.fillColor = resolvedSpec.ruleColor.cgColor
            self.bottomRuleLayer = layer
            self.bottomRuleSecondLayer = nil
        case .doubleRule:
            let l1 = CAShapeLayer()
            l1.fillColor = resolvedSpec.siteInk.withAlphaComponent(0.55).cgColor
            let l2 = CALayer()
            l2.backgroundColor = resolvedSpec.siteInk.withAlphaComponent(0.55).cgColor
            self.bottomRuleLayer = l1
            self.bottomRuleSecondLayer = l2
        case .dashed:
            let layer = CAShapeLayer()
            layer.strokeColor = resolvedSpec.ruleColor.cgColor
            layer.fillColor = nil
            layer.lineWidth = 1
            layer.lineDashPattern = [4, 3]
            self.bottomRuleLayer = layer
            self.bottomRuleSecondLayer = nil
        }

        if let pillBg = resolvedSpec.pillSiteBackground {
            let layer = CALayer()
            layer.backgroundColor = pillBg.cgColor
            self.sitePillBackgroundLayer = layer
        } else {
            self.sitePillBackgroundLayer = nil
        }

        if let favicon, showsIcon {
            let iconView = UIImageView(image: favicon)
            iconView.contentMode = .scaleAspectFit
            iconView.clipsToBounds = true
            iconView.layer.cornerRadius = resolvedSpec.iconCornerRadius
            iconView.isUserInteractionEnabled = false
            self.faviconView = iconView
        } else {
            self.faviconView = nil
        }

        let siteLabel = UILabel()
        siteLabel.accessibilityIdentifier = "story-band-feed-title"
        siteLabel.text = resolvedSpec.uppercaseSite ? siteTitle.uppercased() : siteTitle
        siteLabel.font = resolvedSpec.siteFont
        siteLabel.textColor = resolvedSpec.siteInk
        if let shadow = resolvedSpec.textShadowColor {
            siteLabel.shadowColor = shadow
            siteLabel.shadowOffset = CGSize(width: 0, height: 1)
        }
        siteLabel.numberOfLines = 1
        siteLabel.lineBreakMode = .byTruncatingTail
        siteLabel.textAlignment = NBLocalization.isRightToLeft ? .right : .left
        siteLabel.isUserInteractionEnabled = false
        self.titleLabel = siteLabel

        let storyLabel = UILabel()
        storyLabel.accessibilityIdentifier = "story-feed-bar-story-title"
        storyLabel.font = resolvedSpec.titleFont
        storyLabel.textColor = resolvedSpec.titleInk
        storyLabel.numberOfLines = 1
        storyLabel.lineBreakMode = .byTruncatingTail
        storyLabel.textAlignment = NBLocalization.isRightToLeft ? .right : .left
        storyLabel.isUserInteractionEnabled = false
        self.storyTitleLabel = storyLabel

        let dateLbl = UILabel()
        dateLbl.accessibilityIdentifier = "story-band-feed-date"
        dateLbl.text = resolvedSpec.dateStyle == .uppercase ? self.rawDateText.uppercased() : self.rawDateText
        dateLbl.font = resolvedSpec.dateFont
        switch resolvedSpec.dateStyle {
        case .filledPill:
            dateLbl.textColor = .white
            dateLbl.backgroundColor = resolvedSpec.siteAccentColor
            dateLbl.layer.cornerRadius = 4
            dateLbl.clipsToBounds = true
            dateLbl.textAlignment = .center
        case .outlinedPill:
            dateLbl.textColor = resolvedSpec.titleInk
            dateLbl.layer.borderColor = resolvedSpec.ruleColor.cgColor
            dateLbl.layer.borderWidth = 1
            dateLbl.layer.cornerRadius = 4
            dateLbl.clipsToBounds = true
            dateLbl.textAlignment = .center
        default:
            dateLbl.textColor = resolvedSpec.titleInk
            dateLbl.textAlignment = NBLocalization.isRightToLeft ? .left : .right
        }
        dateLbl.numberOfLines = 1
        dateLbl.allowsDefaultTighteningForTruncation = true
        dateLbl.lineBreakMode = .byTruncatingTail
        dateLbl.isUserInteractionEnabled = false
        self.dateLabel = dateLbl

        super.init(frame: CGRect(x: frame.origin.x, y: frame.origin.y, width: frame.size.width, height: initialHeight))

        isOpaque = true
        clipsToBounds = true
        accessibilityIdentifier = "story-band-feed-bar"
        backgroundColor = initialShowsDetails ? resolvedSpec.backgroundColor : resolvedSpec.slimStripColor

        addSubview(bgView)
        if let sitePillBackgroundLayer { layer.addSublayer(sitePillBackgroundLayer) }
        if let faviconView { addSubview(faviconView) }
        addSubview(siteLabel)
        addSubview(storyLabel)
        addSubview(dateLbl)
        if let topAccentLayer { layer.addSublayer(topAccentLayer) }
        if let leadingAccentLayer { layer.addSublayer(leadingAccentLayer) }
        if let bottomRuleLayer { layer.addSublayer(bottomRuleLayer) }
        if let bottomRuleSecondLayer { layer.addSublayer(bottomRuleSecondLayer) }

        if barMode == "scroll" {
            currentCoverY = initialHeight
            isHidden = true
            isUserInteractionEnabled = false
        }

        updateVisibilityAndStoryTitleText()
        layoutContent()
    }

    required init?(coder: NSCoder) {
        fatalError("StoryBandFeedBarView in StoryHeaderLayout.swift is constructed programmatically")
    }

    /// StoryHeaderLayout.swift: 1:1 physical curtain-reveal synced directly to WKWebView scroll.
    /// When `barMode == "scroll"`, the stationary bar sits visually underneath the story header and
    /// uncovers pixel-for-pixel from bottom to top as the header lifts off it (no jarring pop-in animation).
    @objc func updateScrollReveal(headerHeight: CGFloat, scrolledAmount: CGFloat) {
        let effectiveHeader = max(headerHeight, spec.barHeight + 24)
        if barMode == "scroll" {
            let headerBottom = effectiveHeader - scrolledAmount
            let coverY = min(max(headerBottom, 0), spec.barHeight)
            currentCoverY = coverY
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            if coverY >= spec.barHeight - 0.5 {
                isHidden = true
                isUserInteractionEnabled = false
                if layer.mask != nil { layer.mask = nil }
                isHeaderScrolled = false
            } else if coverY <= 0.5 {
                isHidden = false
                isUserInteractionEnabled = (river || !rawSiteTitle.isEmpty)
                if layer.mask != nil { layer.mask = nil }
                isHeaderScrolled = true
            } else {
                isHidden = false
                isUserInteractionEnabled = false
                curtainMaskLayer.frame = CGRect(x: 0, y: coverY, width: bounds.width, height: max(0, bounds.height - coverY))
                if layer.mask !== curtainMaskLayer {
                    layer.mask = curtainMaskLayer
                }
                isHeaderScrolled = false
            }
            CATransaction.commit()
            return
        }

        if layer.mask != nil {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layer.mask = nil
            CATransaction.commit()
        }
        isHidden = false
        isUserInteractionEnabled = river || !rawSiteTitle.isEmpty
        let scrolledPastHeader = (barMode == "top") && (scrolledAmount >= max(effectiveHeader - 2, 1))
        setHeaderScrolled(scrolledPastHeader, animated: false)
    }

    @objc func setHeaderScrolled(_ scrolled: Bool, animated: Bool) {
        guard scrolled != isHeaderScrolled else { return }
        isHeaderScrolled = scrolled
        updateVisibilityAndStoryTitleText()

        let targetHeight = currentBarHeight
        if abs(bounds.height - targetHeight) > 0.5 {
            var newFrame = frame
            newFrame.size.height = targetHeight
            frame = newFrame
        }
        layoutContent()

        if barMode == "scroll" {
            currentCoverY = scrolled ? 0 : spec.barHeight
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layer.mask = nil
            isHidden = !scrolled
            isUserInteractionEnabled = scrolled && (river || !rawSiteTitle.isEmpty)
            CATransaction.commit()
        }
    }

    private func updateVisibilityAndStoryTitleText() {
        let details = showsDetailsCurrently
        backgroundFillView.backgroundColor = details ? spec.backgroundColor : spec.slimStripColor
        backgroundColor = details ? spec.backgroundColor : spec.slimStripColor
        gradientLayer?.isHidden = !details

        let showSiteText = details && showsSite && !rawSiteTitle.isEmpty && (river || barMode == "scroll")
        let showIconNow = details && showsIcon && faviconView != nil
        let showStoryNow = details && showsTitleOption && !rawStoryTitle.isEmpty
            && (barMode == "scroll" || (barMode == "top" && isHeaderScrolled))
        let showDateNow = details && showsDateOption && !rawDateText.isEmpty

        faviconView?.isHidden = !showIconNow
        titleLabel?.isHidden = !showSiteText
        dateLabel?.isHidden = !showDateNow
        sitePillBackgroundLayer?.isHidden = !showSiteText

        if showStoryNow {
            let prefix = showSiteText ? "\(spec.titleSeparator)  " : ""
            storyTitleLabel?.text = prefix + rawStoryTitle
            storyTitleLabel?.isHidden = false
        } else {
            storyTitleLabel?.isHidden = true
        }
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layoutContent()
    }

    /// StoryHeaderLayout.swift: lays out background fill, style rules, favicon, site title, scrolled story
    /// title, and optional date with pure frame geometry in both LTR and RTL so WKWebView never re-enters
    /// Auto Layout during scroll.
    private func layoutContent() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        defer { CATransaction.commit() }

        backgroundFillView.frame = bounds
        gradientLayer?.frame = bounds
        if layer.mask === curtainMaskLayer {
            curtainMaskLayer.frame = CGRect(x: 0, y: currentCoverY, width: bounds.width, height: max(0, bounds.height - currentCoverY))
        }

        let details = showsDetailsCurrently
        topAccentLayer?.isHidden = !details
        leadingAccentLayer?.isHidden = !details
        bottomRuleLayer?.isHidden = !details
        bottomRuleSecondLayer?.isHidden = !details

        let rightToLeft = NBLocalization.isRightToLeft

        if let topAccentLayer {
            topAccentLayer.frame = CGRect(x: 0, y: 0, width: bounds.width, height: spec.topAccentHeight)
        }

        var extraLeadingInset: CGFloat = 0
        if let leadingAccentLayer {
            switch spec.leadingAccent {
            case .bar(let width):
                let x = rightToLeft ? (bounds.width - width) : 0
                leadingAccentLayer.frame = CGRect(x: x, y: 0, width: width, height: bounds.height)
                leadingAccentLayer.cornerRadius = 0
                extraLeadingInset = width
            case .insetPill(let width):
                let insetX: CGFloat = 12
                let x = rightToLeft ? (bounds.width - insetX - width) : insetX
                let padY: CGFloat = 6
                leadingAccentLayer.frame = CGRect(x: x, y: padY, width: width, height: max(4, bounds.height - padY * 2))
                leadingAccentLayer.cornerRadius = width / 2
                extraLeadingInset = insetX + width + 4
            case .none:
                break
            }
        }

        if let bottomRuleLayer {
            switch spec.bottomRule {
            case .hairline:
                bottomRuleLayer.frame = CGRect(x: 0, y: bounds.height - 1, width: bounds.width, height: 1)
                bottomRuleLayer.path = UIBezierPath(rect: CGRect(x: 0, y: 0, width: bounds.width, height: 1)).cgPath
            case .thick:
                bottomRuleLayer.frame = CGRect(x: 0, y: bounds.height - 1.5, width: bounds.width, height: 1.5)
                bottomRuleLayer.path = UIBezierPath(rect: CGRect(x: 0, y: 0, width: bounds.width, height: 1.5)).cgPath
            case .doubleRule:
                bottomRuleLayer.frame = CGRect(x: 0, y: bounds.height - 3.5, width: bounds.width, height: 1)
                bottomRuleLayer.path = UIBezierPath(rect: CGRect(x: 0, y: 0, width: bounds.width, height: 1)).cgPath
                bottomRuleSecondLayer?.frame = CGRect(x: 0, y: bounds.height - 1, width: bounds.width, height: 1)
            case .dashed:
                bottomRuleLayer.frame = CGRect(x: 0, y: bounds.height - 1, width: bounds.width, height: 1)
                let path = UIBezierPath()
                path.move(to: CGPoint(x: 0, y: 0.5))
                path.addLine(to: CGPoint(x: bounds.width, y: 0.5))
                bottomRuleLayer.path = path.cgPath
            case .none:
                break
            }
        }

        guard details else {
            sitePillBackgroundLayer?.isHidden = true
            return
        }

        let padding = bounds.width < 300 ? min(12, horizontalPadding) : horizontalPadding
        let startInset = min(max(padding, extraLeadingInset + 8), bounds.width / 2)
        let endInset = min(padding, bounds.width / 2)
        let contentMinX = rightToLeft ? endInset : startInset
        let contentMaxX = max(contentMinX, bounds.width - (rightToLeft ? startInset : endInset))
        let contentWidth = max(0, contentMaxX - contentMinX)
        let centerYOffset = spec.topAccentHeight * 0.5

        titleLabel?.textAlignment = rightToLeft ? .right : .left
        storyTitleLabel?.textAlignment = rightToLeft ? .right : .left
        if spec.dateStyle == .plain || spec.dateStyle == .uppercase {
            dateLabel?.textAlignment = rightToLeft ? .left : .right
        }

        let hasIcon = (faviconView?.isHidden == false) && contentWidth > 0
        let hasSite = (titleLabel?.isHidden == false) && contentWidth > 0
        let hasStory = (storyTitleLabel?.isHidden == false) && contentWidth > 0
        let hasDate = (dateLabel?.isHidden == false) && contentWidth > 0

        let iconSize = spec.iconSize
        let iconWidth = hasIcon ? min(iconSize, contentWidth) : 0
        let iconGap = (hasIcon && (hasSite || hasStory)) ? Self.faviconSpacing : 0

        // Measure Date on the trailing side first
        var dateWidth: CGFloat = 0
        var dateHeight: CGFloat = 0
        let datePadX: CGFloat = (spec.dateStyle == .outlinedPill || spec.dateStyle == .filledPill) ? 14 : 0
        let datePadY: CGFloat = (spec.dateStyle == .outlinedPill || spec.dateStyle == .filledPill) ? 4 : 0
        if hasDate, let dateLabel {
            let measured = dateLabel.sizeThatFits(CGSize(width: CGFloat.greatestFiniteMagnitude, height: bounds.height))
            dateWidth = min(ceil(measured.width) + datePadX, floor(contentWidth * 0.36))
            dateHeight = min(bounds.height - 4, ceil(measured.height) + datePadY)
        }
        let dateBlockWidth = hasDate && dateWidth > 0 ? (dateWidth + Self.dateSpacing) : 0
        let availableLeft = max(0, contentWidth - dateBlockWidth)

        // Measure Site name (caps at 45% when Story title is also showing so neither starves)
        var siteWidth: CGFloat = 0
        var siteHeight: CGFloat = 0
        if hasSite, let titleLabel {
            let measured = titleLabel.sizeThatFits(CGSize(width: CGFloat.greatestFiniteMagnitude, height: bounds.height))
            let maxSite = hasStory ? floor((availableLeft - iconWidth - iconGap) * 0.45) : max(0, availableLeft - iconWidth - iconGap)
            siteWidth = min(ceil(measured.width), max(0, maxSite))
            siteHeight = min(bounds.height, ceil(measured.height))
        }

        let storyGap = (hasStory && hasSite) ? Self.titleSpacing : 0
        var storyWidth: CGFloat = 0
        var storyHeight: CGFloat = 0
        if hasStory, let storyTitleLabel {
            let measured = storyTitleLabel.sizeThatFits(CGSize(width: CGFloat.greatestFiniteMagnitude, height: bounds.height))
            let maxStory = max(0, availableLeft - iconWidth - iconGap - siteWidth - storyGap)
            storyWidth = spec.centered ? min(ceil(measured.width), maxStory) : maxStory
            storyHeight = min(bounds.height, ceil(measured.height))
        }

        let totalLeadGroupWidth = iconWidth + iconGap + siteWidth + storyGap + storyWidth
        let startOriginX: CGFloat
        if spec.centered && !hasDate {
            startOriginX = contentMinX + floor((contentWidth - totalLeadGroupWidth) / 2)
        } else {
            startOriginX = contentMinX
        }

        let midY = floor((bounds.height + centerYOffset) / 2)

        if rightToLeft {
            var cursor = spec.centered && !hasDate ? (contentMaxX - floor((contentWidth - totalLeadGroupWidth) / 2)) : contentMaxX
            if let faviconView {
                if hasIcon {
                    cursor -= iconWidth
                    faviconView.frame = CGRect(x: cursor, y: floor(midY - iconSize / 2), width: iconWidth, height: iconSize)
                    cursor -= iconGap
                } else {
                    faviconView.frame = .zero
                }
            }
            if let titleLabel {
                if hasSite {
                    cursor -= siteWidth
                    titleLabel.frame = CGRect(x: cursor, y: floor(midY - siteHeight / 2), width: siteWidth, height: siteHeight)
                    cursor -= storyGap
                } else {
                    titleLabel.frame = .zero
                }
            }
            if let storyTitleLabel {
                if hasStory && storyWidth > 0 {
                    cursor -= storyWidth
                    storyTitleLabel.frame = CGRect(x: cursor, y: floor(midY - storyHeight / 2), width: storyWidth, height: storyHeight)
                } else {
                    storyTitleLabel.frame = .zero
                }
            }
            if let dateLabel {
                if hasDate && dateWidth > 0 {
                    dateLabel.frame = CGRect(x: contentMinX, y: floor(midY - dateHeight / 2), width: dateWidth, height: dateHeight)
                } else {
                    dateLabel.frame = .zero
                }
            }
        } else {
            var cursor = startOriginX
            if let faviconView {
                if hasIcon {
                    faviconView.frame = CGRect(x: cursor, y: floor(midY - iconSize / 2), width: iconWidth, height: iconSize)
                    cursor += iconWidth + iconGap
                } else {
                    faviconView.frame = .zero
                }
            }
            if let titleLabel {
                if hasSite {
                    titleLabel.frame = CGRect(x: cursor, y: floor(midY - siteHeight / 2), width: siteWidth, height: siteHeight)
                    cursor += siteWidth + storyGap
                } else {
                    titleLabel.frame = .zero
                }
            }
            if let storyTitleLabel {
                if hasStory && storyWidth > 0 {
                    storyTitleLabel.frame = CGRect(x: cursor, y: floor(midY - storyHeight / 2), width: storyWidth, height: storyHeight)
                } else {
                    storyTitleLabel.frame = .zero
                }
            }
            if let dateLabel {
                if hasDate && dateWidth > 0 {
                    dateLabel.frame = CGRect(x: contentMaxX - dateWidth, y: floor(midY - dateHeight / 2), width: dateWidth, height: dateHeight)
                } else {
                    dateLabel.frame = .zero
                }
            }
        }

        if let sitePillBackgroundLayer, hasSite, let titleLabel {
            let unionFrame: CGRect
            if hasIcon, let faviconView {
                unionFrame = titleLabel.frame.union(faviconView.frame)
            } else {
                unionFrame = titleLabel.frame
            }
            let pillFrame = unionFrame.insetBy(dx: -7, dy: -2)
            sitePillBackgroundLayer.frame = pillFrame
            sitePillBackgroundLayer.cornerRadius = pillFrame.height / 2
            sitePillBackgroundLayer.isHidden = false
        } else {
            sitePillBackgroundLayer?.isHidden = true
        }
    }

    /// StoryHeaderLayout.swift: parses 3-, 6-, or 8-digit hex site colors, falling back to storyDetailView.css `--sd-site`.
    static func color(fromHex hex: String?) -> UIColor {
        guard let raw = hex?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return fallbackSiteColor
        }
        let digits = raw.hasPrefix("#") ? String(raw.dropFirst()) : raw
        guard digits.allSatisfy(\.isHexDigit), let value = UInt64(digits, radix: 16) else {
            return fallbackSiteColor
        }
        switch digits.count {
        case 3:
            let r = CGFloat(((value >> 8) & 0xF) * 17) / 255.0
            let g = CGFloat(((value >> 4) & 0xF) * 17) / 255.0
            let b = CGFloat((value & 0xF) * 17) / 255.0
            return UIColor(red: r, green: g, blue: b, alpha: 1.0)
        case 6:
            let r = CGFloat((value >> 16) & 0xFF) / 255.0
            let g = CGFloat((value >> 8) & 0xFF) / 255.0
            let b = CGFloat(value & 0xFF) / 255.0
            return UIColor(red: r, green: g, blue: b, alpha: 1.0)
        case 8:
            let r = CGFloat((value >> 24) & 0xFF) / 255.0
            let g = CGFloat((value >> 16) & 0xFF) / 255.0
            let b = CGFloat((value >> 8) & 0xFF) / 255.0
            let a = CGFloat(value & 0xFF) / 255.0
            return UIColor(red: r, green: g, blue: b, alpha: a)
        default:
            return fallbackSiteColor
        }
    }
}
