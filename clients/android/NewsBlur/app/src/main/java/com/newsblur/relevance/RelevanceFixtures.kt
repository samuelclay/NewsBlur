package com.newsblur.relevance

import android.content.Context
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.BuildConfig
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamRequests
import java.io.File

/**
 * RelevanceFixtures.kt: canned answers that show, in a debug build only, the states of "What relevance has learned"
 * (RelevanceLearnedActivity.kt) and "Why it's here" (RelevanceWhySheet.kt) that the local demo accounts can't reach
 * without changing what they really hold: AI matching at rest on the month's credits (with 12.35 credits of matching on
 * the personal side and 0.35 on the team's, so both "12 credits" and "Less than 1 credit" show), an interest learned from presses
 * with the stories it came from (one pressed against it), and a Why that names interests. A debug build reads them
 * while the app's own files hold relevance_fixture (written with adb run-as, which only a debug build allows); a
 * release build never looks. In fixture mode nothing is sent: every change answers that no answer came.
 */
object RelevanceFixtures {
    private const val FILE = "relevance_fixture"
    private const val FEED_ID = "69"

    fun enabled(context: Context): Boolean = BuildConfig.DEBUG && File(context.filesDir, FILE).exists()

    fun send(
        request: TeamRequests.Request,
        viewerId: Long?,
    ): TeamApi.Answer {
        if (request.post) return TeamApi.Answer(null, null, null, null)
        val scope = request.params.firstOrNull { it.first == "scope" }?.second ?: RelevanceLearned.PERSONAL
        val body =
            when (request.path) {
                "/relevance/interests" -> interests(scope, viewerId)
                "/relevance/profile" -> PROFILE
                "/relevance/history" -> HISTORY
                "/relevance/contributions" -> """{"code": 1, "contributions": [], "feeds": {}}"""
                "/relevance/sites" -> SITES
                "/relevance/why" -> why(request.params.firstOrNull { it.first == "story_hash" }?.second.orEmpty())
                else -> return TeamApi.Answer(null, null, null, null)
            }
        val parsed = JsonParser.parseString(body) as JsonObject
        return TeamApi.Answer(1, null, null, parsed)
    }

    private fun interests(
        scope: String,
        viewerId: Long?,
    ): String =
        """
        {"code": 1, "scope": "$scope", "revision": 3,
         "interests": [
           {"id": "fx1", "label": "Harbor automation", "description": "Automated cranes and terminal software at container ports",
            "direction": 1, "strength": 3, "source": "learned", "set_by_hand": false, "paused": false, "removed": false,
            "counts": true, "added_by": null, "edited_by": null,
            "evidence": [
              {"story_hash": "$FEED_ID:fx0001", "story_feed_id": $FEED_ID, "story_title": "Rotterdam's new terminal runs its cranes from a control room",
               "story_permalink": "https://example.com/rotterdam", "value": 1, "supports": true, "user_id": ${viewerId ?: 0}, "username": "maya"},
              {"story_hash": "$FEED_ID:fx0002", "story_feed_id": $FEED_ID, "story_title": "Dock workers vote on automation limits",
               "story_permalink": "https://example.com/dockvote", "value": -1, "supports": false, "user_id": ${viewerId ?: 0}, "username": "maya"}
            ]},
           {"id": "fx2", "label": "City council meetings", "description": "Local government meetings, agendas and votes",
            "direction": 1, "strength": 2, "source": "added", "set_by_hand": true, "paused": false, "removed": false,
            "counts": true, "added_by": ${viewerId ?: 0}, "added_by_username": "maya", "edited_by": null, "evidence": []},
           {"id": "fx3", "label": "Crypto price talk", "description": "Day to day price moves of cryptocurrencies",
            "direction": -1, "strength": 1, "source": "learned", "set_by_hand": false, "paused": true, "removed": false,
            "counts": false, "added_by": null, "edited_by": null, "evidence": []}
         ],
         "learning": {"available": true, "learned_date": "2026-11-30T09:00:00Z", "presses_since": 1, "learns_after": 3},
         "matching": {"resting": true, "reason": "credits", "until": "2027-01-01", "available": true,
                      "used": {"relevance_matching": ${if (scope == RelevanceLearned.TEAM) "0.35" else "12.35"}}}}
        """.trimIndent()

    private val PROFILE =
        """
        {"code": 1, "exists": true, "learned": true, "presses": 21, "sites": 14, "examples": {"total": 120},
         "totals": {"stories_read": 412, "saves_and_shares": 38, "presses": 21, "people": 1},
         "reset_date": null, "rebuilding": false, "state": "built"}
        """.trimIndent()

    private val HISTORY =
        """
        {"code": 1, "press_count": 1, "own_press_count": 1, "feeds": {},
         "presses": [{"story_hash": "$FEED_ID:fx0001", "story_feed_id": $FEED_ID,
                      "story_title": "Rotterdam's new terminal runs its cranes from a control room",
                      "story_permalink": "https://example.com/rotterdam", "story_gone": false,
                      "date": "2026-12-01T15:30:00Z", "value": 1}]}
        """.trimIndent()

    private val SITES =
        """
        {"code": 1, "feeds": {},
         "sites": [{"feed_id": "$FEED_ID", "affinity": 0.32, "direction": 1, "stories": 40, "read": 31, "measured": true,
                    "long_reads": 6, "saves": 2, "shares": 0, "trained": 0}]}
        """.trimIndent()

    private fun why(storyHash: String): String =
        """
        {"code": 1, "story_hash": "$storyHash", "story_feed_id": ${storyHash.substringBefore(':').toIntOrNull() ?: 0}, "tier": 2,
         "ranked_by": {"scope": "personal"}, "feeds": {},
         "reasons": [
           {"kind": "interest", "label": "Harbor automation", "description": "Automated cranes and terminal software at container ports", "direction": 1},
           {"kind": "interest", "label": "Crypto price talk", "description": "Day to day price moves of cryptocurrencies", "direction": -1},
           {"kind": "site", "feed_id": "${storyHash.substringBefore(':')}", "affinity": 0.2, "direction": 1, "stories": 40, "read": 31, "measured": true, "saves": 2},
           {"kind": "interests_unasked"}
         ]}
        """.trimIndent()
}
