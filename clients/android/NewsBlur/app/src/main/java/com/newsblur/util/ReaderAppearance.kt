package com.newsblur.util

import android.content.Context
import android.content.SharedPreferences
import androidx.annotation.StringRes
import androidx.core.content.edit
import com.newsblur.R

/** One of the three screens a reader can style. */
enum class ReaderAppearanceArea(
    @StringRes val title: Int,
    val prefix: String,
) {
    FEEDS(R.string.reader_style_area_feeds, "fl_"),
    TITLES(R.string.reader_style_area_titles, "st_"),
    DETAIL(R.string.reader_style_area_story, "sd_"),
}

/** One choice of a setting: the stored value and the name the reader sees. [label] is used where the name is not translated. */
data class ReaderAppearanceOption(
    val value: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
)

/** A setting drawn as one row of choices, or (when [isToggle]) as an on and off switch. */
data class ReaderAppearanceSetting(
    val key: String,
    @StringRes val title: Int,
    val options: List<ReaderAppearanceOption>,
    val isToggle: Boolean = false,
)

/** A titled group of settings, such as Byline or Image. */
data class ReaderAppearanceGroup(
    @StringRes val title: Int,
    val settings: List<ReaderAppearanceSetting>,
)

/** A named set of choices. Settings a preset does not name go back to their defaults. */
data class ReaderAppearancePreset(
    val name: String,
    @StringRes val title: Int,
    val values: Map<String, String>,
)

/**
 * ReaderAppearance.kt holds the style choices for the feed list, story titles and the story, the same ones
 * the web reader offers in its Feeds, Story titles and Story menus (media/js/newsblur/views/appearance_popover.js)
 * and iOS in ReaderAppearance.swift. Each choice is a string preference under the web's own name (fl_counts,
 * st_title, sd_tags and so on), kept on this device. Size, spacing, preview length and image placement are older
 * preferences with their own storage, reached here through the keys below so presets and the Style screen
 * (ReaderStyleSheet.kt) can treat every choice alike.
 */
