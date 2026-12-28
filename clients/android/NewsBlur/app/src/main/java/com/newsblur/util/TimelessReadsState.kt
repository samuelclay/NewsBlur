package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.os.Handler
import android.os.Looper
import androidx.annotation.ColorRes
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.appcompat.content.res.AppCompatResources
import androidx.core.graphics.drawable.DrawableCompat
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.NetworkClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.text.NumberFormat
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.atomic.AtomicBoolean

/**
 * TimelessReadsState.kt holds the canonical Timeless Reads theme/format taxonomy, active filter bar
 * state, cached per-story timeless metadata from /timeless/stories, and profile/feedback actions.
 */
object TimelessReadsState {
    data class ThemeItem(
        val slug: String,
        val name: String,
        @StringRes val nameRes: Int,
        val isFormat: Boolean,
        val accentArgb: Int,
        val darkAccentArgb: Int,
        @DrawableRes val iconRes: Int,
    )

    data class OptionItem(
        val key: String,
        @StringRes val labelRes: Int,
    )

    data class FilterState(
        val theme: String = "",
        val sort: String = "top",
        val readingTime: String = "all",
        val tags: List<String> = emptyList(),
        val query: String = "",
    )

    data class StoryMeta(
        val storyHash: String,
        val theme: String,
        val themeName: String,
        val readingMinutes: Int,
        val saveCount: Int,
        val hook: String,
        val styleTags: List<String>,
        val subtopics: List<String>,
        val userVote: Int, // -1, 0, +1
    )

    data class ProfileState(
        val isArchive: Boolean = false,
        val archiveRequired: Boolean = false,
        val archiveFeature: String? = null,
        val boostedThemes: List<String> = emptyList(),
        val mutedThemes: List<String> = emptyList(),
        val customInterests: List<String> = emptyList(),
        val recentSearches: List<String> = emptyList(),
    )

    @JvmField
    val SIDEBAR_ITEMS: List<ThemeItem> =
        listOf(
            ThemeItem("deep-dives", "Deep Dives", R.string.timeless_format_deep_dives, true, 0xFF7B8473.toInt(), 0xFF9CA694.toInt(), R.drawable.ic_timeless_cat_deep_dives),
            ThemeItem("personal-essays", "Personal Essays", R.string.timeless_format_personal_essays, true, 0xFF7B8473.toInt(), 0xFF9CA694.toInt(), R.drawable.ic_timeless_cat_personal_essays),
            ThemeItem("short-reads", "Short Reads", R.string.timeless_format_short_reads, true, 0xFF7B8473.toInt(), 0xFF9CA694.toInt(), R.drawable.ic_timeless_cat_short_reads),
            ThemeItem("ai", "AI & Machine Learning", R.string.timeless_theme_ai, false, 0xFF6B63B5.toInt(), 0xFF8E86D6.toInt(), R.drawable.ic_timeless_cat_ai),
            ThemeItem("computing", "Computing & Software", R.string.timeless_theme_computing, false, 0xFF3B7EA1.toInt(), 0xFF5EA3C7.toInt(), R.drawable.ic_timeless_cat_computing),
            ThemeItem("internet", "Internet & Digital Culture", R.string.timeless_theme_internet, false, 0xFF4C75A3.toInt(), 0xFF6F99C7.toInt(), R.drawable.ic_timeless_cat_internet),
            ThemeItem("philosophy", "Philosophy & Ideas", R.string.timeless_theme_philosophy, false, 0xFF7E649E.toInt(), 0xFFA288C2.toInt(), R.drawable.ic_timeless_cat_philosophy),
            ThemeItem("psychology", "Psychology & Mind", R.string.timeless_theme_psychology, false, 0xFF9A5D8F.toInt(), 0xFFBF80B3.toInt(), R.drawable.ic_timeless_cat_psychology),
            ThemeItem("life", "Life & Relationships", R.string.timeless_theme_life, false, 0xFFC28538.toInt(), 0xFFDCA054.toInt(), R.drawable.ic_timeless_cat_life),
            ThemeItem("religion", "Religion & Spirituality", R.string.timeless_theme_religion, false, 0xFFA67C46.toInt(), 0xFFC79C64.toInt(), R.drawable.ic_timeless_cat_religion),
            ThemeItem("society", "Society & Institutions", R.string.timeless_theme_society, false, 0xFFB56A46.toInt(), 0xFFD48964.toInt(), R.drawable.ic_timeless_cat_society),
            ThemeItem("politics", "Politics & Law", R.string.timeless_theme_politics, false, 0xFFB2544E.toInt(), 0xFFD4746E.toInt(), R.drawable.ic_timeless_cat_politics),
            ThemeItem("economics", "Economics & Finance", R.string.timeless_theme_economics, false, 0xFF598249.toInt(), 0xFF7AA668.toInt(), R.drawable.ic_timeless_cat_economics),
            ThemeItem("education", "Education & Learning", R.string.timeless_theme_education, false, 0xFF4A8A73.toInt(), 0xFF6BAD95.toInt(), R.drawable.ic_timeless_cat_education),
            ThemeItem("business", "Business & Startups", R.string.timeless_theme_business, false, 0xFF647C45.toInt(), 0xFF859F63.toInt(), R.drawable.ic_timeless_cat_business),
            ThemeItem("math", "Math & Physics", R.string.timeless_theme_math, false, 0xFF3E6FA8.toInt(), 0xFF6294CC.toInt(), R.drawable.ic_timeless_cat_math),
            ThemeItem("space", "Space & Astronomy", R.string.timeless_theme_space, false, 0xFF4D5E9C.toInt(), 0xFF7283C2.toInt(), R.drawable.ic_timeless_cat_space),
            ThemeItem("biology", "Biology & Nature", R.string.timeless_theme_biology, false, 0xFF3F8F6B.toInt(), 0xFF5EB38D.toInt(), R.drawable.ic_timeless_cat_biology),
            ThemeItem("climate", "Climate & Energy", R.string.timeless_theme_climate, false, 0xFF2F8B78.toInt(), 0xFF4FB09C.toInt(), R.drawable.ic_timeless_cat_climate),
            ThemeItem("health", "Health & Medicine", R.string.timeless_theme_health, false, 0xFFC05D6B.toInt(), 0xFFDE7B89.toInt(), R.drawable.ic_timeless_cat_health),
            ThemeItem("engineering", "Engineering & Hardware", R.string.timeless_theme_engineering, false, 0xFF6B7888.toInt(), 0xFF8F9DAD.toInt(), R.drawable.ic_timeless_cat_engineering),
            ThemeItem("food", "Food & Travel", R.string.timeless_theme_food, false, 0xFFC47542.toInt(), 0xFFDF915E.toInt(), R.drawable.ic_timeless_cat_food),
            ThemeItem("cities", "Cities & Architecture", R.string.timeless_theme_cities, false, 0xFF8C7258.toInt(), 0xFFB09478.toInt(), R.drawable.ic_timeless_cat_cities),
            ThemeItem("design", "Design & Craft", R.string.timeless_theme_design, false, 0xFF3F878F.toInt(), 0xFF5FAAB2.toInt(), R.drawable.ic_timeless_cat_design),
            ThemeItem("arts", "Arts, Film & Music", R.string.timeless_theme_arts, false, 0xFFA85678.toInt(), 0xFFCA7799.toInt(), R.drawable.ic_timeless_cat_arts),
            ThemeItem("games", "Games & Sports", R.string.timeless_theme_games, false, 0xFF548562.toInt(), 0xFF74A883.toInt(), R.drawable.ic_timeless_cat_games),
            ThemeItem("writing", "Writing & Literature", R.string.timeless_theme_writing, false, 0xFF8B6750.toInt(), 0xFFAF8970.toInt(), R.drawable.ic_timeless_cat_writing),
            ThemeItem("history", "History & Biography", R.string.timeless_theme_history, false, 0xFF9A6B42.toInt(), 0xFFBC8C62.toInt(), R.drawable.ic_timeless_cat_history),
        )

