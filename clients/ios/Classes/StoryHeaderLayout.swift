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
        let lead = StoryHeaderLayout.leadImageURL(story: story)
        var attributes = ""
        if let lead {
            // storyDetailView.js newsblurMarkLeadImage finds the story's own copy of the image by either address,
            // and uses data-lead-label as the localized fallback accessible name when the image has no alt text.
            style += "--sd-lead: url(&quot;\(escape(StoryHeaderLayout.cssURL(lead.drawn)))&quot;);"
            attributes += " data-lead=\"\(escape(lead.drawn))\" data-lead-source=\"\(escape(lead.named))\""
                + " data-lead-label=\"\(escape(NBLocalization.text("Open lead image")))\""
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
            above += "<div class=\"NB-feed-story-kicker\"\(dirAuto)><bdi>\(escape(kicker))</bdi></div>"
        }
        let rawAuthor = ((story["story_authors"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let dossierAuthor = rawAuthor.isEmpty ? "—" : rawAuthor
        above += "<div class=\"NB-feed-story-dossier\">"
            + "<div class=\"NB-feed-story-dossier-cell NB-feed-story-dossier-source\">"
            + "<span class=\"NB-feed-story-dossier-k\">\(escape(NBLocalization.text("Source")))</span>"
            + "<span class=\"NB-feed-story-dossier-v\"\(dirAuto)>\(hasSite ? siteTitleMarkup : "—")</span></div>"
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

    /// The story's first image, which a layout can draw as its lead (stories.js image_url): the address the
    /// story names it by, and the one the header draws. A plain http address is drawn from its secure copy,
    /// since the story page is served as https.
    static func leadImageURL(story: [AnyHashable: Any]) -> (named: String, drawn: String)? {
        guard let first = (story["image_urls"] as? [Any])?.first as? String, !first.isEmpty else { return nil }
        var url = first
        if url.hasPrefix("http://"), let secure = (story["secure_image_urls"] as? [AnyHashable: Any])?[url] as? String,
           !secure.isEmpty {
            url = secure
        }
        guard let scheme = URL(string: url)?.scheme?.lowercased(), ["http", "https", "file"].contains(scheme) else { return nil }
        return (named: first, drawn: url)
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

/// StoryHeaderLayout.swift: sticky flat site-colored feed bar pinned over the top of a story for the Band header
/// layout (StoryDetailObjCViewController.m drawFeedGradient). Draws favicon, site title, and optional date in
/// multi-site views (36pt), or a flat 10pt color strip in a single feed.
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

    private static let faviconSize: CGFloat = 16
    private static let faviconSpacing: CGFloat = 8
    private static let dateSpacing: CGFloat = 12

    private let horizontalPadding: CGFloat
    private let backgroundFillView: UIView
    private let faviconView: UIImageView?
    private let titleLabel: UILabel?
    private let dateLabel: UILabel?

    @objc(initWithFrame:feed:favicon:dateText:showsDate:river:horizontalPadding:)
    init(frame: CGRect,
         feed: [AnyHashable: Any]?,
         favicon: UIImage?,
         dateText: String?,
         showsDate: Bool,
         river: Bool,
         horizontalPadding: CGFloat) {
        let siteTitle = (feed?["feed_title"] as? String) ?? ""
        let showsDetails = river && !siteTitle.isEmpty
        let barHeight: CGFloat = showsDetails ? 36 : 10
        let siteColor = StoryBandFeedBarView.color(fromHex: StoryHeaderLayout.siteColor(feed: feed))

        self.horizontalPadding = horizontalPadding

        // StoryHeaderLayout.swift: opaque fill subview keeps the flat solid site color above scrolling story content.
        let backgroundFillView = UIView(frame: CGRect(x: 0, y: 0, width: frame.size.width, height: barHeight))
        backgroundFillView.backgroundColor = siteColor
        backgroundFillView.isOpaque = true
        backgroundFillView.isUserInteractionEnabled = false
        self.backgroundFillView = backgroundFillView

        if showsDetails {
            // StoryHeaderLayout.swift draws the actual site color, which can outlast the feed's text hint.
            let background = ReaderAppearance.luminance(siteColor) + 0.05
            func isLegible(_ color: UIColor) -> Bool {
                let foreground = ReaderAppearance.luminance(color) + 0.05
                return max(background, foreground) / min(background, foreground) >= 4.5
            }

            let prefersBlack = (feed?["favicon_text_color"] as? String) == "black"
            let preferred: UIColor = prefersBlack ? .black : .white
            let ink: UIColor = isLegible(preferred) ? preferred : (prefersBlack ? .white : .black)

            if let favicon {
                let iconView = UIImageView(image: favicon)
                iconView.contentMode = .scaleAspectFit
                iconView.isUserInteractionEnabled = false
                self.faviconView = iconView
            } else {
                self.faviconView = nil
            }

            let titleLabel = UILabel()
            titleLabel.accessibilityIdentifier = "story-band-feed-title"
            titleLabel.text = siteTitle
            titleLabel.font = UIFont(name: "WhitneySSm-Medium", size: 14) ?? .systemFont(ofSize: 14, weight: .semibold)
            titleLabel.textColor = ink
            titleLabel.numberOfLines = 1
            titleLabel.lineBreakMode = .byTruncatingTail
            titleLabel.textAlignment = NBLocalization.isRightToLeft ? .right : .left
            titleLabel.isUserInteractionEnabled = false
            self.titleLabel = titleLabel

            let dateLabel = UILabel()
            dateLabel.accessibilityIdentifier = "story-band-feed-date"
            dateLabel.text = dateText
            dateLabel.font = UIFont(name: "WhitneySSm-Book", size: 12) ?? .systemFont(ofSize: 12, weight: .regular)
            let muted = ReaderAppearance.mix(siteColor, ink, amount: 0.9)
            dateLabel.textColor = isLegible(muted) ? ink.withAlphaComponent(0.9) : ink
            dateLabel.numberOfLines = 2
            dateLabel.allowsDefaultTighteningForTruncation = true
            dateLabel.lineBreakMode = .byTruncatingTail
            dateLabel.textAlignment = NBLocalization.isRightToLeft ? .left : .right
            dateLabel.isHidden = !showsDate || (dateText ?? "").isEmpty
            dateLabel.isUserInteractionEnabled = false
            self.dateLabel = dateLabel
        } else {
            self.faviconView = nil
            self.titleLabel = nil
            self.dateLabel = nil
        }

        super.init(frame: CGRect(x: frame.origin.x, y: frame.origin.y, width: frame.size.width, height: barHeight))

        isOpaque = true
        clipsToBounds = true
        accessibilityIdentifier = "story-band-feed-bar"
        backgroundColor = siteColor

        addSubview(backgroundFillView)
        if let faviconView { addSubview(faviconView) }
        if let titleLabel { addSubview(titleLabel) }
        if let dateLabel { addSubview(dateLabel) }

        layoutContent()
    }

    required init?(coder: NSCoder) {
        fatalError("StoryBandFeedBarView in StoryHeaderLayout.swift is constructed programmatically")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layoutContent()
    }

    /// StoryHeaderLayout.swift: lays out background fill, optional favicon, title, and optional date with pure
    /// frame geometry in both LTR and RTL so WKWebView never re-enters Auto Layout during scroll.
    private func layoutContent() {
        backgroundFillView.frame = bounds
        guard let titleLabel else { return }

        // StoryHeaderLayout.swift uses the phone margin in a narrow column so a long date can fit on two lines.
        let padding = bounds.width < 300 ? min(12, horizontalPadding) : horizontalPadding
        let inset = min(padding, bounds.width / 2)
        let contentMinX = inset
        let contentMaxX = max(contentMinX, bounds.width - inset)
        let contentWidth = max(0, contentMaxX - contentMinX)
        let rightToLeft = NBLocalization.isRightToLeft

        titleLabel.textAlignment = rightToLeft ? .right : .left
        dateLabel?.textAlignment = rightToLeft ? .left : .right

        let iconSize = StoryBandFeedBarView.faviconSize
        let iconGap = StoryBandFeedBarView.faviconSpacing
        let dateGap = StoryBandFeedBarView.dateSpacing

        let hasIcon = faviconView != nil && contentWidth > 0
        let iconWidth = hasIcon ? min(iconSize, contentWidth) : 0
        let iconBlockWidth = hasIcon ? min(contentWidth, iconWidth + iconGap) : 0
        let afterIconWidth = max(0, contentWidth - iconBlockWidth)

        let titleMeasured = titleLabel.sizeThatFits(CGSize(width: CGFloat.greatestFiniteMagnitude, height: bounds.height))
        let titleHeight = min(bounds.height, ceil(titleMeasured.height))
        let titleY = floor((bounds.height - titleHeight) / 2)

        let showsDateLabel = dateLabel.map { !$0.isHidden && !($0.text ?? "").isEmpty } ?? false
        var dateWidth: CGFloat = 0
        var dateHeight: CGFloat = 0
        var dateY: CGFloat = 0

        if showsDateLabel, let dateLabel {
            let dateMeasured = dateLabel.sizeThatFits(CGSize(width: CGFloat.greatestFiniteMagnitude, height: bounds.height))
            let availableForLabels = max(0, afterIconWidth - dateGap)
            let desiredTitleWidth = ceil(titleMeasured.width)
            let desiredDateWidth = ceil(dateMeasured.width)

            if desiredTitleWidth + desiredDateWidth <= availableForLabels {
                dateWidth = desiredDateWidth
            } else {
                // StoryHeaderLayout.swift: cap the date width on narrow bars so the feed title keeps readable room.
                let minTitleWidth = min(desiredTitleWidth, floor(availableForLabels * 0.4))
                let maxDateWidth = max(0, availableForLabels - minTitleWidth)
                dateWidth = min(desiredDateWidth, maxDateWidth)
            }
            let wrapped = dateLabel.sizeThatFits(CGSize(width: dateWidth, height: bounds.height))
            dateHeight = min(bounds.height, ceil(wrapped.height))
            dateY = floor((bounds.height - dateHeight) / 2)
        }

        let titleWidth: CGFloat
        if showsDateLabel && dateWidth > 0 {
            titleWidth = max(0, afterIconWidth - dateWidth - dateGap)
        } else {
            titleWidth = afterIconWidth
        }

        if rightToLeft {
            var leadingEdge = contentMaxX
            if let faviconView {
                if hasIcon {
                    let iconX = leadingEdge - iconWidth
                    faviconView.frame = CGRect(
                        x: iconX,
                        y: floor((bounds.height - iconSize) / 2),
                        width: iconWidth,
                        height: iconSize
                    )
                    leadingEdge = max(contentMinX, iconX - iconGap)
                } else {
                    faviconView.frame = .zero
                }
            }

            if let dateLabel {
                if showsDateLabel && dateWidth > 0 {
                    dateLabel.frame = CGRect(x: contentMinX, y: dateY, width: dateWidth, height: dateHeight)
                } else {
                    dateLabel.frame = .zero
                }
            }

            let titleX = max(contentMinX, leadingEdge - titleWidth)
            titleLabel.frame = CGRect(x: titleX, y: titleY, width: max(0, leadingEdge - titleX), height: titleHeight)
        } else {
            var leadingX = contentMinX
            if let faviconView {
                if hasIcon {
                    faviconView.frame = CGRect(
                        x: leadingX,
                        y: floor((bounds.height - iconSize) / 2),
                        width: iconWidth,
                        height: iconSize
                    )
                    leadingX = min(contentMaxX, leadingX + iconWidth + iconGap)
                } else {
                    faviconView.frame = .zero
                }
            }

            if let dateLabel {
                if showsDateLabel && dateWidth > 0 {
                    let dateX = max(leadingX, contentMaxX - dateWidth)
                    dateLabel.frame = CGRect(x: dateX, y: dateY, width: max(0, contentMaxX - dateX), height: dateHeight)
                } else {
                    dateLabel.frame = .zero
                }
            }

            titleLabel.frame = CGRect(x: leadingX, y: titleY, width: titleWidth, height: titleHeight)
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
