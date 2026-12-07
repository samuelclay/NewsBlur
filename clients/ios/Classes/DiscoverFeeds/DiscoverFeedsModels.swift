//
//  DiscoverFeedsModels.swift
//  NewsBlur
//
//  Created by Claude on 2025-02-11.
//  Copyright 2025 NewsBlur. All rights reserved.
//

import Foundation

struct DiscoverStory: Identifiable {
    let id: String
    let title: String
    let excerpt: String
    let authors: String
    let date: Date?
    let permalink: String
    let imageUrls: [String]
    let tags: [String]
    let timestamp: Int

    init?(dict: [String: Any]) {
        guard let hash = dict["story_hash"] as? String else { return nil }
        self.id = hash
        self.title = Self.previewText(from: dict["story_title"] as? String ?? "")
        self.excerpt = Self.previewText(from: dict["story_content"] as? String ?? "")
        self.authors = dict["story_authors"] as? String ?? ""
        self.permalink = dict["story_permalink"] as? String ?? ""

        if let dateString = dict["story_date"] as? String {
            let formatter = DateFormatter()
            formatter.dateFormat = "yyyy-MM-dd HH:mm:ss"
            formatter.locale = Locale(identifier: "en_US_POSIX")
            formatter.timeZone = TimeZone(identifier: "UTC")
            self.date = formatter.date(from: dateString)
        } else {
            self.date = nil
        }

        // DiscoverFeedsModels.swift parses story_timestamp (sent as number or string) with story_date fallback
        // so embedded FeedDetailTableCell previews render consistent timestamps across all row layouts.
        if let number = dict["story_timestamp"] as? NSNumber {
            self.timestamp = number.intValue
        } else if let string = dict["story_timestamp"] as? String,
                  let parsed = Int(string.trimmingCharacters(in: .whitespacesAndNewlines)) {
            self.timestamp = parsed
        } else if let parsedDate = self.date {
            self.timestamp = Int(parsedDate.timeIntervalSince1970)
        } else {
            self.timestamp = 0
        }

        if let images = dict["image_urls"] as? [String] {
            self.imageUrls = images
        } else {
            self.imageUrls = []
        }

        if let rawTags = dict["story_tags"] as? [Any] {
            self.tags = rawTags.compactMap { tag in
                guard let text = tag as? String else { return nil }
                let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
                return trimmed.isEmpty ? nil : trimmed
            }
        } else {
            self.tags = []
        }
    }

    static func previewText(from html: String) -> String {
        guard !html.isEmpty else { return "" }

        // DiscoverFeedsModels.swift bounds preview parsing and reuses NSString+HTML's non-rendering scanner.
        let visibleHTML = String(html.prefix(12_000))
            .replacingOccurrences(of: "(?is)<(script|style)\\b[^>]*>.*?(?:</\\1\\s*>|\\z)",
                                  with: " ", options: .regularExpression)
            .replacingOccurrences(of: "(?i)<(?:br|hr)\\b[^>]*>",
                                  with: " ", options: .regularExpression)
            // DiscoverFeedsModels.swift keeps a "<" as text unless what follows could open a tag (a letter, "/", "!"
            // or "?"), the rule describe_feeds_view.js stored_text uses, so "x<=y" doesn't swallow the rest.
            .replacingOccurrences(of: "<(?![A-Za-z/!?])", with: "&lt;", options: .regularExpression)
        let plainText = (visibleHTML as NSString).convertingHTMLToPlainText() ?? ""
        let normalized = plainText.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return String(normalized.prefix(500))
    }
}
