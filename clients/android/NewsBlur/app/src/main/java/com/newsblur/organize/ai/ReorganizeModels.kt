package com.newsblur.organize.ai

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.newsblur.team.TeamReorganizeOutcome

/*
 * ReorganizeModels.kt: what apps/reorganize/views.py answers, read field for field as the shared contract names it
 * (status, locks, propose, decisions, revise, apply and undo). The server works out the whole review, so these are
 * plain records the tab draws; nothing here decides anything.
 */

data class ReorganizeLimits(
    val canApply: Boolean,
    val period: String,
    val limit: Int,
    val remaining: Int,
    val nextDate: String?,
    val running: Boolean,
    val sitesLeft: Int?,
    /** The name of the reader's active team, whatever their role, or null on no team (apps/reorganize/usage.py). */
    val teamName: String? = null,
) {
    companion object {
        fun parse(json: JsonObject?): ReorganizeLimits? =
            json?.let {
                ReorganizeLimits(
                    canApply = it.bool("can_apply"),
                    period = it.str("period") ?: "month",
                    limit = it.int("limit") ?: 1,
                    remaining = it.int("remaining") ?: 0,
                    nextDate = it.str("next_date"),
                    running = it.bool("running"),
                    sitesLeft = it.int("sites_left"),
                    teamName = it.str("team_name")?.takeIf { name -> name.isNotEmpty() },
                )
            }
    }
}

/** A row of the setup screen's folder list: `lock` is "own", "inherited" or null. */
data class SetupFolder(
    val path: List<String>,
    val name: String,
    val depth: Int,
    val sites: Int,
    val lock: String?,
)

/**
 * setup.team_folder on a teammate's own Set up (apps/reorganize/teams.py setup_team_folder): the team's top level
 * folder as their feed list shows it, which their own run never sees, so it is no row, lock or count of the setup.
 */
data class ReorganizeTeamFolder(
    val name: String,
    val sites: Int,
)

data class ReorganizeSetup(
    val folders: List<SetupFolder>,
    val sitesSent: Int,
    val totalSites: Int,
    val teamFolder: ReorganizeTeamFolder? = null,
    /** Whether the answer carried team_folder at all: a lock save's never does, since it reads no seat. */
    val hasTeamFolder: Boolean = false,
) {
    /**
     * This setup, from a lock save's answer, keeping the team's folder [held] shows when the answer leaves the key
     * out, as the web's save_locks keeps it: a lock never changes the team's folder (apps/reorganize/views.py).
     */
    fun keepingTeamFolder(held: ReorganizeSetup?): ReorganizeSetup =
        if (hasTeamFolder || held?.teamFolder == null) this else copy(teamFolder = held.teamFolder)

    companion object {
        fun parse(json: JsonObject?): ReorganizeSetup? =
            json?.let {
                ReorganizeSetup(
                    folders =
                        it.list("folders").map { row ->
                            SetupFolder(row.strings("path"), row.str("name").orEmpty(), row.int("depth") ?: 0, row.int("sites") ?: 0, row.str("lock"))
                        },
                    sitesSent = it.int("sites_sent") ?: 0,
                    totalSites = it.int("total_sites") ?: 0,
                    teamFolder =
                        it.obj("team_folder")?.let { band -> ReorganizeTeamFolder(band.str("name").orEmpty(), band.int("sites") ?: 0) },
                    hasTeamFolder = it.has("team_folder"),
                )
            }
    }
}

data class ProposalProgress(
    val step: String?,
    val done: Int,
    val total: Int,
)

data class ProgressStep(
    val step: String,
    val count: Int?,
    val state: String,
)

data class FailedRevision(
    val id: String?,
    val error: String?,
    val request: String?,
    val finishedDate: String?,
)

/** A site the proposal suggests, as summary.suggested_feeds describes it (the reader doesn't follow it). */
data class SuggestedFeed(
    val id: Int,
    val title: String,
    val link: String,
    val address: String,
    val tagline: String,
    val subscribers: Int?,
    val storiesPerMonth: Double?,
    val faviconUrl: String?,
    val faviconColor: String?,
)

data class SkippedItem(
    val id: String?,
    val what: String,
    val names: Map<String, String?>,
    val reason: String?,
)

data class AppliedResult(
    val lines: Map<String, Int>,
    val skippedAdds: Map<String, Int>,
    val skipped: List<SkippedItem>,
)

