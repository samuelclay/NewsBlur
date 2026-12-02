//
//  RelevanceOrder.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// RelevanceOrder.swift: the third story order, Relevance, beside Newest first and Oldest, for Premium Archive and up
/// (every team seat included). A list in relevance order is served in five groups, Highly relevant to Not at all
/// relevant, from a snapshot the server takes when the list opens and pages by cursor (apps/relevance/order.py,
/// order=relevance on /reader/feed/<id> and /reader/river_stories). The rules are the web's
/// (media/js/newsblur/common/relevance_order.js), kept apart from drawing so NewsBlurTests/RelevanceTests.swift checks
/// them. FeedDetailObjCViewController.m sends the pages and draws the rows; StoriesCollection.m keeps a collapsed
/// group's stories out of the list.
///
/// An account that never chooses Relevance gets none of this: its requests carry nothing new, its answers leave
/// nothing behind, and its story list is built exactly as before.

/// The lists a story list can be, as far as the order goes.
struct RelevanceListKind: Equatable {
    /// A site, a folder of the person's own sites, All Site Stories or Infrequent Site Stories.
    var ownSitesOrRiver = false
    /// Saved stories, Read stories, a blurblog or the global shared stories, trending, the Daily Briefing, a widget's
    /// list, a dashboard module, or search results: never in relevance order.
    var other = false
}

/// One row of a list in relevance order: a group's header, or a story by its position in the visible stories.
enum RelevanceRow: Equatable {
    case header(tier: Int)
    case story(Int)
}

/// A group's header: its name, unread count, how many of the bottom group's unread stories training hides, and
/// whether the person has it collapsed.
struct RelevanceGroupHeader: Equatable {
    let tier: Int
    let label: String
    let count: Int
    let hiddenText: String?
    let collapsed: Bool

    /// Four small bars filled by rank: four for Highly relevant, none for Not at all relevant.
    var level: Int { tier + 2 }
}

/// The headers a stacked or grid layout draws (FeedDetailGridView.swift), worked out once per change of the list:
/// those above each story, by its hash, and those after the last story (a collapsed group below every loaded one).
struct RelevanceHeaderPlan: Equatable {
    var before: [String: [RelevanceGroupHeader]] = [:]
    var trailing: [RelevanceGroupHeader] = []
}

/// Where a story a press moved goes in the open list (relevance_order.js move_places).
enum RelevanceMovePlace: Equatable {
    /// Loaded, and its new place is above where paging has got to: the row goes there.
    case move
    /// Loaded, and its new place is below that: the row leaves, and the page that reaches its place brings it.
    case leave
    /// Not loaded: paging reaches it, or it was passed and stays out until the list opens again.
    case none
    /// Its new group is collapsed: only the counts change, and a loaded copy takes its new group out of view.
    case collapsed
}

/// The state of one list open in relevance order: its snapshot, where paging has got to, the server's counts, the
/// groups the person collapsed, and what each loaded story was when it loaded, so the counts follow what the reader
/// does from then on.
@objcMembers final class RelevanceListState: NSObject {
    /// The list's order key (StoriesCollection.m orderKey), which also keeps its collapsed groups.
    let key: String
    var snapshot: String?
    var cursor: String?
    var done = false
    var served = false
    var refused: String?
    var counts: [Int: Int] = [:]
    var hidden = 0
    var collapsed: Set<Int>
    var loaded: [String: (tier: Int, unread: Bool, hidden: Bool)] = [:]
    var emptyRun = 0
    /// How many of the list's stories the server is still ranking in the background (relevance_ranking), how many it
    /// left unranked (relevance_unranked), and whether it has said they are ranked now (relevance:ranked).
    var ranking = 0
    var unranked = 0
    var ranked = false

    init(key: String, collapsed: Set<Int> = []) {
        self.key = key
        self.collapsed = collapsed
    }
}