    val STARTER_PILLS: List<String> =
        listOf(
            "AI",
            "Systems",
            "Programming",
            "Biology",
            "Physics",
            "History",
            "Philosophy",
            "Psychology",
            "Design",
            "Writing",
            "Startups",
            "Economics",
            "Deep Dive",
            "Personal Essay",
            "Firsthand",
            "Contrarian",
        )

    val SORT_OPTION_ITEMS: List<OptionItem> =
        listOf(
            OptionItem("for_you", R.string.timeless_sort_for_you),
            OptionItem("top", R.string.timeless_sort_top),
            OptionItem("shuffle", R.string.timeless_sort_shuffle),
            OptionItem("unread", R.string.timeless_sort_unread),
        )

    val READING_TIME_OPTION_ITEMS: List<OptionItem> =
        listOf(
            OptionItem("all", R.string.timeless_time_all),
            OptionItem("short", R.string.timeless_time_short),
            OptionItem("medium", R.string.timeless_time_medium),
            OptionItem("long", R.string.timeless_time_long),
        )

    val SORT_OPTIONS: List<Pair<String, String>> =
        listOf(
            "for_you" to "For You",
            "top" to "Top Saved",
            "shuffle" to "Shuffle",
            "unread" to "Unread",
        )

    val READING_TIME_OPTIONS: List<Pair<String, String>> =
        listOf(
            "all" to "Any",
            "short" to "<5m",
            "medium" to "5–15m",
            "long" to "15m+",
        )

    private val _filters = MutableStateFlow(FilterState())
    val filters: StateFlow<FilterState> = _filters.asStateFlow()

    private val _profile = MutableStateFlow(ProfileState())
    val profile: StateFlow<ProfileState> = _profile.asStateFlow()

    private val _themeCounts = MutableStateFlow<Map<String, Int>>(emptyMap())
    val themeCounts: StateFlow<Map<String, Int>> = _themeCounts.asStateFlow()

    private val themeCountsListeners = CopyOnWriteArraySet<Runnable>()
    private val themesFetchInFlight = AtomicBoolean(false)
    @Volatile
    private var lastThemesFetchMs: Long = 0L
    @Volatile
    internal var nowMsProvider: () -> Long = { System.currentTimeMillis() }
    private const val THEMES_FETCH_THROTTLE_MS = 60_000L

    private val storyMetaCache = ConcurrentHashMap<String, StoryMeta>()
    private val loadedStoryHashes = java.util.Collections.synchronizedList(mutableListOf<String>())
    private val accountGeneration = java.util.concurrent.atomic.AtomicLong(0L)
    private val activeResponseGeneration = ThreadLocal<Long?>()
    private val feedbackSeqCounter = java.util.concurrent.atomic.AtomicLong(0L)
    private val feedbackSeqByHash = ConcurrentHashMap<String, Long>()
    @Volatile
    private var nextScanOffset: Int = 0
    @Volatile
    private var lastHasMore: Boolean = false
    @Volatile
    private var sortInitialized: Boolean = false
    @Volatile
    private var userSelectedSort: Boolean = false
    private val _metaVersion = MutableStateFlow(0)
    val metaVersion: StateFlow<Int> = _metaVersion.asStateFlow()

    fun currentAccountGeneration(): Long = accountGeneration.get()

    fun <T> withStoriesResponseGeneration(
        expectedGeneration: Long,
        block: () -> T,
    ): T {
        val previous = activeResponseGeneration.get()
        activeResponseGeneration.set(expectedGeneration)
        return try {
            block()
        } finally {
            activeResponseGeneration.set(previous)
        }
    }

