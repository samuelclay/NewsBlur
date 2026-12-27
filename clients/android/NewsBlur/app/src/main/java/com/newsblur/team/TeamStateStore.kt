package com.newsblur.team

import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.preference.PrefsRepo

/**
 * TeamStateStore.kt: the team the last feed list described (TeamState.kt), held in memory for the feed list, the story
 * lists, the reading view and marking, and kept in the local database's sync_metadata table so the app reads offline.
 * SyncService.kt replaces it on every feed list sync. A preference says whether a team is stored, so on launch an
 * account on no team reads nothing from the database for it, and every caller sees null and leaves the app as it was.
 */
object TeamStateStore {
    @Volatile
    private var state: TeamState? = null

    @Volatile
    private var loaded = false

    // TeamStateStore.kt: usernames of people who read team stories and have left the team, from story list answers
    // (team_former_readers in apps/reader/views.py load_single_feed and load_river_stories__redis). Kept for this run.
    @Volatile
    private var formerReaders: Map<String, String> = emptyMap()

    // TeamStateStore.kt: live Reading together state overlaid from realtime messages and in-app settings toggles.
    // Null until seeded by replace() or updated by a live presence message, so removing the last live entry
    // keeps an empty map instead of falling back to stale state.teamPresence.
    @Volatile
    private var livePresence: Map<Long, TeamPresenceEntry>? = null

    @Volatile
    private var presenceHiddenOverride: Boolean? = null

    @Volatile
    private var awaySinceOverride: Pair<Boolean, Long?> = false to null

    @Volatile
    private var awayHoursOverride: Int? = null

    @Volatile
    private var noticesUnreadOverride: Int? = null

    @Volatile
    private var savedSummaryOverride: TeamSavedSummary? = null

    @Volatile
    private var liveHandoffs: Map<Long, TeamHandoffNote> = emptyMap()

    @Volatile
    private var liveHandoffsInitialized = false

    // TeamStateStore.kt: one more with every account reset (clear), so a feed list asked for before a sign out is never
    // kept after it, even when the same account signs in again before that answer arrives.
    @Volatile
    private var generation = 0L

    /** The team, or null on no team. Reads the stored team once per process when the preference says there is one. */
    @JvmStatic
    fun current(
        dbHelper: BlurDatabaseHelper,
        prefsRepo: PrefsRepo,
    ): TeamState? {
        if (!loaded) {
            synchronized(this) {
                if (!loaded) {
                    state = if (prefsRepo.hasStoredTeamState()) TeamState.fromStoredJson(dbHelper.getTeamStateJson()) else null
                    loaded = true
                }
            }
        }
        return state
    }

    /** The team as last read, without reading the database: for views drawn on the main thread after a load. */
    @JvmStatic
    fun peek(): TeamState? = state

    /**
     * The team as last read while it is still the team with this id, or null: a dialog opened for one team
     * (TeamActionDialogFragment.kt, MoveToTeamDialogFragment.kt) never acts for another a feed list sync brought in.
     */
    @JvmStatic
    fun peek(teamId: Long): TeamState? = state?.takeIf { it.teamId == teamId }

    /** The store's generation: SyncService.kt reads it before it asks for the feed list it will hand to replace. */
    @JvmStatic
    fun generation(): Long = generation

    /**
     * A feed list sync's team, or null for none. Called by SyncService.kt after it saved the feed list, with the
     * generation it read before asking for that feed list: if the account was reset since, the team belongs to the
     * account that signed out and is dropped. The database lock comes first, as in BlurDatabaseHelper.java
     * dropAndRecreateTables, which clears this store while holding it: taking them in the other order lets a sign out
     * during a sync wait on each other for ever. The generation is checked under both, so a reset can't come between.
     */
    @JvmStatic
    fun replace(
        team: TeamState?,
        askedAt: Long,
        dbHelper: BlurDatabaseHelper,
        prefsRepo: PrefsRepo,
    ) {
        synchronized(BlurDatabaseHelper.RW_MUTEX) {
            synchronized(this) {
                if (askedAt != generation) return
                val wasStored = prefsRepo.hasStoredTeamState()
                if (team != null) {
                    dbHelper.setTeamStateJson(team.toStoredJson())
                    if (!wasStored) prefsRepo.setHasStoredTeamState(true)
                } else if (wasStored) {
                    dbHelper.setTeamStateJson(null)
                    prefsRepo.setHasStoredTeamState(false)
                }
                state = team
                loaded = true
                livePresence = team?.teamPresence
                presenceHiddenOverride = null
                awaySinceOverride = false to null
                awayHoursOverride = null
                noticesUnreadOverride = null
                savedSummaryOverride = null
                liveHandoffs = team?.teamHandoffs.orEmpty()
                liveHandoffsInitialized = team != null
            }
        }
    }

