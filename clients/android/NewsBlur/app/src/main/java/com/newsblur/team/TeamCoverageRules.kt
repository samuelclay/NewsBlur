package com.newsblur.team

import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.util.StateFilter

/**
 * TeamCoverageRules.kt: what the team dialog's Coverage tab (TeamCoverageViews.kt) shows from the one answer the server
 * gives it (apps/team/coverage.py team_coverage, TeamFolderModels.kt), the rules of the web's common/team_coverage.js:
 * which folders are shown and in what order, which are called out and the sentences for each, each cell of the grid,
 * each teammate's row by person, how much is still to read by the reader's unread view, what the viewer may press, and
 * Coverage as it is after one of the viewer's own assignments. Counts are the server's; the web also overlays the feed
 * list's own counts, which the app doesn't, so a read shows here at the next Coverage read.
 */
object TeamCoverageRules {
    // TeamCoverageRules.kt: the numbers of days the owner and managers choose from (apps/team/coverage.py takes 1 to 90).
    val STALE_CHOICES = listOf(3, 7, 14, 30)
    private const val DAY_SECONDS = 24 * 60 * 60L

    fun folderById(
        coverage: TeamCoverage,
        folderId: Long?,
    ): CoverageFolder? = coverage.folders.firstOrNull { it.id == folderId }

    fun personById(
        coverage: TeamCoverage,
        userId: Long,
    ): CoveragePerson? = coverage.people.firstOrNull { it.userId == userId }

    // TeamCoverageRules.kt: whether sites sit directly in a folder, muted ones included, or null for an answer that
    // doesn't say.
    private fun holdsOwnSites(folder: CoverageFolder): Boolean? = folder.ownSites?.let { it > 0 }

    /**
     * The folders shown, in the server's order (the top level folder first, then each folder before the folders inside
     * it, siblings by title). The team's top level folder mostly holds other folders, so it is shown only when sites
     * sit directly in it; for an answer that doesn't say, only when it is called out for having nobody assigned.
     */
    fun columns(coverage: TeamCoverage): List<CoverageFolder> =
        coverage.folders.filter { folder -> folder.parentId != null || (holdsOwnSites(folder) ?: folder.unassigned) }

    /** Whether a teammate gets a folder once the folders above it narrow it; every teammate for an answer without it. */
    fun gets(
        coverage: TeamCoverage,
        folderId: Long?,
        userId: Long,
    ): Boolean {
        val audience = folderById(coverage, folderId)?.audience
        return audience == null || userId in audience
    }

    /**
     * What the viewer may do on Coverage. Every teammate sees all of it; only those who may edit the team's folders
     * (can_edit) assign, change the days and get the callout's actions. Anyone may open a folder's settings.
     */
    data class Controls(
        val assign: Boolean,
        val days: Boolean,
        val calloutActions: Boolean,
    )

    fun controls(coverage: TeamCoverage): Controls = Controls(coverage.canEdit, coverage.canEdit, coverage.canEdit)

    enum class CellState { ASSIGNED, OPEN, NONE }

    /** One cell of the grid: assigned, gets the folder but isn't assigned, or doesn't get it; and who can press it. */
    data class Cell(
        val state: CellState,
        val pressable: Boolean,
    )

    fun cell(
        coverage: TeamCoverage,
        person: CoveragePerson,
        folder: CoverageFolder,
        assignees: List<Long>,
    ): Cell {
        val state =
            when {
                person.userId in assignees -> CellState.ASSIGNED
                gets(coverage, folder.id, person.userId) -> CellState.OPEN
                else -> CellState.NONE
            }
        return Cell(state, controls(coverage).assign && state != CellState.NONE)
    }

    /** Whole days between two server times in Unix seconds. */
    fun daysBetween(
        asOf: Long,
        date: Long,
    ): Int = maxOf(0L, Math.floorDiv(asOf - date, DAY_SECONDS)).toInt()

    /** The web's unread views: what still to read counts, by the reader's own story filter. */
    enum class UnreadView { FOCUS, UNREAD, ALL }

    fun unreadView(filter: StateFilter?): UnreadView =
        when (filter) {
            StateFilter.BEST -> UnreadView.FOCUS
            StateFilter.ALL -> UnreadView.ALL
            else -> UnreadView.UNREAD
        }

