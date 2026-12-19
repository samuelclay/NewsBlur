package com.newsblur.team

/**
 * TeamReadStatus.kt: what the app says about the reading of team sites, the rules of the web's
 * media/js/newsblur/common/team_read_status.js. On a site in a shared team folder a read, an unread and a mark as read by
 * any teammate are everyone's; in a read receipts folder each teammate reads on their own and sees who has read each
 * story; in a personal folder nobody sees anyone's reading. These rules decide a story row's pill ("Read by devon",
 * "3 of 5 read"), the open story's "Read by" line, the banner over a team folder's or site's stories, the small mark on
 * a read receipts or personal folder, whether a mark as read asks first, and what the notice after it and its Undo say.
 * They answer in values, never words, so they are tested without a device; TeamText.kt says them in the reader's
 * language. An account on no team has no team_reads, no team_site_readers and no team folders, and every rule here then
 * answers nothing.
 */
object TeamReadStatus {
    /** A bulk read of team sites can be undone for this many days (apps/team/models.py TeamReadUndo). */
    const val UNDO_DAYS = 7

    sealed interface Name {
        data object You : Name

        data class Username(
            val username: String,
        ) : Name

        data object FormerTeammate : Name
    }

    data class Reader(
        val userId: Long,
        val time: Long,
        val name: Name,
    )

    /**
     * The people who read a story, first reader first, each named as the reader names them: "you" for the viewer, their
     * username as it is, or for someone who has left the team the username the story list gives for them
     * (team_former_readers), or "a former teammate" for one it doesn't name.
     */
    fun readers(
        teamReads: List<List<Long>>?,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
    ): List<Reader> {
        if (teamReads == null) return emptyList()
        return teamReads
            .filter { it.size >= 2 }
            .mapIndexed { index, read ->
                val userId = read[0]
                val member = members.firstOrNull { it.userId == userId }
                val name =
                    when {
                        userId == viewerId -> Name.You
                        member != null -> Name.Username(member.username)
                        formerNames[userId.toString()] != null -> Name.Username(formerNames.getValue(userId.toString()))
                        else -> Name.FormerTeammate
                    }
                Triple(index, read[1], Reader(userId, read[1], name))
            }.sortedWith(compareBy<Triple<Int, Long, Reader>> { it.second }.thenBy { it.first })
            .map { it.third }
    }

    sealed interface Pill {
        val readers: List<Reader>

        /** Shared: the first reader, and how many more. */
        data class ReadBy(
            val first: Name,
            val others: Int,
            override val readers: List<Reader>,
        ) : Pill

        /** Read receipts: how many of the people who get the site have read the story. */
        data class Receipts(
            val count: Int,
            val total: Int,
            override val readers: List<Reader>,
        ) : Pill
    }

    /**
     * A story row's pill, or null when there is nothing to say: no team_reads (not a team story for this viewer), nobody
     * has read it, or a personal site, which says nothing of anyone's reading. mode is the site's read mode for the
     * viewer (team_sites). A story marked unread again keeps its pill: it says who has seen the story.
     */
    fun pill(
        teamReads: List<List<Long>>?,
        members: List<TeamMember>,
        viewerId: Long?,
        mode: String?,
        receivers: List<Long>?,
        formerNames: Map<String, String> = emptyMap(),
    ): Pill? {
        if (mode == TeamState.MODE_PERSONAL) return null
        if (mode == TeamState.MODE_RECEIPTS) {
            val list = receiptReaders(teamReads, members, viewerId, receivers)
            if (list.isEmpty()) return null
            return Pill.Receipts(list.size, receivers.orEmpty().size, list)
        }
        val list = readers(teamReads, members, viewerId, formerNames)
        if (list.isEmpty()) return null
        return Pill.ReadBy(list[0].name, list.size - 1, list)
    }

    /**
     * The readers of a story in a read receipts site who get the site now: receivers is everyone whose reads of it the
     * team records (team_site_receivers), the viewer and the owner among them. A reader who no longer gets the site is
     * neither counted nor named.
     */
    fun receiptReaders(
        teamReads: List<List<Long>>?,
        members: List<TeamMember>,
        viewerId: Long?,
        receivers: List<Long>?,
    ): List<Reader> {
        if (receivers == null) return emptyList()
        return readers(teamReads, members, viewerId).filter { it.userId in receivers }
    }

