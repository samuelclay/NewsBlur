package com.newsblur.team

import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import kotlin.math.roundToInt

/**
 * TeamFolderRules.kt: what the team dialog's Folders tab and a folder's settings (TeamFoldersPane.kt) decide from the
 * team's folder listing (TeamFolderModels.kt), the rules of the web's reader_team.js (folder_controls,
 * members_edit_setting, effective_audience, assignments_lost, leaves_viewer_out, read_mode_question, more_shared_sites,
 * delete_effects), kept apart from the drawing so they can be tested. What a viewer may change comes from the listing's
 * can_edit, never the role's name: a member edits folders while the team lets them (apps/team/models.py
 * TeamMember.can_edit_folders), and the server checks every change the same way.
 */
object TeamFolderRules {
    // TeamFolderRules.kt: a folder's read modes from the least shared to the most (apps/team/models.py
    // TeamFolder.MODE_ORDER). A site in two team folders is read in the more shared of their modes by whoever gets
    // both.
    val READ_MODES = listOf(TeamState.MODE_PERSONAL, TeamState.MODE_RECEIPTS, TeamState.MODE_SHARED)

    /** What the viewer may change on one folder, or on the list for a null folder (reader_team.js folder_controls). */
    data class Controls(
        val editable: Boolean,
        val root: Boolean,
        val rename: Boolean,
        val move: Boolean,
        val delete: Boolean,
        val audience: Boolean,
        val icon: Boolean,
        val assignees: Boolean,
        val sites: Boolean,
    )

    /**
     * Whoever the listing says may edit changes every folder they see while the team is active. The top level folder
     * takes the team's name, so it is never renamed, moved, deleted or given to only some teammates, but it takes an
     * icon, assignees and sites.
     */
    fun controls(
        listing: TeamFolderListing?,
        folder: TeamListedFolder?,
        teamStatus: String?,
    ): Controls {
        val editable = listing?.canEdit == true && teamStatus == "active"
        val root = folder == null || folder.root
        return Controls(
            editable = editable,
            root = root,
            rename = editable && !root,
            move = editable && !root,
            delete = editable && !root,
            audience = editable && !root,
            icon = editable,
            assignees = editable,
            sites = editable,
        )
    }

    /**
     * Who edits the team's folders (reader_team.js members_edit_setting): allowed is everyone on the team, or only the
     * owner and managers, and canChange says the viewer chooses. pending is a choice whose save is still out. A team
     * payload from a server without the setting shows nothing of it.
     */
    data class MembersEdit(
        val allowed: Boolean,
        val canChange: Boolean,
    )

    fun membersEdit(
        team: TeamPayload?,
        pending: Boolean?,
    ): MembersEdit? {
        val saved = team?.membersEditFolders ?: return null
        return MembersEdit(allowed = pending ?: saved, canChange = team.canChangeMembersEditFolders)
    }

    /** What a folder change's answer means: the folders as they are after it, or a refusal. */
    sealed interface FolderAnswer {
        data class Changed(
            val listing: TeamFolderListing,
            val body: com.google.gson.JsonObject,
        ) : FolderAnswer

        /**
         * The server's own words, or null to say the app's "That didn't work" (no answer, or one without them). reread:
         * the change named a folder or site the viewer no longer reaches (a teammate deleted it or stopped giving it to
         * them), so the folders and the feed list are read again and it leaves both.
         */
        data class Refused(
            val message: String?,
            val reread: Boolean,
        ) : FolderAnswer

        /**
         * No answer came, so the server may have made the change (a folder made or a site added goes out once,
         * TeamRequests.kt): the folders and the feed list are read again, and the control says to look before trying
         * again.
         */
        data object Unanswered : FolderAnswer
    }

    fun folderAnswer(answer: TeamApi.Answer): FolderAnswer {
        val listing = TeamFolderListing.from(answer.body)
        val body = answer.body
        if (answer.ok && listing != null && body != null) return FolderAnswer.Changed(listing, body)
        if (answer.code == null) return FolderAnswer.Unanswered
        return FolderAnswer.Refused(answer.message?.takeIf { it.isNotBlank() && !answer.ok }, reread = answer.reason == "not_found")
    }

    // ===== The tree =====

    /** The folder a listing names by id, where a null id names the top level folder (reader_team.js listed_folder). */
    fun listedFolder(
        listing: TeamFolderListing?,
        folderId: Long?,
    ): TeamListedFolder? = listing?.folders?.firstOrNull { if (folderId == null) it.root else it.id == folderId }

