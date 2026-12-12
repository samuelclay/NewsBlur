package com.newsblur.relevance

import androidx.annotation.StringRes
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.relevance.RelevanceText.Part
import com.newsblur.relevance.RelevanceText.Phrase
import com.newsblur.relevance.RelevanceWhy.bool
import com.newsblur.relevance.RelevanceWhy.double
import com.newsblur.relevance.RelevanceWhy.int
import com.newsblur.relevance.RelevanceWhy.long
import com.newsblur.relevance.RelevanceWhy.objects
import com.newsblur.relevance.RelevanceWhy.str
import com.newsblur.util.AiCreditsFormat
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneOffset

/**
 * RelevanceLearned.kt: the rules of "What relevance has learned" (RelevanceLearnedActivity.kt), the screen where a
 * person with relevance reviews what it learns from them, in the web's words and order (common/relevance_learned.js).
 * Interests lists what relevance learned the profile wants more and less of (GET /relevance/interests), each edited in
 * place, paused, removed and restored, with one added in the person's own words (POST /relevance/interest), and says
 * when AI matching rests and what it used of the month's credits. More and less lists every press on the profile (GET
 * /relevance/history), What you taught the person's own presses, saves, shares and stories opened (GET
 * /relevance/contributions, each removable with POST /relevance/remove_contribution), and Sites, read only, the sites
 * its reading habits rank up or down (GET /relevance/sites). A profile is the person's own ("personal") or, for someone
 * on a team, the team's ("team"). The header (GET /relevance/profile) says what the profile learned from, and Reset
 * (POST /relevance/reset) forgets it once the word is typed. These rules keep no state and need no Context, so unit
 * tests read them; RelevanceLearnedModel.kt keeps the screen's state.
 */
object RelevanceLearned {
    const val PERSONAL = "personal"
    const val TEAM = "team"

    // RelevanceLearned.kt: the longest label and description the server keeps (apps/relevance/interests.py
    // LABEL_CHARS and DESCRIPTION_CHARS), as the fields' own limits; the server checks them again.
    const val LABEL_CHARS = 60
    const val DESCRIPTION_CHARS = 200
    val STRENGTHS = listOf(1, 2, 3)
    const val DEFAULT_STRENGTH = 2

    // RelevanceLearned.kt: a site's affinity runs from -0.5 to 0.5 (apps/relevance/builder.py _affinity).
    private const val AFFINITY_RANGE = 0.5
    private const val MIN_BAR = 2

    // RelevanceLearned.kt: the word a reset is confirmed with (apps/relevance/reset.py confirmed), kept as it is in
    // every language, as the account deletion form keeps "delete".
    const val RESET_WORD = "reset"

    // RelevanceLearned.kt: What you taught shows the first few of the person's presses, then links to More and less.
    const val TAUGHT_PRESSES_SHOWN = 3
    private const val RECENT_MILLIS = 7L * 24 * 60 * 60 * 1000

    /** The tabs, in the web's order: Interests first, so the screen opens on it. */
    enum class Tab(
        @StringRes val title: Int,
    ) {
        INTERESTS(R.string.relevance_tab_interests),
        VOTES(R.string.relevance_tab_votes),
        TAUGHT(R.string.relevance_tab_taught),
        SITES(R.string.relevance_tab_sites),
    }

    /** What a list lists, and where it is asked. MINE is the person's own presses on the team's, asked with mine=1. */
    enum class Kind(
        val path: String,
    ) {
        INTERESTS("/relevance/interests"),
        HISTORY("/relevance/history"),
        MINE("/relevance/history"),
        CONTRIBUTIONS("/relevance/contributions"),
        SITES("/relevance/sites"),
    }

    /**
     * The lists a tab reads on a profile. What you taught on the team's lists the person's own presses from a list of
     * their own (MINE), since the team's newest presses may hold none of theirs.
     */
    fun tabLists(
        tab: Tab,
        scope: String,
    ): List<Kind> =
        when (tab) {
            Tab.INTERESTS -> listOf(Kind.INTERESTS)
            Tab.VOTES -> listOf(Kind.HISTORY)
            Tab.TAUGHT -> listOf(if (scope == TEAM) Kind.MINE else Kind.HISTORY, Kind.CONTRIBUTIONS)
            Tab.SITES -> listOf(Kind.SITES)
        }

    /** The tab and profile the screen opens on: the team's only for someone on a team; the choice is never saved. */
    fun opening(
        tab: String?,
        scope: String?,
        onTeam: Boolean,
    ): Pair<Tab, String> = (Tab.entries.firstOrNull { it.name == tab } ?: Tab.INTERESTS) to (if (scope == TEAM && onTeam) TEAM else PERSONAL)

    /** Who may see the screen and Why: an account with the plan (RelevanceRules.kt hasPlan). */
    fun offersLearned(hasPlan: Boolean): Boolean = hasPlan

    // ===== Rows =====

    sealed interface Row {
        val key: String
    }

    /**
     * A row of More and less from one press. value is what the screen shows now, which a press made here changes, and
     * lastValue the last More or Less, which Undo of a removal sends back. listedDate keeps the row in its group while
     * the screen is open. taken orders a teammate's press the person made theirs here first in What you taught.
     */
    data class PressRow(
        override val key: String,
        val storyHash: String,
        val feedId: String?,
        val title: String,
        val permalink: String,
        var date: String?,
        val listedDate: String?,
        var value: Int,
        var lastValue: Int,
        var userId: Long?,
        var username: String?,
        val storyGone: Boolean,
        var taken: Int = 0,
    ) : Row

    /** A row of What you taught from one contribution: an open and a read of one story are one contribution. */
    data class ContributionRow(
        override val key: String,
        val storyHash: String,
        val feedId: String?,
        val title: String,
        val permalink: String,
        val date: String?,
        val kind: String,
        val seconds: Int?,
        var excluded: Boolean,
    ) : Row

    data class SiteRow(
        override val key: String,
        val feedId: String,
        val affinity: Double,
        val direction: Int,
        val facts: List<Phrase>,
    ) : Row