    /** Unread counts summed as the feed list sums a folder: Focus alone, those and unscored, or every story. */
    fun unreadTotal(
        counts: CoverageCounts?,
        view: UnreadView,
    ): Int? {
        counts ?: return null
        return when (view) {
            UnreadView.FOCUS -> counts.ps
            UnreadView.UNREAD -> counts.ps + counts.nt
            UnreadView.ALL -> counts.ps + counts.nt + counts.ng
        }
    }

    /** How much of a folder is still to read for the team, or null for a folder whose reading isn't shown. */
    fun stillToRead(
        folder: CoverageFolder,
        view: UnreadView,
    ): Int? = if (folder.showsReading) unreadTotal(folder.unread, view) else null

    /**
     * One assignee's own backlog in a read receipts folder, or null for a folder of another mode, and for someone
     * assigned since Coverage was read, until it is read again. A personal folder has none.
     */
    fun backlog(
        folder: CoverageFolder,
        userId: Long,
    ): CoverageBacklog? = folder.backlogs?.firstOrNull { it.userId == userId }

    /**
     * What Coverage shows of one backlog: a count that waits for the assignee's next visit is shown as such and never as
     * caught up; caught up is the server's word, which leaves out hidden stories, so in the view that counts those a
     * caught up assignee can still have some.
     */
    data class BacklogView(
        val userId: Long,
        val count: Int,
        val caughtUp: Boolean,
        val pending: Boolean,
        val lastRead: Long?,
        val stale: Boolean,
    )

    fun backlogView(
        entry: CoverageBacklog,
        view: UnreadView,
    ): BacklogView =
        BacklogView(
            userId = entry.userId,
            count = unreadTotal(entry.unread, view) ?: 0,
            caughtUp = entry.caughtUp && !entry.recountPending,
            pending = entry.recountPending,
            lastRead = entry.lastRead,
            stale = entry.stale,
        )

    /** A read receipts folder's "1 of 2 caught up", or null for another mode or nobody assigned. */
    data class CaughtUp(
        val count: Int,
        val total: Int,
    )

    fun caughtUpLine(folder: CoverageFolder): CaughtUp? {
        val list = folder.backlogs?.takeIf { it.isNotEmpty() } ?: return null
        return CaughtUp(list.count { it.caughtUp && !it.recountPending }, list.size)
    }

    /** Whether a folder is called out: nobody assigned while it holds sites, gone unread, or an assignee behind. */
    fun flagged(folder: CoverageFolder): Boolean = folder.unassigned || folder.stale || folder.staleAssignees.isNotEmpty()

    /** An assignee of a read receipts folder it calls out, with the days since their own last read, or never read. */
    data class Behind(
        val userId: Long,
        val days: Int?,
    )

    /** A folder that needs someone, and why. assign: nobody is assigned, so its action assigns someone. */
    data class Need(
        val folder: CoverageFolder,
        val unassigned: Boolean,
        val stale: Boolean,
        val behind: List<Behind>,
        val days: Int?,
        val assign: Boolean,
    )

    /** The folders that need someone, in the order shown. Only shown folders are called out. */
    fun needs(coverage: TeamCoverage): List<Need> =
        columns(coverage).filter(::flagged).map { folder ->
            val read = folder.lastRead?.date?.takeIf { folder.stale }
            Need(
                folder = folder,
                unassigned = folder.unassigned,
                stale = folder.stale,
                behind =
                    folder.staleAssignees.filter { personById(coverage, it) != null }.map { userId ->
                        val own = backlog(folder, userId)?.lastRead
                        Behind(userId, own?.let { daysBetween(coverage.asOf, it) })
                    },
                days = read?.let { daysBetween(coverage.asOf, it) },
                assign = folder.unassigned,
            )
        }

