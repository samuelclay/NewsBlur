package com.newsblur.team

/**
 * TeamChangeOrder.kt: the order the team dialog's Folders and Coverage tabs keep between their reads and their changes
 * (TeamFoldersPane.kt, TeamCoverageSource.kt). Every change is counted while it is out, a change to the folders and a
 * new stale days setting alike, so:
 * - a read of the folders asked before a change went out is dropped, since the change's answer is newer;
 * - a read of Coverage asked before a change, or while one was out, is dropped, and Coverage is read again once every
 *   change is in;
 * - a change's answer is drawn only when no newer change went out after it.
 * What the tabs hold depends on the viewer's team and role (apps/team/views.py folders and coverage answer each role
 * with what it may see), so when GET /team/ answers with another team or role, every read and change still out is
 * dropped when it answers.
 */
class TeamChangeOrder {
    /** A read as it was asked: the reader, the changes sent and the changes out then. */
    class Read internal constructor(
        internal val reader: Int,
        internal val sent: Int,
        internal val out: Int,
    )

    /** A change as it went out. */
    class Change internal constructor(
        internal val reader: Int,
        internal val sent: Int,
    )

    enum class Answer {
        // TeamChangeOrder.kt: the newest change's answer, drawn.
        NEWEST,

        // TeamChangeOrder.kt: an answer a newer change will replace.
        OLDER,

        // TeamChangeOrder.kt: an answer for the team or role the viewer had before.
        DROPPED,
    }

    private var readFor: Pair<Long, String>? = null
    private var reader = 0
    private var sent = 0
    private var out = 0
    private var coverageAfter = false

    /** Whether the folders are read again once every change is in: changes overlapped, or a teammate's came between. */
    var overlapped = false

    val changing: Boolean get() = out > 0

    /** The team and role GET /team/ answered with. True when they changed, and everything still out is dropped. */
    fun teamRead(
        teamId: Long,
        role: String,
    ): Boolean {
        val next = teamId to role
        val changed = readFor != null && readFor != next
        readFor = next
        if (changed) {
            reader++
            out = 0
            overlapped = false
            coverageAfter = false
        }
        return changed
    }

    fun read(): Read = Read(reader, sent, out)

    fun foldersReadStands(read: Read): Boolean = read.reader == reader && read.sent == sent

    fun coverageReadStands(read: Read): Boolean = foldersReadStands(read) && read.out == 0

    fun change(): Change {
        sent++
        out++
        if (out > 1) overlapped = true
        return Change(reader, sent)
    }

    fun answered(change: Change): Answer {
        if (change.reader != reader) return Answer.DROPPED
        out--
        return if (change.sent == sent) Answer.NEWEST else Answer.OLDER
    }

    /** Asks for Coverage to be read: true to read it now, or false when it waits until every change is in. */
    fun readCoverageNow(): Boolean {
        if (out == 0) return true
        coverageAfter = true
        return false
    }

    /** Once every change is in, whether Coverage waits to be read again; asking takes the wait away. */
    fun coverageDue(): Boolean {
        if (out > 0 || !coverageAfter) return false
        coverageAfter = false
        return true
    }
}
