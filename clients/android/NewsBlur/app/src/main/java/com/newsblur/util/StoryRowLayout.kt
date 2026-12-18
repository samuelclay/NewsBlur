package com.newsblur.util

import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/** Where a row layout draws the story's image. */
enum class StoryRowImage {
    /** At the side, where the Image choices of the Style screen put it. */
    SIDE,

    /** As wide as the text, under it (Timeline, Front Page). */
    BELOW,

    /** Across the top of the row's card (Banner). */
    TOP,

    /** Behind the whole row, under the title (Cover). */
    BEHIND,
}

/** Where a row layout names the story's site. */
enum class StoryRowSite {
    /** In the byline, as the Byline choices set it. */
    BYLINE,

    /** At the start of the byline in a label of its own, so it can take the site's color (Tinted, Terminal, Chip, Inbox). */
    LABEL,

    /** On a line of its own over the title (Front Page). */
    WORDMARK,
}

/**
 * StoryRowLayout.kt is the Story row > Layout choice of the Style screen (ReaderAppearance.kt st_row), one entry
 * per layout under the web's own name. Each entry says what the layout is built from, the way the comments at the
 * top of the web's css/reader/story_titles_rows.css do. database/StoryRowLayoutStyle.kt draws the rest of each
 * layout from its name.
 *
 * There are two kinds, as on the web. Most keep the standard row and dress it, so every Story titles choice still
 * works under them. The ones with a [place] put the row's pieces where the layout needs them, so under those the
 * byline's Position has nothing to move, and under the ones whose [image] is not at the side the image's
 * Placement and Shape have nothing to move either.
 */
enum class StoryRowLayout(
    /** Where the byline goes when the layout decides it (an st_place value), or null to leave it to the reader. */
    val place: String? = null,
    val image: StoryRowImage = StoryRowImage.SIDE,
    val site: StoryRowSite = StoryRowSite.BYLINE,
    /** The row is drawn as a block of its own, with room around it and round corners. */
    val isBlock: Boolean = false,
    /** The site's icon is drawn beside its name in the byline. */
    val showsSiteIcon: Boolean = true,
    /** The site's icon stands on its own at the row's leading edge (Timeline's avatar, Block's block). */
    val showsEmblem: Boolean = false,
) {
    STANDARD,
    WIRE(place = "above", showsSiteIcon = false),
    READER,
    INBOX(site = StoryRowSite.LABEL, showsSiteIcon = false),
    TIMELINE(place = "above", image = StoryRowImage.BELOW, showsSiteIcon = false, showsEmblem = true),
    QUIET(showsSiteIcon = false),
    TERMINAL(site = StoryRowSite.LABEL, showsSiteIcon = false),
    FRONT(place = "below", image = StoryRowImage.BELOW, site = StoryRowSite.WORDMARK, showsSiteIcon = false),
    GAZETTE,
    SECTION,
    DATELINE(place = "below"),
    INDEX,
    PULLQUOTE(place = "below", isBlock = true, showsSiteIcon = true),
    TINTED(site = StoryRowSite.LABEL, isBlock = true),
    CHIP(site = StoryRowSite.LABEL, showsSiteIcon = false),
    BLOCK(place = "below", showsSiteIcon = false, showsEmblem = true),
    COVER(place = "between", image = StoryRowImage.BEHIND, isBlock = true),
    BANNER(place = "above", image = StoryRowImage.TOP, isBlock = true),
    CARD(isBlock = true),
    DUPLEX(place = "above", isBlock = true, showsSiteIcon = false),
    ;

    /** The stored value of the st_row setting, which is also the web's name for the layout. */
    val value: String = name.lowercase()

    fun effectiveImage(variant: String): StoryRowImage =
        when {
            this == GAZETTE && variant == "front-page" -> StoryRowImage.BELOW
            this == CARD && variant == "banner" -> StoryRowImage.TOP
            else -> image
        }

    fun effectivePlace(variant: String): String? =
        when {
            this == GAZETTE && variant == "front-page" -> "below"
            this == CARD && variant == "banner" -> "above"
            else -> place
        }

    fun effectiveSite(variant: String): StoryRowSite =
        when {
            this == GAZETTE && variant == "front-page" -> StoryRowSite.WORDMARK
            else -> site
        }

    fun effectiveShowsSiteIcon(variant: String): Boolean =
        if (this == GAZETTE && variant == "front-page") false else showsSiteIcon

    companion object {
        /** The layout a stored st_row value names. Legacy aliases normalize cleanly. */
        fun of(value: String?): StoryRowLayout =
            when (value) {
                "minimal" -> WIRE
                else -> entries.firstOrNull { it.value == value } ?: STANDARD
            }
    }
}