data class ReorganizeProposal(
    val id: String,
    val status: String,
    val level: String?,
    val findDead: Boolean,
    val findSites: Boolean,
    val siteAmount: String?,
    val maxFolderSites: Int?,
    val instructions: String,
    val progress: ProposalProgress?,
    val progressSteps: List<ProgressStep>,
    val error: String?,
    val revises: String?,
    val revisionRequest: String?,
    val sites: Int,
    val canUndo: Boolean,
    val undoUntil: String?,
    val appliedDate: String?,
    val failedRevision: FailedRevision?,
    val suggestedFeeds: Map<Int, SuggestedFeed>,
    val review: Review?,
    val applied: AppliedResult?,
    val createdDate: String? = null,
    /** What only a team's proposal carries (apps/reorganize/views.py _team_fields), or null for a reader's own. */
    val team: ReorganizeSummaryTeam? = null,
) {
    companion object {
        fun parse(json: JsonObject?): ReorganizeProposal? {
            if (json == null) return null
            val id = json.str("id") ?: return null
            return ReorganizeProposal(
                id = id,
                status = json.str("status").orEmpty(),
                level = json.str("level"),
                findDead = json.bool("find_dead"),
                findSites = json.boolOr("find_sites", true),
                siteAmount = json.str("site_amount"),
                maxFolderSites = json.int("max_folder_sites"),
                instructions = json.str("instructions").orEmpty(),
                progress =
                    json.obj("progress")?.let {
                        ProposalProgress(it.str("step"), it.int("done") ?: 0, it.int("total") ?: 0)
                    },
                progressSteps =
                    json.list("progress_steps").map {
                        ProgressStep(it.str("step").orEmpty(), it.int("count"), it.str("state") ?: "pending")
                    },
                error = json.str("error"),
                revises = json.str("revises"),
                revisionRequest = json.str("revision_request"),
                sites = json.int("sites") ?: 0,
                canUndo = json.bool("can_undo"),
                undoUntil = json.str("undo_until"),
                appliedDate = json.str("applied_date"),
                failedRevision =
                    json.obj("failed_revision")?.let {
                        FailedRevision(it.str("id"), it.str("error"), it.str("request"), it.str("finished_date"))
                    },
                suggestedFeeds = parseSuggestedFeeds(json.obj("suggested_feeds")),
                review = json.obj("review")?.let(Review::parse),
                applied = json.obj("applied")?.let(::parseApplied),
                createdDate = json.str("created_date"),
                team = if (json.str("scope") == ReorganizeScope.TEAM.param) ReorganizeSummaryTeam.parse(json) else null,
            )
        }

        private fun parseSuggestedFeeds(json: JsonObject?): Map<Int, SuggestedFeed> {
            if (json == null) return emptyMap()
            val feeds = LinkedHashMap<Int, SuggestedFeed>()
            for ((key, value) in json.entrySet()) {
                val feed = value.takeIf { it.isJsonObject }?.asJsonObject ?: continue
                val id = feed.int("id") ?: key.toIntOrNull() ?: continue
                feeds[id] =
                    SuggestedFeed(
                        id = id,
                        title = feed.str("feed_title").orEmpty(),
                        link = feed.str("feed_link").orEmpty(),
                        address = feed.str("address").orEmpty(),
                        tagline = feed.str("tagline").orEmpty(),
                        subscribers = feed.int("num_subscribers"),
                        storiesPerMonth = feed.double("average_stories_per_month"),
                        faviconUrl = feed.str("favicon_url"),
                        faviconColor = feed.str("favicon_color"),
                    )
            }
            return feeds
        }

        private fun parseApplied(json: JsonObject): AppliedResult =
            AppliedResult(
                lines = json.counts("lines"),
                skippedAdds = json.counts("skipped_adds"),
                skipped =
                    json.list("skipped").map { item ->
                        val names = LinkedHashMap<String, String?>()
                        item.obj("names")?.entrySet()?.forEach { (key, value) -> names[key] = value.stringOrNull() }
                        SkippedItem(item.str("id"), item.str("what") ?: "other", names, item.str("reason"))
                    },
            )
    }
}

