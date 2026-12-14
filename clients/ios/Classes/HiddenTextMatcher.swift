//
//  HiddenTextMatcher.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// HiddenTextMatcher.swift finds the text a Hide Text pattern removes from a story, for the trainer's live preview in
/// TrainerHiddenTextSection.swift. The server does the removing (apps/analyzer/hidden_text.py), and this follows its
/// rules so the preview shows what will go: a pattern matches within one line of the story, a line being a block
/// element or the text between two <br>s. A plain pattern is case-insensitive text where * stands for any text in that
/// line; a regex is case-insensitive and its dot matches newlines. The web's port is hidden_text_lines and
/// compile_hidden_text_pattern in media/js/newsblur/reader/reader_classifier.js.
enum HiddenTextMatcher {
    /// How long one pattern may search a story, like apps/analyzer/hidden_text.py's PATTERN_TIMEOUT_SECONDS but
    /// longer, since the preview searches off the main thread and a slow phone is slower than the server.
    static let budget: TimeInterval = 0.25

    /// The longest pattern apps/analyzer/models.py MClassifierHiddenText stores.
    static let maximumPatternLength = 255

    /// What a search found, or that it ran out of time before it could tell.
    struct Result: Equatable {
        var matches: [String]
        var timedOut = false
    }

    /// The elements that start a new line, apps/analyzer/hidden_text.py's BLOCK_TAGS.
    static let blockTags: Set<String> = [
        "address", "article", "aside", "blockquote", "caption", "dd", "details", "div", "dl", "dt", "figcaption",
        "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "li", "main", "nav", "ol", "p", "pre",
        "section", "summary", "table", "td", "th", "tr", "ul",
    ]
    static let lineBreakTags: Set<String> = ["br", "hr"]
    /// Text inside these is never shown, so it's never matched.
    static let skippedTags: Set<String> = ["script", "style", "template", "noscript"]
    /// Elements that never hold anything, so they never open a block.
    static let voidTags: Set<String> = [
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr",
    ]
    /// Elements whose contents are raw text that can hold a "<", read to their closing tag.
    static let rawTextTags: Set<String> = ["script", "style"]

    // MARK: Patterns

    /// A pattern as a regular expression, following compile_hidden_text_pattern in apps/analyzer/hidden_text.py, or
    /// nil for one the server refuses: an invalid regex, or plain text with nothing besides its wildcards.
    static func compile(_ pattern: String, isRegex: Bool) -> NSRegularExpression? {
        guard !pattern.isEmpty else { return nil }
        let options: NSRegularExpression.Options = [.caseInsensitive, .dotMatchesLineSeparators]
        if isRegex {
            return try? NSRegularExpression(pattern: pattern, options: options)
        }

        let parts = pattern.components(separatedBy: "*")
        guard parts.contains(where: { !words(in: $0).isEmpty }) else { return nil }
        var pieces: [String] = []
        for (index, part) in parts.enumerated() {
            let partWords = words(in: part)
            if !partWords.isEmpty {
                pieces.append(partWords.map(NSRegularExpression.escapedPattern(for:)).joined(separator: "\\s+"))
            }
            if index < parts.count - 1 {
                // A leading or trailing * reaches the line's edge; one between words takes the least text that lets
                // the rest of the pattern match.
                let isEdge = (index == 0 && partWords.isEmpty) ||
                    (index == parts.count - 2 && words(in: parts[parts.count - 1]).isEmpty)
                pieces.append(isEdge ? "\\s*.*\\s*" : "\\s*.*?\\s*")
            }
        }
        return try? NSRegularExpression(pattern: pieces.joined(), options: options)
    }

    /// Python's str.split(): the words between runs of whitespace.
    private static func words(in text: String) -> [String] {
        text.components(separatedBy: .whitespacesAndNewlines).filter { !$0.isEmpty }
    }

    // MARK: Matching

    /// The passages the pattern would remove from these lines, in story order. The same passage in the story body
    /// and the Text view counts once, even when one spaces it differently, like hidden_text_matches in
    /// media/js/newsblur/reader/reader_classifier.js. A search that runs out of time stops with what it found and
    /// says so.
    static func matches(of regex: NSRegularExpression, in lines: [String], budget: TimeInterval = budget) -> Result {
        let deadline = ProcessInfo.processInfo.systemUptime + budget
        var result = Result(matches: [])
        var seen = Set<String>()
        for line in lines {
            let text = line as NSString
            regex.enumerateMatches(in: line, options: [.reportProgress],
                                   range: NSRange(location: 0, length: text.length)) { match, _, stop in
                if let match, match.range.length > 0 {
                    let passage = text.substring(with: match.range)
                    if seen.insert(words(in: passage).joined(separator: " ")).inserted {
                        result.matches.append(passage)
                    }
                }
                if ProcessInfo.processInfo.systemUptime > deadline {
                    result.timedOut = true
                    stop.pointee = true
                }
            }
            if result.timedOut { break }
        }
        return result
    }

    // MARK: Lines

