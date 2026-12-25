package com.newsblur.relevance

import com.newsblur.R

/**
 * RelevancePress.kt: More like this and Less like this, the presses that teach relevance which stories a person wants
 * more or less of (the web's common/relevance_press.js, POST /relevance/feedback). A press is the account's own on a
 * site of its own, and the team's on a team site, where any teammate's press teaches the team. One press, a second
 * press on the other switches in one request, and a press on the same one clears; each offers Undo.
 */
object RelevancePress {
    const val MORE = 1
    const val LESS = -1
    const val NONE = 0

    // RelevancePress.kt: how long the notice after a press offers Undo, in milliseconds.
    const val UNDO_MILLIS = 8_000

    /** The value a press sends: the other choice switches to it, the current one clears. */
    fun nextValue(
        current: Int,
        pressed: Int,
    ): Int = if (current == pressed) NONE else pressed

    /**
     * What one of the two says on a row's menu and in the open story's menu: the name of its choice, or for the
     * current choice that choosing it clears it. On a team site it is the team's, and the chosen one says who chose
     * it: a teammate by username, the viewer as "You". subtitle is null when it isn't chosen.
     */
    data class Words(
        val title: Int,
        val subtitle: Int?,
        val chooser: String?,
    )

    fun words(
        value: Int,
        current: Int,
        onTeam: Boolean,
        votedBy: String?,
        viewer: String?,
    ): Words {
        val pressed = current == value
        val more = value > 0
        if (!pressed) {
            val title =
                if (onTeam) {
                    if (more) R.string.relevance_more_team else R.string.relevance_less_team
                } else {
                    if (more) R.string.relevance_more else R.string.relevance_less
                }
            return Words(title, null, null)
        }
        val title =
            if (onTeam) {
                if (more) R.string.relevance_clear_more_team else R.string.relevance_clear_less_team
            } else {
                if (more) R.string.relevance_clear_more else R.string.relevance_clear_less
            }
        if (!onTeam || votedBy.isNullOrEmpty()) return Words(title, R.string.relevance_chosen, null)
        if (votedBy == viewer) return Words(title, R.string.relevance_you_chose_team, null)
        return Words(title, R.string.relevance_teammate_chose_team, votedBy)
    }

    /**
     * A press as it goes out: the story, the value it had and the value it leaves, and the list it was made in. scope,
     * personal or team, names the profile a press from "What relevance has learned" is made in (RelevanceLearnedModel.kt);
     * a press from a story's menu has none, and the server keeps it in whichever profile ranks the story's site.
     */
    data class Press(
        val storyHash: String,
        val before: Int,
        val after: Int,
        val snapshot: String? = null,
        val afterStoryHash: String? = null,
        val undo: Boolean = false,
        val undoMoved: String? = null,
        val scope: String? = null,
    )

    /** What a press sends: the story and its new value, from a list in relevance order its snapshot and place, its profile. */
    fun params(press: Press): List<Pair<String, String>> {
        val params = mutableListOf("story_hash" to press.storyHash, "value" to press.after.toString())
        press.snapshot?.let { snapshot ->
            params += "snapshot" to snapshot
            press.afterStoryHash?.let { params += "after_story_hash" to it }
        }
        press.undoMoved?.let { params += "undo_moved" to it }
        press.scope?.let { params += "scope" to it }
        return params
    }

    /**
     * Undo is a press of the value the story had before. Made in a list in relevance order it says it is an Undo,
     * with what the press moved (an empty list included), so the server puts those stories back in that list.
     */
    fun undo(
        press: Press,
        movedJson: String,
    ): Press =
        Press(
            storyHash = press.storyHash,
            before = press.after,
            after = press.before,
            snapshot = press.snapshot,
            undo = true,
            undoMoved = if (press.snapshot != null || movedJson != "[]") movedJson else null,
            scope = press.scope,
        )

    /** What the notice after a saved press says: its words, with how many stories moved, and whether it offers Undo. */
    data class Notice(
        val text: Int,
        val count: Int?,
        val undo: Boolean,
    )

    fun savedNotice(
        press: Press,
        moved: Int,
    ): Notice =
        when {
            press.undo -> Notice(R.string.relevance_undone, null, undo = false)
            press.after == NONE && moved > 0 -> Notice(R.plurals.relevance_cleared_moved, moved, undo = true)
            press.after == NONE ->
                Notice(
                    if (press.before >
                        0
                    ) {
                        R.string.relevance_cleared_more
                    } else {
                        R.string.relevance_cleared_less
                    },
                    null,
                    true,
                )
            press.after > 0 && moved > 0 -> Notice(R.plurals.relevance_moved_up, moved, undo = true)
            press.after > 0 -> Notice(R.string.relevance_got_more, null, undo = true)
            moved > 0 -> Notice(R.plurals.relevance_moved_down, moved, undo = true)
            else -> Notice(R.string.relevance_got_less, null, undo = true)
        }

    /** A teammate's press heard live: "relevance:vote:<story hash>:<value>:<user id>:<username>". */
    data class Vote(
        val storyHash: String,
        val value: Int,
        val userId: Long,
        val username: String,
    )