    /**
     * TimelessReadsState.kt: Clear account-specific recent searches, custom interests, cached
     * story metadata, and pagination cursors when logging out or switching accounts via Login As.
     */
    @JvmStatic
    fun resetForAccountChange() {
        accountGeneration.incrementAndGet()
        val hadThemeCounts = _themeCounts.value.isNotEmpty()
        lastThemesFetchMs = 0L
        themesFetchInFlight.set(false)
        _themeCounts.value = emptyMap()
        clearLoadedHashes()
        storyMetaCache.clear()
        feedbackSeqByHash.clear()
        sortInitialized = false
        userSelectedSort = false
        _filters.value = FilterState()
        _profile.value = ProfileState()
        _metaVersion.value += 1
        if (hadThemeCounts) {
            notifyThemeCountsListeners()
        }
    }

    @JvmStatic
    fun addThemeCountsListener(listener: Runnable) {
        themeCountsListeners.add(listener)
    }

    @JvmStatic
    fun removeThemeCountsListener(listener: Runnable) {
        themeCountsListeners.remove(listener)
    }

    private fun notifyThemeCountsListeners() {
        if (themeCountsListeners.isEmpty()) return
        val dispatch = Runnable {
            for (listener in themeCountsListeners) {
                listener.run()
            }
        }
        val mainLooper = runCatching { Looper.getMainLooper() }.getOrNull()
        if (mainLooper == null || runCatching { Looper.myLooper() == mainLooper }.getOrDefault(false)) {
            dispatch.run()
        } else {
            Handler(mainLooper).post(dispatch)
        }
    }

    @JvmStatic
    fun themeCountForSlug(slug: String?): Int {
        if (slug.isNullOrBlank()) return 0
        return _themeCounts.value[slug] ?: 0
    }

    @JvmStatic
    fun formattedThemeCount(
        slug: String?,
        locale: Locale = Locale.getDefault(),
    ): String? {
        val count = themeCountForSlug(slug)
        if (count <= 0) return null
        return NumberFormat.getIntegerInstance(locale).format(count)
    }

    @JvmStatic
    @ColorRes
    fun themeCountColorRes(theme: PrefConstants.ThemeValue): Int =
        when (theme) {
            PrefConstants.ThemeValue.SEPIA -> R.color.timeless_theme_count_sepia
            PrefConstants.ThemeValue.DARK -> R.color.timeless_theme_count_dark
            PrefConstants.ThemeValue.BLACK -> R.color.timeless_theme_count_black
            else -> R.color.timeless_theme_count_light
        }

    @JvmStatic
    fun requiresPremiumForStorySearch(
        feedSet: FeedSet?,
        hasSubscription: Boolean,
    ): Boolean = !hasSubscription && feedSet?.isTimelessReads != true

    @JvmStatic
    fun canSteerStoryTopics(
        profile: ProfileState,
        prefsIsArchive: Boolean,
    ): Boolean = if (profile.archiveRequired) profile.isArchive else (profile.isArchive || prefsIsArchive)

    @JvmStatic
    fun themeItemForSlug(slug: String?): ThemeItem? {
        if (slug.isNullOrBlank()) return null
        return SIDEBAR_ITEMS.firstOrNull { it.slug == slug }
    }

    /**
     * TimelessReadsState.kt: Build a Tinted Squircle Pill drawable (20dp rounded tile with
     * 15%/20% hue wash, 24%/32% hairline border, and centered Phosphor glyph in full hue)
     * across Light, Sepia, Dark, and Black themes.
     */
    @JvmStatic
    fun buildThemePillDrawable(
        context: Context,
        slug: String?,
        theme: PrefConstants.ThemeValue,
    ): Drawable? {
        val item = themeItemForSlug(slug) ?: return null
        val isDark = theme == PrefConstants.ThemeValue.DARK || theme == PrefConstants.ThemeValue.BLACK
        val baseColor = if (isDark) item.darkAccentArgb else item.accentArgb
        val fillAlpha = if (isDark) 51 else 38 // ~20% dark, ~15% light/sepia
        val borderAlpha = if (isDark) 82 else 61 // ~32% dark, ~24% light/sepia
        val fillColor = Color.argb(fillAlpha, Color.red(baseColor), Color.green(baseColor), Color.blue(baseColor))
        val borderColor = Color.argb(borderAlpha, Color.red(baseColor), Color.green(baseColor), Color.blue(baseColor))

        val sizePx = UIUtils.dp2px(context, 20)
        val strokePx = UIUtils.dp2px(context, 1).coerceAtLeast(1)
        val insetPx = UIUtils.dp2px(context, 4)
        val radiusPx = context.resources.displayMetrics.density * 5.5f

        val bg =
            GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = radiusPx
                setColor(fillColor)
                setStroke(strokePx, borderColor)
                setSize(sizePx, sizePx)
            }
        val glyph =
            AppCompatResources.getDrawable(context, item.iconRes)?.mutate()?.also {
                DrawableCompat.setTint(it, baseColor)
            } ?: return bg

