package com.newsblur.util

import android.content.Context
import android.content.SharedPreferences
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.core.content.edit
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.network.FolderPath
import com.newsblur.preference.PrefsRepo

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

/** One choice of a setting: the stored value and the name the reader sees. */
data class ReaderAppearanceOption(
    val value: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
    val showIcon: Boolean = true,
    /** Leftmost "Hide" option on a spectrum track. */
    val isHide: Boolean = false,
    /** On/off values when used inside a Show chip row ([ReaderAppearanceSetting.isShowRow]). */
    val onValue: String = "on",
    val offValue: String = "off",
)

/** A per-style flavor (variant) shown in the 1-line Variant bar directly under Styles. */
data class ReaderStyleVariant(
    val id: String,
    val title: String,
    val values: Map<String, String> = emptyMap(),
)

/**
 * One on and off chip of a [ReaderAppearanceSetting.switches] row. It is one of the account's own preferences
 * ([prefKey], kept by ListenPreferences.kt and shared with the web and iOS), not a style choice of this device.
 */
data class ReaderAppearanceSwitch(
    val prefKey: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
    @DrawableRes val icon: Int = 0,
    val isIconTinted: Boolean = true,
)

/**
 * A setting drawn as one row of choices, a Show chip row ([isShowRow]), an evenly-weighted spectrum track
 * ([isSpectrum]), a toggle ([isToggle]), or account preference switches ([switches]).
 */
data class ReaderAppearanceSetting(
    val key: String,
    @StringRes val title: Int,
    val options: List<ReaderAppearanceOption>,
    val isToggle: Boolean = false,
    val isShowRow: Boolean = false,
    val isSpectrum: Boolean = false,
    val isVirtual: Boolean = false,
    val switches: List<ReaderAppearanceSwitch> = emptyList(),
    val isSupplemental: Boolean = false,
    val defaultOptionValue: String? = null,
) {
    /** ReaderStyleSheet.kt shows the effective choice without replacing a value another layout can use. */
    fun selectedValue(stored: String): String =
        when {
            isSupplemental || options.any { it.value == stored } -> stored
            key == "sg_cols" -> "2"
            key == "sd_meta" && stored == "stacked" -> "author"
            key == "st_place" && (stored == "between" || stored == "split") && options.any { it.value == "below" } -> "below"
            stored == "semibold" && options.any { it.value == "bold" } -> "bold"
            else -> options.firstOrNull()?.value ?: stored
        }
}

/** A titled group of settings, such as Customize or Actions. */
data class ReaderAppearanceGroup(
    @StringRes val title: Int,
    val settings: List<ReaderAppearanceSetting>,
)

/**
 * A named Style with optional per-style variants. Choosing a Style resets area defaults while preserving
 * user-scoped settings (like font size, columns, height, sticky bar, column width).
 */
data class ReaderAppearancePreset(
    val name: String,
    @StringRes val title: Int,
    val values: Map<String, String>,
    val family: String? = null,
    val variants: List<ReaderStyleVariant> = listOf(ReaderStyleVariant("default", "Default")),
)

typealias ReaderAppearanceStyle = ReaderAppearancePreset

/** One labelled row of styles on the Style screen ([ReaderAppearance.presetFamilies]). */
data class ReaderAppearancePresetFamily(
    val name: String,
    @StringRes val title: Int = 0,
    val label: String? = null,
)