enum RelevanceRules {
    static let newest = "newest"
    static let oldest = "oldest"
    static let relevance = "relevance"
    /// The five groups, top to bottom (apps/relevance/order.py TIERS).
    static let tiers = [2, 1, 0, -1, -2]
    /// A story's rank is (tier + 2) * tierSpan + its date part, so a rank or a cursor names its group.
    static let tierSpan = 100_000_000_000_000.0
    /// How many pages in a row that add no story a list asks for at once before it waits for the reader to scroll.
    static let emptyPagesFollowed = 3

    // MARK: - The order

    /// Relevance comes with Premium Archive and up (apps/relevance/access.py has_relevance reads is_archive).
    static func hasPlan(isArchive: Bool) -> Bool { isArchive }

    /// Relevance is offered wherever Newest first and Oldest are for a person's own sites, never for other lists.
    static func offersRelevance(_ kind: RelevanceListKind) -> Bool {
        kind.ownSitesOrRiver && !kind.other
    }

    /// What choosing an order does. With the plan, or for Newest first and Oldest, the choice is saved as the list's
    /// order and the list loads again. Without the plan Relevance saves nothing and asks nothing: the screen says what
    /// it is and offers Premium Archive.
    static func choose(_ chosen: String, hasPlan: Bool) -> (save: String?, upsell: Bool) {
        if chosen == relevance && !hasPlan { return (nil, true) }
        return (chosen == oldest || chosen == relevance ? chosen : newest, false)
    }

    /// The order a list is asked for and shows. A saved Relevance is Newest first for an account without the plan
    /// and for a list that doesn't offer it, and the saved setting is left alone.
    static func activeOrder(saved: String?, hasPlan: Bool, offers: Bool) -> String {
        if saved == oldest { return oldest }
        if saved == relevance && hasPlan && offers { return relevance }
        return newest
    }

    /// Mark newer and Mark older act on dates in a list in relevance order, as in Newest first.
    static func dateOrder(_ order: String) -> String { order == oldest ? oldest : newest }

    // MARK: - Paging

    /// What a page of a list in relevance order adds to the list's usual parameters. The first page names no snapshot,
    /// so the server takes one; every later page names the snapshot and the last page's cursor. Paging walks the open
    /// groups only.
    static func pageParameters(_ state: RelevanceListState, page: Int) -> [String: String] {
        var parameters: [String: String] = [:]
        if let tiers = tiersParameter(state.collapsed) { parameters["relevance_tiers"] = tiers }
        guard page > 1, let snapshot = state.snapshot else { return parameters }
        parameters["relevance_snapshot"] = snapshot
        if let cursor = state.cursor { parameters["relevance_cursor"] = cursor }
        return parameters
    }

    /// The open groups as relevance_tiers names them: nil when all five are open, "none" when all are collapsed.
    static func tiersParameter(_ collapsed: Set<Int>) -> String? {
        let open = tiers.filter { !collapsed.contains($0) }
        if open.count == tiers.count { return nil }
        return open.isEmpty ? "none" : open.map(String.init).joined(separator: ",")
    }

    /// What a page's answer leaves the list with. Served in relevance order it carries the snapshot, the next page's
    /// cursor (null at the end) and the counts. A refused page (an expired snapshot or a bad cursor) ends the list.
    @discardableResult
    static func takeAnswer(_ state: RelevanceListState, _ answer: [String: Any]) -> Bool {
        if let reason = answer["relevance_reason"] as? String, TeamReadStatus.intValue(answer["code"]).map({ $0 < 0 }) == true {
            state.refused = reason
            state.done = true
            state.served = true
            return true
        }
        state.served = answer["order"] as? String == relevance
        guard state.served else { return false }
        if let snapshot = answer["relevance_snapshot"] as? String { state.snapshot = snapshot }
        if answer.keys.contains("relevance_cursor") {
            state.cursor = answer["relevance_cursor"] as? String
            state.done = state.cursor == nil
        }
        if let counts = answer["relevance_counts"] as? [String: Any] {
            state.counts = Dictionary(uniqueKeysWithValues: counts.compactMap { key, value in
                Int(key).flatMap { tier in TeamReadStatus.intValue(value).map { (tier, $0) } }
            })
        }
        if answer.keys.contains("relevance_hidden") { state.hidden = TeamReadStatus.intValue(answer["relevance_hidden"]) ?? 0 }
        if answer.keys.contains("relevance_ranking") { state.ranking = TeamReadStatus.intValue(answer["relevance_ranking"]) ?? 0 }
        if answer.keys.contains("relevance_unranked") { state.unranked = TeamReadStatus.intValue(answer["relevance_unranked"]) ?? 0 }
        return true
    }