/** Everything GET /reorganize/status answers. */
data class ReorganizeStatus(
    val limits: ReorganizeLimits?,
    val setup: ReorganizeSetup?,
    val proposal: ReorganizeProposal?,
    val hasProposal: Boolean,
    /** team_run: the team the reader may reorganize as its owner or a manager; [hasTeamRun] says the key was there. */
    val teamRun: ReorganizeTeamRun? = null,
    val hasTeamRun: Boolean = false,
    /** The team's tree and superseded_undo, from the team's status only (scope "team"). */
    val teamStatus: ReorganizeTeamStatus? = null,
    /** The locks as saved, which the team's run keeps as the server holds them (read_team_locks). */
    val locks: ReorganizeTeamLocks? = null,
    /** The signed-in account, which every answer names (plain_json_view), for "You" in the team's sentences. */
    val userId: Long? = null,
) {
    companion object {
        fun parse(json: JsonObject): ReorganizeStatus =
            ReorganizeStatus(
                limits = ReorganizeLimits.parse(json.obj("limits")),
                setup = ReorganizeSetup.parse(json.obj("setup")),
                proposal = ReorganizeProposal.parse(json.obj("proposal")),
                hasProposal = json.has("proposal"),
                teamRun = json.obj("team_run")?.let { ReorganizeTeamRun(it.long("team_id"), it.str("team_name").orEmpty()) },
                hasTeamRun = json.has("team_run"),
                teamStatus = if (json.str("scope") == ReorganizeScope.TEAM.param) ReorganizeTeamStatus.parse(json) else null,
                locks = json.obj("locks")?.let(ReorganizeTeamLocks::parse),
                userId = json.long("user_id"),
            )
    }
}

// ========
// = Team =
// ========

/** Whose folders the tab is on: the reader's own, or the team's (scope in reader_organizer_ai.js). */
enum class ReorganizeScope(
    val param: String,
) {
    PERSONAL("personal"),
    TEAM("team"),
}

/** Someone a team's proposal names, {user_id, username} in apps/reorganize/views.py; null for an account deleted since. */
data class ReorganizePerson(
    val userId: Long?,
    val username: String,
) {
    companion object {
        fun parse(json: JsonObject?): ReorganizePerson? {
            val username = json?.str("username")?.takeIf { it.isNotEmpty() } ?: return null
            return ReorganizePerson(json.long("user_id"), username)
        }

        /** The same from a socket event's payload, which NewsBlurSocketClient.kt reads into maps. */
        fun from(map: Any?): ReorganizePerson? {
            val fields = map as? Map<*, *> ?: return null
            val username = fields["username"]?.toString()?.takeIf { it.isNotEmpty() } ?: return null
            val id = fields["user_id"]
            return ReorganizePerson((id as? Number)?.toLong() ?: id?.toString()?.toLongOrNull(), username)
        }
    }
}

/** team_run in the status: the active team the reader may reorganize as its owner or a manager. */
data class ReorganizeTeamRun(
    val teamId: Long?,
    val teamName: String,
)

/** One folder of the team's tree: leftOut is null for a folder a run covers, else "audience" or "read_mode". */
data class ReorganizeTeamTreeFolder(
    val path: List<String>,
    val leftOut: String?,
)

/** superseded_undo in the team's status: the team's reorganization an apply of the ready proposal would end the undo of. */
data class ReorganizeSupersededUndo(
    val appliedBy: ReorganizePerson?,
    val date: String?,
)

/** What the team's status gives beside its proposal (GET /reorganize/status?scope=team, _team_status). */
data class ReorganizeTeamStatus(
    val tree: List<ReorganizeTeamTreeFolder>,
    val supersededUndo: ReorganizeSupersededUndo?,
) {
    /** Why the team's folder at [path] is left out of every run, or null for one a run covers (left_out_reason). */
    fun leftOutReason(path: List<String>): String? = tree.firstOrNull { it.path == path }?.leftOut

    companion object {
        fun parse(json: JsonObject): ReorganizeTeamStatus =
            ReorganizeTeamStatus(
                tree = json.list("tree").map { ReorganizeTeamTreeFolder(it.strings("path"), it.str("left_out")) },
                supersededUndo =
                    json.obj("superseded_undo")?.let { undo ->
                        ReorganizeSupersededUndo(ReorganizePerson.parse(undo.obj("applied_by")), undo.str("date"))
                    },
            )
    }
}

/** Locks as the server holds them: the team's keep every owner and manager relies on, and skip. */
data class ReorganizeTeamLocks(
    val keep: List<List<String>>,
    val skip: List<List<String>>,
) {
    /**
     * What a save of the team's locks sends for [locked], the folders the screen shows locked on their own: each of the
     * team's "keep" locks still locked stays "keep", since the server clears a list sent empty, and the rest go as
     * "skip" (save_locks in reader_organizer_ai.js).
     */
    fun split(locked: List<List<String>>): Pair<List<List<String>>, List<List<String>>> {
        val kept = keep.filter { it in locked }
        return kept to locked.filter { it !in kept }
    }

    companion object {
        fun parse(json: JsonObject): ReorganizeTeamLocks = ReorganizeTeamLocks(json.paths("keep"), json.paths("skip"))
    }
}

