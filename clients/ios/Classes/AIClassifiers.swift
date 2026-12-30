//
//  AIClassifiers.swift
//  NewsBlur
//
//  Created by Samuel Clay on 2026-10-27.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

// MARK: - Story header pills

/// AIClassifiers.swift builds the story header pills that show which natural language prompts matched a story,
/// mirroring the web template in media/js/newsblur/views/story_detail_view.js. StoryDetailObjCViewController.m
/// places them after the URL match, and storyDetailView.js routes a tap to the story trainer.
@objcMembers final class StoryAIClassifierPills: NSObject {
    static func headerHTML(for promptClassifiers: Any?) -> String {
        guard let entries = promptClassifiers as? [Any] else { return "" }
        let pills = entries.compactMap(pillHTML(for:))
        guard !pills.isEmpty else { return "" }
        return "<div class=\"NB-story-ai-classifiers\">\(pills.joined())</div>"
    }

    private static func pillHTML(for entry: Any) -> String? {
        guard let classifier = entry as? [String: Any],
              let prompt = classifier["prompt"] as? String,
              !prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
        // AIClassifiers.swift only shows prompts whose result moved the story; the server sends 1 or -1.
        let score = AIClassifierValue.int(classifier["score"])
        guard score != 0 else { return nil }
        let includesImages = AIClassifierValue.bool(classifier["include_images"])
        let label = includesImages ? NBLocalization.text("Image Classifier") : NBLocalization.text("Content Classifier")
        return "<a href=\"http://ios.newsblur.com/train\" class=\"NB-story-ai-classifier NB-score-\(score)\" "
            + "data-prompt-type=\"\(includesImages ? "image" : "content")\">"
            + "<span class=\"NB-story-ai-classifier-label\">\(escapeHTML(label))</span>: "
            + "<span class=\"NB-story-ai-classifier-prompt\" dir=\"auto\">\(escapeHTML(prompt))</span></a>"
    }

    /// AIClassifiers.swift escapes prompt text for HTML. A backslash becomes an entity too, because
    /// StoryDetailObjCViewController.m's refreshHeader embeds the header inside a JavaScript string.
    static func escapeHTML(_ text: String) -> String {
        var escaped = ""
        escaped.reserveCapacity(text.count)
        for character in text {
            switch character {
            case "&": escaped += "&amp;"
            case "<": escaped += "&lt;"
            case ">": escaped += "&gt;"
            case "\"": escaped += "&quot;"
            case "'": escaped += "&#39;"
            case "\\": escaped += "&#92;"
            case "\n", "\r": escaped += " "
            default: escaped.append(character)
            }
        }
        return escaped
    }
}

// MARK: - JSON values

/// AIClassifiers.swift reads loosely typed JSON from the NewsBlur API, where booleans and numbers can
/// arrive as NSNumber, Bool, Int or numeric strings.
enum AIClassifierValue {
    static func bool(_ value: Any?) -> Bool {
        switch value {
        case let number as NSNumber: return number.boolValue
        case let string as String: return ["1", "true", "yes"].contains(string.lowercased())
        default: return false
        }
    }

    static func int(_ value: Any?) -> Int {
        switch value {
        case let number as NSNumber: return number.intValue
        case let string as String: return Int(string) ?? 0
        default: return 0
        }
    }

    static func double(_ value: Any?) -> Double? {
        switch value {
        case let number as NSNumber: return number.doubleValue
        case let string as String: return Double(string)
        default: return nil
        }
    }
}

// MARK: - Prompt classifiers

/// The two kinds of natural language classifiers in the trainer, matching the web's content and image
/// filter sections in media/js/newsblur/reader/reader_classifier.js.
enum PromptClassifierKind: String, CaseIterable {
    case content
    case image

    var includesImages: Bool { self == .image }

    /// The key in a feed's classifiers dictionary from /reader/feed or /classifier/<feed_id>.
    var classifiersKey: String { self == .image ? "image_prompts" : "prompts" }

    /// The classifier type that /classifier/save prefixes with like_, dislike_ and remove_.
    var saveType: String { self == .image ? "image_prompt" : "prompt" }
}

/// AIClassifiers.swift turns a prompt classifier change into the /classifier/save parameters that
/// apps/analyzer/views.py save_classifier reads (like_prompt, remove_dislike_image_prompt and so on).
@objcMembers final class PromptClassifierSave: NSObject {
    /// The trainer cycles a saved prompt like the other classifier rows: like, then dislike, then removed.
    static func nextScore(afterTapping score: Int) -> Int {
        score > 0 ? -1 : score < 0 ? 0 : 1
    }

    /// The thumbs down button turns a dislike off, or anything else into a dislike.
    static func nextScore(afterTappingDislike score: Int) -> Int {
        score < 0 ? 0 : -1
    }

    static func parameters(prompt: String, feedId: String, score: Int, previousScore: Int,
                           includeImages: Bool, scope: String?, folderName: String?) -> [String: Any]? {
        let type = includeImages ? "image_prompt" : "prompt"
        let key: String
        if score > 0 {
            key = "like_\(type)"
        } else if score < 0 {
            key = "dislike_\(type)"
        } else if previousScore > 0 {
            key = "remove_like_\(type)"
        } else if previousScore < 0 {
            key = "remove_dislike_\(type)"
        } else {
            return nil
        }

        var parameters: [String: Any] = [key: prompt, "feed_id": feedId]
        if let scope, scope != ClassifierScope.feed.rawValue {
            parameters["scope"] = scope
            if scope == ClassifierScope.folder.rawValue, let folderName, !folderName.isEmpty {
                parameters["folder_name"] = folderName
            }
        }
        return parameters
    }
}

/// A saved natural language prompt as the trainer shows it.
struct PromptClassifier: Identifiable, Equatable {
    let prompt: String
    let kind: PromptClassifierKind
    let score: Int
    let scope: ClassifierScope
    let folderName: String

    var id: String { "\(kind.rawValue):\(prompt)" }

    /// Reads the saved prompts and their scopes from a feed's classifiers dictionary.
    static func saved(in classifiers: AnyDictionary?, kind: PromptClassifierKind) -> [PromptClassifier] {
        guard let prompts = classifiers?[kind.classifiersKey] as? AnyDictionary else { return [] }
        return prompts.compactMap { key, value -> PromptClassifier? in
            guard let prompt = key as? String else { return nil }
            let info = ClassifierScopeResolver.resolveInfo(from: classifiers, classifierKey: kind.classifiersKey, name: prompt)
            return PromptClassifier(prompt: prompt, kind: kind, score: AIClassifierValue.int(value),
                                    scope: info.scope, folderName: info.folderName)
        }
        .sorted { $0.prompt.localizedCaseInsensitiveCompare($1.prompt) == .orderedAscending }
    }
}

// MARK: - Prompt tests

/// The outcome of /classifier/test_prompt in apps/analyzer/views.py.
struct PromptTestResult: Equatable {
    enum Outcome: Equatable {
        /// `matches` is true when the story (text mode) or any image (image mode) matched.
        case classified(matches: Bool, imageMatches: [Bool])
        case failed(message: String?)
    }

    let outcome: Outcome

    init(outcome: Outcome) {
        self.outcome = outcome
    }

    init(json: [String: Any]) {
        if AIClassifierValue.int(json["code"]) == 0, json["classification"] != nil {
            let imageMatches = (json["image_results"] as? [Any] ?? []).map { AIClassifierValue.int($0) == 1 }
            outcome = .classified(matches: AIClassifierValue.int(json["classification"]) != 0, imageMatches: imageMatches)
        } else {
            outcome = .failed(message: json["message"] as? String)
        }
    }
}

// MARK: - Usage credits

/// A month of usage credits, from apps/analyzer/ai_credits.py. A credit is worth credit_usd (a cent), and amounts can be
/// fractional, since a text classifier spends a fiftieth of a credit a story. /reader/feeds sends the month as
/// user_profile.usage_credits, and /analyzer/ai_classifier_usage, /profile/usage_billing_history,
/// /profile/save_usage_billing_limit and /profile/cancel_usage_billing answer with a fresh one. A server from before
/// usage_credits (a self-hosted NewsBlur on older code) sends only ai_credits, counted in thousandths of a cent, which
/// init?(legacyAICredits:) converts to the same credits.
struct AICredits: Equatable {
    /// Why classifiers aren't scoring stories: a plan without credits, a month's credits used, or the monthly limit hit.
    enum PauseReason: String {
        case plan
        case credits
        case limit
    }