    /** The open story's "Read by" line: every reader, first reader first. In a read receipts site the readers who get
     * the site, as its pill counts them; in a personal site, nobody. */
    fun readByLine(
        teamReads: List<List<Long>>?,
        members: List<TeamMember>,
        viewerId: Long?,
        mode: String?,
        receivers: List<Long>?,
        formerNames: Map<String, String> = emptyMap(),
    ): List<Reader> =
        when (mode) {
            TeamState.MODE_PERSONAL -> emptyList()
            TeamState.MODE_RECEIPTS -> receiptReaders(teamReads, members, viewerId, receivers)
            else -> readers(teamReads, members, viewerId, formerNames)
        }

    sealed interface Ago {
        data object JustNow : Ago

        data class Minutes(
            val count: Long,
        ) : Ago

        data class Hours(
            val count: Long,
        ) : Ago

        data class Days(
            val count: Long,
        ) : Ago
    }

    /** How long ago a read was, as the web says it: "just now" for the first minute, then minutes, hours or days. */
    fun ago(secondsAgo: Long): Ago {
        val seconds = secondsAgo.coerceAtLeast(0)
        return when {
            seconds < 60 -> Ago.JustNow
            seconds < 60 * 60 -> Ago.Minutes(seconds / 60)
            seconds < 24 * 60 * 60 -> Ago.Hours(seconds / 60 / 60)
            else -> Ago.Days(seconds / 60 / 60 / 24)
        }
    }

    /** How many people a team folder goes to: its audience, or everyone on the team. */
    fun audienceCount(
        folder: TeamFolder,
        members: List<TeamMember>,
    ): Int = folder.audience?.size ?: members.size

    /** The sentence the banner says about reading. */
    sealed interface Sentence {
        /** Shared, read by this many people, the viewer among them. */
        data class Shared(
            val people: Int,
        ) : Sentence

        /** Shared, but each site with different teammates, so no one number says who sees its reads. */
        data object SharedBySite : Sentence

        data class Receipts(
            val people: Int,
        ) : Sentence

        data class Personal(
            val people: Int,
        ) : Sentence

        /** Some sites shared and the rest not: how many are shared. */
        data class Mixed(
            val sharedSites: Int,
        ) : Sentence

        /** A folder with no sites yet whose folders are read in different ways, some shared. */
        data object MixedFolders : Sentence

        /** None shared, read receipts beside personal: each keeps their own, with no promise about who sees it. */
        data class Own(
            val people: Int,
        ) : Sentence
    }

    fun readSentence(
        mode: String,
        people: Int,
        sharedSites: Int,
    ): Sentence? =
        when (mode) {
            MODE_MIXED -> if (sharedSites > 0) Sentence.Mixed(sharedSites) else Sentence.MixedFolders
            MODE_OWN -> Sentence.Own(people)
            TeamState.MODE_RECEIPTS -> Sentence.Receipts(people)
            TeamState.MODE_PERSONAL -> Sentence.Personal(people)
            MODE_SHARED_BY_SITE -> Sentence.SharedBySite
            TeamState.MODE_SHARED -> Sentence.Shared(people)
            else -> null
        }

    const val MODE_MIXED = "mixed"
    const val MODE_OWN = "own"
    const val MODE_SHARED_BY_SITE = "shared_by_site"

    /** Compact read-mode label shown on the F4 quiet status bar (TeamText.compactReadMode). */
    enum class CompactMode { SHARED, RECEIPTS, PERSONAL, MIXED, OWN }

    fun compactMode(sentence: Sentence): CompactMode =
        when (sentence) {
            is Sentence.Shared, Sentence.SharedBySite -> CompactMode.SHARED
            is Sentence.Receipts -> CompactMode.RECEIPTS
            is Sentence.Personal -> CompactMode.PERSONAL
            is Sentence.Mixed, Sentence.MixedFolders -> CompactMode.MIXED
            is Sentence.Own -> CompactMode.OWN
        }

    sealed interface Title {
        val team: String

        /** "The team folders of Harbor Dispatch." */
        data class TopFolder(
            override val team: String,
        ) : Title

        /** "Team folder of Harbor Dispatch." */
        data class Folder(
            override val team: String,
        ) : Title

        /** "Team site of Harbor Dispatch, in City Hall." */
        data class SiteIn(
            override val team: String,
            val folder: String,
        ) : Title

        /** "Team site of Harbor Dispatch." for a site placed straight in the top level folder. */
        data class Site(
            override val team: String,
        ) : Title
    }

    data class Banner(
        val title: Title,
        val sentence: Sentence,
        val assigned: List<Name>,
        val assigneeIds: List<Long>,
    )