    /** What the callout says of one folder that needs someone (team_coverage.js need_sentences). */
    fun needSentences(
        coverage: TeamCoverage,
        need: Need,
    ): List<Sentence> {
        val folder = Arg.Text(need.folder.title)
        if (need.unassigned && need.stale) {
            return listOf(
                need.days?.let {
                    Sentence(
                        plural = R.plurals.team_coverage_need_nobody_unread,
                        quantity = it,
                        args = listOf(folder, Arg.Number(it)),
                    )
                }
                    ?: Sentence(text = R.string.team_coverage_need_nobody_never, args = listOf(folder)),
            )
        }
        if (need.unassigned) return listOf(Sentence(text = R.string.team_coverage_need_nobody, args = listOf(folder)))
        if (need.behind.isNotEmpty()) {
            return need.behind.map { assignee ->
                val name = Arg.Text(personById(coverage, assignee.userId)?.username.orEmpty(), bold = false)
                assignee.days?.let {
                    Sentence(plural = R.plurals.team_coverage_need_behind, quantity = it, args = listOf(name, folder, Arg.Number(it)))
                } ?: Sentence(text = R.string.team_coverage_need_behind_never, args = listOf(name, folder))
            }
        }
        val sentences =
            mutableListOf(
                need.days?.let {
                    Sentence(
                        plural = R.plurals.team_coverage_need_unread,
                        quantity = it,
                        args = listOf(folder, Arg.Number(it)),
                    )
                }
                    ?: Sentence(text = R.string.team_coverage_need_unread_never, args = listOf(folder)),
            )
        val assignees = need.folder.assignees.mapNotNull { personById(coverage, it)?.username }
        if (assignees.isNotEmpty()) {
            sentences +=
                Sentence(
                    plural = R.plurals.team_coverage_need_assigned,
                    quantity = assignees.size,
                    args = listOf(Arg.Names(assignees, bold = false)),
                )
        }
        return sentences
    }

    fun calloutTitle(count: Int): Sentence =
        Sentence(plural = R.plurals.team_coverage_callout_title, quantity = count, args = listOf(Arg.Number(count)))

    fun allClear(coverage: TeamCoverage): Sentence =
        Sentence(plural = R.plurals.team_coverage_all_clear, quantity = coverage.staleDays, args = listOf(Arg.Number(coverage.staleDays)))

    /**
     * Each teammate's row by person: the folders they are assigned to, in the order shown, the ones among them called
     * out for going unread by the team or, in read receipts, by them, how much is still to read in them, and when they
     * last read a folder the viewer sees. A folder inside another one they are assigned to isn't counted again when
     * that one's count holds it: a read receipts folder's backlog holds the folders inside it, a shared folder's count
     * only the shared ones. stillToRead is null when none of their folders shows any reading.
     */
    data class PersonRow(
        val person: CoveragePerson,
        val folders: List<CoverageFolder>,
        val stale: List<Long?>,
        val stillToRead: Int?,
        val pending: Boolean,
        val lastRead: Long?,
    )

    fun personRows(
        coverage: TeamCoverage,
        view: UnreadView,
    ): List<PersonRow> =
        coverage.people.map { person ->
            val folders = columns(coverage).filter { it.id in person.assigned }

            fun holds(
                above: CoverageFolder,
                folder: CoverageFolder,
            ): Boolean = backlog(above, person.userId) != null || (above.showsReading && folder.showsReading)
            var total: Int? = null
            var pending = false
            var lastRead = person.lastRead
            for (folder in folders) {
                val entry = backlog(folder, person.userId)
                entry?.lastRead?.let { if (it > (lastRead ?: 0)) lastRead = it }
                if (!folder.showsReading && entry == null) continue
                var parentId = folder.parentId
                var countedAbove = false
                while (parentId != null) {
                    val above = folderById(coverage, parentId)
                    if (above != null && above in folders && holds(above, folder)) {
                        countedAbove = true
                        break
                    }
                    parentId = above?.parentId
                }
                if (countedAbove) continue
                if (entry != null) {
                    val shown = backlogView(entry, view)
                    total = (total ?: 0) + shown.count
                    if (shown.pending) pending = true
                } else {
                    total = (total ?: 0) + (stillToRead(folder, view) ?: 0)
                }
            }
            PersonRow(
                person = person,
                folders = folders,
                stale = folders.filter { it.stale || person.userId in it.staleAssignees }.map { it.id },
                stillToRead = total,
                pending = pending,
                lastRead = lastRead,
            )
        }

    /** Who last read a folder as the viewer names them: "you", the username the answer gives, or a former teammate. */
    sealed interface Reader {
        data object You : Reader

        data class Named(
            val username: String,
        ) : Reader

        data object Former : Reader
    }

    fun lastReader(
        folder: CoverageFolder,
        viewerId: Long?,
    ): Reader? {
        val read = folder.lastRead ?: return null
        if (read.userId == viewerId) return Reader.You
        return read.username?.takeIf { it.isNotBlank() }?.let { Reader.Named(it) } ?: Reader.Former
    }