    /** A story an interest was learned from, and whether it was pressed the interest's way. */
    data class Evidence(
        val storyHash: String,
        val feedId: String?,
        val title: String,
        val permalink: String,
        val value: Int,
        val supports: Boolean,
        val userId: Long?,
        val username: String?,
    )

    data class InterestRow(
        override val key: String,
        val id: String,
        val label: String,
        val description: String,
        val direction: Int,
        val strength: Int,
        val source: String?,
        val setByHand: Boolean,
        val paused: Boolean,
        val removed: Boolean,
        val counts: Boolean,
        val addedBy: Long?,
        val addedByUsername: String?,
        val editedBy: Long?,
        val editedByUsername: String?,
        val evidence: List<Evidence>,
    ) : Row

    /** Where learning interests stands (the interests answer's learning). available null when the server didn't say. */
    data class Learning(
        val available: Boolean?,
        val learnedDate: String?,
        val pressesSince: Int,
        val learnsAfter: Int,
    )

    /** Whether AI matching rests on the profile's credits, and the credits matching stories with interests took this month. */
    data class Matching(
        val available: Boolean?,
        val resting: Boolean,
        val reason: String?,
        val until: String?,
        // RelevanceLearned.kt: credits with their decimals (0.35), 0 when the answer doesn't carry a number.
        val usedMatching: Double,
    )

    /** Why a list, a header or an edit didn't come: the server's own words, else the app's (text), and Try again. */
    data class Failure(
        val message: String?,
        @StringRes val text: Int,
        val retry: Boolean,
    )

    /** One list of a profile: its rows, its paging and, for interests, the revision an edit names. */
    data class Page(
        val rows: List<Row> = emptyList(),
        val feeds: Map<String, String> = emptyMap(),
        val cursor: String? = null,
        val hasMore: Boolean = false,
        val loaded: Boolean = false,
        val loading: Boolean = false,
        val more: Boolean = false,
        val failure: Failure? = null,
        val restarted: Boolean = false,
        val reload: Boolean = false,
        val ownPressCount: Int? = null,
        val ownDelta: Int = 0,
        val ownAsked: Int = 0,
        val sequence: Int = 0,
        val revision: Int = 0,
        val learning: Learning? = null,
        val matching: Matching? = null,
    ) {
        inline fun <reified T : Row> rowsOf(): List<T> = rows.filterIsInstance<T>()
    }

    // RelevanceLearned.kt: a page notes the change the screen's saved presses had made to the person's own count when
    // it was asked (ownAsked), since its own_press_count already holds those (pageLoaded).
    fun pageStarted(
        page: Page,
        more: Boolean,
    ): Page = page.copy(loading = true, failure = null, reload = false, more = more, sequence = page.sequence + 1, ownAsked = page.ownDelta)

    /** What a page asks: the profile, mine=1 for the person's own presses, and the cursor the last page ended at. */
    fun pageParams(
        page: Page,
        kind: Kind,
        scope: String,
        more: Boolean,
    ): List<Pair<String, String>> {
        val params = mutableListOf("scope" to scope)
        if (kind == Kind.MINE) params += "mine" to "1"
        if (more) page.cursor?.let { params += "cursor" to it }
        return params
    }

    private fun pressRow(press: JsonObject): PressRow {
        val hash = str(press, "story_hash").orEmpty()
        val value = int(press, "value") ?: 0
        return PressRow(
            key = hash,
            storyHash = hash,
            feedId = str(press, "story_feed_id"),
            title = str(press, "story_title").orEmpty(),
            permalink = str(press, "story_permalink").orEmpty(),
            date = str(press, "date"),
            listedDate = str(press, "date"),
            value = value,
            lastValue = value,
            userId = long(press, "user_id"),
            username = str(press, "username"),
            storyGone = bool(press, "story_gone"),
        )
    }

    private fun contributionRow(contribution: JsonObject): ContributionRow {
        val hash = str(contribution, "story_hash").orEmpty()
        val kind = str(contribution, "kind").orEmpty()
        return ContributionRow(
            key = "$hash:$kind",
            storyHash = hash,
            feedId = str(contribution, "story_feed_id"),
            title = str(contribution, "story_title").orEmpty(),
            permalink = str(contribution, "story_permalink").orEmpty(),
            date = str(contribution, "date"),
            kind = kind,
            seconds = int(contribution, "seconds"),
            excluded = bool(contribution, "excluded"),
        )
    }

    private fun siteRow(site: JsonObject): SiteRow {
        val feedId = str(site, "feed_id").orEmpty()
        val affinity = double(site, "affinity") ?: 0.0
        return SiteRow(feedId, feedId, affinity, int(site, "direction")?.takeIf { it != 0 } ?: if (affinity > 0) 1 else -1, RelevanceWhy.siteFacts(site))
    }

    private fun interestRow(interest: JsonObject): InterestRow {
        val id = str(interest, "id").orEmpty()
        val strength = int(interest, "strength")
        return InterestRow(
            key = id,
            id = id,
            label = str(interest, "label").orEmpty(),
            description = str(interest, "description").orEmpty(),
            direction = if ((int(interest, "direction") ?: 1) < 0) -1 else 1,
            strength = strength?.takeIf { it in STRENGTHS } ?: DEFAULT_STRENGTH,
            source = str(interest, "source"),
            setByHand = bool(interest, "set_by_hand"),
            paused = bool(interest, "paused"),
            removed = bool(interest, "removed"),
            counts = interest.get("counts")?.let { !(it.isJsonPrimitive && it.asJsonPrimitive.isBoolean && !it.asBoolean) } ?: true,
            addedBy = long(interest, "added_by"),
            addedByUsername = str(interest, "added_by_username"),
            editedBy = long(interest, "edited_by"),
            editedByUsername = str(interest, "edited_by_username"),
            evidence =
                objects(interest, "evidence").map { pressed ->
                    Evidence(
                        storyHash = str(pressed, "story_hash").orEmpty(),
                        feedId = str(pressed, "story_feed_id"),
                        title = str(pressed, "story_title").orEmpty(),
                        permalink = str(pressed, "story_permalink").orEmpty(),
                        value = int(pressed, "value") ?: 0,
                        supports = pressed.get("supports")?.let { !(it.isJsonPrimitive && it.asJsonPrimitive.isBoolean && !it.asBoolean) } ?: true,
                        userId = long(pressed, "user_id"),
                        username = str(pressed, "username"),
                    )
                },
        )
    }