    /** A folder's id and the ids of every folder inside it, at any depth. */
    fun subtree(
        listing: TeamFolderListing,
        folderId: Long?,
    ): List<Long?> {
        val ids = mutableListOf(folderId)
        var index = 0
        while (index < ids.size) {
            val parent = ids[index]
            listing.folders.forEach { folder ->
                if (folder.parentId != null && folder.parentId == parent && folder.id !in ids) ids += folder.id
            }
            index++
        }
        return ids
    }

    /** One folder's own audience set to something else, to ask who would get a folder then. null is everyone. */
    data class AudienceChange(
        val folderId: Long?,
        val audience: List<Long>?,
    )

    /**
     * Who gets a folder once the folders above it narrow it (apps/team/folders.py TeamFolderTree.effective_audience):
     * null for everyone, or the user ids every folder on the way up shares it with.
     */
    fun effectiveAudience(
        listing: TeamFolderListing,
        folderId: Long?,
        change: AudienceChange? = null,
    ): List<Long>? {
        var audience: List<Long>? = null
        val seen = mutableSetOf<Long?>()
        var folder = listedFolder(listing, folderId)
        while (folder != null && seen.add(folder.id)) {
            val own = if (change != null && change.folderId == folder.id) change.audience else folder.audience
            if (own != null) audience = audience?.filter { it in own } ?: own.toList()
            folder = if (folder.parentId == null) null else listedFolder(listing, folder.parentId)
        }
        return audience
    }

    fun sees(
        audience: List<Long>?,
        userId: Long?,
    ): Boolean = audience == null || (userId != null && userId in audience)

    /** One assignment a new audience ends: a teammate assigned to a folder they would no longer get. */
    data class LostAssignment(
        val userId: Long,
        val folderId: Long?,
    )

    /**
     * The assignments a new audience for a folder would end, one for each teammate assigned to it or to a folder inside
     * it who would no longer get that folder. The server drops them when it saves the audience
     * (apps/team/folder_edits.py set_folder_audience), so the dialog says so before it sends the change.
     */
    fun assignmentsLost(
        listing: TeamFolderListing,
        folderId: Long?,
        audience: List<Long>?,
    ): List<LostAssignment> {
        val change = AudienceChange(folderId, audience)
        return subtree(listing, folderId).flatMap { id ->
            val folder = listedFolder(listing, id) ?: return@flatMap emptyList()
            val before = effectiveAudience(listing, id)
            val after = effectiveAudience(listing, id, change)
            folder.assignees.filter { sees(before, it) && !sees(after, it) }.map { LostAssignment(it, id) }
        }
    }

    /**
     * Whether a new audience takes the folder from the viewer when they are a member: leaving themselves out of it means
     * they no longer reach it and can't give it back (apps/team/folders.py FolderReach). The owner gets every folder,
     * and managers still list and change a folder they don't get.
     */
    fun leavesViewerOut(
        listing: TeamFolderListing,
        folderId: Long?,
        audience: List<Long>?,
        viewerId: Long?,
        viewerRole: String?,
    ): Boolean {
        if (viewerRole != TeamDialogRules.ROLE_MEMBER) return false
        val change = AudienceChange(folderId, audience)
        return sees(effectiveAudience(listing, folderId), viewerId) && !sees(effectiveAudience(listing, folderId, change), viewerId)
    }

    /** Who a "chosen teammates" audience starts from: everyone who can get the folder now, so nobody loses it yet. */
    fun chosenStart(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ): List<Long> {
        val parent = if (folder.root) null else effectiveAudience(listing, folder.parentId)
        return (parent ?: listing.members.map { it.userId }).sorted()
    }

    /** A chosen audience with one teammate given the folder or not. */
    fun toggledAudience(
        current: List<Long>,
        userId: Long,
    ): List<Long> = if (userId in current) current - userId else (current + userId).sorted()

    /** A folder's whole new list of assignees with one teammate assigned or not, as /team/folders/assignees takes it. */
    fun assignList(
        assignees: List<Long>,
        userId: Long,
        assign: Boolean,
    ): List<Long> = assignees.filter { it != userId } + if (assign) listOf(userId) else emptyList()