        return LayerDrawable(arrayOf(bg, glyph)).apply {
            setLayerInset(1, insetPx, insetPx, insetPx, insetPx)
        }
    }

    @JvmStatic
    fun themeNameForSlug(slug: String?): String? {
        if (slug.isNullOrBlank()) return null
        return SIDEBAR_ITEMS.firstOrNull { it.slug == slug }?.name
    }

    @JvmStatic
    @StringRes
    fun themeNameResForSlug(slug: String?): Int? {
        if (slug.isNullOrBlank()) return null
        return SIDEBAR_ITEMS.firstOrNull { it.slug == slug }?.nameRes
    }

    @JvmStatic
    fun themeNameForSlug(
        context: Context,
        slug: String?,
    ): String? {
        val resId = themeNameResForSlug(slug) ?: return null
        return context.getString(resId)
    }

    @JvmStatic
    fun isFirstFormatItem(position: Int): Boolean =
        position > 0 && position < SIDEBAR_ITEMS.size &&
            !SIDEBAR_ITEMS[position].isFormat && SIDEBAR_ITEMS[position - 1].isFormat

    @JvmStatic
    @JvmOverloads
    fun initializeForFeedSet(
        themeSlug: String?,
        isArchive: Boolean,
        initialQuery: String? = null,
        preservePagination: Boolean = false,
    ) {
        val normalizedTheme = themeSlug.orEmpty()
        val normalizedQuery = initialQuery?.trim().orEmpty()
        val current = _filters.value
        val defaultSort = if (isArchive) "for_you" else "top"
        val nextSort =
            when {
                !sortInitialized || !userSelectedSort -> defaultSort
                !isArchive && current.sort == "for_you" -> "top"
                else -> current.sort.ifEmpty { defaultSort }
            }
        // TimelessReadsState.kt: Keep loaded exclusion hashes and scan_offset when Activity
        // recreation (e.g., theme change or rotation) restores the same Timeless session so
        // SyncService's surviving page counter does not trip the stateless unread-ranking cap.
        val sameSessionFilters =
            sortInitialized &&
                current.theme == normalizedTheme &&
                current.query == normalizedQuery &&
                current.sort == nextSort
        sortInitialized = true
        if (!preservePagination || !sameSessionFilters) {
            clearLoadedHashes()
        }
        _filters.value =
            current.copy(
                theme = normalizedTheme,
                query = normalizedQuery,
                sort = nextSort,
            )
        if (_profile.value.isArchive != isArchive) {
            _profile.value = _profile.value.copy(isArchive = isArchive)
        }
    }

    @JvmStatic
    fun snapshotFilters(feedSetThemeSlug: String?): FilterState {
        // TimelessReadsState.kt: Always bind theme from the active FeedSet so in-place tablet
        // switches between Timeless themes or root Timeless Reads never send a stale theme slug.
        return _filters.value.copy(theme = feedSetThemeSlug.orEmpty())
    }

    fun setSort(sort: String) {
        clearLoadedHashes()
        sortInitialized = true
        userSelectedSort = true
        _filters.value = _filters.value.copy(sort = sort)
    }

    internal fun resetForTests() {
        resetForAccountChange()
    }

    fun setReadingTime(bucket: String) {
        clearLoadedHashes()
        _filters.value = _filters.value.copy(readingTime = bucket)
    }

    @JvmStatic
    fun setQuery(query: String) {
        val normalized = query.trim()
        if (normalized == _filters.value.query) return
        clearLoadedHashes()
        _filters.value = _filters.value.copy(query = normalized)
    }

    fun toggleTag(tag: String) {
        clearLoadedHashes()
        val next = _filters.value.tags.toMutableList()
        if (next.contains(tag)) next.remove(tag) else next.add(tag)
        _filters.value = _filters.value.copy(tags = next)
    }

    fun clearLoadedHashes() {
        loadedStoryHashes.clear()
        nextScanOffset = 0
        lastHasMore = false
    }

    fun snapshotNextScanOffset(): Int = nextScanOffset

    fun snapshotHasMore(): Boolean = lastHasMore

    fun snapshotLoadedHashes(limit: Int = 200): List<String> =
        synchronized(loadedStoryHashes) {
            loadedStoryHashes.takeLast(limit).toList()
        }

    fun recordLoadedHashes(
        pageNumber: Int,
        hashes: List<String>,
    ) {
        synchronized(loadedStoryHashes) {
            if (pageNumber <= 1) {
                loadedStoryHashes.clear()
            }
            for (hash in hashes) {
                if (hash.isNotBlank() && !loadedStoryHashes.contains(hash)) {
                    loadedStoryHashes.add(hash)
                }
            }
            while (loadedStoryHashes.size > 400) {
                loadedStoryHashes.removeAt(0)
            }
        }
    }

    fun getStoryMeta(storyHash: String?): StoryMeta? = storyHash?.let { storyMetaCache[it] }

    fun setLocalVote(
        storyHash: String,
        vote: Int,
    ) {
        val existing = storyMetaCache[storyHash]
        if (existing != null) {
            storyMetaCache[storyHash] = existing.copy(userVote = vote)
        } else {
            storyMetaCache[storyHash] =
                StoryMeta(
                    storyHash = storyHash,
                    theme = "",
                    themeName = "",
                    readingMinutes = 0,
                    saveCount = 0,
                    hook = "",
                    styleTags = emptyList(),
                    subtopics = emptyList(),
                    userVote = vote,
                )
        }
        _metaVersion.value += 1
    }

    /**
     * Captures per-story timeless metadata and top-level profile/tier fields directly from the raw
     * /timeless/stories JSON response inside StoriesResponseTypeAdapter.kt.
     */
    fun captureFromStoriesResponse(
        root: JsonObject,
        expectedGeneration: Long? = null,
    ) {
        val requiredGen = expectedGeneration ?: activeResponseGeneration.get()
        if (requiredGen != null && accountGeneration.get() != requiredGen) return
        val hasTimelessTopLevel =
            root.has("archive_required") ||
                root.has("profile") ||
                root.has("effective_sort") ||
                root.has("recent_searches")
        val storiesArray = root.getAsJsonArray("stories")
        var updatedMeta = false
        if (storiesArray != null) {
            for (el in storiesArray) {
                if (!el.isJsonObject) continue
                val storyObj = el.asJsonObject
                val hash = storyObj.get("story_hash")?.takeIf { !it.isJsonNull }?.asString ?: continue
                val timelessObj = storyObj.get("timeless")?.takeIf { it.isJsonObject }?.asJsonObject ?: continue
                val saves = timelessObj.optInt("saves_count").let { if (it > 0) it else timelessObj.optInt("save_count") }
                val vote =
                    timelessObj.optInt("vote").let { v ->
                        if (v != 0) v else timelessObj.optInt("user_vote").let { uv -> if (uv != 0) uv else storyObj.optInt("recommendation_feedback") }
                    }
                val meta =
                    StoryMeta(
                        storyHash = hash,
                        theme = timelessObj.optString("theme"),
                        themeName = timelessObj.optString("theme_name"),
                        readingMinutes = timelessObj.optInt("reading_minutes"),
                        saveCount = saves,
                        hook = timelessObj.optString("hook"),
                        styleTags = timelessObj.optStringList("style_tags"),
                        subtopics = timelessObj.optStringList("subtopics"),
                        userVote = vote,
                    )
                storyMetaCache[hash] = meta
                updatedMeta = true
            }
        }
        if (updatedMeta) {
            _metaVersion.value += 1
        }
        captureThemeCounts(root, requiredGen)
        if (hasTimelessTopLevel) {
            nextScanOffset = root.optInt("next_scan_offset").coerceAtLeast(0)
            lastHasMore = root.get("has_more")?.takeIf { !it.isJsonNull }?.asBoolean ?: false
            val profileObj = root.get("profile")?.takeIf { it.isJsonObject }?.asJsonObject
            val isArchive = root.get("is_archive")?.takeIf { !it.isJsonNull }?.asBoolean ?: _profile.value.isArchive
            val archiveRequired = root.get("archive_required")?.takeIf { !it.isJsonNull }?.asBoolean ?: false
            val archiveFeature = root.get("archive_feature")?.takeIf { !it.isJsonNull }?.asString
            val recentSearches = root.optRecentSearchQueries("recent_searches") ?: _profile.value.recentSearches
            _profile.value =
                ProfileState(
                    isArchive = isArchive,
                    archiveRequired = archiveRequired,
                    archiveFeature = archiveFeature,
                    boostedThemes = profileObj?.optStringList("boosted_themes") ?: _profile.value.boostedThemes,
                    mutedThemes = profileObj?.optStringList("muted_themes") ?: _profile.value.mutedThemes,
                    customInterests = profileObj?.optStringList("custom_interests") ?: _profile.value.customInterests,
                    recentSearches = recentSearches,
                )
        }
    }

    /**
     * TimelessReadsState.kt: Parse sidebar theme/format counts from either /timeless/themes
     * (top-level themes + formats arrays) or /timeless/stories (nested themes object).
     */
    fun captureThemeCounts(
        root: JsonObject,
        expectedGeneration: Long? = null,
    ): Boolean {
        val requiredGen = expectedGeneration ?: activeResponseGeneration.get()
        if (requiredGen != null && accountGeneration.get() != requiredGen) return false

        val source =
            root.get("themes")?.takeIf { it.isJsonObject }?.asJsonObject
                ?: root
        val themesArray = source.get("themes")?.takeIf { it.isJsonArray }?.asJsonArray
        val formatsArray = source.get("formats")?.takeIf { it.isJsonArray }?.asJsonArray
        if (themesArray == null && formatsArray == null) return false

        val merged = LinkedHashMap(_themeCounts.value)
        parseThemeCountEntries(themesArray, merged)
        parseThemeCountEntries(formatsArray, merged)
        val immutable = merged.toMap()
        if (immutable != _themeCounts.value) {
            _themeCounts.value = immutable
            notifyThemeCountsListeners()
            return true
        }
        return false
    }

    private fun parseThemeCountEntries(
        array: JsonArray?,
        target: MutableMap<String, Int>,
    ) {
        if (array == null) return
        for (el in array) {
            if (!el.isJsonObject) continue
            val obj = el.asJsonObject
            val slug = obj.optString("slug")
            if (slug.isEmpty()) continue
            val countEl = obj.get("count") ?: continue
            if (countEl.isJsonNull) continue
            val count = runCatching { countEl.asInt }.getOrNull()?.coerceAtLeast(0) ?: continue
            if (count > 0) {
                target[slug] = count
            } else {
                target.remove(slug)
            }
        }
    }

    /**
     * TimelessReadsState.kt: Fetch live sidebar counts from /timeless/themes with an in-flight
     * guard, 60s throttle for non-forced checks, and account-generation check.
     */
    suspend fun fetchThemes(
        networkClient: NetworkClient,
        force: Boolean = false,
    ): Boolean {
        val now = nowMsProvider()
        if (!force &&
            _themeCounts.value.isNotEmpty() &&
            lastThemesFetchMs > 0L &&
            (now - lastThemesFetchMs) < THEMES_FETCH_THROTTLE_MS
        ) {
            return false
        }
        if (!themesFetchInFlight.compareAndSet(false, true)) return false
        val generation = accountGeneration.get()
        return try {
            val response =
                runCatching {
                    networkClient.get(APIConstants.buildUrl(APIConstants.PATH_TIMELESS_THEMES))
                }.getOrNull()
            if (accountGeneration.get() != generation) return false
            val body = response?.responseBody
            val root =
                if (response != null && !response.isError && !body.isNullOrBlank()) {
                    runCatching { JsonParser.parseString(body).takeIf { it.isJsonObject }?.asJsonObject }.getOrNull()
                } else {
                    null
                }
            if (root != null) {
                lastThemesFetchMs = nowMsProvider()
                captureThemeCounts(root, generation)
                true
            } else {
                false
            }
        } finally {
            themesFetchInFlight.set(false)
        }
    }

    @JvmStatic
    fun fetchThemesIfNeeded(
        scope: CoroutineScope,
        networkClient: NetworkClient,
        isStaff: Boolean,
        enabled: Boolean,
        force: Boolean,
    ) {
        if (!isStaff || !enabled) return
        scope.launch(Dispatchers.IO) {
            fetchThemes(networkClient, force = force)
        }
    }

    suspend fun deleteSearchHistory(
        networkClient: NetworkClient,
        query: String? = null,
        clearAll: Boolean = false,
    ): Boolean {
        val trimmed = query?.trim().orEmpty()
        if (!clearAll && trimmed.isEmpty()) return false
        val generation = accountGeneration.get()
        val previous = _profile.value
        val optimistic =
            if (clearAll) {
                emptyList()
            } else {
                previous.recentSearches.filterNot { it.equals(trimmed, ignoreCase = true) }
            }
        _profile.value = previous.copy(recentSearches = optimistic)

        val params =
            ValueMultimap().apply {
                if (clearAll) {
                    put("clear_all", APIConstants.VALUE_TRUE)
                } else {
                    put("query", trimmed)
                }
            }
        val result =
            runCatching {
                networkClient.post(APIConstants.buildUrl(APIConstants.PATH_TIMELESS_SEARCH_HISTORY_DELETE), params)
            }
        if (accountGeneration.get() != generation) return false
        val response = result.getOrNull()
        val body = response?.responseBody
        val root =
            if (response != null && !response.isError && !body.isNullOrBlank()) {
                runCatching { JsonParser.parseString(body).takeIf { it.isJsonObject }?.asJsonObject }.getOrNull()
            } else {
                null
            }
        val code = root?.get("code")?.takeIf { !it.isJsonNull }?.asInt ?: 0
        if (root != null && code >= 0) {
            val serverRecent = root.optRecentSearchQueries("recent_searches") ?: optimistic
            _profile.value = _profile.value.copy(recentSearches = serverRecent)
            return true
        }
        _profile.value = _profile.value.copy(recentSearches = previous.recentSearches)
        return false
    }

    suspend fun sendFeedback(
        networkClient: NetworkClient,
        storyHash: String,
        value: Int,
    ): Boolean {
        val generation = accountGeneration.get()
        val seq = feedbackSeqCounter.incrementAndGet()
        feedbackSeqByHash[storyHash] = seq
        val previousMeta = storyMetaCache[storyHash]
        val previousVote = previousMeta?.userVote ?: 0
        setLocalVote(storyHash, value)
        val optimisticMeta = storyMetaCache[storyHash]
        val params =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
                put("value", value.toString())
            }
        val result =
            runCatching {
                networkClient.post(APIConstants.buildUrl(APIConstants.PATH_TIMELESS_FEEDBACK), params)
            }
        if (accountGeneration.get() != generation) return false
        val response = result.getOrNull()
        val body = response?.responseBody
        val root =
            if (response != null && !response.isError && !body.isNullOrBlank()) {
                runCatching { JsonParser.parseString(body).takeIf { it.isJsonObject }?.asJsonObject }.getOrNull()
            } else {
                null
            }
        val code = root?.get("code")?.takeIf { !it.isJsonNull }?.asInt ?: 0
        if (root != null && code >= 0) {
            return true
        }
        // TimelessReadsState.kt: Restore the prior thumb state on error/offline only if the
        // optimistic StoryMeta instance is still current — if an authoritative stories response
        // arrived while the POST was in flight, preserve its metadata and server vote untouched.
        if (feedbackSeqByHash[storyHash] == seq && storyMetaCache[storyHash] === optimisticMeta) {
            if (previousMeta != null) {
                setLocalVote(storyHash, previousVote)
            } else {
                storyMetaCache.remove(storyHash)
                _metaVersion.value += 1
            }
        }
        return false
    }

    @Volatile
    private var activeReadingTimer: TimelessReadingTimer? = null

    internal fun attachReadingTimer(timer: TimelessReadingTimer) {
        activeReadingTimer = timer
    }

    internal fun detachReadingTimer(timer: TimelessReadingTimer) {
        if (activeReadingTimer === timer) {
            activeReadingTimer = null
        }
    }

    fun recordStorySaved(
        storyHash: String?,
        saved: Boolean,
    ) {
        if (storyHash.isNullOrBlank()) return
        activeReadingTimer?.recordSaved(storyHash, saved)
    }

    fun recordStoryShared(
        storyHash: String?,
        shared: Boolean,
    ) {
        if (storyHash.isNullOrBlank()) return
        activeReadingTimer?.recordShared(storyHash, shared)
    }

    suspend fun sendTelemetry(
        networkClient: NetworkClient,
        storyHash: String,
        dwellMs: Long,
        depth: Float = 0f,
        opened: Boolean = true,
        saved: Boolean = false,
        shared: Boolean = false,
        newlyActed: Boolean = saved || shared,
    ) {
        if (storyHash.isBlank() || (dwellMs < 500L && !newlyActed)) return
        val formattedDepth = String.format(Locale.US, "%.3f", depth.coerceIn(0f, 1f))
        val params =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
                put("dwell_ms", dwellMs.toString())
                put("read_ms", dwellMs.toString())
                put("depth", formattedDepth)
                put("opened", if (opened) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE)
                put("saved", if (saved) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE)
                put("shared", if (shared) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE)
            }
        runCatching {
            networkClient.post(APIConstants.buildUrl(APIConstants.PATH_TIMELESS_TELEMETRY), params)
        }
    }

    suspend fun updateInterest(
        networkClient: NetworkClient,
        action: String,
        label: String,
    ): Boolean {
        val generation = accountGeneration.get()
        val trimmed = label.trim()
        val current = _profile.value
        val boosted = current.boostedThemes.toMutableList()
        val muted = current.mutedThemes.toMutableList()
        val custom = current.customInterests.toMutableList()
        when (action) {
            "boost" -> {
                muted.removeAll { it.equals(trimmed, ignoreCase = true) }
                if (trimmed.isNotEmpty() &&
                    boosted.none { it.equals(trimmed, ignoreCase = true) } &&
                    custom.none { it.equals(trimmed, ignoreCase = true) }
                ) {
                    boosted.add(trimmed)
                }
            }
            "mute" -> {
                boosted.removeAll { it.equals(trimmed, ignoreCase = true) }
                custom.removeAll { it.equals(trimmed, ignoreCase = true) }
                if (trimmed.isNotEmpty() && muted.none { it.equals(trimmed, ignoreCase = true) }) {
                    muted.add(trimmed)
                }
            }
            "remove" -> {
                boosted.removeAll { it.equals(trimmed, ignoreCase = true) }
                muted.removeAll { it.equals(trimmed, ignoreCase = true) }
                custom.removeAll { it.equals(trimmed, ignoreCase = true) }
            }
            "add_custom" -> {
                muted.removeAll { it.equals(trimmed, ignoreCase = true) }
                if (trimmed.isNotEmpty() && custom.none { it.equals(trimmed, ignoreCase = true) }) {
                    custom.add(trimmed)
                }
            }
            "clear" -> {
                boosted.clear()
                muted.clear()
                custom.clear()
            }
        }
        _profile.value =
            current.copy(
                boostedThemes = boosted,
                mutedThemes = muted,
                customInterests = custom,
            )

        val params =
            ValueMultimap().apply {
                when (action) {
                    "boost" -> {
                        put("action", "toggle")
                        put("mode", "boost")
                    }
                    "mute" -> {
                        put("action", "toggle")
                        put("mode", "mute")
                    }
                    "remove" -> {
                        put("action", "remove")
                        put("mode", "mute")
                    }
                    "add_custom" -> {
                        put("action", "toggle")
                        put("mode", "custom")
                    }
                    "clear" -> put("action", "clear")
                    else -> put("action", action)
                }
                if (trimmed.isNotEmpty()) put("label", trimmed)
            }
        val result =
            runCatching {
                networkClient.post(APIConstants.buildUrl(APIConstants.PATH_TIMELESS_INTERESTS), params)
            }
        if (accountGeneration.get() != generation) return false
        val response = result.getOrNull()
        val body = response?.responseBody
        val root =
            if (response != null && !response.isError && !body.isNullOrBlank()) {
                runCatching { JsonParser.parseString(body).takeIf { it.isJsonObject }?.asJsonObject }.getOrNull()
            } else {
                null
            }
        val code = root?.get("code")?.takeIf { !it.isJsonNull }?.asInt ?: 0
        val archiveRequired = root?.get("archive_required")?.takeIf { !it.isJsonNull }?.asBoolean ?: false
        if (root != null && code >= 0 && !archiveRequired && root.get("profile")?.isJsonObject == true) {
            applyProfilePayload(root)
            return true
        }
        // TimelessReadsState.kt: Restore prior topic pills whenever the server rejects or fails the
        // steering mutation (e.g. non-Archive code -1 / archive_required) instead of leaving stale UI.
        _profile.value =
            current.copy(
                isArchive =
                    root?.get("is_archive")?.takeIf { !it.isJsonNull }?.asBoolean
                        ?: if (archiveRequired) false else current.isArchive,
                archiveRequired = if (archiveRequired) true else current.archiveRequired,
                archiveFeature =
                    root?.get("archive_feature")?.takeIf { !it.isJsonNull }?.asString ?: current.archiveFeature,
            )
        return false
    }

    private fun applyProfilePayload(root: JsonObject) {
        val profileObj = root.get("profile")?.takeIf { it.isJsonObject }?.asJsonObject ?: return
        val current = _profile.value
        _profile.value =
            current.copy(
                isArchive = root.get("is_archive")?.takeIf { !it.isJsonNull }?.asBoolean ?: current.isArchive,
                archiveRequired = root.get("archive_required")?.takeIf { !it.isJsonNull }?.asBoolean ?: current.archiveRequired,
                archiveFeature = root.get("archive_feature")?.takeIf { !it.isJsonNull }?.asString ?: current.archiveFeature,
                boostedThemes = profileObj.optStringList("boosted_themes"),
                mutedThemes = profileObj.optStringList("muted_themes"),
                customInterests = profileObj.optStringList("custom_interests"),
            )
    }

    private fun JsonObject.optString(key: String): String =
        get(key)?.takeIf { !it.isJsonNull }?.asString ?: ""

    private fun JsonObject.optInt(key: String): Int =
        get(key)?.takeIf { !it.isJsonNull }?.let { runCatching { it.asInt }.getOrDefault(0) } ?: 0

    private fun JsonObject.optStringList(key: String): List<String> {
        val arr = get(key)?.takeIf { it.isJsonArray }?.asJsonArray ?: return emptyList()
        return arr.mapNotNull { el -> if (el.isJsonNull) null else runCatching { el.asString }.getOrNull() }
    }

    private fun JsonObject.optRecentSearchQueries(key: String): List<String>? {
        val arr = get(key)?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        val seen = LinkedHashSet<String>()
        val result = mutableListOf<String>()
        for (el in arr) {
            if (el.isJsonNull) continue
            val query =
                when {
                    el.isJsonObject -> el.asJsonObject.optString("query").trim()
                    el.isJsonPrimitive -> runCatching { el.asString.trim() }.getOrDefault("")
                    else -> ""
                }
            if (query.isNotEmpty() && seen.add(query.lowercase(Locale.US))) {
                result.add(query)
            }
        }
        return result
    }
}