/** What only a team's proposal summary carries (apps/reorganize/views.py _team_fields and _team_undone). */
data class ReorganizeSummaryTeam(
    val madeBy: ReorganizePerson?,
    val madeDate: String?,
    val revisedBy: ReorganizePerson?,
    val revisedDate: String?,
    val decidedBy: ReorganizePerson?,
    val decisionsVersion: Int?,
    val appliedBy: ReorganizePerson?,
    val undoneBy: ReorganizePerson?,
    val undoneDate: String?,
    /** What the undo put back and left, kept while the team keeps the reorganization's record, else null. */
    val undoOutcome: TeamReorganizeOutcome?,
) {
    companion object {
        fun parse(json: JsonObject): ReorganizeSummaryTeam =
            ReorganizeSummaryTeam(
                madeBy = ReorganizePerson.parse(json.obj("made_by")),
                madeDate = json.str("made_date"),
                revisedBy = ReorganizePerson.parse(json.obj("revised_by")),
                revisedDate = json.str("revised_date"),
                decidedBy = ReorganizePerson.parse(json.obj("decided_by")),
                decisionsVersion = json.int("decisions_version"),
                appliedBy = ReorganizePerson.parse(json.obj("applied_by")),
                undoneBy = ReorganizePerson.parse(json.obj("undone_by")),
                undoneDate = json.str("undone_date"),
                undoOutcome = json.obj("undo_outcome")?.let(TeamReorganizeOutcome::from),
            )
    }
}

// ===========
// = Review =
// ===========

data class ReviewIcon(
    val id: String,
    val set: String,
    val icon: String,
    val color: String?,
    val state: String?,
)

data class ReviewFolder(
    val id: String,
    val key: String?,
    val isNew: Boolean,
    val name: String,
    val nameBefore: String?,
    val parentName: String,
    val place: List<String>,
    val before: Int,
    val after: Int,
    val exists: Boolean,
    val fate: String?,
    val lock: String?,
    val icon: ReviewIcon?,
) {
    val isTop: Boolean get() = id == TOP_ID

    companion object {
        const val TOP_ID = "[]"
    }
}

data class MovePill(
    val code: String,
    val folderId: String?,
)

data class MoveSide(
    val label: String,
    val folderId: String?,
    val jump: Boolean,
    val folderLocked: Boolean,
    val chooser: Boolean,
    val pill: MovePill?,
    val choices: Boolean,
    val pressed: Boolean,
    val declined: Boolean,
)

data class MoveRoute(
    val buttons: List<String>,
    val pressed: String,
    val moveDisabled: Boolean,
)

data class ReviewMove(
    val id: String,
    val feedId: Int,
    val sourceId: String,
    val proposedId: String?,
    val destinationId: String?,
    val redirected: Boolean,
    val removesCopy: Boolean,
    val outcome: String,
    val offered: Boolean,
    val turnedDown: Boolean,
    val filters: List<String>,
    val reason: String?,
    val mergeFrom: String?,
    val keptIn: String?,
    val fate: String?,
    val stale: Boolean,
    val staleSince: String?,
    val inSide: MoveSide?,
    val outSide: MoveSide?,
    val route: MoveRoute,
)

data class OpDetail(
    val code: String,
    val folderId: String?,
    val old: String?,
    val new: String?,
)

data class OpBlocked(
    val code: String,
    val count: Int?,
)

data class ReviewOp(
    val id: String,
    val type: String,
    val folderId: String,
    val approved: Boolean,
    val offered: Boolean,
    val filters: List<String>,
    val reason: String?,
    val detail: OpDetail?,
    val blocked: OpBlocked?,
)

data class ReviewDead(
    val id: String,
    val feedId: Int,
    val group: String,
    val action: String,
    val offered: Boolean,
    val since: String?,
    val filters: List<String>,
    val suggestedChoice: Boolean,
)

data class ReviewAdd(
    val id: String,
    val feedId: Int,
    val destinationId: String,
    val offered: Boolean,
    val filters: List<String>,
    val reason: String?,
    val rejected: Boolean,
    val blocked: String?,
    val canReject: Boolean,
    val canApprove: Boolean,
)