    private fun rowsOf(
        kind: Kind,
        answer: JsonObject,
    ): List<Row> =
        when (kind) {
            Kind.CONTRIBUTIONS -> objects(answer, "contributions").map(::contributionRow)
            Kind.SITES -> objects(answer, "sites").map(::siteRow)
            Kind.INTERESTS -> objects(answer, "interests").map(::interestRow)
            Kind.HISTORY, Kind.MINE -> objects(answer, "presses").map(::pressRow)
        }

    private fun learningOf(answer: JsonObject): Learning? {
        val learning = answer.get("learning") as? JsonObject ?: return null
        return Learning(
            available = learning.get("available")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean,
            learnedDate = str(learning, "learned_date"),
            pressesSince = int(learning, "presses_since") ?: 0,
            learnsAfter = int(learning, "learns_after") ?: 0,
        )
    }

    private fun matchingOf(answer: JsonObject): Matching? {
        val matching = answer.get("matching") as? JsonObject ?: return null
        val used = matching.get("used") as? JsonObject
        return Matching(
            available = matching.get("available")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean,
            resting = bool(matching, "resting"),
            reason = str(matching, "reason"),
            until = str(matching, "until"),
            usedMatching = used?.let { double(it, "relevance_matching") }?.takeIf { it.isFinite() } ?: 0.0,
        )
    }

    private fun feedsOf(answer: JsonObject): Map<String, String> =
        (answer.get("feeds") as? JsonObject)
            ?.entrySet()
            ?.mapNotNull { (id, feed) -> (feed as? JsonObject)?.let { str(it, "feed_title") }?.let { id to it } }
            ?.toMap()
            .orEmpty()

    /**
     * A page arrived. The first page replaces the list, a later one goes after it, leaving out any row already listed.
     * A list ends when the server gives no next cursor. How many of the presses are the person's own comes with the
     * first page only. The interests answer, an edit's answer and an interests_changed refusal alike also say the
     * revision the next edit names, where learning stands and whether AI matching rests.
     */
    fun pageLoaded(
        page: Page,
        kind: Kind,
        answer: JsonObject,
    ): Page {
        val rows = rowsOf(kind, answer)
        val merged =
            if (page.more) {
                val listed = page.rows.map { it.key }.toSet()
                page.rows + rows.filter { it.key !in listed }
            } else {
                rows
            }
        val ownCount = int(answer, "own_press_count")
        val cursor = str(answer, "next_cursor")?.takeIf { it.isNotEmpty() }
        return page.copy(
            rows = merged,
            feeds = (if (page.more) page.feeds else emptyMap()) + feedsOf(answer),
            cursor = cursor,
            hasMore = cursor != null,
            loaded = true,
            loading = false,
            failure = null,
            restarted = if (page.more) false else page.restarted,
            ownPressCount = ownCount ?: page.ownPressCount,
            // RelevanceLearned.kt: the count holds the presses saved before the page was asked; those saved while it was
            // on its way still count on top of it, as the header's pressDelta does.
            ownDelta = if (ownCount != null) page.ownDelta - page.ownAsked else page.ownDelta,
            ownAsked = 0,
            revision = if (kind == Kind.INTERESTS) int(answer, "revision") ?: 0 else page.revision,
            learning = if (kind == Kind.INTERESTS) learningOf(answer) else page.learning,
            matching = if (kind == Kind.INTERESTS) matchingOf(answer) else page.matching,
        )
    }

    /**
     * A page that didn't come. A cursor the server no longer takes starts the list again from the newest, saying so
     * (reload asks for the first page). A refusal says the server's own message and isn't offered again; no answer at
     * all offers Try again.
     */
    fun pageFailed(
        page: Page,
        code: Int?,
        reason: String?,
        message: String?,
    ): Page {
        if (reason == "cursor_expired") return Page(restarted = true, reload = true, sequence = page.sequence + 1)
        val refused = code != null && code < 0 && !message.isNullOrBlank()
        return page.copy(
            loading = false,
            failure = Failure(if (refused) message else null, R.string.relevance_list_failed, retry = !refused),
        )
    }

    /** Who made a press on the team's profile, which anyone on the team can see and change. */
    fun whoPressed(
        row: PressRow,
        viewerId: Long?,
    ): Phrase =
        when {
            row.userId == viewerId -> RelevanceText.of(R.string.relevance_pressed_by_you)
            row.username.isNullOrEmpty() -> RelevanceText.of(R.string.relevance_pressed_by_former)
            else -> RelevanceText.of(R.string.relevance_pressed_by, Part.Text(row.username.orEmpty()))
        }

    /** What a contribution taught: a save, a share, or a story opened (3 seconds or more) or read (30 or more), how long. */
    fun contributionLabel(row: ContributionRow): Phrase {
        if (row.kind == "save") return RelevanceText.of(R.string.relevance_tag_saved)
        if (row.kind == "share") return RelevanceText.of(R.string.relevance_tag_shared)
        val read = row.kind == "read"
        val seconds = row.seconds ?: return RelevanceText.of(if (read) R.string.relevance_tag_read else R.string.relevance_tag_opened)
        if (seconds < 60) {
            return RelevanceText.plural(
                if (read) R.plurals.relevance_read_seconds else R.plurals.relevance_opened_seconds,
                seconds,
                Part.Number(seconds),
            )
        }
        val minutes = Math.round(seconds / 60.0).toInt()
        return RelevanceText.plural(if (read) R.plurals.relevance_read_minutes else R.plurals.relevance_opened_minutes, minutes, Part.Number(minutes))
    }

    /** What you taught lists saves and shares apart from the stories opened, each newest first. */
    fun taughtGroups(rows: List<ContributionRow>): Pair<List<ContributionRow>, List<ContributionRow>> =
        rows.partition { it.kind == "save" || it.kind == "share" }

    data class TaughtPresses(
        val rows: List<PressRow>,
        val count: Int,
        val complete: Boolean,
    )