    /// The story's text split into the lines a pattern matches within, the way _text_lines in
    /// apps/analyzer/hidden_text.py groups BeautifulSoup's text nodes: each block element, and each run of text
    /// between <br>s, is its own line.
    static func lines(inHTML html: String) -> [String] {
        var lines: [String] = []
        var current = ""
        var currentBlock: Int?
        var pendingBreak = false
        var openElements: [(name: String, id: Int)] = []
        var nextElementId = 0

        func addText(_ raw: Substring) {
            guard !raw.isEmpty, !openElements.contains(where: { skippedTags.contains($0.name) }) else { return }
            let block = openElements.last(where: { blockTags.contains($0.name) })?.id
            if !current.isEmpty && (pendingBreak || block != currentBlock) {
                lines.append(current)
                current = ""
            }
            current += decodingEntities(raw)
            currentBlock = block
            pendingBreak = false
        }

        var index = html.startIndex
        while index < html.endIndex {
            guard html[index] == "<" else {
                let end = html[index...].firstIndex(of: "<") ?? html.endIndex
                addText(html[index..<end])
                index = end
                continue
            }

            let rest = html[index...]
            if rest.hasPrefix("<!--") {
                index = rest.range(of: "-->").map(\.upperBound) ?? html.endIndex
                continue
            }
            let next = html.index(after: index)
            guard next < html.endIndex, html[next].isLetter || html[next] == "/" || html[next] == "!" ||
                    html[next] == "?" else {
                // A "<" that doesn't open a tag is text.
                addText(html[index..<next])
                index = next
                continue
            }

            let tagEnd = endOfTag(in: html, from: next)
            let tag = html[next..<tagEnd]
            index = tagEnd < html.endIndex ? html.index(after: tagEnd) : html.endIndex
            guard let name = tagName(tag) else { continue }

            if tag.hasPrefix("/") {
                if let open = openElements.lastIndex(where: { $0.name == name }) {
                    openElements.removeSubrange(open...)
                }
            } else if lineBreakTags.contains(name) {
                pendingBreak = true
            } else if rawTextTags.contains(name) {
                // Script and style contents are skipped whole, "<" and all.
                let closing = html[index...].range(of: "</\(name)", options: .caseInsensitive)
                index = closing.map { endOfTag(in: html, from: $0.lowerBound) }
                    .map { $0 < html.endIndex ? html.index(after: $0) : html.endIndex } ?? html.endIndex
            } else if !voidTags.contains(name) && !tag.hasSuffix("/") {
                openElements.append((name, nextElementId))
                nextElementId += 1
            }
        }
        if !current.isEmpty {
            lines.append(current)
        }
        return lines
    }

    /// The position of the ">" closing a tag that starts at start, skipping any inside quoted attribute values.
    private static func endOfTag(in html: String, from start: String.Index) -> String.Index {
        var quote: Character?
        var index = start
        while index < html.endIndex {
            let character = html[index]
            if let open = quote {
                if character == open { quote = nil }
            } else if character == "\"" || character == "'" {
                quote = character
            } else if character == ">" {
                return index
            }
            index = html.index(after: index)
        }
        return html.endIndex
    }

    /// "p" for "p class=x" or "/p"; nil for a comment, doctype or processing instruction.
    private static func tagName(_ tag: Substring) -> String? {
        let body = tag.hasPrefix("/") ? tag.dropFirst() : tag
        guard let first = body.first, first.isLetter else { return nil }
        let name = body.prefix { $0.isLetter || $0.isNumber || $0 == "-" || $0 == ":" }
        return name.lowercased()
    }

    // MARK: Entities

    /// The named entities stories use most. Anything else stays as written, which only costs the preview a match.
    private static let namedEntities: [String: String] = [
        "amp": "&", "lt": "<", "gt": ">", "quot": "\"", "apos": "'", "nbsp": "\u{00A0}", "ndash": "\u{2013}",
        "mdash": "\u{2014}", "hellip": "\u{2026}", "lsquo": "\u{2018}", "rsquo": "\u{2019}", "ldquo": "\u{201C}",
        "rdquo": "\u{201D}", "laquo": "\u{00AB}", "raquo": "\u{00BB}", "middot": "\u{00B7}", "bull": "\u{2022}",
        "copy": "\u{00A9}", "reg": "\u{00AE}", "trade": "\u{2122}", "deg": "\u{00B0}", "times": "\u{00D7}",
        "eacute": "\u{00E9}", "egrave": "\u{00E8}", "aacute": "\u{00E1}", "agrave": "\u{00E0}", "ouml": "\u{00F6}",
        "uuml": "\u{00FC}", "auml": "\u{00E4}", "ccedil": "\u{00E7}", "ntilde": "\u{00F1}", "iacute": "\u{00ED}",
        "oacute": "\u{00F3}", "uacute": "\u{00FA}",
    ]

    /// Text as BeautifulSoup gives it to apps/analyzer/hidden_text.py, with character references decoded.
    static func decodingEntities(_ text: Substring) -> String {
        guard text.contains("&") else { return String(text) }
        var decoded = ""
        var index = text.startIndex
        while index < text.endIndex {
            guard text[index] == "&",
                  let semicolon = text[index...].prefix(12).firstIndex(of: ";") else {
                decoded.append(text[index])
                index = text.index(after: index)
                continue
            }
            let reference = text[text.index(after: index)..<semicolon]
            if let character = character(forReference: reference) {
                decoded += character
                index = text.index(after: semicolon)
            } else {
                decoded.append(text[index])
                index = text.index(after: index)
            }
        }
        return decoded
    }

    private static func character(forReference reference: Substring) -> String? {
        if reference.hasPrefix("#") {
            let digits = reference.dropFirst()
            let value = digits.first == "x" || digits.first == "X"
                ? UInt32(digits.dropFirst(), radix: 16)
                : UInt32(digits, radix: 10)
            return value.flatMap(Unicode.Scalar.init).map { String(Character($0)) }
        }
        return namedEntities[String(reference)]
    }
}