    /** Forget the team when the account's data is wiped (BlurDatabaseHelper.java dropAndRecreateTables). */
    @JvmStatic
    fun clear() {
        synchronized(this) {
            generation += 1
            state = null
            loaded = false
            formerReaders = emptyMap()
            livePresence = null
            presenceHiddenOverride = null
            awaySinceOverride = false to null
            awayHoursOverride = null
            noticesUnreadOverride = null
            savedSummaryOverride = null
            liveHandoffs = emptyMap()
            liveHandoffsInitialized = false
        }
    }

    @JvmStatic
    fun presence(): Map<Long, TeamPresenceEntry> =
        livePresence ?: state?.teamPresence.orEmpty()

    @JvmStatic
    fun isPresenceHidden(): Boolean = presenceHiddenOverride ?: (state?.teamPresenceHidden == true)

    @JvmStatic
    fun awaySince(): Long? = if (awaySinceOverride.first) awaySinceOverride.second else state?.teamAwaySince

    @JvmStatic
    fun awayHours(): Int = awayHoursOverride ?: (state?.teamAwayHours ?: 8)

    @JvmStatic
    fun noticesUnread(): Int = noticesUnreadOverride ?: (state?.teamNoticesUnread ?: 0)

    @JvmStatic
    fun savedSummary(): TeamSavedSummary = savedSummaryOverride ?: (state?.teamSaved ?: TeamSavedSummary())

    @JvmStatic
    fun updatePresence(
        userId: Long,
        place: String,
        atSeconds: Long,
    ) {
        synchronized(this) {
            val base = presence().toMutableMap()
            if (place == "none") base.remove(userId) else base[userId] = TeamPresenceEntry(place, atSeconds)
            livePresence = base
        }
    }

    @JvmStatic
    fun setPresenceHidden(hidden: Boolean) {
        synchronized(this) { presenceHiddenOverride = hidden }
    }

    @JvmStatic
    fun setAwaySince(since: Long?) {
        synchronized(this) { awaySinceOverride = true to since }
    }

    @JvmStatic
    fun setAwayHours(hours: Int) {
        synchronized(this) { awayHoursOverride = hours.coerceAtLeast(1) }
    }

    @JvmStatic
    fun setNoticesUnread(count: Int) {
        synchronized(this) { noticesUnreadOverride = count.coerceAtLeast(0) }
    }

    @JvmStatic
    fun incrementNoticesUnread() {
        synchronized(this) { noticesUnreadOverride = noticesUnread() + 1 }
    }

    @JvmStatic
    fun updateSavedSummary(summary: TeamSavedSummary?) {
        if (summary != null) synchronized(this) { savedSummaryOverride = summary }
    }

    @JvmStatic
    fun handoffs(): Map<Long, TeamHandoffNote> =
        if (liveHandoffsInitialized) liveHandoffs else state?.teamHandoffs.orEmpty()

    @JvmStatic
    fun handoffForFolder(folderId: Long?): TeamHandoffNote? = folderId?.let { handoffs()[it] }

    @JvmStatic
    fun updateHandoff(
        folderId: Long,
        note: TeamHandoffNote?,
    ) {
        synchronized(this) {
            val base = handoffs().toMutableMap()
            if (note == null) base.remove(folderId) else base[folderId] = note
            liveHandoffs = base
            liveHandoffsInitialized = true
        }
    }

    @JvmStatic
    fun timeOff(): List<TeamTimeOff> = state?.teamTimeOff.orEmpty()

    /** Returns the team_place query param value for page 1 of a team folder or site fetch, or null when suppressed. */
    @JvmStatic
    fun teamPlaceFor(
        feedId: String?,
        folderPath: List<String>?,
    ): String? {
        val team = state ?: return null
        if (isPresenceHidden()) return null
        if (!folderPath.isNullOrEmpty()) {
            val folder = team.folderAtPath(folderPath) ?: return null
            if (folder.readMode == TeamState.MODE_PERSONAL || folder.id == null) return null
            return "folder:${folder.id}"
        }
        if (!feedId.isNullOrEmpty() && team.isTeamSite(feedId) && team.siteMode(feedId) != TeamState.MODE_PERSONAL) {
            return "feed:$feedId"
        }
        return null
    }

    @JvmStatic
    fun formerReaders(): Map<String, String> = formerReaders

    @JvmStatic
    fun addFormerReaders(names: Map<String, String>?) {
        if (names.isNullOrEmpty()) return
        synchronized(this) { formerReaders = formerReaders + names }
    }
}