    // MARK: - Ranking in the background

    /// A relevance:ranked:<snapshot> message (apps/relevance/tasks.py RankRelevanceList, also sent after a ranking run
    /// that ran out of time part way) is for the open list when it names the list's snapshot. Returns whether it was.
    static func heardRanked(_ state: RelevanceListState?, message: String) -> Bool {
        let prefix = "relevance:ranked:"
        guard let state, let snapshot = state.snapshot, message.hasPrefix(prefix) else { return false }
        let named = message.dropFirst(prefix.count)
        guard !named.isEmpty, named.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "_" }), String(named) == snapshot else {
            return false
        }
        state.ranked = true
        return true
    }

    /// What the list says once the server has ranked the stories it was still ranking, with Sort again.
    static func rankedText(_ count: Int) -> String {
        count > 0 ? NBLocalization.plural("%@ more stories are ranked.", groupedCount: count) : NBLocalization.text("More stories are ranked.")
    }

    /// What the list says while ranking is still under way in the background, or nil when it isn't.
    static func rankingText(_ state: RelevanceListState) -> String? {
        guard state.ranking > 0, !state.ranked else { return nil }
        return NBLocalization.plural("Ranking %@ more stories. They'll sort when you open this again.", groupedCount: state.ranking)
    }

    /// A page can bring no story with more to come (stories gone from their site): one that adds none asks for the next
    /// at once, up to emptyPagesFollowed in a row, then waits for the reader to scroll. nil when nothing is to be asked.
    static func follow(_ state: RelevanceListState, brought: Int) -> String? {
        if state.done || brought > 0 {
            state.emptyRun = 0
            return nil
        }
        state.emptyRun += 1
        return state.emptyRun <= emptyPagesFollowed ? "next" : "wait"
    }

    // MARK: - The groups

    static func tierOf(rank: Double) -> Int { Int((rank / tierSpan).rounded(.down)) - 2 }

    /// The group a cursor ("<rank>:<story hash>") sits in.
    static func tierOf(cursor: String?) -> Int? {
        guard let cursor, let rank = Double(cursor.split(separator: ":").first ?? "") else { return nil }
        return tierOf(rank: rank)
    }

    static func tier(of story: [AnyHashable: Any]) -> Int {
        let tier = TeamReadStatus.intValue(story["relevance_tier"]) ?? 0
        return tiers.contains(tier) ? tier : 0
    }

    static func label(_ tier: Int) -> String {
        switch tier {
        case 2: return NBLocalization.text("Highly relevant")
        case 1: return NBLocalization.text("Likely relevant")
        case -1: return NBLocalization.text("Less relevant")
        case -2: return NBLocalization.text("Not at all relevant")
        default: return NBLocalization.text("Neutral")
        }
    }

    static func hiddenText(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ hidden by training"), [NSNumber(value: count)])
    }

    /// The person's collapsed groups as they are kept, tiers comma separated, or "none" for all open.
    static func collapsed(from value: String?) -> Set<Int> {
        guard let value, value != "none" else { return [] }
        return Set(value.split(separator: ",").compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }.filter(tiers.contains))
    }

    static func collapsedValue(_ collapsed: Set<Int>) -> String {
        let chosen = tiers.filter(collapsed.contains)
        return chosen.isEmpty ? "none" : chosen.map(String.init).joined(separator: ",")
    }

    /// What each story was as it loaded, so a group's count follows what the reader does to it from then on.
    static func noteStories(_ state: RelevanceListState, _ stories: [[AnyHashable: Any]]) {
        for story in stories {
            guard let hash = story["story_hash"] as? String, state.loaded[hash] == nil,
                  TeamReadStatus.intValue(story["relevance_tier"]) != nil else { continue }
            let unread = TeamReadStatus.intValue(story["read_status"]) != 1
            state.loaded[hash] = (tier(of: story), unread, score(story) < 0)
        }
    }

    static func score(_ story: [AnyHashable: Any]) -> Int {
        guard let intelligence = story["intelligence"] as? [String: Any] else { return 0 }
        return Int(NewsBlurAppDelegate.computeStoryScore(intelligence))
    }

    /// Each group's unread count and how many of the bottom group's unread stories training hides: the server's
    /// counts at the snapshot, lowered by a loaded story read since it loaded and raised by one marked unread, never
    /// below zero nor below the unread stories loaded in it.
    static func counts(_ state: RelevanceListState, _ stories: [[AnyHashable: Any]]) -> (counts: [Int: Int], hidden: Int) {
        var result = Dictionary(uniqueKeysWithValues: tiers.map { ($0, state.counts[$0] ?? 0) })
        var loadedUnread = Dictionary(uniqueKeysWithValues: tiers.map { ($0, 0) })
        var hidden = state.hidden
        for story in stories {
            guard let hash = story["story_hash"] as? String, let at = state.loaded[hash] else { continue }
            let now = TeamReadStatus.intValue(story["read_status"]) == 1 ? 0 : 1
            let then = at.unread ? 1 : 0
            result[at.tier, default: 0] += now - then
            if at.hidden && at.tier == -2 { hidden += now - then }
            loadedUnread[at.tier, default: 0] += now
        }
        for tier in tiers { result[tier] = max(result[tier] ?? 0, loadedUnread[tier] ?? 0, 0) }
        return (result, max(hidden, 0))
    }

    /// Whether a story is out of view because its group is collapsed: out of the list, next and previous, and mark read
    /// on scroll.
    static func hides(_ state: RelevanceListState?, _ story: [AnyHashable: Any]) -> Bool {
        guard let state, state.served, !state.collapsed.isEmpty else { return false }
        return state.collapsed.contains(tier(of: story))
    }

    /// The rows of a list in relevance order: a header before the first story of each group shown, and a collapsed
    /// group's header where its stories would be once paging has passed it, when it has unread stories (paging skips
    /// it). visible are the shown stories' groups, top to bottom; counts the groups' counts.
    static func rows(_ state: RelevanceListState, visible: [Int], counts: [Int: Int]) -> [RelevanceRow] {
        var rows: [RelevanceRow] = []
        var drawn = Set<Int>()
        let edge = tierOf(cursor: state.done ? nil : state.cursor)
        func passed(_ tier: Int) -> Bool {
            guard let edge else { return true }
            return edge < tier
        }
        func collapsedHeaders(above tier: Int?) {
            for group in tiers where state.collapsed.contains(group) && !drawn.contains(group) && (counts[group] ?? 0) > 0 {
                if let tier, group <= tier { continue }
                guard passed(group) else { continue }
                rows.append(.header(tier: group))
                drawn.insert(group)
            }
        }
        for (index, tier) in visible.enumerated() {
            collapsedHeaders(above: tier)
            if !drawn.contains(tier) {
                rows.append(.header(tier: tier))
                drawn.insert(tier)
            }
            rows.append(.story(index))
        }
        collapsedHeaders(above: nil)
        return rows
    }

    static func header(_ state: RelevanceListState, tier: Int, counts: [Int: Int], hidden: Int) -> RelevanceGroupHeader {
        RelevanceGroupHeader(tier: tier, label: label(tier), count: counts[tier] ?? 0,
                             hiddenText: tier == -2 && hidden > 0 ? hiddenText(hidden) : nil,
                             collapsed: state.collapsed.contains(tier))
    }

    /// Every header of the list in one pass: the rows once and the counts once, however many stories are loaded.
    /// visible are the shown stories, top to bottom; all are the loaded ones the counts follow.
    static func headerPlan(_ state: RelevanceListState, visible: [[AnyHashable: Any]],
                           all: [[AnyHashable: Any]]) -> RelevanceHeaderPlan {
        let tallied = counts(state, all)
        var plan = RelevanceHeaderPlan()
        var pending: [RelevanceGroupHeader] = []
        for row in rows(state, visible: visible.map(tier(of:)), counts: tallied.counts) {
            switch row {
            case let .header(tier):
                pending.append(header(state, tier: tier, counts: tallied.counts, hidden: tallied.hidden))
            case let .story(position):
                if !pending.isEmpty, let hash = visible[position]["story_hash"] as? String { plan.before[hash] = pending }
                pending = []
            }
        }
        plan.trailing = pending
        return plan
    }

    /// What a group's Mark as read marks: the group's unread stories loaded in the open list.
    static func groupMarks(tier: Int, stories: [[AnyHashable: Any]]) -> [[AnyHashable: Any]] {
        stories.filter { Self.tier(of: $0) == tier && TeamReadStatus.intValue($0["read_status"]) != 1 }
    }

    // MARK: - After a press

    /// Where each story a press moved goes, from the press's answer (apps/relevance/moves.py moved, each {story_hash,
    /// tier, rank}), against the paging that reaches it: the list's cursor. The pressed story is never among them.
    static func movePlaces(_ state: RelevanceListState, moved: [[String: Any]], isLoaded: (String) -> Bool)
        -> [(hash: String, tier: Int, rank: Double, place: RelevanceMovePlace)] {
        let edge = state.done ? nil : state.cursor.flatMap { Double($0.split(separator: ":").first ?? "") }
        return moved.compactMap { entry in
            guard let hash = entry["story_hash"] as? String, let tier = TeamReadStatus.intValue(entry["tier"]),
                  let rank = (entry["rank"] as? NSNumber)?.doubleValue else { return nil }
            if state.collapsed.contains(tier) { return (hash, tier, rank, .collapsed) }
            let above = edge.map { rank >= $0 } ?? true
            if isLoaded(hash) { return (hash, tier, rank, above ? .move : .leave) }
            return (hash, tier, rank, .none)
        }
    }

    /// The stories of the list after a press's moves: a moved story takes its new group and rank and goes to its place
    /// among the loaded stories by rank; one whose place is below the paging leaves; a story without a rank keeps its
    /// place. Every story above the reader (afterHash) stays where it is, so the list never jumps under the reader.
    static func applyMoves(_ stories: [[AnyHashable: Any]],
                           places: [(hash: String, tier: Int, rank: Double, place: RelevanceMovePlace)],
                           afterHash: String?) -> [[AnyHashable: Any]] {
        guard !places.isEmpty else { return stories }
        let byHash = Dictionary(places.map { ($0.hash, $0) }, uniquingKeysWith: { first, _ in first })
        let readerIndex = afterHash.flatMap { hash in stories.firstIndex { $0["story_hash"] as? String == hash } } ?? -1
        let fixed = Array(stories.prefix(readerIndex + 1))
        var below: [[AnyHashable: Any]] = []
        for story in stories.dropFirst(readerIndex + 1) {
            guard let hash = story["story_hash"] as? String, let place = byHash[hash] else {
                below.append(story)
                continue
            }
            if place.place == .leave { continue }
            var moved = story
            moved["relevance_tier"] = place.tier
            moved["relevance_rank"] = place.rank
            below.append(moved)
        }
        // RelevanceOrder.swift: the stories below the reader in the server's order, higher rank first; a story without
        // a rank keeps its place after the ranked ones.
        let ranked = below.enumerated().sorted { first, second in
            let a = (first.element["relevance_rank"] as? NSNumber)?.doubleValue
            let b = (second.element["relevance_rank"] as? NSNumber)?.doubleValue
            switch (a, b) {
            case let (a?, b?): return a == b ? first.offset < second.offset : a > b
            case (_?, nil): return true
            case (nil, _?): return false
            default: return first.offset < second.offset
            }
        }.map(\.element)
        return fixed + ranked
    }

    /// A press's answer carries the snapshot's totals after it, which hold every moved story in its new group. A loaded
    /// story counts in its new group from then on; one that left the list counts from the totals until a page brings
    /// it. remaining are the stories still in the list after the moves.
    static func takeMoves(_ state: RelevanceListState, answer: [String: Any],
                          places: [(hash: String, tier: Int, rank: Double, place: RelevanceMovePlace)],
                          remaining: Set<String>) {
        if let counts = answer["relevance_counts"] as? [String: Any] {
            state.counts = Dictionary(uniqueKeysWithValues: counts.compactMap { key, value in
                Int(key).flatMap { tier in TeamReadStatus.intValue(value).map { (tier, $0) } }
            })
        }
        if answer.keys.contains("relevance_hidden") { state.hidden = TeamReadStatus.intValue(answer["relevance_hidden"]) ?? 0 }
        for place in places {
            if !remaining.contains(place.hash) {
                state.loaded[place.hash] = nil
            } else if let at = state.loaded[place.hash] {
                state.loaded[place.hash] = (place.tier, at.unread, at.hidden)
            }
        }
    }
}

