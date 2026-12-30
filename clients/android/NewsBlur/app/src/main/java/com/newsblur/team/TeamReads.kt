package com.newsblur.team

/**
 * TeamReads.kt: a story's team_reads as Story.java holds them, [[user id, Unix time], ...], turned into the lists
 * TeamReadStatus.kt reads, and back.
 */
object TeamReads {
    @JvmStatic
    fun toList(teamReads: Array<LongArray>?): List<List<Long>>? = teamReads?.map { it.toList() }

    @JvmStatic
    fun toArray(teamReads: List<List<Long>>?): Array<LongArray>? = teamReads?.map { it.toLongArray() }?.toTypedArray()

    /** The story's team_reads with one more reader, or null to leave them (TeamReadStatus.kt withReader). */
    @JvmStatic
    fun withReader(
        teamReads: Array<LongArray>?,
        userId: Long,
        time: Long,
    ): Array<LongArray>? = toArray(TeamReadStatus.withReader(toList(teamReads), userId, time))
}
