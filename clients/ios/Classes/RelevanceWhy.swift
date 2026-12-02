//
//  RelevanceWhy.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// RelevanceWhy.swift: "Why it's here", the sheet that says why a story sits in its group of the relevance order. It
/// opens from the story row's menu (RowActionMenus.swift) and the open story's buttons (StoryDetailObjCViewController.m),
/// beside More and Less, and asks GET /relevance/why once (apps/relevance/why.py explain), which scores the story now
/// with the profile that ranks its site for the person: their own, or their team's for a team site.
///
/// The rules here write each reason the server gives as a sentence in the reader's language, in the server's order, as
/// the web does (media/js/newsblur/common/relevance_why.js). A reason of a kind not known here is left out, so a newer
/// server never breaks the sheet. An account without relevance is never offered it, so nothing here runs for it.

/// A sentence with the parts that are drawn bold (a person's name, a site, a label) or as a trained word, kept as parts
/// so one translated message can hold them.
struct RelevanceText: Equatable {
    struct Part: Equatable {
        var text: String
        var strong = false
        /// "like" or "dislike" for a trained word, drawn in the trainer's colors.
        var trained: String?
    }

    var parts: [Part]

    var text: String { parts.map(\.text).joined() }

    static func plain(_ text: String) -> RelevanceText { RelevanceText(parts: [Part(text: text)]) }
    static func strong(_ text: String) -> RelevanceText { RelevanceText(parts: [Part(text: text, strong: true)]) }

    /// RelevanceWhy.swift: the markers a message's %@ arguments are filled with before they are split back into parts.
    static func marker(_ index: Int) -> String { "\u{E000}\(index)\u{E001}" }

    /// A message already written out with marker(i) for each value, split into the values' parts.
    static func splice(_ written: String, _ values: [RelevanceText]) -> RelevanceText {
        var parts: [Part] = []
        var rest = Substring(written)
        while let open = rest.firstIndex(of: "\u{E000}"), let close = rest[open...].firstIndex(of: "\u{E001}"),
              let index = Int(rest[rest.index(after: open)..<close]), values.indices.contains(index) {
            if open > rest.startIndex { parts.append(Part(text: String(rest[rest.startIndex..<open]))) }
            parts += values[index].parts
            rest = rest[rest.index(after: close)...]
        }
        if !rest.isEmpty { parts.append(Part(text: String(rest))) }
        return RelevanceText(parts: parts)
    }

    /// A message already translated (NBLocalization.text with its English literal, which localization/manage.py
    /// extracts) with %@ (or %1$@ and on) for each value.
    static func format(_ localized: String, _ values: [RelevanceText]) -> RelevanceText {
        let markers: [CVarArg] = values.indices.map { marker($0) }
        return splice(String(format: localized, arguments: markers), values)
    }

    /// A translated plural whose forms name one value as %1$@ and whose count (%2$@) only picks the form.
    static func plural(_ source: String, count: Int, _ value: RelevanceText) -> RelevanceText {
        splice(TeamReadStatus.plural(NBLocalization.text(source), [marker(0), NSNumber(value: count)]), [value])
    }

    /// A translated plural whose forms show no number: the count only picks the form.
    static func plural(_ source: String, count: Int) -> RelevanceText {
        plain(TeamReadStatus.plural(NBLocalization.text(source), [NSNumber(value: count)]))
    }

    var attributed: AttributedString {
        var result = AttributedString()
        for part in parts {
            var piece = AttributedString(part.text)
            if part.strong || part.trained != nil { piece.font = .system(size: 15, weight: .semibold) }
            if let trained = part.trained {
                piece.foregroundColor = trained == "like" ? AICreditsPalette.green : AICreditsPalette.red
            }
            result += piece
        }
        return result
    }
}

/// A story a reason names: its title, link, site, what it was when its reason's stories are of different kinds, and
/// whether it is no longer in the person's feeds.
struct RelevanceWhyExample: Equatable {
    let storyHash: String
    let feedId: String
    let title: String
    let link: URL?
    let siteTitle: String
    let expired: Bool
    let tag: String?
}

/// One reason, as the sheet draws it.
struct RelevanceWhyLine: Equatable {
    var kind = ""
    var icon = ""
    var sentence = RelevanceText.plain("")
    var facts: String?
    var note: String?
    var tone: String?
    var examples: [RelevanceWhyExample] = []
    var overruled = false
    var hidden = false
    /// The first training a press overruled offers Edit training.
    var editTraining = false
    /// The first interest the person sees links to the Interests tab of that side: (scope, title).
    var interestsScope: String?
    var interestsTitle: String?
}

/// Everything the sheet draws from an answer.
struct RelevanceWhyExplained: Equatable {
    let tier: Int
    let tierLabel: String
    let team: Bool
    let tasteText: String
    let teamName: String?
    let lines: [RelevanceWhyLine]
    let learnedScope: String
    let learnedTitle: String
}

