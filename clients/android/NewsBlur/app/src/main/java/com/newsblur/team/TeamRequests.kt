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
        // TeamRequests.kt: false for a change that must reach the server at most once, such as a new join link, which
        // replaces the team's link on every call; the network client's retry would send it again after a lost answer.
        val retry: Boolean = true,
    )

    private fun base(team: TeamState) = base(team.teamId)

    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    // TeamRequests.kt: the id a request names a folder by, none for the top level folder or a folder without an id.
    private fun idOf(folder: TeamFolder?): Long? = folder?.takeIf { !it.root }?.id

    private fun folderParam(
        name: String,
        folderId: Long?,
    ): List<Pair<String, String>> = folderId?.let { listOf(name to it.toString()) }.orEmpty()

    // TeamRequests.kt: each folder request has one form by team and folder id (null for the top level folder), which
    // the team dialog's Folders tab (TeamFoldersPane.kt) sends from the folder listing, and one by the feed list's team
    // folders, which the menus send (TeamMenuActions.kt). Adding a site and making a folder go out once: sent again
    // after the server saved them, they would be refused as already there (apps/team/folder_edits.py), so no answer
    // reads the folders again instead (outcome, TeamFolderRules.folderAnswer).

    fun addSite(
        teamId: Long,
        folderId: Long?,
        url: String,
    ) = Request(
        "/team/folders/add_site",
        base(teamId) + folderParam("folder_id", folderId) + ("url" to url.trim()),
        retry = false,
    )

    fun addSite(
        team: TeamState,
        folder: TeamFolder,
        url: String,
    ) = addSite(team.teamId, idOf(folder), url)

    fun createFolder(
        teamId: Long,
        parentId: Long?,
        title: String,
    ) = Request(
        "/team/folders/create",
        base(teamId) + folderParam("parent_id", parentId) + ("title" to title.trim()),
        retry = false,
    )

    fun createFolder(
        team: TeamState,
        parent: TeamFolder,
        title: String,
    ) = createFolder(team.teamId, idOf(parent), title)

    fun renameFolder(
        teamId: Long,
        folderId: Long?,
        title: String,
    ) = Request("/team/folders/rename", base(teamId) + folderParam("folder_id", folderId) + ("title" to title.trim()))

    fun renameFolder(
        team: TeamState,
        folder: TeamFolder,
        title: String,
    ) = renameFolder(team.teamId, idOf(folder), title)

    /** Moves a folder under another, or to the top level folder when parentId is null. */
    fun moveFolder(
        teamId: Long,
        folderId: Long?,
        parentId: Long?,
    ) = Request("/team/folders/move", base(teamId) + folderParam("folder_id", folderId) + folderParam("parent_id", parentId))

    fun moveFolder(
        team: TeamState,
        folder: TeamFolder,
        parent: TeamFolder,
    ) = moveFolder(team.teamId, idOf(folder), idOf(parent))

    fun deleteFolder(
        teamId: Long,
        folderId: Long?,
    ) = Request("/team/folders/delete", base(teamId) + folderParam("folder_id", folderId))

    fun deleteFolder(
        team: TeamState,
        folder: TeamFolder,
    ) = deleteFolder(team.teamId, idOf(folder))

    fun moveSite(
        teamId: Long,
        feedId: String,
        fromId: Long?,
        toId: Long?,
    ) = Request(
        "/team/folders/move_site",
        base(teamId) + ("feed_id" to feedId) + folderParam("from_folder_id", fromId) + folderParam("to_folder_id", toId),
    )

    fun moveSite(
        team: TeamState,
        feedId: String,
        from: TeamFolder,
        to: TeamFolder,
    ) = moveSite(team.teamId, feedId, idOf(from), idOf(to))

    fun removeSite(
        teamId: Long,
        folderId: Long?,
        feedId: String,
    ) = Request("/team/folders/remove_site", base(teamId) + folderParam("folder_id", folderId) + ("feed_id" to feedId))

    fun removeSite(
        team: TeamState,
        folder: TeamFolder,
        feedId: String,
    ) = removeSite(team.teamId, idOf(folder), feedId)

    // TeamRequests.kt: the settings only a folder's settings in the team dialog change.

    /** Who gets a folder: everyone on the team (audience null), or the chosen teammates, sent one user_ids each. */
    fun folderAudience(
        teamId: Long,
        folderId: Long?,
        audience: List<Long>?,
    ) = Request(
        "/team/folders/audience",
        base(teamId) + folderParam("folder_id", folderId) + ("audience" to if (audience == null) "everyone" else "chosen") +
            audience.orEmpty().map { "user_ids" to it.toString() },
    )

    /** The folder's whole list of assignees; sending none leaves it unassigned (apps/team/views.py folder_assignees). */
    fun folderAssignees(
        teamId: Long,
        folderId: Long?,
        userIds: List<Long>,
    ) = Request("/team/folders/assignees", base(teamId) + folderParam("folder_id", folderId) + userIds.map { "user_ids" to it.toString() })

    fun folderReadMode(
        teamId: Long,
        folderId: Long?,
        readMode: String,
    ) = Request("/team/folders/read_mode", base(teamId) + folderParam("folder_id", folderId) + ("read_mode" to readMode))

    fun folders(teamId: Long) = Request("/team/folders", base(teamId), post = false)

    fun coverage(teamId: Long) = Request("/team/coverage", base(teamId), post = false)

    /** How many days Coverage waits before calling out a folder nobody has read, answered with Coverage. */
    fun staleDays(
        teamId: Long,
        days: Int,
    ) = Request("/team/coverage/stale_days", base(teamId) + ("days" to days.toString()))

    /** Lets members change the team's folders as managers do, or stops them, answered with the team. */
    fun membersEditFolders(
        teamId: Long,
        allowed: Boolean,
    ) = Request("/team/members_edit_folders", base(teamId) + ("allowed" to allowed.toString()))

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
        /** No answer came, so the change may have been made: the feed list is read again and the menu says so. */
        val unanswered: Boolean = false,
    )

    /**
     * A change that went through reads the feed list again. A refusal says the server's own message where the person
     * asked; one for a folder or site the server no longer finds for this person (a teammate deleted it or stopped
     * giving it to them a moment ago) reads the feed list again too, so it leaves the list. No answer at all may hide a
     * change the server made, so the feed list is read again before it is tried again.
     */
    fun outcome(answer: TeamApi.Answer): Outcome {
        val code = answer.code ?: return Outcome(ok = false, message = null, reload = true, unanswered = true)
        if (code >= 0) return Outcome(ok = true, message = null, reload = true)
        return Outcome(ok = false, message = answer.message?.takeIf { it.isNotBlank() }, reload = answer.reason == "not_found")
    }

    /**
     * Whether this account may buy a team plan on Google Play, answered with the account id to buy it with. With
     * replaceToken, a plan of one's own bought before plans carried an account id, the server also says whether that
     * plan is this account's (replace_token_owned), from the Google Play purchases it keeps for each account.
     */
    fun playPurchase(replaceToken: String? = null) =
        Request("/team/play_purchase", listOfNotNull(replaceToken?.let { "replace_token" to it }))

    /**
     * A Google Play purchase for the server to read from Google (apps/profile/views.py save_android_receipt). Sent
     * again, it answers the same, so the network client's retry is safe.
     */
    fun savePlayPurchase(purchase: TeamStorePurchase) =
        Request(
            "/profile/save_android_receipt",
            listOfNotNull(
                purchase.orderId?.let { "order_id" to it },
                "product_id" to purchase.productId,
                "purchase_token" to purchase.token,
            ),
        )

    fun moveToTeam(
        team: TeamState,
        folderPath: List<String>?,
        feedId: String?,
        destination: Destination,
    ) = Request("/team/folders/move_to_team", moveToTeamParams(team, folderPath, feedId, destination))
}