    fun voteMessage(message: String?): Vote? {
        val prefix = "relevance:vote:"
        if (message == null || !message.startsWith(prefix)) return null
        val parts = message.removePrefix(prefix).split(':')
        if (parts.size < 5 || parts[0].isEmpty() || parts[1].isEmpty()) return null
        val value = parts[2].toIntOrNull()?.takeIf { it in listOf(MORE, LESS, NONE) } ?: return null
        val userId = parts[3].toLongOrNull() ?: return null
        return Vote("${parts[0]}:${parts[1]}", value, userId, parts.drop(4).joinToString(":"))
    }

    /**
     * One entry for each story with a press still out (the web's PressStore): what the server last confirmed, and the
     * reader's latest choice, which every copy of the story shows meanwhile. One request per story goes at a time, from
     * the story list and "What relevance has learned" alike, so the server takes a story's presses in the order they
     * were made: a press made while one is out waits, a newer one replaces it, and once the answer comes it is sent only
     * when it differs from what the server then holds. A failed press with no newer one waiting puts every copy back to
     * what the server holds. It also knows the newest press sent from a list in relevance order: only that press's
     * answer moves stories and sets the counts, so an earlier press of another story answered late can't put back an
     * order or counts a newer one changed. Presses are made on the main thread and teammates' presses are heard on the
     * realtime thread, so each step holds the store's lock.
     */
    class Store {
        data class Held(
            val value: Int,
            val votedBy: String?,
        )

        private class Entry(
            var confirmed: Held,
            var chosen: Int? = null,
            var sending: Boolean = false,
            var waiting: ((Int) -> Unit)? = null,
            var waitingInList: Boolean = false,
        )

        private val entries = mutableMapOf<String, Entry>()
        private var sequence = 0
        private var newestListPress = 0

        /**
         * The reader chose after for a story; held is what the server holds now, kept only when no press of the story is
         * out. With none out the press goes now: this returns its number, and the caller starts its request with it.
         * With one out it waits (replacing any press already waiting) and this returns null: start is then called with
         * its number once the press out is answered, if the choice still differs from what the server holds. inList: it
         * was made in a list in relevance order, naming the list's snapshot. held is read by the caller before this
         * takes the store's lock, so the store never waits on RelevanceLists.kt's lock while holding its own
         * (RelevanceLists.shownVote takes them the other way round).
         */
        @Synchronized
        fun send(
            storyHash: String,
            after: Int,
            inList: Boolean = false,
            held: Held,
            start: (Int) -> Unit = {},
        ): Int? {
            val entry = entries.getOrPut(storyHash) { Entry(held) }
            entry.chosen = after
            if (entry.sending) {
                entry.waiting = start
                entry.waitingInList = inList
                return null
            }
            return begin(entry, inList)
        }

        private fun begin(
            entry: Entry,
            inList: Boolean,
        ): Int {
            sequence += 1
            entry.sending = true
            if (inList) newestListPress = sequence
            return sequence
        }

        /**
         * What an answer leaves. latest: no newer press of the story was made while it was out, so its notice, or why it
         * failed, is the one to say. held: what the server holds now, which every copy shows when next is null. next: the
         * newer press that goes now, for the caller to start once it has taken this answer.
         */
        data class Answered(
            val latest: Boolean,
            val held: Held,
            val next: (() -> Unit)?,
        )

        /** The server saved the story's press out, and now holds held. Null once the store was cleared meanwhile. */
        @Synchronized
        fun saved(
            storyHash: String,
            held: Held,
        ): Answered? {
            val entry = entries[storyHash] ?: return null
            entry.confirmed = held
            return answered(storyHash, entry)
        }

        /**
         * Whether press number sent, made in a list with pressSnapshot, moves stories and sets the counts: only the
         * newest press made in a list does, answered while the list open (listSnapshot) still holds that snapshot.
         */
        @Synchronized
        fun moves(
            sent: Int,
            pressSnapshot: String?,
            listSnapshot: String?,
        ): Boolean = pressSnapshot != null && sent == newestListPress && pressSnapshot == listSnapshot

        /** The story's press out failed, so the server holds what it last confirmed. Null once the store was cleared. */
        @Synchronized
        fun failed(storyHash: String): Answered? {
            val entry = entries[storyHash] ?: return null
            return answered(storyHash, entry)
        }

        /** A teammate's press heard while one here waits: the server holds theirs now, for a failure to go back to. */
        @Synchronized
        fun heard(
            storyHash: String,
            held: Held,
        ): Boolean {
            val entry = entries[storyHash] ?: return false
            entry.confirmed = held
            return true
        }

        /** The value every copy shows while a press is out or waits, or null when none is. */
        @Synchronized
        fun shown(storyHash: String): Int? = entries[storyHash]?.chosen

        // RelevancePress.kt: the press out was answered. A press that waited goes now when the reader's latest choice
        // still differs from what the server holds; otherwise the story is settled and leaves the store.
        private fun answered(
            storyHash: String,
            entry: Entry,
        ): Answered {
            entry.sending = false
            val waiting = entry.waiting
            entry.waiting = null
            if (waiting != null && entry.chosen != entry.confirmed.value) {
                val number = begin(entry, entry.waitingInList)
                return Answered(latest = false, held = entry.confirmed, next = { waiting(number) })
            }
            entries.remove(storyHash)
            return Answered(latest = waiting == null, held = entry.confirmed, next = null)
        }
    }
}
