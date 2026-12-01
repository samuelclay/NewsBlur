package com.newsblur.team

import com.google.gson.Gson

/**
 * TeamRequests.kt: what each team menu action sends (apps/team/urls.py), as the web's reader.js team_menu_action and
 * reader_move_to_team.js send it. Every request names the team. The team's top level folder is never sent by id:
 * leaving its parameter out means the top level folder (apps/team/views.py _folder_id), the web's team_folder_param.
 */
object TeamRequests {
    data class Request(
        val path: String,
        val params: List<Pair<String, String>>,
        val post: Boolean = true,
    )

    private fun base(team: TeamState) = listOf("team_id" to team.teamId.toString())

    private fun folderParam(
        name: String,
        folder: TeamFolder?,
    ): List<Pair<String, String>> {
        val id = folder?.id
        return if (folder == null || folder.root || id == null) emptyList() else listOf(name to id.toString())
    }

    fun addSite(
        team: TeamState,
        folder: TeamFolder,
        url: String,
    ) = Request("/team/folders/add_site", base(team) + folderParam("folder_id", folder) + ("url" to url.trim()))

    fun createFolder(
        team: TeamState,
        parent: TeamFolder,
        title: String,
    ) = Request("/team/folders/create", base(team) + folderParam("parent_id", parent) + ("title" to title.trim()))

    fun renameFolder(
        team: TeamState,
        folder: TeamFolder,
        title: String,
    ) = Request("/team/folders/rename", base(team) + folderParam("folder_id", folder) + ("title" to title.trim()))

    /** Moves a folder under another, or to the top level folder when parent is the top level folder. */
    fun moveFolder(
        team: TeamState,
        folder: TeamFolder,
        parent: TeamFolder,
    ) = Request("/team/folders/move", base(team) + folderParam("folder_id", folder) + folderParam("parent_id", parent))

    fun deleteFolder(
        team: TeamState,
        folder: TeamFolder,
    ) = Request("/team/folders/delete", base(team) + folderParam("folder_id", folder))

    fun moveSite(
        team: TeamState,
        feedId: String,
        from: TeamFolder,
        to: TeamFolder,
    ) = Request(
        "/team/folders/move_site",
        base(team) + ("feed_id" to feedId) + folderParam("from_folder_id", from) + folderParam("to_folder_id", to),
    )

    fun removeSite(
        team: TeamState,
        folder: TeamFolder,
        feedId: String,
    ) = Request("/team/folders/remove_site", base(team) + folderParam("folder_id", folder) + ("feed_id" to feedId))

    /** Where Move to team puts what it moves: a new team folder by title, or a team folder the team already has. */
    sealed interface Destination {
        data class New(
            val title: String,
        ) : Destination

        data class Existing(
            val folder: TeamFolder,
        ) : Destination
    }

    /**
     * What to move and where, as both Move to team endpoints take it: one of the person's own folders by its path of
     * titles (JSON), or one of their own sites by id; then a new folder's title, or an existing team folder's id, the
     * top level folder's included (sending none would put a folder in a new folder of its own title). Only a top level
     * folder without an id yet, which a site alone can go into, is sent as no destination.
     */
    fun moveToTeamParams(
        team: TeamState,
        folderPath: List<String>?,
        feedId: String?,
        destination: Destination,
    ): List<Pair<String, String>> {
        val what =
            if (folderPath != null) listOf("folder_path" to Gson().toJson(folderPath)) else listOf("feed_id" to feedId.orEmpty())
        val where =
            when (destination) {
                is Destination.New -> listOf("title" to destination.title.trim())
                is Destination.Existing -> listOfNotNull(destination.folder.id?.let { "to_folder_id" to it.toString() })
            }
        return base(team) + what + where
    }

    fun moveToTeamPreview(
        team: TeamState,
        folderPath: List<String>?,
        feedId: String?,
        destination: Destination,
    ) = Request("/team/folders/move_to_team_preview", moveToTeamParams(team, folderPath, feedId, destination), post = false)

    /** What a team menu does after its request: closes on success, shows the refusal, reads the feed list again. */
    data class Outcome(
        val ok: Boolean,
        /** The server's own words for a refusal, or null to say "That didn't work. Please try again." */
        val message: String?,
        val reload: Boolean,
    )

    /**
     * A change that went through reads the feed list again. A refusal says the server's own message where the person
     * asked; one for a folder or site the server no longer finds for this person (a teammate deleted it or stopped
     * giving it to them a moment ago) reads the feed list again too, so it leaves the list. No answer at all can be
     * tried again.
     */
    fun outcome(answer: TeamApi.Answer): Outcome {
        val code = answer.code ?: return Outcome(ok = false, message = null, reload = false)
        if (code >= 0) return Outcome(ok = true, message = null, reload = true)
        return Outcome(ok = false, message = answer.message?.takeIf { it.isNotBlank() }, reload = answer.reason == "not_found")
    }

    fun moveToTeam(
        team: TeamState,
        folderPath: List<String>?,
        feedId: String?,
        destination: Destination,
    ) = Request("/team/folders/move_to_team", moveToTeamParams(team, folderPath, feedId, destination))
}
