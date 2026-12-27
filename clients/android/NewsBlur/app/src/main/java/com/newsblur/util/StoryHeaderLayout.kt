package com.newsblur.util

import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/** Which of the five ways a story header writes its date (the web's .NB-feed-story-date-* spans). */
enum class StoryHeaderDate { LONG, SHORT, AGO, SORTABLE, TIME }

/** Where a header layout draws the story's lead image, if it draws it at all. */
enum class StoryHeaderLead { NONE, BEHIND, INSIDE, BELOW }

/** Where a header layout names the story's site. */
enum class StoryHeaderSite { BAR, ABOVE, BYLINE }

/**
 * StoryHeaderLayout.kt is the Header > Layout choice of the Style screen (ReaderAppearance.kt sd_header), one
 * entry per layout under the web's own name. Each entry says what the layout is built from, the way the shared
 * rules at the top of the web's css/reader/story_detail/headers.css do: where the site lives, whether the header
 * keeps its panel or sits on the story's own ground, which form the date takes, and whether the reading time
 * and the lead image take part. fragment/ReadingStoryHeader.kt draws the rest of each layout from its name.
 */
enum class StoryHeaderLayout(
    val site: StoryHeaderSite,
    val date: StoryHeaderDate = StoryHeaderDate.LONG,
    val showsReadTime: Boolean = false,
    val lead: StoryHeaderLead = StoryHeaderLead.NONE,
    /** The header keeps a ground of its own (its panel, an image or a color) instead of the story's paper. */
    val hasGround: Boolean = false,
    /** The site's name is set in small capitals. */
    val isSiteCaps: Boolean = false,
    /** The site's icon is drawn beside its name. */
    val showsSiteIcon: Boolean = true,
    /** The title, byline and tags are drawn in white, for a ground that is dark in every theme. */
    val isOnDark: Boolean = false,
) {
    STANDARD(StoryHeaderSite.BAR, hasGround = true),
    READER(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, isSiteCaps = true),
    EMBLEM(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true),
    FRONT(StoryHeaderSite.ABOVE, showsReadTime = true, lead = StoryHeaderLead.BELOW),
    COVER(
        StoryHeaderSite.ABOVE,
        StoryHeaderDate.SHORT,
        showsReadTime = true,
        lead = StoryHeaderLead.BEHIND,
        hasGround = true,
        isSiteCaps = true,
        isOnDark = true,
    ),
    TINTED(StoryHeaderSite.ABOVE, hasGround = true),
    POSTER(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, hasGround = true, isOnDark = true),
    GAZETTE(StoryHeaderSite.ABOVE, showsReadTime = true, isSiteCaps = true),
    LEDGER(StoryHeaderSite.BYLINE, StoryHeaderDate.AGO, showsReadTime = true),
    MARGIN(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true),
    SECTION(StoryHeaderSite.BYLINE, StoryHeaderDate.SHORT),
    CARD(StoryHeaderSite.ABOVE, StoryHeaderDate.AGO, lead = StoryHeaderLead.INSIDE, hasGround = true),
    TERMINAL(StoryHeaderSite.BYLINE, StoryHeaderDate.SORTABLE, showsReadTime = true),
    SPINE(StoryHeaderSite.ABOVE, isSiteCaps = true),
    BYLINE(StoryHeaderSite.BYLINE, StoryHeaderDate.SHORT, showsReadTime = true),
    DATELINE(StoryHeaderSite.BYLINE, StoryHeaderDate.TIME),
    QUIET(StoryHeaderSite.BYLINE, StoryHeaderDate.SHORT),
    BAND(StoryHeaderSite.BAR, showsReadTime = true),
    LONGFORM(
        StoryHeaderSite.ABOVE,
        StoryHeaderDate.SHORT,
        showsReadTime = true,
        lead = StoryHeaderLead.BELOW,
        isSiteCaps = true,
    ),
    NIGHT(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, hasGround = true, isSiteCaps = true, isOnDark = true),
    DOSSIER(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, isSiteCaps = true),
    SPLITHERO(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, lead = StoryHeaderLead.BELOW),
    OVERLAP(StoryHeaderSite.ABOVE, StoryHeaderDate.SHORT, showsReadTime = true, lead = StoryHeaderLead.BELOW, hasGround = true),
    ;

    /** The stored value of the sd_header setting, which is also the web's name for the layout. */
    val value: String = name.lowercase()

    /** ReadingStoryHeader.kt keeps the date in the byline when a single feed has an unnamed Band. */
    fun dateInByline(isSiteBarNamed: Boolean): Boolean = this != FRONT && !(this == BAND && isSiteBarNamed)

    /** ReadingStoryStyle.kt preserves the site hue on Tinted and the link hue on plain headers. */
    fun hasTagColor(style: String): Boolean = this != TINTED && (style != "link" || isOnDark)

    companion object {
        /** ReadingStoryHeader.kt uses this width for Margin's column and Cover's full height. */
        const val WIDE_HEADER_DP = 560

        /** The layout a stored sd_header value names. A value this build does not know draws as Standard. */
        fun of(value: String?): StoryHeaderLayout = entries.firstOrNull { it.value == value } ?: STANDARD

        /** Resolves the effective rendering layout from `sd_header` and its active `sd_variant`. */
        fun effective(
            rawHeader: String?,
            variant: String? = null,
        ): StoryHeaderLayout {
            val base = of(rawHeader)
            return when {
                base == STANDARD && variant == "band" -> BAND
                base == READER && variant == "ledger" -> LEDGER
                base == BYLINE && variant == "emblem" -> EMBLEM
                base == POSTER && variant == "night" -> NIGHT
                else -> base
            }
        }

        /** The body class that tells reading.css the header has drawn the lead image, so the story leaves its copy out. */
        const val LEAD_DRAWN_CLASS = "NB-sd-lead-drawn"
    }
}