/// RelevanceOrder.swift: the open list's relevance state, for the Objective-C story list. One list is open at a time;
/// a first page starts its state afresh, and an account that never chooses Relevance never makes one.
@objcMembers final class RelevanceList: NSObject {
    static let shared = RelevanceList()

    private(set) var state: RelevanceListState?

    static func collapsedKey(_ orderKey: String) -> String { "relevance_collapsed:" + orderKey }

    /// The list's kind, from the collection's flags.
    static func kind(_ collection: StoriesCollection) -> RelevanceListKind {
        let other = collection.isSavedView || collection.isReadView || collection.isSocialView ||
            collection.isSocialRiverView || collection.isDailyBriefing || collection.isTrending || collection.isWidgetView ||
            collection.inSearch || collection.isDashboardOrFromDashboardStory
        let river = collection.isRiverView && collection.activeFolder != nil
        let site = !collection.isRiverView && collection.activeFeed?["id"] != nil
        return RelevanceListKind(ownSitesOrRiver: river || site, other: other)
    }

    static var hasPlan: Bool {
        RelevanceRules.hasPlan(isArchive: NewsBlurAppDelegate.shared?.isPremiumArchive ?? false)
    }

    /// StoriesCollection.m activeOrder: the order a list is asked for, from its saved order. Any order but Relevance
    /// is returned as it was saved.
    @objc(activeOrderForSaved:collection:)
    static func activeOrder(saved: String, collection: StoriesCollection) -> String {
        guard saved == RelevanceRules.relevance else { return saved }
        return RelevanceRules.activeOrder(saved: saved, hasPlan: hasPlan,
                                          offers: RelevanceRules.offersRelevance(kind(collection)))
    }