/** Active feed, folder, or meta-view scope for per-feed/folder style & view overrides. */
data class ReaderAppearanceScope
    @JvmOverloads
    constructor(
        val feedId: String,
        val name: String,
        val kind: String,
        val accentColorHex: String? = null,
        val faviconUrl: String? = null,
    ) {
        /** Resolved "#RRGGBB" accent color: feed's own color when valid, green for special views, else NewsBlur blue. */
        fun resolvedAccentColorHex(): String =
            normalizeAccentColorHex(accentColorHex)
                ?: if (kind == KIND_VIEW) DEFAULT_VIEW_ACCENT_HEX else DEFAULT_FEED_ACCENT_HEX

        companion object {
            /** Normalizes a hex color (with or without leading '#') to "#RRGGBB", or null when blank/invalid. */
            @JvmStatic
            fun normalizeAccentColorHex(raw: String?): String? {
                val cleaned =
                    raw
                        ?.trim()
                        ?.removePrefix("#")
                        ?.takeIf { it.length == 6 && !it.equals("null", ignoreCase = true) }
                        ?: return null
                val parsed = cleaned.toIntOrNull(16) ?: return null
                if (parsed < 0) return null
                return "#${cleaned.uppercase()}"
            }

            @JvmStatic
            @JvmOverloads
            fun fromFeedSet(
                context: Context,
                fs: FeedSet?,
                dbHelper: BlurDatabaseHelper? = null,
                fallbackName: String? = null,
                fallbackAccentColorHex: String? = null,
                fallbackFaviconUrl: String? = null,
            ): ReaderAppearanceScope? {
                if (fs == null) return null
                val feedId = PrefsRepo.viewSettingsKey(fs) ?: return null
                return when {
                    fs.singleFeed != null -> {
                        val feed = dbHelper?.getFeed(fs.singleFeed)
                        val title =
                            feed?.title?.takeIf { it.isNotBlank() }
                                ?: fallbackName?.takeIf { it.isNotBlank() }
                                ?: fs.singleFeed
                        val accent =
                            normalizeAccentColorHex(feed?.faviconColor)
                                ?: normalizeAccentColorHex(fallbackAccentColorHex)
                                ?: DEFAULT_FEED_ACCENT_HEX
                        val favicon =
                            feed?.faviconUrl?.takeIf { it.isNotBlank() }
                                ?: fallbackFaviconUrl?.takeIf { it.isNotBlank() }
                        ReaderAppearanceScope(feedId, title, KIND_FEED, accent, favicon)
                    }
                    fs.multipleFeeds != null && fs.folderName != null -> {
                        val name = FolderPath.leaf(fs.folderName).ifEmpty { fs.folderName }
                        ReaderAppearanceScope(feedId, name, KIND_FOLDER, DEFAULT_FEED_ACCENT_HEX, null)
                    }
                    fs.singleSocialFeed != null -> {
                        val socialFeed = dbHelper?.getSocialFeed(fs.singleSocialFeed.key)
                        val title =
                            socialFeed?.feedTitle?.takeIf { it.isNotBlank() }
                                ?: fs.singleSocialFeed.value?.takeIf { it.isNotBlank() }
                                ?: fallbackName?.takeIf { it.isNotBlank() }
                                ?: context.getString(R.string.all_shared_stories_title)
                        val photo =
                            socialFeed?.photoUrl?.takeIf { it.isNotBlank() }
                                ?: fallbackFaviconUrl?.takeIf { it.isNotBlank() }
                        ReaderAppearanceScope(feedId, title, KIND_FEED, DEFAULT_FEED_ACCENT_HEX, photo)
                    }
                    fs.isAllNormal ->
                        ReaderAppearanceScope(feedId, context.getString(R.string.all_stories_title), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.isInfrequent ->
                        ReaderAppearanceScope(feedId, context.getString(R.string.infrequent_title), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.isAllSocial ->
                        ReaderAppearanceScope(
                            feedId,
                            context.getString(R.string.all_shared_stories_title),
                            KIND_VIEW,
                            DEFAULT_VIEW_ACCENT_HEX,
                        )
                    fs.isGlobalShared ->
                        ReaderAppearanceScope(
                            feedId,
                            context.getString(R.string.global_shared_stories_title),
                            KIND_VIEW,
                            DEFAULT_VIEW_ACCENT_HEX,
                        )
                    fs.isAllRead ->
                        ReaderAppearanceScope(feedId, context.getString(R.string.read_stories_title), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.isAllSaved ->
                        ReaderAppearanceScope(feedId, context.getString(R.string.saved_stories_title), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.singleSavedTag != null ->
                        ReaderAppearanceScope(feedId, fs.singleSavedTag, KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.isDailyBriefing ->
                        ReaderAppearanceScope(feedId, context.getString(R.string.daily_briefing_title), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    fs.isTrending -> {
                        val titleRes =
                            when {
                                fs.isLongReads -> R.string.long_reads_title
                                fs.isGoodReads -> R.string.good_reads_title
                                else -> R.string.widely_read_stories_title
                            }
                        ReaderAppearanceScope(feedId, context.getString(titleRes), KIND_VIEW, DEFAULT_VIEW_ACCENT_HEX)
                    }
                    else -> null
                }
            }

            const val KIND_FEED = "feed"
            const val KIND_FOLDER = "folder"
            const val KIND_VIEW = "view"
            const val DEFAULT_FEED_ACCENT_HEX = "#4C73D6"
            const val DEFAULT_VIEW_ACCENT_HEX = "#3B8A66"
        }
    }

/** Resolved per-feed/folder style and variant override stored in view_settings. */
data class ReaderStyleOverride(
    val style: ReaderAppearancePreset,
    val variant: ReaderStyleVariant,
)

/**
 * ReaderAppearance.kt holds the redesigned 79-style system across Feeds (15), Story titles Split/List (16),
 * Magazine (16), Grid (15), and Story detail (17), matching Web (appearance_popover.js) and iOS (ReaderAppearance.swift).
 *
 * Key guarantees:
 * - Sticky Styles: customizing never deselects the active Style or flips triggers to "Custom".
 * - Per-Style Variants: each Style has 2-3 tailored variants stored under `*_variant` (`default` by default).
 *   Switching variants never marks a Style as modified.
 * - Inline Reset: `isModified(area)` detects divergence from the active Style + Variant baseline, and
 *   `resetStyle(area)` restores that baseline while preserving user-scoped settings.
 * - 5-step balanced Density: `tight`, `compact`, `comfortable`, `roomy`, `airy` everywhere (including `sd_spacing`).
 * - Legacy Alias Compatibility: retired style IDs (`airy`, `rounded`, `quiet`, `front`, `banner`, `minimal`,
 *   `showcase`, `sunday`, `top_rail`, `gallery`, `band`, `ledger`, `emblem`, `night`, `longform`, etc.)
 *   normalize transparently on read and apply.
 */
class ReaderAppearance(
    private val prefs: SharedPreferences,
    private val styleOverrideSync: StyleOverrideSync? = null,
) {
    constructor(context: Context) : this(context.getSharedPreferences(PrefConstants.PREFERENCES, Context.MODE_PRIVATE), null)

    constructor(
        context: Context,
        styleOverrideSync: StyleOverrideSync?,
    ) : this(context.getSharedPreferences(PrefConstants.PREFERENCES, Context.MODE_PRIVATE), styleOverrideSync)

    // ReaderAppearance.kt caches parsed JSON blobs keyed by raw SharedPreferences text so RecyclerView binds stay allocation-free.
    private var cachedViewSettingsRaw: String? = null
    private var cachedViewSettings: Map<String, Map<String, String>> = emptyMap()
    private var cachedPinnedRaw: String? = null
    private var cachedPinnedKeys: Map<String, Set<String>> = emptyMap()

    /** The reader's choice for a setting, with active per-feed/folder Baseline-Delta Override Resolution. */
    fun value(key: String): String {
        val globalVal = globalValue(key)
        val area = overridableAreaForKey(key)
        if (area == null) {
            return if (key == "sd_bar" && globalVal == "scroll" && globalStyle(ReaderAppearanceArea.DETAIL).name == "standard") {
                "top"
            } else {
                globalVal
            }
        }
        val override = styleOverride(area)
        if (override == null) {
            return if (key == "sd_bar" && globalVal == "scroll" && globalStyle(ReaderAppearanceArea.DETAIL).name == "standard") {
                "top"
            } else {
                globalVal
            }
        }
        if (key == styleKey(area)) return override.style.name
        if (key == variantKey(area)) return override.variant.id
        val overrideBaseline = styleBaseline(area, override.style, override.variant)
        if (key == "sm_image") {
            if (globalVal == "none") return "none"
            val overrideImg = overrideBaseline["sm_image"]
            if (overrideImg == "none" && isPinnedCustomizeKey("sm_image", area)) return globalVal
            return overrideImg ?: globalVal
        }
        if (STRUCTURAL_KEYS[area]?.contains(key) == true) {
            return overrideBaseline[key] ?: globalVal
        }
        if (area == ReaderAppearanceArea.DETAIL && key in FEED_BAR_KEYS && !isPinnedCustomizeKey(key, area)) {
            val resolvedBar = overrideBaseline[key] ?: globalVal
            return if (key == "sd_bar" && resolvedBar == "scroll" && override.style.name == "standard") "top" else resolvedBar
        }
        val globalBaseline = styleBaseline(area, globalStyle(area), globalVariant(area))
        val resolved =
            if (globalVal == globalBaseline[key] && !isPinnedCustomizeKey(key, area)) {
                overrideBaseline[key] ?: globalVal
            } else {
                globalVal
            }
        return if (key == "sd_bar" && resolved == "scroll" && override.style.name == "standard") "top" else resolved
    }

    /** The global (un-overridden) setting value from SharedPreferences. */
    private fun globalValue(key: String): String =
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
                    globalValue(FEED_SIZE)
                }
            TITLE_SPACING -> prefs.getString(STORY_LIST_SPACING_PREF, null)?.let { spacingValue(it) } ?: globalValue(FEED_SPACING)
            READING_FONT -> {
                val stored = prefs.getString(PrefConstants.READING_FONT, null)
                if (stored != null && stored in READING_FONT_VALUES) stored else "DEFAULT"
            }
            READING_TEXT_SIZE -> readingSizeValue(prefs.getFloat(PrefConstants.PREFERENCE_TEXT_SIZE, 1f))
            STORY_LINE_SPACING -> {
                val stored = prefs.getString(STORY_LINE_SPACING, null)
                if (stored != null && stored in STORY_LINE_SPACING_VALUES) stored else "m"
            }
            else -> {
                val area = areaForStyleKey(key)
                if (area != null) {
                    val raw = prefs.getString(key, null)?.takeIf { it.isNotEmpty() } ?: DEFAULTS[key].orEmpty()
                    val rawVariant = prefs.getString(variantKey(area), null)
                    resolveStyleAndVariant(area, raw, rawVariant).first.name
                } else {
                    val variantArea = areaForVariantKey(key)
                    if (variantArea != null) {
                        val rawStyle = prefs.getString(styleKey(variantArea), null)?.takeIf { it.isNotEmpty() } ?: "standard"
                        val rawVariant = prefs.getString(key, null)
                        resolveStyleAndVariant(variantArea, rawStyle, rawVariant).second.id
                    } else {
                        val stored = prefs.getString(key, null)?.takeIf { it.isNotEmpty() } ?: legacyValue(key) ?: DEFAULTS[key].orEmpty()
                        val mapped =
                            when (key) {
                                "st_title" -> LEGACY_TITLE_WEIGHTS[stored] ?: stored
                                "fl_sweight" -> if (stored == "regular" && globalValue("fl_list") == "mail") "bold" else stored
                                "fl_folders" -> if (stored == "quiet") "regular" else stored
                                "sm_spacing", "sg_spacing", "sd_spacing" -> SpacingStyle.fromStored(stored).prefValue
                                else -> stored
                            }
                        if (mapped == "semibold" && key in WEIGHT_KEYS) "bold" else mapped
                    }
                }
            }
        }

    /** Effective value for virtual streamlined spectrum controls (`st_image_tier`, `sm_image_toggle`, `sd_tags_tier`). */
    fun virtualValue(key: String): String =
        when (key) {
            "st_image_tier" -> {
                val ip = value(PREVIEW_IMAGE)
                val row = value("st_row")
                val variant = value("st_variant")
                when {
                    ip.isEmpty() || ip == "none" -> "none"
                    usesFixedTitleImageFrame(row, variant) -> "show"
                    ip.startsWith("large_") -> "large"
                    value("st_image") == "square" -> "small"
                    else -> "medium"
                }
            }
            "st_image_side" -> if (value(PREVIEW_IMAGE).endsWith("_left")) "left" else "right"
            "sm_image_toggle" -> if (value("sm_image") == "none") "none" else "show"
            "sd_tags_tier" -> {
                if (!isOn("sd_showtags")) {
                    "off"
                } else {
                    val tags = value("sd_tags")
                    if (tags == "link") "caps" else tags.ifEmpty { "pill" }
                }
            }
            else -> value(key)
        }

    private fun virtualDefault(
        key: String,
        baseline: Map<String, String>,
        style: ReaderAppearancePreset,
        variant: ReaderStyleVariant,
    ): String? =
        when (key) {
            "st_image_tier" -> {
                val ip = baseline[PREVIEW_IMAGE] ?: "large_right"
                when {
                    ip == "none" -> "none"
                    usesFixedTitleImageFrame(style.name, variant.id) -> "show"
                    ip.startsWith("large_") -> "large"
                    baseline["st_image"] == "square" -> "small"
                    else -> "medium"
                }
            }
            "st_image_side" -> if ((baseline[PREVIEW_IMAGE] ?: "large_right").endsWith("_left")) "left" else "right"
            "sm_image_toggle" -> if (baseline["sm_image"] == "none") "none" else "show"
            "sd_tags_tier" -> {
                if (baseline["sd_showtags"] == "off") {
                    "off"
                } else {
                    val tags = baseline["sd_tags"] ?: "pill"
                    if (tags == "link") "caps" else tags
                }
            }
            READING_TEXT_SIZE, STORY_LINE_SPACING -> "m"
            else -> baseline[key]
        }

    private fun legacyValue(key: String): String? =
        when (key) {
            "st_pcolor" -> LEGACY_PREVIEW_COLORS[prefs.getString("st_preview", null)]
            "st_psize" -> if (prefs.getString("st_preview", null) == "small") "s" else null
            "st_size" -> if (prefs.getString("st_title", null) == "larger") "xl" else null
            "fl_fcolor" -> if (prefs.getString("fl_folders", null) == "quiet") "gray" else null
            "sd_tsize" -> LEGACY_STORY_TITLES[prefs.getString("sd_title", null)]?.first
            "sd_tweight" -> LEGACY_STORY_TITLES[prefs.getString("sd_title", null)]?.second
            "sd_tint" -> unsetStyleDefault(ReaderAppearanceArea.DETAIL, key)
            "sd_bar", "sd_bar_color", "sd_bar_size", "sd_bar_icon", "sd_bar_site", "sd_bar_title", "sd_bar_date" ->
                if (key == "sd_bar" && prefs.getString("sd_sticky", null) == "off") {
                    "off"
                } else {
                    unsetStyleDefault(ReaderAppearanceArea.DETAIL, key)
                }
            "fl_foldericons" -> unsetStyleDefault(ReaderAppearanceArea.FEEDS, key)
            "st_site" -> unsetStyleDefault(ReaderAppearanceArea.TITLES, key)
            "sg_site" -> unsetStyleDefault(ReaderAppearanceArea.GRID, key)
            "st_siteicon" -> if (prefs.getString("st_site", null) == "off") "off" else null
            "sm_siteicon" -> if (prefs.getString("sm_site", null) == "off") "off" else null
            "sg_siteicon" -> if (prefs.getString("sg_site", null) == "off") "off" else null
            // ReaderAppearance.kt: preserve legacy Settings hide-preview, hide-image, and spacing choices
            // in Magazine and Grid until the reader explicitly customizes those views.
            "sm_preview", "sg_preview" ->
                if (prefs.getString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, null) == StoryContentPreviewStyle.NONE.name) "title" else null
            "sm_image", "sg_aspect" ->
                if (prefs.getString(PrefConstants.STORIES_THUMBNAIL_STYLE, null) == ThumbnailStyle.OFF.name) "none" else null
            "sm_spacing", "sg_spacing" ->
                prefs.getString(PrefConstants.SPACING_STYLE, null)?.let { spacingValue(it) }
            else -> null
        }

    private fun unsetStyleDefault(
        area: ReaderAppearanceArea,
        key: String,
    ): String? {
        val rawStyle = prefs.getString(styleKey(area), null)?.takeIf { it.isNotEmpty() } ?: "standard"
        val rawVariant = prefs.getString(variantKey(area), null)
        val (style, variant) = resolveStyleAndVariant(area, rawStyle, rawVariant)
        return variant.values[key] ?: style.values[key]
    }

    /** The title's size beside the row's base size, from the Story titles Size choice. */
    fun titleScale(): Float = TITLE_SCALES[value("st_size")] ?: 0.95f

    fun isOn(key: String): Boolean = value(key) != "off"

    /** True when the Story header renders the site inline/above/in-card (everything except Standard & Standard: Band). */
    val storyHeaderDrawsSite: Boolean get() = value("sd_header") != "standard"

    /** True when Standard is set to its flat colored Band bar variant. */
    val storyHeaderUsesBandBar: Boolean get() = value("sd_header") == "standard" && value("sd_variant") == "band"

    fun set(
        key: String,
        newValue: String,
    ) {
        if (handleVirtualSet(key, newValue)) return
        val area = areaForStyleKey(key)
        if (area != null) {
            val (style, variant) = resolveStyleAndVariant(area, newValue, null)
            if (key == "fl_list") {
                chooseFeedLayout(style.name, variant.id)
            } else {
                prefs.edit {
                    putString(key, style.name)
                    putString(variantKey(area), variant.id)
                }
            }
            notifyChanged(key)
            return
        }
        var resolvedValue = newValue
        if (key == "st_place" && newValue == "below") {
            val style = currentStyle(ReaderAppearanceArea.TITLES)
            val variant = currentVariant(ReaderAppearanceArea.TITLES)
            val previewHidden = value(PREVIEW_TEXT) == "title" || (style.name == "wire" && variant.id == "titles-only")
            if (previewHidden && styleBaseline(ReaderAppearanceArea.TITLES, style, variant)["st_place"] == "between") {
                resolvedValue = "between"
            }
        }
        write(key, resolvedValue)
        if (key == "sd_bar") {
            write("sd_sticky", if (resolvedValue == "off") "off" else "on")
        } else if (key == "sd_sticky") {
            val base = styleBaseline(ReaderAppearanceArea.DETAIL, currentStyle(ReaderAppearanceArea.DETAIL), currentVariant(ReaderAppearanceArea.DETAIL))
            val targetBar = if (resolvedValue == "off") "off" else (base["sd_bar"] ?: "top")
            write("sd_bar", targetBar)
            recordPinnedCustomizeKey("sd_bar", ReaderAppearanceArea.DETAIL)
        }
        val overridableArea = overridableAreaForKey(key)
        if (overridableArea != null && key != styleKey(overridableArea) && key != variantKey(overridableArea)) {
            recordPinnedCustomizeKey(key, overridableArea)
        }
        notifyChanged(key)
    }

    private fun handleVirtualSet(
        key: String,
        newValue: String,
    ): Boolean {
        when (key) {
            "st_image_tier" -> {
                val style = currentStyle(ReaderAppearanceArea.TITLES)
                val variant = currentVariant(ReaderAppearanceArea.TITLES)
                val curIp = value(PREVIEW_IMAGE)
                val side = if (curIp.endsWith("_left")) "left" else "right"
                when (newValue) {
                    "none" -> {
                        write(PREVIEW_IMAGE, "none")
                        recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                    }
                    "show" -> {
                        val base = styleBaseline(ReaderAppearanceArea.TITLES, style, variant)
                        val natural = base[PREVIEW_IMAGE] ?: "large_$side"
                        write(PREVIEW_IMAGE, if (natural == "none") "large_$side" else natural)
                        recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                    }
                    "small" -> {
                        write(PREVIEW_IMAGE, "small_$side")
                        write("st_image", "square")
                        recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                        recordPinnedCustomizeKey("st_image", ReaderAppearanceArea.TITLES)
                    }
                    "medium" -> {
                        write(PREVIEW_IMAGE, "small_$side")
                        write("st_image", "tall")
                        recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                        recordPinnedCustomizeKey("st_image", ReaderAppearanceArea.TITLES)
                    }
                    "large" -> {
                        write(PREVIEW_IMAGE, "large_$side")
                        write("st_image", "tall")
                        recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                        recordPinnedCustomizeKey("st_image", ReaderAppearanceArea.TITLES)
                    }
                }
                notifyChanged(PREVIEW_IMAGE)
                return true
            }
            "st_image_side" -> {
                val curIp = value(PREVIEW_IMAGE)
                if (curIp.isNotEmpty() && curIp != "none") {
                    val size = if (curIp.startsWith("large_")) "large" else "small"
                    val side = if (newValue == "left") "left" else "right"
                    write(PREVIEW_IMAGE, "${size}_$side")
                    recordPinnedCustomizeKey(PREVIEW_IMAGE, ReaderAppearanceArea.TITLES)
                    notifyChanged(PREVIEW_IMAGE)
                }
                return true
            }
            "sm_image_toggle" -> {
                if (newValue == "none") {
                    write("sm_image", "none")
                } else {
                    val style = currentStyle(ReaderAppearanceArea.MAGAZINE)
                    val variant = currentVariant(ReaderAppearanceArea.MAGAZINE)
                    val base = styleBaseline(ReaderAppearanceArea.MAGAZINE, style, variant)
                    val natural = base["sm_image"] ?: "right"
                    write("sm_image", if (natural == "none") "right" else natural)
                }
                recordPinnedCustomizeKey("sm_image", ReaderAppearanceArea.MAGAZINE)
                notifyChanged("sm_image")
                return true
            }
            "sd_tags_tier" -> {
                if (newValue == "off") {
                    write("sd_showtags", "off")
                    recordPinnedCustomizeKey("sd_showtags", ReaderAppearanceArea.DETAIL)
                } else {
                    write("sd_showtags", "on")
                    write("sd_tags", newValue)
                    recordPinnedCustomizeKey("sd_showtags", ReaderAppearanceArea.DETAIL)
                    recordPinnedCustomizeKey("sd_tags", ReaderAppearanceArea.DETAIL)
                }
                notifyChanged("sd_tags")
                return true
            }
            else -> return false
        }
    }

    /** FeedListLayoutStyle.kt draws Dots in place of square counts and Large's caption in place of a badge. */
    private fun chooseFeedLayout(
        layout: String,
        variantId: String = "default",
    ) {
        val countsHidden = value("fl_counts") == "hidden"
        val leavingCaption = value("fl_list") == "large" && countsHidden
        val needsCount = layout == "dots" || layout == "large" || ((layout == "ledger" || layout == "tintcounts") && countsHidden)
        val styleDef = presets(ReaderAppearanceArea.FEEDS).firstOrNull { it.name == layout }
        prefs.edit {
            putString("fl_list", layout)
            putString("fl_variant", variantId)
            if (needsCount || leavingCaption) {
                putString("fl_counts", styleDef?.values?.get("fl_counts") ?: DEFAULTS.getValue("fl_counts"))
            }
            if (layout == "colordots") putString("fl_favicons", "on")
        }
    }

    private fun write(
        key: String,
        newValue: String,
    ) {
        when (key) {
            PREVIEW_TEXT -> {
                val styleName = PREVIEW_TEXT_STYLES[newValue] ?: return
                val wasHidden = prefs.getString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, null) == StoryContentPreviewStyle.NONE.name
                prefs.edit {
                    if (wasHidden) {
                        if (prefs.getString("sm_preview", null).isNullOrEmpty()) putString("sm_preview", "title")
                        if (prefs.getString("sg_preview", null).isNullOrEmpty()) putString("sg_preview", "title")
                    }
                    putString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, styleName)
                }
            }
            PREVIEW_IMAGE -> {
                val thumbName = PREVIEW_IMAGE_STYLES[newValue] ?: return
                val wasOff = prefs.getString(PrefConstants.STORIES_THUMBNAIL_STYLE, null) == ThumbnailStyle.OFF.name
                prefs.edit {
                    if (wasOff) {
                        if (prefs.getString("sm_image", null).isNullOrEmpty()) putString("sm_image", "none")
                        if (prefs.getString("sg_aspect", null).isNullOrEmpty()) putString("sg_aspect", "none")
                    }
                    putString(PrefConstants.STORIES_THUMBNAIL_STYLE, thumbName)
                }
            }
            FEED_SIZE -> {
                // The story list keeps the size it was following, so the two move apart instead of together.
                val titles = value(TITLE_SIZE)
                prefs.edit {
                    putFloat(STORY_LIST_TEXT_SIZE_PREF, sizeFor(titles))
                    putFloat(PrefConstants.PREFERENCE_LIST_TEXT_SIZE, sizeFor(newValue))
                }
            }
            FEED_SPACING -> {
                val titles = globalValue(TITLE_SPACING)
                val priorFeedSpacing = prefs.getString(PrefConstants.SPACING_STYLE, null)?.let { spacingValue(it) }
                prefs.edit {
                    putString(STORY_LIST_SPACING_PREF, spacingName(titles))
                    if (priorFeedSpacing != null) {
                        if (prefs.getString("sm_spacing", null).isNullOrEmpty()) putString("sm_spacing", priorFeedSpacing)
                        if (prefs.getString("sg_spacing", null).isNullOrEmpty()) putString("sg_spacing", priorFeedSpacing)
                    }
                    putString(PrefConstants.SPACING_STYLE, spacingName(newValue))
                }
            }
            TITLE_SIZE -> prefs.edit { putFloat(STORY_LIST_TEXT_SIZE_PREF, sizeFor(newValue)) }
            TITLE_SPACING -> prefs.edit { putString(STORY_LIST_SPACING_PREF, spacingName(newValue)) }
            READING_FONT -> prefs.edit { putString(PrefConstants.READING_FONT, newValue) }
            READING_TEXT_SIZE -> prefs.edit { putFloat(PrefConstants.PREFERENCE_TEXT_SIZE, readingSizeFor(newValue)) }
            STORY_LINE_SPACING -> prefs.edit { putString(STORY_LINE_SPACING, newValue) }
            else -> {
                val iconKey =
                    when (key) {
                        "st_site" -> "st_siteicon"
                        "sm_site" -> "sm_siteicon"
                        "sg_site" -> "sg_siteicon"
                        else -> null
                    }
                val pinnedIcon =
                    if (iconKey != null && prefs.getString(iconKey, null).isNullOrEmpty()) globalValue(iconKey) else null
                prefs.edit {
                    if (iconKey != null && pinnedIcon != null) putString(iconKey, pinnedIcon)
                    LEGACY_COMPANIONS[key]?.let { (old, companion, companionVal) ->
                        if (prefs.getString(key, null) == old && prefs.getString(companion, null).isNullOrEmpty()) {
                            putString(companion, companionVal)
                        }
                    }
                    putString(key, newValue)
                }
            }
        }
    }

    // Typed setters for list menus (MainFeedListMenuPopup.kt, ItemListMenuPopup.kt).

    fun setFeedTextSize(size: Float) = set(FEED_SIZE, sizeValue(size))

    fun setFeedSpacingStyle(style: SpacingStyle) = set(FEED_SPACING, style.prefValue)

    fun setTitleTextSize(size: Float) = set(TITLE_SIZE, sizeValue(size))

    fun setTitleSpacingStyle(style: SpacingStyle) = set(TITLE_SPACING, style.prefValue)

    fun setTitlePreviewStyle(style: StoryContentPreviewStyle) {
        val mapped = PREVIEW_TEXT_STYLES.entries.firstOrNull { it.value == style.name }?.key ?: return
        set(PREVIEW_TEXT, mapped)
    }

    fun setTitleThumbnailStyle(style: ThumbnailStyle) {
        val mapped = PREVIEW_IMAGE_STYLES.entries.firstOrNull { it.value == style.name }?.key ?: return
        set(PREVIEW_IMAGE, mapped)
    }

    // Typed answers for the story list (StoryViewAdapter.kt).

    val titleTextSize: Float get() = sizeFor(value(TITLE_SIZE))

    val titleSpacingStyle: SpacingStyle get() = SpacingStyle.fromStored(value(TITLE_SPACING))

    val titlePreviewStyle: StoryContentPreviewStyle
        get() = StoryContentPreviewStyle.valueOf(PREVIEW_TEXT_STYLES[value(PREVIEW_TEXT)] ?: StoryContentPreviewStyle.MEDIUM.name)

    val titleThumbnailStyle: ThumbnailStyle
        get() = ThumbnailStyle.valueOf(PREVIEW_IMAGE_STYLES[value(PREVIEW_IMAGE)] ?: ThumbnailStyle.RIGHT_LARGE.name)

    val feedSpacingStyle: SpacingStyle get() = SpacingStyle.fromStored(value(FEED_SPACING))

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

    private fun readingSizeValue(size: Float): String = ReadingTextSize.fromSize(size).name.lowercase()

    private fun readingSizeFor(value: String): Float =
        ReadingTextSize.entries.firstOrNull { it.name.lowercase() == value }?.size ?: 1f

    private fun spacingValue(stored: String?): String = SpacingStyle.fromStored(stored).prefValue

    private fun spacingName(value: String): String = SpacingStyle.fromStored(value).name

    // ---- Sticky Styles, Per-Style Variants, and Inline Reset ----

    private fun resolveStyleAndVariant(
        area: ReaderAppearanceArea,
        rawStyle: String?,
        rawVariant: String?,
    ): Pair<ReaderAppearancePreset, ReaderStyleVariant> {
        val all = presets(area)
        var styleName = rawStyle?.takeIf { it.isNotEmpty() } ?: "standard"
        var fallbackVariant: String? = null
        LEGACY_STYLE_ALIASES[area]?.get(styleName)?.let { (mappedStyle, mappedVariant) ->
            styleName = mappedStyle
            fallbackVariant = mappedVariant
        }
        val style = all.firstOrNull { it.name == styleName } ?: all.first()
        val chosenVariantId = rawVariant?.takeIf { it.isNotEmpty() } ?: fallbackVariant ?: "default"
        val variant = style.variants.firstOrNull { it.id == chosenVariantId } ?: style.variants.first()
        return style to variant
    }

    private fun styleBaseline(
        area: ReaderAppearanceArea,
        style: ReaderAppearancePreset,
        variant: ReaderStyleVariant,
    ): Map<String, String> {
        val all = presets(area)
        val standard = all.first()
        val out = mutableMapOf<String, String>()
        presetKeys(area).forEach { key ->
            out[key] =
                when (key) {
                    styleKey(area) -> style.name
                    variantKey(area) -> variant.id
                    else -> variant.values[key] ?: style.values[key] ?: standard.values[key] ?: DEFAULTS[key].orEmpty()
                }
        }
        return out
    }

    // ---- Per-Feed/Folder Style Overrides & Pinned Customize Keys ----

    private fun viewSettingsMap(): Map<String, Map<String, String>> {
        val raw = prefs.getString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, null)
        if (raw == cachedViewSettingsRaw) return cachedViewSettings
        cachedViewSettingsRaw = raw
        if (raw.isNullOrEmpty()) {
            cachedViewSettings = emptyMap()
            return cachedViewSettings
        }
        val parsed =
            try {
                JsonParser.parseString(raw).takeIf { it.isJsonObject }?.asJsonObject
            } catch (_: RuntimeException) {
                null
            }
        if (parsed == null) {
            cachedViewSettings = emptyMap()
            return cachedViewSettings
        }
        val out = mutableMapOf<String, Map<String, String>>()
        parsed.entrySet().forEach { (feedId, element) ->
            if (!element.isJsonObject) return@forEach
            val inner = mutableMapOf<String, String>()
            element.asJsonObject.entrySet().forEach { (k, v) ->
                if (v.isJsonPrimitive && v.asJsonPrimitive.isString) {
                    inner[k] = v.asString
                }
            }
            if (inner.isNotEmpty()) out[feedId] = inner
        }
        cachedViewSettings = out
        return cachedViewSettings
    }

    private fun readViewSettingsJsonObject(): JsonObject {
        val raw = prefs.getString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, null)
        if (raw.isNullOrEmpty()) return JsonObject()
        return try {
            JsonParser.parseString(raw).takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
        } catch (_: RuntimeException) {
            JsonObject()
        }
    }

    private fun writeStyleOverride(
        feedId: String,
        area: ReaderAppearanceArea,
        styleName: String,
        variantId: String,
    ) {
        val (shortStyleKey, shortVariantKey) = overrideShortKeys(area) ?: return
        val root = readViewSettingsJsonObject()
        val entry = root.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
        entry.addProperty(shortStyleKey, styleName)
        entry.addProperty(shortVariantKey, variantId)
        root.add(feedId, entry)
        val encoded = root.toString()
        prefs.edit { putString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, encoded) }
        cachedViewSettingsRaw = null
    }

    private fun removeStyleOverride(
        feedId: String,
        area: ReaderAppearanceArea,
    ) {
        val (shortStyleKey, shortVariantKey) = overrideShortKeys(area) ?: return
        val root = readViewSettingsJsonObject()
        val entry = root.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject ?: return
        entry.remove(shortStyleKey)
        entry.remove(shortVariantKey)
        if (entry.size() == 0) {
            root.remove(feedId)
        } else {
            root.add(feedId, entry)
        }
        val encoded = root.toString()
        prefs.edit { putString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, encoded) }
        cachedViewSettingsRaw = null
    }

    private fun pinnedCustomizeKeysMap(): Map<String, Set<String>> {
        val raw = prefs.getString(PINNED_CUSTOMIZE_KEYS_PREF, null)
        if (raw == cachedPinnedRaw) return cachedPinnedKeys
        cachedPinnedRaw = raw
        if (raw.isNullOrEmpty()) {
            cachedPinnedKeys = emptyMap()
            return cachedPinnedKeys
        }
        val parsed =
            try {
                JsonParser.parseString(raw).takeIf { it.isJsonObject }?.asJsonObject
            } catch (_: RuntimeException) {
                null
            }
        if (parsed == null) {
            cachedPinnedKeys = emptyMap()
            return cachedPinnedKeys
        }
        val out = mutableMapOf<String, Set<String>>()
        parsed.entrySet().forEach { (areaKey, element) ->
            if (!element.isJsonArray) return@forEach
            val keys =
                element.asJsonArray
                    .mapNotNull { item ->
                        item.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                    }.toSet()
            if (keys.isNotEmpty()) out[areaKey] = keys
        }
        cachedPinnedKeys = out
        return cachedPinnedKeys
    }

    private fun isPinnedCustomizeKey(
        key: String,
        area: ReaderAppearanceArea,
    ): Boolean = pinnedCustomizeKeysMap()[area.name.lowercase()]?.contains(key) == true

    private fun recordPinnedCustomizeKey(
        key: String,
        area: ReaderAppearanceArea,
    ) {
        val current = pinnedCustomizeKeysMap()
        val areaKey = area.name.lowercase()
        val existing = current[areaKey].orEmpty()
        if (key in existing) return
        val updated = current.toMutableMap()
        updated[areaKey] = existing + key
        savePinnedCustomizeKeys(updated)
    }

    private fun clearPinnedCustomizeKeys(area: ReaderAppearanceArea) {
        val current = pinnedCustomizeKeysMap()
        val areaKey = area.name.lowercase()
        if (areaKey !in current) return
        val updated = current.toMutableMap()
        updated.remove(areaKey)
        savePinnedCustomizeKeys(updated)
    }

    private fun unpinCustomizeKeys(
        keys: Set<String>,
        area: ReaderAppearanceArea,
    ) {
        val current = pinnedCustomizeKeysMap()
        val areaKey = area.name.lowercase()
        val existing = current[areaKey] ?: return
        val remaining = existing - keys
        if (remaining.size == existing.size) return
        val updated = current.toMutableMap()
        if (remaining.isEmpty()) {
            updated.remove(areaKey)
        } else {
            updated[areaKey] = remaining
        }
        savePinnedCustomizeKeys(updated)
    }

    private fun savePinnedCustomizeKeys(map: Map<String, Set<String>>) {
        val root = JsonObject()
        map.forEach { (areaKey, keys) ->
            if (keys.isEmpty()) return@forEach
            val array = JsonArray()
            keys.sorted().forEach { array.add(it) }
            root.add(areaKey, array)
        }
        val encoded = root.toString()
        prefs.edit { putString(PINNED_CUSTOMIZE_KEYS_PREF, encoded) }
        cachedPinnedRaw = null
    }

    /** The global Style for [area], ignoring any active per-feed/folder override. */
    fun globalStyle(area: ReaderAppearanceArea): ReaderAppearancePreset {
        val raw = prefs.getString(styleKey(area), null)
        val rawVariant = prefs.getString(variantKey(area), null)
        return resolveStyleAndVariant(area, raw, rawVariant).first
    }

    /** The global Variant for [area], ignoring any active per-feed/folder override. */
    fun globalVariant(area: ReaderAppearanceArea): ReaderStyleVariant {
        val raw = prefs.getString(styleKey(area), null)
        val rawVariant = prefs.getString(variantKey(area), null)
        return resolveStyleAndVariant(area, raw, rawVariant).second
    }

    /** Returns the resolved per-feed/folder style + variant override for [area] and [feedId], or null if inheriting global. */
    @JvmOverloads
    fun styleOverride(
        area: ReaderAppearanceArea,
        feedId: String? = activeScope?.feedId,
    ): ReaderStyleOverride? {
        if (area == ReaderAppearanceArea.FEEDS || feedId.isNullOrEmpty()) return null
        val (shortStyleKey, shortVariantKey) = overrideShortKeys(area) ?: return null
        val entry = viewSettingsMap()[feedId] ?: return null
        val rawStyle = entry[shortStyleKey]?.takeIf { it.isNotEmpty() } ?: return null
        val rawVariant = entry[shortVariantKey]?.takeIf { it.isNotEmpty() }
        val (style, variant) = resolveStyleAndVariant(area, rawStyle, rawVariant)
        return ReaderStyleOverride(style, variant)
    }

    /** True when [feedId] (defaulting to [activeScope]) has an explicit style override for [area]. */
    @JvmOverloads
    fun hasStyleOverride(
        area: ReaderAppearanceArea,
        feedId: String? = activeScope?.feedId,
    ): Boolean = styleOverride(area, feedId) != null

    /** Removes the per-feed/folder style override for [area] on [activeScope] so it inherits global again. */
    fun clearStyleOverrideForActiveFeed(area: ReaderAppearanceArea): Boolean {
        if (area == ReaderAppearanceArea.FEEDS) return false
        val feedId = activeScope?.feedId ?: return false
        removeStyleOverride(feedId, area)
        PrefsRepo.markViewSettingsWrite()
        styleOverrideSync?.onClearStyleOverride(feedId, area)
        notifyChanged(null)
        return true
    }

    /**
     * Promotes the active resolved Style + Variant for [area] to the global default and clears the
     * active feed/folder's override (locally + server sync) without disturbing other feeds' overrides.
     */
    fun promoteStyleToGlobalDefault(area: ReaderAppearanceArea) {
        val style = currentStyle(area)
        val variant = currentVariant(area)
        writeGlobalStyleBaseline(area, style, variant)
        val feedId = activeScope?.feedId
        if (area != ReaderAppearanceArea.FEEDS && feedId != null && hasStyleOverride(area, feedId)) {
            removeStyleOverride(feedId, area)
            PrefsRepo.markViewSettingsWrite()
            styleOverrideSync?.onClearStyleOverride(feedId, area)
        }
        notifyChanged(null)
    }

    /** Writes [name] + [variantId] directly to global prefs for [area], even when [activeScope] is set. */
    fun applyGlobalStyle(
        name: String,
        area: ReaderAppearanceArea,
        variantId: String? = null,
    ) {
        val (style, variant) = resolveStyleAndVariant(area, name, variantId)
        writeGlobalStyleBaseline(area, style, variant)
        notifyChanged(null)
    }

    private fun writeGlobalStyleBaseline(
        area: ReaderAppearanceArea,
        style: ReaderAppearancePreset,
        variant: ReaderStyleVariant,
    ) {
        clearPinnedCustomizeKeys(area)
        val baseline = styleBaseline(area, style, variant)
        baseline.forEach { (k, v) -> write(k, v) }
        if (area == ReaderAppearanceArea.DETAIL) {
            val barVal = baseline["sd_bar"] ?: "top"
            write("sd_sticky", if (barVal == "off") "off" else "on")
        }
    }

    /** The active Style for [area] (override if active for this feed/folder, else global). Always non-null. */
    fun currentStyle(area: ReaderAppearanceArea): ReaderAppearancePreset =
        styleOverride(area)?.style ?: globalStyle(area)

    /** Backward-compatible alias returning the sticky active Style. */
    fun currentPreset(area: ReaderAppearanceArea): ReaderAppearancePreset = currentStyle(area)

    /** The active per-style Variant for [area] (override if active for this feed/folder, else global). */
    fun currentVariant(area: ReaderAppearanceArea): ReaderStyleVariant =
        styleOverride(area)?.variant ?: globalVariant(area)

    /** True when any style-scoped setting in [area] diverges from the active Style + Variant baseline. */
    fun isModified(area: ReaderAppearanceArea): Boolean {
        val style = currentStyle(area)
        val variant = currentVariant(area)
        val baseline = styleBaseline(area, style, variant)
        val sKey = styleKey(area)
        val vKey = variantKey(area)
        return presetKeys(area).any { key ->
            if (key == sKey || key == vKey) return@any false
            val expected = baseline[key] ?: return@any false
            value(key) != expected
        }
    }

    /** The active Style name shown on toolbar TalkBack and menu triggers (never "Custom"). */
    fun currentStyleTitle(
        context: Context,
        area: ReaderAppearanceArea,
    ): String = context.getString(currentStyle(area).title)

    fun currentPresetTitle(
        context: Context,
        area: ReaderAppearanceArea,
    ): String = currentStyleTitle(context, area)

    /** Menu row label ("Style · <Style>"). */
    fun menuRowTitle(
        context: Context,
        area: ReaderAppearanceArea,
    ): String {
        val styleTitle = currentStyleTitle(context, area)
        return context.getString(R.string.reader_style_menu_row, styleTitle)
    }

    /**
     * Applies a Style (including legacy aliases). When [activeScope] is set on TITLES, MAGAZINE,
     * GRID, or DETAIL, automatically saves a per-feed/folder override — or clears it when returning
     * to the global Style + Variant — without mutating global prefs.
     */
    fun applyStyle(
        name: String,
        area: ReaderAppearanceArea,
        variantId: String? = null,
    ) {
        val (style, variant) = resolveStyleAndVariant(area, name, variantId)
        val feedId = activeScope?.feedId
        if (area != ReaderAppearanceArea.FEEDS && feedId != null) {
            if (area == ReaderAppearanceArea.DETAIL) {
                unpinCustomizeKeys(FEED_BAR_KEYS, ReaderAppearanceArea.DETAIL)
            }
            val gStyle = globalStyle(area)
            val gVariant = globalVariant(area)
            if (style.name == gStyle.name && variant.id == gVariant.id) {
                if (area == ReaderAppearanceArea.DETAIL) {
                    val gBase = styleBaseline(ReaderAppearanceArea.DETAIL, gStyle, gVariant)
                    FEED_BAR_KEYS.forEach { k -> gBase[k]?.let { write(k, it) } }
                    write("sd_sticky", if (gBase["sd_bar"] == "off") "off" else "on")
                }
                if (hasStyleOverride(area, feedId)) {
                    clearStyleOverrideForActiveFeed(area)
                } else {
                    notifyChanged(null)
                }
            } else {
                writeStyleOverride(feedId, area, style.name, variant.id)
                PrefsRepo.markViewSettingsWrite()
                styleOverrideSync?.onSaveStyleOverride(feedId, area, style.name, variant.id)
                notifyChanged(null)
            }
            return
        }
        writeGlobalStyleBaseline(area, style, variant)
        notifyChanged(null)
    }

    fun applyPreset(
        name: String,
        area: ReaderAppearanceArea,
    ) = applyStyle(name, area)

    /**
     * Switches the active Style's Variant without marking the Style as modified. When [activeScope]
     * is set on TITLES, MAGAZINE, GRID, or DETAIL, automatically saves a per-feed/folder override
     * — or clears it when returning to the global Style + Variant — without mutating global prefs.
     */
    fun applyVariant(
        variantId: String,
        area: ReaderAppearanceArea,
    ) {
        val style = currentStyle(area)
        val target = style.variants.firstOrNull { it.id == variantId } ?: style.variants.first()
        val feedId = activeScope?.feedId
        if (area != ReaderAppearanceArea.FEEDS && feedId != null) {
            if (area == ReaderAppearanceArea.DETAIL) {
                unpinCustomizeKeys(FEED_BAR_KEYS, ReaderAppearanceArea.DETAIL)
            }
            val gStyle = globalStyle(area)
            val gVariant = globalVariant(area)
            if (style.name == gStyle.name && target.id == gVariant.id) {
                if (area == ReaderAppearanceArea.DETAIL) {
                    val gBase = styleBaseline(ReaderAppearanceArea.DETAIL, gStyle, gVariant)
                    FEED_BAR_KEYS.forEach { k -> gBase[k]?.let { write(k, it) } }
                    write("sd_sticky", if (gBase["sd_bar"] == "off") "off" else "on")
                }
                if (hasStyleOverride(area, feedId)) {
                    clearStyleOverrideForActiveFeed(area)
                } else {
                    notifyChanged(null)
                }
            } else {
                writeStyleOverride(feedId, area, style.name, target.id)
                PrefsRepo.markViewSettingsWrite()
                styleOverrideSync?.onSaveStyleOverride(feedId, area, style.name, target.id)
                notifyChanged(null)
            }
            return
        }
        val prev = globalVariant(area)
        val prevBase = styleBaseline(area, style, prev)
        val nextBase = styleBaseline(area, style, target)
        // Update variant key + any keys whose baseline changed between prev and next variant (while keeping user tweaks!).
        write(variantKey(area), target.id)
        presetKeys(area).forEach { key ->
            if (key == styleKey(area) || key == variantKey(area)) return@forEach
            val prevExpected = prevBase[key]
            val nextExpected = nextBase[key]
            if (prevExpected != nextExpected && (globalValue(key) == prevExpected || key in target.values || key in prev.values)) {
                if (nextExpected != null) {
                    write(key, nextExpected)
                    if (area == ReaderAppearanceArea.DETAIL && key == "sd_bar") {
                        write("sd_sticky", if (nextExpected == "off") "off" else "on")
                    }
                }
            }
        }
        notifyChanged(null)
    }

    /** Resets Customize keys in [area] back to baseline, preserving any active per-feed/folder style override. */
    fun resetStyle(area: ReaderAppearanceArea) {
        clearPinnedCustomizeKeys(area)
        val gStyle = globalStyle(area)
        val gVariant = globalVariant(area)
        val gBaseline = styleBaseline(area, gStyle, gVariant)
        if (area != ReaderAppearanceArea.FEEDS && hasStyleOverride(area)) {
            val sKey = styleKey(area)
            val vKey = variantKey(area)
            gBaseline.forEach { (k, v) ->
                if (k != sKey && k != vKey) write(k, v)
            }
        } else {
            gBaseline.forEach { (k, v) -> write(k, v) }
        }
        if (area == ReaderAppearanceArea.DETAIL) {
            write("sd_sticky", if (gBaseline["sd_bar"] == "off") "off" else "on")
        }
        notifyChanged(null)
    }

    /** Feed bar settings across all 17 Story Detail styles. */
    val feedBarMode: String get() = value("sd_bar")
    val feedBarColor: String get() = value("sd_bar_color")
    val feedBarSize: String get() = value("sd_bar_size")
    val feedBarShowsIcon: Boolean get() = isOn("sd_bar_icon")
    val feedBarShowsSite: Boolean get() = isOn("sd_bar_site")
    val feedBarShowsTitle: Boolean get() = isOn("sd_bar_title")
    val feedBarShowsDate: Boolean get() = isOn("sd_bar_date")

    /** Whether the story Feed bar pins while scrolling (`sd_bar != "off"`). */
    val isFeedBarSticky: Boolean get() = feedBarMode != "off"

    /** Whether any Feed bar is rendered (`Top` / `On scroll` on any style, or `Off` non-sticky on Standard). */
    val showsFeedBar: Boolean get() = isFeedBarSticky || !storyHeaderDrawsSite

    /**
     * Streamlined Customize groups for [area]: one Show chip row + evenly-weighted spectrum tracks
     * (with active style's default dot and leftmost Hide where hideable) and zero duplicate Layout rows.
     */
    fun groups(
        area: ReaderAppearanceArea,
        singleFeed: Boolean? = null,
        widthDp: Int? = null,
        hasWidget: Boolean = false,
        hasStoryActions: Boolean = true,
    ): List<ReaderAppearanceGroup> {
        val style = currentStyle(area)
        val variant = currentVariant(area)
        val baseline = styleBaseline(area, style, variant)
        val isRiver = singleFeed != true
        val isCompactPhone = widthDp != null && !StoryGridCardLayout.showsWideColumnChoices(widthDp)

        fun spectrum(
            key: String,
            @StringRes title: Int,
            options: List<ReaderAppearanceOption>,
            isVirtual: Boolean = false,
        ): ReaderAppearanceSetting =
            ReaderAppearanceSetting(
                key = key,
                title = title,
                options = options,
                isSpectrum = true,
                isVirtual = isVirtual,
                defaultOptionValue = virtualDefault(key, baseline, style, variant),
            )

        return when (area) {
            ReaderAppearanceArea.FEEDS -> {
                val isDots = style.name == "dots"
                val isLarge = style.name == "large"
                val countsOptions =
                    listOf(
                        ReaderAppearanceOption(
                            "hidden",
                            if (isLarge) R.string.reader_style_under_title else R.string.reader_style_hide,
                            isHide = !isLarge,
                        ),
                        option("plain", R.string.reader_style_plain),
                        option("square", if (isDots) R.string.reader_style_list_dots else R.string.reader_style_square),
                        option("round", R.string.reader_style_round),
                    )
                listOf(
                    ReaderAppearanceGroup(
                        R.string.reader_style_customize,
                        listOf(
                            ReaderAppearanceSetting(
                                key = "fl_show",
                                title = R.string.reader_style_show,
                                options =
                                    listOf(
                                        ReaderAppearanceOption("fl_favicons", R.string.reader_style_site_icons),
                                        ReaderAppearanceOption("fl_foldericons", R.string.reader_style_folder_icons),
                                        ReaderAppearanceOption("fl_lines", R.string.reader_style_two_line_names, onValue = "two", offValue = "one"),
                                    ),
                                isShowRow = true,
                            ),
                            spectrum("fl_counts", R.string.reader_style_counts, countsOptions),
                            spectrum("fl_sweight", R.string.reader_style_weight, weightOptions),
                            spectrum(FEED_SPACING, R.string.reader_style_density, densityOptions),
                            spectrum(FEED_SIZE, R.string.reader_style_size, sizeOptions),
                        ),
                    ),
                )
            }

            ReaderAppearanceArea.TITLES -> {
                val showChips = buildList {
                    add(option("st_siteicon", R.string.reader_style_site_icon))
                    if (isRiver) add(option("st_site", R.string.reader_style_site_name))
                    add(option("st_author", R.string.reader_style_author))
                    add(option("st_time", R.string.reader_style_date))
                    add(option("st_dot", R.string.reader_style_unread_dot))
                }
                val imageOptions =
                    if (usesFixedTitleImageFrame(style.name, variant.id)) {
                        listOf(
                            ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                            option("show", R.string.reader_style_show),
                        )
                    } else {
                        listOf(
                            ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                            option("small", R.string.reader_style_small),
                            option("medium", R.string.reader_style_medium),
                            option("large", R.string.reader_style_large),
                        )
                    }
                val hasByline =
                    isOn("st_siteicon") || (isRiver && isOn("st_site")) || isOn("st_author") || isOn("st_time")
                val previewHidden =
                    value(PREVIEW_TEXT) == "title" || (style.name == "wire" && variant.id == "titles-only")
                val showBylinePlace =
                    StoryRowLayout.of(style.name).effectivePlace(variant.id) == null && hasByline
                val showBylineOrder =
                    isOn("st_author") && isOn("st_time") && style.name != "dateline" && value("st_meta") != "time"
                val rows = buildList {
                    add(ReaderAppearanceSetting("st_show", R.string.reader_style_show, showChips, isShowRow = true))
                    if (showBylinePlace) {
                        val supportsSplit = style.name != "wire"
                        val placeOptions =
                            buildList {
                                add(option("above", R.string.reader_style_above))
                                if (!previewHidden) add(option("between", R.string.reader_style_middle))
                                add(option("below", R.string.reader_style_below))
                                if (supportsSplit) add(option("split", R.string.reader_style_split))
                            }
                        val placeDefault =
                            baseline["st_place"]?.let { basePlace ->
                                when {
                                    previewHidden && basePlace == "between" -> "below"
                                    !supportsSplit && basePlace == "split" -> "below"
                                    else -> basePlace
                                }
                            }
                        add(
                            ReaderAppearanceSetting(
                                key = "st_place",
                                title = R.string.reader_style_group_byline,
                                options = placeOptions,
                                isSpectrum = true,
                                defaultOptionValue = placeDefault,
                            ),
                        )
                    }
                    if (showBylineOrder) {
                        add(spectrum("st_order", R.string.reader_style_order, bylineOrderOptions))
                    }
                    if (style.name != "cover") {
                        add(spectrum(PREVIEW_TEXT, R.string.reader_style_group_preview, titlePreviewOptions))
                    }
                    if (style.name != "wire") {
                        add(spectrum("st_image_tier", R.string.reader_style_group_image, imageOptions, isVirtual = true))
                        val showsImageSide =
                            !usesFixedTitleImageFrame(style.name, variant.id) &&
                                style.name != "dateline" &&
                                style.name != "block" &&
                                value(PREVIEW_IMAGE) != "none"
                        if (showsImageSide) {
                            add(
                                spectrum(
                                    "st_image_side",
                                    R.string.reader_style_image_side,
                                    listOf(
                                        option("left", R.string.reader_style_left),
                                        option("right", R.string.reader_style_right),
                                    ),
                                    isVirtual = true,
                                ),
                            )
                        }
                    }
                    add(spectrum("st_title", R.string.reader_style_group_title, weightOptions))
                    add(spectrum("st_read", R.string.reader_style_read_stories, readOptions))
                    add(spectrum(TITLE_SPACING, R.string.reader_style_density, densityOptions))
                    add(spectrum(TITLE_SIZE, R.string.reader_style_size, sizeOptions))
                }
                listOf(ReaderAppearanceGroup(R.string.reader_style_customize, rows))
            }

            ReaderAppearanceArea.MAGAZINE -> {
                val showChips = buildList {
                    add(option("sm_siteicon", R.string.reader_style_site_icon))
                    if (isRiver) add(option("sm_site", R.string.reader_style_site_name))
                    add(option("sm_author", R.string.reader_style_author))
                    add(option("sm_time", R.string.reader_style_date))
                    add(option("sm_dot", R.string.reader_style_unread_dot))
                    add(option("sm_tag", R.string.reader_style_tag))
                }
                val rows = buildList {
                    add(ReaderAppearanceSetting("sm_show", R.string.reader_style_show, showChips, isShowRow = true))
                    if (style.name != "cover") {
                        add(spectrum("sm_preview", R.string.reader_style_group_preview, cardPreviewOptions))
                    }
                    add(
                        spectrum(
                            "sm_image_toggle",
                            R.string.reader_style_group_image,
                            listOf(
                                ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                                option("show", R.string.reader_style_show),
                            ),
                            isVirtual = true,
                        ),
                    )
                    add(spectrum("sm_title", R.string.reader_style_group_title, weightOptions))
                    add(spectrum("sm_read", R.string.reader_style_read_stories, readOptions))
                    add(spectrum("sm_spacing", R.string.reader_style_density, densityOptions))
                    if (widthDp == null || widthDp > StoryMagazineLayout.maxColumnWidthDp("narrow")) {
                        add(
                            spectrum(
                                "sm_width",
                                R.string.reader_style_width,
                                listOf(
                                    option("narrow", R.string.reader_style_narrow),
                                    option("standard", R.string.reader_style_preset_standard),
                                    option("wide", R.string.reader_style_wide),
                                ),
                            ),
                        )
                    }
                }
                listOf(ReaderAppearanceGroup(R.string.reader_style_customize, rows))
            }

            ReaderAppearanceArea.GRID -> {
                val columnOptions =
                    if (isCompactPhone) {
                        listOf(
                            option("auto", R.string.auto),
                            ReaderAppearanceOption("1", label = "1"),
                            ReaderAppearanceOption("2", label = "2"),
                        )
                    } else {
                        listOf(
                            option("auto", R.string.auto),
                            ReaderAppearanceOption("1", label = "1"),
                            ReaderAppearanceOption("2", label = "2"),
                            ReaderAppearanceOption("3", label = "3"),
                            ReaderAppearanceOption("4", label = "4"),
                        )
                    }
                val showChips = buildList {
                    add(option("sg_siteicon", R.string.reader_style_site_icon))
                    if (isRiver) add(option("sg_site", R.string.reader_style_site_name))
                    add(option("sg_author", R.string.reader_style_author))
                    add(option("sg_time", R.string.reader_style_date))
                    add(option("sg_tag", R.string.reader_style_tag))
                }
                val rows = buildList {
                    add(ReaderAppearanceSetting("sg_show", R.string.reader_style_show, showChips, isShowRow = true))
                    if (style.name != "cover" && style.name != "polaroid") {
                        add(spectrum("sg_preview", R.string.reader_style_group_preview, cardPreviewOptions))
                    }
                    add(
                        spectrum(
                            "sg_aspect",
                            R.string.reader_style_group_image,
                            listOf(
                                ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                                ReaderAppearanceOption("16x9", label = "16:9"),
                                ReaderAppearanceOption("16x10", label = "16:10"),
                                ReaderAppearanceOption("4x3", label = "4:3"),
                                ReaderAppearanceOption("square", label = "1:1"),
                            ),
                        ),
                    )
                    add(spectrum("sg_title", R.string.reader_style_group_title, weightOptions))
                    add(spectrum("sg_read", R.string.reader_style_read_stories, readOptions))
                    add(spectrum("sg_spacing", R.string.reader_style_density, densityOptions))
                    add(spectrum("sg_cols", R.string.reader_style_columns, columnOptions))
                    add(
                        spectrum(
                            "sg_height",
                            R.string.reader_style_height,
                            listOf(
                                option("auto", R.string.auto),
                                option("short", R.string.reader_style_short),
                                option("medium", R.string.reader_style_medium),
                                option("tall", R.string.reader_style_tall),
                            ),
                        ),
                    )
                }
                listOf(ReaderAppearanceGroup(R.string.reader_style_customize, rows))
            }

            ReaderAppearanceArea.DETAIL -> {
                val headerShowChips =
                    listOf(
                        option("sd_date", R.string.reader_style_date),
                        option("sd_author", R.string.reader_style_author),
                    )
                val storyShowChips =
                    listOf(
                        option("sd_lede", R.string.reader_style_larger_lede),
                    )
                val headerCustomizeRows =
                    listOf(
                        ReaderAppearanceSetting("sd_show", R.string.reader_style_show, headerShowChips, isShowRow = true),
                        spectrum(
                            "sd_tags_tier",
                            R.string.reader_style_group_tags,
                            listOf(
                                ReaderAppearanceOption("off", R.string.reader_style_hide, isHide = true),
                                option("hash", R.string.reader_style_hash_tags),
                                option("outline", R.string.reader_style_outlined),
                                option("caps", R.string.reader_style_caps),
                                option("pill", R.string.reader_style_filled),
                            ),
                            isVirtual = true,
                        ),
                        spectrum("sd_tweight", R.string.reader_style_group_title, weightOptions),
                        spectrum("sd_spacing", R.string.reader_style_header_pad, densityOptions),
                        spectrum(
                            "sd_tint",
                            R.string.reader_style_tint,
                            listOf(
                                ReaderAppearanceOption("none", R.string.reader_style_no_tint, isHide = true),
                                option("light", R.string.reader_style_light_tint),
                                option("dark", R.string.reader_style_dark_tint),
                            ),
                        ),
                    )
                val storyCustomizeRows =
                    listOf(
                        spectrum(READING_TEXT_SIZE, R.string.menu_text_size, readingSizeOptions),
                        spectrum(STORY_LINE_SPACING, R.string.reader_style_line_space, lineSpacingOptions),
                        ReaderAppearanceSetting(READING_FONT, R.string.menu_font, readingFontOptions),
                        ReaderAppearanceSetting("sd_story_show", R.string.reader_style_show, storyShowChips, isShowRow = true),
                    )
                val barMode = feedBarMode
                val isStandardHeader = !storyHeaderDrawsSite
                val showBarDetails = barMode != "off" || isStandardHeader
                val stickyOptions =
                    buildList {
                        add(ReaderAppearanceOption("off", R.string.reader_style_off, isHide = true))
                        if (!isStandardHeader) {
                            add(option("scroll", R.string.reader_style_on_scroll))
                        }
                        add(option("top", R.string.reader_style_top))
                    }
                val feedBarRows =
                    buildList {
                        add(spectrum("sd_bar", R.string.reader_style_sticky, stickyOptions))
                        if (showBarDetails) {
                            add(
                                spectrum(
                                    "sd_bar_color",
                                    R.string.reader_style_color,
                                    listOf(
                                        option("soft", R.string.reader_style_preset_soft),
                                        option("medium", R.string.reader_style_medium),
                                        option("rich", R.string.reader_style_rich),
                                        option("dark", R.string.reader_style_dark),
                                    ),
                                ),
                            )
                            add(
                                spectrum(
                                    "sd_bar_size",
                                    R.string.reader_style_height,
                                    listOf(
                                        option("slim", R.string.reader_style_slim),
                                        option("regular", R.string.reader_style_regular),
                                        option("tall", R.string.reader_style_tall),
                                    ),
                                ),
                            )
                            val barShowChips =
                                buildList {
                                    add(option("sd_bar_icon", R.string.reader_style_site_icon))
                                    add(option("sd_bar_site", R.string.reader_style_site_name))
                                    if (barMode != "off") {
                                        add(option("sd_bar_title", R.string.reader_style_story_title))
                                    }
                                    add(option("sd_bar_date", R.string.reader_style_date))
                                }
                            add(ReaderAppearanceSetting("sd_bar_show", R.string.reader_style_show, barShowChips, isShowRow = true))
                        }
                    }
                val actionRows = buildList {
                    if (hasStoryActions) {
                        add(
                            spectrum(
                                "sd_actions",
                                R.string.reader_style_shape,
                                listOf(
                                    option("soft", R.string.reader_style_filled),
                                    option("round", R.string.reader_style_round),
                                    option("pill", R.string.reader_style_outlined),
                                    option("ios", R.string.reader_style_bordered),
                                ),
                            ),
                        )
                        add(
                            spectrum(
                                "sd_actionrest",
                                R.string.reader_style_at_rest,
                                listOf(
                                    option("ghost", R.string.reader_style_ghost),
                                    option("faded", R.string.reader_style_faded),
                                    option("full", R.string.reader_style_full),
                                ),
                            ),
                        )
                        add(toggle("sd_labels", R.string.reader_style_names))
                    }
                    add(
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
                    )
                    add(
                        ReaderAppearanceSetting(
                            STORY_SHARING,
                            R.string.reader_style_sharing,
                            emptyList(),
                            switches =
                                StorySharingService.entries.map {
                                    ReaderAppearanceSwitch(it.prefKey, it.title, it.label, it.icon, isIconTinted = false)
                                },
                        ),
                    )
                }
                listOf(
                    ReaderAppearanceGroup(R.string.reader_style_customize_header, headerCustomizeRows),
                    ReaderAppearanceGroup(R.string.reader_style_customize_story, storyCustomizeRows),
                    ReaderAppearanceGroup(R.string.reader_style_group_feed_bar, feedBarRows),
                    ReaderAppearanceGroup(R.string.reader_style_group_actions, actionRows),
                )
            }
        }
    }

    fun magazineImagePosition(
        layout: StoryMagazineLayout,
        wide: Boolean,
    ): String {
        val saved = value("sm_image")
        return if (!wide && layout.stacksCompactImage && saved != "none") "top" else saved
    }

    /** Classes for the story page's body, one per choice, named as the web names them (NB-sd-tsize-m, NB-sd-variant-band, NB-sd-spacing-airy). */
    fun storyBodyClasses(): String {
        val classes =
            DEFAULTS.keys
                .filter { it.startsWith(ReaderAppearanceArea.DETAIL.prefix) && it != "sd_sticky" }
                .sorted()
                .map { "NB-" + it.replace('_', '-') + "-" + value(it) }
                .toMutableList()
        classes.add(if (isFeedBarSticky) "NB-sd-sticky-on" else "NB-sd-sticky-off")
        classes.add("NB-sd-line-spacing-" + value(STORY_LINE_SPACING))
        return classes.joinToString(" ")
    }

    fun interface Listener {
        /** [key] is the changed setting, or null when a style/variant/reset/scope changed several at once. */
        fun onReaderAppearanceChanged(key: String?)
    }

    /** Callback for persisting per-feed/folder style override changes to /profile/{set,clear}_view_setting. */
    interface StyleOverrideSync {
        fun onSaveStyleOverride(
            feedId: String,
            area: ReaderAppearanceArea,
            styleName: String,
            variantId: String,
        )

        fun onClearStyleOverride(
            feedId: String,
            area: ReaderAppearanceArea,
        )
    }

    companion object {
        const val PREVIEW_TEXT = "preview_text"
        const val PREVIEW_IMAGE = "preview_image"
        const val FEED_SIZE = "feed_size"
        const val FEED_SPACING = "feed_spacing"
        const val TITLE_SIZE = "title_size"
        const val TITLE_SPACING = "title_spacing"
        const val READING_FONT = PrefConstants.READING_FONT
        const val READING_TEXT_SIZE = PrefConstants.PREFERENCE_TEXT_SIZE
        const val STORY_LINE_SPACING = "story_line_spacing"
        const val PINNED_CUSTOMIZE_KEYS_PREF = "nb_pinned_customize_keys"

        /** Active feed/folder/view scope for per-feed/folder style override resolution. */
        @JvmStatic
        @Volatile
        var activeScope: ReaderAppearanceScope? = null
            private set

        @JvmStatic
        fun setActiveScope(scope: ReaderAppearanceScope?) {
            if (activeScope == scope) return
            activeScope = scope
            notifyChanged(null)
        }

        /** Clears active scope without dispatching UI listeners (safe on background account logout). */
        @JvmStatic
        fun clearActiveScopeSilent() {
            activeScope = null
        }

        /** Notifies open story lists, readers, and Style sheets after server view_settings sync lands. */
        @JvmStatic
        fun notifyViewSettingsSynced() {
            notifyChanged(null)
        }

        val FEED_BAR_KEYS: Set<String> =
            setOf("sd_bar", "sd_bar_color", "sd_bar_size", "sd_bar_icon", "sd_bar_site", "sd_bar_title", "sd_bar_date")

        // User-scoped settings never controlled by a Style preset or per-feed style override.
        private val PRESET_EXCLUDED_KEYS =
            setOf(
                FEED_SIZE,
                TITLE_SIZE,
                "sm_width",
                "sg_cols",
                "sg_height",
                "sd_sticky",
                READING_FONT,
                READING_TEXT_SIZE,
                STORY_LINE_SPACING,
            )

        // Style-internal keys absent from the Customize UI; always read from the active override baseline.
        private val STRUCTURAL_KEYS: Map<ReaderAppearanceArea, Set<String>> =
            mapOf(
                ReaderAppearanceArea.TITLES to
                    setOf(
                        "st_bar", "st_meta", "st_size", "st_color",
                        "st_mcolor", "st_msize", "st_mweight", "st_psize", "st_pcolor", "st_pweight",
                    ),
                ReaderAppearanceArea.MAGAZINE to
                    setOf("sm_bar", "sm_size", "sm_color", "sm_mcolor", "sm_msize", "sm_pcolor", "sm_psize"),
                ReaderAppearanceArea.GRID to
                    setOf("sg_bar", "sg_size", "sg_color", "sg_mcolor", "sg_msize", "sg_pcolor", "sg_psize"),
                ReaderAppearanceArea.DETAIL to
                    setOf(
                        "sd_meta", "sd_tsize", "sd_tcolor", "sd_msize", "sd_mcolor",
                        "sd_mweight", "sd_gsize", "sd_gcolor", "sd_gweight", "sd_tagsat",
                    ),
            )

        private fun overrideShortKeys(area: ReaderAppearanceArea): Pair<String, String>? =
            when (area) {
                ReaderAppearanceArea.TITLES -> "st" to "stv"
                ReaderAppearanceArea.MAGAZINE -> "sm" to "smv"
                ReaderAppearanceArea.GRID -> "sg" to "sgv"
                ReaderAppearanceArea.DETAIL -> "sd" to "sdv"
                ReaderAppearanceArea.FEEDS -> null
            }

        private fun overridableAreaForKey(key: String): ReaderAppearanceArea? {
            if (key in PRESET_EXCLUDED_KEYS) return null
            return when {
                key == PREVIEW_TEXT || key == PREVIEW_IMAGE || key == TITLE_SPACING || key.startsWith("st_") ->
                    ReaderAppearanceArea.TITLES
                key.startsWith("sm_") -> ReaderAppearanceArea.MAGAZINE
                key.startsWith("sg_") -> ReaderAppearanceArea.GRID
                key.startsWith("sd_") -> ReaderAppearanceArea.DETAIL
                else -> null
            }
        }

        private val WEIGHT_KEYS =
            setOf(
                "fl_sweight", "fl_fweight", "fl_cweight",
                "st_title", "st_mweight", "st_pweight",
                "sd_tweight", "sd_mweight", "sd_gweight",
                "sg_title", "sm_title",
            )

        private val READING_FONT_VALUES =
            setOf(
                "DEFAULT", "GOTHAM_NARROW", "CHRONICLE", "NOTO_SANS",
                "NOTO_SERIF", "OPEN_SANS_CONDENSED", "ROBOTO", "ANONYMOUS_PRO",
            )

        // Rows of the account's on and off choices on the Style screen.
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

        private fun styleKey(area: ReaderAppearanceArea): String =
            when (area) {
                ReaderAppearanceArea.FEEDS -> "fl_list"
                ReaderAppearanceArea.TITLES -> "st_row"
                ReaderAppearanceArea.MAGAZINE -> "sm_layout"
                ReaderAppearanceArea.GRID -> "sg_card"
                ReaderAppearanceArea.DETAIL -> "sd_header"
            }

        private fun variantKey(area: ReaderAppearanceArea): String =
            when (area) {
                ReaderAppearanceArea.FEEDS -> "fl_variant"
                ReaderAppearanceArea.TITLES -> "st_variant"
                ReaderAppearanceArea.MAGAZINE -> "sm_variant"
                ReaderAppearanceArea.GRID -> "sg_variant"
                ReaderAppearanceArea.DETAIL -> "sd_variant"
            }

        private fun areaForStyleKey(key: String): ReaderAppearanceArea? =
            when (key) {
                "fl_list" -> ReaderAppearanceArea.FEEDS
                "st_row" -> ReaderAppearanceArea.TITLES
                "sm_layout" -> ReaderAppearanceArea.MAGAZINE
                "sg_card" -> ReaderAppearanceArea.GRID
                "sd_header" -> ReaderAppearanceArea.DETAIL
                else -> null
            }

        private fun areaForVariantKey(key: String): ReaderAppearanceArea? =
            when (key) {
                "fl_variant" -> ReaderAppearanceArea.FEEDS
                "st_variant" -> ReaderAppearanceArea.TITLES
                "sm_variant" -> ReaderAppearanceArea.MAGAZINE
                "sg_variant" -> ReaderAppearanceArea.GRID
                "sd_variant" -> ReaderAppearanceArea.DETAIL
                else -> null
            }

        private fun usesFixedTitleImageFrame(
            row: String,
            variant: String,
        ): Boolean =
            row == "timeline" || row == "cover" || row == "duplex" ||
                (row == "gazette" && variant == "front-page") ||
                (row == "card" && variant == "banner")

        private val LEGACY_STYLE_ALIASES: Map<ReaderAppearanceArea, Map<String, Pair<String, String>>> =
            mapOf(
                ReaderAppearanceArea.FEEDS to
                    mapOf(
                        "airy" to ("standard" to "default"),
                        "rounded" to ("standard" to "round"),
                        "quiet" to ("standard" to "plain"),
                    ),
                ReaderAppearanceArea.TITLES to
                    mapOf(
                        "front" to ("gazette" to "front-page"),
                        "banner" to ("card" to "banner"),
                        "minimal" to ("wire" to "default"),
                        "reader" to ("standard" to "default"),
                        "quiet" to ("standard" to "default"),
                        "headline" to ("standard" to "default"),
                        "magazine" to ("standard" to "default"),
                        "large" to ("standard" to "default"),
                        "soft" to ("standard" to "default"),
                        "compact" to ("standard" to "default"),
                    ),
                ReaderAppearanceArea.MAGAZINE to
                    mapOf(
                        "showcase" to ("standard" to "top-hero"),
                        "sunday" to ("broadsheet" to "sunday"),
                    ),
                ReaderAppearanceArea.GRID to
                    mapOf(
                        "top_rail" to ("standard" to "top-rail"),
                        "compact" to ("standard" to "default"),
                        "spine" to ("standard" to "default"),
                        "gallery" to ("framed" to "gallery-mat"),
                    ),
                ReaderAppearanceArea.DETAIL to
                    mapOf(
                        "band" to ("standard" to "band"),
                        "ledger" to ("reader" to "ledger"),
                        "emblem" to ("byline" to "emblem"),
                        "night" to ("poster" to "night"),
                        "front" to ("splithero" to "default"),
                        "longform" to ("quiet" to "default"),
                        "bold" to ("standard" to "default"),
                        "magazine" to ("standard" to "default"),
                        "minimal" to ("standard" to "default"),
                    ),
            )

        private val DEFAULTS =
            mapOf(
                "fl_list" to "standard", "fl_variant" to "default",
                "fl_counts" to "square", "fl_lines" to "one", "fl_favicons" to "on", "fl_foldericons" to "on", "fl_folders" to "regular",
                "fl_ssize" to "m", "fl_scolor" to "dark", "fl_sweight" to "regular",
                "fl_fsize" to "m", "fl_fcolor" to "black", "fl_fweight" to "regular",
                "fl_csize" to "m", "fl_ccolor" to "black", "fl_cweight" to "bold",
                // Story titles (Split/List)
                "st_row" to "standard", "st_variant" to "default",
                "st_title" to "bold", "st_size" to "m", "st_color" to "black",
                "st_place" to "below", "st_order" to "author-date", "st_meta" to "site", "st_siteicon" to "on", "st_site" to "on",
                "st_author" to "on", "st_time" to "on", "st_dot" to "on",
                "st_msize" to "m", "st_mcolor" to "light", "st_mweight" to "regular",
                "st_psize" to "s", "st_pcolor" to "gray", "st_pweight" to "regular",
                "st_image" to "tall", "st_bar" to "inset", "st_read" to "dim",
                // Story detail
                "sd_header" to "standard", "sd_variant" to "default", "sd_spacing" to "comfortable", "sd_tint" to "none",
                "sd_bar" to "top", "sd_bar_color" to "rich", "sd_bar_size" to "slim",
                "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "off", "sd_bar_date" to "off",
                "sd_sticky" to "on", "sd_meta" to "inline", "sd_date" to "on", "sd_author" to "on",
                "sd_showtags" to "on", "sd_tags" to "pill", "sd_tagsat" to "line",
                "sd_actions" to "soft", "sd_actionsize" to "small", "sd_actionrest" to "faded",
                "sd_labels" to "on", "sd_lede" to "off",
                "sd_tsize" to "m", "sd_tcolor" to "black", "sd_tweight" to "regular",
                "sd_msize" to "m", "sd_mcolor" to "light", "sd_mweight" to "regular",
                "sd_gsize" to "m", "sd_gcolor" to "gray", "sd_gweight" to "regular",
                // Grid (sg_*)
                "sg_card" to "standard", "sg_variant" to "default",
                "sg_cols" to "auto", "sg_height" to "auto",
                "sg_aspect" to "16x10", "sg_preview" to "medium", "sg_bar" to "inset",
                "sg_size" to "m", "sg_color" to "black", "sg_title" to "bold",
                "sg_siteicon" to "on", "sg_site" to "on", "sg_author" to "on", "sg_time" to "on", "sg_dot" to "on", "sg_tag" to "off",
                "sg_msize" to "m", "sg_mcolor" to "light",
                "sg_psize" to "s", "sg_pcolor" to "gray",
                "sg_read" to "dim", "sg_spacing" to "comfortable",
                // Magazine (sm_*)
                "sm_layout" to "standard", "sm_variant" to "default",
                "sm_width" to "standard", "sm_image" to "right",
                "sm_preview" to "large", "sm_bar" to "inset",
                "sm_size" to "m", "sm_color" to "black", "sm_title" to "bold",
                "sm_siteicon" to "on", "sm_site" to "on", "sm_author" to "on", "sm_time" to "on", "sm_dot" to "on", "sm_tag" to "on",
                "sm_msize" to "m", "sm_mcolor" to "light",
                "sm_psize" to "m", "sm_pcolor" to "dark",
                "sm_read" to "dim", "sm_spacing" to "comfortable",
            )

        private val listeners = java.util.concurrent.CopyOnWriteArraySet<Listener>()

        fun addListener(listener: Listener) {
            listeners.add(listener)
        }

        fun removeListener(listener: Listener) {
            listeners.remove(listener)
        }

        fun notifyStoryChoiceChanged(prefKey: String) = notifyChanged(prefKey)

        private fun notifyChanged(key: String?) {
            listeners.forEach { it.onReaderAppearanceChanged(key) }
        }

        private fun v(
            id: String,
            title: String,
            values: Map<String, String> = emptyMap(),
        ) = ReaderStyleVariant(id, title, values)

        private val feedStyles: List<ReaderAppearancePreset> =
            listOf(
                ReaderAppearancePreset(
                    "standard",
                    R.string.reader_style_preset_standard,
                    mapOf("fl_list" to "standard", FEED_SPACING to "comfortable"),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("round", "Round", mapOf("fl_counts" to "round")),
                            v("plain", "Plain", mapOf("fl_counts" to "plain", "fl_fcolor" to "gray")),
                        ),
                ),
                ReaderAppearancePreset(
                    "mail",
                    R.string.reader_style_list_mail,
                    mapOf("fl_list" to "mail", "fl_counts" to "plain", "fl_sweight" to "bold", FEED_SPACING to "comfortable"),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("unread-only", "Unread bold")),
                ),
                ReaderAppearancePreset(
                    "dots",
                    R.string.reader_style_list_dots,
                    mapOf("fl_list" to "dots", "fl_counts" to "square", FEED_SPACING to "comfortable"),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("ring", "Hollow ring")),
                ),
                ReaderAppearancePreset(
                    "ledger",
                    R.string.reader_style_header_ledger,
                    mapOf(
                        "fl_list" to "ledger", "fl_sweight" to "medium", "fl_favicons" to "off",
                        "fl_folders" to "caps", "fl_fsize" to "s", "fl_counts" to "plain", FEED_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("with-icons", "With icons", mapOf("fl_favicons" to "on"))),
                ),
                ReaderAppearancePreset(
                    "terminal",
                    R.string.reader_style_header_terminal,
                    mapOf(
                        "fl_list" to "terminal", "fl_sweight" to "regular", "fl_favicons" to "off", "fl_foldericons" to "off",
                        "fl_fcolor" to "black", "fl_fweight" to "bold", "fl_counts" to "plain",
                        "fl_cweight" to "regular", FEED_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("plain", "No brackets")),
                ),
                ReaderAppearancePreset(
                    "index",
                    R.string.reader_style_list_index,
                    mapOf(
                        "fl_list" to "index", "fl_sweight" to "regular", "fl_favicons" to "off",
                        "fl_counts" to "plain", "fl_cweight" to "regular", FEED_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("with-icons", "With icons", mapOf("fl_favicons" to "on"))),
                ),
                ReaderAppearancePreset(
                    "sidebar",
                    R.string.reader_style_list_sidebar,
                    mapOf(
                        "fl_list" to "sidebar", "fl_scolor" to "black", "fl_sweight" to "medium",
                        "fl_fsize" to "s", "fl_fcolor" to "light", "fl_fweight" to "bold",
                        "fl_counts" to "plain", "fl_cweight" to "medium", FEED_SPACING to "comfortable",
                    ),
                    family = "structure",
                    variants = listOf(v("default", "Solid accent"), v("tinted-pill", "Soft tinted")),
                ),
                ReaderAppearancePreset(
                    "cards",
                    R.string.reader_style_list_cards,
                    mapOf("fl_list" to "cards", "fl_sweight" to "medium", "fl_fcolor" to "black", "fl_counts" to "round", FEED_SPACING to "comfortable"),
                    family = "structure",
                    variants = listOf(v("default", "Default"), v("outlined", "Outlined")),
                ),
                ReaderAppearancePreset(
                    "tree",
                    R.string.reader_style_list_tree,
                    mapOf("fl_list" to "tree", "fl_sweight" to "medium", "fl_counts" to "plain", FEED_SPACING to "comfortable"),
                    family = "structure",
                    variants = listOf(v("default", "Default"), v("dotted", "Dotted lines")),
                ),
                ReaderAppearancePreset(
                    "large",
                    R.string.reader_style_large,
                    mapOf(
                        "fl_list" to "large", "fl_ssize" to "l", "fl_scolor" to "black", "fl_sweight" to "bold",
                        "fl_folders" to "caps", "fl_fsize" to "s", "fl_fcolor" to "light",
                        "fl_counts" to "hidden", FEED_SPACING to "comfortable",
                    ),
                    family = "structure",
                    variants = listOf(v("default", "Default"), v("solid-icons", "Solid tiles")),
                ),
                ReaderAppearancePreset(
                    "shelf",
                    R.string.reader_style_list_shelf,
                    mapOf("fl_list" to "shelf", "fl_sweight" to "medium", "fl_counts" to "round", FEED_SPACING to "comfortable"),
                    family = "structure",
                    variants = listOf(v("default", "Default"), v("compact-3", "Compact")),
                ),
                ReaderAppearancePreset(
                    "colordots",
                    R.string.reader_style_list_colordots,
                    mapOf("fl_list" to "colordots", "fl_sweight" to "medium", "fl_counts" to "plain", FEED_SPACING to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("rings", "Hollow rings")),
                ),
                ReaderAppearancePreset(
                    "tintcounts",
                    R.string.reader_style_list_tintcounts,
                    mapOf("fl_list" to "tintcounts", "fl_sweight" to "medium", "fl_counts" to "round", FEED_SPACING to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("tinted-text", "Tinted text", mapOf("fl_counts" to "plain"))),
                ),
                ReaderAppearancePreset(
                    "spine",
                    R.string.reader_style_header_spine,
                    mapOf("fl_list" to "spine", "fl_counts" to "plain", FEED_SPACING to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("inset", "Inset pill")),
                ),
                ReaderAppearancePreset(
                    "meter",
                    R.string.reader_style_list_meter,
                    mapOf("fl_list" to "meter", "fl_sweight" to "medium", "fl_counts" to "plain", FEED_SPACING to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("underline", "Underline")),
                ),
            )

        private val titleStyles: List<ReaderAppearancePreset> =
            listOf(
                ReaderAppearancePreset(
                    "standard",
                    R.string.reader_style_preset_standard,
                    mapOf("st_row" to "standard", "st_bar" to "inset", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable"),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Inset bar", mapOf("st_bar" to "inset")),
                            v("full-bar", "Full bar", mapOf("st_bar" to "bar")),
                            v("two-tone", "Two-tone", mapOf("st_bar" to "two-tone")),
                        ),
                ),
                ReaderAppearancePreset(
                    "wire",
                    R.string.reader_style_row_wire,
                    mapOf(
                        "st_row" to "wire", "st_title" to "bold", "st_bar" to "none", "st_site" to "off", "st_author" to "off",
                        "st_read" to "dim", PREVIEW_TEXT to "short", PREVIEW_IMAGE to "none", TITLE_SPACING to "compact",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("titles-only", "Titles only", mapOf(PREVIEW_TEXT to "title")),
                        ),
                ),
                ReaderAppearancePreset(
                    "inbox",
                    R.string.reader_style_row_inbox,
                    mapOf(
                        "st_row" to "inbox", "st_title" to "medium", "st_place" to "above", "st_meta" to "time",
                        "st_bar" to "none", "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("no-thumb", "No thumbnail", mapOf(PREVIEW_IMAGE to "none")),
                        ),
                ),
                ReaderAppearancePreset(
                    "timeline",
                    R.string.reader_style_row_timeline,
                    mapOf(
                        "st_row" to "timeline", "st_title" to "regular", "st_bar" to "none", "st_site" to "off", "st_dot" to "off",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("compact-media", "Compact media")),
                ),
                ReaderAppearancePreset(
                    "terminal",
                    R.string.reader_style_header_terminal,
                    mapOf(
                        "st_row" to "terminal", "st_title" to "medium", "st_place" to "above", "st_meta" to "quiet",
                        "st_msize" to "s", "st_bar" to "none", "st_dot" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "title", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("clean-mono", "Clean mono", mapOf(PREVIEW_IMAGE to "none")),
                        ),
                ),
                ReaderAppearancePreset(
                    "gazette",
                    R.string.reader_style_header_gazette,
                    mapOf(
                        "st_row" to "gazette", "st_title" to "bold", "st_size" to "l", "st_psize" to "m",
                        "st_meta" to "caps", "st_msize" to "s", "st_mcolor" to "black", "st_bar" to "none",
                        "st_dot" to "off", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "print",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("front-page", "Front Page", mapOf("st_size" to "xl", "st_place" to "below")),
                        ),
                ),
                ReaderAppearancePreset(
                    "section",
                    R.string.reader_style_header_section,
                    mapOf(
                        "st_row" to "section", "st_title" to "bold", "st_bar" to "none", "st_dot" to "off",
                        "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Square kicker"), v("pill-kicker", "Pill kicker")),
                ),
                ReaderAppearancePreset(
                    "dateline",
                    R.string.reader_style_header_dateline,
                    mapOf(
                        "st_row" to "dateline", "st_bar" to "none", "st_dot" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("minimal-rail", "Dashed rail")),
                ),
                ReaderAppearancePreset(
                    "index",
                    R.string.reader_style_row_index,
                    mapOf(
                        "st_row" to "index", "st_title" to "bold", "st_place" to "between", "st_bar" to "none",
                        "st_dot" to "off", "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "title", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("mono-bold", "Mono bold")),
                ),
                ReaderAppearancePreset(
                    "pullquote",
                    R.string.reader_style_row_pullquote,
                    mapOf(
                        "st_row" to "pullquote", "st_title" to "bold", "st_bar" to "none", "st_dot" to "off",
                        "st_place" to "below", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "none", TITLE_SPACING to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("clean-quote", "Clean quote")),
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_header_tinted,
                    mapOf(
                        "st_row" to "tinted", "st_place" to "above", "st_bar" to "none", "st_dot" to "off",
                        "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("framed-tint", "Framed tint")),
                ),
                ReaderAppearancePreset(
                    "chip",
                    R.string.reader_style_row_chip,
                    mapOf(
                        "st_row" to "chip", "st_place" to "above", "st_meta" to "time", "st_bar" to "none",
                        "st_author" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("outline-chip", "Outline chip")),
                ),
                ReaderAppearancePreset(
                    "block",
                    R.string.reader_style_row_block,
                    mapOf(
                        "st_row" to "block", "st_site" to "off", "st_dot" to "off", "st_image" to "square",
                        PREVIEW_TEXT to "short", PREVIEW_IMAGE to "small_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("slim-stripe", "Slim stripe")),
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_header_cover,
                    mapOf(
                        "st_row" to "cover", "st_title" to "bold", "st_bar" to "none", "st_dot" to "off",
                        "st_author" to "off", PREVIEW_TEXT to "title", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("duotone", "Duotone")),
                ),
                ReaderAppearancePreset(
                    "card",
                    R.string.reader_style_header_card,
                    mapOf(
                        "st_row" to "card", "st_bar" to "none", "st_dot" to "off", "st_author" to "off",
                        "st_image" to "square", PREVIEW_TEXT to "medium", PREVIEW_IMAGE to "large_right", TITLE_SPACING to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("banner", "Top Banner", mapOf("st_place" to "above"))),
                ),
                ReaderAppearancePreset(
                    "duplex",
                    R.string.reader_style_row_duplex,
                    mapOf(
                        "st_row" to "duplex", "st_title" to "bold", "st_place" to "above", "st_bar" to "none",
                        "st_dot" to "off", "st_author" to "off", PREVIEW_TEXT to "medium",
                        PREVIEW_IMAGE to "large_left", TITLE_SPACING to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("img-right", "Photo right", mapOf(PREVIEW_IMAGE to "large_right"))),
                ),
            )

        private val magazineStyles: List<ReaderAppearancePreset> =
            listOf(
                ReaderAppearancePreset(
                    "standard",
                    R.string.reader_style_preset_standard,
                    mapOf("sm_layout" to "standard", "sm_spacing" to "comfortable"),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("photo-left", "Photo left", mapOf("sm_image" to "left")),
                            v("top-hero", "Top hero", mapOf("sm_image" to "top", "sm_bar" to "none", "sm_size" to "l")),
                        ),
                ),
                ReaderAppearancePreset(
                    "lead",
                    R.string.reader_style_mag_lead,
                    mapOf("sm_layout" to "lead", "sm_image" to "left", "sm_spacing" to "comfortable"),
                    family = "newsblur",
                    variants = listOf(v("default", "Default"), v("full-hero", "Full hero")),
                ),
                ReaderAppearancePreset(
                    "alternating",
                    R.string.reader_style_mag_alternating,
                    mapOf("sm_layout" to "alternating", "sm_image" to "alt", "sm_bar" to "rule", "sm_spacing" to "comfortable"),
                    family = "newsblur",
                    variants = listOf(v("default", "Default"), v("asym", "Asymmetric")),
                ),
                ReaderAppearancePreset(
                    "quiet",
                    R.string.reader_style_mag_quiet,
                    mapOf(
                        "sm_layout" to "quiet", "sm_bar" to "none", "sm_title" to "medium",
                        "sm_pcolor" to "light", "sm_mcolor" to "lighter", "sm_dot" to "off", "sm_tag" to "off",
                        "sm_read" to "dim", "sm_spacing" to "comfortable",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("text-only", "Text only", mapOf("sm_image" to "none"))),
                ),
                ReaderAppearancePreset(
                    "digest",
                    R.string.reader_style_mag_digest,
                    mapOf("sm_layout" to "digest", "sm_bar" to "none", "sm_spacing" to "comfortable"),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("flat", "Flat")),
                ),
                ReaderAppearancePreset(
                    "broadsheet",
                    R.string.reader_style_mag_broadsheet,
                    mapOf("sm_layout" to "broadsheet", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l", "sm_spacing" to "comfortable"),
                    family = "print",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("sunday", "Sunday", mapOf("sm_image" to "alt", "sm_bar" to "rule", "sm_tag" to "off")),
                        ),
                ),
                ReaderAppearancePreset(
                    "review",
                    R.string.reader_style_mag_review,
                    mapOf(
                        "sm_layout" to "review", "sm_image" to "top", "sm_bar" to "none",
                        "sm_title" to "regular", "sm_size" to "l", "sm_dot" to "off", "sm_spacing" to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("upright", "Upright serif")),
                ),
                ReaderAppearancePreset(
                    "index",
                    R.string.reader_style_mag_index,
                    mapOf("sm_layout" to "index", "sm_bar" to "none", "sm_spacing" to "comfortable"),
                    family = "print",
                    variants = listOf(v("default", "Muted digits"), v("tinted-idx", "Tinted index")),
                ),
                ReaderAppearancePreset(
                    "swiss",
                    R.string.reader_style_mag_swiss,
                    mapOf("sm_layout" to "swiss", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l", "sm_spacing" to "comfortable"),
                    family = "print",
                    variants = listOf(v("default", "Ink badge"), v("accent-tag", "Accent tag")),
                ),
                ReaderAppearancePreset(
                    "masthead",
                    R.string.reader_style_mag_masthead,
                    mapOf("sm_layout" to "masthead", "sm_bar" to "rule", "sm_size" to "l", "sm_spacing" to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Tinted band"), v("solid-band", "Solid band")),
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_mag_tinted,
                    mapOf("sm_layout" to "tinted", "sm_bar" to "none", "sm_tag" to "off", "sm_spacing" to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("even-2", "Even 2-up")),
                ),
                ReaderAppearancePreset(
                    "pullcard",
                    R.string.reader_style_mag_pullcard,
                    mapOf("sm_layout" to "pullcard", "sm_bar" to "spine", "sm_tag" to "off", "sm_spacing" to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("left-photo", "Left photo", mapOf("sm_image" to "left"))),
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_mag_cover,
                    mapOf(
                        "sm_layout" to "cover", "sm_image" to "top", "sm_bar" to "none",
                        "sm_size" to "l", "sm_preview" to "medium", "sm_spacing" to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("even-cinema", "Cinema stack")),
                ),
                ReaderAppearancePreset(
                    "mosaic",
                    R.string.reader_style_mag_mosaic,
                    mapOf("sm_layout" to "mosaic", "sm_image" to "top", "sm_bar" to "none", "sm_preview" to "medium", "sm_spacing" to "comfortable"),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("stack-hero", "Stack hero")),
                ),
                ReaderAppearancePreset(
                    "overlap",
                    R.string.reader_style_mag_overlap,
                    mapOf("sm_layout" to "overlap", "sm_image" to "top", "sm_bar" to "none", "sm_size" to "l", "sm_spacing" to "comfortable"),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("no-pill", "No pill", mapOf("sm_tag" to "off"))),
                ),
                ReaderAppearancePreset(
                    "lookbook",
                    R.string.reader_style_mag_lookbook,
                    mapOf("sm_layout" to "lookbook", "sm_image" to "left", "sm_bar" to "none", "sm_size" to "l", "sm_spacing" to "comfortable"),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("dark-mat", "Dark mat")),
                ),
            )

        private val gridStyles: List<ReaderAppearancePreset> =
            listOf(
                ReaderAppearancePreset(
                    "standard",
                    R.string.reader_style_preset_standard,
                    mapOf("sg_card" to "standard", "sg_spacing" to "comfortable"),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("top-rail", "Top Rail", mapOf("sg_bar" to "rail", "sg_aspect" to "16x9", "sg_title" to "bold", "sg_tag" to "on")),
                        ),
                ),
                ReaderAppearancePreset(
                    "sidecar",
                    R.string.reader_style_grid_sidecar,
                    mapOf("sg_card" to "sidecar", "sg_bar" to "none", "sg_aspect" to "square", "sg_preview" to "small", "sg_spacing" to "comfortable"),
                    family = "newsblur",
                    variants = listOf(v("default", "Default"), v("2-col", "2-column")),
                ),
                ReaderAppearancePreset(
                    "framed",
                    R.string.reader_style_grid_framed,
                    mapOf("sg_card" to "framed", "sg_bar" to "none", "sg_pcolor" to "light", "sg_spacing" to "comfortable"),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Default"),
                            v("gallery-mat", "Gallery Mat", mapOf("sg_aspect" to "4x3", "sg_preview" to "title", "sg_author" to "off")),
                        ),
                ),
                ReaderAppearancePreset(
                    "borderless",
                    R.string.reader_style_grid_borderless,
                    mapOf("sg_card" to "borderless", "sg_bar" to "none", "sg_site" to "off", "sg_author" to "off", "sg_pcolor" to "light", "sg_spacing" to "comfortable"),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("square", "Square", mapOf("sg_aspect" to "square"))),
                ),
                ReaderAppearancePreset(
                    "bento",
                    R.string.reader_style_grid_bento,
                    mapOf("sg_card" to "bento", "sg_bar" to "none", "sg_aspect" to "square", "sg_preview" to "large", "sg_spacing" to "comfortable"),
                    family = "plain",
                    variants = listOf(v("default", "Default"), v("left-thumb", "Left thumb")),
                ),
                ReaderAppearancePreset(
                    "gazette",
                    R.string.reader_style_header_gazette,
                    mapOf("sg_card" to "gazette", "sg_bar" to "none", "sg_title" to "bold", "sg_size" to "l", "sg_tag" to "on", "sg_spacing" to "comfortable"),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("boxed", "Boxed")),
                ),
                ReaderAppearancePreset(
                    "folio",
                    R.string.reader_style_grid_folio,
                    mapOf(
                        "sg_card" to "folio", "sg_bar" to "none", "sg_title" to "bold",
                        "sg_aspect" to "4x3", "sg_author" to "off", "sg_tag" to "on", "sg_spacing" to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Muted digits"), v("tinted-num", "Tinted numbers")),
                ),
                ReaderAppearancePreset(
                    "ledger",
                    R.string.reader_style_header_ledger,
                    mapOf("sg_card" to "ledger", "sg_bar" to "none", "sg_aspect" to "16x9", "sg_author" to "off", "sg_spacing" to "comfortable"),
                    family = "print",
                    variants = listOf(v("default", "Neutral header"), v("tinted-band", "Tinted band")),
                ),
                ReaderAppearancePreset(
                    "terminal",
                    R.string.reader_style_header_terminal,
                    mapOf(
                        "sg_card" to "terminal", "sg_bar" to "none", "sg_aspect" to "16x9",
                        "sg_size" to "s", "sg_pcolor" to "light", "sg_tag" to "on", "sg_spacing" to "comfortable",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Default"), v("solid", "Solid border")),
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_header_tinted,
                    mapOf("sg_card" to "tinted", "sg_bar" to "none", "sg_tag" to "on", "sg_spacing" to "comfortable"),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("accent-border", "Accent border")),
                ),
                ReaderAppearancePreset(
                    "poster",
                    R.string.reader_style_grid_poster,
                    mapOf(
                        "sg_card" to "poster", "sg_bar" to "none", "sg_title" to "bold",
                        "sg_aspect" to "16x9", "sg_author" to "off", "sg_spacing" to "comfortable",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Default"), v("full-poster", "Full poster")),
                ),
                ReaderAppearancePreset(
                    "colorhead",
                    R.string.reader_style_grid_colorhead,
                    mapOf(
                        "sg_card" to "colorhead", "sg_bar" to "none", "sg_title" to "bold",
                        "sg_aspect" to "16x9", "sg_author" to "off", "sg_spacing" to "comfortable",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Soft tint"), v("solid-top", "Saturated")),
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_header_cover,
                    mapOf(
                        "sg_card" to "cover", "sg_bar" to "none", "sg_title" to "bold",
                        "sg_size" to "l", "sg_site" to "off", "sg_preview" to "title", "sg_spacing" to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("duotone", "Duotone")),
                ),
                ReaderAppearancePreset(
                    "glass",
                    R.string.reader_style_grid_glass,
                    mapOf(
                        "sg_card" to "glass", "sg_bar" to "none", "sg_title" to "bold",
                        "sg_preview" to "small", "sg_author" to "off", "sg_spacing" to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("dark-glass", "Dark glass")),
                ),
                ReaderAppearancePreset(
                    "polaroid",
                    R.string.reader_style_grid_polaroid,
                    mapOf(
                        "sg_card" to "polaroid", "sg_bar" to "none", "sg_aspect" to "square",
                        "sg_preview" to "title", "sg_author" to "off", "sg_spacing" to "comfortable",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Default"), v("tilted", "Tilted")),
                ),
            )

        private val detailStyles: List<ReaderAppearancePreset> =
            listOf(
                ReaderAppearancePreset(
                    "standard",
                    R.string.reader_style_preset_standard,
                    mapOf(
                        "sd_header" to "standard", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "top", "sd_bar_color" to "rich", "sd_bar_size" to "slim",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "off", "sd_bar_date" to "off",
                    ),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Classic gradient", mapOf("sd_tsize" to "m", "sd_meta" to "inline", "sd_bar_size" to "slim", "sd_bar_date" to "off")),
                            v("band", "Flat band", mapOf("sd_tsize" to "l", "sd_meta" to "author", "sd_bar_size" to "tall", "sd_bar_date" to "on")),
                        ),
                ),
                ReaderAppearancePreset(
                    "reader",
                    R.string.reader_style_header_reader,
                    mapOf(
                        "sd_header" to "reader", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_tags" to "hash", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Clean hairline", mapOf("sd_bar" to "scroll", "sd_bar_size" to "regular", "sd_bar_title" to "on", "sd_bar_date" to "off")),
                            v(
                                "ledger",
                                "Ledger",
                                mapOf(
                                    "sd_tsize" to "s", "sd_msize" to "s", "sd_tags" to "hash", "sd_tagsat" to "inline",
                                    "sd_bar" to "top", "sd_bar_size" to "slim", "sd_bar_title" to "off", "sd_bar_date" to "on",
                                ),
                            ),
                        ),
                ),
                ReaderAppearancePreset(
                    "byline",
                    R.string.reader_style_header_byline,
                    mapOf(
                        "sd_header" to "byline", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_tags" to "outline", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "medium", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Author avatar"),
                            v("emblem", "Emblem", mapOf("sd_tsize" to "xl", "sd_meta" to "author")),
                        ),
                ),
                ReaderAppearancePreset(
                    "quiet",
                    R.string.reader_style_header_quiet,
                    mapOf(
                        "sd_header" to "quiet", "sd_tsize" to "xl", "sd_tweight" to "regular",
                        "sd_tcolor" to "dark", "sd_msize" to "s", "sd_mcolor" to "lighter",
                        "sd_showtags" to "off", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Centered serif"), v("left-aligned", "Left aligned")),
                ),
                ReaderAppearancePreset(
                    "terminal",
                    R.string.reader_style_header_terminal,
                    mapOf(
                        "sd_header" to "terminal", "sd_tweight" to "medium", "sd_msize" to "s",
                        "sd_tags" to "hash", "sd_spacing" to "comfortable", "sd_tint" to "dark",
                        "sd_bar" to "top", "sd_bar_color" to "dark", "sd_bar_size" to "slim",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "on",
                    ),
                    family = "plain",
                    variants = listOf(v("default", "Dashed rule"), v("boxed", "Boxed")),
                ),
                ReaderAppearancePreset(
                    "gazette",
                    R.string.reader_style_header_gazette,
                    mapOf(
                        "sd_header" to "gazette", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "caps", "sd_tags" to "caps", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "on",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Double rule"), v("single-rule", "Single rule")),
                ),
                ReaderAppearancePreset(
                    "section",
                    R.string.reader_style_header_section,
                    mapOf(
                        "sd_header" to "section", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_tags" to "link", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "top", "sd_bar_color" to "medium", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Tag square"), v("pill", "Pill kicker")),
                ),
                ReaderAppearancePreset(
                    "margin",
                    R.string.reader_style_header_margin,
                    mapOf(
                        "sd_header" to "margin", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_msize" to "s", "sd_tags" to "caps", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "on",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Ruled"), v("no-rule", "No rule")),
                ),
                ReaderAppearancePreset(
                    "dateline",
                    R.string.reader_style_header_dateline,
                    mapOf(
                        "sd_header" to "dateline", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_tags" to "hash", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "top", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "off", "sd_bar_date" to "on",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Outlined leaf"), v("filled-leaf", "Filled leaf")),
                ),
                ReaderAppearancePreset(
                    "dossier",
                    R.string.reader_style_header_dossier,
                    mapOf(
                        "sd_header" to "dossier", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_msize" to "s", "sd_tags" to "caps", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "soft", "sd_bar_size" to "slim",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "on",
                    ),
                    family = "print",
                    variants = listOf(v("default", "Spec bar"), v("grid-2x2", "2x2 grid")),
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_header_tinted,
                    mapOf(
                        "sd_header" to "tinted", "sd_tsize" to "l", "sd_tags" to "outline", "sd_spacing" to "comfortable", "sd_tint" to "light",
                        "sd_bar" to "top", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Thin top bar"), v("strong-bar", "Bold top bar")),
                ),
                ReaderAppearancePreset(
                    "poster",
                    R.string.reader_style_header_poster,
                    mapOf(
                        "sd_header" to "poster", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_spacing" to "comfortable", "sd_tint" to "dark",
                        "sd_bar" to "scroll", "sd_bar_color" to "dark", "sd_bar_size" to "tall",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Site gradient"), v("night", "Night", mapOf("sd_tags" to "outline"))),
                ),
                ReaderAppearancePreset(
                    "spine",
                    R.string.reader_style_header_spine,
                    mapOf(
                        "sd_header" to "spine", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_tags" to "outline", "sd_spacing" to "comfortable", "sd_tint" to "light",
                        "sd_bar" to "top", "sd_bar_color" to "soft", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "color",
                    variants = listOf(v("default", "Full edge bar"), v("inset", "Inset bar")),
                ),
                ReaderAppearancePreset(
                    "cover",
                    R.string.reader_style_header_cover,
                    mapOf(
                        "sd_header" to "cover", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "dark", "sd_bar_size" to "tall",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Cinema hero"), v("tall", "Tall hero")),
                ),
                ReaderAppearancePreset(
                    "card",
                    R.string.reader_style_header_card,
                    mapOf(
                        "sd_header" to "card", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "top", "sd_bar_color" to "medium", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Square thumb"), v("wide-thumb", "Wide thumb")),
                ),
                ReaderAppearancePreset(
                    "splithero",
                    R.string.reader_style_header_splithero,
                    mapOf(
                        "sd_header" to "splithero", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_tags" to "caps", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "medium", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "on",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Photo right"), v("photo-left", "Photo left")),
                ),
                ReaderAppearancePreset(
                    "overlap",
                    R.string.reader_style_header_overlap,
                    mapOf(
                        "sd_header" to "overlap", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_tags" to "pill", "sd_spacing" to "comfortable", "sd_tint" to "none",
                        "sd_bar" to "scroll", "sd_bar_color" to "rich", "sd_bar_size" to "regular",
                        "sd_bar_icon" to "on", "sd_bar_site" to "on", "sd_bar_title" to "on", "sd_bar_date" to "off",
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Seam pill"), v("no-pill", "No pill", mapOf("sd_showtags" to "off"))),
                ),
            )

        fun presets(area: ReaderAppearanceArea): List<ReaderAppearancePreset> =
            when (area) {
                ReaderAppearanceArea.FEEDS -> feedStyles
                ReaderAppearanceArea.TITLES -> titleStyles
                ReaderAppearanceArea.MAGAZINE -> magazineStyles
                ReaderAppearanceArea.GRID -> gridStyles
                ReaderAppearanceArea.DETAIL -> detailStyles
            }

        fun presetFamilies(area: ReaderAppearanceArea): List<ReaderAppearancePresetFamily> {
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

        fun presets(
            area: ReaderAppearanceArea,
            family: String,
        ): List<ReaderAppearancePreset> = presets(area).filter { it.family == family }

        /** The style-scoped keys controlled by a Style + Variant (excludes user-scoped viewport/size/sticky prefs). */
        fun presetKeys(area: ReaderAppearanceArea): List<String> {
            val keys = DEFAULTS.keys.filter { it.startsWith(area.prefix) }.sorted()
            return when (area) {
                ReaderAppearanceArea.FEEDS -> keys + listOf(FEED_SPACING)
                ReaderAppearanceArea.TITLES -> keys + listOf(PREVIEW_TEXT, PREVIEW_IMAGE, TITLE_SPACING)
                ReaderAppearanceArea.MAGAZINE -> keys.filterNot { it == "sm_width" }
                ReaderAppearanceArea.GRID -> keys.filterNot { it == "sg_cols" || it == "sg_height" }
                ReaderAppearanceArea.DETAIL -> keys.filterNot { it == "sd_sticky" }
            }
        }

        private fun option(
            value: String,
            @StringRes title: Int,
        ) = ReaderAppearanceOption(value, title)

        private fun buttonSwitch(
            button: StoryButton,
            @StringRes title: Int,
        ) = ReaderAppearanceSwitch(button.prefKey, title, icon = button.icon)

        private fun toggle(
            key: String,
            @StringRes title: Int,
        ) = ReaderAppearanceSetting(key, title, emptyList(), isToggle = true)

        private val sizeOptions = ListTextSize.entries.map { ReaderAppearanceOption(it.name.lowercase(), label = it.name) }

        private val readingSizeOptions = ReadingTextSize.entries.map { ReaderAppearanceOption(it.name.lowercase(), label = it.name) }

        private val STORY_LINE_SPACING_VALUES = setOf("xs", "s", "m", "l", "xl")

        private val lineSpacingOptions =
            listOf(
                option("xs", R.string.reader_style_tight),
                option("s", R.string.reader_style_snug),
                option("m", R.string.reader_style_normal),
                option("l", R.string.reader_style_loose),
                option("xl", R.string.reader_style_airy),
            )

        private val LEGACY_TITLE_WEIGHTS = mapOf("quiet" to "bold", "larger" to "bold")

        private val LEGACY_COMPANIONS =
            mapOf(
                "st_title" to Triple("larger", "st_size", "xl"),
                "fl_folders" to Triple("quiet", "fl_fcolor", "gray"),
            )

        private val LEGACY_PREVIEW_COLORS = mapOf("light" to "lighter", "dark" to "dark")

        private val LEGACY_STORY_TITLES =
            mapOf("medium" to ("l" to "medium"), "large" to ("l" to "bold"), "bold" to ("l" to "bold"), "heavy" to ("xl" to "bold"))

        val TITLE_SCALES = mapOf("xs" to 0.85f, "s" to 0.9f, "m" to 0.95f, "l" to 1f, "xl" to 1.14f)

        private val weightOptions =
            listOf(
                option("regular", R.string.reader_style_regular),
                option("medium", R.string.reader_style_medium),
                option("bold", R.string.reader_style_bold),
            )

        private val readingFontOptions =
            listOf(
                option("DEFAULT", R.string.default_font),
                option("GOTHAM_NARROW", R.string.gotham_narrow_font),
                option("CHRONICLE", R.string.chronicle_font),
                option("NOTO_SANS", R.string.noto_sans_font),
                option("NOTO_SERIF", R.string.noto_serif_font),
                option("OPEN_SANS_CONDENSED", R.string.open_sans_condensed_font),
                option("ROBOTO", R.string.roboto_font),
                option("ANONYMOUS_PRO", R.string.anonymous_pro_font),
            )

        private val densityOptions =
            listOf(
                option("tight", R.string.reader_style_tight),
                option("compact", R.string.compact),
                option("comfortable", R.string.comfortable),
                option("roomy", R.string.reader_style_roomy),
                option("airy", R.string.reader_style_airy),
            )

        private val readOptions =
            listOf(
                option("weight", R.string.reader_style_full),
                option("soft", R.string.reader_style_muted),
                option("fade", R.string.reader_style_faded),
                option("dim", R.string.reader_style_dim),
                option("ghost", R.string.reader_style_ghost),
            )

        private val bylineOrderOptions =
            listOf(
                option("author-date", R.string.reader_style_author_date),
                option("date-author", R.string.reader_style_date_author),
            )

        private val titlePreviewOptions =
            listOf(
                ReaderAppearanceOption("title", R.string.reader_style_hide, isHide = true),
                option("short", R.string.reader_style_short),
                option("medium", R.string.reader_style_medium),
                option("long", R.string.reader_style_long),
            )

        private val cardPreviewOptions =
            listOf(
                ReaderAppearanceOption("title", R.string.reader_style_hide, isHide = true),
                option("small", R.string.reader_style_short),
                option("medium", R.string.reader_style_medium),
                option("large", R.string.reader_style_long),
            )

        /** Static default group schema helper for unit tests that inspect options without SharedPreferences. */
        fun groups(area: ReaderAppearanceArea): List<ReaderAppearanceGroup> =
            when (area) {
                ReaderAppearanceArea.FEEDS ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize,
                            listOf(
                                ReaderAppearanceSetting(
                                    "fl_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("fl_favicons", R.string.reader_style_site_icons),
                                        option("fl_foldericons", R.string.reader_style_folder_icons),
                                        ReaderAppearanceOption("fl_lines", R.string.reader_style_two_line_names, onValue = "two", offValue = "one"),
                                    ),
                                    isShowRow = true,
                                ),
                                ReaderAppearanceSetting(
                                    "fl_counts",
                                    R.string.reader_style_counts,
                                    listOf(
                                        ReaderAppearanceOption("hidden", R.string.reader_style_hide, isHide = true),
                                        option("plain", R.string.reader_style_plain),
                                        option("square", R.string.reader_style_square),
                                        option("round", R.string.reader_style_round),
                                    ),
                                    isSpectrum = true,
                                ),
                                ReaderAppearanceSetting("fl_sweight", R.string.reader_style_weight, weightOptions, isSpectrum = true),
                                ReaderAppearanceSetting(FEED_SPACING, R.string.reader_style_density, densityOptions, isSpectrum = true),
                                ReaderAppearanceSetting(FEED_SIZE, R.string.reader_style_size, sizeOptions, isSpectrum = true),
                            ),
                        ),
                    )
                ReaderAppearanceArea.TITLES ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize,
                            listOf(
                                ReaderAppearanceSetting(
                                    "st_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("st_siteicon", R.string.reader_style_site_icon),
                                        option("st_site", R.string.reader_style_site_name),
                                        option("st_author", R.string.reader_style_author),
                                        option("st_time", R.string.reader_style_date),
                                        option("st_dot", R.string.reader_style_unread_dot),
                                    ),
                                    isShowRow = true,
                                ),
                                ReaderAppearanceSetting(
                                    "st_place",
                                    R.string.reader_style_group_byline,
                                    listOf(
                                        option("above", R.string.reader_style_above),
                                        option("between", R.string.reader_style_middle),
                                        option("below", R.string.reader_style_below),
                                        option("split", R.string.reader_style_split),
                                    ),
                                    isSpectrum = true,
                                ),
                                ReaderAppearanceSetting("st_order", R.string.reader_style_order, bylineOrderOptions, isSpectrum = true),
                                ReaderAppearanceSetting(PREVIEW_TEXT, R.string.reader_style_group_preview, titlePreviewOptions, isSpectrum = true),
                                ReaderAppearanceSetting(
                                    "st_image_tier",
                                    R.string.reader_style_group_image,
                                    listOf(
                                        ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                                        option("small", R.string.reader_style_small),
                                        option("medium", R.string.reader_style_medium),
                                        option("large", R.string.reader_style_large),
                                    ),
                                    isSpectrum = true,
                                    isVirtual = true,
                                ),
                                ReaderAppearanceSetting("st_title", R.string.reader_style_group_title, weightOptions, isSpectrum = true),
                                ReaderAppearanceSetting("st_read", R.string.reader_style_read_stories, readOptions, isSpectrum = true),
                                ReaderAppearanceSetting(TITLE_SPACING, R.string.reader_style_density, densityOptions, isSpectrum = true),
                                ReaderAppearanceSetting(TITLE_SIZE, R.string.reader_style_size, sizeOptions, isSpectrum = true),
                            ),
                        ),
                    )
                ReaderAppearanceArea.MAGAZINE ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sm_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("sm_siteicon", R.string.reader_style_site_icon),
                                        option("sm_site", R.string.reader_style_site_name),
                                        option("sm_author", R.string.reader_style_author),
                                        option("sm_time", R.string.reader_style_date),
                                        option("sm_dot", R.string.reader_style_unread_dot),
                                        option("sm_tag", R.string.reader_style_tag),
                                    ),
                                    isShowRow = true,
                                ),
                                ReaderAppearanceSetting("sm_preview", R.string.reader_style_group_preview, cardPreviewOptions, isSpectrum = true),
                                ReaderAppearanceSetting(
                                    "sm_image_toggle",
                                    R.string.reader_style_group_image,
                                    listOf(
                                        ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                                        option("show", R.string.reader_style_show),
                                    ),
                                    isSpectrum = true,
                                    isVirtual = true,
                                ),
                                ReaderAppearanceSetting("sm_title", R.string.reader_style_group_title, weightOptions, isSpectrum = true),
                                ReaderAppearanceSetting("sm_read", R.string.reader_style_read_stories, readOptions, isSpectrum = true),
                                ReaderAppearanceSetting("sm_spacing", R.string.reader_style_density, densityOptions, isSpectrum = true),
                                ReaderAppearanceSetting(
                                    "sm_width",
                                    R.string.reader_style_width,
                                    listOf(
                                        option("narrow", R.string.reader_style_narrow),
                                        option("standard", R.string.reader_style_preset_standard),
                                        option("wide", R.string.reader_style_wide),
                                    ),
                                    isSpectrum = true,
                                ),
                            ),
                        ),
                    )
                ReaderAppearanceArea.GRID ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sg_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("sg_siteicon", R.string.reader_style_site_icon),
                                        option("sg_site", R.string.reader_style_site_name),
                                        option("sg_author", R.string.reader_style_author),
                                        option("sg_time", R.string.reader_style_date),
                                        option("sg_tag", R.string.reader_style_tag),
                                    ),
                                    isShowRow = true,
                                ),
                                ReaderAppearanceSetting("sg_preview", R.string.reader_style_group_preview, cardPreviewOptions, isSpectrum = true),
                                ReaderAppearanceSetting(
                                    "sg_aspect",
                                    R.string.reader_style_group_image,
                                    listOf(
                                        ReaderAppearanceOption("none", R.string.reader_style_hide, isHide = true),
                                        ReaderAppearanceOption("16x9", label = "16:9"),
                                        ReaderAppearanceOption("16x10", label = "16:10"),
                                        ReaderAppearanceOption("4x3", label = "4:3"),
                                        ReaderAppearanceOption("square", label = "1:1"),
                                    ),
                                    isSpectrum = true,
                                ),
                                ReaderAppearanceSetting("sg_title", R.string.reader_style_group_title, weightOptions, isSpectrum = true),
                                ReaderAppearanceSetting("sg_read", R.string.reader_style_read_stories, readOptions, isSpectrum = true),
                                ReaderAppearanceSetting("sg_spacing", R.string.reader_style_density, densityOptions, isSpectrum = true),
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
                                    isSpectrum = true,
                                ),
                                ReaderAppearanceSetting(
                                    "sg_height",
                                    R.string.reader_style_height,
                                    listOf(
                                        option("auto", R.string.auto),
                                        option("short", R.string.reader_style_short),
                                        option("medium", R.string.reader_style_medium),
                                        option("tall", R.string.reader_style_tall),
                                    ),
                                    isSpectrum = true,
                                ),
                            ),
                        ),
                    )
                ReaderAppearanceArea.DETAIL ->
                    listOf(
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize_header,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("sd_date", R.string.reader_style_date),
                                        option("sd_author", R.string.reader_style_author),
                                    ),
                                    isShowRow = true,
                                ),
                                ReaderAppearanceSetting(
                                    "sd_tags_tier",
                                    R.string.reader_style_group_tags,
                                    listOf(
                                        ReaderAppearanceOption("off", R.string.reader_style_hide, isHide = true),
                                        option("hash", R.string.reader_style_hash_tags),
                                        option("outline", R.string.reader_style_outlined),
                                        option("caps", R.string.reader_style_caps),
                                        option("pill", R.string.reader_style_filled),
                                    ),
                                    isSpectrum = true,
                                    isVirtual = true,
                                ),
                                ReaderAppearanceSetting("sd_tweight", R.string.reader_style_group_title, weightOptions, isSpectrum = true),
                                ReaderAppearanceSetting("sd_spacing", R.string.reader_style_header_pad, densityOptions, isSpectrum = true),
                                ReaderAppearanceSetting(
                                    "sd_tint",
                                    R.string.reader_style_tint,
                                    listOf(
                                        ReaderAppearanceOption("none", R.string.reader_style_no_tint, isHide = true),
                                        option("light", R.string.reader_style_light_tint),
                                        option("dark", R.string.reader_style_dark_tint),
                                    ),
                                    isSpectrum = true,
                                ),
                            ),
                        ),
                        ReaderAppearanceGroup(
                            R.string.reader_style_customize_story,
                            listOf(
                                ReaderAppearanceSetting(
                                    READING_TEXT_SIZE,
                                    R.string.menu_text_size,
                                    readingSizeOptions,
                                    isSpectrum = true,
                                    defaultOptionValue = "m",
                                ),
                                ReaderAppearanceSetting(
                                    STORY_LINE_SPACING,
                                    R.string.reader_style_line_space,
                                    lineSpacingOptions,
                                    isSpectrum = true,
                                    defaultOptionValue = "m",
                                ),
                                ReaderAppearanceSetting(READING_FONT, R.string.menu_font, readingFontOptions),
                                ReaderAppearanceSetting(
                                    "sd_story_show",
                                    R.string.reader_style_show,
                                    listOf(option("sd_lede", R.string.reader_style_larger_lede)),
                                    isShowRow = true,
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
                                    isSpectrum = true,
                                ),
                                ReaderAppearanceSetting(
                                    "sd_actionrest",
                                    R.string.reader_style_at_rest,
                                    listOf(
                                        option("ghost", R.string.reader_style_ghost),
                                        option("faded", R.string.reader_style_faded),
                                        option("full", R.string.reader_style_full),
                                    ),
                                    isSpectrum = true,
                                ),
                                toggle("sd_labels", R.string.reader_style_names),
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
