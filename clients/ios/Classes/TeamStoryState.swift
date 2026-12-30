//
//  TeamStoryState.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// Pure models and rules for Reading together (Step 17 I1–I3, matching web's common/team_story_state.js and
/// apps/team/{story_state,story_comments,notices,presence,while_away}.py). Kept free of UIKit and networking so
/// NewsBlurTests/TeamStoryStateTests.swift checks every rule directly.
struct TeamStoryComment: Equatable, Identifiable {
    let id: String
    let userId: Int
    let text: String
    let mentions: [Int]
    let highlight: String?
    let createdAt: Int
    let editedAt: Int?
    let removed: Bool
    let removedBy: Int?

    init(id: String, userId: Int, text: String, mentions: [Int] = [], highlight: String? = nil,
         createdAt: Int = 0, editedAt: Int? = nil, removed: Bool = false, removedBy: Int? = nil) {
        self.id = id
        self.userId = userId
        self.text = text
        self.mentions = mentions
        self.highlight = highlight
        self.createdAt = createdAt
        self.editedAt = editedAt
        self.removed = removed
        self.removedBy = removedBy
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = dict["id"] as? String, !id.isEmpty,
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.id = id
        self.userId = userId
        self.text = dict["text"] as? String ?? ""
        self.mentions = (dict["mentions"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        let hl = dict["highlight"] as? String
        self.highlight = (hl?.isEmpty == false) ? hl : nil
        self.createdAt = TeamReadStatus.intValue(dict["created_at"]) ?? TeamReadStatus.intValue(dict["at"]) ?? 0
        self.editedAt = TeamReadStatus.intValue(dict["edited_at"])
        self.removed = (dict["removed"] as? NSNumber)?.boolValue == true
        self.removedBy = TeamReadStatus.intValue(dict["removed_by"])
    }

    var dictionary: [String: Any] {
        var out: [String: Any] = [
            "id": id,
            "user_id": userId,
            "text": text,
            "created_at": createdAt,
        ]
        if !mentions.isEmpty { out["mentions"] = mentions }
        if let highlight, !highlight.isEmpty { out["highlight"] = highlight }
        if let editedAt { out["edited_at"] = editedAt }
        if removed { out["removed"] = true }
        if let removedBy { out["removed_by"] = removedBy }
        return out
    }
}

struct TeamMustRead: Equatable {
    struct Ack: Equatable {
        let userId: Int
        let at: Int?
    }

    let by: Int
    let at: Int?
    let acks: [Ack]
    let audience: Int?

    init(by: Int, at: Int? = nil, acks: [Ack] = [], audience: Int? = nil) {
        self.by = by
        self.at = at
        self.acks = acks
        self.audience = audience
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let by = TeamReadStatus.intValue(dict["by"]) else { return nil }
        self.by = by
        self.at = TeamReadStatus.intValue(dict["at"])
        self.audience = TeamReadStatus.intValue(dict["audience"])
        var parsed: [Ack] = []
        for entry in dict["acks"] as? [Any] ?? [] {
            if let pair = entry as? [Any], let uid = TeamReadStatus.intValue(pair.first) {
                parsed.append(Ack(userId: uid, at: pair.count > 1 ? TeamReadStatus.intValue(pair[1]) : nil))
            } else if let uid = TeamReadStatus.intValue(entry) {
                parsed.append(Ack(userId: uid, at: nil))
            }
        }
        self.acks = parsed
    }
}

struct TeamStoryState: Equatable {
    let claimedBy: Int?
    let claimedAt: Int?
    let assignee: Int?
    let assignedBy: Int?
    let assignedAt: Int?
    let due: String?
    let note: String?
    let handed: Bool
    let assignDoneAt: Int?
    let status: String?
    let statusBy: Int?
    let statusAt: Int?
    let mustRead: TeamMustRead?
    let reactions: [String: [Int]]
    let comments: Int
    let commentThread: [TeamStoryComment]
    let commentThreadMore: Bool
    let privateStory: Bool

    init(claimedBy: Int? = nil, claimedAt: Int? = nil, assignee: Int? = nil, assignedBy: Int? = nil,
         assignedAt: Int? = nil, due: String? = nil, note: String? = nil, handed: Bool = false,
         assignDoneAt: Int? = nil, status: String? = nil, statusBy: Int? = nil, statusAt: Int? = nil,
         mustRead: TeamMustRead? = nil, reactions: [String: [Int]] = [:], comments: Int = 0,
         commentThread: [TeamStoryComment] = [], commentThreadMore: Bool = false, privateStory: Bool = false) {
        self.claimedBy = claimedBy
        self.claimedAt = claimedAt
        self.assignee = assignee
        self.assignedBy = assignedBy
        self.assignedAt = assignedAt
        self.due = due
        self.note = note
        self.handed = handed
        self.assignDoneAt = assignDoneAt
        self.status = status
        self.statusBy = statusBy
        self.statusAt = statusAt
        self.mustRead = mustRead
        self.reactions = reactions
        self.comments = comments
        self.commentThread = commentThread
        self.commentThreadMore = commentThreadMore
        self.privateStory = privateStory
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], !dict.isEmpty else { return nil }
        self.claimedBy = TeamReadStatus.intValue(dict["claimed_by"])
        self.claimedAt = TeamReadStatus.intValue(dict["claimed_at"])
        self.assignee = TeamReadStatus.intValue(dict["assignee"])
        self.assignedBy = TeamReadStatus.intValue(dict["assigned_by"])
        self.assignedAt = TeamReadStatus.intValue(dict["assigned_at"])
        let dueStr = dict["due"] as? String
        self.due = (dueStr?.isEmpty == false) ? dueStr : nil
        let noteStr = dict["note"] as? String
        self.note = (noteStr?.isEmpty == false) ? noteStr : nil
        self.handed = (dict["handed"] as? NSNumber)?.boolValue == true
        self.assignDoneAt = TeamReadStatus.intValue(dict["assign_done_at"])
        let statusStr = dict["status"] as? String
        self.status = (statusStr?.isEmpty == false) ? statusStr : nil
        self.statusBy = TeamReadStatus.intValue(dict["status_by"])
        self.statusAt = TeamReadStatus.intValue(dict["status_at"])
        self.mustRead = TeamMustRead(json: dict["must_read"])
        var reactMap: [String: [Int]] = [:]
        if let rawReact = dict["reactions"] as? [String: Any] {
            for (emoji, rawUsers) in rawReact {
                let ids = (rawUsers as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
                if !ids.isEmpty { reactMap[emoji] = ids }
            }
        }
        self.reactions = reactMap
        self.comments = TeamReadStatus.intValue(dict["comments"]) ?? 0
        self.commentThread = (dict["comment_thread"] as? [Any] ?? []).compactMap { TeamStoryComment(json: $0) }
        self.commentThreadMore = (dict["comment_thread_more"] as? NSNumber)?.boolValue == true
        self.privateStory = (dict["private_story"] as? NSNumber)?.boolValue == true
    }
}

struct TeamSavedTag: Equatable, Identifiable {
    var id: String { tag }
    let tag: String
    let count: Int
}

struct TeamSavedSummary: Equatable {
    let total: Int
    let tags: [TeamSavedTag]
    let highlights: Int

    init(total: Int = 0, tags: [TeamSavedTag] = [], highlights: Int = 0) {
        self.total = total
        self.tags = tags
        self.highlights = highlights
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        self.total = TeamReadStatus.intValue(dict["total"]) ?? 0
        self.highlights = TeamReadStatus.intValue(dict["highlights"]) ?? 0
        self.tags = (dict["tags"] as? [Any] ?? []).compactMap { entry in
            guard let item = entry as? [String: Any],
                  let tag = item["tag"] as? String, !tag.isEmpty else { return nil }
            return TeamSavedTag(tag: tag, count: TeamReadStatus.intValue(item["count"]) ?? 0)
        }
    }
}

struct TeamPresenceEntry: Equatable {
    let place: String
    let since: Int
}

struct TeamNoticeChoices: Equatable {
    var phone: Bool
    var browser: Bool
    var email: Bool

    static let defaults = TeamNoticeChoices(phone: true, browser: true, email: true)

    var anyOn: Bool { phone || browser || email }

    init(phone: Bool = true, browser: Bool = true, email: Bool = true) {
        self.phone = phone
        self.browser = browser
        self.email = email
    }

    init(json: [String: Any]?) {
        guard let json else {
            self = .defaults
            return
        }
        self.phone = (json["phone"] as? NSNumber)?.boolValue ?? true
        self.browser = (json["browser"] as? NSNumber)?.boolValue ?? true
        self.email = (json["email"] as? NSNumber)?.boolValue ?? true
    }
}

struct TeamNoticeItem: Equatable, Identifiable {
    let id: String
    let kind: String
    let storyHash: String
    let storyFeedId: Int
    let storyTitle: String
    let actorId: Int?
    let text: String?
    let due: String?
    let at: Int
    let doneAt: Int?
    let acknowledged: Bool

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let kind = dict["kind"] as? String,
              let hash = dict["story_hash"] as? String else { return nil }
        self.id = (dict["id"] as? String) ?? "\(kind):\(hash)"
        self.kind = kind
        self.storyHash = hash
        self.storyFeedId = TeamReadStatus.intValue(dict["story_feed_id"]) ?? 0
        self.storyTitle = dict["story_title"] as? String ?? ""
        self.actorId = TeamReadStatus.intValue(dict["actor_id"])
        let preview = dict["text"] as? String
        self.text = (preview?.isEmpty == false) ? preview : nil
        let dueStr = dict["due"] as? String
        self.due = (dueStr?.isEmpty == false) ? dueStr : nil
        self.at = TeamReadStatus.intValue(dict["at"]) ?? 0
        self.doneAt = TeamReadStatus.intValue(dict["done_at"])
        self.acknowledged = (dict["acknowledged"] as? NSNumber)?.boolValue == true
    }
}

enum TeamDueState: String, Equatable {
    case done
    case overdue
    case today
    case tomorrow
    case later
}

enum TeamWordTone: Equatable {
    case quiet
    case accent
    case forYou
    case must
    case overdue
    case done
}

struct TeamRowWord: Equatable {
    let text: String
    let tone: TeamWordTone
    let acked: Bool
}

struct TeamRowCount: Equatable {
    let emoji: String?
    let isComments: Bool
    let mentioned: Bool
    let count: Int
}

struct TeamStoryRowSummary: Equatable {
    let words: [TeamRowWord]
    let counts: [TeamRowCount]
    let isIgnored: Bool
}

struct TeamMentionSegment: Equatable {
    let isMention: Bool
    let text: String
    let userId: Int?
    let isYou: Bool
    let isActive: Bool
}

struct TeamMentionQuery: Equatable {
    let query: String
    let start: Int
    let end: Int
}

struct TeamEmojiGroup: Identifiable {
    let id: String
    let label: String
    let emojis: [String]
}

enum TeamStoryRules {
    /// Matches apps/team/presence.py FADE_SECONDS.
    static let presenceFadeSeconds = 300

