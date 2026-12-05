package com.newsblur.util

/**
 * StoryButtons.kt lists the buttons under a story in reading_item_actions.xml. Each one can be hidden
 * from Settings, and the choice syncs with the web and iOS through the server's show_sideoption prefs.
 */
enum class StoryButton(
    val prefKey: String,
) {
    TRAIN("show_sideoption_train"),
    SAVE("show_sideoption_save"),
    SHARE("show_sideoption_share"),
    ASK_AI("show_sideoption_ask_ai"),
    LISTEN("show_sideoption_listen"),
    ;

    companion object {
        val prefKeys: Set<String> = entries.map { it.prefKey }.toSet()

        fun forPrefKey(key: String): StoryButton? = entries.firstOrNull { it.prefKey == key }
    }
}

object StoryButtonLayout {
    /** StoryButtons.kt keeps up to four actions on one row, then wraps after the third. */
    private const val SPLIT_COUNT = 5
    private const val FIRST_ROW_WHEN_SPLIT = 3

    fun <T> rows(visible: List<T>, readButton: T, behavior: MarkStoryReadBehavior, feedSet: FeedSet): List<List<T>> {
        val buttons = if (behavior == MarkStoryReadBehavior.MANUALLY && feedSet.canMarkStoryRead()) listOf(readButton) + visible else visible
        return when {
            buttons.isEmpty() -> emptyList()
            buttons.size >= SPLIT_COUNT -> buttons.chunked(FIRST_ROW_WHEN_SPLIT)
            else -> listOf(buttons)
        }
    }
}