    /**
     * The person's own presses for What you taught: every press on their own profile, and on the team's only the ones
     * they made. A teammate's press the person made theirs here comes first, the latest taken first. count is how many
     * still stand: the server's own_press_count with the screen's saved presses since, or counted once all are loaded.
     */
    fun taughtPresses(
        page: Page,
        viewerId: Long?,
        scope: String,
    ): TaughtPresses {
        val own = page.rowsOf<PressRow>().filter { scope != TEAM || it.userId == viewerId }
        val taken = own.filter { it.taken > 0 }.sortedByDescending { it.taken }
        val rows = (taken + own.filter { it.taken == 0 }).take(TAUGHT_PRESSES_SHOWN)
        page.ownPressCount?.let { return TaughtPresses(rows, maxOf(0, it + page.ownDelta), complete = true) }
        return TaughtPresses(rows, own.count { it.value != 0 }, complete = page.loaded && !page.hasMore)
    }

    /** The link from What you taught to every press in More and less, with how many once known, none when all show. */
    fun allPressesLink(presses: TaughtPresses): Phrase? {
        if (!presses.complete) return RelevanceText.of(R.string.relevance_all_presses_link)
        if (presses.count <= TAUGHT_PRESSES_SHOWN) return null
        return RelevanceText.plural(R.plurals.relevance_all_presses, presses.count, Part.Number(presses.count))
    }

    /** The server's dates are UTC, with a trailing Z or without one. */
    fun parseMillis(value: String?): Long? {
        if (value.isNullOrBlank()) return null
        return runCatching { Instant.parse(value).toEpochMilli() }.getOrNull()
            ?: runCatching { LocalDateTime.parse(value.removeSuffix("Z")).toInstant(ZoneOffset.UTC).toEpochMilli() }.getOrNull()
    }

    /** The server's day, YYYY-MM-DD, as the day it names. */
    fun parseDay(value: String?): LocalDate? = value?.let { runCatching { LocalDate.parse(it) }.getOrNull() }

    /**
     * More and less groups presses of the last week apart from earlier ones, keeping the server's order, by when each
     * was as listed, so a press made again here keeps its place until the screen opens again. Empty groups are left out.
     */
    fun pressGroups(
        rows: List<PressRow>,
        nowMillis: Long,
    ): List<Pair<Int, List<PressRow>>> {
        val (recent, earlier) = rows.partition { row -> parseMillis(row.listedDate ?: row.date)?.let { nowMillis - it < RECENT_MILLIS } == true }
        return listOfNotNull(
            recent.takeIf { it.isNotEmpty() }?.let { R.string.relevance_this_week to it },
            earlier.takeIf { it.isNotEmpty() }?.let { R.string.relevance_earlier to it },
        )
    }

    /** One calm sentence for a tab with nothing in it, saying how to start. */
    @StringRes
    fun emptyText(
        tab: Tab,
        scope: String,
    ): Int {
        val team = scope == TEAM
        return when (tab) {
            Tab.SITES -> if (team) R.string.relevance_empty_sites_team else R.string.relevance_empty_sites
            Tab.VOTES -> if (team) R.string.relevance_empty_votes_team else R.string.relevance_empty_votes
            else -> if (team) R.string.relevance_empty_taught_team else R.string.relevance_empty_taught
        }
    }

    @StringRes
    fun sitesNote(scope: String): Int = if (scope == TEAM) R.string.relevance_sites_note_team else R.string.relevance_sites_note

    @StringRes
    fun taughtNote(scope: String): Int = if (scope == TEAM) R.string.relevance_taught_note_team else R.string.relevance_taught_note

    /** How wide a site's bar is, in percent: its affinity's strength out of the most there is, never too thin to see. */
    fun barWidth(affinity: Double): Int {
        val strength = minOf(1.0, Math.abs(affinity) / AFFINITY_RANGE)
        return maxOf(MIN_BAR, Math.round(strength * 100).toInt())
    }

    data class SiteShown(
        val feedId: String,
        val title: String,
        val up: Boolean,
        val width: Int,
        val facts: List<Phrase>,
    )

    /** The Sites tab's rows, up apart from down, each in the server's order, named by the reader's own feed list first. */
    fun siteRows(
        page: Page,
        titleOf: (String) -> String?,
    ): Pair<List<SiteShown>, List<SiteShown>> =
        page
            .rowsOf<SiteRow>()
            .map { row ->
                SiteShown(row.feedId, titleOf(row.feedId)?.takeIf { it.isNotEmpty() } ?: page.feeds[row.feedId].orEmpty(), row.direction > 0, barWidth(row.affinity), row.facts)
            }.partition { it.up }

    /** The remove request of a contribution: the story, its kind and the profile, with restore=1 to put it back. */
    fun removeRequest(
        row: ContributionRow,
        scope: String,
        restore: Boolean,
    ): List<Pair<String, String>> {
        val params = mutableListOf("story_hash" to row.storyHash, "kind" to row.kind, "scope" to scope)
        if (restore) params += "restore" to "1"
        return params
    }

    /**
     * A press changed here shows on the copies of its story in the story list when the profile it changed is the one
     * that ranks the story's site there: the team's for a team site, the person's own for one of theirs.
     */
    fun showsOnLoadedStory(
        scope: String,
        isTeamSite: Boolean,
    ): Boolean = if (scope == TEAM) isTeamSite else !isTeamSite

    // ===== Interests =====

    private fun normalized(text: String?): String = text.orEmpty().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    /** One edit of an interest, as the screen makes it; only the fields it changes are set. */
    data class Edit(
        val action: String,
        val interestId: String? = null,
        val text: String? = null,
        val label: String? = null,
        val description: String? = null,
        val direction: Int? = null,
        val strength: Int? = null,
    )