    /// Whether this collection's list is the one drawn in groups now.
    @objc(groupsCollection:)
    func groups(_ collection: StoriesCollection) -> Bool {
        guard let state, state.served else { return false }
        return state.key == collection.orderKey
    }

    /// The headers of the card and grid layouts (StoryCache.swift keeps them, worked out once per reload), or nil for
    /// a list not in relevance order.
    func headerPlan(_ collection: StoriesCollection) -> RelevanceHeaderPlan? {
        guard groups(collection), let state else { return nil }
        let all = Self.stories(collection)
        let locations = (collection.activeFeedStoryLocations as? [NSNumber]) ?? []
        let visible = locations.compactMap { all.indices.contains($0.intValue) ? all[$0.intValue] : nil }
        return RelevanceRules.headerPlan(state, visible: visible, all: all)
    }

    static func offersRelevance(_ collection: StoriesCollection) -> Bool {
        RelevanceRules.offersRelevance(kind(collection))
    }

    /// The groups the person keeps collapsed in a list, by its order key.
    static func collapsed(_ key: String) -> Set<Int> {
        RelevanceRules.collapsed(from: UserDefaults.standard.string(forKey: collapsedKey(key)))
    }

    /// The parameters a page's request adds, as "&name=value" text; nothing unless the list is in relevance order.
    /// Building a request changes nothing: a first page names no snapshot, a later page the snapshot and cursor of the
    /// list's state, and only an answer starts or moves that state (takeAnswer).
    @objc(requestParametersForPage:collection:)
    func requestParameters(page: Int, collection: StoriesCollection) -> String {
        guard collection.activeOrder == RelevanceRules.relevance, let key = collection.orderKey else { return "" }
        return requestParameters(page: page, key: key)
    }