    /// Where the month is headed at the last week's pace.
    struct Forecast: Equatable {
        var credits: Double
        var runsOutOn: Date?
    }

    /// What the trainer and AICreditsView.swift tell the reader, checked in this order: a server that counts no
    /// credits, a plan without them, a limit reached, credits used, usage billing, then running low or running.
    enum Status: Equatable {
        case unlimited
        case free
        case pausedAtLimit
        case pausedForCredits
        case usageBilling
        case warning
        case running
    }

    /// What credits cost and what they buy (apps/analyzer/ai_credits.py prices). Every price the payload leaves out
    /// is nil, and AICreditsView.swift's rate card leaves its row out too.
    struct Prices: Equatable {
        var creditUSD: Double
        var textStoriesPerCredit: Double?
        var imageStoriesPerCredit: Double?
        var xPostCredits: Double?
        var xMediaPostCredits: Double?
        var xQuotedPostCredits: Double?
        /// Sort by relevance's AI matching spends a flat credit for this many stories (relevance_stories_per_credit).
        var relevanceStoriesPerCredit: Double?
        /// The share of the plan's credits, as a whole percent, at which Sort by relevance pauses for the month
        /// (relevance_included_percent).
        var relevanceIncludedPercent: Double?

        init(creditUSD: Double, textStoriesPerCredit: Double? = nil, imageStoriesPerCredit: Double? = nil,
             xPostCredits: Double? = nil, xMediaPostCredits: Double? = nil, xQuotedPostCredits: Double? = nil,
             relevanceStoriesPerCredit: Double? = nil, relevanceIncludedPercent: Double? = nil) {
            self.creditUSD = creditUSD
            self.textStoriesPerCredit = textStoriesPerCredit
            self.imageStoriesPerCredit = imageStoriesPerCredit
            self.xPostCredits = xPostCredits
            self.xMediaPostCredits = xMediaPostCredits
            self.xQuotedPostCredits = xQuotedPostCredits
            self.relevanceStoriesPerCredit = relevanceStoriesPerCredit
            self.relevanceIncludedPercent = relevanceIncludedPercent
        }

        /// usage_credits.prices, or the prices /reader/add_url sends alone as usage_credits_prices.
        init?(json: Any?) {
            guard let json = json as? [AnyHashable: Any],
                  let creditUSD = AIClassifierValue.double(json["credit_usd"]), creditUSD > 0 else { return nil }
            self.init(creditUSD: creditUSD,
                      textStoriesPerCredit: AICredits.positive(json["text_classifier_stories_per_credit"]),
                      imageStoriesPerCredit: AICredits.positive(json["image_classifier_stories_per_credit"]),
                      xPostCredits: AICredits.positive(json["x_post_credits"]),
                      xMediaPostCredits: AICredits.positive(json["x_media_post_credits"]),
                      xQuotedPostCredits: AICredits.positive(json["x_quoted_post_credits"]),
                      relevanceStoriesPerCredit: AICredits.positive(json["relevance_stories_per_credit"]),
                      relevanceIncludedPercent: AIClassifierValue.double(json["relevance_included_percent"]).flatMap {
                          $0.isFinite ? $0 : nil
                      })
        }
    }

    /// Each plan's monthly credits (apps/analyzer/ai_credits.py plan_credits), for the plan lists.
    struct PlanCredits: Equatable {
        var premium: Double
        var archive: Double
        var pro: Double

        init(premium: Double, archive: Double, pro: Double) {
            self.premium = premium
            self.archive = archive
            self.pro = pro
        }

        init?(json: Any?) {
            guard let json = json as? [AnyHashable: Any],
                  let premium = AIClassifierValue.double(json["premium"]),
                  let archive = AIClassifierValue.double(json["archive"]),
                  let pro = AIClassifierValue.double(json["pro"]) else { return nil }
            self.init(premium: premium, archive: archive, pro: pro)
        }
    }

    /// One X feed's usage this month, from the endpoints that send x_feeds.feeds (include_x_feeds=True).
    struct XFeedUsage: Equatable {
        var feedId: Int
        var feedTitle: String
        var feedAddress: String
        var posts: Int
        var credits: Double

        init(feedId: Int, feedTitle: String, feedAddress: String = "", posts: Int, credits: Double) {
            self.feedId = feedId
            self.feedTitle = feedTitle
            self.feedAddress = feedAddress
            self.posts = posts
            self.credits = credits
        }

