package com.newsblur.organize.ai

import com.google.gson.JsonObject

/**
 * ReorganizeDecisions.kt: a reader's tap on the review, sent to POST /reorganize/decisions as one of the contract's
 * intents. The server turns it into decision changes with plan.py's rules and answers with the review they leave; the
 * app never works out what a tap does beyond flipping the control that was tapped.
 */
data class ReorganizeIntent(
    val fields: Map<String, String>,
) {
    fun toJson(): JsonObject = JsonObject().apply { fields.forEach { (key, value) -> addProperty(key, value) } }

    companion object {
        fun toggleMove(id: String) = ReorganizeIntent(mapOf("do" to "toggle_move", "id" to id))

        fun route(
            id: String,
            value: String,
        ) = ReorganizeIntent(mapOf("do" to "route", "id" to id, "value" to value))

        fun chooseFolder(
            id: String,
            key: String,
        ) = ReorganizeIntent(mapOf("do" to "choose_folder", "id" to id, "key" to key))

        fun toggleOp(id: String) = ReorganizeIntent(mapOf("do" to "toggle_op", "id" to id))

        fun dead(
            id: String,
            value: String,
        ) = ReorganizeIntent(mapOf("do" to "dead", "id" to id, "value" to value))

        fun deadGroup(
            group: String,
            value: String,
        ) = ReorganizeIntent(mapOf("do" to "dead_group", "group" to group, "value" to value))

        fun toggleAdd(id: String) = ReorganizeIntent(mapOf("do" to "toggle_add", "id" to id))

        fun toggleIcon(id: String) = ReorganizeIntent(mapOf("do" to "toggle_icon", "id" to id))

        fun bulk(
            folderId: String,
            choice: String,
            filter: String,
        ) = ReorganizeIntent(mapOf("do" to "bulk", "folder_id" to folderId, "choice" to choice, "filter" to filter))

        fun previewChange(
            kind: String,
            id: String,
        ) = ReorganizeIntent(mapOf("do" to "preview_change", "kind" to kind, "id" to id))

        fun level(value: String) = ReorganizeIntent(mapOf("do" to "level", "value" to value))
    }
}

/**
 * The tapped controls drawn ahead of the server's answer, by control: what each shows until the answer that covers
 * it is drawn. Everything else on screen is the last review drawn, untouched.
 */
data class ReviewOverlay(
    val values: Map<String, String> = emptyMap(),
) {
    operator fun plus(entry: Pair<String, String>) = ReviewOverlay(values + entry)

    fun withoutLocks() = ReviewOverlay(values.filterKeys { !it.startsWith(LOCK) })

    fun onlyLocks() = ReviewOverlay(values.filterKeys { it.startsWith(LOCK) })

    private fun flag(
        key: String,
        fallback: Boolean,
    ) = values[key]?.let { it == ON } ?: fallback

    fun moveTurnedDown(move: ReviewMove) = flag(MOVE + move.id, move.turnedDown)

    fun route(move: ReviewMove) = values[ROUTE + move.id] ?: move.route.pressed

    /** The folder a leaving row shows after the reader picked one in the chooser, until the answer says. */
    fun chosenFolder(move: ReviewMove) = values[CHOOSE + move.id]

    fun opApproved(op: ReviewOp) = flag(OP + op.id, op.approved)

    fun deadAction(dead: ReviewDead) = values[DEAD + dead.id] ?: dead.action

    fun deadGroupPressed(group: DeadGroup) = values[DEAD_GROUP + group.group] ?: group.pressed

    fun addRejected(add: ReviewAdd) = flag(ADD + add.id, add.rejected)

    /** "new" or "skipped", the icon's state as the card and the Final preview mark it. */
    fun iconState(icon: ReviewIcon) = values[ICON + icon.id] ?: icon.state

    fun level(review: Review) = values[LEVEL] ?: review.suggest.level

    fun previewDeclined(site: PreviewSite) =
        site.change?.let { change -> values[PREVIEW + change.kind + ":" + change.id]?.let { it == ON } } ?: (site.declined != null)

    fun bulkPending(
        folderId: String,
        choice: String,
    ) = values.containsKey(BULK + folderId + ":" + choice)

    fun cardLocked(card: ReviewCard) = flag(LOCK + (folderIdPath(card.folderId)?.let(::folderPathId) ?: card.folderId), card.locked)

    fun setupLock(folder: SetupFolder): String? {
        val flip = values[LOCK + folderPathId(folder.path)] ?: return folder.lock
        return if (flip == ON) "own" else null
    }

    companion object {
        const val ON = "1"
        const val OFF = "0"
        const val MOVE = "move:"
        const val ROUTE = "route:"
        const val CHOOSE = "choose:"
        const val OP = "op:"
        const val DEAD = "dead:"
        const val DEAD_GROUP = "dead_group:"
        const val ADD = "add:"
        const val ICON = "icon:"
        const val LEVEL = "level"
        const val PREVIEW = "preview:"
        const val BULK = "bulk:"
        const val LOCK = "lock:"

        fun on(value: Boolean) = if (value) ON else OFF
    }
}

