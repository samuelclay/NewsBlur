package com.newsblur.util

import android.content.Context
import android.content.SharedPreferences
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.core.content.edit
import com.newsblur.R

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
            READING_FONT -> {
                val stored = prefs.getString(PrefConstants.READING_FONT, null)
                if (stored != null && stored in READING_FONT_VALUES) stored else "DEFAULT"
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
                                "fl_sweight" -> if (stored == "regular" && value("fl_list") == "mail") "bold" else stored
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
            "sm_image_toggle" -> if (baseline["sm_image"] == "none") "none" else "show"
            "sd_tags_tier" -> {
                if (baseline["sd_showtags"] == "off") {
                    "off"
                } else {
                    val tags = baseline["sd_tags"] ?: "pill"
                    if (tags == "link") "caps" else tags
                }
            }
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
            "fl_foldericons" -> unsetStyleDefault(ReaderAppearanceArea.FEEDS, key)
            "st_site" -> unsetStyleDefault(ReaderAppearanceArea.TITLES, key)
            "sg_site" -> unsetStyleDefault(ReaderAppearanceArea.GRID, key)
            "st_siteicon" -> if (prefs.getString("st_site", null) == "off") "off" else null
            "sm_siteicon" -> if (prefs.getString("sm_site", null) == "off") "off" else null
            "sg_siteicon" -> if (prefs.getString("sg_site", null) == "off") "off" else null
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
        write(key, newValue)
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
                    "none" -> write(PREVIEW_IMAGE, "none")
                    "show" -> {
                        val base = styleBaseline(ReaderAppearanceArea.TITLES, style, variant)
                        val natural = base[PREVIEW_IMAGE] ?: "large_$side"
                        write(PREVIEW_IMAGE, if (natural == "none") "large_$side" else natural)
                    }
                    "small" -> {
                        write(PREVIEW_IMAGE, "small_$side")
                        write("st_image", "square")
                    }
                    "medium" -> {
                        write(PREVIEW_IMAGE, "small_$side")
                        write("st_image", "tall")
                    }
                    "large" -> {
                        write(PREVIEW_IMAGE, "large_$side")
                        write("st_image", "tall")
                    }
                }
                notifyChanged(PREVIEW_IMAGE)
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
                notifyChanged("sm_image")
                return true
            }
            "sd_tags_tier" -> {
                if (newValue == "off") {
                    write("sd_showtags", "off")
                } else {
                    write("sd_showtags", "on")
                    write("sd_tags", newValue)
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
            READING_FONT -> prefs.edit { putString(PrefConstants.READING_FONT, newValue) }
            else -> {
                val iconKey =
                    when (key) {
                        "st_site" -> "st_siteicon"
                        "sm_site" -> "sm_siteicon"
                        "sg_site" -> "sg_siteicon"
                        else -> null
                    }
                val pinnedIcon =
                    if (iconKey != null && prefs.getString(iconKey, null).isNullOrEmpty()) value(iconKey) else null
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

    // Typed answers for the story list (StoryViewAdapter.kt).

    val titleTextSize: Float get() = sizeFor(value(TITLE_SIZE))

    val titleSpacingStyle: SpacingStyle get() = SpacingStyle.fromStored(value(TITLE_SPACING))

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

    /** The active Style for [area]. Always non-null (sticky even when modified). */
    fun currentStyle(area: ReaderAppearanceArea): ReaderAppearancePreset {
        val raw = prefs.getString(styleKey(area), null)
        val rawVariant = prefs.getString(variantKey(area), null)
        return resolveStyleAndVariant(area, raw, rawVariant).first
    }

    /** Backward-compatible alias returning the sticky active Style. */
    fun currentPreset(area: ReaderAppearanceArea): ReaderAppearancePreset = currentStyle(area)

    /** The active per-style Variant for [area]. */
    fun currentVariant(area: ReaderAppearanceArea): ReaderStyleVariant {
        val raw = prefs.getString(styleKey(area), null)
        val rawVariant = prefs.getString(variantKey(area), null)
        return resolveStyleAndVariant(area, raw, rawVariant).second
    }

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

    /** Menu row label ("Style · <Style>") with an amber dot suffix when modified (never "Custom"). */
    fun menuRowTitle(
        context: Context,
        area: ReaderAppearanceArea,
    ): String {
        val styleTitle = currentStyleTitle(context, area)
        val base = context.getString(R.string.reader_style_menu_row, styleTitle)
        return if (isModified(area)) "$base  ●" else base
    }

    /** Applies a Style (including legacy aliases) and resets all style-scoped settings to its baseline. */
    fun applyStyle(
        name: String,
        area: ReaderAppearanceArea,
        variantId: String? = null,
    ) {
        val (style, variant) = resolveStyleAndVariant(area, name, variantId)
        val baseline = styleBaseline(area, style, variant)
        baseline.forEach { (k, v) -> write(k, v) }
        notifyChanged(null)
    }

    fun applyPreset(
        name: String,
        area: ReaderAppearanceArea,
    ) = applyStyle(name, area)

    /** Switches the active Style's Variant without marking the Style as modified. */
    fun applyVariant(
        variantId: String,
        area: ReaderAppearanceArea,
    ) {
        val style = currentStyle(area)
        val target = style.variants.firstOrNull { it.id == variantId } ?: style.variants.first()
        val prev = currentVariant(area)
        val prevBase = styleBaseline(area, style, prev)
        val nextBase = styleBaseline(area, style, target)
        // Update variant key + any keys whose baseline changed between prev and next variant (while keeping user tweaks!).
        write(variantKey(area), target.id)
        presetKeys(area).forEach { key ->
            if (key == styleKey(area) || key == variantKey(area)) return@forEach
            val prevExpected = prevBase[key]
            val nextExpected = nextBase[key]
            if (prevExpected != nextExpected && (value(key) == prevExpected || key in target.values || key in prev.values)) {
                if (nextExpected != null) write(key, nextExpected)
            }
        }
        notifyChanged(null)
    }

    /** Resets all style-scoped settings in [area] back to the active Style + Variant defaults. */
    fun resetStyle(area: ReaderAppearanceArea) {
        val style = currentStyle(area)
        val variant = currentVariant(area)
        val baseline = styleBaseline(area, style, variant)
        baseline.forEach { (k, v) -> write(k, v) }
        notifyChanged(null)
    }

    /** Whether Standard (including Standard: Band) pins the feed title bar above the story while scrolling (`sd_sticky`). */
    val isFeedBarSticky: Boolean get() = isOn("sd_sticky")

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
                val rows = buildList {
                    add(ReaderAppearanceSetting("st_show", R.string.reader_style_show, showChips, isShowRow = true))
                    if (style.name != "cover") {
                        add(spectrum(PREVIEW_TEXT, R.string.reader_style_group_preview, titlePreviewOptions))
                    }
                    if (style.name != "wire") {
                        add(spectrum("st_image_tier", R.string.reader_style_group_image, imageOptions, isVirtual = true))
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
                val showChips = buildList {
                    add(option("sd_date", R.string.reader_style_date))
                    add(option("sd_author", R.string.reader_style_author))
                    add(option("sd_lede", R.string.reader_style_larger_lede))
                    if (!storyHeaderDrawsSite) {
                        add(option("sd_sticky", R.string.reader_style_sticky_bar))
                    }
                }
                val customizeRows =
                    listOf(
                        ReaderAppearanceSetting("sd_show", R.string.reader_style_show, showChips, isShowRow = true),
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
                        spectrum("sd_spacing", R.string.reader_style_density, densityOptions),
                        spectrum(
                            "sd_tint",
                            R.string.reader_style_tint,
                            listOf(
                                ReaderAppearanceOption("none", R.string.reader_style_no_tint, isHide = true),
                                option("light", R.string.reader_style_light_tint),
                                option("dark", R.string.reader_style_dark_tint),
                            ),
                        ),
                        ReaderAppearanceSetting(READING_FONT, R.string.menu_font, readingFontOptions),
                    )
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
                    ReaderAppearanceGroup(R.string.reader_style_customize, customizeRows),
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
    fun storyBodyClasses(): String =
        DEFAULTS.keys
            .filter { it.startsWith(ReaderAppearanceArea.DETAIL.prefix) }
            .sorted()
            .joinToString(" ") { "NB-" + it.replace('_', '-') + "-" + value(it) }

    fun interface Listener {
        /** [key] is the changed setting, or null when a style/variant/reset changed several at once. */
        fun onReaderAppearanceChanged(key: String?)
    }

    companion object {
        const val PREVIEW_TEXT = "preview_text"
        const val PREVIEW_IMAGE = "preview_image"
        const val FEED_SIZE = "feed_size"
        const val FEED_SPACING = "feed_spacing"
        const val TITLE_SIZE = "title_size"
        const val TITLE_SPACING = "title_spacing"
        const val READING_FONT = PrefConstants.READING_FONT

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
                "st_place" to "below", "st_meta" to "site", "st_siteicon" to "on", "st_site" to "on",
                "st_author" to "on", "st_time" to "on", "st_dot" to "on",
                "st_msize" to "m", "st_mcolor" to "light", "st_mweight" to "regular",
                "st_psize" to "s", "st_pcolor" to "gray", "st_pweight" to "regular",
                "st_image" to "tall", "st_bar" to "inset", "st_read" to "fade",
                // Story detail
                "sd_header" to "standard", "sd_variant" to "default", "sd_spacing" to "comfortable", "sd_tint" to "none",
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
                "sg_read" to "fade", "sg_spacing" to "comfortable",
                // Magazine (sm_*)
                "sm_layout" to "standard", "sm_variant" to "default",
                "sm_width" to "standard", "sm_image" to "right",
                "sm_preview" to "large", "sm_bar" to "inset",
                "sm_size" to "m", "sm_color" to "black", "sm_title" to "bold",
                "sm_siteicon" to "on", "sm_site" to "on", "sm_author" to "on", "sm_time" to "on", "sm_dot" to "on", "sm_tag" to "on",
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
                        "st_read" to "weight", PREVIEW_TEXT to "short", PREVIEW_IMAGE to "none", TITLE_SPACING to "compact",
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
                        "sm_read" to "weight", "sm_spacing" to "comfortable",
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
                    mapOf("sd_header" to "standard", "sd_spacing" to "comfortable", "sd_tint" to "none"),
                    family = "newsblur",
                    variants =
                        listOf(
                            v("default", "Classic strip"),
                            v("band", "Band", mapOf("sd_tsize" to "l", "sd_meta" to "author")),
                        ),
                ),
                ReaderAppearancePreset(
                    "reader",
                    R.string.reader_style_header_reader,
                    mapOf(
                        "sd_header" to "reader", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_tags" to "hash", "sd_spacing" to "comfortable", "sd_tint" to "none",
                    ),
                    family = "plain",
                    variants =
                        listOf(
                            v("default", "Clean hairline"),
                            v("ledger", "Ledger", mapOf("sd_tsize" to "s", "sd_msize" to "s", "sd_tags" to "hash", "sd_tagsat" to "inline")),
                        ),
                ),
                ReaderAppearancePreset(
                    "byline",
                    R.string.reader_style_header_byline,
                    mapOf(
                        "sd_header" to "byline", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_tags" to "outline", "sd_spacing" to "comfortable", "sd_tint" to "none",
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
                    ),
                    family = "print",
                    variants = listOf(v("default", "Spec bar"), v("grid-2x2", "2x2 grid")),
                ),
                ReaderAppearancePreset(
                    "tinted",
                    R.string.reader_style_header_tinted,
                    mapOf("sd_header" to "tinted", "sd_tsize" to "l", "sd_tags" to "outline", "sd_spacing" to "comfortable", "sd_tint" to "light"),
                    family = "color",
                    variants = listOf(v("default", "Thin top bar"), v("strong-bar", "Bold top bar")),
                ),
                ReaderAppearancePreset(
                    "poster",
                    R.string.reader_style_header_poster,
                    mapOf(
                        "sd_header" to "poster", "sd_tsize" to "l", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_spacing" to "comfortable", "sd_tint" to "dark",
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
                    ),
                    family = "picture",
                    variants = listOf(v("default", "Cinema hero"), v("tall", "Tall hero")),
                ),
                ReaderAppearancePreset(
                    "card",
                    R.string.reader_style_header_card,
                    mapOf("sd_header" to "card", "sd_spacing" to "comfortable", "sd_tint" to "none"),
                    family = "picture",
                    variants = listOf(v("default", "Square thumb"), v("wide-thumb", "Wide thumb")),
                ),
                ReaderAppearancePreset(
                    "splithero",
                    R.string.reader_style_header_splithero,
                    mapOf(
                        "sd_header" to "splithero", "sd_tsize" to "xl", "sd_tweight" to "bold",
                        "sd_meta" to "author", "sd_tags" to "caps", "sd_spacing" to "comfortable", "sd_tint" to "none",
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
                option("weight", R.string.reader_style_regular),
                option("soft", R.string.reader_style_lightly),
                option("fade", R.string.reader_style_faded),
                option("dim", R.string.reader_style_dimmer),
                option("ghost", R.string.reader_style_faintest),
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
                            R.string.reader_style_customize,
                            listOf(
                                ReaderAppearanceSetting(
                                    "sd_show",
                                    R.string.reader_style_show,
                                    listOf(
                                        option("sd_date", R.string.reader_style_date),
                                        option("sd_author", R.string.reader_style_author),
                                        option("sd_lede", R.string.reader_style_larger_lede),
                                        option("sd_sticky", R.string.reader_style_sticky_bar),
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
                                ReaderAppearanceSetting("sd_spacing", R.string.reader_style_density, densityOptions, isSpectrum = true),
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
                                ReaderAppearanceSetting(READING_FONT, R.string.menu_font, readingFontOptions),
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