    func requestParameters(page: Int, key: String) -> String {
        let paging = page > 1 && state?.key == key ? state : nil
        let parameters = RelevanceRules.pageParameters(paging ?? RelevanceListState(key: key, collapsed: Self.collapsed(key)),
                                                       page: paging == nil ? 1 : page)
        let allowed = CharacterSet.urlQueryAllowed.subtracting(CharacterSet(charactersIn: "&=+:,"))
        return parameters.sorted { $0.key < $1.key }
            .map { "&\($0.key)=\($0.value.addingPercentEncoding(withAllowedCharacters: allowed) ?? $0.value)" }
            .joined()
    }

    /// A page's answer, before its stories are drawn. Returns whether the list is in relevance order. A first page
    /// served in relevance order starts the list afresh, with the person's collapsed groups; a later page moves on the
    /// list it belongs to, by its snapshot. An answer for another list leaves the open one as it is. page is the page
    /// the request was sent for, captured with it, never the list's page when the answer arrives.
    @objc(takeAnswer:page:collection:)
    func takeAnswer(_ answer: [AnyHashable: Any]?, page: Int, collection: StoriesCollection) -> Bool {
        guard let key = collection.orderKey, let answer = answer as? [String: Any] else { return false }
        return takeAnswer(answer, key: key, page: page)
    }