/**
 * TimelessReadsState.kt: Accumulates active foreground dwell time, max scroll depth, and save/share
 * state for the currently open Timeless essay across temporary Android onPause/onResume cycles so
 * backgrounding excludes away time without emitting a premature bounce before the reader finishes.
 */
class TimelessReadingTimer {
    data class CompletedRead(
        val storyHash: String,
        val elapsedMs: Long,
        val maxDepth: Float,
        val saved: Boolean = false,
        val shared: Boolean = false,
        val newlyActed: Boolean = false,
    )

    data class Snapshot(
        val storyHash: String,
        val accumulatedMs: Long,
        val maxDepth: Float,
        val startedSaved: Boolean = false,
        val startedShared: Boolean = false,
        val saved: Boolean = false,
        val shared: Boolean = false,
        val baselineHydrated: Boolean = true,
    )

    private var storyHash: String? = null
    private var activeStartedMs: Long = 0L
    private var accumulatedMs: Long = 0L
    private var maxDepth: Float = 0f
    private var startedSaved: Boolean = false
    private var startedShared: Boolean = false
    private var saved: Boolean = false
    private var shared: Boolean = false
    private var baselineHydrated: Boolean = false
    private var hasExplicitSavedUpdate: Boolean = false
    private var hasExplicitSharedUpdate: Boolean = false