    /**
     * What one edit sends (apps/relevance/views.py interest): the profile, the revision of the last answer the list
     * took, the action, and for it the interest and the fields it changes. More and Less go as 1 and -1 and a strength
     * as 1 to 3. An add sends the text as typed, its spaces collapsed, More or Less and a strength.
     */
    fun interestRequest(
        edit: Edit,
        scope: String,
        revision: Int,
    ): List<Pair<String, String>> {
        val params = mutableListOf("scope" to scope, "revision" to revision.toString(), "action" to edit.action)
        edit.interestId?.let { params += "interest_id" to it }
        if (edit.action == "add") {
            params += "text" to normalized(edit.text)
            params += "direction" to if ((edit.direction ?: 1) < 0) "-1" else "1"
            params += "strength" to (edit.strength?.takeIf { it in STRENGTHS } ?: DEFAULT_STRENGTH).toString()
        } else if (edit.action == "edit") {
            edit.label?.let { params += "label" to normalized(it) }
            edit.description?.let { params += "description" to normalized(it) }
            edit.direction?.let { params += "direction" to if (it < 0) "-1" else "1" }
            edit.strength?.let { params += "strength" to it.toString() }
        }
        return params
    }

    /** What is typed in the add field, More and Some until chosen otherwise. */
    data class AddDraft(
        val text: String = "",
        val direction: Int = 1,
        val strength: Int = DEFAULT_STRENGTH,
    )

    /** The add, from what is typed in its field, or null while nothing is. */
    fun addEdit(draft: AddDraft): Edit? {
        if (normalized(draft.text).isEmpty()) return null
        return Edit("add", text = draft.text, direction = draft.direction, strength = draft.strength)
    }

    data class EditorDraft(
        val label: String,
        val description: String,
    )

    /**
     * The edit Save makes from a label and description changed in place: only the fields the reader changed since the
     * editor opened (opened), or null when they changed none. A field left as it was is never sent, so it can't put
     * back what it said before a teammate changed it.
     */
    fun editorEdit(
        interestId: String,
        opened: EditorDraft,
        draft: EditorDraft,
    ): Edit? {
        val label = draft.label.takeIf { normalized(it) != normalized(opened.label) }
        val description = draft.description.takeIf { normalized(it) != normalized(opened.description) }
        if (label == null && description == null) return null
        return Edit("edit", interestId = interestId, label = label, description = description)
    }

    /**
     * An open editor once the list holds the interest as it is now (after interests_changed, say): a field the reader
     * left as it was when the editor opened follows the row, in both what the editor opened with and what it holds; a
     * field they changed keeps what they typed. Returns (opened, draft).
     */
    fun editorFollows(
        opened: EditorDraft,
        draft: EditorDraft,
        row: InterestRow,
    ): Pair<EditorDraft, EditorDraft> {
        val labelKept = normalized(draft.label) == normalized(opened.label)
        val descriptionKept = normalized(draft.description) == normalized(opened.description)
        return EditorDraft(if (labelKept) row.label else opened.label, if (descriptionKept) row.description else opened.description) to
            EditorDraft(if (labelKept) row.label else draft.label, if (descriptionKept) row.description else draft.description)
    }

    /** An interest as the tab shows it while an edit of it waits: as the edit leaves it, so a choice shows at once. */
    fun interestShown(
        row: InterestRow,
        edit: Edit?,
    ): InterestRow {
        if (edit == null || edit.interestId != row.id) return row
        return when (edit.action) {
            "edit" ->
                row.copy(
                    direction = edit.direction ?: row.direction,
                    strength = edit.strength ?: row.strength,
                    label = edit.label?.let(::normalized) ?: row.label,
                    description = edit.description?.let(::normalized) ?: row.description,
                )
            "pause", "resume" -> row.copy(paused = edit.action == "pause")
            "remove", "restore" -> row.copy(removed = edit.action == "remove")
            else -> row
        }
    }

    /** The interests that count or are paused, apart from the removed ones, each as a waiting edit leaves it. */
    fun interestGroups(
        rows: List<InterestRow>,
        pending: Edit?,
    ): Pair<List<InterestRow>, List<InterestRow>> = rows.map { interestShown(it, pending) }.partition { !it.removed }

    private enum class Person { YOU, FORMER, TEAMMATE }

    private fun person(
        userId: Long?,
        username: String?,
        viewerId: Long?,
    ): Person =
        when {
            userId == viewerId -> Person.YOU
            username.isNullOrEmpty() -> Person.FORMER
            else -> Person.TEAMMATE
        }

    /**
     * Where an interest came from: added by someone, or learned from the profile's presses, and who changed it last
     * when that isn't whoever added it (the server sets edited_by on every edit, a pause and a removal among them).
     */
    fun interestWho(
        row: InterestRow,
        viewerId: Long?,
        scope: String,
    ): List<Phrase> {
        val parts = mutableListOf<Phrase>()
        val added = row.source == "added"
        if (added && row.addedBy != null) {
            parts +=
                when (person(row.addedBy, row.addedByUsername, viewerId)) {
                    Person.YOU -> RelevanceText.of(R.string.relevance_added_by_you)
                    Person.FORMER -> RelevanceText.of(R.string.relevance_added_by_former)
                    Person.TEAMMATE -> RelevanceText.of(R.string.relevance_added_by, Part.Text(row.addedByUsername.orEmpty()))
                }
        } else {
            parts += RelevanceText.of(if (scope == TEAM) R.string.relevance_learned_from_team else R.string.relevance_learned_from_yours)
        }
        if (row.editedBy != null && (!added || row.editedBy != row.addedBy)) {
            parts +=
                when (person(row.editedBy, row.editedByUsername, viewerId)) {
                    Person.YOU -> RelevanceText.of(R.string.relevance_changed_by_you)
                    Person.FORMER -> RelevanceText.of(R.string.relevance_changed_by_former)
                    Person.TEAMMATE -> RelevanceText.of(R.string.relevance_changed_by, Part.Text(row.editedByUsername.orEmpty()))
                }
        }
        return parts
    }

    data class EvidenceShown(
        val storyHash: String,
        val feedId: String?,
        val title: String,
        val permalink: String,
        val said: Phrase,
        val against: Boolean,
    )