    /** How many people get a folder, the owner among them: everyone on the team when it goes to everyone. */
    fun folderPeople(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ): Int = folder.effectiveAudience?.size ?: listing.members.size

    /** The owner's and managers' usernames, who look after the folders when members don't edit them. */
    fun managerNames(listing: TeamFolderListing): List<String> =
        listing.members.filter { it.role == TeamDialogRules.ROLE_OWNER || it.role == TeamDialogRules.ROLE_MANAGER }.map { it.username }

    fun names(
        listing: TeamFolderListing,
        userIds: List<Long>,
    ): List<String> = userIds.mapNotNull { listing.member(it)?.username }

    /** The folders a folder can move into: every one but itself and those inside it (folder_edits.py folder_into_itself). */
    fun parentChoices(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ): List<TeamListedFolder> {
        val inside = subtree(listing, folder.id)
        return listing.folders.filter { it.id !in inside }
    }

    /** The folders a site can move to from one folder: every other team folder (apps/team/views.py move_site). */
    fun siteMoveChoices(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ): List<TeamListedFolder> = listing.folders.filter { it.id != folder.id }

    /** How deep a folder sits in the list: the top level folder at 0, the folders in it at 1. */
    fun depth(folder: TeamListedFolder): Int = if (folder.root) 0 else folder.path.size

    /** Whether the team has no folders yet: only its top level folder, with no sites in it. */
    fun isEmpty(listing: TeamFolderListing): Boolean = listing.folders.size == 1 && listing.folders[0].sites.isEmpty()

    // ===== Read status =====

    @StringRes
    fun readModeName(mode: String?): Int =
        when (mode) {
            TeamState.MODE_RECEIPTS -> R.string.team_read_mode_receipts
            TeamState.MODE_PERSONAL -> R.string.team_read_mode_personal
            else -> R.string.team_read_mode_shared
        }

    /** What a folder's read mode means for the people who get it, as its settings say it. */
    @StringRes
    fun readModeMeaning(mode: String?): Int =
        when (mode) {
            TeamState.MODE_RECEIPTS -> R.string.team_read_mode_receipts_meaning
            TeamState.MODE_PERSONAL -> R.string.team_read_mode_personal_meaning
            else -> R.string.team_read_mode_shared_meaning
        }

    @StringRes
    fun readModeTip(mode: String): Int =
        when (mode) {
            TeamState.MODE_RECEIPTS -> R.string.team_read_mode_receipts_tip
            TeamState.MODE_PERSONAL -> R.string.team_read_mode_personal_tip
            else -> R.string.team_read_mode_shared_tip
        }

    /**
     * Whether picking a read mode card asks the switch question (reader_team.js choose_read_mode). Only someone who may
     * edit picks; the mode already shown asks nothing; and while a switch is out, nothing offers a second one, since
     * the server answers once the folder is switched.
     */
    fun readModePickAsks(
        controls: Controls,
        shown: String,
        picked: String,
        switching: Boolean,
    ): Boolean = controls.editable && !switching && picked != shown

    /**
     * The question before a read mode switch (reader_team.js read_mode_question), true to what the server does
     * (apps/team/read_rows.py): leaving shared, everyone who gets the folder starts from the team's read status and
     * reads on their own; returning to shared, a story any of them has read is read for all of them, and from personal
     * nobody is named as its reader; between read receipts and personal everyone keeps their read status and only what
     * is shown changes. people counts who get it.
     */
    fun readModeQuestion(
        from: String,
        to: String,
        folderTitle: String,
        people: Int,
    ): Sentence {
        val plural =
            when {
                to == TeamState.MODE_SHARED && from == TeamState.MODE_PERSONAL -> R.plurals.team_read_mode_ask_personal_to_shared
                to == TeamState.MODE_SHARED -> R.plurals.team_read_mode_ask_receipts_to_shared
                from == TeamState.MODE_SHARED && to == TeamState.MODE_RECEIPTS -> R.plurals.team_read_mode_ask_shared_to_receipts
                from == TeamState.MODE_SHARED -> R.plurals.team_read_mode_ask_shared_to_personal
                to == TeamState.MODE_PERSONAL -> R.plurals.team_read_mode_ask_receipts_to_personal
                else -> R.plurals.team_read_mode_ask_personal_to_receipts
            }
        return Sentence(plural = plural, quantity = people, args = listOf(Arg.Text(folderTitle), Arg.Number(people)))
    }

