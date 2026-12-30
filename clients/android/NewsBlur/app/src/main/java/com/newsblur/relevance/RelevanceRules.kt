package com.newsblur.relevance

import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet
import com.newsblur.util.StoryOrder

/**
 * RelevanceRules.kt: Relevance, the third story order beside Newest first and Oldest (the web's
 * common/relevance_order.js). A list in relevance order is served in five groups, Highly relevant to Not at all relevant,
 * from a snapshot the server takes when the list opens and pages by cursor (apps/relevance/order.py, order=relevance on
 * /reader/river_stories and /reader/feed/<id>).
 *
 * Relevance comes with Premium Archive and up, Premium Pro and every team seat included (apps/relevance/access.py
 * has_relevance). hasPlan is the one place the app asks that: the order, the groups, More like this and Less like this
 * all read it. An account that never chooses Relevance gets none of this: its requests carry nothing new.
 */
object RelevanceRules {
    // RelevanceRules.kt: the five groups, top to bottom (apps/relevance/order.py TIERS).
    val TIERS = listOf(2, 1, 0, -1, -2)

    // RelevanceRules.kt: a rank is (tier + 2) * TIER_SPAN + its date part, so a rank or a cursor names its group.
    const val TIER_SPAN = 100_000_000_000_000L

    // RelevanceRules.kt: pages in a row that add nothing, asked for at once before the list waits for the reader.
    const val EMPTY_PAGES_FOLLOWED = 3

    /** Whether the signed in account has relevance: Premium Archive, Archive Extra, Pro or a team seat (all Pro). */
    fun hasPlan(prefs: PrefsRepo): Boolean = hasPlan(prefs.getIsArchive(), prefs.getIsPro())

    fun hasPlan(
        isArchive: Boolean,
        isPro: Boolean,
    ): Boolean = isArchive || isPro

    /**
     * Whether a list offers Relevance: a site, a folder (team folders too), All Site Stories and Infrequent Site
     * Stories. Saved and read stories, blurblogs, global shared stories, trending, the Daily Briefing, a search and the
     * widget keep Newest first and Oldest (the web's offers_relevance).
     */
    fun offers(fs: FeedSet?): Boolean {
        if (fs == null || fs.isFilterSaved || fs.isForWidget || !fs.searchQuery.isNullOrEmpty()) return false
        if (fs.isAllSaved || fs.isAllRead || fs.isGlobalShared || fs.isAllSocial || fs.isDailyBriefing || fs.isTrending) return false
        if (fs.singleSocialFeed != null || fs.multipleSocialFeeds != null || fs.singleSavedTag != null) return false
        return fs.singleFeed != null || fs.isFolder || fs.isAllNormal || fs.isInfrequent
    }

    /**
     * The order a list is asked for and shown in: Relevance only when it is saved, the account has the plan and the
     * list offers it; otherwise Newest first, and the saved setting is left alone (the web's shown_order).
     */
    fun activeOrder(
        saved: StoryOrder,
        hasPlan: Boolean,
        offered: Boolean,
    ): StoryOrder = if (saved == StoryOrder.RELEVANCE && !(hasPlan && offered)) StoryOrder.NEWEST else saved

    /** What choosing an order does: saved as the list's order, or for Relevance without the plan, the offer only. */
    data class Choice(
        val save: StoryOrder?,
        val offer: Boolean,
    )

    fun choose(
        chosen: StoryOrder,
        hasPlan: Boolean,
    ): Choice = if (chosen == StoryOrder.RELEVANCE && !hasPlan) Choice(null, offer = true) else Choice(chosen, offer = false)

    /** The orders Preferences offers as the default: Relevance only with the plan. */
    fun defaultOrders(hasPlan: Boolean): List<StoryOrder> =
        if (hasPlan) listOf(StoryOrder.NEWEST, StoryOrder.OLDEST, StoryOrder.RELEVANCE) else listOf(StoryOrder.NEWEST, StoryOrder.OLDEST)

    /** The open groups as relevance_tiers names them: null with all five open, "none" with all five collapsed. */
    fun tiersParam(collapsed: Set<Int>): String? {
        val open = TIERS.filter { it !in collapsed }
        if (open.size == TIERS.size) return null
        return if (open.isEmpty()) "none" else open.joinToString(",")
    }

    /** The collapsed groups as the web keeps them, comma separated, or "none" for all open. */
    fun collapsedFrom(value: String?): Set<Int> {
        if (value.isNullOrEmpty() || value == "none") return emptySet()
        return value
            .split(',')
            .mapNotNull { it.trim().toIntOrNull() }
            .filter { it in TIERS }
            .toSet()
    }

    fun collapsedValue(collapsed: Set<Int>): String = TIERS.filter { it in collapsed }.joinToString(",").ifEmpty { "none" }

    /** The group a rank, or a cursor "<rank>:<feed>:<hash>", sits in. */
    fun tierOf(rank: Long): Int = Math.floorDiv(rank, TIER_SPAN).toInt() - 2

    fun cursorRank(cursor: String?): Long? = cursor?.substringBefore(':')?.toDoubleOrNull()?.toLong()

    /**
     * What a fetch of new stories by hash adds for a list open in relevance order (the web's arrival_params): the order
     * and the list's snapshot, so the server places each story in its group and adds it to the snapshot
     * (apps/relevance/order.py _arrive), and the list's sites as its pages name them.
     */
    fun arrivalParams(
        snapshot: String,
        fs: FeedSet,
    ): List<Pair<String, String>> {
        val params = mutableListOf(APIConstants.PARAMETER_ORDER to StoryOrder.RELEVANCE.parameterValue, "relevance_snapshot" to snapshot)
        val feeds = fs.singleFeed?.let { listOf(it) } ?: fs.multipleFeeds?.toList().orEmpty()
        feeds.forEach { params += APIConstants.PARAMETER_FEEDS to it }
        return params
    }

    fun tierLabel(tier: Int): Int =
        when (tier) {
            2 -> R.string.relevance_highly
            1 -> R.string.relevance_likely
            -1 -> R.string.relevance_less_relevant
            -2 -> R.string.relevance_not_at_all
            else -> R.string.relevance_neutral
        }
}