/**
 * StoryRowLayout.kt: what a story row shows beyond its title, preview and byline, worked out the way the web
 * works it out (media/js/newsblur/views/story_title_view.js row_pieces), so a row reads the same on every
 * platform. One is kept by the story list (database/StoryViewAdapter.kt) and asked on the main thread only: its
 * formatters and calendars are made once and used again for every row.
 */
class StoryRowFacts(
    private val locale: Locale,
    zone: TimeZone,
    private val is24Hour: Boolean,
) {
    private val clock = formatter(if (is24Hour) "H:mm" else "h:mm", zone)
    private val period = formatter("a", zone)
    private val weekday = formatter("EEE", zone)
    private val monthDay = formatter("MMM d", zone)

    // The stamp is written to sort, so it is the same in every language.
    private val stampTime = SimpleDateFormat("HH:mm", Locale.ROOT).apply { timeZone = zone }
    private val stampDay = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ROOT).apply { timeZone = zone }
    private val story = Calendar.getInstance(zone)
    private val today = Calendar.getInstance(zone)
    private val date = Date()

    private fun formatter(
        pattern: String,
        zone: TimeZone,
    ) = SimpleDateFormat(pattern, locale).apply { timeZone = zone }

    private fun isToday(
        storyMillis: Long,
        nowMillis: Long,
    ): Boolean {
        story.timeInMillis = storyMillis
        today.timeInMillis = nowMillis
        return story.get(Calendar.YEAR) == today.get(Calendar.YEAR) && story.get(Calendar.DAY_OF_YEAR) == today.get(Calendar.DAY_OF_YEAR)
    }

    /**
     * The first, heavier piece of the time in Dateline's column: the clock time today ("9:14"), the weekday for
     * the six days before ("Fri"), and the date before that ("Dec 4").
     */
    fun clockLead(
        storyMillis: Long,
        nowMillis: Long,
    ): String {
        date.time = storyMillis
        val daysAgo = (nowMillis - storyMillis) / DAY_MILLIS.toDouble()
        return when {
            isToday(storyMillis, nowMillis) -> clock.format(date)
            daysAgo >= 0 && daysAgo < 6 -> weekday.format(date)
            else -> monthDay.format(date)
        }
    }

    /** The second, quieter piece: "AM" today, and the whole clock time ("6:30 PM") on any other day. */
    fun clockRest(
        storyMillis: Long,
        nowMillis: Long,
    ): String {
        date.time = storyMillis
        val meridiem = if (is24Hour) "" else period.format(date)
        return if (isToday(storyMillis, nowMillis)) meridiem else (clock.format(date) + " " + meridiem).trim()
    }

    /** The time written to sort, for the Terminal row: "09:14" today and "2026-12-04 18:30" before. */
    fun stamp(
        storyMillis: Long,
        nowMillis: Long,
    ): String {
        date.time = storyMillis
        return if (isToday(storyMillis, nowMillis)) stampTime.format(date) else stampDay.format(date)
    }

    companion object {
        private const val DAY_MILLIS = 24L * 60 * 60 * 1000

        /** The label over a Section row's title: the story's first tag, or its site when it has no tag. */
        fun kicker(
            tags: Array<String>?,
            site: String?,
        ): String? = tags?.firstOrNull { it.isNotBlank() }?.trim() ?: site?.takeIf { it.isNotBlank() }

        /** True when a Section row's label is the story's site, which then leaves the byline. */
        fun isKickerSite(tags: Array<String>?): Boolean = tags?.none { it.isNotBlank() } ?: true

        /** An Index row's numeral, two digits wide: 01, 02, and on past 99. */
        fun number(position: Int): String = if (position < 10) "0$position" else position.toString()
    }
}