class ReaderAppearance(
    private val prefs: SharedPreferences,
) {
    constructor(context: Context) : this(context.getSharedPreferences(PrefConstants.PREFERENCES, Context.MODE_PRIVATE))

    /** The reader's choice for a setting, or its default. */
    fun value(key: String): String =
        when (key) {
            PREVIEW_TEXT -> previewTextValue()
            PREVIEW_IMAGE -> previewImageValue()
            FEED_SIZE -> sizeValue(prefs.getFloat(PrefConstants.PREFERENCE_LIST_TEXT_SIZE, 1f))
            FEED_SPACING -> spacingValue(prefs.getString(PrefConstants.SPACING_STYLE, null))
            // Story titles follow the feed list's size and spacing until a reader sets them apart.
            TITLE_SIZE ->
                if (prefs.contains(STORY_LIST_TEXT_SIZE_PREF)) {
                    sizeValue(prefs.getFloat(STORY_LIST_TEXT_SIZE_PREF, 1f))
                } else {
                    value(FEED_SIZE)
                }
            TITLE_SPACING -> prefs.getString(STORY_LIST_SPACING_PREF, null)?.let { spacingValue(it) } ?: value(FEED_SPACING)
            else -> {
                val stored = prefs.getString(key, null)?.takeIf { it.isNotEmpty() } ?: DEFAULTS[key].orEmpty()
                // Weight and size were one choice before they were two: Quiet was semibold, Larger was bold.
                if (key == "st_title") LEGACY_TITLE_WEIGHTS[stored] ?: stored else stored
            }
        }

    /** The title's size beside the row's base size, from the Story titles Size choice. */
    fun titleScale(): Float = TITLE_SCALES[value("st_size")] ?: 0.95f

    fun isOn(key: String): Boolean = value(key) != "off"

    fun set(
        key: String,
        newValue: String,
    ) {
        write(key, newValue)
        notifyChanged(key)
    }

    private fun write(
        key: String,
        newValue: String,
    ) {
        when (key) {
            PREVIEW_TEXT ->
                prefs.edit { putString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, PREVIEW_TEXT_STYLES[newValue] ?: return) }
            PREVIEW_IMAGE ->
                prefs.edit { putString(PrefConstants.STORIES_THUMBNAIL_STYLE, PREVIEW_IMAGE_STYLES[newValue] ?: return) }
            FEED_SIZE -> {
                // The story list keeps the size it was following, so the two move apart instead of together.
                val titles = value(TITLE_SIZE)
                prefs.edit {
                    putFloat(STORY_LIST_TEXT_SIZE_PREF, sizeFor(titles))
                    putFloat(PrefConstants.PREFERENCE_LIST_TEXT_SIZE, sizeFor(newValue))
                }
            }
            FEED_SPACING -> {
                val titles = value(TITLE_SPACING)
                prefs.edit {
                    putString(STORY_LIST_SPACING_PREF, spacingName(titles))
                    putString(PrefConstants.SPACING_STYLE, spacingName(newValue))
                }
            }
            TITLE_SIZE -> prefs.edit { putFloat(STORY_LIST_TEXT_SIZE_PREF, sizeFor(newValue)) }
            TITLE_SPACING -> prefs.edit { putString(STORY_LIST_SPACING_PREF, spacingName(newValue)) }
            else -> prefs.edit { putString(key, newValue) }
        }
    }

    // Typed setters for the size and spacing controls in the list menus (MainFeedListMenuPopup.kt, ItemListMenuPopup.kt).

    fun setFeedTextSize(size: Float) = set(FEED_SIZE, sizeValue(size))

    fun setFeedSpacingStyle(style: SpacingStyle) = set(FEED_SPACING, spacingValue(style.name))

    fun setTitleTextSize(size: Float) = set(TITLE_SIZE, sizeValue(size))

    fun setTitleSpacingStyle(style: SpacingStyle) = set(TITLE_SPACING, spacingValue(style.name))

    // Typed answers for the story list (StoryViewAdapter.kt).

    val titleTextSize: Float get() = sizeFor(value(TITLE_SIZE))

    val titleSpacingStyle: SpacingStyle get() = SpacingStyle.valueOf(spacingName(value(TITLE_SPACING)))

    private fun previewTextValue(): String {
        val stored = prefs.getString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, null) ?: StoryContentPreviewStyle.MEDIUM.name
        return PREVIEW_TEXT_STYLES.entries.firstOrNull { it.value == stored }?.key ?: "medium"
    }

    private fun previewImageValue(): String {
        val stored = prefs.getString(PrefConstants.STORIES_THUMBNAIL_STYLE, null) ?: ThumbnailStyle.RIGHT_LARGE.name
        return PREVIEW_IMAGE_STYLES.entries.firstOrNull { it.value == stored }?.key ?: "large_right"
    }

    private fun sizeValue(size: Float): String = ListTextSize.fromSize(size).name.lowercase()

    private fun sizeFor(value: String): Float = ListTextSize.entries.firstOrNull { it.name.lowercase() == value }?.size ?: 1f

    private fun spacingValue(stored: String?): String = if (stored == SpacingStyle.COMPACT.name) "compact" else "comfortable"

    private fun spacingName(value: String): String = if (value == "compact") SpacingStyle.COMPACT.name else SpacingStyle.COMFORTABLE.name

    // Presets

    private fun presetValue(
        preset: ReaderAppearancePreset,
        key: String,
        standard: ReaderAppearancePreset,
    ): String = preset.values[key] ?: standard.values[key] ?: DEFAULTS[key] ?: value(key)

    /** The preset whose every choice matches the reader's, or null when the reader has made their own mix. */
    fun currentPreset(area: ReaderAppearanceArea): ReaderAppearancePreset? {
        val all = presets(area)
        val keys = presetKeys(area)
        return all.firstOrNull { preset -> keys.all { value(it) == presetValue(preset, it, all.first()) } }
    }

    /** The name shown on the Style rows of the menus: the preset, or Custom. */
    fun currentPresetTitle(
        context: Context,
        area: ReaderAppearanceArea,
    ): String = context.getString(currentPreset(area)?.title ?: R.string.reader_style_custom)

    fun applyPreset(
        name: String,
        area: ReaderAppearanceArea,
    ) {
        val all = presets(area)
        val preset = all.firstOrNull { it.name == name } ?: return
        presetKeys(area).forEach { write(it, presetValue(preset, it, all.first())) }
        notifyChanged(null)
    }

    /** Classes for the story page's body, one per choice, named as the web names them (NB-sd-title-quiet). */
    fun storyBodyClasses(): String =
        presetKeys(ReaderAppearanceArea.DETAIL).joinToString(" ") { "NB-" + it.replace('_', '-') + "-" + value(it) }

    fun interface Listener {
        /** [key] is the changed setting, or null when a preset changed several at once. */
        fun onReaderAppearanceChanged(key: String?)
    }

    companion object {
        const val PREVIEW_TEXT = "preview_text"
        const val PREVIEW_IMAGE = "preview_image"
        const val FEED_SIZE = "feed_size"
        const val FEED_SPACING = "feed_spacing"
        const val TITLE_SIZE = "title_size"
        const val TITLE_SPACING = "title_spacing"

        private const val STORY_LIST_TEXT_SIZE_PREF = "story_list_text_size"
        private const val STORY_LIST_SPACING_PREF = "story_list_spacing_style"

        private val PREVIEW_TEXT_STYLES =
            mapOf(
                "title" to StoryContentPreviewStyle.NONE.name,
                "short" to StoryContentPreviewStyle.SMALL.name,
                "medium" to StoryContentPreviewStyle.MEDIUM.name,
                "long" to StoryContentPreviewStyle.LARGE.name,
            )

        private val PREVIEW_IMAGE_STYLES =
            mapOf(
                "none" to ThumbnailStyle.OFF.name,
                "small_left" to ThumbnailStyle.LEFT_SMALL.name,
                "large_left" to ThumbnailStyle.LEFT_LARGE.name,
                "large_right" to ThumbnailStyle.RIGHT_LARGE.name,
                "small_right" to ThumbnailStyle.RIGHT_SMALL.name,
            )

        private val DEFAULTS =
            mapOf(
                "fl_counts" to "square", "fl_lines" to "one", "fl_favicons" to "on", "fl_folders" to "regular",
                "st_title" to "semibold", "st_size" to "m", "st_place" to "below", "st_meta" to "site", "st_site" to "on",
                "st_author" to "on", "st_time" to "on", "st_dot" to "on", "st_preview" to "gray",
                "st_image" to "tall", "st_bar" to "inset", "st_read" to "fade",
                "sd_title" to "quiet", "sd_meta" to "inline", "sd_date" to "on", "sd_author" to "on",
                "sd_showtags" to "on", "sd_tags" to "pill", "sd_tagsat" to "line", "sd_actions" to "soft",
                "sd_actionsize" to "small", "sd_actionrest" to "ghost", "sd_labels" to "on", "sd_lede" to "off",
            )

        private val listeners = java.util.concurrent.CopyOnWriteArraySet<Listener>()

        fun addListener(listener: Listener) {
            listeners.add(listener)
        }

        fun removeListener(listener: Listener) {
            listeners.remove(listener)
        }

        private fun notifyChanged(key: String?) {
            listeners.forEach { it.onReaderAppearanceChanged(key) }
        }

        fun presets(area: ReaderAppearanceArea): List<ReaderAppearancePreset> =
            when (area) {
                ReaderAppearanceArea.FEEDS ->
                    listOf(
                        ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, emptyMap()),
                        ReaderAppearancePreset("rounded", R.string.reader_style_preset_rounded, mapOf("fl_counts" to "round")),
                        ReaderAppearancePreset(
                            "quiet",
                            R.string.reader_style_preset_minimal,
                            mapOf("fl_counts" to "plain", "fl_folders" to "quiet"),
                        ),
                    )
                // Four rows that look nothing alike. Each names the preview and image too, so moving between
                // presets always lands on the same row. Spacing and size stay the reader's own.
                ReaderAppearanceArea.TITLES ->
                    listOf(
                        ReaderAppearancePreset(
                            "standard",
                            R.string.reader_style_preset_standard,
                            mapOf(PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right"),
                        ),
                        ReaderAppearancePreset(
                            "bold",
                            R.string.reader_style_bold,
                            mapOf(
                                "st_title" to "bold", "st_size" to "xl", "st_place" to "above", "st_meta" to "caps", "st_preview" to "dark",
                                "st_bar" to "bar", PREVIEW_TEXT to "long", PREVIEW_IMAGE to "large_right",
                            ),
                        ),
                        ReaderAppearancePreset(
                            "compact",
                            R.string.compact,
                            mapOf(
                                "st_size" to "l", "st_place" to "between", "st_meta" to "time", "st_preview" to "small",
                                "st_image" to "square", "st_author" to "off", PREVIEW_TEXT to "short", PREVIEW_IMAGE to "small_left",
                            ),
                        ),
                        ReaderAppearancePreset(
                            "minimal",
                            R.string.reader_style_preset_minimal,
                            mapOf(
                                "st_title" to "bold", "st_size" to "l", "st_meta" to "quiet", "st_bar" to "hair", "st_read" to "weight",
                                "st_author" to "off", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "none",
                            ),
                        ),
                    )
                ReaderAppearanceArea.DETAIL ->
                    listOf(
                        ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, emptyMap()),
                        ReaderAppearancePreset(
                            "bold",
                            R.string.reader_style_bold,
                            mapOf(
                                "sd_title" to "bold", "sd_meta" to "author", "sd_tags" to "hash",
                                "sd_actionsize" to "regular", "sd_actionrest" to "full",
                            ),
                        ),
                        ReaderAppearancePreset(
                            "magazine",
                            R.string.reader_style_preset_magazine,
                            mapOf(
                                "sd_title" to "heavy", "sd_meta" to "caps", "sd_tags" to "caps", "sd_lede" to "on",
                                "sd_actions" to "pill", "sd_actionsize" to "regular", "sd_actionrest" to "faded",
                            ),
                        ),
                        ReaderAppearancePreset(
                            "minimal",
                            R.string.reader_style_preset_minimal,
                            mapOf("sd_title" to "medium", "sd_showtags" to "off", "sd_actions" to "pill", "sd_labels" to "off"),
                        ),
                    )
            }

        /** The keys a preset of this area decides: the area's own settings, plus the older ones its presets name. */
        fun presetKeys(area: ReaderAppearanceArea): List<String> {
            val keys = DEFAULTS.keys.filter { it.startsWith(area.prefix) }.sorted()
            return if (area == ReaderAppearanceArea.TITLES) keys + listOf(PREVIEW_TEXT, PREVIEW_IMAGE) else keys
        }

        private fun option(
            value: String,
            @StringRes title: Int,
        ) = ReaderAppearanceOption(value, title)

        private fun toggle(
            key: String,
            @StringRes title: Int,
        ) = ReaderAppearanceSetting(key, title, emptyList(), isToggle = true)

        // The size abbreviations stay language-neutral, like clothing sizes.
        private val sizeOptions = ListTextSize.entries.map { ReaderAppearanceOption(it.name.lowercase(), label = it.name) }

        private val LEGACY_TITLE_WEIGHTS = mapOf("quiet" to "semibold", "larger" to "bold")

        private val titleSizeOptions = listOf("xs", "s", "m", "l", "xl").map { ReaderAppearanceOption(it, label = it.uppercase()) }

        /** How much larger or smaller than the row's base size each title size is; the web's list is the same but for XL. */
        val TITLE_SCALES = mapOf("xs" to 0.85f, "s" to 0.9f, "m" to 0.95f, "l" to 1f, "xl" to 1.14f)

        private val spacingOptions = listOf(option("compact", R.string.compact), option("comfortable", R.string.comfortable))

        fun groups(area: ReaderAppearanceArea): List<ReaderAppearanceGroup> =
            when (area) {
                ReaderAppearanceArea.FEEDS ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_sites,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_counts",
                                    R.string.reader_style_unread_counts,
                                    listOf(
                                        option("square", R.string.reader_style_square),
                                        option("round", R.string.reader_style_round),
                                        option("plain", R.string.reader_style_number),
                                        option("hidden", R.string.reader_style_hidden),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "fl_lines",
                                    R.string.reader_style_site_names,
                                    listOf(option("one", R.string.reader_style_one_line), option("two", R.string.reader_style_two_lines)),
                                ),
                                toggle("fl_favicons", R.string.reader_style_site_icons),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_folders,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_folders",
                                    R.string.reader_style_folder_names,
                                    listOf(
                                        option("regular", R.string.reader_style_bold),
                                        option("quiet", R.string.reader_style_medium),
                                        option("caps", R.string.reader_style_capitals),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_text,
                            listOf(
                                ReaderAppearanceSetting(FEED_SIZE, R.string.reader_style_size, sizeOptions),
                                ReaderAppearanceSetting(FEED_SPACING, R.string.reader_style_spacing, spacingOptions),
                            ),
                        ),
                    )
                ReaderAppearanceArea.TITLES ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_title,
                            listOf(
                                ReaderAppearanceSetting(
                                    "st_title",
                                    R.string.reader_style_weight,
                                    listOf(
                                        option("regular", R.string.reader_style_regular),
                                        option("medium", R.string.reader_style_medium),
                                        option("semibold", R.string.reader_style_semibold),
                                        option("bold", R.string.reader_style_bold),
                                    ),
                                ),
                                // The title's size beside the rest of the row; the Text group's Size scales the whole row.
                                ReaderAppearanceSetting("st_size", R.string.reader_style_size, titleSizeOptions),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_byline,
                            listOf(
                                ReaderAppearanceSetting(
                                    "st_place",
                                    R.string.reader_style_position,
                                    listOf(
                                        option("below", R.string.reader_style_below_preview),
                                        option("between", R.string.reader_style_under_title),
                                        option("above", R.string.reader_style_above_title),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "st_meta",
                                    R.string.reader_style_style,
                                    listOf(
                                        option("site", R.string.reader_style_site_in_bold),
                                        option("quiet", R.string.reader_style_all_gray),
                                        option("time", R.string.reader_style_time_on_right),
                                        option("caps", R.string.reader_style_capitals),
                                    ),
                                ),
                                toggle("st_site", R.string.reader_style_site),
                                toggle("st_author", R.string.reader_style_author),
                                toggle("st_time", R.string.reader_style_time),
                                toggle("st_dot", R.string.reader_style_unread_mark),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_preview,
                            listOf(
                                ReaderAppearanceSetting(
                                    PREVIEW_TEXT,
                                    R.string.reader_style_length,
                                    listOf(
                                        option("title", R.string.reader_style_none),
                                        option("short", R.string.reader_style_short),
                                        option("medium", R.string.reader_style_medium),
                                        option("long", R.string.reader_style_long),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "st_preview",
                                    R.string.reader_style_group_text,
                                    listOf(
                                        option("light", R.string.reader_style_lighter),
                                        option("gray", R.string.reader_style_gray),
                                        option("dark", R.string.reader_style_darker),
                                        option("small", R.string.reader_style_smaller),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_image,
                            listOf(
                                ReaderAppearanceSetting(
                                    PREVIEW_IMAGE,
                                    R.string.reader_style_placement,
                                    listOf(
                                        option("none", R.string.reader_style_none),
                                        option("small_left", R.string.reader_style_small_left),
                                        option("large_left", R.string.reader_style_large_left),
                                        option("large_right", R.string.reader_style_large_right),
                                        option("small_right", R.string.reader_style_small_right),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "st_image",
                                    R.string.reader_style_shape,
                                    listOf(
                                        option("tall", R.string.reader_style_story_height),
                                        option("square", R.string.reader_style_square),
                                        option("wide", R.string.reader_style_landscape),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_row,
                            listOf(
                                ReaderAppearanceSetting(
                                    "st_bar",
                                    R.string.reader_style_site_color,
                                    listOf(
                                        option("inset", R.string.reader_style_inset),
                                        option("bar", R.string.reader_style_bar),
                                        option("hair", R.string.reader_style_hairline),
                                        option("none", R.string.reader_style_none),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "st_read",
                                    R.string.reader_style_read_stories,
                                    listOf(
                                        option("fade", R.string.reader_style_faded),
                                        option("soft", R.string.reader_style_lightly),
                                        option("weight", R.string.reader_style_regular_weight),
                                    ),
                                ),
                                ReaderAppearanceSetting(TITLE_SPACING, R.string.reader_style_spacing, spacingOptions),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_text,
                            listOf(ReaderAppearanceSetting(TITLE_SIZE, R.string.reader_style_size, sizeOptions)),
                        ),
                    )
                ReaderAppearanceArea.DETAIL ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_story_text,
                            listOf(toggle("sd_lede", R.string.reader_style_larger_first_paragraph)),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_story_header,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_title",
                                    R.string.reader_style_group_title,
                                    listOf(
                                        option("quiet", R.string.reader_style_small),
                                        option("medium", R.string.reader_style_medium),
                                        option("large", R.string.reader_style_large),
                                        option("bold", R.string.reader_style_bold),
                                        option("heavy", R.string.reader_style_heavy),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "sd_meta",
                                    R.string.reader_style_group_byline,
                                    listOf(
                                        option("inline", R.string.reader_style_date_author),
                                        option("author", R.string.reader_style_author_date),
                                        option("stacked", R.string.reader_style_stacked),
                                        option("caps", R.string.reader_style_capitals),
                                    ),
                                ),
                                toggle("sd_date", R.string.reader_style_date),
                                toggle("sd_author", R.string.reader_style_author),
                                toggle("sd_showtags", R.string.reader_style_group_tags),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_tags,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_tags",
                                    R.string.reader_style_style,
                                    listOf(
                                        option("pill", R.string.reader_style_filled),
                                        option("outline", R.string.reader_style_outlined),
                                        option("hash", R.string.reader_style_hash_tags),
                                        option("caps", R.string.reader_style_capitals),
                                        option("link", R.string.reader_style_links),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_actions,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_actions",
                                    R.string.reader_style_shape,
                                    listOf(
                                        option("soft", R.string.reader_style_filled),
                                        option("round", R.string.reader_style_round),
                                        option("pill", R.string.reader_style_outlined),
                                        option("ios", R.string.reader_style_bordered),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "sd_actionsize",
                                    R.string.reader_style_size,
                                    listOf(option("small", R.string.reader_style_small), option("regular", R.string.reader_style_regular)),
                                ),
                                ReaderAppearanceSetting(
                                    "sd_actionrest",
                                    R.string.reader_style_at_rest,
                                    listOf(
                                        option("ghost", R.string.reader_style_ghost),
                                        option("faded", R.string.reader_style_faded),
                                        option("full", R.string.reader_style_full),
                                    ),
                                ),
                                toggle("sd_labels", R.string.reader_style_names),
                            ),
                        ),
                    )
            }
    }
}