data class CardNote(
    val code: String,
    val count: Int?,
)

/** A card's bulk links under one filter, by section, and how many rows each covers. */
data class CardBulk(
    val choices: Map<String, List<String>>,
    val counts: Map<String, Int>,
)

data class ReviewCard(
    val folderId: String,
    val filters: List<String>,
    val before: Int,
    val after: Int,
    val gone: Boolean,
    val note: CardNote?,
    val ops: List<String>,
    val arriving: List<String>,
    val suggested: List<String>,
    val leaving: List<String>,
    val leavingMode: String,
    val bulkByFilter: Map<String, CardBulk>,
    val lockTool: String?,
    val locked: Boolean,
)

data class ReviewTally(
    val approved: Int,
    val rejected: Int,
    val open: Int,
    val twoFolders: Int,
    val moved: Int,
    val copied: Int,
    val muted: Int,
    val unsubscribed: Int,
    val added: Int,
    val suggested: Int,
    val icons: Int,
    val created: Int,
    val renamed: Int,
    val nested: Int,
    val merged: Int,
    val removed: Int,
)

data class DeadGroup(
    val group: String,
    val total: Int,
    val counts: Map<String, Int>,
    val pressed: String?,
)

data class SuggestModule(
    val shown: Boolean,
    val total: Int,
    val add: Int,
    val skip: Int,
    val level: String,
    val room: Int?,
    val adding: Int,
    /** On a team, what the apply frees of the team's room, sent with room null (apps/reorganize/review.py). */
    val frees: Int? = null,
)

data class OutlineRow(
    val folderId: String,
    val depth: Int,
    val arrivals: Int,
    val departures: Int,
    val after: Int,
    val gone: Boolean,
    val locked: Boolean,
)

data class PreviewChange(
    val kind: String,
    val id: String,
)

data class PreviewSite(
    val feedId: Int,
    val from: String?,
    val copy: Boolean,
    val muted: Boolean,
    val suggested: Boolean,
    val off: List<String?>?,
    val declined: String?,
    val change: PreviewChange?,
)

data class PreviewNode(
    val id: String,
    val name: String,
    val isNew: Boolean,
    val icon: String?,
    val iconId: String?,
    val renamedFrom: String?,
    val lock: String?,
    val count: Int,
    val sites: List<PreviewSite>,
    val children: List<PreviewNode>,
)

data class PreviewFoot(
    val unsubscribed: Int,
    val merged: Int,
    val removed: Int,
)

data class ChooserOption(
    val key: String,
    val folderId: String,
    val name: String,
    val depth: Int,
    val isNew: Boolean,
    val choosable: Boolean,
)