        init?(json: [AnyHashable: Any], scale: Double) {
            let id = AIClassifierValue.int(json["feed_id"])
            guard id > 0 else { return nil }
            feedId = id
            feedTitle = (json["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "X feed #\(id)"
            feedAddress = json["feed_address"] as? String ?? ""
            posts = AIClassifierValue.int(json["posts"])
            credits = AICredits.amount(json["credits"], scale: scale) ?? 0
        }
    }

    /// One teammate's share of what the team spent this month on X feeds only teammates follow, as the team's owner is
    /// sent it in usage_credits.x_feeds.teammates (apps/team/x_feeds.py x_teammates), never with a feed. A deleted
    /// account's username is null.
    struct XTeammateShare: Equatable {
        var username: String?
        var posts: Int
        var credits: Double

        init(username: String?, posts: Int, credits: Double) {
            self.username = username
            self.posts = posts
            self.credits = credits
        }

        init?(json: Any) {
            guard let json = json as? [AnyHashable: Any] else { return nil }
            username = (json["username"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            posts = AIClassifierValue.int(json["posts"])
            credits = AICredits.amount(json["credits"], scale: 1) ?? 0
        }
    }

    /// X feeds this month: whether the server has them, whether the reader can follow them, and what they spent.
    struct XFeedsUsage: Equatable {
        var enabled: Bool = false
        var canUse: Bool = false
        var pauseReason: String? = nil
        var used: Double = 0
        var posts: Int = 0
        var mediaPosts: Int = 0
        var quotedPosts: Int = 0
        var feeds: [XFeedUsage] = []
        /// The team's owner's teammates' shares, most first in the server's order, or empty: the key is sent only to
        /// the owner of an active team once a share exists, and only usage_credits' is read (AICredits.init(usageCredits:)).
        var teammates: [XTeammateShare] = []

        init() {}

        init(json: [AnyHashable: Any]?, scale: Double, fallbackUsed: Double) {
            guard let json else {
                used = fallbackUsed
                return
            }
            enabled = AIClassifierValue.bool(json["enabled"])
            canUse = AIClassifierValue.bool(json["can_use"])
            pauseReason = json["pause_reason"] as? String
            used = AICredits.amount(json["used"], scale: scale) ?? fallbackUsed
            posts = AIClassifierValue.int(json["posts"])
            mediaPosts = AIClassifierValue.int(json["media_posts"])
            quotedPosts = AIClassifierValue.int(json["quoted_posts"])
            feeds = (json["feeds"] as? [[AnyHashable: Any]] ?? []).compactMap { XFeedUsage(json: $0, scale: scale) }
        }
    }

    /// What a credit is worth in dollars. A legacy payload's amounts are converted to cents, so it reads 0.01.
    var creditUSD: Double
    var included: Double
    var used: Double
    /// Natural language classifiers and Sort by relevance's AI matching together (ai_used).
    var aiUsed: Double
    var xUsed: Double
    /// What natural language classifiers alone took from the month (classifier_used), or nil from a server that sends
    /// only aiUsed. classifierUsed, relevanceUsed and xUsed add up to used.
    var classifierUsed: Double?
    /// What Sort by relevance's AI matching took from the month (relevance_used), 0 included, or nil for an account
    /// without Sort by relevance whose matching took nothing this month, and from a server that doesn't send it. On a
    /// team it is the team's.
    var relevanceUsed: Double?
    /// Credits past the plan's that usage billing charges this month, capped at the monthly limit.
    var billedCredits: Double
    /// The month these credits count, as the server's "YYYY-MM".
    var month: String?
    var resetsOn: Date?
    var isUnlimited: Bool
    var isBillingAvailable: Bool
    var isUsageBilling: Bool
    var monthlyLimit: Double?
    var unbilledUSD: Double
    var minimumChargeUSD: Double?
    var immediateChargeUSD: Double?
    var hasCompletedCharge: Bool
    var pauseReason: PauseReason?
    /// Near the end of the plan's credits, or with usage billing near the end of the monthly limit.
    var isWarning: Bool
    var forecast: Forecast?
    /// Premium Archive's monthly credits, offered as an upgrade to a reader whose plan is Premium alone
    /// (apps/analyzer/ai_credits.py upgrade_credits), or nil for every other plan.
    var upgradeCredits: Double?
    var prices: Prices?
    var planCredits: PlanCredits?
    /// On a team the credits belong to the owner's credits profile (apps/profile/models.py Profile.credits_profile),
    /// so team wording ("your team's plan", "billed to your team's owner", "Your team pays once") follows this flag.
    var isManagedByTeamOwner: Bool
    /// Whether this user can manage usage billing controls (set up, change limit, turn off, view history). Defaults
    /// to `!isManagedByTeamOwner` when absent from older servers; flat teams send `can_manage_usage_billing = true`
    /// while keeping `is_managed_by_team_owner = true` for wording.
    var canManageUsageBilling: Bool
    var xFeeds: XFeedsUsage

    /// The keys a response or the profile carries the month in: usage_credits, and ai_credits for older app builds.
    static let payloadKeys = ["usage_credits", "ai_credits"]

    /// A response's or the profile's month: usage_credits, or ai_credits from a server that predates it.
    init?(payload: [AnyHashable: Any]?) {
        if let credits = AICredits(usageCredits: payload?["usage_credits"]) {
            self = credits
        } else if let credits = AICredits(legacyAICredits: payload?["ai_credits"]) {
            self = credits
        } else {
            return nil
        }
    }

    init?(profile: [AnyHashable: Any]?) {
        self.init(payload: profile)
    }

    /// usage_credits, whose amounts are credits already.
    init?(usageCredits value: Any?) {
        guard let json = Self.monthJSON(value) else { return nil }
        let isUnlimited = AIClassifierValue.bool(json["is_unlimited"])
        let prices = Prices(json: json["prices"])
        // AIClassifiers.swift only needs a credit's worth to show dollars, which a server that counts no credits never does.
        guard let creditUSD = Self.positive(json["credit_usd"]) ?? prices?.creditUSD ?? (isUnlimited ? 0 : nil) else {
            return nil
        }
        self.init(json: json, scale: 1, creditUSD: creditUSD)
        self.prices = prices
        planCredits = PlanCredits(json: json["plan_credits"])
        // AIClassifiers.swift: only usage_credits says what classifiers and AI matching each took; ai_credits never
        // does, so an older server's month leaves both nil.
        classifierUsed = Self.amount(json["classifier_used"], scale: 1)
        relevanceUsed = Self.amount(json["relevance_used"], scale: 1)
        // AIClassifiers.swift: the teammates' shares are read from usage_credits alone, so an older server's
        // ai_credits changes nothing (apps/profile/models.py credits_payloads sends both payloads the list).
        let xFeedsJSON = json["x_feeds"] as? [AnyHashable: Any]
        xFeeds.teammates = (xFeedsJSON?["teammates"] as? [Any] ?? []).compactMap(XTeammateShare.init(json:))
    }

    /// ai_credits from a server that predates usage_credits, counted in its own credit_usd (a thousandth of a cent).
    /// Every amount becomes cents, the credits usage_credits counts, so both describe the same dollars. Only the X
    /// post price has a counterpart there; the plan amounts and the rest of the rate card stay unknown, so nothing
    /// shows them.
    init?(legacyAICredits value: Any?) {
        guard let json = Self.monthJSON(value) else { return nil }
        guard let legacyCreditUSD = Self.positive(json["credit_usd"]) else {
            // Without a credit's worth no amount converts; a server that counts no credits shows none anyway.
            guard AIClassifierValue.bool(json["is_unlimited"]) else { return nil }
            self.init(json: json, scale: 0, creditUSD: 0)
            return
        }
        let scale = legacyCreditUSD / Self.centUSD
        self.init(json: json, scale: scale, creditUSD: Self.centUSD)
        let xFeeds = json["x_feeds"] as? [AnyHashable: Any]
        if let postCredits = Self.amount(xFeeds?["post_credits"], scale: scale), postCredits > 0 {
            prices = Prices(creditUSD: Self.centUSD, xPostCredits: postCredits)
        }
    }

    private init(json: [AnyHashable: Any], scale: Double, creditUSD: Double) {
        self.creditUSD = creditUSD
        included = Self.amount(json["included"], scale: scale) ?? 0
        used = Self.amount(json["used"], scale: scale) ?? 0
        xUsed = Self.amount(json["x_used"], scale: scale) ?? 0
        aiUsed = Self.amount(json["ai_used"], scale: scale) ?? max(0, used - xUsed)
        classifierUsed = nil
        relevanceUsed = nil
        billedCredits = Self.amount(json["overage_credits"], scale: scale) ?? 0
        month = json["month"] as? String
        resetsOn = AICreditsFormat.parseDay(json["resets_on"])
        isUnlimited = AIClassifierValue.bool(json["is_unlimited"])
        isBillingAvailable = AIClassifierValue.bool(json["is_billing_available"])
        isUsageBilling = AIClassifierValue.bool(json["is_usage_billing"])
        monthlyLimit = Self.positive(json["monthly_limit"])
        unbilledUSD = AIClassifierValue.double(json["unbilled_usd"]) ?? 0
        minimumChargeUSD = Self.positive(json["minimum_charge_usd"])
        hasCompletedCharge = AIClassifierValue.bool(json["has_completed_charge"])
        let nextImmediate = hasCompletedCharge ? json["subsequent_immediate_charge_usd"] : json["first_immediate_charge_usd"]
        immediateChargeUSD = Self.positive(json["immediate_charge_usd"]) ?? Self.positive(nextImmediate)
        pauseReason = (json["pause_reason"] as? String).flatMap(PauseReason.init(rawValue:))
        isWarning = AIClassifierValue.bool(json["is_warning"])
        forecast = (json["forecast"] as? [AnyHashable: Any]).map {
            Forecast(credits: Self.amount($0["credits"], scale: scale) ?? 0, runsOutOn: AICreditsFormat.parseDay($0["runs_out_on"]))
        }
        upgradeCredits = Self.amount(json["upgrade_credits"], scale: scale).flatMap { $0 > 0 ? $0 : nil }
        isManagedByTeamOwner = AIClassifierValue.bool(json["is_managed_by_team_owner"])
        if let canManage = json["can_manage_usage_billing"], !(canManage is NSNull) {
            canManageUsageBilling = AIClassifierValue.bool(canManage)
        } else {
            canManageUsageBilling = !isManagedByTeamOwner
        }
        xFeeds = XFeedsUsage(json: json["x_feeds"] as? [AnyHashable: Any], scale: scale, fallbackUsed: xUsed)
        prices = nil
        planCredits = nil
    }

    /// A cent, the credit usage_credits counts and a legacy payload converts to.
    static let centUSD = 0.01

    private static func monthJSON(_ value: Any?) -> [AnyHashable: Any]? {
        guard let json = value as? [AnyHashable: Any], json["included"] != nil || json["is_unlimited"] != nil else { return nil }
        return json
    }

    /// A credit amount in the payload's own credits times scale, to two decimals like usage_credits.
    fileprivate static func amount(_ value: Any?, scale: Double) -> Double? {
        AIClassifierValue.double(value).map { ($0 * scale * 100).rounded() / 100 }
    }

    fileprivate static func positive(_ value: Any?) -> Double? {
        AIClassifierValue.double(value).flatMap { $0 > 0 ? $0 : nil }
    }

    /// Just the credit keys of a response, for AICreditsStore to keep in the profile, or nil when it has no month.
    static func payload(in response: [AnyHashable: Any]?) -> [String: Any]? {
        guard let response, AICredits(payload: response) != nil else { return nil }
        var payload: [String: Any] = [:]
        for key in payloadKeys {
            if let value = response[key] { payload[key] = value }
        }
        return payload
    }

    /// The signed in account's credits, as /reader/feeds or the last usage fetch left them (AICreditsStore).
    @MainActor static var current: AICredits? {
        AICredits(profile: NewsBlurAppDelegate.shared?.dictUserProfile as? [AnyHashable: Any])
    }

    /// The signed in account's plan from /reader/feeds, which names the plan when the payload's plan_credits can't.
    /// NewsBlurTests replace it.
    @MainActor static var accountPlan: () -> (isPro: Bool, isArchive: Bool) = {
        let profile = NewsBlurAppDelegate.shared?.dictUserProfile as? [AnyHashable: Any]
        return (AIClassifierValue.bool(profile?["is_pro"]), AIClassifierValue.bool(profile?["is_archive"]))
    }

    /// Whether the signed in account owns an active team. The credits payload names a teammate
    /// (is_managed_by_team_owner) but never the owner, so the profile's team role says it (TeamPlanViewer.isOwner), as
    /// the web reads NEWSBLUR.Globals.team_role. NewsBlurTests replace it.
    @MainActor static var isSignedInTeamOwner: () -> Bool = { TeamPlanViewer.current.isOwner }

    /// Whether these are a team's credits, for a teammate (isManagedByTeamOwner) or the team's owner, the one rule that
    /// picks the team's words on the credits screen and in the trainer, as reader_ai_credits.js is_team_x_billing does:
    /// "your team's plan", the X note's "Your team pays once", and Sort by relevance's help line. An account on no team
    /// is neither.
    func isTeamCredits(isTeamOwner: Bool) -> Bool {
        isManagedByTeamOwner || isTeamOwner
    }

    var status: Status {
        if isUnlimited { return .unlimited }
        switch pauseReason {
        case .plan: return .free
        case .limit: return .pausedAtLimit
        case .credits: return .pausedForCredits
        case nil: break
        }
        if isUsageBilling { return .usageBilling }
        return isWarning ? .warning : .running
    }

    var isPaused: Bool { pauseReason != nil }

    // MARK: Amounts

    /// Credits as dollars: credits times credit_usd.
    func usd(_ credits: Double) -> Double { credits * creditUSD }

    var billedUSD: Double { usd(billedCredits) }

    /// The month's credits at the last week's pace, never less than what's used.
    var forecastCredits: Double {
        guard let forecast else { return used }
        return max(forecast.credits, used)
    }

    /// The monthly limit in credits, or nil without usage billing or a limit.
    var limitCredits: Double? {
        guard isUsageBilling, let monthlyLimit, creditUSD > 0 else { return nil }
        return monthlyLimit / creditUSD
    }

    /// "1", the cents in one credit, for "1¢ each".
    var creditCentsText: String { AICreditsFormat.cents(creditUSD) }

    // MARK: Wording

    /// The plan whose credits the month includes, by name, for "100 came with Premium Archive". The payload's
    /// plan_credits decide it, so it always agrees with included, as media/js/newsblur/reader/reader_ai_credits.js
    /// plan_name does. On a team the credits are the team's, sized for its people, for its owner and a teammate alike.
    @MainActor var planName: String {
        if isTeamCredits(isTeamOwner: Self.isSignedInTeamOwner()) { return NBLocalization.text("your team's plan") }
        if let planCredits {
            if included == planCredits.pro { return NBLocalization.text("Premium Pro") }
            if included == planCredits.archive { return NBLocalization.text("Premium Archive") }
        }
        let account = Self.accountPlan()
        if account.isPro { return NBLocalization.text("Premium Pro") }
        if account.isArchive { return NBLocalization.text("Premium Archive") }
        return NBLocalization.text("Premium")
    }

    /// The month's credits as one figure, the number set apart: "66 credits this month", or without usage billing
    /// "85 of your plan's 100 credits used". A batch of stories that crosses the plan's line is charged whole, so a
    /// paused month can end a little past it, and then the figure is the month's credits, not "11 of 10".
    var figure: AICreditsEmphasis {
        let number = AICreditsFormat.credits(used)
        if !isUsageBilling, included > 0, used <= included {
            return AICreditsEmphasis.format(emphasized: number) {
                NBLocalization.plural("%2$@ of your plan's %3$@ credits used", count: AICreditsFormat.pluralCount(included),
                                      arguments: [$0, AICreditsFormat.credits(included)])
            }
        }
        return AICreditsEmphasis.format(emphasized: number) {
            NBLocalization.plural("%2$@ credits this month", count: AICreditsFormat.pluralCount(used), arguments: [$0])
        }
    }

    var resetText: String? {
        resetsOn.map { String(format: NBLocalization.text("Resets %@"), AICreditsFormat.day($0)) }
    }

    /// The day credits come back, for sentences that need one even if the server left it out.
    var resetDay: String {
        resetsOn.map(AICreditsFormat.day) ?? ""
    }

    /// What a teammate reads where the owner's billing controls would be (media/js/newsblur/reader/reader_ai_credits.js
    /// team_owner_text).
    static var teamOwnerText: String {
        NBLocalization.text("Your team's owner manages usage billing for the team's credits.")
    }

    /// Who pays for the month's credits, for a reader with usage billing. Without it the plan's credits are all there
    /// is, and the figure already says how many are used.
    @MainActor var figureExplainText: String? {
        guard isUsageBilling else { return nil }
        let cost = AICreditsFormat.money(billedUSD)
        guard included > 0 else {
            return String(format: NBLocalization.text("Billed at %1$@¢ each: %2$@."), creditCentsText, cost)
        }
        if billedCredits <= 0, used <= included {
            return NBLocalization.plural("All within the %2$@ that come with %3$@. Nothing billed so far.",
                                         count: AICreditsFormat.pluralCount(included),
                                         arguments: [AICreditsFormat.credits(included), planName])
        }
        // AIClassifiers.swift: a teammate's credits past the team's are billed to the team's owner, never to them
        // (apps/profile/models.py credits_payloads is_managed_by_team_owner), as reader_ai_credits.js says it.
        if isManagedByTeamOwner {
            return NBLocalization.plural("%2$@ came with %3$@. The other %4$@ are billed to your team's owner at %5$@¢ each: %6$@.",
                                         count: AICreditsFormat.pluralCount(billedCredits),
                                         arguments: [AICreditsFormat.credits(included), planName,
                                                     AICreditsFormat.credits(billedCredits, inSentence: true),
                                                     creditCentsText, cost])
        }
        return NBLocalization.plural("%2$@ came with %3$@. The other %4$@ are billed at %5$@¢ each: %6$@.",
                                     count: AICreditsFormat.pluralCount(billedCredits),
                                     arguments: [AICreditsFormat.credits(included), planName,
                                                 AICreditsFormat.credits(billedCredits, inSentence: true),
                                                 creditCentsText, cost])
    }

    /// What usage billing would add this month at the reader's pace, as a sentence, or nil.
    var forecastCostText: String? {
        let over = max(0, forecastCredits - included)
        guard forecast != nil, over > 0 else { return nil }
        return String(format: NBLocalization.text("About %@ this month at your pace."), AICreditsFormat.money(usd(over)))
    }

    /// Where the plan's credits end at the reader's pace, for a reader without usage billing.
    var forecastText: String? {
        guard let forecast else { return nil }
        if let runsOutOn = forecast.runsOutOn, !isPaused {
            return String(format: NBLocalization.text("At this pace your credits run out around %@."), AICreditsFormat.day(runsOutOn))
        }
        let projected = forecastCredits.rounded()
        guard !isPaused, projected > used.rounded() else { return nil }
        return NBLocalization.plural("At this pace you'll use about %2$@ credits this month.", count: Int(projected),
                                     arguments: [AICreditsFormat.credits(projected)])
    }

    /// The pause or warning for the reader's state and its one action, as describe() in reader_ai_credits.js words
    /// them. offersBilling is UsageBillingFeature.swift's switch: while it's off a paused reader learns when
    /// classifiers run again and nothing more, and nothing offers usage billing or its limit. On the credits screen
    /// (inScreen) the usage billing card below already says what the month would cost, so the note leaves it out.
    func description(offersBilling: Bool, inScreen: Bool) -> AICreditsDescription {
        let cents = creditCentsText
        var description = AICreditsDescription()
        switch pauseReason {
        case .credits:
            description.title = String(format: NBLocalization.text("Your natural language classifiers are paused until %@."), resetDay)
            if offersBilling, isBillingAvailable {
                description.action = .setUpBilling
                description.actionLabel = NBLocalization.text("Turn on usage billing")
                description.actionNote = String(format: NBLocalization.text("%@¢ a credit past your plan's."), cents)
            }
        case .limit:
            description.title = String(format: NBLocalization.text("You reached your %1$@ monthly limit. Natural language classifiers and X feeds are paused until %2$@."),
                                       AICreditsFormat.money(monthlyLimit ?? 0), resetDay)
            if offersBilling {
                description.action = .changeLimit
                description.actionLabel = NBLocalization.text("Change limit")
            }
        case .plan:
            break
        case nil:
            if isUsageBilling {
                if isWarning, let monthlyLimit {
                    description.lines.append(String(format: NBLocalization.text("You're close to your %@ monthly limit."),
                                                    AICreditsFormat.money(monthlyLimit)))
                    if offersBilling {
                        description.action = .changeLimit
                        description.actionLabel = NBLocalization.text("Change limit")
                    }
                }
            } else {
                if let forecastText { description.lines.append(forecastText) }
                if isWarning, offersBilling, isBillingAvailable {
                    description.action = .setUpBilling
                    description.actionLabel = NBLocalization.text("Keep classifiers running")
                    var note = String(format: NBLocalization.text("Past your plan's credits, classifiers keep running at %@¢ a credit."), cents)
                    if !inScreen, let forecastCostText { note += " " + forecastCostText }
                    description.actionNote = note
                }
            }
        }
        return description
    }

    /// "Upgrade to Premium Archive for 100 credits a month.", the line that opens PremiumView.swift at Premium Archive
    /// wherever a Premium reader sees their credits, or nil when the server offers no upgrade or counts no credits.
    var upgradeText: String? {
        guard !isUnlimited, let upgradeCredits else { return nil }
        return NBLocalization.plural("Upgrade to Premium Archive for %@ credits a month.",
                                     groupedCount: Int(AICreditsFormat.pluralCount(upgradeCredits)))
    }

    /// Each plan's monthly credits as one sentence, or nil when the payload doesn't say.
    var planCreditsText: String? {
        guard let planCredits else { return nil }
        return String(format: NBLocalization.text("Premium includes %1$@ credits a month, Premium Archive %2$@ and Premium Pro %3$@."),
                      AICreditsFormat.credits(planCredits.premium), AICreditsFormat.credits(planCredits.archive),
                      AICreditsFormat.credits(planCredits.pro))
    }

    /// What a plan without credits is told: classifiers wait for Premium. While UsageBillingFeature.swift lets the
    /// app set up usage billing it also says X feeds wait for it.
    func planLineText(offersBilling: Bool) -> String {
        var sentences = [NBLocalization.text("Natural language classifiers are saved but only run on Premium.")]
        if let planCreditsText { sentences.append(planCreditsText) }
        if offersBilling { sentences.append(NBLocalization.text("X feeds work on any plan, including Free, once usage billing is turned on.")) }
        return sentences.joined(separator: " ")
    }

    /// apps/analyzer/ai_credits.py charges usage billing at the start of the month once it comes to this much...
    var minimumChargeText: String? { minimumChargeUSD.map { AICreditsFormat.money($0) } }

    /// ...or right away once unbilled credits reach this much ($5 the first time, then $10).
    var immediateChargeText: String? { immediateChargeUSD.map { AICreditsFormat.money($0) } }

    /// When the card is charged, or nil when the server didn't say.
    var chargeCadenceText: String? {
        guard let immediateChargeText, let minimumChargeText else { return nil }
        return String(format: NBLocalization.text("Your card is charged when the total reaches %1$@, or at the end of a month that reaches %2$@. Smaller amounts wait."),
                      immediateChargeText, minimumChargeText)
    }

    /// What's waiting for the card, or nil when nothing is.
    var waitingText: String? {
        guard unbilledUSD > 0, let immediateChargeText, let minimumChargeText else { return nil }
        return String(format: NBLocalization.text("%1$@ is waiting to be charged: right away once it reaches %2$@, or at the start of next month if it's at least %3$@."),
                      AICreditsFormat.money(unbilledUSD), immediateChargeText, minimumChargeText)
    }

    /// The first line of the usage billing card while it's on.
    var billingOnText: String {
        guard included > 0 else {
            return String(format: NBLocalization.text("Usage billing is on. Credits are billed at %@¢ each."), creditCentsText)
        }
        return NBLocalization.plural("Usage billing is on. Credits past your plan's %2$@ are billed at %3$@¢ each.",
                                     count: AICreditsFormat.pluralCount(included),
                                     arguments: [AICreditsFormat.credits(included), creditCentsText])
    }

    /// With a limit the meter ends at the limit, so the month's pace gets its own line on the usage billing card.
    var paceWithLimitText: String? {
        guard let limitCredits else { return nil }
        let paceOver = min(max(0, forecastCredits - included), limitCredits)
        guard paceOver > billedCredits else { return nil }
        return String(format: NBLocalization.text("At your pace, the month comes to about %@."), AICreditsFormat.money(usd(paceOver)))
    }
}

/// A localized sentence with one value set apart, such as the figure's large number or a meter caption's bold amount.
struct AICreditsEmphasis: Equatable {
    let before: String
    let emphasized: String
    let after: String

    var text: String { before + emphasized + after }

    /// Formats a message with a marker where the emphasized value goes, then splits the message around it, so the
    /// value stays where each language puts it.
    static func format(emphasized: String, _ message: (String) -> String) -> AICreditsEmphasis {
        let marker = "\u{FFFC}"
        let formatted = message(marker)
        guard let range = formatted.range(of: marker) else {
            return AICreditsEmphasis(before: formatted, emphasized: "", after: "")
        }
        return AICreditsEmphasis(before: String(formatted[..<range.lowerBound]), emphasized: emphasized,
                                 after: String(formatted[range.upperBound...]).replacingOccurrences(of: marker, with: emphasized))
    }

    static func plain(_ text: String) -> AICreditsEmphasis {
        AICreditsEmphasis(before: text, emphasized: "", after: "")
    }
}

/// A pause or warning and its one action (AICredits.description), shared by the credits screen and the trainer.
struct AICreditsDescription: Equatable {
    enum Action: Equatable {
        /// Stripe checkout for usage billing, through AICreditsView.swift.
        case setUpBilling
        /// The monthly limit on AICreditsView.swift.
        case changeLimit
    }

    var title: String?
    var lines: [String] = []
    var action: Action?
    var actionLabel: String?
    var actionNote: String?

    var isEmpty: Bool { title == nil && lines.isEmpty && action == nil }
}

/// The month's budget meter, as make_meter in media/js/newsblur/reader/reader_ai_credits.js draws it: the month's
/// spending against the reader's own budget, never a quota that fills the moment they follow one X feed. Without usage
/// billing it is the plan's credits alone, where classifiers really do pause (quota). With a monthly limit it is a
/// short quiet stretch for the plan's credits, then the billing stretch scaled to the limit (budget). With usage
/// billing and no limit the billing stretch has no far end, so it fades out and its caption says where the reader's
/// pace lands (open). The forecast shows as a lighter striped stretch past what's used.
struct AICreditsMeterLayout: Equatable {
    enum Mode: Equatable {
        case quota
        case budget
        case open
    }

    enum Tone: Equatable {
        case ok
        case warning
        case out
    }

    /// One stretch of the bar: its share of the width, and how far its fill and forecast reach, from 0 to 1.
    struct Zone: Equatable {
        let share: Double
        let fill: Double
        let forecast: Double?
    }

    let mode: Mode
    let tone: Tone
    /// The plan's credits, or nil for a plan without them.
    let plan: Zone?
    /// What usage billing adds, or nil without usage billing.
    let billing: Zone?
    /// "Plan: 68 of 100", or nil in quota mode, where the whole bar is the plan.
    let planCaption: String?
    let budgetCaption: AICreditsEmphasis
    /// Whether the budget caption has a swatch in the billing stretch's color, as it does once there is one.
    var budgetCaptionHasSwatch: Bool { billing != nil }

    /// Nil when there's nothing to measure: no plan credits and no usage billing, or a server that counts none.
    init?(credits: AICredits) {
        guard !credits.isUnlimited else { return nil }
        let included = credits.included
        let used = credits.used
        let billed = credits.billedCredits
        let forecast = credits.forecastCredits
        let limit = credits.limitCredits
        let mode: Mode = !credits.isUsageBilling ? .quota : (limit != nil ? .budget : .open)
        if mode == .quota, included <= 0 { return nil }

        var span = 0.0
        if mode == .budget, let limit { span = limit }
        // Room past the pace, so a bar with no limit never looks full.
        if mode == .open { span = max(forecast - included, billed, included * 0.5, 20) * 1.35 }

        func fraction(_ part: Double, _ whole: Double) -> Double {
            guard whole > 0 else { return 0 }
            return min(1, max(0, part / whole))
        }
        let forecastsMore = forecast > used
        // The plan's stretch keeps a visible width however large the limit is.
        var planShare = 0.0
        if included > 0 { planShare = span > 0 ? min(0.5, max(0.08, included / (included + span))) : 1 }
        plan = included > 0
            ? Zone(share: planShare, fill: fraction(min(used, included), included),
                   forecast: forecastsMore ? fraction(min(forecast, included), included) : nil)
            : nil
        billing = span > 0
            ? Zone(share: 1 - planShare, fill: fraction(billed, span),
                   forecast: forecastsMore ? fraction(forecast - included, span) : nil)
            : nil
        self.mode = mode
        tone = credits.isPaused ? .out : (credits.isWarning ? .warning : .ok)

        if included > 0, mode != .quota {
            planCaption = used >= included
                ? NBLocalization.plural("Plan: all %2$@ used", count: AICreditsFormat.pluralCount(included),
                                        arguments: [AICreditsFormat.credits(included)])
                : String(format: NBLocalization.text("Plan: %1$@ of %2$@"), AICreditsFormat.credits(used, inSentence: true),
                         AICreditsFormat.credits(included))
        } else {
            planCaption = nil
        }

        let resetDay = credits.resetDay
        let billedText = AICreditsFormat.money(credits.usd(billed))
        switch mode {
        case .quota:
            let remaining = max(0, included - used)
            budgetCaption = .plain(credits.isPaused || remaining <= 0
                ? String(format: NBLocalization.text("None left until %@"), resetDay)
                : NBLocalization.plural("%2$@ left until %3$@", count: AICreditsFormat.pluralCount(remaining),
                                        arguments: [AICreditsFormat.credits(remaining), resetDay]))
        case .budget:
            let limitText = AICreditsFormat.money(credits.monthlyLimit ?? 0)
            budgetCaption = AICreditsEmphasis.format(emphasized: billedText) {
                String(format: NBLocalization.text("%1$@ of your %2$@ monthly limit"), $0, limitText)
            }
        case .open:
            let byMonthEnd = max(0, forecast - included)
            if byMonthEnd > billed {
                let forecastText = AICreditsFormat.money(credits.usd(byMonthEnd))
                budgetCaption = AICreditsEmphasis.format(emphasized: billedText) {
                    String(format: NBLocalization.text("%1$@ billed, about %2$@ by %3$@ at your pace"), $0, forecastText, resetDay)
                }
            } else {
                budgetCaption = AICreditsEmphasis.format(emphasized: billedText) {
                    String(format: NBLocalization.text("%@ billed"), $0)
                }
            }
        }
    }
}

/// AIClassifiers.swift formats credits, dollars and the server's calendar days in the interface language.
enum AICreditsFormat {
    /// Whole credits, grouped like the interface language, such as "12,340". Classifiers spend a fraction of a credit
    /// a story, so a month can hold less than one, which reads "Less than 1" instead of "0". inSentence gives the
    /// lowercase form for the middle of a sentence.
    static func credits(_ value: Double, inSentence: Bool = false) -> String {
        if value > 0, value < 1 {
            return inSentence ? NBLocalization.text("less than 1") : NBLocalization.text("Less than 1")
        }
        return NBLocalization.formattedCount(Int(value.rounded()))
    }

    /// The count that picks a credit amount's plural form: "Less than 1" reads as one credit.
    static func pluralCount(_ value: Double) -> Int {
        if value > 0, value < 1 { return 1 }
        return Int(value.rounded())
    }

    /// "12 credits", "1 credit", "Less than 1 credit".
    static func creditsText(_ value: Double) -> String {
        NBLocalization.plural("%2$@ credits", count: pluralCount(value), arguments: [credits(value)])
    }

    /// Dollars to the cent, like the web's currency format: "$4.44".
    static func money(_ amount: Double) -> String {
        String(format: "$%.2f", locale: Locale(identifier: "en_US_POSIX"), amount)
    }

    /// Whole dollars without cents: "$1".
    static func wholeMoney(_ amount: Double) -> String {
        String(format: "$%.0f", locale: Locale(identifier: "en_US_POSIX"), amount)
    }

    /// Dollars as cents for "1¢" prices, to at most two decimals.
    static func cents(_ usd: Double) -> String {
        let formatter = NumberFormatter()
        formatter.locale = NBLocalization.formattingLocale
        formatter.minimumFractionDigits = 0
        formatter.maximumFractionDigits = 2
        let cents = (usd * 100 * 100).rounded() / 100
        return formatter.string(from: NSNumber(value: cents)) ?? "\(cents)"
    }

    /// A whole percent the server sends as a number, such as 80, in the interface language: "80%", or "80 %" in
    /// French.
    static func percent(_ whole: Double) -> String {
        let formatter = NumberFormatter()
        formatter.numberStyle = .percent
        formatter.locale = NBLocalization.formattingLocale
        formatter.maximumFractionDigits = 0
        return formatter.string(from: NSNumber(value: whole / 100)) ?? "\(Int(whole.rounded()))%"
    }

    /// A short month and day, like "Dec 1".
    static func day(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = NBLocalization.formattingLocale
        formatter.calendar = Calendar(identifier: .gregorian)
        // AIClassifiers.swift parses the server's YYYY-MM-DD days in UTC, so they print in UTC too.
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.setLocalizedDateFormatFromTemplate("MMMd")
        return formatter.string(from: date)
    }

    /// An invoice date, like "Nov 1, 2026".
    static func invoiceDay(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = NBLocalization.formattingLocale
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.setLocalizedDateFormatFromTemplate("MMMdyyyy")
        return formatter.string(from: date)
    }

    /// The server's "YYYY-MM" month a day falls in.
    static func month(of date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM"
        return formatter.string(from: date)
    }

    /// The server sends days as YYYY-MM-DD, which AIClassifiers.swift keeps as that calendar day.
    static func parseDay(_ value: Any?) -> Date? {
        guard let string = value as? String else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter.date(from: string)
    }
}

extension NBLocalization {
    /// AIClassifiers.swift picks a plural form for count (%1$@) in a message with several other values (%2$@ on).
    static func plural(_ source: String, count: Int, arguments: [String]) -> String {
        String(format: text(source), locale: Locale(identifier: resolvedLanguage),
               arguments: [NSNumber(value: count)] + arguments.map { $0 as CVarArg })
    }
}

/// What the trainer's natural language classifier card says about the reader's credits (TrainerAIPromptSection.swift):
/// the compact month for every plan with credits, or the plan line for a plan without them.
struct AICreditsNotice: Equatable {
    enum Tone: Equatable {
        case normal
        case warning
        case paused
        case upgrade
    }

    enum Action: Equatable {
        /// PremiumView.swift, through NewsBlurAppDelegate.m showPremiumDialog.
        case upgrade
        /// PremiumView.swift at Premium Archive, through NewsBlurAppDelegate.m showPremiumDialogForArchive.
        case upgradeToArchive
        /// AICreditsView.swift, starting Stripe checkout for usage billing.
        case setUpBilling
        /// AICreditsView.swift, where the monthly limit is.
        case changeLimit
        /// AICreditsView.swift, from the month's figure.
        case openCredits
    }

    /// The month as the strip under the web trainer shows it: the figure, who pays, and the compact meter.
    struct Month: Equatable {
        let figure: AICreditsEmphasis
        let resetText: String?
        let explain: String?
        let meter: AICreditsMeterLayout?
    }

    struct ActionButton: Equatable {
        let title: String
        let detail: String?
        let action: Action
    }

    let tone: Tone
    let month: Month?
    /// The pause or warning, in the meter's color.
    let title: String?
    let messages: [String]
    let button: ActionButton?
    /// AICredits.upgradeText, the tappable line under the rest that opens Premium Archive (Action.upgradeToArchive).
    var upgradeText: String? = nil

    /// offersBilling is UsageBillingFeature.swift's switch. While it's off the notice never offers Stripe or a limit:
    /// a paused reader learns when classifiers run again and nothing more, and a reader who turned usage billing on
    /// elsewhere sees what it has cost against their limit. Every notice for a Premium reader also offers Premium
    /// Archive's credits.
    @MainActor static func make(_ credits: AICredits, offersBilling: Bool) -> AICreditsNotice? {
        switch credits.status {
        case .unlimited:
            return nil
        case .free:
            // The trainer's banner, like the web trainer's, is about classifiers alone.
            return AICreditsNotice(tone: .upgrade, month: nil, title: nil,
                                   messages: [credits.planLineText(offersBilling: false)],
                                   button: ActionButton(title: NBLocalization.text("Upgrade"), detail: nil, action: .upgrade),
                                   upgradeText: credits.upgradeText)
        default:
            let meter = AICreditsMeterLayout(credits: credits)
            let description = credits.description(offersBilling: offersBilling, inScreen: false)
            let tone: Tone
            switch meter?.tone ?? (credits.isPaused ? .out : credits.isWarning ? .warning : .ok) {
            case .ok: tone = .normal
            case .warning: tone = .warning
            case .out: tone = .paused
            }
            var button = description.action.flatMap { action -> ActionButton? in
                guard let label = description.actionLabel else { return nil }
                return ActionButton(title: label, detail: description.actionNote,
                                    action: action == .setUpBilling ? .setUpBilling : .changeLimit)
            }
            var messages = description.lines
            // AIClassifiers.swift: when the viewer can't manage team usage billing, replace billing action buttons
            // with who manages it (apps/profile/views.py _team_billing_refusal).
            if !credits.canManageUsageBilling, let action = button?.action, action == .setUpBilling || action == .changeLimit {
                button = nil
                messages.append(AICredits.teamOwnerText)
            }
            return AICreditsNotice(tone: tone,
                                   month: Month(figure: credits.figure, resetText: credits.resetText,
                                                explain: credits.figureExplainText, meter: meter),
                                   title: description.title, messages: messages, button: button,
                                   upgradeText: credits.upgradeText)
        }
    }
}

/// /analyzer/ai_classifier_usage in apps/analyzer/views.py: this month's credits, and about how many a text or image
/// classifier on one site spends a month.
struct AIClassifierUsage: Equatable {
    let credits: AICredits?
    /// The response's credit keys, which AICreditsStore keeps in the profile.
    let creditsPayload: [String: Any]?
    /// Credits a classifier of each kind spends on the site a month, or nil when the server didn't estimate it.
    let textCreditsPerMonth: Double?
    let imageCreditsPerMonth: Double?

    init(json: [String: Any]) {
        creditsPayload = AICredits.payload(in: json)
        credits = AICredits(payload: json)
        if json["usage_credits"] != nil, credits != nil {
            textCreditsPerMonth = AIClassifierValue.double(json["text_usage_credits_per_month"])
            imageCreditsPerMonth = AIClassifierValue.double(json["image_usage_credits_per_month"])
        } else {
            // AIClassifiers.swift converts an older server's estimates with its own credit's worth, like its month.
            let legacyCreditUSD = AIClassifierValue.double((json["ai_credits"] as? [String: Any])?["credit_usd"]) ?? 0
            let scale = legacyCreditUSD / AICredits.centUSD
            textCreditsPerMonth = scale > 0 ? AICredits.amount(json["text_credits_per_month"], scale: scale) : nil
            imageCreditsPerMonth = scale > 0 ? AICredits.amount(json["image_credits_per_month"], scale: scale) : nil
        }
    }

    func creditsPerMonth(for kind: PromptClassifierKind) -> Double? {
        kind == .image ? imageCreditsPerMonth : textCreditsPerMonth
    }

    static func == (lhs: AIClassifierUsage, rhs: AIClassifierUsage) -> Bool {
        lhs.credits == rhs.credits && lhs.textCreditsPerMonth == rhs.textCreditsPerMonth
            && lhs.imageCreditsPerMonth == rhs.imageCreditsPerMonth
    }

    /// "A text classifier on this site uses about 200 credits a month.", or that it uses less than one for a site that
    /// published next to nothing last month. Like every credit number, the estimate rounds to a whole credit first.
    static func estimateText(_ credits: Double, kind: PromptClassifierKind) -> String {
        let shown = credits.rounded()
        guard shown >= 1 else {
            return kind == .image
                ? NBLocalization.text("An image classifier on this site uses less than one credit a month.")
                : NBLocalization.text("A text classifier on this site uses less than one credit a month.")
        }
        let display = AICreditsFormat.credits(shown)
        return kind == .image
            ? NBLocalization.plural("An image classifier on this site uses about %2$@ credits a month.", count: Int(shown), arguments: [display])
            : NBLocalization.plural("A text classifier on this site uses about %2$@ credits a month.", count: Int(shown), arguments: [display])
    }
}

/// AIClassifiers.swift keeps the freshest credits in NewsBlurAppDelegate.m's dictUserProfile, so the trainer, the
/// credits screen and the settings menu agree between /reader/feeds reloads. A payload with only ai_credits, from an
/// older server, also clears any usage_credits so a stale month never wins.
enum AICreditsStore {
    @MainActor static func save(_ payload: [String: Any]) {
        guard let appDelegate = NewsBlurAppDelegate.shared, let profile = appDelegate.dictUserProfile else { return }
        var updated = profile
        for key in AICredits.payloadKeys {
            updated[key] = payload[key]
        }
        appDelegate.dictUserProfile = updated
    }
}

// MARK: - Usage billing

/// /profile/usage_billing_history in apps/profile/views.py.
struct UsageBillingHistory: Equatable {
    struct LineItem: Equatable {
        let description: String
        let quantity: Int
        let amount: Double
    }

    struct Invoice: Equatable {
        let date: Date?
        let amount: Double
        let status: String
        let hostedInvoiceURL: URL?
        let lineItems: [LineItem]
        /// The usage credits the charge paid for, or nil for an invoice from before credits were cents.
        let credits: Double?

        var isUpcoming: Bool { status == "draft" || status == "upcoming" }
        var isPaid: Bool { status == "paid" }
    }

    let invoices: [Invoice]
    let upcomingInvoice: Invoice?
    let credits: AICredits?
    /// The response's credit keys, which AICreditsStore keeps in the profile.
    let creditsPayload: [String: Any]?

    init(json: [String: Any]) {
        invoices = (json["invoices"] as? [[String: Any]] ?? []).map { Self.invoice(from: $0, amountKey: "amount_paid") }
        upcomingInvoice = (json["upcoming_invoice"] as? [String: Any]).map { Self.invoice(from: $0, amountKey: "amount") }
        creditsPayload = AICredits.payload(in: json)
        credits = AICredits(payload: json)
    }

    var hasInvoices: Bool { !invoices.isEmpty || upcomingInvoice != nil }

    /// The most recent paid usage billing charge in the credits' month ("YYYY-MM"), for "$5.00 was charged to your
    /// card on Dec 4."
    func charge(inMonth month: String?) -> Invoice? {
        guard let month, !month.isEmpty else { return nil }
        return invoices.first { invoice in
            guard invoice.isPaid, let date = invoice.date else { return false }
            return AICreditsFormat.month(of: date) == month
        }
    }

    static func == (lhs: UsageBillingHistory, rhs: UsageBillingHistory) -> Bool {
        lhs.invoices == rhs.invoices && lhs.upcomingInvoice == rhs.upcomingInvoice && lhs.credits == rhs.credits
    }

    private static func invoice(from json: [String: Any], amountKey: String) -> Invoice {
        Invoice(date: AICreditsFormat.parseDay(json["date"]),
                amount: AIClassifierValue.double(json[amountKey]) ?? AIClassifierValue.double(json["amount"]) ?? 0,
                status: json["status"] as? String ?? "",
                hostedInvoiceURL: (json["hosted_invoice_url"] as? String).flatMap(URL.init(string:)),
                lineItems: (json["line_items"] as? [[String: Any]] ?? []).map {
                    LineItem(description: $0["description"] as? String ?? "",
                             quantity: AIClassifierValue.int($0["quantity"]),
                             amount: AIClassifierValue.double($0["amount"]) ?? 0)
                },
                credits: AIClassifierValue.double(json["usage_credits"]))
    }
}

/// The result of /profile/save_usage_billing_limit, which answers code 1 on success.
enum UsageBillingLimitSaveResult: Equatable {
    case saved(limit: Double?, creditsPayload: [String: Any]?)
    case failed(message: String?)

    init(json: [String: Any]) {
        if AIClassifierValue.int(json["code"]) == 1 {
            self = .saved(limit: AIClassifierValue.double(json["limit"]), creditsPayload: AICredits.payload(in: json))
        } else {
            self = .failed(message: json["message"] as? String)
        }
    }

    static func == (lhs: UsageBillingLimitSaveResult, rhs: UsageBillingLimitSaveResult) -> Bool {
        switch (lhs, rhs) {
        case let (.saved(left, leftCredits), .saved(right, rightCredits)):
            return left == right && AICredits(payload: leftCredits) == AICredits(payload: rightCredits)
        case let (.failed(left), .failed(right)):
            return left == right
        default:
            return false
        }
    }
}

/// Opening Stripe from the app: /profile/setup_usage_billing/ and /profile/manage_usage_billing/ with
/// platform=ios answer with a Stripe URL as JSON instead of redirecting (apps/profile/views.py).
enum UsageBillingStripeAction: String {
    case setup
    case manage

    var path: String { self == .setup ? "/profile/setup_usage_billing/" : "/profile/manage_usage_billing/" }
}

enum UsageBillingStripeResponse: Equatable {
    case open(URL)
    case alreadyActive
    case failed(message: String?)

    init(json: [String: Any]) {
        if AIClassifierValue.int(json["code"]) == 0 {
            if AIClassifierValue.bool(json["already_active"]) {
                self = .alreadyActive
            } else if let address = json["url"] as? String, let url = URL(string: address),
                      let scheme = url.scheme?.lowercased(), scheme == "https" {
                self = .open(url)
            } else {
                self = .failed(message: json["message"] as? String)
            }
        } else {
            self = .failed(message: json["message"] as? String)
        }
    }
}

/// Stripe returns the in-app browser to newsblur-auth://usage-billing?status=... (apps/profile/views.py
/// usage_billing_app_return).
enum UsageBillingCallback: Equatable {
    static let scheme = "newsblur-auth"

    case setupComplete
    case cancelled
    case portalReturn

    init?(url: URL) {
        guard url.scheme?.lowercased() == Self.scheme, url.host?.lowercased() == "usage-billing" else { return nil }
        let status = URLComponents(url: url, resolvingAgainstBaseURL: false)?
            .queryItems?.first(where: { $0.name == "status" })?.value
        switch status {
        case "setup_complete": self = .setupComplete
        case "cancelled": self = .cancelled
        case "portal_return": self = .portalReturn
        default: return nil
        }
    }
}

// MARK: - Networking

/// AIClassifiers.swift sends AI classifier, credit and usage billing requests through this seam so tests can answer
/// them without the network. Paths are relative to the account's NewsBlur host.
@MainActor protocol AIClassifierTransport: AnyObject {
    func get(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void)
    func post(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void)
}

/// The production transport, which uses NewsBlurAppDelegate's authenticated AFNetworking session.
@MainActor final class AppDelegateAIClassifierTransport: AIClassifierTransport {
    func get(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void) {
        guard let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else {
            completion(.failure(URLError(.notConnectedToInternet)))
            return
        }
        appDelegate.get("\(host)\(path)", parameters: parameters, success: { _, response in
            completion(.success(response as? [String: Any] ?? [:]))
        }, failure: { _, error in
            completion(.failure(error ?? URLError(.unknown)))
        })
    }

    func post(_ path: String, parameters: [String: Any], completion: @escaping (Result<[String: Any], Error>) -> Void) {
        guard let appDelegate = NewsBlurAppDelegate.shared, let host = appDelegate.url else {
            completion(.failure(URLError(.notConnectedToInternet)))
            return
        }
        appDelegate.post("\(host)\(path)", parameters: parameters, success: { _, response in
            completion(.success(response as? [String: Any] ?? [:]))
        }, failure: { _, error in
            completion(.failure(error ?? URLError(.unknown)))
        })
    }
}

/// The AI classifier, credit and usage billing endpoints the trainer and AICreditsView.swift call.
@MainActor final class AIClassifierAPI {
    /// NewsBlurTests replace this to answer requests with fixtures.
    static var makeTransport: () -> AIClassifierTransport = { AppDelegateAIClassifierTransport() }

    let transport: AIClassifierTransport

    init(transport: AIClassifierTransport? = nil) {
        self.transport = transport ?? Self.makeTransport()
    }

    /// Each prompt test runs a real AI request on the server, so callers only send one on a tap. Every account can
    /// test a prompt, including those whose saved filters don't score stories.
    func testPrompt(_ prompt: String, kind: PromptClassifierKind, storyHash: String, feedId: String,
                    classifierType: String, completion: @escaping (PromptTestResult) -> Void) {
        let parameters: [String: Any] = [
            "prompt": prompt,
            "story_hash": storyHash,
            "include_images": kind.includesImages ? "true" : "false",
            "classifier_type": classifierType,
            "feed_id": Self.numericFeedId(feedId),
        ]
        transport.post("/classifier/test_prompt", parameters: parameters) { result in
            switch result {
            case .success(let json): completion(PromptTestResult(json: json))
            case .failure: completion(PromptTestResult(outcome: .failed(message: nil)))
            }
        }
    }

    /// This month's credits, with estimates for a site's filters when feedId names one.
    func fetchUsage(feedId: String?, completion: @escaping (AIClassifierUsage?) -> Void) {
        transport.get("/analyzer/ai_classifier_usage", parameters: ["feed_id": Self.numericFeedId(feedId)]) { result in
            if case .success(let json) = result { completion(AIClassifierUsage(json: json)) } else { completion(nil) }
        }
    }

    func fetchUsageBillingHistory(completion: @escaping (UsageBillingHistory?) -> Void) {
        transport.get("/profile/usage_billing_history", parameters: [:]) { result in
            if case .success(let json) = result { completion(UsageBillingHistory(json: json)) } else { completion(nil) }
        }
    }

    /// A blank limit clears it.
    func saveUsageBillingLimit(_ limit: String, completion: @escaping (UsageBillingLimitSaveResult) -> Void) {
        let trimmed = limit.trimmingCharacters(in: .whitespacesAndNewlines)
        transport.post("/profile/save_usage_billing_limit", parameters: ["limit": trimmed]) { result in
            switch result {
            case .success(let json): completion(UsageBillingLimitSaveResult(json: json))
            case .failure: completion(.failed(message: nil))
            }
        }
    }

    /// /profile/cancel_usage_billing turns usage billing off and answers with the credit keys of the month that
    /// leaves, or nil when the request fails, with the server's message when it refused, such as a teammate's
    /// (team_owner_only).
    func cancelUsageBilling(completion: @escaping (_ payload: [String: Any]?, _ refusal: String?) -> Void) {
        transport.post("/profile/cancel_usage_billing", parameters: [:]) { result in
            guard case .success(let json) = result, AIClassifierValue.int(json["code"]) == 0,
                  let payload = AICredits.payload(in: json) else {
                if case .success(let json) = result { completion(nil, json["message"] as? String) } else { completion(nil, nil) }
                return
            }
            completion(payload, nil)
        }
    }

    func startStripe(_ action: UsageBillingStripeAction, completion: @escaping (UsageBillingStripeResponse) -> Void) {
        transport.post(action.path, parameters: ["platform": "ios"]) { result in
            switch result {
            case .success(let json): completion(UsageBillingStripeResponse(json: json))
            case .failure: completion(.failed(message: nil))
            }
        }
    }

    /// apps/analyzer/views.py parses feed_id as an integer, so social and river ids become 0.
    static func numericFeedId(_ feedId: String?) -> String {
        guard let feedId, Int(feedId) != nil else { return "0" }
        return feedId
    }
}