enum RelevanceWhyRules {
    static let team = "team"
    static let personal = "personal"
    static let factsSeparator = " · "

    /// Whether a story's menu offers "Why it's here": an account with relevance, on a story of a list that takes
    /// relevance, whatever order it is in, as More and Less are offered (RelevancePress.swift listGetsPresses).
    static func offersWhy(hasPlan: Bool, listTakesRelevance: Bool, storyHash: String?) -> Bool {
        hasPlan && listTakesRelevance && !(storyHash ?? "").isEmpty
    }

    static func request(_ storyHash: String) -> [String: String] { ["story_hash": storyHash] }

    static func isTeam(_ answer: [String: Any]) -> Bool {
        ((answer["ranked_by"] as? [String: Any])?["scope"] as? String) == team
    }

    static func string(_ value: Any?) -> String? {
        if let text = value as? String { return text }
        if let number = value as? NSNumber { return number.stringValue }
        return nil
    }

    // MARK: - Who

    enum Person: Equatable { case you, former, teammate(String) }

    /// Who made a press, from the viewer's side. A press on the person's own profile is always theirs.
    static func presser(_ userId: Any?, _ username: Any?, viewerId: Int?, team: Bool) -> Person {
        let id = TeamReadStatus.intValue(userId)
        if !team || id == nil || id == viewerId { return .you }
        guard let name = username as? String, !name.isEmpty else { return .former }
        return .teammate(name)
    }

    // MARK: - Press

    static func pressLine(_ reason: [String: Any], viewerId: Int?, team: Bool) -> RelevanceWhyLine {
        let more = (TeamReadStatus.intValue(reason["value"]) ?? 0) > 0
        let choice = RelevanceText.strong(more ? NBLocalization.text("More like this") : NBLocalization.text("Less like this"))
        var line = RelevanceWhyLine()
        switch presser(reason["user_id"], reason["username"], viewerId: viewerId, team: team) {
        case .you: line.sentence = .format(NBLocalization.text("You said %@ on this story."), [choice])
        case .former: line.sentence = .format(NBLocalization.text("A former teammate said %@ on this story."), [choice])
        case let .teammate(name): line.sentence = .format(NBLocalization.text("%1$@ said %2$@ on this story."), [.strong(name), choice])
        }
        line.icon = more ? "more" : "less"
        return line
    }

    // MARK: - Training

    /// What was trained, as a noun phrase holding the trained value (apps/relevance/why.py TRAINED_KINDS).
    static func trainedWhat(_ reason: [String: Any], mark: String) -> RelevanceText {
        let value = RelevanceText(parts: [.init(text: string(reason["value"]) ?? "", trained: mark)])
        let regex = (reason["regex"] as? Bool) == true
        let source: String
        switch reason["trained"] as? String {
        case "title": source = regex ? NBLocalization.text("the title pattern %@") : NBLocalization.text("the title phrase %@")
        case "author": source = regex ? NBLocalization.text("the author pattern %@") : NBLocalization.text("the author %@")
        case "tag": source = NBLocalization.text("the tag %@")
        case "text": source = regex ? NBLocalization.text("the text pattern %@") : NBLocalization.text("the text phrase %@")
        case "url": source = regex ? NBLocalization.text("the address pattern %@") : NBLocalization.text("the address %@")
        case "ai_filter": source = NBLocalization.text("the AI filter %@")
        default: source = NBLocalization.text("the rule %@")
        }
        return .format(source, [value])
    }

    /// One reason a rule of the story's own training gives. A rule kept on a team folder the person doesn't see has no
    /// value and is named only as the team's training on a folder. Training a press overruled says the press decides.
    static func trainingLine(_ reason: [String: Any], team: Bool) -> RelevanceWhyLine {
        let sign = reason["sign"] as? String == "like" ? "like" : reason["sign"] as? String == "hide" ? "hide" : "dislike"
        let noValue = reason["value"] == nil || reason["value"] is NSNull
        var line = RelevanceWhyLine()
        if team && noValue && reason["scope"] as? String == "folder" {
            line.sentence = .plain(sign == "like" ? NBLocalization.text("The team's training on a folder likes this story.") :
                sign == "hide" ? NBLocalization.text("The team's training on a folder hides this story.") :
                NBLocalization.text("The team's training on a folder dislikes this story."))
        } else {
            let what = noValue ? RelevanceText.plain(NBLocalization.text("this story")) :
                trainedWhat(reason, mark: sign == "like" ? "like" : "dislike")
            let source: String
            if team {
                source = sign == "like" ? NBLocalization.text("The team's training likes %@.") :
                    sign == "hide" ? NBLocalization.text("The team's training hides %@.") :
                    NBLocalization.text("The team's training dislikes %@.")
            } else {
                source = sign == "like" ? NBLocalization.text("Your training likes %@.") :
                    sign == "hide" ? NBLocalization.text("Your training hides %@.") : NBLocalization.text("Your training dislikes %@.")
            }
            line.sentence = .format(source, [what])
        }
        line.icon = sign == "like" ? "thumb-up" : "thumb-down"
        line.tone = sign == "like" ? "like" : "dislike"
        if (reason["decided"] as? Bool) == false {
            line.note = NBLocalization.text("The press decides where this story sits, over this training.")
            line.overruled = true
        } else if sign != "like" {
            line.note = team ? NBLocalization.text("Stories the team's training would hide sit here instead, so you can still see them.") :
                NBLocalization.text("Stories your training would hide sit here instead, so you can still see them.")
        }
        return line
    }