data class Review(
    val level: String,
    val titles: Map<Int, String>,
    val folders: Map<String, ReviewFolder>,
    val moves: List<ReviewMove>,
    val ops: List<ReviewOp>,
    val dead: List<ReviewDead>,
    val adds: List<ReviewAdd>,
    val cards: List<ReviewCard>,
    val unchanged: List<String>,
    val tally: ReviewTally,
    val deadGroups: List<DeadGroup>,
    val suggest: SuggestModule,
    val outline: List<OutlineRow>,
    val previewFolders: List<PreviewNode>,
    val previewFoot: PreviewFoot,
    /** Whether the answer carried the Final preview, which the server sends only when asked (`preview=1`). */
    val hasPreview: Boolean,
    val chooser: List<ChooserOption>,
    val canApply: Boolean,
) {
    val movesById: Map<String, ReviewMove> by lazy { moves.associateBy { it.id } }
    val opsById: Map<String, ReviewOp> by lazy { ops.associateBy { it.id } }
    val addsById: Map<String, ReviewAdd> by lazy { adds.associateBy { it.id } }
    val deadByFeed: Map<Int, ReviewDead> by lazy { dead.associateBy { it.feedId } }

    /** The icon a folder's card offers, by the icon's id, for the Final preview's ✗. */
    val foldersByIcon: Map<String, ReviewFolder> by lazy {
        folders.values.mapNotNull { folder -> folder.icon?.let { it.id to folder } }.toMap()
    }

    /** Whether the proposal has anything for the reader to decide, for "The AI found nothing to change." */
    val hasItems: Boolean get() = moves.isNotEmpty() || ops.isNotEmpty() || dead.isNotEmpty() || adds.isNotEmpty() || foldersByIcon.isNotEmpty()

    companion object {
        fun parse(json: JsonObject): Review {
            val titles = LinkedHashMap<Int, String>()
            json.obj("titles")?.entrySet()?.forEach { (key, value) ->
                val id = key.toIntOrNull() ?: return@forEach
                titles[id] = value.stringOrNull().orEmpty()
            }
            val folders = LinkedHashMap<String, ReviewFolder>()
            json.obj("folders")?.entrySet()?.forEach { (key, value) ->
                val folder = value.takeIf { it.isJsonObject }?.asJsonObject ?: return@forEach
                folders[key] = parseFolder(key, folder)
            }
            val tally = json.obj("tally") ?: JsonObject()
            val suggest = json.obj("suggest") ?: JsonObject()
            val preview = json.obj("preview") ?: JsonObject()
            val foot = preview.obj("foot") ?: JsonObject()
            return Review(
                level = json.str("level") ?: "none",
                titles = titles,
                folders = folders,
                moves = json.list("moves").map(::parseMove),
                ops = json.list("ops").map(::parseOp),
                dead =
                    json.list("dead").map {
                        ReviewDead(
                            id = it.str("id").orEmpty(),
                            feedId = it.int("feed_id") ?: 0,
                            group = it.str("group") ?: "quiet",
                            action = it.str("action") ?: "keep",
                            offered = it.bool("offered"),
                            since = it.str("since"),
                            filters = it.strings("filters"),
                            suggestedChoice = it.bool("suggested_choice"),
                        )
                    },
                adds =
                    json.list("adds").map {
                        ReviewAdd(
                            id = it.str("id").orEmpty(),
                            feedId = it.int("feed_id") ?: 0,
                            destinationId = it.str("destination_id").orEmpty(),
                            offered = it.bool("offered"),
                            filters = it.strings("filters"),
                            reason = it.str("reason"),
                            rejected = it.bool("rejected"),
                            blocked = it.obj("blocked")?.str("code"),
                            canReject = it.bool("can_reject"),
                            canApprove = it.bool("can_approve"),
                        )
                    },
                cards = json.list("cards").map(::parseCard),
                unchanged = json.strings("unchanged"),
                tally =
                    ReviewTally(
                        approved = tally.int("approved") ?: 0,
                        rejected = tally.int("rejected") ?: 0,
                        open = tally.int("open") ?: 0,
                        twoFolders = tally.int("two_folders") ?: 0,
                        moved = tally.int("moved") ?: 0,
                        copied = tally.int("copied") ?: 0,
                        muted = tally.int("muted") ?: 0,
                        unsubscribed = tally.int("unsubscribed") ?: 0,
                        added = tally.int("added") ?: 0,
                        suggested = tally.int("suggested") ?: 0,
                        icons = tally.int("icons") ?: 0,
                        created = tally.int("created") ?: 0,
                        renamed = tally.int("renamed") ?: 0,
                        nested = tally.int("nested") ?: 0,
                        merged = tally.int("merged") ?: 0,
                        removed = tally.int("removed") ?: 0,
                    ),
                deadGroups =
                    json.list("dead_groups").map {
                        DeadGroup(it.str("group").orEmpty(), it.int("total") ?: 0, it.counts("counts"), it.str("pressed"))
                    },
                suggest =
                    SuggestModule(
                        shown = suggest.bool("shown"),
                        total = suggest.int("total") ?: 0,
                        add = suggest.obj("counts")?.int("add") ?: 0,
                        skip = suggest.obj("counts")?.int("skip") ?: 0,
                        level = suggest.str("level") ?: json.str("level") ?: "none",
                        room = suggest.int("room"),
                        adding = suggest.int("adding") ?: 0,
                        frees = suggest.int("frees"),
                    ),
                outline =
                    json.list("outline").map {
                        OutlineRow(
                            folderId = it.str("folder_id").orEmpty(),
                            depth = it.int("depth") ?: 0,
                            arrivals = it.int("arrivals") ?: 0,
                            departures = it.int("departures") ?: 0,
                            after = it.int("after") ?: 0,
                            gone = it.bool("gone"),
                            locked = it.bool("locked"),
                        )
                    },
                previewFolders = preview.list("folders").map(::parseNode),
                previewFoot = PreviewFoot(foot.int("unsubscribed") ?: 0, foot.int("merged") ?: 0, foot.int("removed") ?: 0),
                hasPreview = json.obj("preview") != null,
                chooser =
                    json.list("chooser").map {
                        ChooserOption(
                            key = it.str("key").orEmpty(),
                            folderId = it.str("folder_id").orEmpty(),
                            name = it.str("name").orEmpty(),
                            depth = it.int("depth") ?: 0,
                            isNew = it.bool("is_new"),
                            choosable = it.bool("choosable"),
                        )
                    },
                canApply = json.bool("can_apply"),
            )
        }

        private fun parseFolder(
            key: String,
            json: JsonObject,
        ): ReviewFolder =
            ReviewFolder(
                id = json.str("id") ?: key,
                key = json.str("key"),
                isNew = json.bool("is_new"),
                name = json.str("name").orEmpty(),
                nameBefore = json.str("name_before"),
                parentName = json.str("parent_name").orEmpty(),
                place = json.strings("place"),
                before = json.int("before") ?: 0,
                after = json.int("after") ?: 0,
                exists = json.bool("exists"),
                fate = json.str("fate"),
                lock = json.str("lock"),
                icon =
                    json.obj("icon")?.let {
                        ReviewIcon(it.str("id").orEmpty(), it.str("set").orEmpty(), it.str("icon").orEmpty(), it.str("color"), it.str("state"))
                    },
            )

        private fun parseSide(json: JsonObject?): MoveSide? =
            json?.let {
                MoveSide(
                    label = it.str("label") ?: "to",
                    folderId = it.str("folder_id"),
                    jump = it.bool("jump"),
                    folderLocked = it.bool("folder_locked"),
                    chooser = it.bool("chooser"),
                    pill = it.obj("pill")?.let { pill -> MovePill(pill.str("code").orEmpty(), pill.str("folder_id")) },
                    choices = it.bool("choices"),
                    pressed = it.bool("pressed"),
                    declined = it.bool("declined"),
                )
            }

        private fun parseMove(json: JsonObject): ReviewMove {
            val route = json.obj("route") ?: JsonObject()
            val stale = json.get("stale")?.takeIf { it.isJsonObject }?.asJsonObject
            return ReviewMove(
                id = json.str("id").orEmpty(),
                feedId = json.int("feed_id") ?: 0,
                sourceId = json.str("source_id").orEmpty(),
                proposedId = json.str("proposed_id"),
                destinationId = json.str("destination_id"),
                redirected = json.bool("redirected"),
                removesCopy = json.bool("removes_copy"),
                outcome = json.str("outcome") ?: "move",
                offered = json.bool("offered"),
                turnedDown = json.bool("turned_down"),
                filters = json.strings("filters"),
                reason = json.str("reason"),
                mergeFrom = json.str("merge_from"),
                keptIn = json.str("kept_in"),
                fate = json.str("fate"),
                stale = stale != null,
                staleSince = stale?.str("since"),
                inSide = parseSide(json.obj("in")),
                outSide = parseSide(json.obj("out")),
                route = MoveRoute(route.strings("buttons"), route.str("pressed") ?: "move", route.bool("move_disabled")),
            )
        }

        private fun parseOp(json: JsonObject): ReviewOp =
            ReviewOp(
                id = json.str("id").orEmpty(),
                type = json.str("type").orEmpty(),
                folderId = json.str("folder_id").orEmpty(),
                approved = json.bool("approved"),
                offered = json.bool("offered"),
                filters = json.strings("filters"),
                reason = json.str("reason"),
                detail = json.obj("detail")?.let { OpDetail(it.str("code").orEmpty(), it.str("folder_id"), it.str("old"), it.str("new")) },
                blocked = json.obj("blocked")?.let { OpBlocked(it.str("code").orEmpty(), it.int("count")) },
            )

        private fun parseBulk(json: JsonObject?): CardBulk {
            val bulk = json?.obj("bulk")
            val choices = SECTIONS.associateWith { section -> bulk?.strings(section).orEmpty() }
            return CardBulk(choices, json?.counts("bulk_counts").orEmpty())
        }

        private fun parseCard(json: JsonObject): ReviewCard {
            val count = json.obj("count") ?: JsonObject()
            val byFilter = LinkedHashMap<String, CardBulk>()
            json.obj("bulk_by_filter")?.entrySet()?.forEach { (filter, value) ->
                byFilter[filter] = parseBulk(value.takeIf { it.isJsonObject }?.asJsonObject)
            }
            return ReviewCard(
                folderId = json.str("folder_id").orEmpty(),
                filters = json.strings("filters"),
                before = count.int("before") ?: 0,
                after = count.int("after") ?: 0,
                gone = json.bool("gone"),
                note = json.obj("note")?.let { CardNote(it.str("code").orEmpty(), it.int("count")) },
                ops = json.strings("ops"),
                arriving = json.strings("arriving"),
                suggested = json.strings("suggested"),
                leaving = json.strings("leaving"),
                leavingMode = json.str("leaving_mode") ?: "leaving",
                bulkByFilter = byFilter,
                lockTool = json.str("lock_tool"),
                locked = json.bool("locked"),
            )
        }

        private fun parseNode(json: JsonObject): PreviewNode =
            PreviewNode(
                id = json.str("id").orEmpty(),
                name = json.str("name").orEmpty(),
                isNew = json.bool("is_new"),
                icon = json.str("icon"),
                iconId = json.str("icon_id"),
                renamedFrom = json.str("renamed_from"),
                lock = json.str("lock"),
                count = json.int("count") ?: 0,
                sites =
                    json.list("sites").map {
                        PreviewSite(
                            feedId = it.int("feed_id") ?: 0,
                            from = it.str("from"),
                            copy = it.bool("copy"),
                            muted = it.bool("muted"),
                            suggested = it.bool("suggested"),
                            off =
                                it.get("off")?.takeIf { off -> off.isJsonArray }?.asJsonArray?.map { name -> name.stringOrNull() },
                            declined = it.str("declined"),
                            change = it.obj("change")?.let { change -> PreviewChange(change.str("kind").orEmpty(), change.str("id").orEmpty()) },
                        )
                    },
                children = json.list("children").map(::parseNode),
            )

        val SECTIONS = listOf("arriving", "suggested", "leaving")
    }
}