/**
 * StoryHeaderLayout.kt: what a story header shows beyond its title, date, author and tags, worked out the way
 * the web works it out (media/js/newsblur/models/stories.js header_dates and reading_minutes, and
 * story_detail_view.js site_domain), so a story reads the same minutes and the same age on every platform.
 */
object StoryHeaderFacts {
    private val SCHEME = Regex("^[a-z]+://", RegexOption.IGNORE_CASE)
    private val WWW = Regex("^www\\.", RegexOption.IGNORE_CASE)

    private const val WORDS_A_MINUTE = 240f

    /** StoryHeaderLayout.kt counts visible words in HTML in one pass without allocating intermediate strings or lists. */
    internal fun wordCount(content: String?): Int {
        if (content.isNullOrEmpty()) return 0
        var words = 0
        var inWord = false
        var noMoreClosingAngle = false
        var i = 0
        val length = content.length
        while (i < length) {
            val ch = content[i]
            if (ch == '<' && !noMoreClosingAngle) {
                val close = content.indexOf('>', i + 1)
                if (close >= 0) {
                    inWord = false
                    i = close + 1
                    continue
                }
                noMoreClosingAngle = true
            }
            if (ch.isWhitespace()) {
                inWord = false
            } else if (!inWord) {
                words++
                inWord = true
            }
            i++
        }
        return words
    }

    /** Minutes to read the story at 240 words a minute, never less than one. */
    fun readingMinutes(content: String?): Int = maxOf(1, (wordCount(content) / WORDS_A_MINUTE).roundToInt())

    /** The site's address without its scheme, its www or its path, for the Terminal header. */
    fun siteDomain(link: String?): String =
        link
            .orEmpty()
            .trim()
            .replace(SCHEME, "")
            .replace(WWW, "")
            .split('/', '?', '#')
            .first()

    /** A length of time in one unit, such as 3 and [Unit.HOUR]. */
    data class Age(
        val count: Long,
        val unit: Unit,
    ) {
        enum class Unit(val seconds: Long) { YEAR(31_536_000), MONTH(2_592_000), DAY(86_400), HOUR(3_600), MINUTE(60) }
    }

    /**
     * How long ago a story was published, in the largest unit that has passed once. Under a minute is counted
     * in minutes, as the web counts it.
     */
    fun age(
        storyMillis: Long,
        nowMillis: Long,
    ): Age {
        val seconds = ((nowMillis - storyMillis) / 1000.0).roundToLong()
        val unit = Age.Unit.entries.firstOrNull { abs(seconds) >= it.seconds } ?: Age.Unit.MINUTE
        return Age((seconds.toDouble() / unit.seconds).roundToLong(), unit)
    }

    private const val YOUTUBE_THUMBNAIL = "https://img.youtube.com/vi/"

    /** Minimum original pixel dimensions required before an image is used as a Story Detail hero. */
    const val MIN_LEAD_IMAGE_WIDTH = 250
    const val MIN_LEAD_IMAGE_HEIGHT = 120

    /** Whether an image's intrinsic pixel dimensions qualify for a Story Detail hero header. */
    fun isQualifyingLeadSize(
        width: Int,
        height: Int,
    ): Boolean = width >= MIN_LEAD_IMAGE_WIDTH && height >= MIN_LEAD_IMAGE_HEIGHT

    /**
     * The story's lead image: the first image of the story, which domain/Story.java keeps as its thumbnail.
     * A video's poster stands in as the thumbnail of a story with no image of its own, and is no lead image:
     * the header would show it above the very video it was taken from.
     */
    fun leadImage(thumbnailUrl: String?): String? = thumbnailUrl?.takeIf { it.isNotBlank() && !it.startsWith(YOUTUBE_THUMBNAIL) }

    /**
     * Ordered deduplicated hero candidates for a story, starting with its resolved [thumbnailUrl] and
     * continuing through [imageUrls] so ReadingStoryHeader.kt can skip images below 250x120 or broken ones.
     */
    fun leadImages(
        thumbnailUrl: String?,
        imageUrls: List<String>? = null,
    ): List<String> {
        val candidates = LinkedHashSet<String>()
        val primary = leadImage(thumbnailUrl)
        if (primary != null) {
            candidates.add(primary)
        }
        if (!imageUrls.isNullOrEmpty()) {
            imageUrls.forEachIndexed { index, raw ->
                val candidate = leadImage(raw) ?: return@forEachIndexed
                // Story.guessStoryThumbnailURL derives thumbnailUrl from imageUrls[0] (upgrading http://
                // via secure_image_urls), so don't probe imageUrls[0] twice under its plain http URL.
                if (
                    index == 0 &&
                    primary != null &&
                    candidate.startsWith("http://", ignoreCase = true) &&
                    primary.startsWith("https://", ignoreCase = true)
                ) {
                    return@forEachIndexed
                }
                candidates.add(candidate)
            }
        }
        return candidates.toList()
    }
}