    // MARK: - Similar

    struct Source: Equatable {
        let kind: String
        let person: Person?
    }

    static func exampleSource(_ example: [String: Any], viewerId: Int?, team: Bool) -> Source {
        let kind = example["example"] as? String ?? ""
        if kind == "more" || kind == "less" {
            return Source(kind: kind, person: presser(example["user_id"], example["username"], viewerId: viewerId, team: team))
        }
        return Source(kind: kind, person: nil)
    }

    /// The tag an example carries when the examples of one reason are of different kinds.
    static func exampleTag(_ source: Source) -> String? {
        switch source.kind {
        case "more", "less":
            let more = source.kind == "more"
            switch source.person {
            case let .teammate(name):
                return String(format: more ? NBLocalization.text("%@ said More like this") : NBLocalization.text("%@ said Less like this"), name)
            case .former:
                return more ? NBLocalization.text("A former teammate said More like this") :
                    NBLocalization.text("A former teammate said Less like this")
            default:
                return more ? NBLocalization.text("You said More like this") : NBLocalization.text("You said Less like this")
            }
        case "save": return NBLocalization.text("Saved")
        case "share": return NBLocalization.text("Shared")
        case "read": return NBLocalization.text("Read")
        case "open": return NBLocalization.text("Opened")
        case "trained": return NBLocalization.text("Trained")
        default: return nil
        }
    }

    /// The sentence over a reason's examples when they are all of one kind and, for presses, by one person, as native
    /// plurals of how many there are. nil for a kind not known here.
    static func sourceHeading(_ source: Source, sign: Int, count: Int, team: Bool) -> RelevanceText? {
        switch source.kind {
        case "more", "less":
            let more = source.kind == "more"
            switch source.person {
            case let .teammate(name):
                return .plural(more ? "%1$@ said More like this on similar stories:" : "%1$@ said Less like this on similar stories:",
                               count: count, .strong(name))
            case .former:
                return .plural(more ? "A former teammate said More like this on similar stories:" :
                    "A former teammate said Less like this on similar stories:", count: count)
            default:
                return .plural(more ? "Similar to stories you said More like this on:" :
                    "Similar to stories you said Less like this on:", count: count)
            }
        case "save":
            return .plural(team ? "Similar to stories the team saved:" : "Similar to stories you saved:", count: count)
        case "share":
            return .plural(team ? "Similar to stories the team shared:" : "Similar to stories you shared:", count: count)
        case "read":
            return .plural(team ? "Similar to stories the team read:" : "Similar to stories you read:", count: count)
        case "open":
            return .plural(team ? "Similar to stories the team opened:" : "Similar to stories you opened:", count: count)
        case "trained":
            if sign > 0 {
                return .plural(team ? "Similar to stories the team's training likes:" :
                    "Similar to stories your training likes:", count: count)
            }
            return .plural(team ? "Similar to stories the team's training dislikes:" :
                "Similar to stories your training dislikes:", count: count)
        default:
            return nil
        }
    }

    static let sourceIcons = ["more": "more", "less": "less", "save": "bookmark", "share": "bookmark", "read": "book",
                              "open": "book"]

    static func siteTitle(_ feeds: [String: Any]?, _ feedId: String, titleOf: (String) -> String?) -> String {
        if let feed = feeds?[feedId] as? [String: Any], let title = feed["feed_title"] as? String, !title.isEmpty {
            return title
        }
        return titleOf(feedId) ?? ""
    }

    static func exampleRows(_ examples: [[String: Any]], sources: [Source]?, feeds: [String: Any]?,
                            titleOf: (String) -> String?) -> [RelevanceWhyExample] {
        examples.enumerated().map { index, example in
            let hash = example["story_hash"] as? String ?? ""
            let feedId = string(example["story_feed_id"]) ?? String(hash.split(separator: ":").first ?? "")
            let permalink = example["story_permalink"] as? String ?? ""
            let link = permalink.lowercased().hasPrefix("http://") || permalink.lowercased().hasPrefix("https://") ?
                URL(string: permalink) : nil
            return RelevanceWhyExample(storyHash: hash, feedId: feedId, title: example["story_title"] as? String ?? "",
                                       link: link, siteTitle: siteTitle(feeds, feedId, titleOf: titleOf),
                                       expired: (example["expired"] as? Bool) == true,
                                       tag: sources.map { exampleTag($0[index]) } ?? nil)
        }
    }