/** What goes out next: every intent queued since the last request, or the latest lock list. */
sealed interface Outgoing {
    data class Decisions(
        val intents: List<ReorganizeIntent>,
    ) : Outgoing

    data class Locks(
        val skip: List<List<String>>,
    ) : Outgoing
}

/**
 * ReorganizeDecisions.kt: one request at a time. Taps made while a request is out wait here and go together in the
 * next one; lock changes wait as the latest full lock list. An answer is drawn only once nothing newer waits, which
 * is also when the drawn-ahead controls are let go, so the screen never flickers back to a state the reader already
 * tapped past.
 */
class ReorganizeQueue {
    private val intents = mutableListOf<ReorganizeIntent>()
    private var locks: List<List<String>>? = null

    var sending: Boolean = false
        private set

    var overlay: ReviewOverlay = ReviewOverlay()
        private set

    val idle: Boolean get() = !sending && intents.isEmpty() && locks == null

    fun add(
        intent: ReorganizeIntent,
        drawn: Pair<String, String>?,
    ) {
        intents += intent
        if (drawn != null) overlay += drawn
    }

    fun saveLocks(
        skip: List<List<String>>,
        drawn: Pair<String, String>?,
    ) {
        locks = skip
        if (drawn != null) overlay += drawn
    }

    /** The next request, or null while one is out or nothing waits. Decisions go before locks. */
    fun next(): Outgoing? {
        if (sending) return null
        val outgoing =
            when {
                intents.isNotEmpty() -> Outgoing.Decisions(intents.toList()).also { intents.clear() }
                locks != null -> Outgoing.Locks(locks!!).also { locks = null }
                else -> return null
            }
        sending = true
        return outgoing
    }

    /** The answer to the request that was out arrived. True when it should be drawn: nothing newer waits. */
    fun answered(): Boolean {
        sending = false
        if (intents.isNotEmpty() || locks != null) return false
        overlay = ReviewOverlay()
        return true
    }

    /** The decisions request was refused or failed: the taps waiting behind it go too, as the web's save does. */
    fun decisionsFailed() {
        sending = false
        intents.clear()
        overlay = if (locks != null) overlay.onlyLocks() else ReviewOverlay()
    }

    fun locksFailed() {
        sending = false
        locks = null
        overlay = if (intents.isNotEmpty()) overlay.withoutLocks() else ReviewOverlay()
    }

    /** A new proposal or a screen the queue no longer belongs to: nothing still waiting is sent. */
    fun reset() {
        intents.clear()
        locks = null
        overlay = ReviewOverlay()
    }

    /**
     * The tab moved to the other scope's folders (ReorganizeViewModel.kt resetRun), which lets go of the request that
     * was out too: its answer is about the scope left, so none is awaited.
     */
    fun clear() {
        reset()
        sending = false
    }
}
