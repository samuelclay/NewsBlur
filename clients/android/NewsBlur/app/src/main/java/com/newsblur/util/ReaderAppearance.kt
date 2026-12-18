package com.newsblur.util

import android.content.Context
import android.content.SharedPreferences
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.core.content.edit
import com.newsblur.R
import com.newsblur.widget.WidgetStoryRow

/** One of the screens (or story title modes) a reader can style. */
enum class ReaderAppearanceArea(
    @StringRes val title: Int,
    val prefix: String,
) {
    FEEDS(R.string.reader_style_area_feeds, "fl_"),
    TITLES(R.string.reader_style_area_titles, "st_"),
    MAGAZINE(R.string.reader_style_area_titles, "sm_"),
    GRID(R.string.reader_style_area_titles, "sg_"),
    DETAIL(R.string.reader_style_area_story, "sd_"),
    ;

    val isStoryTitlesMode: Boolean
        get() = this == TITLES || this == MAGAZINE || this == GRID

    fun toStoryListStyle(): StoryListStyle =
        when (this) {
            MAGAZINE -> StoryListStyle.MAGAZINE
            GRID -> StoryListStyle.GRID
            else -> StoryListStyle.LIST
        }

    companion object {
        /** The three top-level tabs shown in ReaderStyleSheet.kt so headers never overflow narrow phones. */
        val topTabs: List<ReaderAppearanceArea> = listOf(FEEDS, TITLES, DETAIL)

        @JvmStatic
        fun forStoryListStyle(style: StoryListStyle?): ReaderAppearanceArea =
            when {
                style == null -> TITLES
                style.isMagazine() -> MAGAZINE
                style.isGrid() -> GRID
                else -> TITLES
            }
    }
}

/** One choice of a setting: the stored value and the name the reader sees. [label] is used where the name is not translated. */
data class ReaderAppearanceOption(
    val value: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
    val showIcon: Boolean = true,
)

/**
 * One on and off chip of a [ReaderAppearanceSetting.switches] row. It is one of the account's own preferences
 * ([prefKey], kept by ListenPreferences.kt and shared with the web and iOS), not a style choice of this device.
 * Its [icon] is the one the story button it turns on carries (StoryButtons.kt). A button's glyph is one colour
 * and takes the chip's ink ([isIconTinted]); a sharing service's is its brand image and is drawn as it is.
 */
data class ReaderAppearanceSwitch(
    val prefKey: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
    @DrawableRes val icon: Int = 0,
    val isIconTinted: Boolean = true,
)

/**
 * A setting drawn as one row of choices, or (when [isToggle]) as an on and off switch, or (when it has
 * [switches]) as a row of on and off chips, each an account preference. No preset touches the last kind.
 */
data class ReaderAppearanceSetting(
    val key: String,
    @StringRes val title: Int,
    val options: List<ReaderAppearanceOption>,
    val isToggle: Boolean = false,
    val switches: List<ReaderAppearanceSwitch> = emptyList(),
    val isSupplemental: Boolean = false,
) {
    /** ReaderStyleSheet.kt shows the effective choice without replacing a value another layout can use. */
    fun selectedValue(stored: String): String =
        when {
            isSupplemental || options.any { it.value == stored } -> stored
            key == "sg_cols" -> "2"
            key == "sd_meta" && stored == "stacked" -> "author"
            stored == "semibold" && options.any { it.value == "bold" } -> "bold"
            else -> options.first().value
        }
}

/** A titled group of settings, such as Byline or Image. */
data class ReaderAppearanceGroup(
    @StringRes val title: Int,
    val settings: List<ReaderAppearanceSetting>,
)

/**
 * A named set of choices. Settings a preset does not name go back to their defaults. [family] is the labelled
 * row of the Style screen the preset sits in ([ReaderAppearance.presetFamilies]).
 */
data class ReaderAppearancePreset(
    val name: String,
    @StringRes val title: Int,
    val values: Map<String, String>,
    val family: String? = null,
)