    @Synchronized
    fun start(
        hash: String,
        nowMs: Long,
        initialSaved: Boolean? = null,
        initialShared: Boolean? = null,
    ) {
        storyHash = hash
        activeStartedMs = nowMs
        accumulatedMs = 0L
        maxDepth = 0f
        hasExplicitSavedUpdate = false
        hasExplicitSharedUpdate = false
        if (initialSaved != null && initialShared != null) {
            baselineHydrated = true
            startedSaved = initialSaved
            startedShared = initialShared
            saved = initialSaved
            shared = initialShared
        } else {
            baselineHydrated = false
            startedSaved = false
            startedShared = false
            saved = false
            shared = false
        }
    }

    @Synchronized
    fun isTracking(hash: String?): Boolean = !hash.isNullOrBlank() && storyHash == hash

    @Synchronized
    fun hydrateBaseline(
        hash: String,
        initialSaved: Boolean,
        initialShared: Boolean,
    ) {
        if (storyHash != hash || baselineHydrated) return
        baselineHydrated = true
        if (!hasExplicitSavedUpdate) {
            startedSaved = initialSaved
            saved = initialSaved
        }
        if (!hasExplicitSharedUpdate) {
            startedShared = initialShared
            shared = initialShared
        }
    }

    @Synchronized
    fun syncObservedState(
        hash: String,
        observedSaved: Boolean,
        observedShared: Boolean,
    ) {
        if (storyHash != hash) return
        if (!baselineHydrated) {
            hydrateBaseline(hash, observedSaved, observedShared)
            return
        }
        if (!hasExplicitSavedUpdate && observedSaved) {
            saved = true
        }
        if (!hasExplicitSharedUpdate && observedShared) {
            shared = true
        }
    }