    /**
     * Coverage as it is after one of the viewer's own assignments, from the folder listing the assignment answers with,
     * without asking for Coverage again: only that folder, looked up by id, takes its assignees from the answer, since
     * answers to assignments of other folders sent together can come back in either order. Assigning moves no count,
     * last read or stale flag. A read receipts folder keeps the backlogs of the assignees still on it; someone newly
     * assigned has none until Coverage is read again.
     */
    fun afterAssign(
        coverage: TeamCoverage,
        listing: TeamFolderListing,
        folderId: Long?,
    ): TeamCoverage {
        val folders =
            coverage.folders.map { folder ->
                val listed = if (folder.id == folderId) listing.folders.firstOrNull { it.id == folderId } else null
                if (listed == null) return@map folder
                val assignees = listed.assignees
                val own = holdsOwnSites(folder) ?: listed.sites.isNotEmpty()
                folder.copy(
                    assignees = assignees,
                    unassigned = assignees.isEmpty() && own,
                    backlogs = folder.backlogs?.filter { it.userId in assignees },
                    staleAssignees = folder.staleAssignees.filter { it in assignees },
                )
            }
        val people =
            coverage.people.map { person ->
                person.copy(assigned = folders.filter { person.userId in it.assignees }.mapNotNull { it.id })
            }
        return coverage.copy(folders = folders, people = people)
    }

    /** The numbers of days offered, with the team's own when staff or another app set one that isn't among them. */
    fun staleChoices(current: Int): List<Int> = (STALE_CHOICES + current).filter { it > 0 }.distinct().sorted()

    /** What a teammate who can't change the days reads: "After 7 days", "Set by maya and devon". */
    fun staleDaysText(coverage: TeamCoverage): Pair<Sentence, Sentence> {
        val editors = coverage.staleDaysEditors.mapNotNull { personById(coverage, it)?.username }
        return Sentence(
            plural = R.plurals.team_coverage_after_days,
            quantity = coverage.staleDays,
            args = listOf(Arg.Number(coverage.staleDays)),
        ) to
            Sentence(text = R.string.team_coverage_set_by, args = listOf(Arg.Names(editors, bold = false)))
    }

    /** What the key says a read mode's folders show: the team's count, each assignee's own, or only who is assigned. */
    enum class Shows { TEAM, EACH, ASSIGNED }

    data class LegendLine(
        val mode: String,
        val shows: Shows,
    )

    /** Each read mode the shown folders use, once, in the order they first appear, with what it shows. */
    fun legend(columns: List<CoverageFolder>): List<LegendLine> {
        val order = mutableListOf<String>()
        val shows = mutableMapOf<String, Shows>()
        for (folder in columns) {
            val mode = folder.readMode
            if (mode !in shows) {
                order += mode
                shows[mode] = Shows.ASSIGNED
            }
            if (folder.showsReading) {
                shows[mode] = Shows.TEAM
            } else if (folder.backlogs != null && shows[mode] != Shows.TEAM) {
                shows[mode] = Shows.EACH
            }
        }
        return order.map { LegendLine(it, shows.getValue(it)) }
    }

    /** Whether any assignee's count shown waits for their next visit, which the key then explains. */
    fun hasPending(columns: List<CoverageFolder>): Boolean = columns.any { folder -> folder.backlogs.orEmpty().any { it.recountPending } }

    /**
     * The ways Coverage can be shown. The grid of teammates against folders needs room for a column of names, several
     * folders beside it and every teammate under them, so it is offered only on a tablet or an opened foldable
     * (TeamDialogActivity.wide), where it opens first, as the web's does; a phone, held either way, lists by folder or
     * by person.
     */
    enum class Arrangement { GRID, FOLDER, PERSON }

    fun arrangements(wide: Boolean): List<Arrangement> =
        if (wide) listOf(Arrangement.GRID, Arrangement.FOLDER, Arrangement.PERSON) else listOf(Arrangement.FOLDER, Arrangement.PERSON)

    /** The arrangement shown: the one picked while it is still offered, else the first offered. */
    fun arrangement(
        picked: Arrangement?,
        wide: Boolean,
    ): Arrangement = picked?.takeIf { it in arrangements(wide) } ?: arrangements(wide).first()
}