    static let quickReactions = ["👍", "👀", "🔥", "✅", "❤️", "😂"]

    static var emojiGroups: [TeamEmojiGroup] {
        [
            TeamEmojiGroup(
                id: "work",
                label: NBLocalization.text("Editorial"),
                emojis: ["👍", "👎", "👀", "🔥", "✅", "❤️", "🎯", "📌", "⚡", "🚨", "💡", "🔍", "📝", "📰", "📣", "🙌", "👏", "🤔", "😮", "😂", "🙏", "💯", "🚀", "⏰"]
            ),
            TeamEmojiGroup(
                id: "faces",
                label: NBLocalization.text("Faces"),
                emojis: ["😀", "😃", "😄", "😊", "🙂", "😉", "😍", "🤩", "😎", "🤓", "🧐", "🤨", "😕", "😟", "😮", "😲", "😳", "🤯", "😬", "😅", "😢", "😭", "😤", "😴"]
            ),
            TeamEmojiGroup(
                id: "hands",
                label: NBLocalization.text("Hands"),
                emojis: ["👌", "✌️", "🤞", "🤟", "🤘", "🤙", "👈", "👉", "👆", "👇", "☝️", "✋", "🤚", "👋", "🤝", "💪", "✍️", "🫡", "🫶", "🫵"]
            ),
            TeamEmojiGroup(
                id: "symbols",
                label: NBLocalization.text("Symbols"),
                emojis: ["⭐", "🌟", "✨", "💥", "❗", "❓", "⚠️", "🛑", "🟢", "🟡", "🔴", "🔵", "✔️", "❌", "➕", "➖", "💬", "🏷️", "📎", "🔒"]
            ),
        ]
    }