/** One labelled row of presets on the Style screen. [label] is used where the name is not translated. */
data class ReaderAppearancePresetFamily(
    val name: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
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
                // A choice made under a setting that has since been split up is read until its new setting is chosen.
                val stored = prefs.getString(key, null)?.takeIf { it.isNotEmpty() } ?: legacyValue(key) ?: DEFAULTS[key].orEmpty()
                // Weight and size were one choice before they were two: Quiet was semibold, Larger was bold.
                when (key) {
                    "st_title" -> LEGACY_TITLE_WEIGHTS[stored] ?: stored
                    // FeedListLayoutStyle.kt used semibold for Mail's unread sites when the saved weight was regular.
                    "fl_sweight" -> if (stored == "regular" && value("fl_list") == "mail") "semibold" else stored
                    // Folder names had a quieter choice before they had a color and a weight of their own.
                    "fl_folders" -> if (stored == "quiet") "regular" else stored
                    else -> stored
                }
            }
        }

    /**
     * What an older build's choice means for a setting that has replaced it, or null when there is none.
     * The preview had one Text choice (st_preview) before it had a size and a color, the story titles' Larger
     * weight (st_title) was also a size, and the story's title had one choice (sd_title) before it had a size
     * and a weight.
     */
    private fun legacyValue(key: String): String? =
        when (key) {
            "st_pcolor" -> LEGACY_PREVIEW_COLORS[prefs.getString("st_preview", null)]
            "st_psize" -> if (prefs.getString("st_preview", null) == "small") "s" else null
            "st_size" -> if (prefs.getString("st_title", null) == "larger") "xl" else null
            // This app drew a "quiet" folder name in its regular weight at about two thirds strength, which is
            // the Gray color now. The web drew its own in a medium weight, so it reads the same value as a weight.
            "fl_fcolor" -> if (prefs.getString("fl_folders", null) == "quiet") "gray" else null
            "sd_tsize" -> LEGACY_STORY_TITLES[prefs.getString("sd_title", null)]?.first
            "sd_tweight" -> LEGACY_STORY_TITLES[prefs.getString("sd_title", null)]?.second
            else -> null
        }

    /** The title's size beside the row's base size, from the Story titles Size choice. */
    fun titleScale(): Float = TITLE_SCALES[value("st_size")] ?: 0.95f

    fun isOn(key: String): Boolean = value(key) != "off"

    fun set(
        key: String,
        newValue: String,
    ) {
        if (key == "fl_list" && value(key) != newValue) {
            chooseFeedLayout(newValue)
        } else {
            write(key, newValue)
        }
        notifyChanged(key)
    }

    /** FeedListLayoutStyle.kt draws Dots in place of square counts and Large's caption in place of a badge. */
    private fun chooseFeedLayout(layout: String) {
        val countsHidden = value("fl_counts") == "hidden"
        val leavingCaption = value("fl_list") == "large" && countsHidden
        val needsCount = layout == "dots" || layout == "large" || (layout == "tintcounts" && countsHidden)
        prefs.edit {
            putString("fl_list", layout)
            if (needsCount || leavingCaption) {
                putString("fl_counts", FEED_LAYOUT_TEXT[layout]?.get("fl_counts") ?: DEFAULTS.getValue("fl_counts"))
            }
            if (layout == "colordots") putString("fl_favicons", "on")
        }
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
            else ->
                prefs.edit {
                    // An old choice that also stood for a second setting keeps that second meaning when it is
                    // replaced: a Larger title stays extra large, and a quiet folder name stays gray.
                    LEGACY_COMPANIONS[key]?.let { (old, companion, value) ->
                        if (prefs.getString(key, null) == old && prefs.getString(companion, null).isNullOrEmpty()) {
                            putString(companion, value)
                        }
                    }
                    putString(key, newValue)
                }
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

    /** Whether Standard and Band pin the feed title bar above the story while scrolling (`sd_sticky`). */
    val isFeedBarSticky: Boolean get() = isOn("sd_sticky")

    /**
     * ReaderStyleSheet.kt omits choices a layout fixes without changing the reader's stored preferences.
     * Main.java has no feed context, so it offers choices that apply in either a single feed or a river.
     */
    fun groups(
        area: ReaderAppearanceArea,
        singleFeed: Boolean? = null,
        widthDp: Int? = null,
        hasWidget: Boolean = false,
        hasStoryActions: Boolean = true,
    ): List<ReaderAppearanceGroup> {
        val groups = Companion.groups(area)
        val visible =
            groups.mapNotNull { group ->
                val settings =
                    group.settings.mapNotNull { setting ->
                        when (area) {
                            ReaderAppearanceArea.FEEDS -> feedSetting(setting)
                            ReaderAppearanceArea.TITLES -> rowSetting(setting, singleFeed == true)
                            ReaderAppearanceArea.GRID, ReaderAppearanceArea.MAGAZINE ->
                                cardSetting(setting, area, singleFeed == true, widthDp)
                            ReaderAppearanceArea.DETAIL ->
                                headerSetting(setting, widthDp, isSiteBarNamed = singleFeed == false, hasStoryActions = hasStoryActions)
                        }
                    }
                if (settings.isEmpty()) null else group.copy(settings = settings)
            }
        if (!hasWidget || area != ReaderAppearanceArea.TITLES) return visible

        // WidgetStoryRow.kt draws a standard row. Keep its controls under Widget when the list fixes them.
        val shown = visible.flatMap { it.settings }.associateBy { it.key }
        val widgetOnly =
            groups
                .flatMap { it.settings }
                .filter { it.key in WidgetStoryRow.STYLE_KEYS && (it.key !in shown || it.key == "st_meta") }
                .mapNotNull { rowSetting(it, singleFeed = false, forWidget = true) }
                .mapNotNull { setting ->
                    // ReaderStyleSheet.kt may already offer part of the widget's byline choices in the list.
                    val listed = shown[setting.key] ?: return@mapNotNull setting
                    val extra = setting.options - listed.options.toSet()
                    if (extra.isEmpty()) null else setting.copy(options = extra, isSupplemental = true)
                }
        return if (widgetOnly.isEmpty()) visible else visible + ReaderAppearanceGroup(R.string.widget, widgetOnly)
    }

    /** ReaderTextStyle.kt, StoryCardChrome.kt and the row binders use just regular and bold for serif and monospace. */
    private fun ReaderAppearanceSetting.fontWeights(twoWeights: Boolean): ReaderAppearanceSetting =
        if (twoWeights) copy(options = options.filter { it.value == "regular" || it.value == "bold" }) else this

    private fun feedSetting(setting: ReaderAppearanceSetting): ReaderAppearanceSetting? {
        val counts = value("fl_counts")
        val layout = FeedListLayout.of(value("fl_list"))
        return when (setting.key) {
            "fl_counts" ->
                setting.copy(
                    options =
                        setting.options.map {
                            when {
                                layout == FeedListLayout.DOTS && it.value == "square" ->
                                    it.copy(
                                        title = R.string.reader_style_list_dots,
                                        showIcon = false,
                                    )
                                layout == FeedListLayout.LARGE && it.value == "hidden" ->
                                    it.copy(
                                        title = R.string.reader_style_under_title,
                                        showIcon = false,
                                    )
                                else -> it
                            }
                        },
                )
            "fl_sweight" ->
                if (layout == FeedListLayout.MAIL) {
                    setting.copy(title = R.string.reader_style_unread_weight, options = setting.options.filterNot { it.value == "regular" })
                } else {
                    setting.fontWeights(layout == FeedListLayout.TERMINAL)
                }
            "fl_fweight" -> setting.fontWeights(layout == FeedListLayout.TERMINAL)
            "fl_cweight" ->
                setting
                    .takeUnless { counts == "hidden" || (layout == FeedListLayout.DOTS && counts == "square") }
                    ?.fontWeights(layout == FeedListLayout.TERMINAL)
            "fl_csize", "fl_ccolor" -> setting.takeUnless { counts == "hidden" }
            else -> setting
        }
    }

    private fun rowSetting(
        setting: ReaderAppearanceSetting,
        singleFeed: Boolean,
        forWidget: Boolean = false,
    ): ReaderAppearanceSetting? {
        val row = if (forWidget) StoryRowLayout.STANDARD else StoryRowLayout.of(value("st_row"))
        val showSite = !singleFeed && isOn("st_site")
        val site = showSite && row.site != StoryRowSite.WORDMARK
        val showTime = isOn("st_time")
        val time = showTime && row != StoryRowLayout.DATELINE
        val author = isOn("st_author")
        val hasByline = site || time || author
        val hasLabel = showSite || showTime || author
        val chipOnly = row == StoryRowLayout.CHIP && !time && !author
        // StoryRowLayoutStyle.kt uses the byline color for Inbox's read label. Other separate labels keep the site color.
        val siteUsesBylineColor = showSite && (row.site == StoryRowSite.BYLINE || row == StoryRowLayout.INBOX)
        val fixedEdge = row == StoryRowLayout.BLOCK || row == StoryRowLayout.DATELINE
        val preview = row != StoryRowLayout.COVER && value(PREVIEW_TEXT) != "title"
        return when (setting.key) {
            "st_site" -> setting.takeUnless { singleFeed }
            "st_place" ->
                when {
                    !hasByline || row.place != null -> null
                    preview -> setting
                    else -> setting.copy(options = setting.options.filterNot { it.value == "below" })
                }
            "st_meta" -> {
                if (!hasByline) return null
                // StoryRowStyle.kt emphasizes the site relative to the rest of the line. WidgetStoryRow.kt also changes its color.
                val canEmphasizeSite = forWidget || ((author || time) && value("st_mweight") != "bold")
                val choices =
                    setting.options.filter {
                        when (it.value) {
                            "site" -> site && row.site == StoryRowSite.BYLINE && canEmphasizeSite
                            "time" -> time && (site || author)
                            else -> true
                        }
                    }
                setting.copy(options = choices)
            }
            "st_title" -> setting.fontWeights(row == StoryRowLayout.GAZETTE)
            "st_mweight" -> setting.takeIf { hasByline && row != StoryRowLayout.TERMINAL && !chipOnly }
            "st_msize" -> setting.takeIf { hasLabel }
            "st_mcolor" -> setting.takeIf { siteUsesBylineColor || showTime || author }
            "st_bar" -> setting.takeUnless { fixedEdge }
            PREVIEW_TEXT -> setting.takeUnless { row == StoryRowLayout.COVER }
            "st_psize", "st_pcolor" -> setting.takeIf { preview }
            "st_pweight" -> setting.takeIf { preview }?.fontWeights(row == StoryRowLayout.GAZETTE)
            "st_image" -> setting.takeIf { row.image == StoryRowImage.SIDE && value(PREVIEW_IMAGE) != "none" }
            PREVIEW_IMAGE ->
                when {
                    row.image != StoryRowImage.SIDE -> fixedImage(setting, "large_right")
                    fixedEdge -> {
                        val side = if (value(PREVIEW_IMAGE).endsWith("_left")) "left" else "right"
                        setting.copy(
                            options =
                                listOf(
                                    option("none", R.string.reader_style_none),
                                    ReaderAppearanceOption("small_$side", R.string.reader_style_small, showIcon = false),
                                    ReaderAppearanceOption("large_$side", R.string.reader_style_large, showIcon = false),
                                ),
                        )
                    }
                    else -> setting
                }
            else -> setting
        }
    }

    private fun cardSetting(
        setting: ReaderAppearanceSetting,
        area: ReaderAppearanceArea,
        singleFeed: Boolean,
        widthDp: Int?,
    ): ReaderAppearanceSetting? =
        when (setting.key) {
            "sg_site", "sm_site" -> setting.takeUnless { singleFeed }
            "sg_msize", "sm_msize" -> setting.takeIf { canStyleCardByline(area, singleFeed, sizing = true) }
            "sg_mcolor", "sm_mcolor" -> setting.takeIf { canStyleCardByline(area, singleFeed, sizing = false) }
            "sg_title" -> setting.fontWeights(StoryGridCardLayout.of(value("sg_card")) == StoryGridCardLayout.GAZETTE)
            "sm_title" -> setting.fontWeights(StoryMagazineLayout.of(value("sm_layout")).hasSerifTitle)
            "sg_psize", "sg_pcolor", "sm_psize", "sm_pcolor" -> setting.takeUnless { value(area.prefix + "preview") == "title" }
            "sg_cols" ->
                if (widthDp != null && !StoryGridCardLayout.showsWideColumnChoices(widthDp)) {
                    setting.copy(options = setting.options.filter { it.value in setOf("auto", "1", "2") })
                } else {
                    setting
                }
            "sg_aspect" ->
                when (StoryGridCardLayout.of(value("sg_card"))) {
                    StoryGridCardLayout.COVER, StoryGridCardLayout.GLASS -> fixedImage(setting, "16x10")
                    else -> setting
                }
            "sm_width" -> setting.takeUnless { widthDp != null && widthDp <= StoryMagazineLayout.maxColumnWidthDp("narrow") }
            "sm_image" -> magazineImage(setting, wide = widthDp == null || widthDp >= StoryMagazineLayout.WIDE_SPREAD_MIN_DP)
            else -> setting
        }

    /** StoryGridCardBinder.kt and StoryMagazineCardBinder.kt keep some pills and site colors fixed. */
    private fun canStyleCardByline(
        area: ReaderAppearanceArea,
        singleFeed: Boolean,
        sizing: Boolean,
    ): Boolean {
        val prefix = area.prefix
        if (isOn(prefix + "time")) return true
        val site = !singleFeed && isOn(prefix + "site")
        val author = isOn(prefix + "author")
        val tag = isOn(prefix + "tag")
        if (area == ReaderAppearanceArea.GRID) {
            return when (StoryGridCardLayout.of(value("sg_card"))) {
                StoryGridCardLayout.GAZETTE, StoryGridCardLayout.COVER -> site || author || tag
                StoryGridCardLayout.FOLIO -> sizing || author || tag
                StoryGridCardLayout.TERMINAL -> sizing && (site || author || tag)
                StoryGridCardLayout.TINTED -> author || (sizing && (site || tag))
                StoryGridCardLayout.SPINE -> author || (sizing && site)
                else -> site || author
            }
        }
        if (author) return true
        return when (StoryMagazineLayout.of(value("sm_layout"))) {
            StoryMagazineLayout.STANDARD, StoryMagazineLayout.DIGEST, StoryMagazineLayout.COVER, StoryMagazineLayout.OVERLAP -> site
            StoryMagazineLayout.MASTHEAD -> sizing && site
            StoryMagazineLayout.TINTED -> tag || (sizing && site)
            StoryMagazineLayout.INDEX -> sizing
            StoryMagazineLayout.BROADSHEET, StoryMagazineLayout.REVIEW, StoryMagazineLayout.PULLCARD -> sizing && (site || tag)
            else -> site || tag
        }
    }

    fun magazineImagePosition(
        layout: StoryMagazineLayout,
        wide: Boolean,
    ): String {
        val saved = value("sm_image")
        return if (!wide && layout.stacksCompactImage && saved != "none") "top" else saved
    }

    /** StoryMagazineCardBinder.kt places some images itself. Keep the saved placement when switching layouts. */
    private fun magazineImage(
        setting: ReaderAppearanceSetting,
        wide: Boolean,
    ): ReaderAppearanceSetting {
        val layout = StoryMagazineLayout.of(value("sm_layout"))
        val side = value(setting.key).takeUnless { it == "none" || it == "top" } ?: "right"
        val none = option("none", R.string.reader_style_none)
        if (layout.stacksCompactImage) return if (wide) setting else fixedImage(setting, "top")
        return when (layout) {
            StoryMagazineLayout.STANDARD, StoryMagazineLayout.LEAD -> setting
            StoryMagazineLayout.QUIET ->
                if (wide) {
                    setting
                } else {
                    setting.copy(
                        options =
                            listOf(
                                none,
                                option("top", R.string.reader_style_top),
                                ReaderAppearanceOption(side, R.string.settings_story_toolbar_bottom, showIcon = false),
                            ),
                    )
                }
            StoryMagazineLayout.INDEX ->
                if (!wide) {
                    fixedImage(setting, "top")
                } else {
                    setting.copy(
                        options =
                            listOf(
                                none,
                                ReaderAppearanceOption("top", R.string.settings_story_toolbar_bottom, showIcon = false),
                                ReaderAppearanceOption(side, R.string.reader_style_right, showIcon = false),
                            ),
                    )
                }
            else -> fixedImage(setting, "top")
        }
    }

    private fun fixedImage(
        setting: ReaderAppearanceSetting,
        default: String,
    ): ReaderAppearanceSetting {
        val enabled = value(setting.key).takeUnless { it == "none" } ?: default
        return setting.copy(
            options =
                listOf(
                    option("none", R.string.reader_style_none),
                    ReaderAppearanceOption(enabled, R.string.reader_style_group_image, showIcon = false),
                ),
        )
    }

    private fun headerSetting(
        setting: ReaderAppearanceSetting,
        widthDp: Int?,
        isSiteBarNamed: Boolean,
        hasStoryActions: Boolean,
    ): ReaderAppearanceSetting? {
        val header = StoryHeaderLayout.of(value("sd_header"))
        val author = isOn("sd_author")
        val date = isOn("sd_date") && header.dateInByline(isSiteBarNamed)
        // ReadingStoryHeader.kt gives the site a fixed color and weight except in Quiet.
        val hasPlainText = author || date || header.showsReadTime || header == StoryHeaderLayout.QUIET
        return when (setting.key) {
            "sd_actions", "sd_actionsize", "sd_actionrest", "sd_labels" -> setting.takeIf { hasStoryActions }
            "sd_sticky" -> setting.takeIf { header.site == StoryHeaderSite.BAR }
            "sd_meta" ->
                when {
                    !author || !date || header == StoryHeaderLayout.BYLINE -> null
                    // ReadingStoryHeader.kt always stacks Margin's side column, including Author first.
                    header == StoryHeaderLayout.MARGIN && widthDp != null && widthDp >= StoryHeaderLayout.WIDE_HEADER_DP ->
                        setting.copy(options = setting.options.filterNot { it.value == "stacked" })
                    else -> setting
                }
            "sd_tweight" -> setting.fontWeights(header == StoryHeaderLayout.GAZETTE)
            "sd_msize" -> setting.takeIf { hasPlainText || header.site == StoryHeaderSite.BYLINE }
            "sd_mcolor" -> setting.takeIf { hasPlainText }
            "sd_mweight" -> setting.takeIf { hasPlainText && header != StoryHeaderLayout.TERMINAL }
            "sd_tags", "sd_gsize", "sd_gweight" -> setting.takeIf { isOn("sd_showtags") }
            "sd_gcolor" ->
                setting.takeIf {
                    isOn("sd_showtags") &&
                        header != StoryHeaderLayout.TINTED &&
                        (value("sd_tags") != "link" || header.isOnDark)
                }
            else -> setting
        }
    }

    /** Classes for the story page's body, one per choice, named as the web names them (NB-sd-tsize-m). */
    fun storyBodyClasses(): String =
        DEFAULTS.keys
            .filter { it.startsWith(ReaderAppearanceArea.DETAIL.prefix) }
            .sorted()
            .joinToString(" ") { "NB-" + it.replace('_', '-') + "-" + value(it) }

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

        // Rows of the account's on and off choices on the Style screen. They name a row, not a stored value.
        const val STORY_BUTTONS = "story_buttons"
        const val STORY_SHARING = "story_sharing"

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
                "fl_list" to "standard", "fl_counts" to "square", "fl_lines" to "one", "fl_favicons" to "on",
                "fl_folders" to "regular",
                "st_row" to "standard", "st_title" to "semibold", "st_size" to "m", "st_place" to "below", "st_meta" to "site", "st_site" to "on",
                "st_author" to "on", "st_time" to "on", "st_dot" to "on",
                "st_image" to "tall", "st_bar" to "inset", "st_read" to "fade",
                "sd_header" to "standard", "sd_sticky" to "on", "sd_meta" to "inline", "sd_date" to "on", "sd_author" to "on",
                "sd_showtags" to "on", "sd_tags" to "pill", "sd_tagsat" to "line", "sd_actions" to "soft",
                "sd_actionsize" to "small", "sd_actionrest" to "faded", "sd_labels" to "on", "sd_lede" to "off",
                // Every piece of text has a size, a color and a weight. Each default is the one that draws the
                // text as this app has always drawn it, so site names, folder names and the story's title start
                // at the regular weight they have here, where the web starts them heavier.
                "fl_ssize" to "m", "fl_scolor" to "dark", "fl_sweight" to "regular",
                "fl_fsize" to "m", "fl_fcolor" to "black", "fl_fweight" to "regular",
                "fl_csize" to "m", "fl_ccolor" to "black", "fl_cweight" to "bold",
                "st_color" to "black",
                "st_msize" to "m", "st_mcolor" to "light", "st_mweight" to "regular",
                "st_psize" to "s", "st_pcolor" to "gray", "st_pweight" to "regular",
                "sd_tsize" to "m", "sd_tcolor" to "black", "sd_tweight" to "regular",
                "sd_msize" to "m", "sd_mcolor" to "light", "sd_mweight" to "regular",
                "sd_gsize" to "m", "sd_gcolor" to "gray", "sd_gweight" to "regular",
                // ReaderAppearance.kt: independent Grid (sg_*) defaults; sg_cols and sg_height stay viewport/user prefs outside presets.
                "sg_card" to "standard", "sg_cols" to "auto", "sg_height" to "auto",
                "sg_aspect" to "16x10", "sg_preview" to "medium", "sg_bar" to "inset",
                "sg_size" to "m", "sg_color" to "black", "sg_title" to "semibold",
                "sg_site" to "on", "sg_author" to "on", "sg_time" to "on", "sg_dot" to "on", "sg_tag" to "off",
                "sg_msize" to "m", "sg_mcolor" to "light",
                "sg_psize" to "s", "sg_pcolor" to "gray",
                "sg_read" to "fade", "sg_spacing" to "comfortable",
                // ReaderAppearance.kt: independent Magazine (sm_*) defaults.
                "sm_layout" to "standard", "sm_width" to "standard", "sm_image" to "right",
                "sm_preview" to "large", "sm_bar" to "inset",
                "sm_size" to "m", "sm_color" to "black", "sm_title" to "bold",
                "sm_site" to "on", "sm_author" to "on", "sm_time" to "on", "sm_dot" to "on", "sm_tag" to "on",
                "sm_msize" to "m", "sm_mcolor" to "light",
                "sm_psize" to "m", "sm_pcolor" to "dark",
                "sm_read" to "fade", "sm_spacing" to "comfortable",
            )

        private val listeners = java.util.concurrent.CopyOnWriteArraySet<Listener>()

        fun addListener(listener: Listener) {
            listeners.add(listener)
        }

        fun removeListener(listener: Listener) {
            listeners.remove(listener)
        }

        /**
         * Tells the open story that one of the account's story button or sharing choices changed, so it draws
         * its buttons again. [prefKey] is the preference's own name (show_sideoption_save, story_share_reddit).
         */
        fun notifyStoryChoiceChanged(prefKey: String) = notifyChanged(prefKey)

        private fun notifyChanged(key: String?) {
            listeners.forEach { it.onReaderAppearanceChanged(key) }
        }

        fun presets(area: ReaderAppearanceArea): List<ReaderAppearancePreset> =
            when (area) {
                ReaderAppearanceArea.FEEDS ->
                    listOf(
                        ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, emptyMap(), family = "newsblur"),
                        ReaderAppearancePreset(
                            "rounded",
                            R.string.reader_style_preset_rounded,
                            mapOf("fl_counts" to "round"),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "quiet",
                            R.string.reader_style_preset_minimal,
                            // Folder names step back. Here they are already at the regular weight, so they
                            // step back in color, where the web takes them from bold to medium.
                            mapOf("fl_counts" to "plain", "fl_fcolor" to "gray"),
                            family = "newsblur",
                        ),
                    ) + feedLayoutPresets
                // Seven rows that look nothing alike, then one preset for every row layout. Each names the preview,
                // the image and the spacing too, so moving between presets always lands on the same row. Size
                // stays the reader's own.
                ReaderAppearanceArea.TITLES ->
                    listOf(
                        ReaderAppearancePreset(
                            "standard",
                            R.string.reader_style_preset_standard,
                            // ReaderAppearance.kt: Standard keeps the large right image Android has always drawn,
                            // so a reader who changed nothing is on Standard; the web's Standard image is small.
                            mapOf(PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable"),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "headline",
                            R.string.reader_style_preset_headline,
                            mapOf(
                                "st_title" to "bold", "st_size" to "xl", "st_place" to "above", "st_meta" to "caps", "st_psize" to "l",
                                "st_pcolor" to "dark", "st_bar" to "bar", PREVIEW_TEXT to "long", PREVIEW_IMAGE to "large_right",
                            ),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "magazine",
                            R.string.reader_style_preset_magazine,
                            mapOf(
                                "st_title" to "bold", "st_size" to "l", "st_psize" to "m", "st_pcolor" to "dark",
                                PREVIEW_TEXT to "long", PREVIEW_IMAGE to "large_left",
                            ),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "large",
                            R.string.reader_style_large,
                            mapOf("st_size" to "xl", "st_psize" to "l"),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "soft",
                            R.string.reader_style_preset_soft,
                            mapOf(
                                "st_title" to "medium", "st_color" to "gray", "st_psize" to "m", "st_pcolor" to "lighter",
                                "st_mcolor" to "lighter", "st_meta" to "quiet", "st_bar" to "none",
                            ),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "compact",
                            R.string.compact,
                            mapOf(
                                "st_size" to "s", "st_pcolor" to "light", "st_msize" to "xs",
                                "st_place" to "between", "st_meta" to "time", "st_image" to "square", "st_author" to "off",
                                PREVIEW_TEXT to "short", PREVIEW_IMAGE to "small_left", TITLE_SPACING to "compact",
                            ),
                            family = "newsblur",
                        ),
                        ReaderAppearancePreset(
                            "minimal",
                            R.string.reader_style_preset_minimal,
                            mapOf(
                                "st_title" to "bold", "st_meta" to "quiet", "st_bar" to "hair", "st_read" to "weight",
                                "st_author" to "off", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "none", TITLE_SPACING to "compact",
                            ),
                            family = "newsblur",
                        ),
                    ) + rowPresets
                ReaderAppearanceArea.GRID -> gridPresets
                ReaderAppearanceArea.MAGAZINE -> magazinePresets
                // The Story presets come in families. Standard, Bold, Magazine and Minimal keep the Standard
                // header; every other preset is one header layout with the text choices that suit it.
                ReaderAppearanceArea.DETAIL ->
                    listOf(
                        ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, emptyMap(), family = "newsblur"),
                    ) + headerPresets +
                        listOf(
                            ReaderAppearancePreset(
                                "bold",
                                R.string.reader_style_bold,
                                mapOf(
                                    "sd_tsize" to "l", "sd_tweight" to "bold", "sd_meta" to "author", "sd_tags" to "hash",
                                    "sd_actionsize" to "regular", "sd_actionrest" to "full",
                                ),
                                family = "newsblur",
                            ),
                            ReaderAppearancePreset(
                                "magazine",
                                R.string.reader_style_preset_magazine,
                                mapOf(
                                    "sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "caps", "sd_tags" to "caps", "sd_lede" to "on",
                                    "sd_actions" to "pill", "sd_actionsize" to "regular", "sd_actionrest" to "faded",
                                ),
                                family = "newsblur",
                            ),
                            ReaderAppearancePreset(
                                "minimal",
                                R.string.reader_style_preset_minimal,
                                mapOf(
                                    "sd_tsize" to "l", "sd_tweight" to "medium", "sd_showtags" to "off", "sd_actions" to "pill",
                                    "sd_labels" to "off",
                                ),
                                family = "newsblur",
                            ),
                        )
            }

        /**
         * The labelled rows an area's presets are drawn in. The Story titles and Story presets come in five: the
         * reader's own look, plain reading layouts, ones borrowed from print, ones led by the site's color, and
         * ones led by the story's image (the web's story_preset_groups). The Feeds presets come in four: the
         * reader's own look, plain lists, ones that change how folders and sites are built, and ones drawn with
         * each site's color (the web's feed_preset_groups).
         */
        fun presetFamilies(area: ReaderAppearanceArea): List<ReaderAppearancePresetFamily> {
            // The reader's own name is the same in every language.
            val newsblur = ReaderAppearancePresetFamily("newsblur", label = "NewsBlur")
            val plain = ReaderAppearancePresetFamily("plain", R.string.reader_style_plain)
            val color = ReaderAppearancePresetFamily("color", R.string.reader_style_site_color)
            return if (area == ReaderAppearanceArea.FEEDS) {
                listOf(newsblur, plain, ReaderAppearancePresetFamily("structure", R.string.reader_style_family_structure), color)
            } else {
                listOf(
                    newsblur,
                    plain,
                    ReaderAppearancePresetFamily("print", R.string.reader_style_family_print),
                    color,
                    ReaderAppearancePresetFamily("picture", R.string.reader_style_family_picture),
                )
            }
        }

        /**
         * One family's presets in the order its row shows them. The presets that keep the Standard header lead,
         * so the Story area's NewsBlur row reads Standard, Bold, Magazine, Minimal and then Band.
         */
        fun presets(
            area: ReaderAppearanceArea,
            family: String,
        ): List<ReaderAppearancePreset> = presets(area).filter { it.family == family }.sortedBy { if ("sd_header" in it.values) 1 else 0 }

        /** The keys a preset of this area decides: the area's own settings, plus the older ones its presets name. */
        fun presetKeys(area: ReaderAppearanceArea): List<String> {
            val keys = DEFAULTS.keys.filter { it.startsWith(area.prefix) }.sorted()
            return when (area) {
                ReaderAppearanceArea.TITLES -> keys + listOf(PREVIEW_TEXT, PREVIEW_IMAGE, TITLE_SPACING)
                // ReaderAppearance.kt preserves sg_cols and sg_height when switching Grid presets.
                ReaderAppearanceArea.GRID -> keys.filterNot { it == "sg_cols" || it == "sg_height" }
                // ReaderAppearance.kt preserves sd_sticky when switching Story presets.
                ReaderAppearanceArea.DETAIL -> keys.filterNot { it == "sd_sticky" }
                else -> keys
            }
        }

        private fun option(
            value: String,
            @StringRes title: Int,
        ) = ReaderAppearanceOption(value, title)

        /** The chip that turns one of the story's own buttons on, carrying that button's glyph (StoryButtons.kt). */
        private fun buttonSwitch(
            button: StoryButton,
            @StringRes title: Int,
        ) = ReaderAppearanceSwitch(button.prefKey, title, icon = button.icon)

        private fun toggle(
            key: String,
            @StringRes title: Int,
        ) = ReaderAppearanceSetting(key, title, emptyList(), isToggle = true)

        // The size abbreviations stay language-neutral, like clothing sizes.
        private val sizeOptions = ListTextSize.entries.map { ReaderAppearanceOption(it.name.lowercase(), label = it.name) }

        /**
         * How an open story's header is built (fragment/ReadingStoryHeader.kt, the web's
         * css/reader/story_detail/headers.css): where the site lives, what the header sits on, how the byline is
         * laid out, and whether the lead image and the reading time take part. The names are the web's.
         */
        private val headerOptions =
            listOf(
                option("standard", R.string.reader_style_preset_standard),
                option("reader", R.string.reader_style_header_reader),
                option("emblem", R.string.reader_style_header_emblem),
                option("front", R.string.reader_style_header_front),
                option("cover", R.string.reader_style_header_cover),
                option("tinted", R.string.reader_style_header_tinted),
                option("poster", R.string.reader_style_header_poster),
                option("gazette", R.string.reader_style_header_gazette),
                option("ledger", R.string.reader_style_header_ledger),
                option("margin", R.string.reader_style_header_margin),
                option("section", R.string.reader_style_header_section),
                option("card", R.string.reader_style_header_card),
                option("terminal", R.string.reader_style_header_terminal),
                option("spine", R.string.reader_style_header_spine),
                option("byline", R.string.reader_style_header_byline),
                option("dateline", R.string.reader_style_header_dateline),
                option("quiet", R.string.reader_style_header_quiet),
                option("band", R.string.reader_style_header_band),
                option("longform", R.string.reader_style_header_longform),
                option("night", R.string.reader_style_header_night),
            )

        /** The text choices each header layout's preset sets beside the layout itself (the web's header_text). */
        private val HEADER_TEXT =
            mapOf(
                "reader" to mapOf("sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "author", "sd_tags" to "hash"),
                "emblem" to mapOf("sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "author", "sd_tags" to "outline"),
                "front" to mapOf("sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "caps", "sd_tags" to "caps"),
                "cover" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_meta" to "author"),
                "tinted" to mapOf("sd_tsize" to "l", "sd_tags" to "outline"),
                "poster" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_meta" to "author"),
                "gazette" to mapOf("sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "caps", "sd_tags" to "caps"),
                "ledger" to mapOf("sd_tsize" to "s", "sd_msize" to "s", "sd_tags" to "hash", "sd_tagsat" to "inline"),
                "margin" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_msize" to "s", "sd_tags" to "caps"),
                "section" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_tags" to "link"),
                "card" to emptyMap(),
                "terminal" to mapOf("sd_tweight" to "medium", "sd_msize" to "s", "sd_tags" to "hash"),
                "spine" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_tags" to "outline"),
                "byline" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_tags" to "outline"),
                "dateline" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_tags" to "hash"),
                "quiet" to
                    mapOf(
                        "sd_tsize" to "xl", "sd_tweight" to "regular", "sd_tcolor" to "dark", "sd_msize" to "s",
                        "sd_mcolor" to "lighter", "sd_showtags" to "off",
                    ),
                "band" to mapOf("sd_tsize" to "l", "sd_meta" to "author"),
                "longform" to mapOf("sd_tsize" to "xl", "sd_tweight" to "bold", "sd_meta" to "author", "sd_tags" to "caps"),
                "night" to mapOf("sd_tsize" to "l", "sd_tweight" to "bold", "sd_meta" to "author", "sd_tags" to "outline"),
            )

        /** The family each header layout's preset is listed under (the web's header_groups). */
        private val HEADER_FAMILIES =
            mapOf(
                "band" to "newsblur",
                "reader" to "plain", "emblem" to "plain", "byline" to "plain", "ledger" to "plain", "quiet" to "plain",
                "terminal" to "plain",
                "front" to "print", "gazette" to "print", "section" to "print", "margin" to "print", "dateline" to "print",
                "tinted" to "color", "poster" to "color", "spine" to "color", "night" to "color",
                "cover" to "picture", "card" to "picture", "longform" to "picture",
            )

        /** One preset for every header layout but Standard, under the layout's own name. */
        private val headerPresets =
            headerOptions.drop(1).map { header ->
                ReaderAppearancePreset(
                    header.value,
                    header.title,
                    mapOf("sd_header" to header.value) + HEADER_TEXT.getValue(header.value),
                    family = HEADER_FAMILIES.getValue(header.value),
                )
            }

        /**
         * How a story's row is built in the story list (database/StoryRowLayoutStyle.kt, the web's
         * css/reader/story_titles_rows.css): where the site and the time sit, what the row is drawn on, and
         * what the image does. The names are the web's.
         */
        private val rowOptions =
            listOf(
                option("standard", R.string.reader_style_preset_standard),
                option("reader", R.string.reader_style_header_reader),
                option("inbox", R.string.reader_style_row_inbox),
                option("timeline", R.string.reader_style_row_timeline),
                option("quiet", R.string.reader_style_header_quiet),
                option("terminal", R.string.reader_style_header_terminal),
                option("front", R.string.reader_style_header_front),
                option("gazette", R.string.reader_style_header_gazette),
                option("section", R.string.reader_style_header_section),
                option("dateline", R.string.reader_style_header_dateline),
                option("index", R.string.reader_style_row_index),
                option("tinted", R.string.reader_style_header_tinted),
                option("chip", R.string.reader_style_row_chip),
                option("block", R.string.reader_style_row_block),
                option("cover", R.string.reader_style_header_cover),
                option("banner", R.string.reader_style_row_banner),
                option("card", R.string.reader_style_header_card),
            )

        /**
         * The older choices each row layout's preset sets beside the layout itself (the web's title_row_sets).
         * Every one names the preview's length and the image, as the first seven presets do. The web's presets
         * also set List view to Stacked, a choice this app does not have: its rows are always stacked.
         */
        private val ROW_SETS =
            mapOf(
                "reader" to
                    mapOf(
                        "st_place" to "above", "st_meta" to "caps", "st_bar" to "none", "st_dot" to "off", "st_author" to "off",
                        "st_image" to "square", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right",
                    ),
                "inbox" to
                    mapOf(
                        "st_title" to "medium", "st_place" to "above", "st_meta" to "time", "st_bar" to "none", "st_author" to "off",
                        "st_image" to "square", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right",
                    ),
                "timeline" to
                    mapOf(
                        "st_title" to "regular", "st_bar" to "none", "st_dot" to "off", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "large_right",
                    ),
                "quiet" to
                    mapOf(
                        "st_title" to "medium", "st_size" to "l", "st_place" to "between", "st_meta" to "quiet", "st_msize" to "s",
                        "st_mcolor" to "lighter", "st_bar" to "none", "st_dot" to "off", "st_author" to "off", "st_read" to "soft",
                        "st_image" to "square", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "small_right",
                    ),
                "terminal" to
                    mapOf(
                        "st_title" to "medium", "st_place" to "above", "st_meta" to "quiet", "st_msize" to "s", "st_bar" to "none",
                        "st_dot" to "off", "st_image" to "square", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "small_right",
                    ),
                "front" to
                    mapOf(
                        "st_title" to "bold", "st_size" to "xl", "st_bar" to "none", "st_dot" to "off", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "large_right",
                    ),
                "gazette" to
                    mapOf(
                        "st_title" to "bold", "st_size" to "l", "st_psize" to "m", "st_meta" to "caps", "st_msize" to "s",
                        "st_mcolor" to "black", "st_bar" to "none", "st_dot" to "off", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right",
                    ),
                "section" to
                    mapOf(
                        "st_title" to "bold", "st_bar" to "none", "st_dot" to "off", "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right",
                    ),
                "dateline" to
                    mapOf(
                        "st_bar" to "none", "st_dot" to "off", "st_image" to "square", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "small_right",
                    ),
                "index" to
                    mapOf(
                        "st_title" to "bold", "st_place" to "between", "st_bar" to "none", "st_dot" to "off", "st_author" to "off",
                        "st_image" to "square", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "small_right",
                    ),
                "tinted" to
                    mapOf(
                        "st_place" to "above", "st_bar" to "none", "st_dot" to "off", "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right",
                    ),
                "chip" to
                    mapOf(
                        "st_place" to "above", "st_meta" to "time", "st_bar" to "none", "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right",
                    ),
                "block" to
                    mapOf(
                        "st_dot" to "off", "st_image" to "square", PREVIEW_TEXT to "short", PREVIEW_IMAGE to "small_right",
                    ),
                "cover" to
                    mapOf(
                        "st_title" to "bold", "st_bar" to "none", "st_dot" to "off", "st_author" to "off", PREVIEW_TEXT to "title",
                        PREVIEW_IMAGE to "large_right",
                    ),
                "banner" to
                    mapOf(
                        "st_bar" to "none", "st_dot" to "off", "st_author" to "off", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "large_right",
                    ),
                "card" to
                    mapOf(
                        "st_bar" to "none", "st_dot" to "off", "st_author" to "off", "st_image" to "square", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "large_right",
                    ),
            )

        /** The family each row layout's preset is listed under (the web's title_row_groups). */
        private val ROW_FAMILIES =
            mapOf(
                "reader" to "plain", "inbox" to "plain", "timeline" to "plain", "quiet" to "plain", "terminal" to "plain",
                "front" to "print", "gazette" to "print", "section" to "print", "dateline" to "print", "index" to "print",
                "tinted" to "color", "chip" to "color", "block" to "color",
                "cover" to "picture", "banner" to "picture", "card" to "picture",
            )

        /** One preset for every row layout but Standard, under the layout's own name, at comfortable spacing. */
        private val rowPresets =
            rowOptions.drop(1).map { row ->
                ReaderAppearancePreset(
                    row.value,
                    row.title,
                    mapOf("st_row" to row.value, TITLE_SPACING to "comfortable") + ROW_SETS.getValue(row.value),
                    family = ROW_FAMILIES.getValue(row.value),
                )
            }

        /**
         * How the feed list itself is drawn (util/FeedListLayoutStyle.kt, the web's
         * css/reader/feed_list_layouts.css): where counts, icons and folders sit and what a site's own color
         * does. The names are the web's.
         */
        private val feedLayoutOptions =
            listOf(
                option("standard", R.string.reader_style_preset_standard),
                option("airy", R.string.reader_style_list_airy),
                option("mail", R.string.reader_style_list_mail),
                option("dots", R.string.reader_style_list_dots),
                option("ledger", R.string.reader_style_header_ledger),
                option("terminal", R.string.reader_style_header_terminal),
                option("sidebar", R.string.reader_style_list_sidebar),
                option("cards", R.string.reader_style_list_cards),
                option("tree", R.string.reader_style_list_tree),
                option("large", R.string.reader_style_large),
                option("colordots", R.string.reader_style_list_colordots),
                option("tintcounts", R.string.reader_style_list_tintcounts),
                option("spine", R.string.reader_style_header_spine),
            )

        /** The text and count choices each feed list layout's preset sets beside the layout (the web's feed_layout_text). */
        private val FEED_LAYOUT_TEXT =
            mapOf(
                "airy" to
                    mapOf(
                        "fl_ssize" to "l", "fl_scolor" to "black", "fl_sweight" to "regular", "fl_folders" to "caps", "fl_fsize" to "s",
                        "fl_fcolor" to "light", "fl_counts" to "plain", "fl_cweight" to "regular",
                    ),
                "mail" to mapOf("fl_counts" to "plain", "fl_sweight" to "semibold"),
                "dots" to emptyMap(),
                "ledger" to
                    mapOf(
                        "fl_sweight" to "medium", "fl_favicons" to "off", "fl_folders" to "caps", "fl_fsize" to "s",
                        "fl_counts" to "plain",
                    ),
                "terminal" to
                    mapOf(
                        "fl_sweight" to "regular", "fl_favicons" to "off", "fl_fcolor" to "black", "fl_fweight" to "semibold",
                        "fl_counts" to "plain", "fl_cweight" to "regular",
                    ),
                "sidebar" to
                    mapOf(
                        "fl_scolor" to "black", "fl_sweight" to "medium", "fl_fsize" to "s", "fl_fcolor" to "light",
                        "fl_fweight" to "semibold", "fl_counts" to "plain", "fl_cweight" to "medium",
                    ),
                "cards" to mapOf("fl_sweight" to "medium", "fl_fcolor" to "black", "fl_counts" to "round"),
                "tree" to mapOf("fl_sweight" to "medium", "fl_counts" to "plain"),
                "large" to
                    mapOf(
                        "fl_ssize" to "l", "fl_scolor" to "black", "fl_sweight" to "semibold", "fl_folders" to "caps", "fl_fsize" to "s",
                        "fl_fcolor" to "light", "fl_counts" to "hidden",
                    ),
                "colordots" to mapOf("fl_sweight" to "medium", "fl_counts" to "plain"),
                "tintcounts" to mapOf("fl_sweight" to "semibold", "fl_counts" to "round"),
                "spine" to mapOf("fl_counts" to "plain"),
            )

        /** The family each feed list layout's preset is listed under (the web's feed_layout_groups). */
        private val FEED_LAYOUT_FAMILIES =
            mapOf(
                "airy" to "plain", "mail" to "plain", "dots" to "plain", "ledger" to "plain", "terminal" to "plain",
                "sidebar" to "structure", "cards" to "structure", "tree" to "structure", "large" to "structure",
                "colordots" to "color", "tintcounts" to "color", "spine" to "color",
            )

        /** One preset for every feed list layout but Standard, under the layout's own name. */
        private val feedLayoutPresets =
            feedLayoutOptions.drop(1).map { layout ->
                ReaderAppearancePreset(
                    layout.value,
                    layout.title,
                    mapOf("fl_list" to layout.value) + FEED_LAYOUT_TEXT.getValue(layout.value),
                    family = FEED_LAYOUT_FAMILIES.getValue(layout.value),
                )
            }

        private val LEGACY_TITLE_WEIGHTS = mapOf("quiet" to "semibold", "larger" to "bold")

        /** A setting's old value, the other setting it also decided, and what it decided there (legacyValue). */
        private val LEGACY_COMPANIONS =
            mapOf(
                "st_title" to Triple("larger", "st_size", "xl"),
                "fl_folders" to Triple("quiet", "fl_fcolor", "gray"),
            )

        private val LEGACY_PREVIEW_COLORS = mapOf("light" to "lighter", "dark" to "dark")

        /** The story title's old single choice as the size and weight it drew. */
        private val LEGACY_STORY_TITLES =
            mapOf("medium" to ("l" to "medium"), "large" to ("l" to "semibold"), "bold" to ("l" to "bold"), "heavy" to ("xl" to "bold"))

        private val titleSizeOptions = listOf("xs", "s", "m", "l", "xl").map { ReaderAppearanceOption(it, label = it.uppercase()) }

        /** How much larger or smaller than the row's base size each title size is; the web's list is the same but for XL. */
        val TITLE_SCALES = mapOf("xs" to 0.85f, "s" to 0.9f, "m" to 0.95f, "l" to 1f, "xl" to 1.14f)

        private val colorOptions =
            listOf(
                option("lighter", R.string.reader_style_lighter),
                option("light", R.string.reader_style_light),
                option("gray", R.string.reader_style_gray),
                option("dark", R.string.reader_style_dark),
                option("black", R.string.reader_style_black),
            )

        private val weightOptions =
            listOf(
                option("regular", R.string.reader_style_regular),
                option("medium", R.string.reader_style_medium),
                option("semibold", R.string.reader_style_semibold),
                option("bold", R.string.reader_style_bold),
            )

        /** The three choices every piece of text has, in the order every group shows them: Size, Color, Weight. */
        private fun textControls(
            size: String,
            color: String,
            weight: String,
        ) = listOf(
            ReaderAppearanceSetting(size, R.string.reader_style_size, titleSizeOptions),
            ReaderAppearanceSetting(color, R.string.reader_style_color, colorOptions),
            ReaderAppearanceSetting(weight, R.string.reader_style_weight, weightOptions),
        )

        private val spacingOptions = listOf(option("compact", R.string.compact), option("comfortable", R.string.comfortable))

        private val readOptions =
            listOf(
                option("weight", R.string.reader_style_regular_weight),
                option("soft", R.string.reader_style_lightly),
                option("fade", R.string.reader_style_faded),
                option("dim", R.string.reader_style_dimmer),
                option("ghost", R.string.reader_style_faintest),
            )

        private val cardPreviewOptions =
            listOf(
                option("title", R.string.reader_style_none),
                option("small", R.string.reader_style_short),
                option("medium", R.string.reader_style_medium),
                option("large", R.string.reader_style_long),
            )

        private val gridCardOptions =
            listOf(
                option("standard", R.string.reader_style_preset_standard),
                option("top_rail", R.string.reader_style_grid_top_rail),
                option("compact", R.string.compact),
                option("framed", R.string.reader_style_grid_framed),
                option("borderless", R.string.reader_style_grid_borderless),
                option("bento", R.string.reader_style_grid_bento),
                option("gazette", R.string.reader_style_header_gazette),
                option("folio", R.string.reader_style_grid_folio),
                option("ledger", R.string.reader_style_header_ledger),
                option("terminal", R.string.reader_style_header_terminal),
                option("tinted", R.string.reader_style_header_tinted),
                option("spine", R.string.reader_style_header_spine),
                option("poster", R.string.reader_style_grid_poster),
                option("cover", R.string.reader_style_header_cover),
                option("glass", R.string.reader_style_grid_glass),
                option("gallery", R.string.reader_style_grid_gallery),
            )

        /** Sixteen independent Grid presets across the five families (sg_*). */
        private val gridPresets =
            listOf(
                ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, mapOf("sg_card" to "standard"), family = "newsblur"),
                ReaderAppearancePreset(
                    "top_rail",
                    R.string.reader_style_grid_top_rail,
                    mapOf("sg_card" to "top_rail", "sg_bar" to "rail", "sg_aspect" to "16x9", "sg_title" to "bold", "sg_tag" to "on"),
                    family = "newsblur",
                ),
                ReaderAppearancePreset(
                    "compact",
                    R.string.compact,
                    mapOf(
                        "sg_card" to "compact", "sg_bar" to "none", "sg_aspect" to "16x9", "sg_size" to "s",
                        "sg_preview" to "small", "sg_author" to "off", "sg_spacing" to "compact",
                    ),
                    family = "newsblur",
                ),
                ReaderAppearancePreset(
                    "framed",
                    R.string.reader_style_grid_framed,
                    mapOf("sg_card" to "framed", "sg_bar" to "none", "sg_pcolor" to "light"),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "borderless",
                    R.string.reader_style_grid_borderless,
                    mapOf("sg_card" to "borderless", "sg_bar" to "none", "sg_author" to "off", "sg_pcolor" to "light"),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "bento",
                    R.string.reader_style_grid_bento,
                    mapOf("sg_card" to "bento", "sg_bar" to "none", "sg_aspect" to "square", "sg_preview" to "large"),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "gazette",
                    R.string.reader_style_header_gazette,
                    mapOf("sg_card" to "gazette", "sg_bar" to "none", "sg_title" to "bold", "sg_size" to "l", "sg_tag" to "on"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "folio",
                    R.string.reader_style_grid_folio,
                    mapOf("sg_card" to "folio", "sg_bar" to "none", "sg_title" to "bold", "sg_aspect" to "4x3", "sg_author" to "off", "sg_tag" to "on"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "ledger",
                    R.string.reader_style_header_ledger,
                    mapOf("sg_card" to "ledger", "sg_bar" to "none", "sg_aspect" to "16x9", "sg_author" to "off"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "terminal",
                    R.string.reader_style_header_terminal,
                    mapOf("sg_card" to "terminal", "sg_bar" to "none", "sg_aspect" to "16x9", "sg_size" to "s", "sg_pcolor" to "light", "sg_tag" to "on"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_header_tinted,
                    mapOf("sg_card" to "tinted", "sg_bar" to "none", "sg_tag" to "on"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "spine",
                    R.string.reader_style_header_spine,
                    mapOf("sg_card" to "spine", "sg_bar" to "spine", "sg_aspect" to "16x9"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "poster",
                    R.string.reader_style_grid_poster,
                    mapOf("sg_card" to "poster", "sg_bar" to "none", "sg_title" to "bold", "sg_aspect" to "16x9", "sg_author" to "off"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_header_cover,
                    mapOf("sg_card" to "cover", "sg_bar" to "none", "sg_title" to "bold", "sg_size" to "l", "sg_preview" to "title"),
                    family = "picture",
                ),
                ReaderAppearancePreset(
                    "glass",
                    R.string.reader_style_grid_glass,
                    mapOf("sg_card" to "glass", "sg_bar" to "none", "sg_title" to "bold", "sg_preview" to "small", "sg_author" to "off"),
                    family = "picture",
                ),
                ReaderAppearancePreset(
                    "gallery",
                    R.string.reader_style_grid_gallery,
                    mapOf("sg_card" to "gallery", "sg_bar" to "none", "sg_aspect" to "4x3", "sg_preview" to "title", "sg_author" to "off"),
                    family = "picture",
                ),
            )

        private val magazineLayoutOptions =
            listOf(
                option("standard", R.string.reader_style_preset_standard),
                option("lead", R.string.reader_style_mag_lead),
                option("alternating", R.string.reader_style_mag_alternating),
                option("showcase", R.string.reader_style_mag_showcase),
                option("quiet", R.string.reader_style_mag_quiet),
                option("digest", R.string.reader_style_mag_digest),
                option("broadsheet", R.string.reader_style_mag_broadsheet),
                option("review", R.string.reader_style_mag_review),
                option("sunday", R.string.reader_style_mag_sunday),
                option("index", R.string.reader_style_mag_index),
                option("masthead", R.string.reader_style_mag_masthead),
                option("tinted", R.string.reader_style_mag_tinted),
                option("pullcard", R.string.reader_style_mag_pullcard),
                option("cover", R.string.reader_style_mag_cover),
                option("mosaic", R.string.reader_style_mag_mosaic),
                option("overlap", R.string.reader_style_mag_overlap),
            )

        /** Sixteen independent Magazine presets across the five families (sm_*). */
        private val magazinePresets =
            listOf(
                ReaderAppearancePreset("standard", R.string.reader_style_preset_standard, mapOf("sm_layout" to "standard"), family = "newsblur"),
                ReaderAppearancePreset(
                    "lead",
                    R.string.reader_style_mag_lead,
                    mapOf("sm_layout" to "lead", "sm_image" to "left"),
                    family = "newsblur",
                ),
                ReaderAppearancePreset(
                    "alternating",
                    R.string.reader_style_mag_alternating,
                    mapOf("sm_layout" to "alternating", "sm_image" to "alt", "sm_bar" to "rule"),
                    family = "newsblur",
                ),
                ReaderAppearancePreset(
                    "showcase",
                    R.string.reader_style_mag_showcase,
                    mapOf("sm_layout" to "showcase", "sm_width" to "narrow", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l"),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "quiet",
                    R.string.reader_style_mag_quiet,
                    mapOf(
                        "sm_layout" to "quiet", "sm_width" to "narrow", "sm_bar" to "none", "sm_title" to "medium",
                        "sm_pcolor" to "light", "sm_mcolor" to "lighter", "sm_dot" to "off", "sm_tag" to "off", "sm_read" to "weight",
                    ),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "digest",
                    R.string.reader_style_mag_digest,
                    mapOf("sm_layout" to "digest", "sm_bar" to "none"),
                    family = "plain",
                ),
                ReaderAppearancePreset(
                    "broadsheet",
                    R.string.reader_style_mag_broadsheet,
                    mapOf("sm_layout" to "broadsheet", "sm_width" to "wide", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "review",
                    R.string.reader_style_mag_review,
                    mapOf("sm_layout" to "review", "sm_width" to "narrow", "sm_image" to "top", "sm_bar" to "none", "sm_title" to "regular", "sm_size" to "l", "sm_dot" to "off"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "sunday",
                    R.string.reader_style_mag_sunday,
                    mapOf("sm_layout" to "sunday", "sm_width" to "wide", "sm_image" to "alt", "sm_bar" to "rule", "sm_size" to "l", "sm_tag" to "off"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "index",
                    R.string.reader_style_mag_index,
                    mapOf("sm_layout" to "index", "sm_bar" to "none"),
                    family = "print",
                ),
                ReaderAppearancePreset(
                    "masthead",
                    R.string.reader_style_mag_masthead,
                    mapOf("sm_layout" to "masthead", "sm_bar" to "rule", "sm_size" to "l"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_mag_tinted,
                    mapOf("sm_layout" to "tinted", "sm_width" to "wide", "sm_bar" to "none", "sm_tag" to "off"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "pullcard",
                    R.string.reader_style_mag_pullcard,
                    mapOf("sm_layout" to "pullcard", "sm_bar" to "spine", "sm_tag" to "off"),
                    family = "color",
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_mag_cover,
                    mapOf("sm_layout" to "cover", "sm_width" to "wide", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l", "sm_preview" to "medium"),
                    family = "picture",
                ),
                ReaderAppearancePreset(
                    "mosaic",
                    R.string.reader_style_mag_mosaic,
                    mapOf("sm_layout" to "mosaic", "sm_width" to "wide", "sm_image" to "top", "sm_bar" to "none", "sm_preview" to "medium"),
                    family = "picture",
                ),
                ReaderAppearancePreset(
                    "overlap",
                    R.string.reader_style_mag_overlap,
                    mapOf("sm_layout" to "overlap", "sm_width" to "narrow", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l"),
                    family = "picture",
                ),
            )

        private fun sizeAndColorControls(
            size: String,
            color: String,
        ) = listOf(
            ReaderAppearanceSetting(size, R.string.reader_style_size, titleSizeOptions),
            ReaderAppearanceSetting(color, R.string.reader_style_color, colorOptions),
        )

        fun groups(area: ReaderAppearanceArea): List<ReaderAppearanceGroup> =
            when (area) {
                ReaderAppearanceArea.FEEDS ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_feed_list,
                            listOf(ReaderAppearanceSetting("fl_list", R.string.reader_style_layout, feedLayoutOptions)),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_sites,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_lines",
                                    R.string.reader_style_site_names,
                                    listOf(option("one", R.string.reader_style_one_line), option("two", R.string.reader_style_two_lines)),
                                ),
                            ) + textControls("fl_ssize", "fl_scolor", "fl_sweight") + toggle("fl_favicons", R.string.reader_style_site_icons),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_folders,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_folders",
                                    R.string.reader_style_folder_names,
                                    listOf(
                                        option("regular", R.string.reader_style_as_written),
                                        option("caps", R.string.reader_style_capitals),
                                    ),
                                ),
                            ) + textControls("fl_fsize", "fl_fcolor", "fl_fweight"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_unread_counts,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_counts",
                                    R.string.reader_style_shape,
                                    listOf(
                                        option("square", R.string.reader_style_square),
                                        option("round", R.string.reader_style_round),
                                        option("plain", R.string.reader_style_number),
                                        option("hidden", R.string.reader_style_hidden),
                                    ),
                                ),
                                // A count is a badge: its size scales the whole badge and its color is how strongly it shows.
                            ) + textControls("fl_csize", "fl_ccolor", "fl_cweight"),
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
                            R.string.reader_style_group_story_row,
                            listOf(ReaderAppearanceSetting("st_row", R.string.reader_style_layout, rowOptions)),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_title,
                            // The title's size beside the rest of the row; the Text group's Size scales the whole row.
                            // Its weight keeps the name it had before every text had one.
                            textControls("st_size", "st_color", "st_title"),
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
                                        option("quiet", R.string.reader_style_plain),
                                        option("time", R.string.reader_style_time_on_right),
                                        option("caps", R.string.reader_style_capitals),
                                    ),
                                ),
                                toggle("st_site", R.string.reader_style_site),
                                toggle("st_author", R.string.reader_style_author),
                                toggle("st_time", R.string.reader_style_time),
                                toggle("st_dot", R.string.reader_style_unread_mark),
                            ) + textControls("st_msize", "st_mcolor", "st_mweight"),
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
                            ) + textControls("st_psize", "st_pcolor", "st_pweight"),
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
                                        option("weight", R.string.reader_style_regular_weight),
                                        option("soft", R.string.reader_style_lightly),
                                        option("fade", R.string.reader_style_faded),
                                        option("dim", R.string.reader_style_dimmer),
                                        option("ghost", R.string.reader_style_faintest),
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
                ReaderAppearanceArea.GRID ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_grid,
                            listOf(
                                ReaderAppearanceSetting("sg_card", R.string.reader_style_layout, gridCardOptions),
                                ReaderAppearanceSetting(
                                    "sg_cols",
                                    R.string.reader_style_columns,
                                    listOf(
                                        option("auto", R.string.auto),
                                        ReaderAppearanceOption("1", label = "1"),
                                        ReaderAppearanceOption("2", label = "2"),
                                        ReaderAppearanceOption("3", label = "3"),
                                        ReaderAppearanceOption("4", label = "4"),
                                    ),
                                ),
                                ReaderAppearanceSetting(
                                    "sg_height",
                                    R.string.reader_style_card_height,
                                    listOf(
                                        option("auto", R.string.auto),
                                        option("short", R.string.reader_style_short),
                                        option("medium", R.string.reader_style_medium),
                                        option("tall", R.string.reader_style_tall),
                                    ),
                                ),
                                ReaderAppearanceSetting("sg_spacing", R.string.reader_style_spacing, spacingOptions),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_title,
                            textControls("sg_size", "sg_color", "sg_title"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_byline,
                            listOf(
                                toggle("sg_site", R.string.reader_style_site),
                                toggle("sg_author", R.string.reader_style_author),
                                toggle("sg_time", R.string.reader_style_time),
                                toggle("sg_dot", R.string.reader_style_unread_mark),
                                toggle("sg_tag", R.string.reader_style_tag),
                            ) + sizeAndColorControls("sg_msize", "sg_mcolor"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_preview,
                            listOf(
                                ReaderAppearanceSetting("sg_preview", R.string.reader_style_length, cardPreviewOptions),
                            ) + sizeAndColorControls("sg_psize", "sg_pcolor"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_image,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sg_aspect",
                                    R.string.reader_style_aspect,
                                    listOf(
                                        option("none", R.string.reader_style_none),
                                        ReaderAppearanceOption("16x9", label = "16:9"),
                                        ReaderAppearanceOption("16x10", label = "16:10"),
                                        ReaderAppearanceOption("4x3", label = "4:3"),
                                        option("square", R.string.reader_style_square),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_card,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sg_bar",
                                    R.string.reader_style_site_color,
                                    listOf(
                                        option("inset", R.string.reader_style_inset),
                                        option("rail", R.string.reader_style_rail),
                                        option("spine", R.string.reader_style_header_spine),
                                        option("none", R.string.reader_style_none),
                                    ),
                                ),
                                ReaderAppearanceSetting("sg_read", R.string.reader_style_read_stories, readOptions),
                            ),
                        ),
                    )
                ReaderAppearanceArea.MAGAZINE ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_magazine,
                            listOf(
                                ReaderAppearanceSetting("sm_layout", R.string.reader_style_layout, magazineLayoutOptions),
                                ReaderAppearanceSetting(
                                    "sm_width",
                                    R.string.reader_style_column_width,
                                    listOf(
                                        option("narrow", R.string.reader_style_narrow),
                                        option("standard", R.string.reader_style_preset_standard),
                                        option("wide", R.string.reader_style_wide),
                                    ),
                                ),
                                ReaderAppearanceSetting("sm_spacing", R.string.reader_style_spacing, spacingOptions),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_title,
                            textControls("sm_size", "sm_color", "sm_title"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_byline,
                            listOf(
                                toggle("sm_site", R.string.reader_style_site),
                                toggle("sm_author", R.string.reader_style_author),
                                toggle("sm_time", R.string.reader_style_time),
                                toggle("sm_dot", R.string.reader_style_unread_mark),
                                toggle("sm_tag", R.string.reader_style_tag),
                            ) + sizeAndColorControls("sm_msize", "sm_mcolor"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_preview,
                            listOf(
                                ReaderAppearanceSetting("sm_preview", R.string.reader_style_length, cardPreviewOptions),
                            ) + sizeAndColorControls("sm_psize", "sm_pcolor"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_image,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sm_image",
                                    R.string.reader_style_placement,
                                    listOf(
                                        option("none", R.string.reader_style_none),
                                        option("top", R.string.reader_style_top),
                                        option("left", R.string.reader_style_left),
                                        option("right", R.string.reader_style_right),
                                        option("alt", R.string.reader_style_alternating),
                                    ),
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_card,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sm_bar",
                                    R.string.reader_style_site_color,
                                    listOf(
                                        option("inset", R.string.reader_style_inset),
                                        option("rule", R.string.reader_style_rule),
                                        option("spine", R.string.reader_style_header_spine),
                                        option("none", R.string.reader_style_none),
                                    ),
                                ),
                                ReaderAppearanceSetting("sm_read", R.string.reader_style_read_stories, readOptions),
                            ),
                        ),
                    )
                ReaderAppearanceArea.DETAIL ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_header,
                            listOf(
                                ReaderAppearanceSetting("sd_header", R.string.reader_style_layout, headerOptions),
                                toggle("sd_sticky", R.string.reader_style_sticky_feed_bar),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_story_text,
                            listOf(toggle("sd_lede", R.string.reader_style_larger_first_paragraph)),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_title,
                            textControls("sd_tsize", "sd_tcolor", "sd_tweight"),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_group_byline,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_meta",
                                    R.string.reader_style_order,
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
                            ) + textControls("sd_msize", "sd_mcolor", "sd_mweight"),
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
                                // A tag's size scales the whole tag. A liked or disliked tag keeps its green or red.
                            ) + textControls("sd_gsize", "sd_gcolor", "sd_gweight"),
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
                                // Which buttons a story has and which services it can be sent to. These are the
                                // account's own preferences, so they follow the reader to the web and iOS.
                                ReaderAppearanceSetting(
                                    STORY_BUTTONS,
                                    R.string.reader_style_buttons,
                                    emptyList(),
                                    switches =
                                        listOf(
                                            buttonSwitch(StoryButton.EMAIL, R.string.story_button_email),
                                            buttonSwitch(StoryButton.SAVE, R.string.save_this),
                                            buttonSwitch(StoryButton.TRAIN, R.string.train_this),
                                            buttonSwitch(StoryButton.SHARE, R.string.share_this),
                                            buttonSwitch(StoryButton.ASK_AI, R.string.ask_ai),
                                            buttonSwitch(StoryButton.LISTEN, R.string.listen_story_button),
                                        ),
                                ),
                                ReaderAppearanceSetting(
                                    STORY_SHARING,
                                    R.string.reader_style_sharing,
                                    emptyList(),
                                    switches =
                                        StorySharingService.entries.map {
                                            ReaderAppearanceSwitch(it.prefKey, it.title, it.label, it.icon, isIconTinted = false)
                                        },
                                ),
                            ),
                        ),
                    )
            }
    }
}
