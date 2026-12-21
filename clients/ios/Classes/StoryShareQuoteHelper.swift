//
//  StoryShareQuoteHelper.swift
//  NewsBlur
//
//  Quote parsing, HTML entity decoding, external "Send to…" formatting, and
//  /social/share_story + /social/unshare_story parameter builders for S10 Story Share.
//

import Foundation

/// StoryShareQuoteHelper.swift: decoded plain-text quote and comment body extracted from
/// a shared story's structured `quote` field and/or inline leading `<blockquote>`.
@objcMembers
final class StoryShareQuoteParts: NSObject {
    let quote: String
    let comment: String

    init(quote: String, comment: String) {
        self.quote = quote
        self.comment = comment
        super.init()
    }

    var hasQuote: Bool {
        !quote.isEmpty
    }

    var hasComment: Bool {
        !comment.isEmpty
    }
}

/// StoryShareQuoteHelper.swift: Objective-C and Swift utilities for single-quote story sharing.
@objcMembers
final class StoryShareQuoteHelper: NSObject {

    // Matches an optional leading whitespace + leading <blockquote>...</blockquote> + trailing comment body.
    private static let leadingBlockquoteRegex: NSRegularExpression? = try? NSRegularExpression(
        pattern: #"^\s*<blockquote\b[^>]*>([\s\S]*?)</blockquote>\s*([\s\S]*)$"#,
        options: [.caseInsensitive]
    )

    private static let breakTagRegex: NSRegularExpression? = try? NSRegularExpression(
        pattern: #"<br\s*/?>"#,
        options: [.caseInsensitive]
    )

    private static let closingParagraphRegex: NSRegularExpression? = try? NSRegularExpression(
        pattern: #"</p\s*>"#,
        options: [.caseInsensitive]
    )

    private static let htmlTagRegex: NSRegularExpression? = try? NSRegularExpression(
        pattern: #"<[^>]+>"#,
        options: []
    )

    private static let htmlEntityRegex: NSRegularExpression? = try? NSRegularExpression(
        pattern: #"&(?:#x([0-9A-Fa-f]+)|#([0-9]+)|([A-Za-z][A-Za-z0-9]+));"#,
        options: []
    )

    private static let namedEntities: [String: String] = [
        "amp": "&",
        "lt": "<",
        "gt": ">",
        "quot": "\"",
        "apos": "'",
        "nbsp": " ",
        "mdash": "\u{2014}",
        "ndash": "\u{2013}",
        "hellip": "\u{2026}",
        "lsquo": "\u{2018}",
        "rsquo": "\u{2019}",
        "ldquo": "\u{201C}",
        "rdquo": "\u{201D}",
    ]

    /// Decodes named and numeric HTML entities in a single pass so values like `&amp;lt;`
    /// decode once to `&lt;` and are never double-unescaped or truncated.
    static func decodeHTMLEntities(_ input: String?) -> String {
        guard let input, !input.isEmpty else { return "" }
        guard input.contains("&"), let regex = htmlEntityRegex else { return input }

        let nsInput = input as NSString
        let matches = regex.matches(in: input, options: [], range: NSRange(location: 0, length: nsInput.length))
        guard !matches.isEmpty else { return input }

        var result = ""
        result.reserveCapacity(input.count)
        var cursor = 0

        for match in matches {
            let fullRange = match.range
            if fullRange.location > cursor {
                result += nsInput.substring(with: NSRange(location: cursor, length: fullRange.location - cursor))
            }

            let hexRange = match.range(at: 1)
            let decRange = match.range(at: 2)
            let nameRange = match.range(at: 3)

            var replacement: String?
            if hexRange.location != NSNotFound {
                let hexString = nsInput.substring(with: hexRange)
                if let scalarValue = UInt32(hexString, radix: 16),
                   let scalar = UnicodeScalar(scalarValue) {
                    replacement = String(scalar)
                }
            } else if decRange.location != NSNotFound {
                let decString = nsInput.substring(with: decRange)
                if let scalarValue = UInt32(decString, radix: 10),
                   let scalar = UnicodeScalar(scalarValue) {
                    replacement = String(scalar)
                }
            } else if nameRange.location != NSNotFound {
                let name = nsInput.substring(with: nameRange).lowercased()
                replacement = namedEntities[name]
            }

            if let replacement {
                result += replacement
            } else {
                result += nsInput.substring(with: fullRange)
            }
            cursor = fullRange.location + fullRange.length
        }

        if cursor < nsInput.length {
            result += nsInput.substring(from: cursor)
        }
        return result
    }