    /**
     * The banner at the top of a team folder's or team site's stories, or null when there is none to show. folder is the
     * team folder (a site's: the team folder it is in, or the top level folder). people, for a site, is everyone who
     * reads it with the team, whose reads the team records in read receipts, or who gets its folder in personal mode; a
     * folder counts its audience unless riverReading counted who reads all of its sites with the team.
     */
    fun banner(
        site: Boolean,
        folder: TeamFolder,
        mode: String,
        people: Int?,
        sharedSites: Int,
        team: TeamState,
        viewerId: Long?,
    ): Banner? {
        val counted = people ?: audienceCount(folder, team.members)
        val sentence = readSentence(mode, counted, sharedSites) ?: return null
        val title =
            if (site) {
                if (folder.root) Title.Site(team.teamName) else Title.SiteIn(team.teamName, folder.title)
            } else {
                if (folder.root) Title.TopFolder(team.teamName) else Title.Folder(team.teamName)
            }
        val assigned =
            folder.assignees.mapNotNull { userId ->
                if (userId == viewerId) Name.You else team.member(userId)?.let { Name.Username(it.username) }
            }
        return Banner(title, sentence, assigned, folder.assignees)
    }

    /**
     * How a team folder's folders are read, by its own mode and those of the folders inside it: that mode when they all
     * agree, MODE_MIXED when some share their reads and some don't, MODE_OWN when none does but they differ.
     */
    fun folderMode(
        folder: TeamFolder,
        folders: Collection<TeamFolder>,
    ): String {
        val modes = linkedSetOf(folder.readMode)
        for (other in folders) {
            val inside = other.path.size >= folder.path.size && folder.path.indices.all { other.path[it] == folder.path[it] }
            if (inside) modes += other.readMode
        }
        if (modes.size == 1) return modes.first()
        return if (TeamState.MODE_SHARED in modes) MODE_MIXED else MODE_OWN
    }

    data class RiverReading(
        val mode: String,
        val sharedSites: Int,
        val people: Int? = null,
    )

    /**
     * How a team folder's river is read by the viewer, by the modes its sites are read in for them (team_sites): a site
     * that isn't there sits only in personal folders for them. A site of a personal folder that the viewer also gets in a
     * shared folder elsewhere is read with the team here too, so the river is never said to be more private than its
     * least private site. A number of people is said only when every site is shared with the same teammates.
     */
    fun riverReading(
        folder: TeamFolder,
        folders: Collection<TeamFolder>,
        feedIds: Collection<String>,
        sites: Map<String, String>,
        siteReaders: Map<String, List<Long>>,
    ): RiverReading {
        val distinct = feedIds.distinct()
        if (distinct.isEmpty()) return RiverReading(folderMode(folder, folders), 0)
        val counts = mutableMapOf(TeamState.MODE_SHARED to 0, TeamState.MODE_RECEIPTS to 0, TeamState.MODE_PERSONAL to 0)
        for (feedId in distinct) {
            val mode = sites[feedId]
            val key = if (mode == TeamState.MODE_SHARED || mode == TeamState.MODE_RECEIPTS) mode else TeamState.MODE_PERSONAL
            counts[key] = counts.getValue(key) + 1
        }
        val found = counts.filterValues { it > 0 }.keys
        val shared = counts.getValue(TeamState.MODE_SHARED)
        val mode =
            when {
                found.size == 1 -> found.first()
                shared > 0 -> MODE_MIXED
                else -> MODE_OWN
            }
        if (mode != TeamState.MODE_SHARED) return RiverReading(mode, shared)
        val readerSets = distinct.map { siteReaders[it].orEmpty().toSortedSet() }
        return if (readerSets.all { it == readerSets[0] }) {
            RiverReading(mode, shared, readerSets[0].size.takeIf { it > 0 })
        } else {
            RiverReading(MODE_SHARED_BY_SITE, shared)
        }
    }

    /** How many of a folder's own sites the viewer reads in a more shared mode than the folder's, because a shared or
     * read receipts folder they also get holds them too. */
    fun moreSharedCount(
        mode: String,
        feedIds: Collection<String>,
        sites: Map<String, String>,
    ): Int {
        val rank = mapOf(TeamState.MODE_PERSONAL to 0, TeamState.MODE_RECEIPTS to 1, TeamState.MODE_SHARED to 2)
        val folderRank = rank[mode] ?: 2
        return feedIds.distinct().count { feedId -> sites[feedId]?.let { (rank[it] ?: -1) > folderRank } == true }
    }

