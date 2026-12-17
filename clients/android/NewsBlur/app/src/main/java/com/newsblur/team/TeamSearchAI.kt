package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/**
 * TeamSearchAI.kt: Step 22 (Search and AI, Section 16) Android models, defensive Gson parsers,
 * pure validation & formatting rules (TeamSearchAIRules), and request builders (TeamSearchAIRequests)
 * matching apps/team/prompt_filters.py, apps/team/folder_ask.py, apps/team/search_trackers.py,
 * apps/team/usage_breakdown.py, apps/team/ai_keys.py, and apps/team/views.py.
 * Rendered by TeamSearchAIViews.kt.
 */

// ===== 1. Shared AI Prompt Filters =====

data class TeamPromptFilter(
    @SerializedName("id") val id: String = "",
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("folder_key") val folderKey: String = "",
    @SerializedName("prompt") val prompt: String = "",
    @SerializedName("classifier_type") val classifierType: String = TeamSearchAIRules.CLASSIFIER_FOCUS,
    @SerializedName("include_images") val includeImages: Boolean = false,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    val isFocus: Boolean get() = classifierType == TeamSearchAIRules.CLASSIFIER_FOCUS
    val isHidden: Boolean get() = classifierType == TeamSearchAIRules.CLASSIFIER_HIDDEN

    companion object {
        fun fromJson(obj: JsonObject?): TeamPromptFilter? {
            if (obj == null) return null
            val id = obj.aiString("id") ?: return null
            val prompt = obj.aiString("prompt") ?: return null
            val type =
                obj.aiString("classifier_type")?.lowercase(Locale.US)?.takeIf {
                    it == TeamSearchAIRules.CLASSIFIER_FOCUS || it == TeamSearchAIRules.CLASSIFIER_HIDDEN
                } ?: TeamSearchAIRules.CLASSIFIER_FOCUS
            return TeamPromptFilter(
                id = id,
                folderId = obj.aiLong("folder_id") ?: 0L,
                folderTitle = obj.aiString("folder_title").orEmpty(),
                folderKey = obj.aiString("folder_key").orEmpty(),
                prompt = prompt,
                classifierType = type,
                includeImages = obj.aiBool("include_images", false),
                createdAt = obj.aiLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamPromptFilter? = fromJson(body?.get("filter") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamPromptFilter> =
            (body?.get("filters") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamPromptFiltersPayload(
    @SerializedName("filters") val filters: List<TeamPromptFilter> = emptyList(),
    @SerializedName("can_edit") val canEdit: Boolean = true,
) {
    companion object {
        fun from(body: JsonObject?): TeamPromptFiltersPayload? {
            if (body == null) return null
            if (!body.has("filters") && !body.has("can_edit")) return null
            return TeamPromptFiltersPayload(
                filters = TeamPromptFilter.listFrom(body),
                canEdit = body.aiBool("can_edit", true),
            )
        }
    }
}

// ===== 2. Ask AI Across a Team Folder =====

data class TeamAskCitation(
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("feed_title") val feedTitle: String = "",
    @SerializedName("permalink") val permalink: String = "",
    @SerializedName("published_at") val publishedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAskCitation? {
            if (obj == null) return null
            val title = obj.aiString("title") ?: obj.aiString("story_hash") ?: return null
            return TeamAskCitation(
                storyHash = obj.aiString("story_hash").orEmpty(),
                title = title,
                feedTitle = obj.aiString("feed_title").orEmpty(),
                permalink = obj.aiString("permalink").orEmpty(),
                publishedAt = obj.aiLong("published_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamAskCitation> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamFolderAskEntry(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("question") val question: String = "",
    @SerializedName("days") val days: Int = 7,
    @SerializedName("answer_html") val answerHtml: String = "",
    @SerializedName("answer_text") val answerText: String = "",
    @SerializedName("citations") val citations: List<TeamAskCitation> = emptyList(),
    @SerializedName("story_count") val storyCount: Int = 0,
    @SerializedName("model") val model: String = "",
    @SerializedName("used_byok") val usedByok: Boolean = false,
    @SerializedName("asked_by") val askedBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamFolderAskEntry? {
            if (obj == null) return null
            val id = obj.aiLong("id") ?: return null
            val question = obj.aiString("question") ?: return null
            return TeamFolderAskEntry(
                id = id,
                folderId = obj.aiLong("folder_id"),
                folderTitle = obj.aiString("folder_title").orEmpty(),
                question = question,
                days = (obj.aiInt("days") ?: 7).coerceIn(1, 30),
                answerHtml = obj.aiStringAllowEmpty("answer_html").orEmpty(),
                answerText = obj.aiStringAllowEmpty("answer_text").orEmpty(),
                citations = TeamAskCitation.listFrom(obj.get("citations") as? JsonArray),
                storyCount = (obj.aiInt("story_count") ?: 0).coerceAtLeast(0),
                model = obj.aiString("model").orEmpty(),
                usedByok = obj.aiBool("used_byok", false),
                askedBy = obj.aiString("asked_by"),
                createdAt = obj.aiLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamFolderAskEntry? = fromJson(body?.get("ask") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamFolderAskEntry> =
            (body?.get("history") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

// ===== 3. Team Story Translation =====

data class TeamTranslationLanguage(
    @SerializedName("code") val code: String = "",
    @SerializedName("name") val name: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTranslationLanguage? {
            if (obj == null) return null
            val code = obj.aiString("code") ?: return null
            val name = obj.aiString("name") ?: code
            return TeamTranslationLanguage(code = code, name = name)
        }

        fun listFrom(body: JsonObject?): List<TeamTranslationLanguage> =
            (body?.get("languages") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamStoryTranslation(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("target_language") val targetLanguage: String = "",
    @SerializedName("target_language_name") val targetLanguageName: String = "",
    @SerializedName("source_language") val sourceLanguage: String = "",
    @SerializedName("translated_title") val translatedTitle: String = "",
    @SerializedName("translated_html") val translatedHtml: String = "",
    @SerializedName("model") val model: String = "",
    @SerializedName("used_byok") val usedByok: Boolean = false,
    @SerializedName("translated_by") val translatedBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamStoryTranslation? {
            if (obj == null) return null
            val storyHash = obj.aiString("story_hash") ?: return null
            val targetLang = obj.aiString("target_language") ?: return null
            return TeamStoryTranslation(
                id = obj.aiLong("id") ?: 0L,
                storyHash = storyHash,
                feedId = obj.aiLong("feed_id") ?: 0L,
                targetLanguage = targetLang,
                targetLanguageName =
                    obj.aiString("target_language_name")
                        ?: TeamSearchAIRules.languageDisplayName(targetLang),
                sourceLanguage = obj.aiString("source_language").orEmpty(),
                translatedTitle = obj.aiStringAllowEmpty("translated_title").orEmpty(),
                translatedHtml = obj.aiStringAllowEmpty("translated_html").orEmpty(),
                model = obj.aiString("model").orEmpty(),
                usedByok = obj.aiBool("used_byok", false),
                translatedBy = obj.aiString("translated_by"),
                createdAt = obj.aiLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamStoryTranslation? = fromJson(body?.get("translation") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamStoryTranslation> =
            (body?.get("translations") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamStoryTranslationListPayload(
    val languages: List<TeamTranslationLanguage>,
    val translations: List<TeamStoryTranslation>,
) {
    companion object {
        fun from(body: JsonObject?): TeamStoryTranslationListPayload? {
            if (body == null) return null
            if (!body.has("languages") && !body.has("translations")) return null
            val langs = TeamTranslationLanguage.listFrom(body).ifEmpty { TeamSearchAIRules.DEFAULT_LANGUAGES }
            return TeamStoryTranslationListPayload(
                languages = langs,
                translations = TeamStoryTranslation.listFrom(body),
            )
        }
    }
}

data class TeamStoryTranslationRunResult(
    val translation: TeamStoryTranslation,
    val cached: Boolean,
) {
    companion object {
        fun from(body: JsonObject?): TeamStoryTranslationRunResult? {
            val tr = TeamStoryTranslation.fromBody(body) ?: return null
            return TeamStoryTranslationRunResult(
                translation = tr,
                cached = body?.aiBool("cached", false) ?: false,
            )
        }
    }
}

// ===== 4. Unified Team Archive Search & Shared Saved Searches =====

data class TeamArchiveStoryHit(
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_title") val feedTitle: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("permalink") val permalink: String = "",
    @SerializedName("author") val author: String = "",
    @SerializedName("snippet") val snippet: String = "",
    @SerializedName("published_at") val publishedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamArchiveStoryHit? {
            if (obj == null) return null
            val hash = obj.aiString("story_hash") ?: return null
            return TeamArchiveStoryHit(
                storyHash = hash,
                feedId = obj.aiLong("feed_id") ?: 0L,
                feedTitle = obj.aiString("feed_title").orEmpty(),
                title = obj.aiString("title") ?: hash,
                permalink = obj.aiString("permalink").orEmpty(),
                author = obj.aiString("author").orEmpty(),
                snippet = obj.aiStringAllowEmpty("snippet").orEmpty(),
                publishedAt = obj.aiLong("published_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamArchiveStoryHit> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamArchiveSearchPayload(
    @SerializedName("query") val query: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("stories") val stories: List<TeamArchiveStoryHit> = emptyList(),
    @SerializedName("transcripts") val transcripts: List<TeamStoryTranscript> = emptyList(),
    @SerializedName("total_stories") val totalStories: Int = 0,
    @SerializedName("total_transcripts") val totalTranscripts: Int = 0,
) {
    val totalHits: Int get() = totalStories + totalTranscripts

    companion object {
        fun from(body: JsonObject?): TeamArchiveSearchPayload? {
            if (body == null) return null
            if (!body.has("stories") && !body.has("transcripts") && !body.has("query")) return null
            val stories = TeamArchiveStoryHit.listFrom(body.get("stories") as? JsonArray)
            val transcripts =
                (body.get("transcripts") as? JsonArray)
                    ?.mapNotNull { TeamStoryTranscript.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamArchiveSearchPayload(
                query = body.aiStringAllowEmpty("query").orEmpty(),
                folderId = body.aiLong("folder_id"),
                stories = stories,
                transcripts = transcripts,
                totalStories = (body.aiInt("total_stories") ?: stories.size).coerceAtLeast(0),
                totalTranscripts = (body.aiInt("total_transcripts") ?: transcripts.size).coerceAtLeast(0),
            )
        }
    }
}

data class TeamSavedSearch(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("query") val query: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("include_transcripts") val includeTranscripts: Boolean = true,
    @SerializedName("pinned") val pinned: Boolean = false,
    @SerializedName("created_by") val createdBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    fun toDraft(): TeamSavedSearchDraft =
        TeamSavedSearchDraft(
            searchId = id.takeIf { it > 0L },
            name = name,
            query = query,
            folderId = folderId,
            includeTranscripts = includeTranscripts,
            pinned = pinned,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamSavedSearch? {
            if (obj == null) return null
            val id = obj.aiLong("id") ?: return null
            val name = obj.aiString("name") ?: return null
            val query = obj.aiString("query") ?: return null
            return TeamSavedSearch(
                id = id,
                name = name,
                query = query,
                folderId = obj.aiLong("folder_id"),
                folderTitle = obj.aiString("folder_title"),
                includeTranscripts = obj.aiBool("include_transcripts", true),
                pinned = obj.aiBool("pinned", false),
                createdBy = obj.aiString("created_by"),
                createdAt = obj.aiLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamSavedSearch? = fromJson(body?.get("saved_search") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamSavedSearch> =
            (body?.get("saved_searches") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamSavedSearchDraft(
    val searchId: Long? = null,
    val name: String = "",
    val query: String = "",
    val folderId: Long? = null,
    val includeTranscripts: Boolean = true,
    val pinned: Boolean = false,
)

// ===== 5. Company, Person & Topic Entity Trackers =====

data class TeamEntityTracker(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("kind") val kind: String = TeamSearchAIRules.ENTITY_COMPANY,
    @SerializedName("aliases") val aliases: List<String> = emptyList(),
    @SerializedName("notes") val notes: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("created_by") val createdBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
    @SerializedName("recent_matches") val recentMatches: Int = 0,
) {
    fun toDraft(): TeamEntityTrackerDraft =
        TeamEntityTrackerDraft(
            trackerId = id.takeIf { it > 0L },
            name = name,
            kind = kind,
            aliasesText = aliases.joinToString(", "),
            notes = notes,
            folderId = folderId,
            enabled = enabled,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamEntityTracker? {
            if (obj == null) return null
            val id = obj.aiLong("id") ?: return null
            val name = obj.aiString("name") ?: return null
            val kind =
                obj.aiString("kind")?.lowercase(Locale.US)?.takeIf { it in TeamSearchAIRules.ENTITY_KINDS }
                    ?: TeamSearchAIRules.ENTITY_COMPANY
            return TeamEntityTracker(
                id = id,
                name = name,
                kind = kind,
                aliases = obj.aiStrings("aliases"),
                notes = obj.aiStringAllowEmpty("notes").orEmpty(),
                folderId = obj.aiLong("folder_id"),
                folderTitle = obj.aiString("folder_title"),
                enabled = obj.aiBool("enabled", true),
                createdBy = obj.aiString("created_by"),
                createdAt = obj.aiLong("created_at"),
                recentMatches = (obj.aiInt("recent_matches") ?: 0).coerceAtLeast(0),
            )
        }

        fun fromBody(body: JsonObject?): TeamEntityTracker? = fromJson(body?.get("tracker") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamEntityTracker> =
            (body?.get("trackers") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamEntityTrackerDraft(
    val trackerId: Long? = null,
    val name: String = "",
    val kind: String = TeamSearchAIRules.ENTITY_COMPANY,
    val aliasesText: String = "",
    val notes: String = "",
    val folderId: Long? = null,
    val enabled: Boolean = true,
)

data class TeamEntityMatch(
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_title") val feedTitle: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("permalink") val permalink: String = "",
    @SerializedName("matched_term") val matchedTerm: String = "",
    @SerializedName("snippet") val snippet: String = "",
    @SerializedName("published_at") val publishedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamEntityMatch? {
            if (obj == null) return null
            val hash = obj.aiString("story_hash") ?: return null
            return TeamEntityMatch(
                storyHash = hash,
                feedId = obj.aiLong("feed_id") ?: 0L,
                feedTitle = obj.aiString("feed_title").orEmpty(),
                title = obj.aiString("title") ?: hash,
                permalink = obj.aiString("permalink").orEmpty(),
                matchedTerm = obj.aiString("matched_term").orEmpty(),
                snippet = obj.aiStringAllowEmpty("snippet").orEmpty(),
                publishedAt = obj.aiLong("published_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamEntityMatch> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamEntityMatchesPayload(
    @SerializedName("tracker") val tracker: TeamEntityTracker,
    @SerializedName("days") val days: Int = 30,
    @SerializedName("matches") val matches: List<TeamEntityMatch> = emptyList(),
    @SerializedName("match_count") val matchCount: Int = 0,
) {
    companion object {
        fun from(body: JsonObject?): TeamEntityMatchesPayload? {
            val tracker = TeamEntityTracker.fromJson(body?.get("tracker") as? JsonObject) ?: return null
            val matches = TeamEntityMatch.listFrom(body?.get("matches") as? JsonArray)
            return TeamEntityMatchesPayload(
                tracker = tracker,
                days = (body?.aiInt("days") ?: 30).coerceIn(1, 365),
                matches = matches,
                matchCount = (body?.aiInt("match_count") ?: matches.size).coerceAtLeast(0),
            )
        }
    }
}

// ===== 6. Pooled AI & Listen Usage Breakdown =====

data class TeamAiCreditsSummary(
    @SerializedName("included") val included: Int = 0,
    @SerializedName("used") val used: Int = 0,
    @SerializedName("remaining") val remaining: Int = 0,
    @SerializedName("is_paused") val isPaused: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAiCreditsSummary {
            if (obj == null) return TeamAiCreditsSummary()
            return TeamAiCreditsSummary(
                included = (obj.aiInt("included") ?: 0).coerceAtLeast(0),
                used = (obj.aiInt("used") ?: 0).coerceAtLeast(0),
                remaining = (obj.aiInt("remaining") ?: 0).coerceAtLeast(0),
                isPaused = obj.aiBool("is_paused", false),
            )
        }
    }
}

data class TeamAiFeatureUsage(
    @SerializedName("feature") val feature: String = "",
    @SerializedName("calls") val calls: Int = 0,
    @SerializedName("tokens") val tokens: Long = 0L,
    @SerializedName("cost_usd") val costUsd: Double = 0.0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAiFeatureUsage? {
            if (obj == null) return null
            val feature = obj.aiString("feature") ?: return null
            return TeamAiFeatureUsage(
                feature = feature,
                calls = (obj.aiInt("calls") ?: 0).coerceAtLeast(0),
                tokens = (obj.aiLong("tokens") ?: 0L).coerceAtLeast(0L),
                costUsd = (obj.aiDouble("cost_usd") ?: 0.0).coerceAtLeast(0.0),
            )
        }
    }
}

data class TeamAiTeammateUsage(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("ask_ai_requests") val askAiRequests: Int = 0,
    @SerializedName("ask_ai_today") val askAiToday: Int = 0,
    @SerializedName("transcriptions") val transcriptions: Int = 0,
    @SerializedName("transcription_minutes") val transcriptionMinutes: Double = 0.0,
    @SerializedName("llm_calls") val llmCalls: Int = 0,
    @SerializedName("tokens") val tokens: Long = 0L,
    @SerializedName("cost_usd") val costUsd: Double = 0.0,
    @SerializedName("share_pct") val sharePct: Double = 0.0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAiTeammateUsage? {
            if (obj == null) return null
            val uid = obj.aiLong("user_id") ?: return null
            return TeamAiTeammateUsage(
                userId = uid,
                username = obj.aiString("username") ?: "user-$uid",
                askAiRequests = (obj.aiInt("ask_ai_requests") ?: 0).coerceAtLeast(0),
                askAiToday = (obj.aiInt("ask_ai_today") ?: 0).coerceAtLeast(0),
                transcriptions = (obj.aiInt("transcriptions") ?: 0).coerceAtLeast(0),
                transcriptionMinutes = (obj.aiDouble("transcription_minutes") ?: 0.0).coerceAtLeast(0.0),
                llmCalls = (obj.aiInt("llm_calls") ?: 0).coerceAtLeast(0),
                tokens = (obj.aiLong("tokens") ?: 0L).coerceAtLeast(0L),
                costUsd = (obj.aiDouble("cost_usd") ?: 0.0).coerceAtLeast(0.0),
                sharePct = (obj.aiDouble("share_pct") ?: 0.0).coerceIn(0.0, 100.0),
            )
        }
    }
}

data class TeamAiUsageSection(
    @SerializedName("daily_limit") val dailyLimit: Int = 0,
    @SerializedName("today_used") val todayUsed: Int = 0,
    @SerializedName("window_requests") val windowRequests: Int = 0,
    @SerializedName("window_transcriptions") val windowTranscriptions: Int = 0,
    @SerializedName("window_tokens") val windowTokens: Long = 0L,
    @SerializedName("window_cost_usd") val windowCostUsd: Double = 0.0,
    @SerializedName("credits") val credits: TeamAiCreditsSummary = TeamAiCreditsSummary(),
    @SerializedName("by_feature") val byFeature: List<TeamAiFeatureUsage> = emptyList(),
    @SerializedName("teammates") val teammates: List<TeamAiTeammateUsage> = emptyList(),
) {
    val dailyPct: Double
        get() =
            if (dailyLimit > 0) {
                (100.0 * todayUsed.coerceAtMost(dailyLimit) / dailyLimit).coerceIn(0.0, 100.0)
            } else {
                0.0
            }

    companion object {
        fun fromJson(obj: JsonObject?): TeamAiUsageSection {
            if (obj == null) return TeamAiUsageSection()
            return TeamAiUsageSection(
                dailyLimit = (obj.aiInt("daily_limit") ?: 0).coerceAtLeast(0),
                todayUsed = (obj.aiInt("today_used") ?: 0).coerceAtLeast(0),
                windowRequests = (obj.aiInt("window_requests") ?: 0).coerceAtLeast(0),
                windowTranscriptions = (obj.aiInt("window_transcriptions") ?: 0).coerceAtLeast(0),
                windowTokens = (obj.aiLong("window_tokens") ?: 0L).coerceAtLeast(0L),
                windowCostUsd = (obj.aiDouble("window_cost_usd") ?: 0.0).coerceAtLeast(0.0),
                credits = TeamAiCreditsSummary.fromJson(obj.get("credits") as? JsonObject),
                byFeature =
                    (obj.get("by_feature") as? JsonArray)
                        ?.mapNotNull { TeamAiFeatureUsage.fromJson(it as? JsonObject) }
                        .orEmpty(),
                teammates =
                    (obj.get("teammates") as? JsonArray)
                        ?.mapNotNull { TeamAiTeammateUsage.fromJson(it as? JsonObject) }
                        .orEmpty(),
            )
        }
    }
}

data class TeamListenTeammateUsage(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("stories") val stories: Int = 0,
    @SerializedName("fresh_seconds") val freshSeconds: Int = 0,
    @SerializedName("cached_seconds") val cachedSeconds: Int = 0,
    @SerializedName("total_seconds") val totalSeconds: Int = 0,
    @SerializedName("total_label") val totalLabel: String = "0m",
    @SerializedName("fresh_label") val freshLabel: String = "0m",
    @SerializedName("week_fresh_seconds") val weekFreshSeconds: Int = 0,
    @SerializedName("share_pct") val sharePct: Double = 0.0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamListenTeammateUsage? {
            if (obj == null) return null
            val uid = obj.aiLong("user_id") ?: return null
            val fresh = (obj.aiInt("fresh_seconds") ?: 0).coerceAtLeast(0)
            val cached = (obj.aiInt("cached_seconds") ?: 0).coerceAtLeast(0)
            val total = (obj.aiInt("total_seconds") ?: (fresh + cached)).coerceAtLeast(0)
            return TeamListenTeammateUsage(
                userId = uid,
                username = obj.aiString("username") ?: "user-$uid",
                stories = (obj.aiInt("stories") ?: 0).coerceAtLeast(0),
                freshSeconds = fresh,
                cachedSeconds = cached,
                totalSeconds = total,
                totalLabel = obj.aiString("total_label") ?: TeamSearchAIRules.formatHoursMinutes(total),
                freshLabel = obj.aiString("fresh_label") ?: TeamSearchAIRules.formatHoursMinutes(fresh),
                weekFreshSeconds = (obj.aiInt("week_fresh_seconds") ?: 0).coerceAtLeast(0),
                sharePct = (obj.aiDouble("share_pct") ?: 0.0).coerceIn(0.0, 100.0),
            )
        }
    }
}

data class TeamListenUsageSection(
    @SerializedName("weekly_allowance_seconds") val weeklyAllowanceSeconds: Int = 36000,
    @SerializedName("weekly_allowance_label") val weeklyAllowanceLabel: String = "10h 0m",
    @SerializedName("weekly_used_seconds") val weeklyUsedSeconds: Int = 0,
    @SerializedName("weekly_used_label") val weeklyUsedLabel: String = "0m",
    @SerializedName("weekly_remaining_seconds") val weeklyRemainingSeconds: Int = 36000,
    @SerializedName("weekly_remaining_label") val weeklyRemainingLabel: String = "10h 0m",
    @SerializedName("weekly_pct") val weeklyPct: Double = 0.0,
    @SerializedName("window_fresh_seconds") val windowFreshSeconds: Int = 0,
    @SerializedName("window_cached_seconds") val windowCachedSeconds: Int = 0,
    @SerializedName("window_total_label") val windowTotalLabel: String = "0m",
    @SerializedName("teammates") val teammates: List<TeamListenTeammateUsage> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamListenUsageSection {
            if (obj == null) return TeamListenUsageSection()
            val allowance = (obj.aiInt("weekly_allowance_seconds") ?: 36000).coerceAtLeast(0)
            val used = (obj.aiInt("weekly_used_seconds") ?: 0).coerceAtLeast(0)
            val remaining = (obj.aiInt("weekly_remaining_seconds") ?: (allowance - used).coerceAtLeast(0)).coerceAtLeast(0)
            val fresh = (obj.aiInt("window_fresh_seconds") ?: 0).coerceAtLeast(0)
            val cached = (obj.aiInt("window_cached_seconds") ?: 0).coerceAtLeast(0)
            val computedPct =
                if (allowance > 0) {
                    (100.0 * used.coerceAtMost(allowance) / allowance).coerceIn(0.0, 100.0)
                } else {
                    0.0
                }
            return TeamListenUsageSection(
                weeklyAllowanceSeconds = allowance,
                weeklyAllowanceLabel =
                    obj.aiString("weekly_allowance_label") ?: TeamSearchAIRules.formatHoursMinutes(allowance),
                weeklyUsedSeconds = used,
                weeklyUsedLabel = obj.aiString("weekly_used_label") ?: TeamSearchAIRules.formatHoursMinutes(used),
                weeklyRemainingSeconds = remaining,
                weeklyRemainingLabel =
                    obj.aiString("weekly_remaining_label") ?: TeamSearchAIRules.formatHoursMinutes(remaining),
                weeklyPct = (obj.aiDouble("weekly_pct") ?: computedPct).coerceIn(0.0, 100.0),
                windowFreshSeconds = fresh,
                windowCachedSeconds = cached,
                windowTotalLabel =
                    obj.aiString("window_total_label") ?: TeamSearchAIRules.formatHoursMinutes(fresh + cached),
                teammates =
                    (obj.get("teammates") as? JsonArray)
                        ?.mapNotNull { TeamListenTeammateUsage.fromJson(it as? JsonObject) }
                        .orEmpty(),
            )
        }
    }
}

data class TeamUsageBreakdown(
    @SerializedName("days") val days: Int = 30,
    @SerializedName("byok_active") val byokActive: Boolean = false,
    @SerializedName("byok_providers") val byokProviders: List<String> = emptyList(),
    @SerializedName("ai") val ai: TeamAiUsageSection = TeamAiUsageSection(),
    @SerializedName("listen") val listen: TeamListenUsageSection = TeamListenUsageSection(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamUsageBreakdown? {
            if (obj == null) return null
            if (!obj.has("ai") && !obj.has("listen") && !obj.has("days")) return null
            return TeamUsageBreakdown(
                days = (obj.aiInt("days") ?: 30).coerceIn(1, 90),
                byokActive = obj.aiBool("byok_active", false),
                byokProviders = obj.aiStrings("byok_providers"),
                ai = TeamAiUsageSection.fromJson(obj.get("ai") as? JsonObject),
                listen = TeamListenUsageSection.fromJson(obj.get("listen") as? JsonObject),
            )
        }

        fun fromBody(body: JsonObject?): TeamUsageBreakdown? = fromJson(body?.get("usage") as? JsonObject)
    }
}

// ===== 7. Bring Your Own AI Key (BYOK) =====

data class TeamAIKeyProvider(
    @SerializedName("provider") val provider: String = "",
    @SerializedName("display_name") val displayName: String = "",
    @SerializedName("default_model") val defaultModel: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAIKeyProvider? {
            if (obj == null) return null
            val provider = obj.aiString("provider")?.lowercase(Locale.US) ?: return null
            return TeamAIKeyProvider(
                provider = provider,
                displayName = obj.aiString("display_name") ?: TeamSearchAIRules.providerFallbackName(provider),
                defaultModel = obj.aiString("default_model").orEmpty(),
            )
        }
    }
}

/**
 * Write-only BYOK metadata returned by GET/POST /team/ai/keys*. Plaintext API keys are never stored
 * in this model or returned by the server — only the masked [keyHint].
 */
data class TeamAIKey(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("provider") val provider: String = "",
    @SerializedName("provider_name") val providerName: String = "",
    @SerializedName("key_hint") val keyHint: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("is_default") val isDefault: Boolean = false,
    @SerializedName("last_tested_at") val lastTestedAt: Long? = null,
    @SerializedName("last_test_ok") val lastTestOk: Boolean? = null,
    @SerializedName("last_test_error") val lastTestError: String = "",
    @SerializedName("updated_by") val updatedBy: String? = null,
    @SerializedName("updated_at") val updatedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAIKey? {
            if (obj == null) return null
            val provider = obj.aiString("provider")?.lowercase(Locale.US) ?: return null
            return TeamAIKey(
                id = obj.aiLong("id") ?: 0L,
                provider = provider,
                providerName = obj.aiString("provider_name") ?: TeamSearchAIRules.providerFallbackName(provider),
                keyHint = obj.aiString("key_hint").orEmpty(),
                label = obj.aiStringAllowEmpty("label").orEmpty(),
                enabled = obj.aiBool("enabled", true),
                isDefault = obj.aiBool("is_default", false),
                lastTestedAt = obj.aiLong("last_tested_at"),
                lastTestOk = obj.aiNullableBool("last_test_ok"),
                lastTestError = obj.aiStringAllowEmpty("last_test_error").orEmpty(),
                updatedBy = obj.aiString("updated_by"),
                updatedAt = obj.aiLong("updated_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamAIKey? = fromJson(body?.get("key") as? JsonObject)
    }
}

data class TeamAIKeysPayload(
    @SerializedName("available") val available: Boolean = true,
    @SerializedName("can_edit") val canEdit: Boolean = true,
    @SerializedName("providers") val providers: List<TeamAIKeyProvider> = TeamSearchAIRules.DEFAULT_BYOK_PROVIDERS,
    @SerializedName("keys") val keys: List<TeamAIKey> = emptyList(),
) {
    fun keyFor(provider: String): TeamAIKey? = keys.firstOrNull { it.provider.equals(provider, ignoreCase = true) }

    companion object {
        fun fromJson(obj: JsonObject?): TeamAIKeysPayload? {
            if (obj == null) return null
            if (!obj.has("keys") && !obj.has("providers") && !obj.has("available")) return null
            val providers =
                (obj.get("providers") as? JsonArray)
                    ?.mapNotNull { TeamAIKeyProvider.fromJson(it as? JsonObject) }
                    ?.takeIf { it.isNotEmpty() }
                    ?: TeamSearchAIRules.DEFAULT_BYOK_PROVIDERS
            val keys =
                (obj.get("keys") as? JsonArray)
                    ?.mapNotNull { TeamAIKey.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamAIKeysPayload(
                available = obj.aiBool("available", true),
                canEdit = obj.aiBool("can_edit", true),
                providers = providers,
                keys = keys,
            )
        }

        fun fromBody(body: JsonObject?): TeamAIKeysPayload? = fromJson(body?.get("ai_keys") as? JsonObject)
    }
}

// ===== Validation, Alias Parsing & Formatting Rules =====

object TeamSearchAIRules {
    const val CLASSIFIER_FOCUS = "focus"
    const val CLASSIFIER_HIDDEN = "hidden"
    const val MAX_PROMPT_LENGTH = 500
    const val MAX_PROMPTS_PER_FOLDER = 25

    const val MAX_QUESTION_LENGTH = 1000
    val ASK_DAY_OPTIONS = listOf(7, 14, 30)

    val SEARCH_DAY_OPTIONS: List<Int?> = listOf(null, 7, 30, 90)
    const val MAX_SAVED_SEARCH_NAME = 120
    const val MAX_SAVED_SEARCH_QUERY = 300

    const val ENTITY_ALL = ""
    const val ENTITY_COMPANY = "company"
    const val ENTITY_PERSON = "person"
    const val ENTITY_TOPIC = "topic"
    val ENTITY_KINDS = listOf(ENTITY_COMPANY, ENTITY_PERSON, ENTITY_TOPIC)
    const val MAX_ENTITY_NAME = 120
    const val MAX_ENTITY_NOTES = 1000
    const val MAX_ALIASES_PER_ENTITY = 20
    const val MAX_ALIAS_LENGTH = 80
    val TRACKER_MATCH_DAY_OPTIONS = listOf(7, 30, 90)

    val USAGE_DAY_OPTIONS = listOf(7, 30, 90)

    const val PROVIDER_ANTHROPIC = "anthropic"
    const val PROVIDER_OPENAI = "openai"
    const val PROVIDER_GOOGLE = "google"
    const val PROVIDER_XAI = "xai"
    val BYOK_PROVIDERS = listOf(PROVIDER_ANTHROPIC, PROVIDER_OPENAI, PROVIDER_GOOGLE, PROVIDER_XAI)
    const val MIN_AI_KEY_LENGTH = 12
    const val MAX_AI_KEY_LENGTH = 512
    const val MAX_AI_KEY_LABEL = 80

    val DEFAULT_LANGUAGES =
        listOf(
            TeamTranslationLanguage("en", "English"),
            TeamTranslationLanguage("es", "Spanish"),
            TeamTranslationLanguage("fr", "French"),
            TeamTranslationLanguage("de", "German"),
            TeamTranslationLanguage("pt", "Portuguese"),
            TeamTranslationLanguage("it", "Italian"),
            TeamTranslationLanguage("ja", "Japanese"),
            TeamTranslationLanguage("ko", "Korean"),
            TeamTranslationLanguage("zh-Hans", "Chinese (Simplified)"),
            TeamTranslationLanguage("zh-Hant", "Chinese (Traditional)"),
            TeamTranslationLanguage("ar", "Arabic"),
            TeamTranslationLanguage("ru", "Russian"),
            TeamTranslationLanguage("hi", "Hindi"),
            TeamTranslationLanguage("nl", "Dutch"),
            TeamTranslationLanguage("sv", "Swedish"),
            TeamTranslationLanguage("pl", "Polish"),
            TeamTranslationLanguage("tr", "Turkish"),
            TeamTranslationLanguage("uk", "Ukrainian"),
            TeamTranslationLanguage("he", "Hebrew"),
            TeamTranslationLanguage("id", "Indonesian"),
        )

    val DEFAULT_LANGUAGE_CODES: Set<String> = DEFAULT_LANGUAGES.map { it.code }.toSet()

    val DEFAULT_BYOK_PROVIDERS =
        listOf(
            TeamAIKeyProvider(PROVIDER_ANTHROPIC, "Anthropic", "claude-haiku-4-5"),
            TeamAIKeyProvider(PROVIDER_OPENAI, "OpenAI", "gpt-4o-mini"),
            TeamAIKeyProvider(PROVIDER_GOOGLE, "Google Gemini", "gemini-2.0-flash"),
            TeamAIKeyProvider(PROVIDER_XAI, "xAI", "grok-3-mini"),
        )

    private val WHITESPACE_RE = Regex("\\s+")
    private val ALIAS_SPLIT_RE = Regex("[,;\\n\\r]+")

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        FOLDER_REQUIRED(R.string.team_search_ai_error_folder_required),
        PROMPT_REQUIRED(R.string.team_search_ai_error_prompt_required),
        PROMPT_TOO_LONG(R.string.team_search_ai_error_prompt_too_long),
        INVALID_CLASSIFIER_TYPE(R.string.team_search_ai_error_classifier_type),
        QUESTION_REQUIRED(R.string.team_search_ai_error_question_required),
        QUESTION_TOO_LONG(R.string.team_search_ai_error_question_too_long),
        STORY_HASH_REQUIRED(R.string.team_search_ai_error_story_hash_required),
        INVALID_LANGUAGE(R.string.team_search_ai_error_language_invalid),
        SAVED_SEARCH_NAME_REQUIRED(R.string.team_search_ai_error_saved_search_name),
        SAVED_SEARCH_QUERY_REQUIRED(R.string.team_search_ai_error_saved_search_query),
        ENTITY_NAME_REQUIRED(R.string.team_search_ai_error_entity_name),
        INVALID_ENTITY_KIND(R.string.team_search_ai_error_entity_kind),
        INVALID_AI_PROVIDER(R.string.team_search_ai_error_ai_provider),
        AI_KEY_REQUIRED(R.string.team_search_ai_error_ai_key_required),
        AI_KEY_INVALID(R.string.team_search_ai_error_ai_key_invalid),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    fun collapseWhitespace(raw: String?): String = raw?.trim()?.replace(WHITESPACE_RE, " ").orEmpty()

    // ---- Validators ----

    /** Matches apps/team/prompt_filters.py save_folder_prompt_filter. */
    fun validatePromptFilter(
        folderId: Long?,
        prompt: String?,
        classifierType: String?,
    ): ValidationResult {
        if (folderId == null || folderId <= 0L) {
            return ValidationResult.fail(ValidationError.FOLDER_REQUIRED)
        }
        val cleanPrompt = collapseWhitespace(prompt)
        if (cleanPrompt.isEmpty()) {
            return ValidationResult.fail(ValidationError.PROMPT_REQUIRED)
        }
        if (cleanPrompt.length > MAX_PROMPT_LENGTH) {
            return ValidationResult.fail(ValidationError.PROMPT_TOO_LONG)
        }
        val type = classifierType?.trim()?.lowercase(Locale.US).orEmpty()
        if (type != CLASSIFIER_FOCUS && type != CLASSIFIER_HIDDEN) {
            return ValidationResult.fail(ValidationError.INVALID_CLASSIFIER_TYPE)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/folder_ask.py ask_team_folder. */
    fun validateAskQuestion(question: String?): ValidationResult {
        val clean = collapseWhitespace(question)
        if (clean.isEmpty()) {
            return ValidationResult.fail(ValidationError.QUESTION_REQUIRED)
        }
        if (clean.length > MAX_QUESTION_LENGTH) {
            return ValidationResult.fail(ValidationError.QUESTION_TOO_LONG)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/folder_ask.py translate_team_story. */
    fun validateTranslationRequest(
        storyHash: String?,
        targetLanguage: String?,
        supportedCodes: Set<String> = DEFAULT_LANGUAGE_CODES,
    ): ValidationResult {
        if (storyHash?.trim().orEmpty().isEmpty()) {
            return ValidationResult.fail(ValidationError.STORY_HASH_REQUIRED)
        }
        val lang = targetLanguage?.trim().orEmpty()
        if (lang !in supportedCodes) {
            return ValidationResult.fail(ValidationError.INVALID_LANGUAGE)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/search_trackers.py save_saved_search. */
    fun validateSavedSearch(draft: TeamSavedSearchDraft): ValidationResult {
        if (collapseWhitespace(draft.name).isEmpty()) {
            return ValidationResult.fail(ValidationError.SAVED_SEARCH_NAME_REQUIRED)
        }
        if (collapseWhitespace(draft.query).isEmpty()) {
            return ValidationResult.fail(ValidationError.SAVED_SEARCH_QUERY_REQUIRED)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/search_trackers.py save_entity_tracker. */
    fun validateEntityTracker(draft: TeamEntityTrackerDraft): ValidationResult {
        if (collapseWhitespace(draft.name).isEmpty()) {
            return ValidationResult.fail(ValidationError.ENTITY_NAME_REQUIRED)
        }
        val kind = draft.kind.trim().lowercase(Locale.US)
        if (kind !in ENTITY_KINDS) {
            return ValidationResult.fail(ValidationError.INVALID_ENTITY_KIND)
        }
        return ValidationResult.VALID
    }

    /**
     * Write-only BYOK validator matching apps/team/ai_keys.py save_ai_key:
     * requires a key on creation, permits blank on update (preserving the existing sealed key),
     * and enforces 12..512 non-whitespace characters whenever a key is entered.
     */
    fun validateByokKey(
        provider: String?,
        apiKey: String?,
        isExisting: Boolean,
    ): ValidationResult {
        val prov = provider?.trim()?.lowercase(Locale.US).orEmpty()
        if (prov !in BYOK_PROVIDERS) {
            return ValidationResult.fail(ValidationError.INVALID_AI_PROVIDER)
        }
        val raw = apiKey?.trim().orEmpty()
        if (!isExisting && raw.isEmpty()) {
            return ValidationResult.fail(ValidationError.AI_KEY_REQUIRED)
        }
        if (raw.isNotEmpty() && (raw.length < MIN_AI_KEY_LENGTH || raw.length > MAX_AI_KEY_LENGTH || raw.any { it.isWhitespace() })) {
            return ValidationResult.fail(ValidationError.AI_KEY_INVALID)
        }
        return ValidationResult.VALID
    }

    // ---- Alias Parsing & Formatters ----

    /** Matches apps/team/search_trackers.py _parse_aliases (deduped case-insensitively, max 20, max 80 chars). */
    fun parseAliases(raw: String?): List<String> {
        val text = raw?.trim().orEmpty()
        if (text.isEmpty()) return emptyList()
        val seen = linkedSetOf<String>()
        val out = mutableListOf<String>()
        for (part in text.split(ALIAS_SPLIT_RE)) {
            val clean = collapseWhitespace(part).take(MAX_ALIAS_LENGTH)
            if (clean.isEmpty()) continue
            val key = clean.lowercase(Locale.US)
            if (seen.add(key)) {
                out += clean
                if (out.size >= MAX_ALIASES_PER_ENTITY) break
            }
        }
        return out
    }

    /** Matches apps/team/usage_breakdown.py _format_hours_minutes. */
    fun formatHoursMinutes(seconds: Int): String = formatHoursMinutes(seconds.toDouble())

    fun formatHoursMinutes(seconds: Double): String {
        val safe = if (seconds.isNaN() || seconds < 0.0) 0.0 else seconds
        val totalMins = (safe / 60.0).roundToInt()
        val hours = totalMins / 60
        val mins = totalMins % 60
        return if (hours > 0) "${hours}h ${mins}m" else "${mins}m"
    }

    /** Compact human-readable token formatter (e.g. 950, 12.4K, 1.25M). */
    fun formatTokens(tokens: Int): String = formatTokens(tokens.toLong())

    fun formatTokens(tokens: Long): String {
        val safe = tokens.coerceAtLeast(0L)
        return when {
            safe < 1_000L -> safe.toString()
            safe < 1_000_000L -> {
                val k = safe / 1_000.0
                val rounded = (k * 10.0).roundToLong() / 10.0
                if (abs(rounded - rounded.roundToLong()) < 0.001) {
                    "${rounded.roundToLong()}K"
                } else {
                    String.format(Locale.US, "%.1fK", rounded)
                }
            }
            else -> {
                val m = safe / 1_000_000.0
                val rounded = (m * 100.0).roundToLong() / 100.0
                val text = String.format(Locale.US, "%.2f", rounded).trimEnd('0').trimEnd('.')
                "${text}M"
            }
        }
    }

    /** Formats USD spend with sub-cent precision for small amounts and standard cents otherwise. */
    fun formatUsd(costUsd: Double): String {
        val safe = if (costUsd.isNaN() || costUsd.isInfinite() || costUsd < 0.0) 0.0 else costUsd
        return when {
            safe == 0.0 -> "$0.00"
            safe < 0.01 -> String.format(Locale.US, "$%.4f", safe)
            else -> String.format(Locale.US, "$%.2f", safe)
        }
    }

    /** Formats a 0..100 usage share percentage cleanly. */
    fun formatSharePct(pct: Double): String {
        val safe = if (pct.isNaN() || pct.isInfinite()) 0.0 else pct.coerceIn(0.0, 100.0)
        val roundedInt = safe.roundToInt()
        return if (abs(safe - roundedInt) < 0.05) {
            "$roundedInt%"
        } else {
            String.format(Locale.US, "%.1f%%", safe)
        }
    }

    /** Matches apps/team/ai_keys.py mask_key_hint for write-only previews. */
    fun maskKeyHint(rawKey: String?): String {
        val clean = rawKey?.trim().orEmpty()
        if (clean.length <= 10) return "••••"
        return "${clean.take(6)}...${clean.takeLast(4)}"
    }

    // ---- Label Helpers ----

    @StringRes
    fun classifierTypeLabelRes(type: String?): Int =
        if (type?.trim()?.lowercase(Locale.US) == CLASSIFIER_HIDDEN) {
            R.string.team_search_ai_prompts_type_hide
        } else {
            R.string.team_search_ai_prompts_type_focus
        }

    @StringRes
    fun entityKindLabelRes(kind: String?): Int =
        when (kind?.trim()?.lowercase(Locale.US)) {
            ENTITY_PERSON -> R.string.team_search_ai_trackers_kind_person
            ENTITY_TOPIC -> R.string.team_search_ai_trackers_kind_topic
            else -> R.string.team_search_ai_trackers_kind_company
        }

    @StringRes
    fun providerLabelRes(provider: String?): Int =
        when (provider?.trim()?.lowercase(Locale.US)) {
            PROVIDER_OPENAI -> R.string.team_search_ai_byok_provider_openai
            PROVIDER_GOOGLE -> R.string.team_search_ai_byok_provider_google
            PROVIDER_XAI -> R.string.team_search_ai_byok_provider_xai
            else -> R.string.team_search_ai_byok_provider_anthropic
        }

    fun providerFallbackName(provider: String?): String =
        DEFAULT_BYOK_PROVIDERS
            .firstOrNull { it.provider.equals(provider?.trim(), ignoreCase = true) }
            ?.displayName
            ?: provider?.trim().orEmpty()

    fun languageDisplayName(
        code: String?,
        languages: List<TeamTranslationLanguage> = DEFAULT_LANGUAGES,
    ): String {
        val clean = code?.trim().orEmpty()
        return languages.firstOrNull { it.code.equals(clean, ignoreCase = true) }?.name
            ?: DEFAULT_LANGUAGES.firstOrNull { it.code.equals(clean, ignoreCase = true) }?.name
            ?: clean
    }

    @StringRes
    fun featureLabelRes(feature: String?): Int =
        when (feature?.trim()?.lowercase(Locale.US)) {
            "team_ask", "ask_ai" -> R.string.team_search_ai_usage_feature_ask
            "team_translate" -> R.string.team_search_ai_usage_feature_translate
            "team_transcription", "transcription" -> R.string.team_search_ai_usage_feature_transcription
            "team_briefing" -> R.string.team_search_ai_usage_feature_briefing
            else -> R.string.team_search_ai_usage_feature_other
        }
}

// ===== Request Builders =====

object TeamSearchAIRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    // ---- 1. Shared AI Prompt Filters ----

    fun listPromptFilters(
        teamId: Long,
        folderId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        return Request("/team/ai/prompts", params, post = false)
    }

    fun savePromptFilter(
        teamId: Long,
        folderId: Long,
        prompt: String,
        classifierType: String = TeamSearchAIRules.CLASSIFIER_FOCUS,
        includeImages: Boolean = false,
    ): Request {
        val params =
            base(teamId) +
                listOf(
                    "folder_id" to folderId.toString(),
                    "prompt" to TeamSearchAIRules.collapseWhitespace(prompt).take(TeamSearchAIRules.MAX_PROMPT_LENGTH),
                    "classifier_type" to classifierType.trim().lowercase(Locale.US),
                    "include_images" to if (includeImages) "1" else "0",
                )
        return Request("/team/ai/prompts/save", params, post = true, retry = true)
    }

    fun deletePromptFilter(
        teamId: Long,
        filterId: String,
    ) = Request(
        "/team/ai/prompts/delete",
        base(teamId) + ("filter_id" to filterId.trim()),
        post = true,
    )

    // ---- 2. Ask AI Across a Team Folder ----

    fun listFolderAskHistory(
        teamId: Long,
        folderId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        return Request("/team/ai/ask", params, post = false)
    }

    fun runFolderAsk(
        teamId: Long,
        question: String,
        folderId: Long? = null,
        days: Int = 7,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "question" to TeamSearchAIRules.collapseWhitespace(question).take(TeamSearchAIRules.MAX_QUESTION_LENGTH)
        folderId?.let { params += "folder_id" to it.toString() }
        params += "days" to days.coerceIn(1, 30).toString()
        return Request("/team/ai/ask/run", params, post = true, retry = false)
    }

    fun deleteFolderAsk(
        teamId: Long,
        askId: Long,
    ) = Request(
        "/team/ai/ask/delete",
        base(teamId) + ("ask_id" to askId.toString()),
        post = true,
    )

    // ---- 3. Team Story Translation ----

    fun listTranslations(
        teamId: Long,
        storyHash: String = "",
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        storyHash.trim().takeIf { it.isNotEmpty() }?.let { params += "story_hash" to it }
        return Request("/team/ai/translate", params, post = false)
    }

    fun runTranslation(
        teamId: Long,
        storyHash: String,
        targetLanguage: String,
        feedId: Long? = null,
        force: Boolean = false,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "story_hash" to storyHash.trim()
        params += "target_language" to targetLanguage.trim()
        feedId?.takeIf { it > 0L }?.let { params += "feed_id" to it.toString() }
        params += "force" to if (force) "1" else "0"
        return Request("/team/ai/translate/run", params, post = true, retry = false)
    }

    // ---- 4. Unified Team Archive Search & Shared Saved Searches ----

    fun searchArchive(
        teamId: Long,
        query: String,
        folderId: Long? = null,
        days: Int? = null,
        includeTranscripts: Boolean = true,
        limit: Int = 40,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "q" to TeamSearchAIRules.collapseWhitespace(query)
        folderId?.let { params += "folder_id" to it.toString() }
        days?.let { params += "days" to it.coerceIn(1, 3650).toString() }
        params += "include_transcripts" to if (includeTranscripts) "1" else "0"
        params += "limit" to limit.coerceIn(1, 100).toString()
        return Request("/team/search", params, post = false)
    }

    fun listSavedSearches(teamId: Long) = Request("/team/saved_searches", base(teamId), post = false)

    fun saveSavedSearch(
        teamId: Long,
        draft: TeamSavedSearchDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.searchId?.let { params += "search_id" to it.toString() }
        params += "name" to TeamSearchAIRules.collapseWhitespace(draft.name).take(TeamSearchAIRules.MAX_SAVED_SEARCH_NAME)
        params += "query" to TeamSearchAIRules.collapseWhitespace(draft.query).take(TeamSearchAIRules.MAX_SAVED_SEARCH_QUERY)
        params += "folder_id" to (draft.folderId?.toString() ?: "")
        params += "include_transcripts" to if (draft.includeTranscripts) "1" else "0"
        params += "pinned" to if (draft.pinned) "1" else "0"
        return Request("/team/saved_searches/save", params, post = true, retry = draft.searchId != null)
    }

    fun deleteSavedSearch(
        teamId: Long,
        searchId: Long,
    ) = Request(
        "/team/saved_searches/delete",
        base(teamId) + ("search_id" to searchId.toString()),
        post = true,
    )

    // ---- 5. Company, Person & Topic Entity Trackers ----

    fun listEntityTrackers(
        teamId: Long,
        kind: String = "",
        includeCounts: Boolean = true,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        kind.trim().lowercase(Locale.US).takeIf { it in TeamSearchAIRules.ENTITY_KINDS }?.let {
            params += "kind" to it
        }
        params += "include_counts" to if (includeCounts) "1" else "0"
        return Request("/team/trackers", params, post = false)
    }

    fun saveEntityTracker(
        teamId: Long,
        draft: TeamEntityTrackerDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.trackerId?.let { params += "tracker_id" to it.toString() }
        params += "name" to TeamSearchAIRules.collapseWhitespace(draft.name).take(TeamSearchAIRules.MAX_ENTITY_NAME)
        params += "kind" to draft.kind.trim().lowercase(Locale.US)
        val aliases = TeamSearchAIRules.parseAliases(draft.aliasesText)
        if (aliases.isEmpty()) {
            params += "aliases" to ""
        } else {
            aliases.forEach { alias -> params += "aliases[]" to alias }
        }
        params += "notes" to draft.notes.trim().take(TeamSearchAIRules.MAX_ENTITY_NOTES)
        params += "folder_id" to (draft.folderId?.toString() ?: "")
        params += "enabled" to if (draft.enabled) "1" else "0"
        return Request("/team/trackers/save", params, post = true, retry = draft.trackerId != null)
    }

    fun deleteEntityTracker(
        teamId: Long,
        trackerId: Long,
    ) = Request(
        "/team/trackers/delete",
        base(teamId) + ("tracker_id" to trackerId.toString()),
        post = true,
    )

    fun getEntityTrackerMatches(
        teamId: Long,
        trackerId: Long,
        days: Int = 30,
    ) = Request(
        "/team/trackers/matches",
        base(teamId) + listOf("tracker_id" to trackerId.toString(), "days" to days.coerceIn(1, 365).toString()),
        post = false,
    )

    // ---- 6. Pooled AI & Listen Usage Breakdown ----

    fun getUsageBreakdown(
        teamId: Long,
        days: Int = 30,
    ) = Request(
        "/team/usage",
        base(teamId) + ("days" to days.coerceIn(1, 90).toString()),
        post = false,
    )

    // ---- 7. Bring Your Own AI Key (BYOK) ----

    fun listAIKeys(teamId: Long) = Request("/team/ai/keys", base(teamId), post = false)

    fun saveAIKey(
        teamId: Long,
        provider: String,
        apiKey: String = "",
        label: String? = null,
        enabled: Boolean = true,
        isDefault: Boolean = false,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "provider" to provider.trim().lowercase(Locale.US)
        apiKey.trim().takeIf { it.isNotEmpty() }?.let { params += "api_key" to it }
        label?.let {
            params += "label" to TeamSearchAIRules.collapseWhitespace(it).take(TeamSearchAIRules.MAX_AI_KEY_LABEL)
        }
        params += "enabled" to if (enabled) "1" else "0"
        params += "is_default" to if (isDefault) "1" else "0"
        return Request("/team/ai/keys/save", params, post = true, retry = false)
    }

    fun deleteAIKey(
        teamId: Long,
        provider: String,
    ) = Request(
        "/team/ai/keys/delete",
        base(teamId) + ("provider" to provider.trim().lowercase(Locale.US)),
        post = true,
        retry = false,
    )

    fun testAIKey(
        teamId: Long,
        provider: String,
    ) = Request(
        "/team/ai/keys/test",
        base(teamId) + ("provider" to provider.trim().lowercase(Locale.US)),
        post = true,
        retry = false,
    )
}

// ===== Internal JSON Helpers =====

internal fun JsonObject.aiString(key: String): String? =
    get(key)
        ?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }
        ?.asString
        ?.takeIf { it.isNotEmpty() }

internal fun JsonObject.aiStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

internal fun JsonObject.aiLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

internal fun JsonObject.aiInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

internal fun JsonObject.aiDouble(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble

internal fun JsonObject.aiBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

internal fun JsonObject.aiNullableBool(key: String): Boolean? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean

internal fun JsonObject.aiStrings(key: String): List<String> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString }
        .orEmpty()