    static func similarLine(_ reason: [String: Any], viewerId: Int?, team: Bool, feeds: [String: Any]?,
                            titleOf: (String) -> String?) -> RelevanceWhyLine {
        let examples = reason["examples"] as? [[String: Any]] ?? []
        let sign = (TeamReadStatus.intValue(reason["sign"]) ?? 1) < 0 ? -1 : 1
        let sources = examples.map { exampleSource($0, viewerId: viewerId, team: team) }
        let one = !sources.isEmpty && sources.allSatisfy { $0 == sources[0] }
        var line = RelevanceWhyLine()
        let heading = one ? sourceHeading(sources[0], sign: sign, count: sources.count, team: team) : nil
        if examples.isEmpty {
            line.sentence = .plain(sign > 0 ? (team ? NBLocalization.text("Similar to what the team wants more of.") :
                NBLocalization.text("Similar to what you want more of.")) :
                (team ? NBLocalization.text("Similar to what the team wants less of.") :
                    NBLocalization.text("Similar to what you want less of.")))
        } else if let heading {
            line.sentence = heading
        } else {
            line.sentence = .plain(sign > 0 ? (team ? NBLocalization.text("Similar to stories the team wants more of:") :
                NBLocalization.text("Similar to stories you want more of:")) :
                (team ? NBLocalization.text("Similar to stories the team wants less of:") :
                    NBLocalization.text("Similar to stories you want less of:")))
        }
        line.icon = (one ? sourceIcons[sources[0].kind] : nil) ?? (sign > 0 ? "more" : "less")
        line.examples = exampleRows(examples, sources: heading == nil ? sources : nil, feeds: feeds, titleOf: titleOf)
        return line
    }

    // MARK: - A press moved it

    /// The story moved because someone pressed More or Less on a similar story in a list in relevance order, before
    /// relevance learned the press (apps/relevance/why.py _pressed_similar).
    static func pressedSimilarLine(_ reason: [String: Any], viewerId: Int?, team: Bool, feeds: [String: Any]?,
                                   titleOf: (String) -> String?) -> RelevanceWhyLine {
        let examples = reason["examples"] as? [[String: Any]] ?? []
        let up = (TeamReadStatus.intValue(reason["sign"]) ?? 1) >= 0
        let sources = examples.map { exampleSource($0, viewerId: viewerId, team: team) }
        let one = !sources.isEmpty && sources.allSatisfy { $0 == sources[0] }
        let count = examples.count
        var line = RelevanceWhyLine()
        if count == 0 {
            line.sentence = .plain(team ?
                (up ? NBLocalization.text("Moved up because a press on a similar story taught your team.") :
                    NBLocalization.text("Moved down because a press on a similar story taught your team.")) :
                (up ? NBLocalization.text("Moved up because of a press on a similar story.") :
                    NBLocalization.text("Moved down because of a press on a similar story.")))
        } else if one {
            switch sources[0].person {
            case let .teammate(name):
                line.sentence = .plural(up ? "Moved up because %1$@ pressed More like this on similar stories:" :
                    "Moved down because %1$@ pressed Less like this on similar stories:", count: count, .strong(name))
            case .former:
                line.sentence = .plural(up ? "Moved up because a former teammate pressed More like this on similar stories:" :
                    "Moved down because a former teammate pressed Less like this on similar stories:", count: count)
            default:
                line.sentence = .plural(up ? "Moved up because you pressed More like this on similar stories:" :
                    "Moved down because you pressed Less like this on similar stories:", count: count)
            }
        } else {
            line.sentence = .plain(up ? NBLocalization.text("Moved up because of presses on similar stories:") :
                NBLocalization.text("Moved down because of presses on similar stories:"))
        }
        line.icon = up ? "more" : "less"
        line.examples = exampleRows(examples, sources: one ? nil : sources, feeds: feeds, titleOf: titleOf)
        return line
    }

    // MARK: - Sites