    data class ModeMark(
        val mode: String,
        val moreShared: Int,
    )

    /** The small mark after a read receipts or personal folder's name in the feed list; shared, the default, has none. */
    fun modeMark(
        mode: String,
        moreShared: Int,
    ): ModeMark? = if (mode == TeamState.MODE_RECEIPTS || mode == TeamState.MODE_PERSONAL) ModeMark(mode, moreShared) else null

    /** How many teammates a bulk mark as read of these sites reaches: everyone who reads any of them with the team
     * (team_site_readers), counted once across the sites, never the viewer. */
    fun markReach(
        feedIds: Collection<String>,
        siteReaders: Map<String, List<Long>>,
        viewerId: Long?,
    ): Int =
        feedIds
            .flatMap { siteReaders[it].orEmpty() }
            .filter { it != viewerId }
            .toSet()
            .size

    data class Question(
        val teammates: Int,
        val mixed: Boolean,
        /** The site or folder when the whole of it is marked, or null for some of its stories (by days, newer, older). */
        val title: String?,
    )

    /**
     * What a bulk mark as read asks first, or null when it asks nothing new: no team site among these sites, or nobody
     * but the viewer reads them. A mark that also takes sites not read with the team says the team part is the team
     * sites'. A site in a read receipts or personal folder is not in team_site_readers, so marking it asks nothing.
     */
    fun markQuestion(
        feedIds: Collection<String>,
        siteReaders: Map<String, List<Long>>,
        viewerId: Long?,
        title: String?,
    ): Question? {
        val teammates = markReach(feedIds, siteReaders, viewerId)
        if (teammates == 0) return null
        return Question(teammates, feedIds.any { it !in siteReaders }, title)
    }

    /** What was marked, for the notice after it: the whole site or folder, some of its stories, or everything. */
    enum class Scope { ALL, SOME, EVERYTHING }

    data class Notice(
        val undoId: Long,
        val teammates: Int,
        val scope: Scope,
        val title: String?,
    )

    /**
     * The notice after a bulk mark, or null for none: the server's answer (apps/reader/views.py mark_feed_as_read and
     * mark_all_as_read) carries team_undo_id and teammates when it changed team stories. A mark that reached no other
     * teammate gets no notice, as it asked nothing; nor does a failed mark or one that changed no team story.
     */
    fun markNotice(
        code: Int,
        undoId: Long?,
        teammates: Int,
        scope: Scope,
        title: String?,
    ): Notice? {
        if (code < 0 || undoId == null || undoId <= 0 || teammates <= 0) return null
        return Notice(undoId, teammates, scope, title)
    }

    sealed interface UndoResult {
        /** Every site was put back. */
        data object Undone : UndoResult

        /** Some sites were read again since and stay read. */
        data class UndoneExcept(
            val unchangedSites: Int,
        ) : UndoResult

        /** Every site was read again since: nothing changed. */
        data object NothingUndone : UndoResult

        /** The server refused, with its own message for the reason (already undone, expired, not allowed). */
        data class Refused(
            val message: String?,
        ) : UndoResult

        /** No answer came: Undo can be pressed again. */
        data object NoAnswer : UndoResult
    }

    /** What Undo says after POST /team/undo_mark_read (apps/team/views.py undo_mark_read). code is null when no answer
     * came. */
    fun undoResult(
        code: Int?,
        message: String?,
        restoredSites: Int,
        unchangedSites: Int,
    ): UndoResult =
        when {
            code == null -> UndoResult.NoAnswer
            code < 0 -> UndoResult.Refused(message?.takeIf { it.isNotBlank() })
            restoredSites == 0 && unchangedSites > 0 -> UndoResult.NothingUndone
            unchangedSites > 0 -> UndoResult.UndoneExcept(unchangedSites)
            else -> UndoResult.Undone
        }

    /**
     * A story's team_reads with one more reader, or null to leave it as it is: a story without team_reads is no team
     * story here, and a reader already listed keeps their first read, as the server keeps it (apps/team/reads.py
     * write_team_reads), so the viewer's own read isn't listed twice when their own message arrives.
     */
    fun withReader(
        teamReads: List<List<Long>>?,
        userId: Long,
        time: Long,
    ): List<List<Long>>? {
        if (teamReads == null) return null
        if (teamReads.any { it.firstOrNull() == userId }) return null
        return teamReads + listOf(listOf(userId, time))
    }
}