    static let statuses = ["new", "in_review", "done", "ignored"]

    static func statusLabel(_ status: String?) -> String {
        switch status {
        case "in_review": return NBLocalization.text("In review")
        case "done": return NBLocalization.text("Done")
        case "ignored": return NBLocalization.text("Ignored")
        default: return NBLocalization.text("New")
        }
    }

    static func statusHint(_ status: String?) -> String {
        switch status {
        case "in_review": return NBLocalization.text("Someone is on it")
        case "done": return NBLocalization.text("Nothing more to do (marks read)")
        case "ignored": return NBLocalization.text("Not for us (marks read)")
        default: return NBLocalization.text("Nobody has looked yet")
        }
    }

    static func personName(_ userId: Int?, members: [TeamMember], viewerId: Int?,
                           formerNames: [String: String] = [:], capitalize: Bool = false) -> String {
        guard let userId else {
            return capitalize ? NBLocalization.text("A former teammate") : NBLocalization.text("a former teammate")
        }
        if let viewerId, userId == viewerId {
            return capitalize ? NBLocalization.text("You") : NBLocalization.text("you")
        }
        if let member = TeamReadStatus.member(members, userId) {
            return member.username
        }
        if let former = formerNames[String(userId)], !former.isEmpty {
            return former
        }
        return capitalize ? NBLocalization.text("A former teammate") : NBLocalization.text("a former teammate")
    }

