//
//  TeamSearchAI.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamSearchAI.swift: Models, pure validation/parsing/formatting helpers, request builders, and observable
/// network state for Step 22 ("Search and AI", Section 16) on iOS and macOS, mirroring
/// apps/team/{prompt_filters,folder_ask,search_trackers,usage_breakdown,ai_keys}.py and apps/team/views.py.

// MARK: - Enums

/// Classifier disposition for a shared AI prompt filter (apps/team/prompt_filters.py).
enum TeamPromptFilterType: String, CaseIterable, Identifiable, Equatable {
    case focus = "focus"
    case hidden = "hidden"

    var id: String { rawValue }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamPromptFilterType(rawValue: normalized) ?? .focus
    }
}

/// Entity tracker kind for company, person, or topic tracking (apps/team/models.py TeamEntityTracker).
enum TeamEntityKind: String, CaseIterable, Identifiable, Equatable {
    case company = "company"
    case person = "person"
    case topic = "topic"

    var id: String { rawValue }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamEntityKind(rawValue: normalized) ?? .company
    }
}

/// Supported Bring Your Own AI Key (BYOK) providers (apps/team/ai_keys.py PROVIDER_META).
enum TeamAIKeyProvider: String, CaseIterable, Identifiable, Equatable {
    case anthropic = "anthropic"
    case openai = "openai"
    case google = "google"
    case xai = "xai"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .anthropic: return "Anthropic"
        case .openai: return "OpenAI"
        case .google: return "Google Gemini"
        case .xai: return "xAI"
        }
    }

    var defaultModel: String {
        switch self {
        case .anthropic: return "claude-haiku-4-5"
        case .openai: return "gpt-4o-mini"
        case .google: return "gemini-2.0-flash"
        case .xai: return "grok-3-mini"
        }
    }

    var expectedPrefixes: [String] {
        switch self {
        case .anthropic: return ["sk-ant-"]
        case .openai: return ["sk-"]
        case .google: return ["AIza"]
        case .xai: return ["xai-"]
        }
    }

    var placeholderHint: String {
        switch self {
        case .anthropic: return "sk-ant-..."
        case .openai: return "sk-..."
        case .google: return "AIza..."
        case .xai: return "xai-..."
        }
    }

    init?(normalized raw: String?) {
        let cleaned = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self.init(rawValue: cleaned)
    }
}

// MARK: - Models: Shared AI Prompt Filters

/// One shared MClassifierPrompt attached to a team folder (GET /team/ai/prompts, POST /team/ai/prompts/save).
struct TeamPromptFilter: Equatable, Identifiable {
    let id: String
    let folderId: Int
    let folderTitle: String
    let folderKey: String
    let prompt: String
    let classifierType: TeamPromptFilterType
    let includeImages: Bool
    let createdAt: Int?