    /** The presses an interest was learned from, each with who pressed what, and one pressed the other way marked against. */
    fun interestEvidence(
        row: InterestRow,
        viewerId: Long?,
        scope: String,
    ): List<EvidenceShown> =
        row.evidence.map { pressed ->
            val more = pressed.value > 0
            val who = if (scope == TEAM) person(pressed.userId, pressed.username, viewerId) else Person.YOU
            val said =
                when (who) {
                    Person.YOU -> RelevanceText.of(if (more) R.string.relevance_you_said_more else R.string.relevance_you_said_less)
                    Person.FORMER -> RelevanceText.of(if (more) R.string.relevance_former_said_more else R.string.relevance_former_said_less)
                    Person.TEAMMATE ->
                        RelevanceText.of(
                            if (more) R.string.relevance_teammate_said_more else R.string.relevance_teammate_said_less,
                            Part.Text(pressed.username.orEmpty()),
                        )
                }
            EvidenceShown(pressed.storyHash, pressed.feedId, pressed.title, pressed.permalink, said, against = !pressed.supports)
        }

    enum class Offer { DIRECTION, STRENGTH, EDIT, PAUSE, RESUME, REMOVE, RESTORE }

    enum class Status { REMOVED, PAUSED, NOT_COUNTING }

    data class InterestView(
        val status: Status?,
        @StringRes val note: Int?,
        val offers: List<Offer>,
        val who: List<Phrase>,
        val evidence: List<EvidenceShown>,
    ) {
        val counts: Boolean get() = status == null
    }

    /**
     * What an interest's row says and offers by its state. A paused or removed interest says it doesn't count, as does
     * one the server says doesn't count for another reason. A removed one offers only Restore; any other offers More or
     * Less, its strength, Edit, Pause or Resume, and Remove.
     */
    fun interestView(
        row: InterestRow,
        viewerId: Long?,
        scope: String,
    ): InterestView {
        val status =
            when {
                row.removed -> Status.REMOVED
                row.paused -> Status.PAUSED
                !row.counts -> Status.NOT_COUNTING
                else -> null
            }
        val note =
            when (status) {
                Status.REMOVED -> R.string.relevance_interest_removed_note
                Status.PAUSED -> R.string.relevance_interest_paused_note
                Status.NOT_COUNTING -> R.string.relevance_interest_not_counting_note
                null -> null
            }
        val offers =
            if (row.removed) {
                listOf(Offer.RESTORE)
            } else {
                listOf(Offer.DIRECTION, Offer.STRENGTH, Offer.EDIT, if (row.paused) Offer.RESUME else Offer.PAUSE, Offer.REMOVE)
            }
        return InterestView(status, note, offers, interestWho(row, viewerId, scope), interestEvidence(row, viewerId, scope))
    }

    /** The choices for a strength, read at a glance. */
    val strengthChoices = listOf(1 to R.string.relevance_strength_little, 2 to R.string.relevance_strength_some, 3 to R.string.relevance_strength_lot)

    fun evidenceToggle(
        count: Int,
        open: Boolean,
    ): Phrase = if (open) RelevanceText.of(R.string.relevance_hide_stories) else RelevanceText.plural(R.plurals.relevance_show_stories, count, Part.Number(count))

    fun removedToggle(
        count: Int,
        open: Boolean,
    ): Phrase =
        if (open) RelevanceText.of(R.string.relevance_hide_removed) else RelevanceText.plural(R.plurals.relevance_show_removed, count, Part.Number(count))

    @StringRes
    fun interestsNote(scope: String): Int = if (scope == TEAM) R.string.relevance_interests_note_team else R.string.relevance_interests_note

    /**
     * What the tab says with no interest listed, from where learning stands: that relevance learns them once enough
     * presses are made and how many have been, that it learns from the latest within a day once there are enough, or,
     * when it can't learn any now, that one can still be added.
     */
    fun interestsEmpty(
        learning: Learning?,
        scope: String,
    ): List<Phrase> {
        val team = scope == TEAM
        if (learning?.available == false) {
            return listOf(RelevanceText.of(if (team) R.string.relevance_interests_none_unavailable_team else R.string.relevance_interests_none_unavailable))
        }
        val needed = learning?.learnsAfter ?: 0
        val made = learning?.pressesSince ?: 0
        if (needed > 0 && made >= needed) {
            return listOf(RelevanceText.of(if (team) R.string.relevance_interests_none_soon_team else R.string.relevance_interests_none_soon))
        }
        val how =
            RelevanceText.plural(
                if (team) R.plurals.relevance_interests_none_after_team else R.plurals.relevance_interests_none_after,
                needed,
                Part.Number(needed),
            )
        if (made == 0) return listOf(how)
        val since = !learning?.learnedDate.isNullOrEmpty()
        val soFar =
            RelevanceText.plural(
                if (team) {
                    if (since) R.plurals.relevance_interests_made_since_team else R.plurals.relevance_interests_made_team
                } else {
                    if (since) R.plurals.relevance_interests_made_since else R.plurals.relevance_interests_made
                },
                made,
                Part.Number(made),
            )
        return listOf(how, soFar)
    }

    /** The add field's hint: what is typed is rewritten in neutral words once added, when the server can rewrite it. */
    @StringRes
    fun addHint(learning: Learning?): Int = if (learning?.available == false) R.string.relevance_add_hint_plain else R.string.relevance_add_hint

    /** What the new interest's row says once an add is saved: whether its description is the server's neutral rewrite. */
    @StringRes
    fun addedNote(
        row: InterestRow?,
        typed: String?,
    ): Int? {
        row ?: return null
        return if (normalized(row.description) != normalized(typed)) R.string.relevance_added_rewritten else R.string.relevance_added
    }

    /** What a description edited in place says once saved: nothing when it is as typed, else that it was rewritten. */
    @StringRes
    fun editedNote(
        row: InterestRow?,
        typed: String?,
    ): Int? {
        if (row == null || normalized(row.description) == normalized(typed)) return null
        return R.string.relevance_saved_rewritten
    }

    /** The interest an add made: one in the answer that wasn't listed before, added by the person. */
    fun addedRow(
        rows: List<InterestRow>,
        before: Set<String>,
        viewerId: Long?,
    ): InterestRow? = rows.firstOrNull { it.id !in before && it.source == "added" && it.addedBy == viewerId }