/** A folder id of an existing folder is the JSON of its path; a new folder's id is its key ("n3"), which has none. */
fun folderIdPath(folderId: String?): List<String>? {
    if (folderId == null || !folderId.startsWith("[")) return null
    return runCatching {
        com.google.gson.JsonParser
            .parseString(folderId)
            .asJsonArray
            .map { it.asString }
    }.getOrNull()
}

/** The JSON a folder path is sent as, and its id in the review. */
fun folderPathId(path: List<String>): String {
    val array = com.google.gson.JsonArray()
    path.forEach(array::add)
    return array.toString()
}

// ReorganizeModels.kt: lenient readers, since a field the server leaves out or sends as null reads as missing.
private fun JsonElement?.stringOrNull(): String? = this?.takeIf { it.isJsonPrimitive }?.asString

private fun JsonObject.str(key: String): String? = get(key).stringOrNull()

private fun JsonObject.int(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asNumber?.toDouble()?.toInt()
        ?: str(key)?.toIntOrNull()

private fun JsonObject.long(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asNumber?.toLong() ?: str(key)?.toLongOrNull()

/** A list of folder paths, each a list of titles; anything else in it is left out. */
private fun JsonObject.paths(key: String): List<List<String>> =
    get(key)?.takeIf { it.isJsonArray }?.asJsonArray?.mapNotNull { path ->
        path.takeIf { it.isJsonArray }?.asJsonArray?.mapNotNull { it.stringOrNull() }
    }.orEmpty()

private fun JsonObject.double(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble ?: str(key)?.toDoubleOrNull()

private fun JsonObject.bool(key: String): Boolean = boolOr(key, false)

private fun JsonObject.boolOr(
    key: String,
    fallback: Boolean,
): Boolean {
    val value = get(key)?.takeIf { it.isJsonPrimitive }?.asJsonPrimitive ?: return fallback
    return if (value.isBoolean) value.asBoolean else fallback
}

private fun JsonObject.obj(key: String): JsonObject? = get(key)?.takeIf { it.isJsonObject }?.asJsonObject

private fun JsonObject.list(key: String): List<JsonObject> =
    get(key)?.takeIf { it.isJsonArray }?.asJsonArray?.mapNotNull { it.takeIf { item -> item.isJsonObject }?.asJsonObject }.orEmpty()

private fun JsonObject.strings(key: String): List<String> =
    get(key)?.takeIf { it.isJsonArray }?.asJsonArray?.mapNotNull { it.stringOrNull() }.orEmpty()

private fun JsonObject.counts(key: String): Map<String, Int> {
    val counts = LinkedHashMap<String, Int>()
    obj(key)?.entrySet()?.forEach { (name, value) ->
        val primitive = value.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber } ?: return@forEach
        counts[name] = primitive.asInt
    }
    return counts
}