    static func localYMD(_ date: Date = Date(), calendar: Calendar = .current) -> String {
        let comps = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", comps.year ?? 2026, comps.month ?? 1, comps.day ?? 1)
    }

    private static func dayNumber(_ ymd: String?) -> Int? {
        guard let ymd else { return nil }
        let parts = ymd.split(separator: "-")
        guard parts.count == 3,
              let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2]) else { return nil }
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        guard let date = cal.date(from: DateComponents(year: y, month: m, day: d)) else { return nil }
        return Int(floor(date.timeIntervalSince1970 / 86400.0))
    }

    static func dueState(due: String?, assignDoneAt: Int?, todayYMD: String? = nil) -> TeamDueState? {
        if assignDoneAt != nil { return .done }
        guard let dueNum = dayNumber(due), let todayNum = dayNumber(todayYMD ?? localYMD()) else { return nil }
        let diff = dueNum - todayNum
        if diff < 0 { return .overdue }
        if diff == 0 { return .today }
        if diff == 1 { return .tomorrow }
        return .later
    }

    static func formatDue(_ ymd: String?, todayYMD: String? = nil, locale: Locale = .current) -> String {
        guard let ymd else { return "" }
        switch dueState(due: ymd, assignDoneAt: nil, todayYMD: todayYMD) {
        case .today: return NBLocalization.text("today")
        case .tomorrow: return NBLocalization.text("tomorrow")
        default:
            let parts = ymd.split(separator: "-")
            guard parts.count == 3,
                  let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2]) else { return ymd }
            var cal = Calendar(identifier: .gregorian)
            cal.timeZone = TimeZone(secondsFromGMT: 0)!
            guard let date = cal.date(from: DateComponents(year: y, month: m, day: d, hour: 12)) else { return ymd }
            let fmt = DateFormatter()
            fmt.locale = locale
            fmt.timeZone = TimeZone(secondsFromGMT: 0)
            fmt.setLocalizedDateFormatFromTemplate("MMMd")
            return fmt.string(from: date)
        }
    }

    static func claimWords(_ state: TeamStoryState, members: [TeamMember], viewerId: Int?,
                           formerNames: [String: String] = [:]) -> String? {
        guard let claimedBy = state.claimedBy else { return nil }
        if let viewerId, claimedBy == viewerId { return NBLocalization.text("You have this") }
        let name = personName(claimedBy, members: members, viewerId: viewerId, formerNames: formerNames)
        return String(format: NBLocalization.text("%@ has this"), name)
    }

    static func assignmentWords(_ state: TeamStoryState, members: [TeamMember], viewerId: Int?,
                                formerNames: [String: String] = [:], todayYMD: String? = nil,
                                locale: Locale = .current) -> (tone: TeamWordTone, dueState: TeamDueState?, short: String, long: String)? {
        guard let assignee = state.assignee else { return nil }
        let isViewer = viewerId != nil && assignee == viewerId
        let byViewer = viewerId != nil && state.assignedBy == viewerId
        let assigneeName = personName(assignee, members: members, viewerId: viewerId, formerNames: formerNames)
        let assigneeCap = personName(assignee, members: members, viewerId: viewerId, formerNames: formerNames, capitalize: true)
        let byName = personName(state.assignedBy, members: members, viewerId: viewerId, formerNames: formerNames)
        let ds = dueState(due: state.due, assignDoneAt: state.assignDoneAt, todayYMD: todayYMD)

        if ds == .done {
            let text = String(format: NBLocalization.text("Done by %@"), assigneeName)
            return (.done, .done, text, text)
        }

        if state.handed {
            if isViewer {
                let text = String(format: NBLocalization.text("%@ sent you this"), byName)
                return (.forYou, ds, text, text)
            }
            if byViewer {
                let text = String(format: NBLocalization.text("Sent to %@"), assigneeName)
                return (.accent, ds, text, text)
            }
            return (.accent, ds,
                    String(format: NBLocalization.text("Sent to %@"), assigneeName),
                    String(format: NBLocalization.text("%1$@ sent it to %2$@"), byName, assigneeName))
        }

        if let due = state.due {
            let dueText = formatDue(due, todayYMD: todayYMD, locale: locale)
            if ds == .overdue {
                return (.overdue, .overdue,
                        String(format: NBLocalization.text("%1$@, overdue since %2$@"), assigneeCap, dueText),
                        String(format: NBLocalization.text("%1$@, due %2$@, overdue"), assigneeCap, dueText))
            }
            let tone: TeamWordTone = (ds == .today) ? .must : (isViewer ? .forYou : .accent)
            let text = String(format: NBLocalization.text("%1$@, due %2$@"), assigneeCap, dueText)
            return (tone, ds, text, text)
        }

        let text = String(format: NBLocalization.text("Assigned to %@"), assigneeName)
        return (isViewer ? .forYou : .accent, nil, text, text)
    }

    static func mustReadInfo(_ state: TeamStoryState, members: [TeamMember], viewerId: Int?,
                             formerNames: [String: String] = [:], siteViewerIds: [Int]? = nil) -> (acked: Bool, count: Int, total: Int, countWords: String, byName: String, waitingIds: [Int])? {
        guard let mr = state.mustRead else { return nil }
        let ackIds = Set(mr.acks.map(\.userId))
        let acked = viewerId.map { ackIds.contains($0) } ?? false
        let baseTotal = mr.audience ?? siteViewerIds?.count ?? members.count
        let total = max(baseTotal, ackIds.count)
        let audience = siteViewerIds ?? members.map(\.userId)
        let waiting = audience.filter { !ackIds.contains($0) }
        let words = String(format: NBLocalization.text("%1$d of %2$d got it"), ackIds.count, total)
        let byName = personName(mr.by, members: members, viewerId: viewerId, formerNames: formerNames)
        return (acked, ackIds.count, total, words, byName, waiting)
    }

    static func sortedReactions(_ state: TeamStoryState) -> [(emoji: String, userIds: [Int])] {
        state.reactions
            .filter { !$0.value.isEmpty }
            .map { (emoji: $0.key, userIds: $0.value) }
            .sorted { a, b in
                if a.userIds.count != b.userIds.count { return a.userIds.count > b.userIds.count }
                return a.emoji < b.emoji
            }
    }

    static func threadMentionsViewer(_ state: TeamStoryState, viewerId: Int?) -> Bool {
        guard let viewerId else { return false }
        return state.commentThread.contains { !$0.removed && $0.mentions.contains(viewerId) }
    }

    /// Quiet one-line story row summary: words in action order (must read, for you, claim, assignment, status)
    /// followed by reaction and comment counts. Matches web's common/team_story_state.js row_summary.
    static func rowSummary(for state: TeamStoryState?, members: [TeamMember], viewerId: Int?,
                           formerNames: [String: String] = [:], todayYMD: String? = nil,
                           inForYou: Bool = false, locale: Locale = .current) -> TeamStoryRowSummary? {
        guard let state else { return nil }
        var words: [TeamRowWord] = []

        if let mr = mustReadInfo(state, members: members, viewerId: viewerId, formerNames: formerNames) {
            words.append(TeamRowWord(
                text: mr.acked ? NBLocalization.text("Must read, you got it") : NBLocalization.text("Must read"),
                tone: mr.acked ? .quiet : .must,
                acked: mr.acked
            ))
        }

        let assign = assignmentWords(state, members: members, viewerId: viewerId, formerNames: formerNames,
                                     todayYMD: todayYMD, locale: locale)
        if let assign, assign.tone == .forYou, !inForYou {
            words.append(TeamRowWord(text: assign.short, tone: .forYou, acked: false))
        }

        if let claim = claimWords(state, members: members, viewerId: viewerId, formerNames: formerNames) {
            words.append(TeamRowWord(text: claim, tone: .accent, acked: false))
        }

        if let assign, assign.tone != .forYou {
            words.append(TeamRowWord(text: assign.short, tone: assign.tone, acked: false))
        }

        let doneTwice = assign?.dueState == .done && state.status == "done"
        if let status = state.status, status != "new", !doneTwice {
            let tone: TeamWordTone = status == "done" ? .done : (status == "in_review" ? .accent : .quiet)
            words.append(TeamRowWord(text: statusLabel(status), tone: tone, acked: false))
        }

        var counts: [TeamRowCount] = sortedReactions(state).map { r in
            TeamRowCount(emoji: r.emoji, isComments: false, mentioned: false, count: r.userIds.count)
        }
        if state.comments > 0 {
            counts.append(TeamRowCount(
                emoji: nil,
                isComments: true,
                mentioned: threadMentionsViewer(state, viewerId: viewerId),
                count: state.comments
            ))
        }

        if words.isEmpty && counts.isEmpty && state.status != "ignored" { return nil }
        return TeamStoryRowSummary(words: words, counts: counts, isIgnored: state.status == "ignored")
    }

    // MARK: - Mentions & comments

    private static let mentionRegex = try! NSRegularExpression(pattern: "(^|[\\s(\\[{\".,;:!?])(@([A-Za-z0-9_.-]+))")

    static func parseMentions(in text: String, members: [TeamMember], viewerId: Int?) -> [TeamMentionSegment] {
        guard !text.isEmpty else { return [] }
        var byLower: [String: TeamMember] = [:]
        for m in members { byLower[m.username.lowercased()] = m }

        let ns = text as NSString
        let matches = mentionRegex.matches(in: text, range: NSRange(location: 0, length: ns.length))
        var result: [TeamMentionSegment] = []
        var last = 0

        for match in matches {
            let prefixRange = match.range(at: 1)
            let tokenStart = match.range.location + prefixRange.length
            let rawName = ns.substring(with: match.range(at: 3))
            let trimmed = String(rawName.reversed().drop { ".,;:!?".contains($0) }.reversed())
            let trailing = String(rawName.dropFirst(trimmed.count))

            if tokenStart > last {
                let before = ns.substring(with: NSRange(location: last, length: tokenStart - last))
                result.append(TeamMentionSegment(isMention: false, text: before, userId: nil, isYou: false, isActive: false))
            }
            if trimmed.isEmpty {
                let raw = ns.substring(with: match.range(at: 2))
                result.append(TeamMentionSegment(isMention: false, text: raw, userId: nil, isYou: false, isActive: false))
            } else {
                let found = byLower[trimmed.lowercased()]
                result.append(TeamMentionSegment(
                    isMention: true,
                    text: "@\(trimmed)",
                    userId: found?.userId,
                    isYou: found != nil && found?.userId == viewerId,
                    isActive: found != nil
                ))
                if !trailing.isEmpty {
                    result.append(TeamMentionSegment(isMention: false, text: trailing, userId: nil, isYou: false, isActive: false))
                }
            }
            last = match.range.location + match.range.length
        }

        if last < ns.length {
            let rest = ns.substring(with: NSRange(location: last, length: ns.length - last))
            result.append(TeamMentionSegment(isMention: false, text: rest, userId: nil, isYou: false, isActive: false))
        }
        return result
    }

    static func extractMentionIds(from text: String, offeredMembers: [TeamMember], viewerId: Int?) -> [Int] {
        var seen = Set<Int>()
        var ids: [Int] = []
        for seg in parseMentions(in: text, members: offeredMembers, viewerId: viewerId) {
            if seg.isMention, let uid = seg.userId, !seen.contains(uid) {
                seen.insert(uid)
                ids.append(uid)
            }
        }
        return ids
    }

    static func activeMentionQuery(in text: String, cursorOffset: Int? = nil) -> TeamMentionQuery? {
        let pos = max(0, min(cursorOffset ?? text.count, text.count))
        let before = String(text.prefix(pos))
        let regex = try! NSRegularExpression(pattern: "(^|[\\s(\\[{\"'])@([A-Za-z0-9_.-]*)$")
        let ns = before as NSString
        guard let match = regex.firstMatch(in: before, range: NSRange(location: 0, length: ns.length)) else { return nil }
        let query = ns.substring(with: match.range(at: 2))
        return TeamMentionQuery(query: query, start: pos - query.count - 1, end: pos)
    }

    static func mergeComment(_ comment: TeamStoryComment, into thread: [TeamStoryComment]) -> [TeamStoryComment] {
        var list = thread
        if let idx = list.firstIndex(where: { $0.id == comment.id }) {
            list[idx] = comment
            return list
        }
        list.append(comment)
        list.sort { a, b in
            if a.createdAt != b.createdAt { return a.createdAt < b.createdAt }
            return a.id < b.id
        }
        return list
    }

    /// Merges an incoming team_story dict (from an action response or realtime `team:story` message, which never
    /// carries `comment_thread`) into the story's existing team_story while preserving any loaded `comment_thread`
    /// and `comment_thread_more` (matching web's team_story_view.js `apply_team_story`).
    static func mergedTeamStory(_ incoming: [String: Any]?, into current: [String: Any]?) -> [String: Any]? {
        var merged = incoming ?? [:]
        if merged["comment_thread"] == nil, let thread = current?["comment_thread"] {
            merged["comment_thread"] = thread
            if (current?["comment_thread_more"] as? NSNumber)?.boolValue == true {
                merged["comment_thread_more"] = true
            }
        }
        return merged.isEmpty ? nil : merged
    }

    /// Applies the response of `/team/stories/comment`, `/comment/edit`, or `/comment/delete`, which returns both
    /// `team_story` (without `comment_thread`) and `comment`: preserves the existing thread, updates `team_story`,
    /// and merges the returned comment into `comment_thread` so posted, edited, and deleted comments show right away.
    static func applyingCommentResponse(_ response: [String: Any]?, to current: [String: Any]?) -> [String: Any]? {
        let incomingTeamStory = response?["team_story"] as? [String: Any]
        var ts: [String: Any]
        if let incomingTeamStory {
            ts = mergedTeamStory(incomingTeamStory, into: current) ?? [:]
        } else {
            ts = current ?? [:]
        }
        if let comment = TeamStoryComment(json: response?["comment"]) {
            let existingThread = (ts["comment_thread"] as? [Any] ?? []).compactMap { TeamStoryComment(json: $0) }
            let hadIt = existingThread.contains { $0.id == comment.id }
            let merged = mergeComment(comment, into: existingThread)
            ts["comment_thread"] = merged.map(\.dictionary)
            if let incomingTeamStory {
                ts["comments"] = TeamReadStatus.intValue(incomingTeamStory["comments"]) ?? 0
            } else if let totalCount = TeamReadStatus.intValue(response?["comments"]) {
                ts["comments"] = totalCount
            } else if !hadIt && !comment.removed {
                let prev = TeamReadStatus.intValue(ts["comments"]) ?? existingThread.filter { !$0.removed }.count
                ts["comments"] = prev + 1
            } else if comment.removed {
                let prev = TeamReadStatus.intValue(ts["comments"]) ?? merged.filter { !$0.removed }.count
                ts["comments"] = max(0, hadIt ? prev - 1 : prev)
            }
        }
        return ts.isEmpty ? nil : ts
    }

    /// Oldest loaded comment id in a story's `team_story.comment_thread` (stored oldest-first), used as the
    /// `before` cursor for `/team/stories/comments`.
    static func oldestCommentId(in teamStory: [String: Any]?) -> String? {
        let thread = (teamStory?["comment_thread"] as? [Any] ?? []).compactMap { TeamStoryComment(json: $0) }
        return thread.first?.id
    }

    /// Prepends an older page returned by `/team/stories/comments?before=...` ahead of the already-loaded thread,
    /// deduplicating by id while keeping existing live entries intact.
    static func prependCommentPage(_ olderPage: [TeamStoryComment], to existing: [TeamStoryComment]) -> [TeamStoryComment] {
        let existingIds = Set(existing.map(\.id))
        var seen = Set<String>()
        let uniqueOlder = olderPage.filter { comment in
            !existingIds.contains(comment.id) && seen.insert(comment.id).inserted
        }
        return uniqueOlder + existing
    }

    /// Merges a page of earlier comments into `team_story` without overwriting the story's total `comments` count.
    static func applyingEarlierComments(_ olderPage: [TeamStoryComment], hasMore: Bool, to current: [String: Any]?) -> [String: Any] {
        var ts = current ?? [:]
        let existing = (ts["comment_thread"] as? [Any] ?? []).compactMap { TeamStoryComment(json: $0) }
        let combined = prependCommentPage(olderPage, to: existing)
        ts["comment_thread"] = combined.map(\.dictionary)
        ts["comment_thread_more"] = hasMore
        return ts
    }

    // MARK: - Presence & While away

    static func presenceForFolder(folderId: Int?, presence: [Int: TeamPresenceEntry], viewerId: Int?,
                                  now: Int = Int(Date().timeIntervalSince1970), readMode: String? = nil) -> [Int] {
        guard let folderId, readMode != "personal" else { return [] }
        let target = "folder:\(folderId)"
        let cutoff = now - presenceFadeSeconds
        return presence
            .filter { uid, entry in
                uid != viewerId && entry.place == target && entry.since >= cutoff
            }
            .sorted { a, b in
                if a.value.since != b.value.since { return a.value.since < b.value.since }
                return a.key < b.key
            }
            .map(\.key)
    }

    static func presenceLineText(userIds: [Int], members: [TeamMember], folderName: String? = nil) -> String {
        guard !userIds.isEmpty else { return "" }
        let names = userIds.map { TeamReadStatus.member(members, $0)?.username ?? NBLocalization.text("Someone") }
        let joined = TeamReadStatus.listNames(names)
        if let folderName, !folderName.isEmpty {
            return names.count == 1 ?
                String(format: NBLocalization.text("%1$@ is reading %2$@ now"), joined, folderName) :
                String(format: NBLocalization.text("%1$@ are reading %2$@ now"), joined, folderName)
        }
        return names.count == 1 ?
            String(format: NBLocalization.text("%@ is reading this folder now."), joined) :
            String(format: NBLocalization.text("%@ are reading this folder now."), joined)
    }

    static func whileAwayEmptyText(sinceLabel: String, totalReads: Int) -> String {
        if totalReads > 0 {
            return totalReads == 1 ?
                String(format: NBLocalization.text("Nothing was sent to you or flagged for you since %@. The team read 1 story meanwhile."), sinceLabel) :
                String(format: NBLocalization.text("Nothing was sent to you or flagged for you since %1$@. The team read %2$d stories meanwhile."), sinceLabel, totalReads)
        }
        return String(format: NBLocalization.text("Nothing new for you since %@."), sinceLabel)
    }

    // MARK: - Realtime message parsers

    static func parseStoryMessage(_ message: String) -> (storyHash: String, payload: [String: Any])? {
        guard message.hasPrefix("team:story:") else { return nil }
        let rest = String(message.dropFirst("team:story:".count))
        guard let range = rest.range(of: ":{") else { return nil }
        let hash = String(rest[..<range.lowerBound])
        guard !hash.isEmpty else { return nil }
        let jsonStr = String(rest[rest.index(after: range.lowerBound)...])
        guard let data = jsonStr.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        return (hash, obj)
    }

    static func parseCommentMessage(_ message: String) -> (storyHash: String, comment: TeamStoryComment)? {
        guard message.hasPrefix("team:comment:") else { return nil }
        let rest = String(message.dropFirst("team:comment:".count))
        guard let range = rest.range(of: ":{") else { return nil }
        let hash = String(rest[..<range.lowerBound])
        guard !hash.isEmpty else { return nil }
        let jsonStr = String(rest[rest.index(after: range.lowerBound)...])
        guard let data = jsonStr.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let comment = TeamStoryComment(json: obj) else { return nil }
        return (hash, comment)
    }

    static func parseNoticeMessage(_ message: String) -> [String: Any]? {
        guard message.hasPrefix("team:notice:") else { return nil }
        let jsonStr = String(message.dropFirst("team:notice:".count))
        guard let data = jsonStr.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        return obj
    }

    static func parsePresenceMessage(_ message: String) -> (userId: Int, place: String, at: Int)? {
        guard message.hasPrefix("team:presence:") else { return nil }
        let rest = String(message.dropFirst("team:presence:".count))
        guard let first = rest.firstIndex(of: ":"),
              let last = rest.lastIndex(of: ":"),
              first < last else { return nil }
        guard let uid = Int(rest[..<first]),
              let at = Int(rest[rest.index(after: last)...]) else { return nil }
        let place = String(rest[rest.index(after: first)..<last])
        guard !place.isEmpty else { return nil }
        return (uid, place, at)
    }

    static func parseAwayMessage(_ message: String) -> (valid: Bool, since: Int?) {
        guard message.hasPrefix("team:away:") else { return (false, nil) }
        let rest = String(message.dropFirst("team:away:".count))
        if rest == "none" { return (true, nil) }
        guard let ts = Int(rest) else { return (false, nil) }
        return (true, ts)
    }
}