    func takeAnswer(_ answer: [String: Any], key: String, page: Int) -> Bool {
        let stories = (answer["stories"] as? [[AnyHashable: Any]]) ?? []
        if page <= 1 {
            let fresh = RelevanceListState(key: key, collapsed: Self.collapsed(key))
            guard RelevanceRules.takeAnswer(fresh, answer) else {
                if state?.key == key { state = nil }
                return false
            }
            state = fresh
            RelevanceRules.noteStories(fresh, stories)
            if let text = RelevanceRules.rankingText(fresh) { notify?(text, nil) }
            return true
        }
        guard let state, state.key == key else { return false }
        if let snapshot = answer["relevance_snapshot"] as? String, snapshot != state.snapshot { return false }
        guard RelevanceRules.takeAnswer(state, answer) else {
            self.state = nil
            return false
        }
        RelevanceRules.noteStories(state, stories)
        return true
    }

    /// What the open list says about ranking in the background (RelevanceToast), and what Sort again does: the list
    /// opens afresh, which takes a new snapshot. The open list never reorders on its own.
    var notify: ((String, (title: String, action: () -> Void)?) -> Void)? = { text, action in
        MainActor.assumeIsolated { RelevanceToast.show(text: text, action: action) }
    }
    var sortAgain: () -> Void = {
        MainActor.assumeIsolated { NewsBlurAppDelegate.shared?.feedDetailViewController?.reloadStories() }
    }

    /// A relevance:ranked message heard live (RealtimeUpdates.swift): for the open list only, it offers Sort again.
    func heardRanked(_ message: String) {
        guard let state, state.served, RelevanceRules.heardRanked(state, message: message) else { return }
        notify?(RelevanceRules.rankedText(state.ranking), (NBLocalization.text("Sort again"), { [weak self] in self?.sortAgain() }))
    }