    /**
     * A site of a folder that some of the people who get it read in a more shared mode, because another listed folder
     * holding it is more shared: that folder, its mode, how many get both, and whether that is everyone who gets this
     * one (reader_team.js more_shared_sites). The listing names only folders the viewer sees.
     */
    data class MoreShared(
        val feedId: Long,
        val siteTitle: String,
        val folderTitle: String,
        val mode: String,
        val count: Int,
        val everyone: Boolean,
    )

    fun moreSharedSites(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ): List<MoreShared> {
        val rank = READ_MODES.indexOf(folder.readMode)
        val allIds = listing.members.map { it.userId }
        val here = folder.effectiveAudience ?: allIds
        return folder.sites.mapNotNull { site ->
            val others = site.alsoIn.mapNotNull { listedFolder(listing, it) }.filter { READ_MODES.indexOf(it.readMode) > rank }
            val most = others.maxByOrNull { READ_MODES.indexOf(it.readMode) } ?: return@mapNotNull null
            val both = here.filter { it in (most.effectiveAudience ?: allIds) }
            if (both.isEmpty()) return@mapNotNull null
            MoreShared(site.feedId, site.title, most.title, most.readMode, both.size, both.size == here.size)
        }
    }

    fun moreSharedSentence(note: MoreShared): Sentence {
        val args = listOf(Arg.Text(note.siteTitle), Arg.Text(note.folderTitle), Arg.Number(note.count))
        return when {
            note.mode == TeamState.MODE_SHARED && note.everyone -> Sentence(text = R.string.team_folder_more_shared_everyone, args = args)
            note.mode == TeamState.MODE_SHARED ->
                Sentence(
                    plural = R.plurals.team_folder_more_shared_some,
                    quantity = note.count,
                    args = args,
                )
            note.everyone -> Sentence(text = R.string.team_folder_more_receipts_everyone, args = args)
            else -> Sentence(plural = R.plurals.team_folder_more_receipts_some, quantity = note.count, args = args)
        }
    }

    /** What a folder's "One for the team" row lists, and the example under it. */
    data class OneForTheTeam(
        // TeamFolderRules.kt: string resources, in the web's order.
        val items: List<Int>,
        val example: Sentence,
    )

    /**
     * What is one for the whole team on a site in a team folder, whoever does it (reader_team.js
     * make_folder_reading_group, apps/team/site_settings.py, apps/team/reads.py): reads only in a shared folder, since in
     * read receipts and personal ones each person keeps their own, and the rest in every folder. readMode is the one
     * shown, a switch still out included. The example names a teammate's mute of one of its sites when there is one.
     */
    fun oneForTheTeam(
        folder: TeamListedFolder,
        readMode: String,
    ): OneForTheTeam {
        val shared = readMode == TeamState.MODE_SHARED
        val items =
            listOfNotNull(
                R.string.team_folder_one_reads.takeIf { shared },
                R.string.team_folder_one_saved,
                R.string.team_folder_one_training,
                R.string.team_folder_one_mutes,
                R.string.team_folder_one_notifications,
                R.string.team_folder_one_site_names,
                R.string.team_folder_one_view_settings,
            )
        val muted = folder.sites.firstOrNull { it.muted && it.mutedBy != null }
        val mutedBy = muted?.mutedBy
        val example =
            when {
                muted != null && mutedBy != null ->
                    Sentence(R.string.team_folder_one_example_muted, args = listOf(Arg.Text(mutedBy), Arg.Text(muted.title)))
                shared -> Sentence(R.string.team_folder_one_example_reads)
                else -> Sentence(R.string.team_folder_one_example_saves)
            }
        return OneForTheTeam(items, example)
    }

    // ===== Questions =====