    /// The habits behind a site's affinity as short facts (apps/relevance/habits.py site_facts), shared with the Sites
    /// tab of the learned screen (RelevanceLearned.swift).
    static func siteFacts(_ facts: [String: Any]) -> String {
        var parts: [String] = []
        let stories = TeamReadStatus.intValue(facts["stories"]) ?? 0
        let read = TeamReadStatus.intValue(facts["read"]) ?? 0
        if stories > 0, (facts["measured"] as? Bool) == true {
            let formatter = NumberFormatter()
            formatter.numberStyle = .percent
            formatter.maximumFractionDigits = 0
            formatter.locale = Locale(identifier: TeamReadStatus.language)
            let percent = formatter.string(from: NSNumber(value: Double(read) / Double(stories))) ?? ""
            parts.append(String(format: NBLocalization.text("Read %@ of its stories"), percent))
        } else if stories > 0 {
            // RelevanceWhy.swift: a site's stories are counted up to 50 (apps/relevance/habits.py), so the count is
            // written as it is.
            parts.append(TeamReadStatus.plural(NBLocalization.text("Read %1$@ of its %2$@ stories"),
                                               [NBLocalization.formattedCount(read), NSNumber(value: stories)]))
        }
        if let long = TeamReadStatus.intValue(facts["long_reads"]), long > 0 {
            parts.append(NBLocalization.plural("Read %@ for a while", groupedCount: long))
        }
        if let saves = TeamReadStatus.intValue(facts["saves"]), saves > 0 {
            parts.append(NBLocalization.plural("Saved %@ stories", groupedCount: saves))
        }
        if let shares = TeamReadStatus.intValue(facts["shares"]), shares > 0 {
            parts.append(NBLocalization.plural("Shared %@ stories", groupedCount: shares))
        }
        let trained = TeamReadStatus.intValue(facts["trained"]) ?? 0
        if trained > 0 { parts.append(NBLocalization.text("Site trained as a like")) }
        if trained < 0 { parts.append(NBLocalization.text("Site trained as a dislike")) }
        return parts.joined(separator: factsSeparator)
    }

    /// The site's reading habits moved the story: "most" or "few" only when the share read is what counts.
    static func siteLine(_ reason: [String: Any], team: Bool, feeds: [String: Any]?,
                         titleOf: (String) -> String?) -> RelevanceWhyLine {
        let direction = TeamReadStatus.intValue(reason["direction"]) ??
            (((reason["affinity"] as? NSNumber)?.doubleValue ?? 0) > 0 ? 1 : -1)
        let up = direction > 0
        let stories = TeamReadStatus.intValue(reason["stories"]) ?? 0
        let read = TeamReadStatus.intValue(reason["read"]) ?? 0
        let measured = (reason["measured"] as? Bool) == true && stories > 0
        let title = siteTitle(feeds, string(reason["feed_id"]) ?? "", titleOf: titleOf)
        let site = RelevanceText.strong(title.isEmpty ? NBLocalization.text("this site") : title)
        let source: String
        if up && measured && read * 2 >= stories {
            source = team ? NBLocalization.text("The team reads most stories from %@.") : NBLocalization.text("You read most stories from %@.")
        } else if !up && measured && read * 2 < stories {
            source = team ? NBLocalization.text("The team reads few stories from %@.") : NBLocalization.text("You read few stories from %@.")
        } else if up {
            source = team ? NBLocalization.text("The team's habits rank %@ up.") : NBLocalization.text("Your habits rank %@ up.")
        } else {
            source = team ? NBLocalization.text("The team's habits rank %@ down.") : NBLocalization.text("Your habits rank %@ down.")
        }
        var line = RelevanceWhyLine()
        line.sentence = .format(source, [site])
        line.icon = "book"
        let facts = siteFacts(reason)
        line.facts = facts.isEmpty ? nil : facts
        return line
    }

    // MARK: - Interests