    init(id: String, folderId: Int, folderTitle: String, folderKey: String = "", prompt: String,
         classifierType: TeamPromptFilterType = .focus, includeImages: Bool = false, createdAt: Int? = nil) {
        self.id = id
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.folderKey = folderKey
        self.prompt = prompt
        self.classifierType = classifierType
        self.includeImages = includeImages
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = (dict["id"] as? String).flatMap({ $0.isEmpty ? nil : $0 }),
              let folderId = TeamReadStatus.intValue(dict["folder_id"]),
              let prompt = (dict["prompt"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !prompt.isEmpty else { return nil }
        self.id = id
        self.folderId = folderId
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.folderKey = (dict["folder_key"] as? String) ?? ""
        self.prompt = prompt
        self.classifierType = TeamPromptFilterType(rawOrDefault: dict["classifier_type"] as? String)
        self.includeImages = (dict["include_images"] as? NSNumber)?.boolValue == true
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

// MARK: - Models: Ask AI Across a Team Folder

/// One grounded story citation attached to a TeamFolderAskEntry.
struct TeamFolderAskCitation: Equatable, Identifiable {
    let storyHash: String
    let title: String
    let feedTitle: String
    let permalink: String
    let publishedAt: Int?

    var id: String { storyHash.isEmpty ? "\(title):\(permalink)" : storyHash }

    init(storyHash: String, title: String, feedTitle: String = "", permalink: String = "", publishedAt: Int? = nil) {
        self.storyHash = storyHash
        self.title = title
        self.feedTitle = feedTitle
        self.permalink = permalink
        self.publishedAt = publishedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let storyHash = ((dict["story_hash"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? storyHash
        guard !storyHash.isEmpty || !title.isEmpty else { return nil }
        self.storyHash = storyHash
        self.title = title
        self.feedTitle = (dict["feed_title"] as? String) ?? ""
        self.permalink = (dict["permalink"] as? String) ?? ""
        self.publishedAt = TeamReadStatus.intValue(dict["published_at"])
    }
}

/// One shared Ask AI Q&A history item (GET /team/ai/ask, POST /team/ai/ask/run).
struct TeamFolderAskEntry: Equatable, Identifiable {
    let id: Int
    let folderId: Int?
    let folderTitle: String
    let question: String
    let days: Int
    let answerHtml: String
    let answerText: String
    let citations: [TeamFolderAskCitation]
    let storyCount: Int
    let model: String
    let usedByok: Bool
    let askedBy: String?
    let createdAt: Int?

    var displayAnswer: String {
        let trimmed = answerText.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty { return trimmed }
        return TeamSearchAIRules.extractPlainText(fromHTML: answerHtml, preserveParagraphs: true)
    }

    init(id: Int, folderId: Int? = nil, folderTitle: String = "", question: String, days: Int = 7,
         answerHtml: String = "", answerText: String = "", citations: [TeamFolderAskCitation] = [],
         storyCount: Int = 0, model: String = "", usedByok: Bool = false, askedBy: String? = nil,
         createdAt: Int? = nil) {
        self.id = id
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.question = question
        self.days = max(1, min(30, days))
        self.answerHtml = answerHtml
        self.answerText = answerText
        self.citations = citations
        self.storyCount = max(0, storyCount)
        self.model = model
        self.usedByok = usedByok
        self.askedBy = askedBy
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let question = (dict["question"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !question.isEmpty else { return nil }
        self.id = id
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.question = question
        self.days = max(1, min(30, TeamReadStatus.intValue(dict["days"]) ?? 7))
        self.answerHtml = (dict["answer_html"] as? String) ?? ""
        self.answerText = (dict["answer_text"] as? String) ?? ""
        self.citations = (dict["citations"] as? [Any] ?? []).compactMap(TeamFolderAskCitation.init(json:))
        self.storyCount = max(0, TeamReadStatus.intValue(dict["story_count"]) ?? 0)
        self.model = (dict["model"] as? String) ?? ""
        self.usedByok = (dict["used_byok"] as? NSNumber)?.boolValue == true
        self.askedBy = (dict["asked_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

// MARK: - Models: Team Story Translation

/// Supported target language for team-cached story translations (GET /team/ai/translate).
struct TeamTranslationLanguage: Equatable, Identifiable {
    let code: String
    let name: String

    var id: String { code }

    init(code: String, name: String) {
        self.code = code
        self.name = name
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let code = (dict["code"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !code.isEmpty,
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty else {
            return nil
        }
        self.code = code
        self.name = name
    }
}

/// One team-cached story translation (GET /team/ai/translate, POST /team/ai/translate/run).
struct TeamStoryTranslation: Equatable, Identifiable {
    let id: Int
    let storyHash: String
    let feedId: Int
    let targetLanguage: String
    let targetLanguageName: String
    let sourceLanguage: String
    let translatedTitle: String
    let translatedHtml: String
    let model: String
    let usedByok: Bool
    let translatedBy: String?
    let createdAt: Int?
    let cached: Bool

    var translatedPlainBody: String {
        TeamSearchAIRules.extractPlainText(fromHTML: translatedHtml, preserveParagraphs: true)
    }

    init(id: Int, storyHash: String, feedId: Int = 0, targetLanguage: String, targetLanguageName: String? = nil,
         sourceLanguage: String = "", translatedTitle: String = "", translatedHtml: String = "",
         model: String = "", usedByok: Bool = false, translatedBy: String? = nil,
         createdAt: Int? = nil, cached: Bool = false) {
        self.id = id
        self.storyHash = storyHash
        self.feedId = feedId
        self.targetLanguage = targetLanguage
        self.targetLanguageName = targetLanguageName ?? TeamSearchAIRules.languageName(for: targetLanguage)
        self.sourceLanguage = sourceLanguage
        self.translatedTitle = translatedTitle
        self.translatedHtml = translatedHtml
        self.model = model
        self.usedByok = usedByok
        self.translatedBy = translatedBy
        self.createdAt = createdAt
        self.cached = cached
    }

    init?(json: Any?, cached: Bool = false) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let storyHash = (dict["story_hash"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !storyHash.isEmpty,
              let targetLanguage = (dict["target_language"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !targetLanguage.isEmpty else { return nil }
        self.id = id
        self.storyHash = storyHash
        self.feedId = TeamReadStatus.intValue(dict["feed_id"]) ?? 0
        self.targetLanguage = targetLanguage
        let rawName = (dict["target_language_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.targetLanguageName = rawName ?? TeamSearchAIRules.languageName(for: targetLanguage)
        self.sourceLanguage = (dict["source_language"] as? String) ?? ""
        self.translatedTitle = (dict["translated_title"] as? String) ?? ""
        self.translatedHtml = (dict["translated_html"] as? String) ?? ""
        self.model = (dict["model"] as? String) ?? ""
        self.usedByok = (dict["used_byok"] as? NSNumber)?.boolValue == true
        self.translatedBy = (dict["translated_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
        self.cached = cached
    }
}

// MARK: - Models: Unified Team Archive Search & Shared Saved Searches

/// One matching team story returned by GET /team/search.
struct TeamArchiveStoryHit: Equatable, Identifiable {
    let storyHash: String
    let feedId: Int
    let feedTitle: String
    let title: String
    let permalink: String
    let author: String
    let snippet: String
    let publishedAt: Int?

    var id: String { storyHash }

    init(storyHash: String, feedId: Int = 0, feedTitle: String = "", title: String,
         permalink: String = "", author: String = "", snippet: String = "", publishedAt: Int? = nil) {
        self.storyHash = storyHash
        self.feedId = feedId
        self.feedTitle = feedTitle
        self.title = title
        self.permalink = permalink
        self.author = author
        self.snippet = snippet
        self.publishedAt = publishedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let storyHash = (dict["story_hash"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !storyHash.isEmpty else { return nil }
        self.storyHash = storyHash
        self.feedId = TeamReadStatus.intValue(dict["feed_id"]) ?? 0
        self.feedTitle = (dict["feed_title"] as? String) ?? ""
        self.title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? storyHash
        self.permalink = (dict["permalink"] as? String) ?? ""
        self.author = (dict["author"] as? String) ?? ""
        self.snippet = (dict["snippet"] as? String) ?? ""
        self.publishedAt = TeamReadStatus.intValue(dict["published_at"])
    }
}

/// Unified response payload from GET /team/search combining team stories and team transcripts.
struct TeamArchiveSearchResult: Equatable {
    let query: String
    let folderId: Int?
    let stories: [TeamArchiveStoryHit]
    let transcripts: [TeamTranscriptHit]
    let totalStories: Int
    let totalTranscripts: Int

    var isEmpty: Bool { stories.isEmpty && transcripts.isEmpty }

    init(query: String, folderId: Int? = nil, stories: [TeamArchiveStoryHit] = [],
         transcripts: [TeamTranscriptHit] = [], totalStories: Int? = nil, totalTranscripts: Int? = nil) {
        self.query = query
        self.folderId = folderId
        self.stories = stories
        self.transcripts = transcripts
        self.totalStories = max(0, totalStories ?? stories.count)
        self.totalTranscripts = max(0, totalTranscripts ?? transcripts.count)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["stories"] is [Any] || dict["transcripts"] is [Any] || dict["query"] is String else {
            return nil
        }
        let parsedStories = (dict["stories"] as? [Any] ?? []).compactMap(TeamArchiveStoryHit.init(json:))
        let parsedTranscripts = (dict["transcripts"] as? [Any] ?? []).compactMap(TeamTranscriptHit.init(json:))
        self.query = (dict["query"] as? String) ?? ""
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.stories = parsedStories
        self.transcripts = parsedTranscripts
        self.totalStories = max(0, TeamReadStatus.intValue(dict["total_stories"]) ?? parsedStories.count)
        self.totalTranscripts = max(0, TeamReadStatus.intValue(dict["total_transcripts"]) ?? parsedTranscripts.count)
    }
}

/// One shared saved search visible to teammates (GET /team/saved_searches, POST /team/saved_searches/save).
struct TeamSavedSearch: Equatable, Identifiable {
    let id: Int
    let name: String
    let query: String
    let folderId: Int?
    let folderTitle: String?
    let includeTranscripts: Bool
    let pinned: Bool
    let createdBy: String?
    let createdAt: Int?

    init(id: Int, name: String, query: String, folderId: Int? = nil, folderTitle: String? = nil,
         includeTranscripts: Bool = true, pinned: Bool = false, createdBy: String? = nil, createdAt: Int? = nil) {
        self.id = id
        self.name = name
        self.query = query
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.includeTranscripts = includeTranscripts
        self.pinned = pinned
        self.createdBy = createdBy
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty,
              let query = (dict["query"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !query.isEmpty else {
            return nil
        }
        self.id = id
        self.name = name
        self.query = query
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.includeTranscripts = (dict["include_transcripts"] as? NSNumber)?.boolValue ?? true
        self.pinned = (dict["pinned"] as? NSNumber)?.boolValue == true
        self.createdBy = (dict["created_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Editable draft for saving or updating a TeamSavedSearch.
struct TeamSavedSearchDraft: Equatable {
    var searchId: Int? = nil
    var name: String = ""
    var query: String = ""
    var folderId: Int? = nil
    var includeTranscripts: Bool = true
    var pinned: Bool = false

    init(searchId: Int? = nil, name: String = "", query: String = "", folderId: Int? = nil,
         includeTranscripts: Bool = true, pinned: Bool = false) {
        self.searchId = searchId
        self.name = name
        self.query = query
        self.folderId = folderId
        self.includeTranscripts = includeTranscripts
        self.pinned = pinned
    }

    init(savedSearch: TeamSavedSearch) {
        self.searchId = savedSearch.id
        self.name = savedSearch.name
        self.query = savedSearch.query
        self.folderId = savedSearch.folderId
        self.includeTranscripts = savedSearch.includeTranscripts
        self.pinned = savedSearch.pinned
    }
}

// MARK: - Models: Company, Person & Topic Entity Trackers

/// One company, person, or topic tracker across team feeds (GET /team/trackers, POST /team/trackers/save).
struct TeamEntityTracker: Equatable, Identifiable {
    let id: Int
    let name: String
    let kind: TeamEntityKind
    let aliases: [String]
    let notes: String
    let folderId: Int?
    let folderTitle: String?
    let enabled: Bool
    let createdBy: String?
    let createdAt: Int?
    let recentMatches: Int

    init(id: Int, name: String, kind: TeamEntityKind = .company, aliases: [String] = [], notes: String = "",
         folderId: Int? = nil, folderTitle: String? = nil, enabled: Bool = true, createdBy: String? = nil,
         createdAt: Int? = nil, recentMatches: Int = 0) {
        self.id = id
        self.name = name
        self.kind = kind
        self.aliases = aliases
        self.notes = notes
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.enabled = enabled
        self.createdBy = createdBy
        self.createdAt = createdAt
        self.recentMatches = max(0, recentMatches)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.name = name
        self.kind = TeamEntityKind(rawOrDefault: dict["kind"] as? String)
        self.aliases = (dict["aliases"] as? [Any] ?? []).compactMap {
            ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
        self.notes = (dict["notes"] as? String) ?? ""
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.createdBy = (dict["created_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
        self.recentMatches = max(0, TeamReadStatus.intValue(dict["recent_matches"]) ?? 0)
    }
}

/// Editable draft for creating or updating a TeamEntityTracker.
struct TeamEntityTrackerDraft: Equatable {
    var trackerId: Int? = nil
    var name: String = ""
    var kind: TeamEntityKind = .company
    var aliasesText: String = ""
    var notes: String = ""
    var folderId: Int? = nil
    var enabled: Bool = true

    var parsedAliases: [String] { TeamSearchAIRules.parseAliases(aliasesText) }

    init(trackerId: Int? = nil, name: String = "", kind: TeamEntityKind = .company, aliasesText: String = "",
         notes: String = "", folderId: Int? = nil, enabled: Bool = true) {
        self.trackerId = trackerId
        self.name = name
        self.kind = kind
        self.aliasesText = aliasesText
        self.notes = notes
        self.folderId = folderId
        self.enabled = enabled
    }

    init(tracker: TeamEntityTracker) {
        self.trackerId = tracker.id
        self.name = tracker.name
        self.kind = tracker.kind
        self.aliasesText = tracker.aliases.joined(separator: ", ")
        self.notes = tracker.notes
        self.folderId = tracker.folderId
        self.enabled = tracker.enabled
    }
}

/// One story matching a tracked entity (GET /team/trackers/matches).
struct TeamEntityMatch: Equatable, Identifiable {
    let storyHash: String
    let feedId: Int
    let feedTitle: String
    let title: String
    let permalink: String
    let matchedTerm: String
    let snippet: String
    let publishedAt: Int?

    var id: String { storyHash }

    init(storyHash: String, feedId: Int = 0, feedTitle: String = "", title: String, permalink: String = "",
         matchedTerm: String = "", snippet: String = "", publishedAt: Int? = nil) {
        self.storyHash = storyHash
        self.feedId = feedId
        self.feedTitle = feedTitle
        self.title = title
        self.permalink = permalink
        self.matchedTerm = matchedTerm
        self.snippet = snippet
        self.publishedAt = publishedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let storyHash = (dict["story_hash"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !storyHash.isEmpty else { return nil }
        self.storyHash = storyHash
        self.feedId = TeamReadStatus.intValue(dict["feed_id"]) ?? 0
        self.feedTitle = (dict["feed_title"] as? String) ?? ""
        self.title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? storyHash
        self.permalink = (dict["permalink"] as? String) ?? ""
        self.matchedTerm = (dict["matched_term"] as? String) ?? ""
        self.snippet = (dict["snippet"] as? String) ?? ""
        self.publishedAt = TeamReadStatus.intValue(dict["published_at"])
    }
}

/// Response wrapper for GET /team/trackers/matches.
struct TeamEntityMatchesResult: Equatable {
    let tracker: TeamEntityTracker
    let days: Int
    let matches: [TeamEntityMatch]
    let matchCount: Int

    init(tracker: TeamEntityTracker, days: Int, matches: [TeamEntityMatch], matchCount: Int? = nil) {
        self.tracker = tracker
        self.days = max(1, days)
        self.matches = matches
        self.matchCount = max(0, matchCount ?? matches.count)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let tracker = TeamEntityTracker(json: dict["tracker"]) else { return nil }
        let parsed = (dict["matches"] as? [Any] ?? []).compactMap(TeamEntityMatch.init(json:))
        self.tracker = tracker
        self.days = max(1, TeamReadStatus.intValue(dict["days"]) ?? 30)
        self.matches = parsed
        self.matchCount = max(0, TeamReadStatus.intValue(dict["match_count"]) ?? parsed.count)
    }
}

// MARK: - Models: Pooled AI & Listen Usage Breakdown

/// Snapshot of the team's AI credits inside TeamUsageAISummary.
struct TeamUsageAICredits: Equatable {
    let included: Int
    let used: Int
    let remaining: Int
    let isPaused: Bool

    init(included: Int = 0, used: Int = 0, remaining: Int = 0, isPaused: Bool = false) {
        self.included = max(0, included)
        self.used = max(0, used)
        self.remaining = max(0, remaining)
        self.isPaused = isPaused
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.included = max(0, TeamReadStatus.intValue(dict["included"]) ?? 0)
        self.used = max(0, TeamReadStatus.intValue(dict["used"]) ?? 0)
        self.remaining = max(0, TeamReadStatus.intValue(dict["remaining"]) ?? 0)
        self.isPaused = (dict["is_paused"] as? NSNumber)?.boolValue == true
    }
}

/// LLM usage broken down by feature inside TeamUsageAISummary.
struct TeamUsageFeatureRow: Equatable, Identifiable {
    let feature: String
    let calls: Int
    let tokens: Int
    let costUsd: Double

    var id: String { feature }

    init(feature: String, calls: Int = 0, tokens: Int = 0, costUsd: Double = 0) {
        self.feature = feature
        self.calls = max(0, calls)
        self.tokens = max(0, tokens)
        self.costUsd = max(0, costUsd)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let feature = (dict["feature"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !feature.isEmpty else { return nil }
        self.feature = feature
        self.calls = max(0, TeamReadStatus.intValue(dict["calls"]) ?? 0)
        self.tokens = max(0, TeamReadStatus.intValue(dict["tokens"]) ?? 0)
        self.costUsd = max(0, (dict["cost_usd"] as? NSNumber)?.doubleValue ?? 0)
    }
}

/// Per-teammate AI usage row inside TeamUsageAISummary.
struct TeamUsageAIMemberRow: Equatable, Identifiable {
    let userId: Int
    let username: String
    let askAIRequests: Int
    let askAIToday: Int
    let transcriptions: Int
    let transcriptionMinutes: Double
    let llmCalls: Int
    let tokens: Int
    let costUsd: Double
    let sharePct: Double

    var id: Int { userId }

    init(userId: Int, username: String, askAIRequests: Int = 0, askAIToday: Int = 0,
         transcriptions: Int = 0, transcriptionMinutes: Double = 0, llmCalls: Int = 0,
         tokens: Int = 0, costUsd: Double = 0, sharePct: Double = 0) {
        self.userId = userId
        self.username = username
        self.askAIRequests = max(0, askAIRequests)
        self.askAIToday = max(0, askAIToday)
        self.transcriptions = max(0, transcriptions)
        self.transcriptionMinutes = max(0, transcriptionMinutes)
        self.llmCalls = max(0, llmCalls)
        self.tokens = max(0, tokens)
        self.costUsd = max(0, costUsd)
        self.sharePct = max(0, min(100, sharePct))
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.userId = userId
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "user-\(userId)"
        self.askAIRequests = max(0, TeamReadStatus.intValue(dict["ask_ai_requests"]) ?? 0)
        self.askAIToday = max(0, TeamReadStatus.intValue(dict["ask_ai_today"]) ?? 0)
        self.transcriptions = max(0, TeamReadStatus.intValue(dict["transcriptions"]) ?? 0)
        self.transcriptionMinutes = max(0, (dict["transcription_minutes"] as? NSNumber)?.doubleValue ?? 0)
        self.llmCalls = max(0, TeamReadStatus.intValue(dict["llm_calls"]) ?? 0)
        self.tokens = max(0, TeamReadStatus.intValue(dict["tokens"]) ?? 0)
        self.costUsd = max(0, (dict["cost_usd"] as? NSNumber)?.doubleValue ?? 0)
        self.sharePct = max(0, min(100, (dict["share_pct"] as? NSNumber)?.doubleValue ?? 0))
    }
}

/// Pooled AI summary section of TeamUsageBreakdown.
struct TeamUsageAISummary: Equatable {
    let dailyLimit: Int
    let todayUsed: Int
    let windowRequests: Int
    let windowTranscriptions: Int
    let windowTokens: Int
    let windowCostUsd: Double
    let credits: TeamUsageAICredits
    let byFeature: [TeamUsageFeatureRow]
    let teammates: [TeamUsageAIMemberRow]

    var dailyUsedFraction: Double {
        guard dailyLimit > 0 else { return 0 }
        return min(1.0, max(0.0, Double(todayUsed) / Double(dailyLimit)))
    }

    init(dailyLimit: Int = 0, todayUsed: Int = 0, windowRequests: Int = 0, windowTranscriptions: Int = 0,
         windowTokens: Int = 0, windowCostUsd: Double = 0, credits: TeamUsageAICredits = TeamUsageAICredits(),
         byFeature: [TeamUsageFeatureRow] = [], teammates: [TeamUsageAIMemberRow] = []) {
        self.dailyLimit = max(0, dailyLimit)
        self.todayUsed = max(0, todayUsed)
        self.windowRequests = max(0, windowRequests)
        self.windowTranscriptions = max(0, windowTranscriptions)
        self.windowTokens = max(0, windowTokens)
        self.windowCostUsd = max(0, windowCostUsd)
        self.credits = credits
        self.byFeature = byFeature
        self.teammates = teammates
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.dailyLimit = max(0, TeamReadStatus.intValue(dict["daily_limit"]) ?? 0)
        self.todayUsed = max(0, TeamReadStatus.intValue(dict["today_used"]) ?? 0)
        self.windowRequests = max(0, TeamReadStatus.intValue(dict["window_requests"]) ?? 0)
        self.windowTranscriptions = max(0, TeamReadStatus.intValue(dict["window_transcriptions"]) ?? 0)
        self.windowTokens = max(0, TeamReadStatus.intValue(dict["window_tokens"]) ?? 0)
        self.windowCostUsd = max(0, (dict["window_cost_usd"] as? NSNumber)?.doubleValue ?? 0)
        self.credits = TeamUsageAICredits(json: dict["credits"])
        self.byFeature = (dict["by_feature"] as? [Any] ?? []).compactMap(TeamUsageFeatureRow.init(json:))
        self.teammates = (dict["teammates"] as? [Any] ?? []).compactMap(TeamUsageAIMemberRow.init(json:))
    }
}

/// Per-teammate Listen hours breakdown row inside TeamUsageListenSummary.
struct TeamUsageListenMemberRow: Equatable, Identifiable {
    let userId: Int
    let username: String
    let stories: Int
    let freshSeconds: Int
    let cachedSeconds: Int
    let totalSeconds: Int
    let totalLabel: String
    let freshLabel: String
    let weekFreshSeconds: Int
    let sharePct: Double

    var id: Int { userId }

    init(userId: Int, username: String, stories: Int = 0, freshSeconds: Int = 0, cachedSeconds: Int = 0,
         totalSeconds: Int? = nil, totalLabel: String? = nil, freshLabel: String? = nil,
         weekFreshSeconds: Int = 0, sharePct: Double = 0) {
        self.userId = userId
        self.username = username
        self.stories = max(0, stories)
        let fresh = max(0, freshSeconds)
        let cached = max(0, cachedSeconds)
        let total = max(0, totalSeconds ?? (fresh + cached))
        self.freshSeconds = fresh
        self.cachedSeconds = cached
        self.totalSeconds = total
        self.totalLabel = totalLabel ?? TeamSearchAIRules.formatDuration(total)
        self.freshLabel = freshLabel ?? TeamSearchAIRules.formatDuration(fresh)
        self.weekFreshSeconds = max(0, weekFreshSeconds)
        self.sharePct = max(0, min(100, sharePct))
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.userId = userId
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "user-\(userId)"
        self.stories = max(0, TeamReadStatus.intValue(dict["stories"]) ?? 0)
        let fresh = max(0, TeamReadStatus.intValue(dict["fresh_seconds"]) ?? 0)
        let cached = max(0, TeamReadStatus.intValue(dict["cached_seconds"]) ?? 0)
        let total = max(0, TeamReadStatus.intValue(dict["total_seconds"]) ?? (fresh + cached))
        self.freshSeconds = fresh
        self.cachedSeconds = cached
        self.totalSeconds = total
        let rawTotalLabel = (dict["total_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let rawFreshLabel = (dict["fresh_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.totalLabel = rawTotalLabel ?? TeamSearchAIRules.formatDuration(total)
        self.freshLabel = rawFreshLabel ?? TeamSearchAIRules.formatDuration(fresh)
        self.weekFreshSeconds = max(0, TeamReadStatus.intValue(dict["week_fresh_seconds"]) ?? 0)
        self.sharePct = max(0, min(100, (dict["share_pct"] as? NSNumber)?.doubleValue ?? 0))
    }
}

/// Pooled Listen hours summary section of TeamUsageBreakdown.
struct TeamUsageListenSummary: Equatable {
    let weeklyAllowanceSeconds: Int
    let weeklyAllowanceLabel: String
    let weeklyUsedSeconds: Int
    let weeklyUsedLabel: String
    let weeklyRemainingSeconds: Int
    let weeklyRemainingLabel: String
    let weeklyPct: Double
    let windowFreshSeconds: Int
    let windowCachedSeconds: Int
    let windowTotalLabel: String
    let teammates: [TeamUsageListenMemberRow]

    var weeklyUsedFraction: Double {
        min(1.0, max(0.0, weeklyPct / 100.0))
    }

    init(weeklyAllowanceSeconds: Int = 36000, weeklyAllowanceLabel: String? = nil,
         weeklyUsedSeconds: Int = 0, weeklyUsedLabel: String? = nil,
         weeklyRemainingSeconds: Int? = nil, weeklyRemainingLabel: String? = nil,
         weeklyPct: Double? = nil, windowFreshSeconds: Int = 0, windowCachedSeconds: Int = 0,
         windowTotalLabel: String? = nil, teammates: [TeamUsageListenMemberRow] = []) {
        let allow = max(0, weeklyAllowanceSeconds)
        let used = max(0, weeklyUsedSeconds)
        let rem = max(0, weeklyRemainingSeconds ?? max(0, allow - used))
        let fresh = max(0, windowFreshSeconds)
        let cached = max(0, windowCachedSeconds)
        self.weeklyAllowanceSeconds = allow
        self.weeklyAllowanceLabel = weeklyAllowanceLabel ?? TeamSearchAIRules.formatDuration(allow)
        self.weeklyUsedSeconds = used
        self.weeklyUsedLabel = weeklyUsedLabel ?? TeamSearchAIRules.formatDuration(used)
        self.weeklyRemainingSeconds = rem
        self.weeklyRemainingLabel = weeklyRemainingLabel ?? TeamSearchAIRules.formatDuration(rem)
        let computedPct = allow > 0 ? (100.0 * Double(min(used, allow)) / Double(allow)) : 0
        self.weeklyPct = max(0, min(100, weeklyPct ?? computedPct))
        self.windowFreshSeconds = fresh
        self.windowCachedSeconds = cached
        self.windowTotalLabel = windowTotalLabel ?? TeamSearchAIRules.formatDuration(fresh + cached)
        self.teammates = teammates
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        let allow = max(0, TeamReadStatus.intValue(dict["weekly_allowance_seconds"]) ?? 36000)
        let used = max(0, TeamReadStatus.intValue(dict["weekly_used_seconds"]) ?? 0)
        let rem = max(0, TeamReadStatus.intValue(dict["weekly_remaining_seconds"]) ?? max(0, allow - used))
        let fresh = max(0, TeamReadStatus.intValue(dict["window_fresh_seconds"]) ?? 0)
        let cached = max(0, TeamReadStatus.intValue(dict["window_cached_seconds"]) ?? 0)
        self.weeklyAllowanceSeconds = allow
        self.weeklyAllowanceLabel = (dict["weekly_allowance_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamSearchAIRules.formatDuration(allow)
        self.weeklyUsedSeconds = used
        self.weeklyUsedLabel = (dict["weekly_used_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamSearchAIRules.formatDuration(used)
        self.weeklyRemainingSeconds = rem
        self.weeklyRemainingLabel = (dict["weekly_remaining_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamSearchAIRules.formatDuration(rem)
        let fallbackPct = allow > 0 ? (100.0 * Double(min(used, allow)) / Double(allow)) : 0
        self.weeklyPct = max(0, min(100, (dict["weekly_pct"] as? NSNumber)?.doubleValue ?? fallbackPct))
        self.windowFreshSeconds = fresh
        self.windowCachedSeconds = cached
        self.windowTotalLabel = (dict["window_total_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamSearchAIRules.formatDuration(fresh + cached)
        self.teammates = (dict["teammates"] as? [Any] ?? []).compactMap(TeamUsageListenMemberRow.init(json:))
    }
}

/// Complete pooled AI & Listen usage breakdown returned by GET /team/usage.
struct TeamUsageBreakdown: Equatable {
    let days: Int
    let byokActive: Bool
    let byokProviders: [String]
    let ai: TeamUsageAISummary
    let listen: TeamUsageListenSummary

    init(days: Int = 30, byokActive: Bool = false, byokProviders: [String] = [],
         ai: TeamUsageAISummary = TeamUsageAISummary(), listen: TeamUsageListenSummary = TeamUsageListenSummary()) {
        self.days = max(1, min(90, days))
        self.byokActive = byokActive
        self.byokProviders = byokProviders
        self.ai = ai
        self.listen = listen
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["ai"] is [String: Any] || dict["listen"] is [String: Any] else { return nil }
        self.days = max(1, min(90, TeamReadStatus.intValue(dict["days"]) ?? 30))
        self.byokActive = (dict["byok_active"] as? NSNumber)?.boolValue == true
        self.byokProviders = (dict["byok_providers"] as? [Any] ?? []).compactMap {
            ($0 as? String).flatMap { $0.isEmpty ? nil : $0 }
        }
        self.ai = TeamUsageAISummary(json: dict["ai"])
        self.listen = TeamUsageListenSummary(json: dict["listen"])
    }
}

// MARK: - Models: Bring Your Own AI Key (BYOK)

/// Provider metadata item returned inside GET /team/ai/keys `providers`.
struct TeamAIKeyProviderInfo: Equatable, Identifiable {
    let provider: TeamAIKeyProvider
    let displayName: String
    let defaultModel: String

    var id: String { provider.rawValue }

    init(provider: TeamAIKeyProvider, displayName: String? = nil, defaultModel: String? = nil) {
        self.provider = provider
        self.displayName = displayName ?? provider.displayName
        self.defaultModel = defaultModel ?? provider.defaultModel
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let provider = TeamAIKeyProvider(normalized: dict["provider"] as? String) else { return nil }
        self.provider = provider
        self.displayName = (dict["display_name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? provider.displayName
        self.defaultModel = (dict["default_model"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? provider.defaultModel
    }
}

/// Write-only BYOK AI key metadata returned by GET /team/ai/keys, POST /team/ai/keys/{save,test}.
/// Plaintext API keys are never represented or stored here — only the server-masked `keyHint`.
struct TeamAIKeyInfo: Equatable, Identifiable {
    let id: Int
    let provider: TeamAIKeyProvider
    let providerName: String
    let keyHint: String
    let label: String
    let enabled: Bool
    let isDefault: Bool
    let lastTestedAt: Int?
    let lastTestOk: Bool?
    let lastTestError: String
    let updatedBy: String?
    let updatedAt: Int?

    init(id: Int, provider: TeamAIKeyProvider, providerName: String? = nil, keyHint: String,
         label: String = "", enabled: Bool = true, isDefault: Bool = false, lastTestedAt: Int? = nil,
         lastTestOk: Bool? = nil, lastTestError: String = "", updatedBy: String? = nil, updatedAt: Int? = nil) {
        self.id = id
        self.provider = provider
        self.providerName = providerName ?? provider.displayName
        self.keyHint = keyHint
        self.label = label
        self.enabled = enabled
        self.isDefault = isDefault
        self.lastTestedAt = lastTestedAt
        self.lastTestOk = lastTestOk
        self.lastTestError = lastTestError
        self.updatedBy = updatedBy
        self.updatedAt = updatedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let provider = TeamAIKeyProvider(normalized: dict["provider"] as? String) else { return nil }
        self.id = id
        self.provider = provider
        self.providerName = (dict["provider_name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? provider.displayName
        self.keyHint = (dict["key_hint"] as? String) ?? "••••"
        self.label = (dict["label"] as? String) ?? provider.displayName
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.isDefault = (dict["is_default"] as? NSNumber)?.boolValue == true
        self.lastTestedAt = TeamReadStatus.intValue(dict["last_tested_at"])
        if let rawOk = dict["last_test_ok"] as? NSNumber {
            self.lastTestOk = rawOk.boolValue
        } else {
            self.lastTestOk = nil
        }
        self.lastTestError = (dict["last_test_error"] as? String) ?? ""
        self.updatedBy = (dict["updated_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.updatedAt = TeamReadStatus.intValue(dict["updated_at"])
    }
}

/// Payload inside `ai_keys` from GET /team/ai/keys and POST /team/ai/keys/{save,delete,test}.
struct TeamAIKeysPayload: Equatable {
    let available: Bool
    let canEdit: Bool
    let providers: [TeamAIKeyProviderInfo]
    let keys: [TeamAIKeyInfo]

    func key(for provider: TeamAIKeyProvider) -> TeamAIKeyInfo? {
        keys.first { $0.provider == provider }
    }

    init(available: Bool = true, canEdit: Bool = true,
         providers: [TeamAIKeyProviderInfo]? = nil, keys: [TeamAIKeyInfo] = []) {
        self.available = available
        self.canEdit = canEdit
        self.providers = providers ?? TeamAIKeyProvider.allCases.map { TeamAIKeyProviderInfo(provider: $0) }
        self.keys = keys
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["keys"] is [Any] || dict["providers"] is [Any] || dict["available"] != nil else { return nil }
        self.available = (dict["available"] as? NSNumber)?.boolValue ?? true
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        let parsedProviders = (dict["providers"] as? [Any] ?? []).compactMap(TeamAIKeyProviderInfo.init(json:))
        self.providers = parsedProviders.isEmpty
            ? TeamAIKeyProvider.allCases.map { TeamAIKeyProviderInfo(provider: $0) }
            : parsedProviders
        self.keys = (dict["keys"] as? [Any] ?? []).compactMap(TeamAIKeyInfo.init(json:))
    }
}

// MARK: - Pure Rules, Validators, Parsers, Formatters & Request Builders

enum TeamSearchAIRules {
    static let maxPromptLength = 500
    static let maxPromptsPerFolder = 25
    static let maxQuestionLength = 1000
    static let allowedAskDays: [Int] = [7, 14, 30]
    static let allowedUsageDays: [Int] = [7, 30, 90]
    static let maxSavedSearchNameLength = 120
    static let maxSavedSearchQueryLength = 300
    static let maxEntityNameLength = 120
    static let maxEntityAliases = 20
    static let maxEntityAliasLength = 80
    static let maxEntityNotesLength = 1000
    static let minAIKeyLength = 12
    static let maxAIKeyLength = 512
    static let maxAIKeyLabelLength = 80

    /// All 20 translation languages mirrored from apps/team/folder_ask.py SUPPORTED_LANGUAGES.
    static let supportedLanguages: [TeamTranslationLanguage] = [
        TeamTranslationLanguage(code: "en", name: "English"),
        TeamTranslationLanguage(code: "es", name: "Spanish"),
        TeamTranslationLanguage(code: "fr", name: "French"),
        TeamTranslationLanguage(code: "de", name: "German"),
        TeamTranslationLanguage(code: "pt", name: "Portuguese"),
        TeamTranslationLanguage(code: "it", name: "Italian"),
        TeamTranslationLanguage(code: "ja", name: "Japanese"),
        TeamTranslationLanguage(code: "ko", name: "Korean"),
        TeamTranslationLanguage(code: "zh-Hans", name: "Chinese (Simplified)"),
        TeamTranslationLanguage(code: "zh-Hant", name: "Chinese (Traditional)"),
        TeamTranslationLanguage(code: "ar", name: "Arabic"),
        TeamTranslationLanguage(code: "ru", name: "Russian"),
        TeamTranslationLanguage(code: "hi", name: "Hindi"),
        TeamTranslationLanguage(code: "nl", name: "Dutch"),
        TeamTranslationLanguage(code: "sv", name: "Swedish"),
        TeamTranslationLanguage(code: "pl", name: "Polish"),
        TeamTranslationLanguage(code: "tr", name: "Turkish"),
        TeamTranslationLanguage(code: "uk", name: "Ukrainian"),
        TeamTranslationLanguage(code: "he", name: "Hebrew"),
        TeamTranslationLanguage(code: "id", name: "Indonesian"),
    ]

    private static let supportedLanguageMap: [String: String] = Dictionary(
        uniqueKeysWithValues: supportedLanguages.map { ($0.code, $0.name) }
    )

    private static let htmlBlockBreakRegex = try? NSRegularExpression(
        pattern: "<(?:br\\s*/?|/p|/div|/li|/h[1-6]|/tr|/blockquote)>",
        options: [.caseInsensitive]
    )
    private static let htmlBlockOpenRegex = try? NSRegularExpression(
        pattern: "<(?:p|div|h[1-6]|tr|td|th|blockquote|ul|ol)\\b[^>]*>",
        options: [.caseInsensitive]
    )
    private static let htmlListItemRegex = try? NSRegularExpression(
        pattern: "<li\\b[^>]*>",
        options: [.caseInsensitive]
    )
    private static let htmlTagRegex = try? NSRegularExpression(
        pattern: "<[^>]+>",
        options: []
    )
    private static let numericEntityRegex = try? NSRegularExpression(
        pattern: "&#(?:x([0-9a-fA-F]+)|(\\d+));",
        options: []
    )

    // MARK: Labels, Symbols & Privacy Notes

    static func languageName(for code: String) -> String {
        supportedLanguageMap[code] ?? code
    }

    static func promptFilterTypeLabel(_ type: TeamPromptFilterType) -> String {
        switch type {
        case .focus: return NBLocalization.text("Focus")
        case .hidden: return NBLocalization.text("Hide")
        }
    }

    static func entityKindLabel(_ kind: TeamEntityKind) -> String {
        switch kind {
        case .company: return NBLocalization.text("Company")
        case .person: return NBLocalization.text("Person")
        case .topic: return NBLocalization.text("Topic")
        }
    }

    static func entityKindSymbol(_ kind: TeamEntityKind) -> String {
        switch kind {
        case .company: return "building.2.fill"
        case .person: return "person.fill"
        case .topic: return "tag.fill"
        }
    }

    static func providerDisplayName(_ raw: String) -> String {
        TeamAIKeyProvider(normalized: raw)?.displayName ?? raw
    }

    static func featureDisplayName(_ feature: String) -> String {
        switch feature.lowercased() {
        case "team_ask": return NBLocalization.text("Folder Ask AI")
        case "team_translate": return NBLocalization.text("Story translation")
        case "team_briefing": return NBLocalization.text("Daily team briefing")
        case "team_digest": return NBLocalization.text("Email digest")
        case "ask_ai": return NBLocalization.text("Ask AI")
        case "story_summary", "summary": return NBLocalization.text("Story summary")
        case "classifier", "prompt_classifier": return NBLocalization.text("AI prompt filters")
        default:
            return feature.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }

    static var archiveSearchPrivacyNote: String {
        NBLocalization.text("Searches everything your team has received across visible team folders and transcripts. Private personal subscriptions are never included.")
    }

    static var byokPrivacyNote: String {
        NBLocalization.text("API keys are encrypted at rest and write-only. Once saved, the full key is never shown again or returned by the server — only a masked hint is kept.")
    }

    // MARK: Normalization & Validation

    static func collapseWhitespace(_ raw: String) -> String {
        raw.components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
    }

    /// Validate a shared AI prompt filter before POST /team/ai/prompts/save.
    static func validatePromptFilter(folderId: Int?, prompt: String,
                                     classifierType: TeamPromptFilterType) -> String? {
        guard folderId != nil else {
            return NBLocalization.text("Choose a team folder for this AI prompt filter.")
        }
        let clean = collapseWhitespace(prompt)
        if clean.isEmpty || clean.count > maxPromptLength {
            return NBLocalization.text("Write an AI prompt filter of up to 500 characters and choose Focus or Hide.")
        }
        return nil
    }

    /// Validate an Ask AI question before POST /team/ai/ask/run.
    static func validateAskQuestion(_ question: String) -> String? {
        let clean = collapseWhitespace(question)
        if clean.isEmpty || clean.count > maxQuestionLength {
            return NBLocalization.text("Ask a question of up to 1,000 characters.")
        }
        return nil
    }

    /// Validate a shared saved search before POST /team/saved_searches/save.
    static func validateSavedSearch(name: String, query: String) -> String? {
        let cleanName = collapseWhitespace(name)
        let cleanQuery = collapseWhitespace(query)
        if cleanName.isEmpty || cleanQuery.isEmpty {
            return NBLocalization.text("Give the saved search both a name and a search query.")
        }
        if cleanName.count > maxSavedSearchNameLength {
            return NBLocalization.text("Saved search names can be up to 120 characters.")
        }
        if cleanQuery.count > maxSavedSearchQueryLength {
            return NBLocalization.text("Saved search queries can be up to 300 characters.")
        }
        return nil
    }

    /// Validate an entity tracker before POST /team/trackers/save.
    static func validateEntityTracker(name: String, kind: TeamEntityKind, notes: String = "") -> String? {
        let cleanName = collapseWhitespace(name)
        if cleanName.isEmpty {
            return NBLocalization.text("Enter a company, person, or topic name to track.")
        }
        if cleanName.count > maxEntityNameLength {
            return NBLocalization.text("Tracker names can be up to 120 characters.")
        }
        if notes.trimmingCharacters(in: .whitespacesAndNewlines).count > maxEntityNotesLength {
            return NBLocalization.text("Tracker notes can be up to 1,000 characters.")
        }
        return nil
    }

    /// Parse comma/semicolon/newline-separated entity aliases, mirroring apps/team/search_trackers.py _parse_aliases.
    static func parseAliases(_ raw: String) -> [String] {
        let separators = CharacterSet(charactersIn: ",;\r\n")
        let parts = raw.components(separatedBy: separators)
        var seen: Set<String> = []
        var out: [String] = []
        for part in parts {
            let collapsed = collapseWhitespace(part)
            guard !collapsed.isEmpty else { continue }
            let clean = String(collapsed.prefix(maxEntityAliasLength))
            let key = clean.lowercased()
            if seen.insert(key).inserted {
                out.append(clean)
            }
            if out.count >= maxEntityAliases {
                break
            }
        }
        return out
    }

    /// Validate a write-only BYOK AI key before POST /team/ai/keys/save (mirrors apps/team/ai_keys.py save_ai_key).
    static func validateAIKey(provider: TeamAIKeyProvider, apiKey: String, isUpdatingExisting: Bool) -> String? {
        let trimmed = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            if isUpdatingExisting { return nil }
            return NBLocalization.text("Enter a valid API key for this provider.")
        }
        if trimmed.count < minAIKeyLength || trimmed.count > maxAIKeyLength {
            return NBLocalization.text("API keys must be between 12 and 512 characters with no spaces.")
        }
        if trimmed.rangeOfCharacter(from: .whitespacesAndNewlines) != nil {
            return NBLocalization.text("API keys must not contain spaces or line breaks.")
        }
        return nil
    }

    /// Mirrors apps/team/ai_keys.py mask_key_hint ("sk-ant...7890" or "••••").
    static func maskKeyHint(_ rawKey: String) -> String {
        let clean = rawKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard clean.count > 10 else { return "••••" }
        return "\(clean.prefix(6))...\(clean.suffix(4))"
    }

    // MARK: HTML-to-Plain Extractor

    /// Extract clean readable plain text from HTML (used for Ask AI answers and translated story bodies).
    static func extractPlainText(fromHTML raw: String, preserveParagraphs: Bool = false, maxChars: Int? = nil) -> String {
        guard !raw.isEmpty else { return "" }
        var work = raw
        if work.contains("<") {
            let fullRange = NSRange(work.startIndex..<work.endIndex, in: work)
            if let htmlListItemRegex {
                work = htmlListItemRegex.stringByReplacingMatches(
                    in: work,
                    range: fullRange,
                    withTemplate: preserveParagraphs ? "\n• " : " "
                )
            }
            if let htmlBlockBreakRegex {
                let range = NSRange(work.startIndex..<work.endIndex, in: work)
                work = htmlBlockBreakRegex.stringByReplacingMatches(
                    in: work,
                    range: range,
                    withTemplate: preserveParagraphs ? "\n\n" : " "
                )
            }
            if let htmlBlockOpenRegex {
                let range = NSRange(work.startIndex..<work.endIndex, in: work)
                work = htmlBlockOpenRegex.stringByReplacingMatches(in: work, range: range, withTemplate: " ")
            }
            if let htmlTagRegex {
                let range = NSRange(work.startIndex..<work.endIndex, in: work)
                work = htmlTagRegex.stringByReplacingMatches(in: work, range: range, withTemplate: "")
            }
        }
        work = unescapeHTMLEntities(work)

        let result: String
        if preserveParagraphs {
            let lines = work.components(separatedBy: .newlines)
                .map { collapseWhitespace($0) }
                .filter { !$0.isEmpty }
            result = lines.joined(separator: "\n\n")
        } else {
            result = collapseWhitespace(work)
        }

        if let maxChars, maxChars > 1, result.count > maxChars {
            let prefix = String(result.prefix(maxChars - 1)).trimmingCharacters(in: .whitespacesAndNewlines)
            return prefix + "…"
        }
        return result
    }

    private static func unescapeHTMLEntities(_ input: String) -> String {
        guard input.contains("&") else { return input }
        var out = input
        let named: [(String, String)] = [
            ("&nbsp;", " "),
            ("&quot;", "\""),
            ("&#39;", "'"),
            ("&apos;", "'"),
            ("&lt;", "<"),
            ("&gt;", ">"),
            ("&mdash;", "—"),
            ("&ndash;", "–"),
            ("&hellip;", "…"),
            ("&amp;", "&"),
        ]
        if let numericEntityRegex {
            let ns = out as NSString
            let matches = numericEntityRegex.matches(in: out, range: NSRange(location: 0, length: ns.length))
            for match in matches.reversed() {
                let hexRange = match.range(at: 1)
                let decRange = match.range(at: 2)
                var codePoint: UInt32?
                if hexRange.location != NSNotFound {
                    codePoint = UInt32(ns.substring(with: hexRange), radix: 16)
                } else if decRange.location != NSNotFound {
                    codePoint = UInt32(ns.substring(with: decRange), radix: 10)
                }
                if let cp = codePoint, let scalar = UnicodeScalar(cp),
                   let swiftRange = Range(match.range, in: out) {
                    out.replaceSubrange(swiftRange, with: String(scalar))
                }
            }
        }
        for (entity, replacement) in named {
            out = out.replacingOccurrences(of: entity, with: replacement)
        }
        return out
    }

    // MARK: Formatters (Duration, Tokens, USD, Percentage)

    private static let posixLocale = Locale(identifier: "en_US_POSIX")

    /// Mirrors apps/team/usage_breakdown.py _format_hours_minutes ("10h 0m", "40m", "0m").
    static func formatDuration(_ seconds: Int) -> String {
        let totalMins = Int((Double(max(0, seconds)) / 60.0).rounded())
        let hours = totalMins / 60
        let mins = totalMins % 60
        if hours > 0 {
            return "\(hours)h \(mins)m"
        }
        return "\(mins)m"
    }

    /// Compact human-readable token formatter ("0", "850", "1.3K", "2M").
    static func formatTokens(_ count: Int) -> String {
        let n = max(0, count)
        if n < 1_000 { return "\(n)" }
        if n < 1_000_000 {
            let formatted = String(format: "%.1f", locale: posixLocale, Double(n) / 1_000.0)
            return formatted.hasSuffix(".0") ? "\(formatted.dropLast(2))K" : "\(formatted)K"
        }
        let formatted = String(format: "%.1f", locale: posixLocale, Double(n) / 1_000_000.0)
        return formatted.hasSuffix(".0") ? "\(formatted.dropLast(2))M" : "\(formatted)M"
    }

    /// USD cost formatter preserving sub-cent micro-spend ("$0.00", "$0.0025", "$1.45").
    static func formatUSD(_ amount: Double) -> String {
        let clamped = max(0, amount)
        if clamped == 0 { return "$0.00" }
        if clamped < 0.01 {
            return String(format: "$%.4f", locale: posixLocale, clamped)
        }
        return String(format: "$%.2f", locale: posixLocale, clamped)
    }

    /// Percentage formatter ("0%", "66.7%", "100%").
    static func formatPercentage(_ pct: Double) -> String {
        let clamped = max(0, min(100, pct))
        let formatted = String(format: "%.1f", locale: posixLocale, clamped)
        if formatted.hasSuffix(".0") {
            return "\(formatted.dropLast(2))%"
        }
        return "\(formatted)%"
    }

    // MARK: Request Builders (All Step 22 Endpoints)

    static func promptFiltersListRequest(teamId: Int, folderId: Int? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/ai/prompts", parameters: params)
    }

    static func promptFilterSaveRequest(teamId: Int, folderId: Int, prompt: String,
                                        classifierType: TeamPromptFilterType = .focus,
                                        includeImages: Bool = false) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/prompts/save", parameters: [
            "team_id": String(teamId),
            "folder_id": String(folderId),
            "prompt": collapseWhitespace(prompt),
            "classifier_type": classifierType.rawValue,
            "include_images": includeImages ? "1" : "0",
        ])
    }

    static func promptFilterDeleteRequest(teamId: Int, filterId: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/prompts/delete", parameters: [
            "team_id": String(teamId),
            "filter_id": filterId.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
    }

    static func folderAskHistoryRequest(teamId: Int, folderId: Int? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/ai/ask", parameters: params)
    }

    static func folderAskRunRequest(teamId: Int, question: String, folderId: Int? = nil,
                                    days: Int = 7) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "question": collapseWhitespace(question),
            "days": String(max(1, min(30, days))),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/ai/ask/run", parameters: params)
    }

    static func folderAskDeleteRequest(teamId: Int, askId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/ask/delete", parameters: [
            "team_id": String(teamId),
            "ask_id": String(askId),
        ])
    }

    static func translateListRequest(teamId: Int, storyHash: String = "") -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        let hash = storyHash.trimmingCharacters(in: .whitespacesAndNewlines)
        if !hash.isEmpty { params["story_hash"] = hash }
        return TeamMenuRequest(path: "/team/ai/translate", parameters: params)
    }

    static func translateRunRequest(teamId: Int, storyHash: String, targetLanguage: String,
                                    feedId: Int? = nil, force: Bool = false) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "story_hash": storyHash.trimmingCharacters(in: .whitespacesAndNewlines),
            "target_language": targetLanguage.trimmingCharacters(in: .whitespacesAndNewlines),
            "force": force ? "1" : "0",
        ]
        if let feedId, feedId > 0 { params["feed_id"] = String(feedId) }
        return TeamMenuRequest(path: "/team/ai/translate/run", parameters: params)
    }

    static func archiveSearchRequest(teamId: Int, query: String, folderId: Int? = nil,
                                     days: Int? = nil, includeTranscripts: Bool = true,
                                     limit: Int = 40) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "q": collapseWhitespace(query),
            "include_transcripts": includeTranscripts ? "1" : "0",
            "limit": String(max(1, min(100, limit))),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        if let days, days > 0 { params["days"] = String(max(1, min(3650, days))) }
        return TeamMenuRequest(path: "/team/search", parameters: params)
    }

    static func savedSearchesListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/saved_searches", parameters: ["team_id": String(teamId)])
    }

    static func savedSearchSaveRequest(teamId: Int, draft: TeamSavedSearchDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": collapseWhitespace(draft.name),
            "query": collapseWhitespace(draft.query),
            "folder_id": draft.folderId.map(String.init) ?? "",
            "include_transcripts": draft.includeTranscripts ? "1" : "0",
            "pinned": draft.pinned ? "1" : "0",
        ]
        if let searchId = draft.searchId {
            params["search_id"] = String(searchId)
        }
        return TeamMenuRequest(path: "/team/saved_searches/save", parameters: params)
    }

    static func savedSearchDeleteRequest(teamId: Int, searchId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/saved_searches/delete", parameters: [
            "team_id": String(teamId),
            "search_id": String(searchId),
        ])
    }

    static func entityTrackersListRequest(teamId: Int, kind: TeamEntityKind? = nil,
                                          includeCounts: Bool = true) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "include_counts": includeCounts ? "1" : "0",
        ]
        if let kind { params["kind"] = kind.rawValue }
        return TeamMenuRequest(path: "/team/trackers", parameters: params)
    }

    static func entityTrackerSaveRequest(teamId: Int, draft: TeamEntityTrackerDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": collapseWhitespace(draft.name),
            "kind": draft.kind.rawValue,
            "aliases": draft.parsedAliases.joined(separator: ", "),
            "notes": draft.notes.trimmingCharacters(in: .whitespacesAndNewlines),
            "folder_id": draft.folderId.map(String.init) ?? "",
            "enabled": draft.enabled ? "1" : "0",
        ]
        if let trackerId = draft.trackerId {
            params["tracker_id"] = String(trackerId)
        }
        return TeamMenuRequest(path: "/team/trackers/save", parameters: params)
    }

    static func entityTrackerDeleteRequest(teamId: Int, trackerId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/trackers/delete", parameters: [
            "team_id": String(teamId),
            "tracker_id": String(trackerId),
        ])
    }

    static func entityTrackerMatchesRequest(teamId: Int, trackerId: Int, days: Int = 30) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/trackers/matches", parameters: [
            "team_id": String(teamId),
            "tracker_id": String(trackerId),
            "days": String(max(1, min(365, days))),
        ])
    }

    static func usageBreakdownRequest(teamId: Int, days: Int = 30) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/usage", parameters: [
            "team_id": String(teamId),
            "days": String(max(1, min(90, days))),
        ])
    }

    static func aiKeysListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/keys", parameters: ["team_id": String(teamId)])
    }

    /// Write-only BYOK save request: omits `api_key` when blank so updating metadata preserves the sealed server key.
    static func aiKeySaveRequest(teamId: Int, provider: TeamAIKeyProvider, apiKey: String = "",
                                 label: String? = nil, enabled: Bool = true,
                                 isDefault: Bool = false) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "provider": provider.rawValue,
            "enabled": enabled ? "1" : "0",
            "is_default": isDefault ? "1" : "0",
        ]
        let cleanKey = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanKey.isEmpty {
            params["api_key"] = cleanKey
        }
        if let label {
            params["label"] = collapseWhitespace(label)
        }
        return TeamMenuRequest(path: "/team/ai/keys/save", parameters: params)
    }

    static func aiKeyDeleteRequest(teamId: Int, provider: TeamAIKeyProvider) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/keys/delete", parameters: [
            "team_id": String(teamId),
            "provider": provider.rawValue,
        ])
    }

    static func aiKeyTestRequest(teamId: Int, provider: TeamAIKeyProvider) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/ai/keys/test", parameters: [
            "team_id": String(teamId),
            "provider": provider.rawValue,
        ])
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing all Step 22 Search & AI endpoints for one team (matching TeamSourcesModel).
@MainActor final class TeamSearchAIModel: ObservableObject {
    // Shared AI Prompt Filters
    @Published private(set) var promptFilters: [TeamPromptFilter] = []
    @Published private(set) var promptFiltersCanEdit = true
    @Published private(set) var promptFiltersLoading = false
    @Published private(set) var promptFiltersSaving = false
    @Published private(set) var promptFiltersError: String?
    @Published private(set) var promptFilterBusyIds: Set<String> = []

    // Ask AI Across a Team Folder
    @Published private(set) var askHistory: [TeamFolderAskEntry] = []
    @Published private(set) var latestAsk: TeamFolderAskEntry?
    @Published private(set) var askLoading = false
    @Published private(set) var asking = false
    @Published private(set) var askError: String?
    @Published private(set) var askBusyIds: Set<Int> = []

    // Team Story Translation
    @Published private(set) var translationLanguages: [TeamTranslationLanguage] = TeamSearchAIRules.supportedLanguages
    @Published private(set) var storyTranslations: [TeamStoryTranslation] = []
    @Published private(set) var activeTranslation: TeamStoryTranslation?
    @Published private(set) var translateLoading = false
    @Published private(set) var translating = false
    @Published private(set) var translateError: String?

    // Unified Team Archive Search & Shared Saved Searches
    @Published private(set) var searchResult: TeamArchiveSearchResult?
    @Published private(set) var searchLoading = false
    @Published private(set) var searchError: String?
    @Published private(set) var savedSearches: [TeamSavedSearch] = []
    @Published private(set) var savedSearchesLoading = false
    @Published private(set) var savedSearchSaving = false
    @Published private(set) var savedSearchesError: String?
    @Published private(set) var savedSearchBusyIds: Set<Int> = []

    // Company, Person & Topic Entity Trackers
    @Published private(set) var trackers: [TeamEntityTracker] = []
    @Published private(set) var trackersLoading = false
    @Published private(set) var trackerSaving = false
    @Published private(set) var trackersError: String?
    @Published private(set) var trackerBusyIds: Set<Int> = []
    @Published private(set) var trackerMatches: TeamEntityMatchesResult?
    @Published private(set) var trackerMatchesLoading = false
    @Published private(set) var trackerMatchesError: String?

    // Pooled AI & Listen Usage Breakdown
    @Published private(set) var usage: TeamUsageBreakdown?
    @Published private(set) var usageDays: Int = 30
    @Published private(set) var usageLoading = false
    @Published private(set) var usageError: String?

    // Bring Your Own AI Keys (BYOK)
    @Published private(set) var aiKeys: TeamAIKeysPayload?
    @Published private(set) var aiKeysLoading = false
    @Published private(set) var aiKeysSaving = false
    @Published private(set) var aiKeysError: String?
    @Published private(set) var aiKeyBusyProviders: Set<String> = []
    @Published private(set) var lastTestedKey: TeamAIKeyInfo?

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            self.teamId = teamId
            promptFilters = []
            promptFiltersCanEdit = true
            promptFiltersError = nil
            askHistory = []
            latestAsk = nil
            askError = nil
            translationLanguages = TeamSearchAIRules.supportedLanguages
            storyTranslations = []
            activeTranslation = nil
            translateError = nil
            searchResult = nil
            searchError = nil
            savedSearches = []
            savedSearchesError = nil
            trackers = []
            trackersError = nil
            trackerMatches = nil
            trackerMatchesError = nil
            usage = nil
            usageDays = 30
            usageError = nil
            aiKeys = nil
            aiKeysError = nil
            lastTestedKey = nil
        }
        loadSavedSearches(teamId: teamId)
        loadAskHistory(teamId: teamId)
        loadTrackers(teamId: teamId)
        loadPromptFilters(teamId: teamId)
        loadTranslations(teamId: teamId)
        loadUsage(teamId: teamId, days: usageDays)
        loadAIKeys(teamId: teamId)
    }

    // MARK: Shared AI Prompt Filters

    func loadPromptFilters(teamId: Int? = nil, folderId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        promptFiltersLoading = true
        promptFiltersError = nil
        let req = TeamSearchAIRules.promptFiltersListRequest(teamId: targetTeamId, folderId: folderId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.promptFiltersLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.promptFiltersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.promptFilters = (dict["filters"] as? [Any] ?? []).compactMap(TeamPromptFilter.init(json:))
            self.promptFiltersCanEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        }
    }

    func savePromptFilter(folderId: Int?, prompt: String, classifierType: TeamPromptFilterType = .focus,
                          includeImages: Bool = false, completion: ((TeamPromptFilter?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSearchAIRules.validatePromptFilter(
            folderId: folderId, prompt: prompt, classifierType: classifierType
        ) {
            promptFiltersError = err
            completion?(nil, err)
            return
        }
        guard let folderId else { return }
        promptFiltersSaving = true
        promptFiltersError = nil
        dialog?.showSaving()
        let req = TeamSearchAIRules.promptFilterSaveRequest(
            teamId: teamId, folderId: folderId, prompt: prompt,
            classifierType: classifierType, includeImages: includeImages
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.promptFiltersSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.promptFiltersError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["filters"] as? [Any] {
                self.promptFilters = list.compactMap(TeamPromptFilter.init(json:))
            }
            let saved = TeamPromptFilter(json: dict["filter"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Filter saved"))
            completion?(saved, nil)
        }
    }

    func deletePromptFilter(filterId: String, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        promptFilterBusyIds.insert(filterId)
        promptFiltersError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSearchAIRules.promptFilterDeleteRequest(teamId: teamId, filterId: filterId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.promptFilterBusyIds.remove(filterId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.promptFiltersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["filters"] as? [Any] {
                self.promptFilters = list.compactMap(TeamPromptFilter.init(json:))
            } else {
                self.promptFilters.removeAll { $0.id == filterId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    // MARK: Ask AI Across a Team Folder

    func loadAskHistory(teamId: Int? = nil, folderId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        askLoading = true
        askError = nil
        let req = TeamSearchAIRules.folderAskHistoryRequest(teamId: targetTeamId, folderId: folderId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.askLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.askError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.askHistory = (dict["history"] as? [Any] ?? []).compactMap(TeamFolderAskEntry.init(json:))
        }
    }

    func askFolder(question: String, folderId: Int? = nil, days: Int = 7,
                   completion: ((TeamFolderAskEntry?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSearchAIRules.validateAskQuestion(question) {
            askError = err
            completion?(nil, err)
            return
        }
        asking = true
        askError = nil
        dialog?.showSaving(NBLocalization.text("Asking AI..."))
        let req = TeamSearchAIRules.folderAskRunRequest(
            teamId: teamId, question: question, folderId: folderId, days: days
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.asking = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.askError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let entry = TeamFolderAskEntry(json: dict["ask"])
            if let entry {
                self.latestAsk = entry
            }
            if let list = dict["history"] as? [Any] {
                self.askHistory = list.compactMap(TeamFolderAskEntry.init(json:))
            } else if let entry {
                self.askHistory.removeAll { $0.id == entry.id }
                self.askHistory.insert(entry, at: 0)
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Answered"))
            completion?(entry, nil)
        }
    }

    func deleteAskEntry(askId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        askBusyIds.insert(askId)
        askError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSearchAIRules.folderAskDeleteRequest(teamId: teamId, askId: askId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.askBusyIds.remove(askId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.askError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["history"] as? [Any] {
                self.askHistory = list.compactMap(TeamFolderAskEntry.init(json:))
            } else {
                self.askHistory.removeAll { $0.id == askId }
            }
            if self.latestAsk?.id == askId {
                self.latestAsk = nil
            }
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    // MARK: Team Story Translation

    func loadTranslations(teamId: Int? = nil, storyHash: String = "") {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        translateLoading = true
        translateError = nil
        let req = TeamSearchAIRules.translateListRequest(teamId: targetTeamId, storyHash: storyHash)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.translateLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.translateError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            let langs = (dict["languages"] as? [Any] ?? []).compactMap(TeamTranslationLanguage.init(json:))
            if !langs.isEmpty {
                self.translationLanguages = langs
            }
            let list = (dict["translations"] as? [Any] ?? []).compactMap {
                TeamStoryTranslation(json: $0, cached: true)
            }
            self.storyTranslations = list
        }
    }

    func selectTranslation(_ translation: TeamStoryTranslation) {
        activeTranslation = translation
        translateError = nil
    }

    func translateStory(storyHash: String, targetLanguage: String, feedId: Int? = nil, force: Bool = false,
                        completion: ((TeamStoryTranslation?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        let cleanHash = storyHash.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanHash.isEmpty {
            let err = NBLocalization.text("Enter a team story hash to translate.")
            translateError = err
            completion?(nil, err)
            return
        }
        let cleanLang = targetLanguage.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanLang.isEmpty {
            let err = NBLocalization.text("Choose one of the supported languages for translation.")
            translateError = err
            completion?(nil, err)
            return
        }
        translating = true
        translateError = nil
        dialog?.showSaving(NBLocalization.text("Translating..."))
        let req = TeamSearchAIRules.translateRunRequest(
            teamId: teamId, storyHash: cleanHash, targetLanguage: cleanLang, feedId: feedId, force: force
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.translating = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.translateError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let cached = (dict["cached"] as? NSNumber)?.boolValue == true
            guard let translation = TeamStoryTranslation(json: dict["translation"], cached: cached) else {
                let err = NBLocalization.text("Translation could not be read.")
                self.translateError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.activeTranslation = translation
            self.storyTranslations.removeAll {
                $0.storyHash == translation.storyHash && $0.targetLanguage == translation.targetLanguage
            }
            self.storyTranslations.append(translation)
            self.storyTranslations.sort { $0.targetLanguage < $1.targetLanguage }
            if !cached {
                self.dialog?.markActivityStale()
            }
            self.dialog?.showStatus(cached ? NBLocalization.text("Loaded cached translation") : NBLocalization.text("Translated"))
            completion?(translation, nil)
        }
    }

    // MARK: Unified Team Archive Search & Shared Saved Searches

    func searchArchive(teamId: Int? = nil, query: String, folderId: Int? = nil, days: Int? = nil,
                       includeTranscripts: Bool = true, limit: Int = 40,
                       completion: ((TeamArchiveSearchResult?, String?) -> Void)? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let cleanQuery = TeamSearchAIRules.collapseWhitespace(query)
        if cleanQuery.isEmpty {
            searchResult = TeamArchiveSearchResult(query: "")
            searchError = nil
            completion?(searchResult, nil)
            return
        }
        searchLoading = true
        searchError = nil
        let req = TeamSearchAIRules.archiveSearchRequest(
            teamId: targetTeamId, query: cleanQuery, folderId: folderId,
            days: days, includeTranscripts: includeTranscripts, limit: limit
        )
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.searchLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamArchiveSearchResult(json: dict) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.searchError = err
                completion?(nil, err)
                return
            }
            self.searchResult = parsed
            completion?(parsed, nil)
        }
    }

    func loadSavedSearches(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        savedSearchesLoading = true
        savedSearchesError = nil
        let req = TeamSearchAIRules.savedSearchesListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.savedSearchesLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.savedSearchesError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.savedSearches = (dict["saved_searches"] as? [Any] ?? []).compactMap(TeamSavedSearch.init(json:))
        }
    }

    func saveSavedSearch(_ draft: TeamSavedSearchDraft,
                         completion: ((TeamSavedSearch?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSearchAIRules.validateSavedSearch(name: draft.name, query: draft.query) {
            savedSearchesError = err
            completion?(nil, err)
            return
        }
        savedSearchSaving = true
        savedSearchesError = nil
        dialog?.showSaving()
        let req = TeamSearchAIRules.savedSearchSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.savedSearchSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.savedSearchesError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["saved_searches"] as? [Any] {
                self.savedSearches = list.compactMap(TeamSavedSearch.init(json:))
            }
            let saved = TeamSavedSearch(json: dict["saved_search"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Search saved"))
            completion?(saved, nil)
        }
    }

    func deleteSavedSearch(searchId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        savedSearchBusyIds.insert(searchId)
        savedSearchesError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSearchAIRules.savedSearchDeleteRequest(teamId: teamId, searchId: searchId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.savedSearchBusyIds.remove(searchId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.savedSearchesError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["saved_searches"] as? [Any] {
                self.savedSearches = list.compactMap(TeamSavedSearch.init(json:))
            } else {
                self.savedSearches.removeAll { $0.id == searchId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    // MARK: Company, Person & Topic Entity Trackers

    func loadTrackers(teamId: Int? = nil, kind: TeamEntityKind? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        trackersLoading = true
        trackersError = nil
        let req = TeamSearchAIRules.entityTrackersListRequest(teamId: targetTeamId, kind: kind)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.trackersLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.trackersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.trackers = (dict["trackers"] as? [Any] ?? []).compactMap(TeamEntityTracker.init(json:))
        }
    }

    func saveTracker(_ draft: TeamEntityTrackerDraft,
                     completion: ((TeamEntityTracker?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSearchAIRules.validateEntityTracker(name: draft.name, kind: draft.kind, notes: draft.notes) {
            trackersError = err
            completion?(nil, err)
            return
        }
        if let trackerId = draft.trackerId { trackerBusyIds.insert(trackerId) }
        trackerSaving = true
        trackersError = nil
        dialog?.showSaving()
        let req = TeamSearchAIRules.entityTrackerSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let trackerId = draft.trackerId { self.trackerBusyIds.remove(trackerId) }
            self.trackerSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.trackersError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["trackers"] as? [Any] {
                self.trackers = list.compactMap(TeamEntityTracker.init(json:))
            }
            let saved = TeamEntityTracker(json: dict["tracker"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(saved, nil)
        }
    }

    func toggleTracker(_ tracker: TeamEntityTracker) {
        var draft = TeamEntityTrackerDraft(tracker: tracker)
        draft.enabled.toggle()
        saveTracker(draft)
    }

    func deleteTracker(trackerId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        trackerBusyIds.insert(trackerId)
        trackersError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSearchAIRules.entityTrackerDeleteRequest(teamId: teamId, trackerId: trackerId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.trackerBusyIds.remove(trackerId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.trackersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["trackers"] as? [Any] {
                self.trackers = list.compactMap(TeamEntityTracker.init(json:))
            } else {
                self.trackers.removeAll { $0.id == trackerId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    func loadTrackerMatches(teamId: Int? = nil, trackerId: Int, days: Int = 30,
                            completion: ((TeamEntityMatchesResult?, String?) -> Void)? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        trackerMatchesLoading = true
        trackerMatchesError = nil
        let req = TeamSearchAIRules.entityTrackerMatchesRequest(
            teamId: targetTeamId, trackerId: trackerId, days: days
        )
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.trackerMatchesLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamEntityMatchesResult(json: dict) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.trackerMatchesError = err
                completion?(nil, err)
                return
            }
            self.trackerMatches = parsed
            completion?(parsed, nil)
        }
    }

    // MARK: Pooled AI & Listen Usage Breakdown

    func loadUsage(teamId: Int? = nil, days: Int = 30) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let clampedDays = max(1, min(90, days))
        usageDays = clampedDays
        usageLoading = true
        usageError = nil
        let req = TeamSearchAIRules.usageBreakdownRequest(teamId: targetTeamId, days: clampedDays)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.usageLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamUsageBreakdown(json: dict["usage"]) else {
                self.usageError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.usage = parsed
        }
    }

    // MARK: Bring Your Own AI Key (BYOK)

    func loadAIKeys(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        aiKeysLoading = true
        aiKeysError = nil
        let req = TeamSearchAIRules.aiKeysListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.aiKeysLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamAIKeysPayload(json: dict["ai_keys"]) else {
                self.aiKeysError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.aiKeys = parsed
        }
    }

    func saveAIKey(provider: TeamAIKeyProvider, apiKey: String, label: String?, enabled: Bool = true,
                   isDefault: Bool = false, isUpdatingExisting: Bool = false,
                   completion: ((TeamAIKeyInfo?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSearchAIRules.validateAIKey(
            provider: provider, apiKey: apiKey, isUpdatingExisting: isUpdatingExisting
        ) {
            aiKeysError = err
            completion?(nil, err)
            return
        }
        aiKeysSaving = true
        aiKeyBusyProviders.insert(provider.rawValue)
        aiKeysError = nil
        dialog?.showSaving()
        let req = TeamSearchAIRules.aiKeySaveRequest(
            teamId: teamId, provider: provider, apiKey: apiKey,
            label: label, enabled: enabled, isDefault: isDefault
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.aiKeysSaving = false
            self.aiKeyBusyProviders.remove(provider.rawValue)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.aiKeysError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let payload = TeamAIKeysPayload(json: dict["ai_keys"]) {
                self.aiKeys = payload
            }
            let saved = TeamAIKeyInfo(json: dict["key"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("AI key saved"))
            completion?(saved, nil)
        }
    }

    func deleteAIKey(provider: TeamAIKeyProvider, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        aiKeyBusyProviders.insert(provider.rawValue)
        aiKeysError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSearchAIRules.aiKeyDeleteRequest(teamId: teamId, provider: provider)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.aiKeyBusyProviders.remove(provider.rawValue)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.aiKeysError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let payload = TeamAIKeysPayload(json: dict["ai_keys"]) {
                self.aiKeys = payload
            }
            if self.lastTestedKey?.provider == provider {
                self.lastTestedKey = nil
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("AI key removed"))
            completion?(nil)
        }
    }

    func testAIKey(provider: TeamAIKeyProvider, completion: ((TeamAIKeyInfo?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        aiKeyBusyProviders.insert(provider.rawValue)
        aiKeysError = nil
        dialog?.showSaving(NBLocalization.text("Testing key..."))
        let req = TeamSearchAIRules.aiKeyTestRequest(teamId: teamId, provider: provider)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.aiKeyBusyProviders.remove(provider.rawValue)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.aiKeysError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let payload = TeamAIKeysPayload(json: dict["ai_keys"]) {
                self.aiKeys = payload
            }
            let tested = TeamAIKeyInfo(json: dict["key"])
            self.lastTestedKey = tested
            if tested?.lastTestOk == true {
                self.dialog?.showStatus(NBLocalization.text("Key verified"))
            } else {
                self.dialog?.showStatus(NBLocalization.text("Key test failed"))
            }
            completion?(tested, nil)
        }
    }
}
