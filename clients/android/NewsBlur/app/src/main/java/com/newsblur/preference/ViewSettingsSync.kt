package com.newsblur.preference

import com.newsblur.network.UserApi
import com.newsblur.util.FeedSet
import com.newsblur.util.Log
import com.newsblur.util.NBScope
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.StoryListStyle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * ViewSettingsSync.kt sends per-feed/folder layout and style overrides to /profile/set_view_setting
 * and /profile/clear_view_setting in the background so Android stays synced with Web and iOS.
 */
@Singleton
class ViewSettingsSync
    @Inject
    constructor(
        private val prefsRepo: PrefsRepo,
        private val userApi: UserApi,
    ) : ReaderAppearance.StyleOverrideSync {
        fun saveLayoutOverride(
            fs: FeedSet,
            style: StoryListStyle,
        ) {
            val feedId = prefsRepo.viewSettingsKey(fs) ?: return
            prefsRepo.markViewSettingsLocalWrite()
            if (!prefsRepo.shouldSaveMobileLayout(feedId, style)) return
            val layoutParam = style.canonical().parameterValue
            prefsRepo.recordCachedServerLayout(feedId, layoutParam)
            postInBackground {
                userApi.setViewSetting(feedId, mapOf("feed_layout_setting" to layoutParam))
            }
        }

        fun clearLayoutOverride(fs: FeedSet) {
            val feedId = prefsRepo.viewSettingsKey(fs) ?: return
            prefsRepo.markViewSettingsLocalWrite()
            postInBackground {
                // ViewSettingsSync.kt uses layout_feed for single-feed clears so older production
                // servers that ignore feed_id do not wipe layout overrides across all feeds.
                userApi.clearViewSetting("layout_feed", feedId)
            }
        }

        override fun onSaveStyleOverride(
            feedId: String,
            area: ReaderAppearanceArea,
            styleName: String,
            variantId: String,
        ) {
            val params = stylePostParams(area, styleName, variantId) ?: return
            prefsRepo.markViewSettingsLocalWrite()
            postInBackground {
                userApi.setViewSetting(feedId, params)
            }
        }

        override fun onClearStyleOverride(
            feedId: String,
            area: ReaderAppearanceArea,
        ) {
            val type = clearViewSettingType(area) ?: return
            prefsRepo.markViewSettingsLocalWrite()
            postInBackground {
                userApi.clearViewSetting(type, feedId)
            }
        }

        private fun postInBackground(block: suspend () -> Boolean) {
            prefsRepo.beginRemoteViewSettingsWrite()
            NBScope.launch {
                try {
                    val saved =
                        try {
                            withContext(Dispatchers.IO) { block() }
                        } catch (error: IOException) {
                            Log.w(ViewSettingsSync::class.java.name, "View setting sync failed: ${error.message}")
                            false
                        }
                    if (!saved) {
                        Log.w(ViewSettingsSync::class.java.name, "Server did not accept view_setting update")
                    }
                } finally {
                    prefsRepo.endRemoteViewSettingsWrite()
                }
            }
        }

        companion object {
            fun stylePostParams(
                area: ReaderAppearanceArea,
                styleName: String,
                variantId: String,
            ): Map<String, String>? =
                when (area) {
                    ReaderAppearanceArea.TITLES ->
                        mapOf(
                            "feed_style_titles_setting" to styleName,
                            "feed_style_titles_variant_setting" to variantId,
                        )
                    ReaderAppearanceArea.MAGAZINE ->
                        mapOf(
                            "feed_style_magazine_setting" to styleName,
                            "feed_style_magazine_variant_setting" to variantId,
                        )
                    ReaderAppearanceArea.GRID ->
                        mapOf(
                            "feed_style_grid_setting" to styleName,
                            "feed_style_grid_variant_setting" to variantId,
                        )
                    ReaderAppearanceArea.DETAIL ->
                        mapOf(
                            "feed_style_detail_setting" to styleName,
                            "feed_style_detail_variant_setting" to variantId,
                        )
                    ReaderAppearanceArea.FEEDS -> null
                }

            fun clearViewSettingType(area: ReaderAppearanceArea): String? =
                when (area) {
                    ReaderAppearanceArea.TITLES -> "style_titles"
                    ReaderAppearanceArea.MAGAZINE -> "style_magazine"
                    ReaderAppearanceArea.GRID -> "style_grid"
                    ReaderAppearanceArea.DETAIL -> "style_detail"
                    ReaderAppearanceArea.FEEDS -> null
                }
        }
    }