    /** What an edit's refusal or failure does: its words, whether the list takes the refusal's interests or asks again. */
    data class Refusal(
        val message: String?,
        @StringRes val text: Int,
        val takes: Boolean,
        val reload: Boolean,
        @StringRes val action: Int?,
        val saveAgain: Boolean,
    )

    /**
     * The server's message, said where the edit was made. interests_changed carries the interests as they are now,
     * which the list takes, and offers Save again with the person's edit kept; not_found asks for the list again. No
     * answer offers Try again. Any other refusal would be refused again, so it offers nothing.
     */
    fun interestRefusal(
        code: Int?,
        reason: String?,
        message: String?,
        carriesInterests: Boolean,
    ): Refusal {
        if (code != null && code < 0) {
            val known =
                when (reason) {
                    "not_allowed" -> R.string.relevance_not_allowed
                    "invalid_scope" -> R.string.relevance_invalid_scope
                    "invalid" -> R.string.relevance_interest_invalid
                    "not_found" -> R.string.relevance_interest_not_found
                    "interests_changed" -> R.string.relevance_interests_changed
                    "too_many" -> R.string.relevance_interests_too_many
                    "no_team" -> R.string.relevance_no_team
                    else -> R.string.relevance_interest_not_saved
                }
            val changed = reason == "interests_changed"
            return Refusal(
                message = message?.takeIf { it.isNotBlank() },
                text = known,
                takes = changed && carriesInterests,
                reload = (changed && !carriesInterests) || reason == "not_found",
                action = if (changed) R.string.relevance_save_again else null,
                saveAgain = changed,
            )
        }
        return Refusal(null, R.string.relevance_interest_no_answer, takes = false, reload = false, action = R.string.relevance_try_again, saveAgain = false)
    }

    /**
     * The line that says AI matching rests on the month's credits, until the day the month turns, and that stories are
     * still ranked from reading and training. Learning interests carries on while matching rests, since it spends no
     * credits. A plan without credits (reason "plan") and a server without AI matching (available false) say nothing
     * here. day writes the server's day out.
     */
    fun interestsResting(
        matching: Matching?,
        scope: String,
        day: (LocalDate) -> String,
    ): Phrase? {
        if (matching == null || matching.available == false || !matching.resting || matching.reason != "credits") return null
        val team = scope == TEAM
        val until = parseDay(matching.until) ?: return RelevanceText.of(if (team) R.string.relevance_resting_month_team else R.string.relevance_resting_month)
        return RelevanceText.of(if (team) R.string.relevance_resting_until_team else R.string.relevance_resting_until, Part.Text(day(until)))
    }

    /** The credits block: its one row's amount ("12 credits"), and the team's note or null. */
    data class Credits(
        @StringRes val note: Int?,
        val matching: Phrase,
    )

    /**
     * What AI matching stories with interests used this month, in credits (the answer's matching.used,
     * relevance_matching), the only part of relevance that spends any: learning interests from presses and rewriting
     * those added by hand spend none. Matching spends a flat price a story (apps/analyzer/ai_credits.py
     * RELEVANCE_STORIES_PER_CREDIT), so the figure moves in steps of 0.05, and it reads as the Credits screen reads
     * credits (util/AiCreditsText.kt creditsCount): whole credits, and "Less than 1 credit" for a fraction under one.
     * They are the credits of the account the matching spends, which on a team is the team's. Nothing for a plan without
     * credits or a server without AI matching.
     */
    fun interestsCredits(
        matching: Matching?,
        onTeam: Boolean,
    ): Credits? {
        if (matching == null || matching.available == false || matching.reason == "plan") return null
        val used = matching.usedMatching
        // RelevanceLearned.kt: "Less than 1" takes the singular, as AiCreditsFormat.pluralCount says.
        val count = AiCreditsFormat.pluralCount(used)
        val amount = if (AiCreditsFormat.isUnderOne(used)) Part.Res(R.string.ai_credits_less_than_one) else Part.Number(count)
        return Credits(
            if (onTeam) R.string.relevance_credits_team_note else null,
            RelevanceText.plural(R.plurals.ai_credits_value_credits, count, amount),
        )
    }

    // ===== The header =====

    /** What the header knows of a profile (GET /relevance/profile), and how the screen's saved presses moved its count. */
    data class Profile(
        val answer: JsonObject? = null,
        val loaded: Boolean = false,
        val loading: Boolean = false,
        val failure: Failure? = null,
        val sequence: Int = 0,
        val pressDelta: Int = 0,
        val deltaAsked: Int = 0,
    ) {
        val exists: Boolean? get() = answer?.get("exists")?.takeIf { it.isJsonPrimitive }?.asBoolean
    }

    fun profileStarted(profile: Profile): Profile =
        profile.copy(loading = true, failure = null, sequence = profile.sequence + 1, deltaAsked = profile.pressDelta)

    // RelevanceLearned.kt: the answer holds the presses saved before it was asked, so only those saved while it was on
    // its way still count on top of it.
    fun profileLoaded(
        profile: Profile,
        answer: JsonObject,
    ): Profile = profile.copy(answer = answer, loaded = true, loading = false, failure = null, pressDelta = profile.pressDelta - profile.deltaAsked, deltaAsked = 0)

    fun profileFailed(
        profile: Profile,
        code: Int?,
        message: String?,
    ): Profile {
        val refused = code != null && code < 0 && !message.isNullOrBlank()
        return profile.copy(loading = false, failure = Failure(if (refused) message else null, R.string.relevance_header_failed, retry = !refused))
    }

    /**
     * Whether a side's interests rank stories, from its interests list as the screen read it: one counts (not paused
     * or removed, with a description) and the server has AI matching. null until the list is read.
     */
    fun interestsRank(page: Page?): Boolean? {
        if (page == null || !page.loaded) return null
        if (page.matching?.available == false) return false
        return page.rowsOf<InterestRow>().any { it.counts && !it.paused && !it.removed }
    }

    enum class StatusKind { REBUILDING, FAILED }

    data class Header(
        val learned: Boolean,
        val nothing: Boolean,
        val title: Phrase?,
        @StringRes val text: Int?,
        val people: Phrase?,
        val meta: List<Phrase>,
        val status: StatusKind?,
    ) {
        val empty: Boolean get() = title == null && meta.isEmpty() && status == null
    }

