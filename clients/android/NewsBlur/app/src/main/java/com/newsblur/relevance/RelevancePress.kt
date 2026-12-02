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
     * One entry for each story with presses still out (the web's PressStore): what the server last confirmed, and the
     * latest press still waiting, which every copy of the story shows meanwhile. An answer to an earlier press never
     * undoes a later one, and a failed latest press puts every copy back to what the server holds. It also knows the
     * newest press made in a list in relevance order: only that press's answer moves stories and sets the counts, so an
     * earlier press answered late can't put back an order or counts a newer one changed. Presses are made on the main
     * thread and teammates' presses are heard on the realtime thread, so each step holds the store's lock.
     */
    class Store {
        data class Held(
            val value: Int,
            val votedBy: String?,
        )

        private class Entry(
            var confirmed: Held,
            var confirmedSequence: Int = 0,
            var pending: Int? = null,
            var pendingSequence: Int = 0,
            var waiting: Int = 0,
        )

        private val entries = mutableMapOf<String, Entry>()
        private var sequence = 0
        private var newestListPress = 0

        /**
         * A press goes out; held is what the server holds now, kept only when no other press of the story waits.
         * inList: it was made in a list in relevance order, naming the list's snapshot. held is read by the caller
         * before this takes the store's lock, so the store never waits on RelevanceLists.kt's lock while holding its
         * own (RelevanceLists.shownVote takes them the other way round).
         */
        @Synchronized
        fun send(
            storyHash: String,
            after: Int,
            inList: Boolean = false,
            held: Held,
        ): Int {
            val entry = entries.getOrPut(storyHash) { Entry(held) }
            sequence += 1
            entry.pending = after
            entry.pendingSequence = sequence
            entry.waiting += 1
            if (inList) newestListPress = sequence
            return sequence
        }

        /**
         * What a saved press's answer may change: latest, it is still the story's latest press, so its notice is the
         * one to show; advanced, no later press of the story was answered before it, so what the server holds now is
         * this answer's value.
         */
        data class Saved(
            val latest: Boolean,
            val advanced: Boolean,
        )

        /** The server saved press number sent, and now holds held. */
        @Synchronized
        fun saved(
            storyHash: String,
            sent: Int,
            held: Held,
        ): Saved {
            val entry = entries[storyHash] ?: return Saved(latest = false, advanced = false)
            val advanced = sent > entry.confirmedSequence
            if (advanced) {
                entry.confirmed = held
                entry.confirmedSequence = sent
            }
            return Saved(answered(storyHash, entry, sent), advanced)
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

        /** A press failed. When it was the latest, every copy goes back to what the server confirmed: returns that. */
        @Synchronized
        fun failed(
            storyHash: String,
            sent: Int,
        ): Held? {
            val entry = entries[storyHash] ?: return null
            val confirmed = entry.confirmed
            return if (answered(storyHash, entry, sent)) confirmed else null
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

        /** The value every copy shows while a press waits, or null when none does. */
        @Synchronized
        fun shown(storyHash: String): Int? = entries[storyHash]?.pending

        private fun answered(
            storyHash: String,
            entry: Entry,
            sent: Int,
        ): Boolean {
            val latest = entry.pendingSequence == sent
            if (latest) entry.pending = null
            entry.waiting -= 1
            if (entry.waiting <= 0) entries.remove(storyHash)
            return latest
        }
    }
}
