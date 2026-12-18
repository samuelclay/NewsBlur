package com.newsblur.util

/**
 * FeedListLayout.kt is the Feed list > Layout choice of the Style screen (ReaderAppearance.kt fl_list), one entry
 * per layout under the web's own name. Each entry says what the layout shares with others, the way the "Shared"
 * rules at the top of the web's css/reader/feed_list_layouts.css do. util/FeedListLayoutStyle.kt draws the rest
 * of each layout from its name.
 */
enum class FeedListLayout(
    /** Folders are headings, with no folder icon before their names. */
    val hasHeadingFolders: Boolean = false,
    /** Sites start under their folder's name instead of indented from it. */
    val hasFlushSites: Boolean = false,
    /** A disclosure arrow stands where the folder's icon was. */
    val hasDisclosure: Boolean = false,
    /** A site with nothing to read is gray and one with stories is dark. */
    val graysReadSites: Boolean = false,
) {
    STANDARD,
    AIRY(hasHeadingFolders = true, hasFlushSites = true),
    MAIL(graysReadSites = true),
    DOTS(graysReadSites = true),
    LEDGER(hasHeadingFolders = true, hasFlushSites = true),
    TERMINAL(hasDisclosure = true, graysReadSites = true),
    INDEX(hasHeadingFolders = true, hasFlushSites = true),
    SIDEBAR(hasHeadingFolders = true, hasFlushSites = true),
    CARDS(hasFlushSites = true),
    TREE(hasDisclosure = true),
    LARGE(hasHeadingFolders = true, hasFlushSites = true),
    SHELF(hasHeadingFolders = true, hasFlushSites = true),
    COLORDOTS,
    TINTCOUNTS,
    SPINE(graysReadSites = true),
    METER,
    ;

    /** The stored value of the fl_list setting, which is also the web's name for the layout. */
    val value: String = name.lowercase()

    companion object {
        /** The layout a stored fl_list value names. Legacy "airy" maps to STANDARD. */
        fun of(value: String?): FeedListLayout =
            when (value) {
                "airy" -> STANDARD
                else -> entries.firstOrNull { it.value == value } ?: STANDARD
            }

        /**
         * Which part of a folder's card a row is, for Cards. A top folder starts a card ([CARD_TOP], or
         * [CARD_ONLY] when nothing is open under it), the rows under it carry its sides ([CARD_MIDDLE]) and the
         * last one closes it ([CARD_BOTTOM]). [hasRowsAfter] says more rows of the same card follow this one.
         */
        @JvmStatic
        fun cardPart(
            isTopFolder: Boolean,
            hasRowsAfter: Boolean,
        ): Int =
            when {
                isTopFolder -> if (hasRowsAfter) CARD_TOP else CARD_ONLY
                hasRowsAfter -> CARD_MIDDLE
                else -> CARD_BOTTOM
            }

        const val CARD_NONE = 0
        const val CARD_TOP = 1
        const val CARD_MIDDLE = 2
        const val CARD_BOTTOM = 3
        const val CARD_ONLY = 4
    }
}