    /// Strips HTML tags (preserving `<br>` / `</p>` line breaks), decodes HTML entities in a single pass,
    /// and trims outer whitespace/newlines.
    static func stripHTML(_ html: String?) -> String {
        guard let html, !html.isEmpty else { return "" }
        var text = html.replacingOccurrences(of: "\r\n", with: "\n")
            .replacingOccurrences(of: "\r", with: "\n")

        if let breakRegex = breakTagRegex {
            let range = NSRange(location: 0, length: (text as NSString).length)
            text = breakRegex.stringByReplacingMatches(in: text, options: [], range: range, withTemplate: "\n")
        }
        if let paraRegex = closingParagraphRegex {
            let range = NSRange(location: 0, length: (text as NSString).length)
            text = paraRegex.stringByReplacingMatches(in: text, options: [], range: range, withTemplate: "\n")
        }
        if let tagRegex = htmlTagRegex {
            let range = NSRange(location: 0, length: (text as NSString).length)
            text = tagRegex.stringByReplacingMatches(in: text, options: [], range: range, withTemplate: "")
        }

        return decodeHTMLEntities(text).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// Extracts `(quote, comment)` cleanly from structured `shared_quote` / `comment["quote"]`
    /// and/or a leading `<blockquote>...</blockquote>` inside `rawComments`.
    /// Always strips any leading `<blockquote>...</blockquote>` out of the returned `comment` body.
    @objc(extractQuoteAndCommentFromSharedQuote:commentQuote:rawComments:)
    static func extractQuoteAndComment(
        sharedQuote: String?,
        commentQuote: String?,
        rawComments: String?
    ) -> StoryShareQuoteParts {
        let normalizedRaw = rawComments ?? ""
        var blockquoteText = ""
        var commentSource = normalizedRaw

        if !normalizedRaw.isEmpty, let regex = leadingBlockquoteRegex {
            let nsRaw = normalizedRaw as NSString
            let fullRange = NSRange(location: 0, length: nsRaw.length)
            if let match = regex.firstMatch(in: normalizedRaw, options: [], range: fullRange) {
                let quoteRange = match.range(at: 1)
                let restRange = match.range(at: 2)
                if quoteRange.location != NSNotFound {
                    blockquoteText = stripHTML(nsRaw.substring(with: quoteRange))
                }
                if restRange.location != NSNotFound {
                    commentSource = nsRaw.substring(with: restRange)
                } else {
                    commentSource = ""
                }
            }
        }

        // StoryShareQuoteHelper.swift: structured `comment["quote"]` and `shared_quote` are stored
        // and returned as plain text (never HTML), so trim without stripping tags or decoding
        // entities; only the legacy `<blockquote>` fallback in `rawComments` is HTML.
        let cleanedCommentQuote = (commentQuote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanedSharedQuote = (sharedQuote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)

        let resolvedQuote: String
        if !cleanedCommentQuote.isEmpty {
            resolvedQuote = cleanedCommentQuote
        } else if !cleanedSharedQuote.isEmpty {
            resolvedQuote = cleanedSharedQuote
        } else {
            resolvedQuote = blockquoteText
        }

        let resolvedComment = stripHTML(commentSource)
        return StoryShareQuoteParts(quote: resolvedQuote, comment: resolvedComment)
    }

    /// Convenience extractor reading directly from an active story dictionary and optional active comment dictionary.
    @objc(extractQuoteAndCommentFromStory:comment:)
    static func extractQuoteAndComment(
        story: [AnyHashable: Any]?,
        comment: [AnyHashable: Any]?
    ) -> StoryShareQuoteParts {
        let sharedQuote = stringValue(story?["shared_quote"])
        let commentQuote = stringValue(comment?["quote"])
        let rawComments = stringValue(comment?["comments"]) ?? stringValue(story?["shared_comments"])
        return extractQuoteAndComment(
            sharedQuote: sharedQuote,
            commentQuote: commentQuote,
            rawComments: rawComments
        )
    }

    /// Formats external "Send to…" text using the exact editorial format:
    /// `“Quoted passage” — Story Title\nhttps://permalink`
    @objc(formatSendToTextWithQuote:title:urlString:)
    static func formatSendToText(quote: String?, title: String?, urlString: String?) -> String {
        let cleanQuote = (quote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanTitle = (title ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanURL = (urlString ?? "").trimmingCharacters(in: .whitespacesAndNewlines)

        var headerLine = ""
        if !cleanQuote.isEmpty {
            let quoted = "\u{201C}\(cleanQuote)\u{201D}"
            if !cleanTitle.isEmpty {
                headerLine = "\(quoted) \u{2014} \(cleanTitle)"
            } else {
                headerLine = quoted
            }
        } else {
            headerLine = cleanTitle
        }

        if !headerLine.isEmpty && !cleanURL.isEmpty {
            return "\(headerLine)\n\(cleanURL)"
        }
        return !headerLine.isEmpty ? headerLine : cleanURL
    }

    /// Escapes `&`, `<`, and `>` in plain-text quotes before wrapping in `<blockquote>` so
    /// current production servers (before the `quote` param deploys) preserve quotes safely
    /// without treating literal angle brackets as HTML tags.
    static func escapeQuoteHTML(_ input: String) -> String {
        input
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
    }

    /// Combines plain-text quote and comment body into the backwards-compatible `comments`
    /// payload (`<blockquote>escaped</blockquote>\ncomment`). New backends deduplicate the
    /// leading `<blockquote>` via the explicit `quote` parameter while older servers preserve it.
    static func buildCommentsWithQuote(quote: String?, comments: String?) -> String {
        let cleanQuote = (quote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanComments = (comments ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanQuote.isEmpty else { return cleanComments }

        let blockquote = "<blockquote>\(escapeQuoteHTML(cleanQuote))</blockquote>"
        return cleanComments.isEmpty ? blockquote : "\(blockquote)\n\(cleanComments)"
    }

    /// Builds POST parameters for `POST /social/share_story`.
    /// Sends both `quote` (including `""` when cleared) and a backwards-compatible `comments`
    /// payload with leading `<blockquote>` so quotes work against both current production and
    /// upgraded backends.
    @objc(buildShareParametersWithFeedId:storyId:comments:quote:sourceUserId:postToServices:)
    static func buildShareParameters(
        feedId: String,
        storyId: String,
        comments: String?,
        quote: String?,
        sourceUserId: String?,
        postToServices: [String]?
    ) -> [String: Any] {
        let cleanQuote = (quote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let combinedComments = buildCommentsWithQuote(quote: cleanQuote, comments: comments)

        var params: [String: Any] = [
            "feed_id": feedId,
            "story_id": storyId,
            "comments": combinedComments,
            "quote": cleanQuote,
            "post_to_services": postToServices ?? [],
        ]
        if let sourceUserId, !sourceUserId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            params["source_user_id"] = sourceUserId
        }
        return params
    }

    /// Builds POST parameters for `POST /social/unshare_story`.
    @objc(buildUnshareParametersWithFeedId:storyId:)
    static func buildUnshareParameters(feedId: String, storyId: String) -> [String: Any] {
        [
            "feed_id": feedId,
            "story_id": storyId,
        ]
    }

    /// Returns cleaned non-empty highlight passages from a story dictionary in display order.
    @objc(storyHighlightsFromStory:)
    static func storyHighlights(from story: [AnyHashable: Any]?) -> [String] {
        guard let raw = story?["highlights"] as? [Any] else { return [] }
        var result: [String] = []
        for item in raw {
            guard let text = item as? String else { continue }
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty {
                result.append(trimmed)
            }
        }
        return result
    }

    /// Finds the current user's comment/share dictionary across `friend_comments` and `friend_shares`.
    @objc(currentUserShareCommentInStory:userId:)
    static func currentUserShareComment(in story: [AnyHashable: Any]?, userId: String?) -> [AnyHashable: Any]? {
        guard let story, let userId, !userId.isEmpty else { return nil }
        for key in ["friend_comments", "friend_shares"] {
            if let list = story[key] as? [[AnyHashable: Any]] {
                for entry in list {
                    if let entryUser = entry["user_id"], String(describing: entryUser) == userId {
                        return entry
                    }
                }
            }
        }
        return nil
    }

    /// Returns true if the story is already shared by the current user (comment, commentless share, or `shared` flag).
    @objc(isStorySharedByCurrentUser:userId:)
    static func isStorySharedByCurrentUser(_ story: [AnyHashable: Any]?, userId: String?) -> Bool {
        if currentUserShareComment(in: story, userId: userId) != nil {
            return true
        }
        if let shared = story?["shared"] as? Bool, shared {
            return true
        }
        if let shared = story?["shared"] as? NSNumber, shared.boolValue {
            return true
        }
        if let sharedByUser = story?["shared_by_user"] as? Bool, sharedByUser {
            return true
        }
        if let sharedByUser = story?["shared_by_user"] as? NSNumber, sharedByUser.boolValue {
            return true
        }
        return false
    }

    /// Returns a normalized copy of an unshared story payload so merging into `activeStory` clears stale share flags.
    @objc(normalizedUnsharedStoryFromResponse:)
    static func normalizedUnsharedStory(from responseStory: [AnyHashable: Any]) -> [AnyHashable: Any] {
        var normalized = responseStory
        normalized["shared"] = false
        normalized["shared_by_user"] = false
        normalized["shared_comments"] = ""
        normalized["shared_quote"] = ""
        return normalized
    }

    private static func stringValue(_ value: Any?) -> String? {
        guard let value, !(value is NSNull) else { return nil }
        if let string = value as? String {
            return string
        }
        return String(describing: value)
    }
}
