package com.newsblur.realtime

import com.newsblur.team.TeamState

/**
 * TeamSiteFollow.kt: when a team site the open story list shows changed as a whole (a teammate's mark as read, mark
 * unread by days or Undo, or this person's on another device), which sites to follow and what the server's answer says
 * about each stored story, the rules of the web's common/team_read_status.js (heard_story_message,
 * feed_message_is_single_read, bulk_change_sites, unread_answer, followed_read_status). RealtimeUpdates.kt asks the
 * server for those sites' unread stories and stores what the answer says.
 *
 * A single read or unread of a team site's stories tells everyone who reads the site story:read or story:unread for
 * each story and feed:<site> once, from one request: the story messages first and then feed: for a read
 * (apps/reader/views.py mark_story_hashes_as_read), feed: first for an unread (mark_story_hash_as_unread). A change to
 * a whole site sends feed:, refresh: or reload:feeds and no story message (apps/team/reads.py publish_sites_changed).
 * So a site's feed: is a single read's own only when the site's last message was a story message still waiting for
 * its feed:, and a story:unread heard just after a feed: belongs to that feed:'s request.
 */
object TeamSiteFollow {
    /** How far apart the messages of one single read or unread can be heard. */
    const val STORY_MESSAGE_MILLIS = 3_000L

    /** How many of a site's unread stories the server lists at most (apps/reader/models.py UserSubscription.story_hashes). */
    const val UNREAD_HASHES_PER_SITE = 500

    /** Each team site's last message, to tell a single read's own feed: from a change to the whole site. */
    class Messages {
        private enum class Kind { STORY, FEED, PAIR }

        private class Last(
            val kind: Kind,
            val at: Long,
        )

        private val last = HashMap<String, Last>()

        /** A story of the site was read (unread false) or unread on its own, at now. */
        fun heardStoryMessage(
            feedId: String,
            now: Long,
            unread: Boolean,
        ) {
            val previous = last[feedId]
            val joinsFeed = unread && previous != null && previous.kind != Kind.STORY && now - previous.at < STORY_MESSAGE_MILLIS
            last[feedId] = Last(if (joinsFeed) Kind.PAIR else Kind.STORY, now)
        }

        /**
         * Whether the site's feed:, heard at now, is a single read's own, which the open list followed story by story
         * already. Each story message pairs with one feed: at most, so a change to the whole site heard right after a
         * single read is followed, and one heard between a single read's story messages and its feed: takes that feed:'s
         * place, and the single read's own feed:, heard after it, is followed instead.
         */
        fun feedMessageIsSingleRead(
            feedId: String,
            now: Long,
        ): Boolean {
            val previous = last[feedId]
            val single = previous != null && previous.kind == Kind.STORY && now - previous.at < STORY_MESSAGE_MILLIS
            last[feedId] = Last(if (single) Kind.PAIR else Kind.FEED, now)
            return single
        }
    }

    /**
     * The sites to follow after feed:, refresh: or reload:feeds (null feedIds, every team site): the team's sites in
     * any read mode the open list shows, each once. The person's own sites are never followed, so an account on no team
     * asks nothing new.
     */
    fun sites(
        feedIds: List<String>?,
        team: TeamState,
        openListShows: (String) -> Boolean,
    ): List<String> =
        (feedIds ?: (team.siteModes ?: team.sites).keys.toList()).distinct().filter { team.isTeamSite(it) && openListShows(it) }

    /**
     * What the server's unread stories of the followed sites say (apps/reader/views.py unread_story_hashes with
     * include_timestamps, newest first): each listed story is unread. A list shorter than [UNREAD_HASHES_PER_SITE]
     * holds every unread story of its site, so a stored story it leaves out is read. A full one holds only those down
     * to its oldest story, its edge, so it speaks only for a story strictly newer than the edge (one with the edge's
     * own time may have been cut off with others of that second). A site the answer leaves out says nothing: asked
     * among others, the server leaves out a site whose unread stories are all hidden by training, or that has none
     * (UserSubscription.subs_for_feeds), so the answer speaks only for the sites it lists.
     */
    class Answer(
        sites: Collection<String>,
        listed: Map<String, List<Array<String>>>,
    ) {
        private val followed = sites.filter { it in listed }.toSet()

        /** Every story the answer lists unread. */
        val unread: Set<String> =
            followed.flatMap { site -> listed[site].orEmpty().mapNotNull { it.firstOrNull()?.takeIf(String::isNotBlank) } }.toSet()

        // TeamSiteFollow.kt: a full site's edge in milliseconds, or null where some story came without a usable time,
        // so the answer speaks for none of its unlisted stories.
        private val edges: Map<String, Long?> =
            followed
                .filter { listed[it].orEmpty().size >= UNREAD_HASHES_PER_SITE }
                .associateWith { site -> oldestMillis(listed[site].orEmpty()) }

        /** Whether the answer says a stored story of site, dated timestampMillis and not listed, is read. */
        fun speaksForUnlisted(
            site: String,
            timestampMillis: Long,
        ): Boolean {
            if (site !in followed) return false
            if (site !in edges) return true
            val edge = edges[site] ?: return false
            return timestampMillis > edge
        }

        /** The stored unread stories (hash to date in milliseconds) the answer says are read now. */
        fun turnedRead(storedUnread: Map<String, Long>): Set<String> =
            storedUnread
                .filter { (hash, millis) -> hash !in unread && speaksForUnlisted(hash.substringBefore(':'), millis) }
                .keys

        private fun oldestMillis(entries: List<Array<String>>): Long? {
            var oldest: Long? = null
            for (entry in entries) {
                val seconds = entry.getOrNull(1)?.toDoubleOrNull()?.takeIf { it > 0 } ?: return null
                oldest = minOf(oldest ?: Long.MAX_VALUE, (seconds * 1000).toLong())
            }
            return oldest
        }
    }

    /**
     * Whether a follow answer is still the newest word on each of its sites. Each request for a site starts a newer
     * generation, so an answer that comes back after a newer request for the same site went out (a mark, then its Undo)
     * is dropped for that site and the newer one stores. A story message for a site heard after the request went out
     * (a teammate's single read or unread) means the answer may not hold it, so the site is asked about again. Its own
     * lock, which takes no other, lets RealtimeUpdates.kt decide while holding its write lock.
     */
    class Generations {
        enum class Verdict { STORE, SUPERSEDED, ASK_AGAIN }

        private var counter = 0L
        private val asked = HashMap<String, Long>()
        private val heard = HashMap<String, Long>()

        /** A follow request for these sites goes out: its generation. */
        @Synchronized
        fun asking(sites: Collection<String>): Long {
            counter += 1
            sites.forEach { asked[it] = counter }
            return counter
        }

        /** A story of the site was read or unread by its own message. */
        @Synchronized
        fun heardStory(site: String) {
            counter += 1
            heard[site] = counter
        }

        @Synchronized
        fun verdict(
            generation: Long,
            site: String,
        ): Verdict =
            when {
                (asked[site] ?: 0L) > generation -> Verdict.SUPERSEDED
                (heard[site] ?: 0L) > generation -> Verdict.ASK_AGAIN
                else -> Verdict.STORE
            }

        @Synchronized
        fun clear() {
            asked.clear()
            heard.clear()
        }
    }
}
