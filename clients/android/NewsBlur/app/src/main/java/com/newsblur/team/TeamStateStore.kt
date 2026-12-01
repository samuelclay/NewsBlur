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

    /**
     * A feed list sync's team, or null for none. Called by SyncService.kt after it saved the feed list. The database lock
     * comes first, as in BlurDatabaseHelper.java dropAndRecreateTables, which clears this store while holding it: taking
     * them in the other order lets a sign-out during a sync wait on each other for ever.
     */
    @JvmStatic
    fun replace(
        team: TeamState?,
        dbHelper: BlurDatabaseHelper,
        prefsRepo: PrefsRepo,
    ) {
        synchronized(BlurDatabaseHelper.RW_MUTEX) {
            synchronized(this) {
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
            }
        }
    }

    /** Forget the team when the account's data is wiped (BlurDatabaseHelper.java dropAndRecreateTables). */
    @JvmStatic
    fun clear() {
        synchronized(this) {
            state = null
            loaded = false
            formerReaders = emptyMap()
        }
    }

    @JvmStatic
    fun formerReaders(): Map<String, String> = formerReaders

    @JvmStatic
    fun addFormerReaders(names: Map<String, String>?) {
        if (names.isNullOrEmpty()) return
        synchronized(this) { formerReaders = formerReaders + names }
    }
}