    /**
     * What the header says of a profile. One that learned nothing has nothing to go on, in the words of the relevance
     * order's first run, unless its interests rank stories (rankedByInterests true). One that learned says what it
     * learned from, and on the team's that these are the team's totals. Under that: how many stories it compares new
     * ones with and how many sites it ranks by habit, when it was reset, and a status while it rebuilds or after a
     * rebuild failed, each shown on its own.
     */
    fun header(
        profile: Profile,
        scope: String,
        rankedByInterests: Boolean?,
        day: (LocalDate) -> String,
    ): Header {
        val answer = profile.answer ?: JsonObject()
        val team = scope == TEAM
        val totals = answer.get("totals") as? JsonObject ?: JsonObject()
        val learned = bool(answer, "exists") && bool(answer, "learned")
        var title: Phrase? = null
        var text: Int? = null
        var people: Phrase? = null
        var nothing = false
        val meta = mutableListOf<Phrase>()
        if (learned) {
            val read = int(totals, "stories_read") ?: 0
            val saves = int(totals, "saves_and_shares") ?: 0
            val presses = maxOf(0, (int(totals, "presses") ?: 0) + profile.pressDelta)
            title =
                if (read > 0 || saves > 0 || presses > 0) {
                    RelevanceText.of(
                        R.string.relevance_learned_from,
                        Part.Nested(RelevanceText.plural(if (team) R.plurals.relevance_learned_read_team else R.plurals.relevance_learned_read, read, Part.Number(read))),
                        Part.Nested(RelevanceText.plural(R.plurals.relevance_learned_saves, saves, Part.Number(saves))),
                        Part.Nested(RelevanceText.plural(R.plurals.relevance_learned_presses, presses, Part.Number(presses))),
                    )
                } else {
                    RelevanceText.of(if (team) R.string.relevance_learned_training_team else R.string.relevance_learned_training)
                }
            if (team) {
                val count = int(totals, "people") ?: 1
                people =
                    if (count > 1) {
                        RelevanceText.plural(R.plurals.relevance_team_totals, count, Part.Number(count))
                    } else {
                        RelevanceText.of(R.string.relevance_team_totals_you)
                    }
            }
            val examples = (answer.get("examples") as? JsonObject)?.let { int(it, "total") } ?: 0
            if (examples > 0) meta += RelevanceText.plural(R.plurals.relevance_compare_with, examples, Part.Number(examples))
            val sites = int(answer, "sites") ?: 0
            if (sites > 0) meta += RelevanceText.plural(R.plurals.relevance_sites_by_habit, sites, Part.Number(sites))
        } else if (rankedByInterests != true) {
            nothing = true
            title = RelevanceText.of(R.string.relevance_nothing_title)
            text = if (team) R.string.relevance_nothing_text_team else R.string.relevance_nothing_text
        }
        parseMillis(str(answer, "reset_date"))?.let { millis ->
            meta += RelevanceText.of(R.string.relevance_reset_on, Part.Text(day(Instant.ofEpochMilli(millis).atZone(java.time.ZoneId.systemDefault()).toLocalDate())))
        }
        val status =
            when {
                bool(answer, "rebuilding") -> StatusKind.REBUILDING
                str(answer, "state") == "failed" -> StatusKind.FAILED
                else -> null
            }
        return Header(learned, nothing, title, text, people, meta, status)
    }

    // ===== Reset =====

    /** The word typed matches as the server matches it: trimmed, in any case. */
    fun resetMatches(typed: String?): Boolean = typed.orEmpty().trim().lowercase() == RESET_WORD

    /** What Reset sends: the profile and the word typed. */
    fun resetRequest(
        scope: String,
        typed: String,
    ): List<Pair<String, String>> = listOf("scope" to scope, "confirm" to typed.trim())

    data class ResetQuestion(
        val question: Phrase,
        val forgets: Phrase,
        @StringRes val interests: Int,
        @StringRes val keeps: Int,
        @StringRes val activity: Int?,
    )

    /**
     * What Reset asks before it resets: on whose relevance, what it forgets, with how many presses the header counted,
     * what it keeps, that its interests go too, and on the team's that the reset is everyone's and the team's Activity
     * names who did it. presses is null when the header hasn't said.
     */
    fun resetQuestion(
        scope: String,
        presses: Int?,
        teamName: String?,
    ): ResetQuestion {
        val team = scope == TEAM
        val count = presses ?: 0
        val forgets =
            if (team) {
                if (count > 0) {
                    RelevanceText.plural(R.plurals.relevance_reset_forgets_team, count, Part.Number(count))
                } else {
                    RelevanceText.of(R.string.relevance_reset_forgets_team_plain)
                }
            } else {
                if (count > 0) RelevanceText.plural(R.plurals.relevance_reset_forgets, count, Part.Number(count)) else RelevanceText.of(R.string.relevance_reset_forgets_plain)
            }
        return ResetQuestion(
            question =
                if (team) RelevanceText.of(R.string.relevance_reset_question_team, Part.Text(teamName.orEmpty())) else RelevanceText.of(R.string.relevance_reset_question),
            forgets = forgets,
            interests = if (team) R.string.relevance_reset_interests_team else R.string.relevance_reset_interests,
            keeps = if (team) R.string.relevance_reset_keeps_team else R.string.relevance_reset_keeps,
            activity = if (team) R.string.relevance_reset_activity else null,
        )
    }

    @StringRes
    fun resetDone(scope: String): Int = if (scope == TEAM) R.string.relevance_reset_done_team else R.string.relevance_reset_done

    fun resetFailed(
        code: Int?,
        message: String?,
    ): Failure =
        if (code != null && code < 0) {
            Failure(message?.takeIf { it.isNotBlank() }, R.string.relevance_reset_mistyped, retry = false)
        } else {
            Failure(null, R.string.relevance_reset_no_answer, retry = true)
        }

    /** The lists a reset of a profile empties, every tab's, to be asked again from the top. */
    fun resetKinds(): List<Kind> = Kind.entries
}
