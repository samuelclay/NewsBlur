package com.newsblur.team

import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject

/**
 * MoveToTeamPreview.kt: what the server says Move to team would do (apps/team/views.py move_to_team_preview,
 * apps/team/move_to_team.py), and when the sheet may move, the rules of the web's reader_move_to_team.js. For each site:
 * it moves, it is already in the team folder it would go to, or it stays private with the server's reason; a manager's
 * own folders that would lose it are named. A problem the server names blocks the move with its own words.
 */
data class MoveToTeamPreview(
    val sites: List<Site>,
    val foldersJoining: Int,
    val problem: String?,
) {
    sealed interface Status {
        data object Moves : Status

        /** Already in a team folder it would go to: the last title of the first such folder, or null. */
        data class AlreadyIn(
            val folder: String?,
        ) : Status

        data class StaysPrivate(
            val message: String?,
        ) : Status
    }

    data class Site(
        val feedId: String,
        val title: String,
        val status: Status,
        val alsoLeaves: List<String>,
    )

    companion object {
        /** The preview in an answer with code 1, or null for anything else (a refusal says its own message). */
        fun parse(answer: JsonObject?): MoveToTeamPreview? {
            if (answer == null || answer.int("code") != 1) return null
            val sites =
                (answer.get("sites") as? JsonArray)
                    ?.mapNotNull { element ->
                        val site = element as? JsonObject ?: return@mapNotNull null
                        val status =
                            when (site.string("action")) {
                                "already_in_folder" ->
                                    Status.AlreadyIn(
                                        (site.get("in_team_folders") as? JsonArray)
                                            ?.firstOrNull()
                                            ?.let { it as? JsonArray }
                                            ?.lastOrNull()
                                            ?.asStringOrNull(),
                                    )
                                "stays_private" -> Status.StaysPrivate(site.string("message"))
                                else -> Status.Moves
                            }
                        val alsoLeaves =
                            (site.get("also_leaves") as? JsonArray)
                                ?.mapNotNull { path -> (path as? JsonArray)?.lastOrNull()?.asStringOrNull() }
                                .orEmpty()
                        Site(site.get("feed_id")?.asStringOrNull().orEmpty(), site.string("feed_title").orEmpty(), status, alsoLeaves)
                    }.orEmpty()
            val foldersJoining =
                (answer.get("folders") as? JsonArray)
                    ?.count { element -> (element as? JsonObject)?.get("team_path")?.let { it.isJsonArray } == true } ?: 0
            val problem = (answer.get("problem") as? JsonObject)?.string("message")
            return MoveToTeamPreview(sites, foldersJoining, problem)
        }

        /**
         * Whether the sheet's button moves: the preview on screen answers exactly what the button would send, nothing
         * is on its way, the server named no problem, a new folder has a name, and something would go to the team.
         */
        fun canMove(
            preview: MoveToTeamPreview?,
            previewMatchesChoice: Boolean,
            busy: Boolean,
            newTitle: String?,
            isFolder: Boolean,
        ): Boolean {
            if (busy || preview == null || preview.problem != null || !previewMatchesChoice) return false
            if (newTitle != null && newTitle.isBlank()) return false
            return preview.sites.any { it.status == Status.Moves } || (isFolder && preview.foldersJoining > 0)
        }

        private fun JsonObject.string(key: String): String? = get(key)?.asStringOrNull()

        private fun JsonObject.int(key: String): Int? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

        private fun JsonElement.asStringOrNull(): String? =
            if (isJsonPrimitive && (asJsonPrimitive.isString || asJsonPrimitive.isNumber)) asString else null
    }
}