    /**
     * What is asked before a new audience is sent (reader_team.js make_audience_confirm), or an empty list when nothing
     * needs asking: a member leaving themselves out first (only the owner or a manager can give it back), then the
     * teammates' assignments that end.
     */
    fun audienceQuestion(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        audience: List<Long>?,
        viewerId: Long?,
        viewerRole: String?,
    ): List<Sentence> {
        var lost = assignmentsLost(listing, folder.id, audience)
        val sentences = mutableListOf<Sentence>()
        if (leavesViewerOut(listing, folder.id, audience, viewerId, viewerRole)) {
            val others = lost.filter { it.userId != viewerId }
            sentences +=
                Sentence(
                    text =
                        if (others.size <
                            lost.size
                        ) {
                            R.string.team_folder_audience_leaves_you_assigned
                        } else {
                            R.string.team_folder_audience_leaves_you
                        },
                    args = listOf(Arg.Text(folder.title)),
                )
            lost = others
        }
        when {
            lost.size == 1 -> {
                val one = lost[0]
                val lostFolder = listedFolder(listing, one.folderId)
                sentences +=
                    Sentence(
                        text =
                            if (one.folderId ==
                                folder.id
                            ) {
                                R.string.team_folder_audience_ends_one
                            } else {
                                R.string.team_folder_audience_ends_one_inside
                            },
                        args = listOf(Arg.Text(listing.member(one.userId)?.username.orEmpty()), Arg.Text(lostFolder?.title.orEmpty())),
                    )
            }
            lost.size > 1 -> {
                val usernames = names(listing, lost.map { it.userId }.distinct())
                sentences +=
                    Sentence(
                        plural = R.plurals.team_folder_audience_ends_many,
                        quantity = lost.size,
                        args = listOf(Arg.Number(lost.size), Arg.Names(usernames)),
                    )
            }
        }
        return sentences
    }

    /** What deleting a folder takes with it (apps/team/folder_edits.py delete_team_folder). */
    data class DeleteEffects(
        val foldersInside: Int,
        val leaving: Int,
        // Each site another team folder also holds, by its title and that folder's.
        val staying: List<Pair<String, String>>,
    )

    fun deleteEffects(
        listing: TeamFolderListing,
        folderId: Long?,
    ): DeleteEffects {
        val ids = subtree(listing, folderId)
        var leaving = 0
        val staying = mutableListOf<Pair<String, String>>()
        val counted = mutableSetOf<Long>()
        for (id in ids) {
            for (site in listedFolder(listing, id)?.sites.orEmpty()) {
                if (!counted.add(site.feedId)) continue
                val other = site.alsoIn.firstOrNull { it !in ids }?.let { listedFolder(listing, it) }
                if (other != null) staying += site.title to other.title else leaving++
            }
        }
        return DeleteEffects(ids.size - 1, leaving, staying)
    }

    /** The sentences under "Delete <folder> for everyone?" (reader_team.js make_folder_delete_group). */
    fun deleteSentences(effects: DeleteEffects): List<Sentence> {
        val sentences = mutableListOf<Sentence>()
        sentences +=
            if (effects.foldersInside > 0) {
                Sentence(
                    plural = R.plurals.team_folder_delete_inside,
                    quantity = effects.foldersInside,
                    args = listOf(Arg.Number(effects.foldersInside)),
                )
            } else {
                Sentence(text = R.string.team_folder_delete_leaves)
            }
        if (effects.leaving > 0) {
            sentences +=
                Sentence(
                    plural = R.plurals.team_folder_delete_sites_go,
                    quantity = effects.leaving,
                    args = listOf(Arg.Number(effects.leaving)),
                )
        }
        if (effects.staying.size == 1) {
            val (site, folder) = effects.staying[0]
            sentences +=
                Sentence(
                    text = R.string.team_folder_delete_site_stays,
                    args = listOf(Arg.Text(site, bold = false), Arg.Text(folder, bold = false)),
                )
        } else if (effects.staying.size > 1) {
            sentences +=
                Sentence(
                    plural = R.plurals.team_folder_delete_sites_stay,
                    quantity = effects.staying.size,
                    args = listOf(Arg.Number(effects.staying.size)),
                )
        }
        if (effects.leaving > 0 || effects.staying.isNotEmpty()) sentences += Sentence(text = R.string.team_folder_delete_own_copies)
        return sentences
    }

    /** How often a site posts, from the stories a month the listing gives, in a week where it posts at least weekly. */
    fun siteFrequency(site: TeamListedSite): Sentence? {
        val perMonth = site.storiesPerMonth
        if (perMonth <= 0) return null
        val perWeek = (perMonth * 12 / 52.0).roundToInt()
        return if (perWeek >= 1) {
            Sentence(plural = R.plurals.team_folder_site_per_week, quantity = perWeek, args = listOf(Arg.Number(perWeek)))
        } else {
            Sentence(plural = R.plurals.team_folder_site_per_month, quantity = perMonth, args = listOf(Arg.Number(perMonth)))
        }
    }
}