    /// The story matches one of the profile's interests, as AI matching answered, one line for each, in the server's
    /// order. On the team's profile an interest the person doesn't see has no label and is named only as learned on a
    /// folder.
    static func interestLine(_ reason: [String: Any], team: Bool) -> RelevanceWhyLine {
        let more = (TeamReadStatus.intValue(reason["direction"]) ?? 1) >= 0
        let label = reason["label"] as? String
        var line = RelevanceWhyLine()
        if let label {
            let value = RelevanceText.strong(label)
            let source = team ? (more ? NBLocalization.text("It matches the team's interest in %@.") :
                NBLocalization.text("It matches %@, which the team wants less of.")) :
                (more ? NBLocalization.text("It matches your interest in %@.") : NBLocalization.text("It matches %@, which you want less of."))
            line.sentence = .format(source, [value])
            line.facts = (reason["description"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        } else {
            line.hidden = true
            line.sentence = .plain(team ? (more ? NBLocalization.text("It matches an interest the team learned on a folder.") :
                NBLocalization.text("It matches something the team wants less of, learned on a folder.")) :
                (more ? NBLocalization.text("It matches one of your interests.") :
                    NBLocalization.text("It matches something you want less of.")))
        }
        line.icon = more ? "more" : "less"
        return line
    }

    static func interestsUnaskedLine(team: Bool) -> RelevanceWhyLine {
        var line = RelevanceWhyLine()
        line.sentence = .plain(team ?
            NBLocalization.text("AI matching hasn't checked this story against the team's interests yet, so it may still move.") :
            NBLocalization.text("AI matching hasn't checked this story against your interests yet, so it may still move."))
        line.icon = "waiting"
        return line
    }

    static func waitingLine() -> RelevanceWhyLine {
        var line = RelevanceWhyLine()
        line.sentence = .plain(NBLocalization.text("This story isn't ready to compare with what relevance learned yet."))
        line.icon = "waiting"
        return line
    }

    /// Nothing moved the story out of Neutral, one sentence for each cause the server gives, and the plainest for a
    /// cause not known here.
    static func nothingLine(_ reason: [String: Any], team: Bool) -> RelevanceWhyLine {
        let text: String
        switch reason["cause"] as? String {
        case "nothing_learned":
            text = team ? NBLocalization.text("Nothing to go on yet. Press More like this or Less like this on a few team stories and they'll start to sort.") :
                NBLocalization.text("Nothing to go on yet. Press More like this or Less like this on a few stories and they'll start to sort.")
        case "no_embedding":
            text = NBLocalization.text("This story can't be compared with what relevance learned, and its site has no reading habits yet.")
        case "no_habits":
            text = team ? NBLocalization.text("Relevance hasn't learned enough from the team's reading to compare stories, and this site has no reading habits yet.") :
                NBLocalization.text("Relevance hasn't learned enough from your reading to compare stories, and this site has no reading habits yet.")
        case "no_interest_match":
            text = team ? NBLocalization.text("It matches none of the team's interests, and nothing else is strong enough to move it.") :
                NBLocalization.text("It matches none of your interests, and nothing else is strong enough to move it.")
        default:
            text = NBLocalization.text("Nothing points either way strongly enough to move it.")
        }
        var line = RelevanceWhyLine()
        line.sentence = .plain(text)
        line.icon = "neutral"
        return line
    }

    // MARK: - The answer

    /// One sentence for each reason, in the server's order. A reason of a kind not known here is left out. The first
    /// training a press overruled offers Edit training, and the first interest the person sees links to the
    /// Interests tab of the side that ranked the story.
    static func reasonLines(_ answer: [String: Any], viewerId: Int?, titleOf: (String) -> String?) -> [RelevanceWhyLine] {
        let team = isTeam(answer)
        let feeds = answer["feeds"] as? [String: Any]
        var lines: [RelevanceWhyLine] = []
        var offered = false
        var linked = false
        for reason in answer["reasons"] as? [[String: Any]] ?? [] {
            let kind = reason["kind"] as? String ?? ""
            var line: RelevanceWhyLine
            switch kind {
            case "press": line = pressLine(reason, viewerId: viewerId, team: team)
            case "training": line = trainingLine(reason, team: team)
            case "similar": line = similarLine(reason, viewerId: viewerId, team: team, feeds: feeds, titleOf: titleOf)
            case "pressed_similar":
                line = pressedSimilarLine(reason, viewerId: viewerId, team: team, feeds: feeds, titleOf: titleOf)
            case "site": line = siteLine(reason, team: team, feeds: feeds, titleOf: titleOf)
            case "interest": line = interestLine(reason, team: team)
            case "waiting": line = waitingLine()
            case "interests_unasked": line = interestsUnaskedLine(team: team)
            case "nothing": line = nothingLine(reason, team: team)
            default: continue
            }
            line.kind = kind
            line.editTraining = line.overruled && !offered
            if line.editTraining { offered = true }
            if kind == "interest" && !line.hidden && !linked {
                linked = true
                line.interestsScope = team ? self.team : personal
                line.interestsTitle = team ? NBLocalization.text("Edit the team's interests") : NBLocalization.text("Edit your interests")
            }
            lines.append(line)
        }
        return lines
    }

    static func explained(_ answer: [String: Any], viewerId: Int?, titleOf: (String) -> String?) -> RelevanceWhyExplained {
        let team = isTeam(answer)
        let tier = TeamReadStatus.intValue(answer["tier"]).flatMap { RelevanceRules.tiers.contains($0) ? $0 : nil } ?? 0
        let teamName = (answer["ranked_by"] as? [String: Any])?["team_name"] as? String
        return RelevanceWhyExplained(
            tier: tier,
            tierLabel: RelevanceRules.label(tier),
            team: team,
            tasteText: team ? NBLocalization.text("Ranked by your team's taste") : NBLocalization.text("Ranked by your taste"),
            teamName: team && !(teamName ?? "").isEmpty ? teamName : nil,
            lines: reasonLines(answer, viewerId: viewerId, titleOf: titleOf),
            learnedScope: team ? self.team : personal,
            learnedTitle: team ? NBLocalization.text("What the team's relevance has learned") :
                NBLocalization.text("What relevance has learned"))
    }

    /// What the sheet says when the server refuses, which asking again would not change, or when no answer came, which
    /// Try again asks again.
    static func refusal(_ response: Any?) -> (text: String, retry: Bool) {
        if let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]), code < 0 {
            if let message = answer["message"] as? String, !message.isEmpty { return (message, false) }
            switch answer["reason"] as? String {
            case "not_allowed": return (NBLocalization.text("Relevance comes with Premium Archive."), false)
            case "invalid": return (NBLocalization.text("That story wasn't understood."), false)
            case "not_readable": return (NBLocalization.text("That story isn't on a site you read."), false)
            case "not_found": return (NBLocalization.text("That story is no longer available."), false)
            default: return (NBLocalization.text("Why this story is here couldn't be worked out."), false)
            }
        }
        return (NBLocalization.text("Couldn't load why this story is here."), true)
    }