    @Synchronized
    fun recordSaved(
        hash: String,
        isSaved: Boolean,
    ) {
        if (storyHash != hash) return
        hasExplicitSavedUpdate = true
        saved = isSaved
    }

    @Synchronized
    fun recordShared(
        hash: String,
        isShared: Boolean,
    ) {
        if (storyHash != hash) return
        hasExplicitSharedUpdate = true
        shared = isShared
    }

    @Synchronized
    fun restore(
        hash: String,
        savedAccumulatedMs: Long,
        savedMaxDepth: Float,
        nowMs: Long,
        savedStartedSaved: Boolean = false,
        savedStartedShared: Boolean = false,
        savedCurrentSaved: Boolean = savedStartedSaved,
        savedCurrentShared: Boolean = savedStartedShared,
        savedBaselineHydrated: Boolean = true,
    ) {
        storyHash = hash
        accumulatedMs = savedAccumulatedMs.coerceAtLeast(0L)
        maxDepth = savedMaxDepth.coerceIn(0f, 1f)
        activeStartedMs = nowMs
        startedSaved = savedStartedSaved
        startedShared = savedStartedShared
        saved = savedCurrentSaved
        shared = savedCurrentShared
        baselineHydrated = savedBaselineHydrated
        hasExplicitSavedUpdate = savedCurrentSaved != savedStartedSaved
        hasExplicitSharedUpdate = savedCurrentShared != savedStartedShared
    }

