package com.newsblur.network

import com.google.gson.JsonObject
import com.newsblur.network.domain.AiClassifierUsageResponse
import com.newsblur.network.domain.PromptTestResponse

data class PromptTestRequest(
    val prompt: String,
    val storyHash: String,
    val feedId: String?,
    val includeImages: Boolean,
    // ClassifierApi.kt: true previews a hidden prompt, false a focus prompt.
    val hidden: Boolean,
)

/** AI prompt classifier calls behind StoryIntelTrainerFragment.java's Content and Image Filter sections. */
interface ClassifierApi {
    suspend fun testPrompt(request: PromptTestRequest): PromptTestResponse

    /** This month's usage credits, and what natural language classifiers on [feedId]'s site spend a month. */
    suspend fun getAiClassifierUsage(feedId: String?): AiClassifierUsageResponse

    /**
     * GET /classifier/<feed_id> on a team site (team/TeamTraining.kt): its answer's body, read for trained_by and
     * focus_rule, or null when it was refused or none came. The trainer asks it only on a team site.
     */
    suspend fun getTeamTraining(feedId: String): JsonObject?
}