    /// The SF Symbol each reason's icon names.
    static func symbol(_ icon: String) -> String {
        switch icon {
        case "more": return "arrow.up.circle"
        case "less": return "arrow.down.circle"
        case "thumb-up": return "hand.thumbsup"
        case "thumb-down": return "hand.thumbsdown"
        case "bookmark": return "bookmark"
        case "book": return "book"
        case "waiting": return "clock"
        default: return "minus.circle"
        }
    }
}

// MARK: - The sheet

/// RelevanceWhy.swift: the one request of an opening, or of Try again, and what it answered.
@MainActor final class RelevanceWhyModel: ObservableObject {
    enum State: Equatable {
        case loading
        case failed(String, retry: Bool)
        case explained(RelevanceWhyExplained)
    }

    let story: [AnyHashable: Any]
    let storyHash: String
    let requests: TeamRequesting
    let viewerId: Int?
    let titleOf: (String) -> String?
    @Published private(set) var state: State = .loading
    private var sequence = 0

    init(story: [AnyHashable: Any], requests: TeamRequesting, viewerId: Int?, titleOf: @escaping (String) -> String?) {
        self.story = story
        storyHash = story["story_hash"] as? String ?? ""
        self.requests = requests
        self.viewerId = viewerId
        self.titleOf = titleOf
    }

    var storyTitle: String { (story["story_title"] as? String) ?? "" }

    func load() {
        sequence += 1
        let mine = sequence
        state = .loading
        requests.get("/relevance/why", RelevanceWhyRules.request(storyHash)) { [weak self] response in
            guard let self, mine == self.sequence else { return }
            if let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 {
                self.state = .explained(RelevanceWhyRules.explained(answer, viewerId: self.viewerId, titleOf: self.titleOf))
            } else {
                let failed = RelevanceWhyRules.refusal(response)
                self.state = .failed(failed.text, retry: failed.retry)
            }
        }
    }
}

struct RelevanceWhyView: View {
    @ObservedObject var model: RelevanceWhyModel
    var close: () -> Void
    var openLearned: (_ scope: String, _ tab: String?) -> Void
    var editTraining: () -> Void
    var openLink: (URL) -> Void

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text(model.storyTitle)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundColor(AICreditsPalette.text)
                        .fixedSize(horizontal: false, vertical: true)
                    content
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .background(AICreditsPalette.background.ignoresSafeArea())
        .environment(\.layoutDirection, NBLocalization.isRightToLeft ? .rightToLeft : .leftToRight)
        .onAppear { if case .loading = model.state { model.load() } }
    }

    var header: some View {
        HStack(spacing: 8) {
            if case let .explained(explained) = model.state {
                RelevanceSignalBars(level: explained.tier + 2)
                Text(explained.tierLabel).font(.headline).foregroundColor(AICreditsPalette.text)
            } else {
                Text(NBLocalization.text("Why it's here")).font(.headline).foregroundColor(AICreditsPalette.text)
            }
            Spacer()
            Button(NBLocalization.text("Close"), action: close)
                .foregroundColor(AICreditsPalette.link)
                .accessibilityIdentifier("relevance-why-close")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(AICreditsPalette.headerBackground)
    }

    @ViewBuilder var content: some View {
        switch model.state {
        case .loading:
            ProgressView().frame(maxWidth: .infinity).padding(.vertical, 20)
        case let .failed(text, retry):
            VStack(alignment: .leading, spacing: 10) {
                Text(text).foregroundColor(AICreditsPalette.errorText)
                if retry {
                    Button(NBLocalization.text("Try again")) { model.load() }.foregroundColor(AICreditsPalette.link)
                }
            }
        case let .explained(explained):
            HStack(spacing: 6) {
                Image(systemName: explained.team ? "person.3" : "arrow.up.arrow.down")
                    .foregroundColor(AICreditsPalette.secondaryText)
                Text(explained.tasteText).foregroundColor(AICreditsPalette.secondaryText)
                if let name = explained.teamName {
                    Text(name).fontWeight(.semibold).foregroundColor(AICreditsPalette.text)
                }
            }
            .font(.system(size: 14))
            .accessibilityIdentifier("relevance-why-taste")
            VStack(alignment: .leading, spacing: 14) {
                ForEach(Array(explained.lines.enumerated()), id: \.offset) { _, line in
                    reason(line)
                }
            }
            Divider()
            Button(explained.learnedTitle) { openLearned(explained.learnedScope, nil) }
                .foregroundColor(AICreditsPalette.link)
                .accessibilityIdentifier("relevance-why-learned")
        }
    }

    func reason(_ line: RelevanceWhyLine) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: RelevanceWhyRules.symbol(line.icon))
                .foregroundColor(line.tone == "like" ? AICreditsPalette.green :
                    line.tone == "dislike" ? AICreditsPalette.red : AICreditsPalette.secondaryText)
                .frame(width: 20)
            VStack(alignment: .leading, spacing: 5) {
                Text(line.sentence.attributed)
                    .font(.system(size: 15))
                    .foregroundColor(AICreditsPalette.text)
                    .fixedSize(horizontal: false, vertical: true)
                if let facts = line.facts {
                    Text(facts).font(.system(size: 13)).foregroundColor(AICreditsPalette.secondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                ForEach(Array(line.examples.enumerated()), id: \.offset) { _, example in
                    exampleRow(example)
                }
                if let note = line.note {
                    Text(note).font(.system(size: 13)).italic().foregroundColor(AICreditsPalette.secondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if line.editTraining {
                    Button(NBLocalization.text("Edit training"), action: editTraining)
                        .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                }
                if let scope = line.interestsScope, let title = line.interestsTitle {
                    Button(title) { openLearned(scope, RelevanceLearnedRules.interestsTab) }
                        .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                        .accessibilityIdentifier("relevance-why-interests")
                }
            }
        }
    }

    func exampleRow(_ example: RelevanceWhyExample) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            let title = example.title.isEmpty ? NBLocalization.text("Untitled story") : example.title
            if let link = example.link {
                Button(title) { openLink(link) }
                    .font(.system(size: 14)).foregroundColor(AICreditsPalette.link).multilineTextAlignment(.leading)
            } else {
                Text(title).font(.system(size: 14)).foregroundColor(AICreditsPalette.text)
            }
            HStack(spacing: 6) {
                if !example.siteTitle.isEmpty { Text(example.siteTitle) }
                if let tag = example.tag { Text(tag) }
                if example.expired { Text(NBLocalization.text("No longer in your feeds")) }
            }
            .font(.system(size: 12))
            .foregroundColor(AICreditsPalette.secondaryText)
        }
        .padding(.leading, 4)
    }
}