    @Synchronized
    fun snapshot(nowMs: Long): Snapshot? {
        val hash = storyHash?.takeIf { it.isNotBlank() } ?: return null
        val pending =
            if (activeStartedMs > 0L) (nowMs - activeStartedMs).coerceAtLeast(0L) else 0L
        return Snapshot(
            storyHash = hash,
            accumulatedMs = accumulatedMs + pending,
            maxDepth = maxDepth,
            startedSaved = startedSaved,
            startedShared = startedShared,
            saved = saved,
            shared = shared,
            baselineHydrated = baselineHydrated,
        )
    }

    @Synchronized
    fun recordDepth(depth: Float) {
        if (storyHash.isNullOrBlank()) return
        val clamped = depth.coerceIn(0f, 1f)
        if (clamped > maxDepth) {
            maxDepth = clamped
        }
    }

    @Synchronized
    fun pause(nowMs: Long) {
        if (activeStartedMs > 0L) {
            accumulatedMs += (nowMs - activeStartedMs).coerceAtLeast(0L)
            activeStartedMs = 0L
        }
    }

    @Synchronized
    fun resume(nowMs: Long) {
        if (!storyHash.isNullOrBlank() && activeStartedMs <= 0L) {
            activeStartedMs = nowMs
        }
    }

    @Synchronized
    fun finish(
        nowMs: Long,
        minDwellMs: Long = 800L,
    ): CompletedRead? {
        val hash = storyHash ?: return null
        pause(nowMs)
        val totalMs = accumulatedMs
        val depth = maxDepth
        val finalSaved = saved
        val finalShared = shared
        val newlyActed = (finalSaved && !startedSaved) || (finalShared && !startedShared)
        storyHash = null
        activeStartedMs = 0L
        accumulatedMs = 0L
        maxDepth = 0f
        startedSaved = false
        startedShared = false
        saved = false
        shared = false
        baselineHydrated = false
        hasExplicitSavedUpdate = false
        hasExplicitSharedUpdate = false
        return if (totalMs >= minDwellMs || newlyActed) {
            CompletedRead(
                storyHash = hash,
                elapsedMs = totalMs,
                maxDepth = depth,
                saved = finalSaved,
                shared = finalShared,
                newlyActed = newlyActed,
            )
        } else {
            null
        }
    }

    companion object {
        fun shouldFlushOnDestroy(
            isChangingConfigurations: Boolean,
            isRecreating: Boolean,
        ): Boolean = !isChangingConfigurations && !isRecreating
    }
}