    /// Whether the list has no more pages: the server's cursor ended it, or a page was refused.
    var listEnded: Bool { state?.served == true && state?.done == true }

    /// Whether a page that added no stories asks for the next at once.
    @objc(followsEmptyPageBringing:)
    func followsEmptyPage(brought: Int) -> Bool {
        guard let state, state.served else { return false }
        return RelevanceRules.follow(state, brought: brought) == "next"
    }

    @objc(hidesStory:)
    func hides(_ story: [AnyHashable: Any]) -> Bool {
        RelevanceRules.hides(state, story)
    }

    /// Whether the open list is drawn in groups.
    var isGrouped: Bool { state?.served == true }

    /// The rows for the shown stories: a list not in relevance order is its stories alone.
    func rows(visibleStories: [[AnyHashable: Any]], all: [[AnyHashable: Any]]) -> [RelevanceRow] {
        guard let state, state.served else { return visibleStories.indices.map { .story($0) } }
        let tallied = RelevanceRules.counts(state, all)
        return RelevanceRules.rows(state, visible: visibleStories.map(RelevanceRules.tier(of:)), counts: tallied.counts)
    }

    /// For FeedDetailObjCViewController.m: the open list's rows in order, each {"tier": n} for a group's header or
    /// {"location": n} for the story at that position of the shown stories.
    @objc(rowPlanForCollection:)
    func rowPlan(collection: StoriesCollection) -> [NSDictionary] {
        let all = Self.stories(collection)
        let locations = (collection.activeFeedStoryLocations as? [NSNumber]) ?? []
        let visible = locations.compactMap { all.indices.contains($0.intValue) ? all[$0.intValue] : nil }
        return rows(visibleStories: visible, all: all).map { row -> NSDictionary in
            switch row {
            case let .header(tier): return ["tier": tier]
            case let .story(position): return ["location": position]
            }
        }
    }

    static func stories(_ collection: StoriesCollection) -> [[AnyHashable: Any]] {
        (collection.activeFeedStories as? [[AnyHashable: Any]]) ?? []
    }

    func header(tier: Int, all: [[AnyHashable: Any]]) -> RelevanceGroupHeader? {
        guard let state else { return nil }
        let tallied = RelevanceRules.counts(state, all)
        return RelevanceRules.header(state, tier: tier, counts: tallied.counts, hidden: tallied.hidden)
    }

    /// Collapsing or opening a group: remembered for the list, and the list loads again in its new groups.
    func toggle(tier: Int) {
        guard let state else { return }
        if state.collapsed.contains(tier) { state.collapsed.remove(tier) } else { state.collapsed.insert(tier) }
        UserDefaults.standard.set(RelevanceRules.collapsedValue(state.collapsed), forKey: Self.collapsedKey(state.key))
    }

    /// The open list's snapshot, which a press made in it names (RelevancePress.swift).
    func snapshot(_ collection: StoriesCollection) -> String? {
        groups(collection) ? state?.snapshot : nil
    }

    /// The press's moves in the open list (RelevancePress.swift), only in the list and snapshot the press was made in.
    func takeMoves(_ answer: [String: Any], collection: StoriesCollection, snapshot: String?, afterHash: String?) {
        guard let state, state.served, state.key == collection.orderKey, let snapshot, state.snapshot == snapshot,
              let moved = answer["moved"] as? [[String: Any]] else { return }
        let stories = (collection.activeFeedStories as? [[AnyHashable: Any]]) ?? []
        let hashes = Set(stories.compactMap { $0["story_hash"] as? String })
        let places = RelevanceRules.movePlaces(state, moved: moved, isLoaded: { hashes.contains($0) })
        let after = RelevanceRules.applyMoves(stories, places: places, afterHash: afterHash)
        RelevanceRules.takeMoves(state, answer: answer, places: places,
                                 remaining: Set(after.compactMap { $0["story_hash"] as? String }))
        collection.replaceStoriesKeepingReadState(after)
    }
}