/// Four small bars filled by rank, as the group headers draw them (RelevanceViews.swift).
struct RelevanceSignalBars: View {
    let level: Int

    var body: some View {
        HStack(alignment: .bottom, spacing: 2) {
            ForEach(0..<4, id: \.self) { index in
                RoundedRectangle(cornerRadius: 1)
                    .fill(index < level ? AICreditsPalette.link : AICreditsPalette.track)
                    .frame(width: 3, height: CGFloat(5 + index * 3))
            }
        }
        .accessibilityHidden(true)
    }
}

/// RelevanceWhy.swift: opens the sheet for a story, from the row menu and the open story.
@MainActor @objcMembers final class RelevanceWhyPresenter: NSObject {
    /// Whether a story of the open list offers "Why it's here": the same lists that offer More and Less.
    @objc(offersWhyForStory:collection:app:)
    static func offersWhy(_ story: [AnyHashable: Any]?, collection: StoriesCollection?, app: NewsBlurAppDelegate?) -> Bool {
        RelevanceWhyRules.offersWhy(hasPlan: RelevanceRules.hasPlan(isArchive: app?.isPremiumArchive ?? false),
                                    listTakesRelevance: collection.map { RelevanceList.offersRelevance($0) } ?? false,
                                    storyHash: story?["story_hash"] as? String)
    }

    @objc(showForStory:)
    static func show(_ story: [AnyHashable: Any]) {
        guard let app = NewsBlurAppDelegate.shared,
              offersWhy(story, collection: app.storiesCollection, app: app),
              let presenter = TeamMarkRead.topPresenter() else { return }
        let viewerId = TeamFeedList.shared.viewerId ?? TeamReadStatus.intValue(app.dictSocialProfile?["user_id"])
        let model = RelevanceWhyModel(story: story, requests: RelevanceRequests.make(viewerId: viewerId), viewerId: viewerId, titleOf: { feedId in
                (app.getFeed(feedId)?["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            })
        let controller = UIHostingController(rootView: AnyView(EmptyView()))
        controller.rootView = AnyView(RelevanceWhyView(
            model: model,
            close: { [weak controller] in controller?.dismiss(animated: true) },
            openLearned: { [weak controller] scope, tab in
                controller?.dismiss(animated: true) {
                    RelevanceLearnedPresenter.show(scope: scope, tab: tab)
                }
            },
            editTraining: { [weak controller] in
                controller?.dismiss(animated: true) {
                    app.activeStory = story
                    app.openTrainStory(TeamMarkRead.topPresenter()?.view)
                }
            },
            openLink: { UIApplication.shared.open($0) }))
        controller.modalPresentationStyle = .pageSheet
        if let sheet = controller.sheetPresentationController {
            sheet.detents = [.medium(), .large()]
            sheet.prefersGrabberVisible = true
        }
        presenter.present(controller, animated: true)
    }
}
