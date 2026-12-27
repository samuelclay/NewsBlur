package com.newsblur.preference

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Bitmap.CompressFormat
import android.graphics.BitmapFactory
import android.net.ConnectivityManager
import android.os.Build
import android.util.Log
import androidx.annotation.WorkerThread
import androidx.core.content.FileProvider
import androidx.core.content.edit
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.newsblur.BuildConfig
import com.newsblur.NbApplication
import com.newsblur.activity.LoginActivity
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.UserDetails
import com.newsblur.listen.ListenManager
import com.newsblur.network.APIConstants
import com.newsblur.network.FolderPath
import com.newsblur.network.domain.AiCredits
import com.newsblur.network.domain.CreditsEnvelope
import com.newsblur.push.NotificationDevice
import com.newsblur.push.PushMessaging
import com.newsblur.relevance.RelevanceRules
import com.newsblur.service.SubscriptionSyncService
import com.newsblur.team.TeamPlanViewer
import com.newsblur.team.TeamState
import com.newsblur.realtime.RealtimeUpdates
import com.newsblur.service.SyncService
import com.newsblur.service.SyncServiceState
import com.newsblur.util.AppConstants
import com.newsblur.util.DefaultBrowser
import com.newsblur.util.DefaultFeedView
import com.newsblur.util.FeedListOrder
import com.newsblur.util.FeedOrderFilter
import com.newsblur.util.FeedSet
import com.newsblur.util.FolderViewFilter
import com.newsblur.util.Font
import com.newsblur.util.GestureAction
import com.newsblur.util.LanguageSettings
import com.newsblur.util.ListOrderFilter
import com.newsblur.util.TimelessReadsState
import com.newsblur.util.MarkAllReadConfirmation
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.NotificationUtils
import com.newsblur.util.PrefConstants
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReadFilter
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StateFilter
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryOrder
import com.newsblur.util.ThemeAppearance
import com.newsblur.util.ThemeMode
import com.newsblur.util.ThumbnailStyle
import com.newsblur.util.VolumeKeyNavigation
import com.newsblur.util.WidgetBackground
import com.newsblur.widget.TeamWidgetSelection
import com.newsblur.widget.WidgetUtils.disableWidgetUpdate
import com.newsblur.widget.WidgetUtils.hasActiveAppWidgets
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.net.URL
import java.util.Date
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

class PrefsRepo(
    private val prefs: SharedPreferences,
    private val syncServiceState: SyncServiceState,
) {
    fun saveCustomServer(customServer: String?) {
        if (customServer == null) return
        if (customServer.isEmpty()) return
        prefs.edit { putString(PrefConstants.PREF_CUSTOM_SERVER, customServer) }
    }

    fun getCustomSever(): String? = prefs.getString(PrefConstants.PREF_CUSTOM_SERVER, null)

    fun clearCustomServer() {
        prefs.edit { remove(PrefConstants.PREF_CUSTOM_SERVER) }
    }

// PrefsRepo.kt scopes setup completion to the account and server, while keeping last-used authentication after logout.
    fun completeOnboarding() {
        prefs.edit { putBoolean("onboarding_complete_${getCustomServer()}_${getUserName()}", true) }
    }

    fun hasCompletedOnboarding() = prefs.getBoolean("onboarding_complete_${getCustomServer()}_${getUserName()}", false)

    fun lastAuthProvider(): String? = prefs.getString("last_auth_provider", null)

    fun saveLastAuthProvider(provider: String) {
        prefs.edit { putString("last_auth_provider", provider) }
    }

    fun saveLogin(
        userName: String,
        cookie: String?,
    ) {
        prefs.edit {
            putString(PrefConstants.PREF_COOKIE, cookie)
            putString(PrefConstants.PREF_UNIQUE_LOGIN, userName + "_" + System.currentTimeMillis())
        }
    }

    fun checkForUpgrade(context: Context): Boolean {
        val version = NbApplication.getVersion(context)
        if (version == null) {
            Log.wtf(PrefsRepo::class.java.name, "could not determine app version")
            return false
        }
        if (AppConstants.VERBOSE_LOG) Log.i(PrefsRepo::class.java.name, "launching version: $version")

        val oldVersion = prefs.getString(AppConstants.LAST_APP_VERSION, null)
        if ((oldVersion == null) || (oldVersion != version)) {
            com.newsblur.util.Log
                .i(PrefsRepo::class.java.name, "detected new version of app:$version")
            return true
        }
        return false
    }

    fun updateVersion(appVersion: String?) {
        prefs.edit {
            // store the current version
            putString(AppConstants.LAST_APP_VERSION, appVersion)
            // also make sure we auto-trigger an update, since all data are now gone
            putLong(AppConstants.LAST_SYNC_TIME, 0L)
            putLong(AppConstants.LAST_UNREAD_SYNC_TIME, 0L)
        }
    }

    fun createFeedbackLink(context: Context): String {
        val s = StringBuilder(AppConstants.FEEDBACK_URL)
        s.append("<give us some feedback!>%0A%0A%0A")
        val info = getDebugInfo(context)
        s.append(info.replace("\n", "%0A"))
        return s.toString()
    }

    fun sendLogEmail(context: Context) {
        val debugInfo =
            """
            Tell us a bit about your problem:
            
            
            
            ${getDebugInfo(context)}
            """.trimIndent()
        com.newsblur.util.Log
            .i(
                PrefsRepo::class.java.name,
                "creating Android log email for ${NbApplication.getVersion(context)} (${BuildConfig.VERSION_CODE})",
            )
        val f =
            com.newsblur.util.Log
                .getLogfile() ?: return
        val localPath = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", f)
        val i = Intent(Intent.ACTION_SEND)
        i.type = "*/*"
        i.putExtra(Intent.EXTRA_EMAIL, arrayOf("android@newsblur.com"))
        i.putExtra(Intent.EXTRA_SUBJECT, "Android logs (" + getUserName() + ")")
        i.putExtra(Intent.EXTRA_TEXT, debugInfo)
        i.putExtra(Intent.EXTRA_STREAM, localPath)
        if (i.resolveActivity(context.packageManager) != null) {
            context.startActivity(i)
        }
    }

    private fun getDebugInfo(context: Context): String {
        val s = StringBuilder()
        s.append("app version: ").append(NbApplication.getVersion(context)).append(" (${BuildConfig.VERSION_CODE})")
        s.append("\n")
        s
            .append("android version: ")
            .append(Build.VERSION.RELEASE)
            .append(" (")
            .append(Build.DISPLAY)
            .append(")")
        s.append("\n")
        s
            .append("device: ")
            .append(Build.MANUFACTURER)
            .append(" ")
            .append(Build.MODEL)
            .append(" (")
            .append(Build.BOARD)
            .append(")")
        s.append("\n")
        s.append("username: ").append(getUserName())
        s.append("\n")
        s.append("server: ").append(if (APIConstants.isCustomServer()) "custom" else "default")
        s.append("\n")
        s.append("pending actions: ").append(syncServiceState.getPendingInfo())
        s.append("\n")
        s.append("premium: ")
        if (getIsPremium()) {
            s.append("yes")
        } else {
            s.append("no")
        }
        s.append("\n")
        s.append("prefetch: ").append(if (isOfflineEnabled()) "yes" else "no")
        s.append("\n")
        s.append("notifications: ").append(if (isEnableNotifications()) "yes" else "no")
        s.append("\n")
        s.append("keep read: ").append(if (isKeepOldStories()) "yes" else "no")
        s.append("\n")
        s.append("thumbs: ").append(if (isShowThumbnails()) "yes" else "no")
        s.append("\n")
        return s.toString()
    }

    fun logout(
        context: Context,
        dbHelper: BlurDatabaseHelper,
    ) {
        // NotificationDevice.kt forgets this install as the account signing out, so it is built before the login goes.
        NotificationDevice.from(context).forgetOnSignOut()

        // PrefsRepo.kt stops Listen first so the signed-out account's story stops playing and its notification goes.
        ListenManager.from(context).stopForAccountChange()
        RealtimeUpdates.from(context).stopForAccountChange()
        TimelessReadsState.resetForAccountChange()
        SyncService.stop(context)
        syncServiceState.clearState()

        // cancel scheduled subscription sync service
        SubscriptionSyncService.cancel(context)

        NotificationUtils.clear(context)

        // PrefsRepo.kt forgets this device's push token so the signed-out account's stories stop arriving here.
        PushMessaging.forgetDevice(context)

        // PrefsRepo.kt retains only onboarding history across logout, never account data or credentials.
        val onboardingHistory = prefs.all.filterKeys { it == "last_auth_provider" || it.startsWith("onboarding_complete_") }
        prefs.edit {
            clear()
            onboardingHistory.forEach { (key, value) ->
                if (value is String) putString(key, value)
                if (value is Boolean) putBoolean(key, value)
            }
        }
        markViewSettingsLocalWrite()
        ReaderAppearance.clearActiveScopeSilent()
        LanguageSettings.select(context, "auto")

        // wipe the local DB
        dbHelper.dropAndRecreateTables()
        // Only now may realtime subscribe again: nothing of the previous account is left to subscribe with.
        RealtimeUpdates.from(context).accountChangeComplete()

        // disable widget
        disableWidgetUpdate(context)

        // reset custom server
        APIConstants.unsetCustomServer()

        // prompt for a new login
        val i = Intent(context, LoginActivity::class.java)
        i.flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        context.startActivity(i)
    }

    fun clearPrefsAndDbForLoginAs(
        context: Context,
        dbHelper: BlurDatabaseHelper,
    ) {
        // The previous account's story mustn't keep playing, or report its listening, as the new one.
        ListenManager.from(context).stopForAccountChange()
        RealtimeUpdates.from(context).stopForAccountChange()
        TimelessReadsState.resetForAccountChange()
        // wipe the prefs store except for the cookie and login keys since we need to
        // authenticate further API calls
        val keys: MutableSet<String> = HashSet(prefs.all.keys)
        keys.remove(PrefConstants.PREF_COOKIE)
        keys.remove(PrefConstants.PREF_UNIQUE_LOGIN)
        keys.remove(PrefConstants.PREF_CUSTOM_SERVER)
        prefs.edit(commit = true) {
            for (key in keys) {
                remove(key)
            }
        }
        markViewSettingsLocalWrite()
        ReaderAppearance.clearActiveScopeSilent()

        // wipe the local DB
        dbHelper.dropAndRecreateTables()
        RealtimeUpdates.from(context).accountChangeComplete()
    }

    /**
     * Retrieves the current unique login key. This key will be unique for each
     * login. If this login key doesn't match the login key you have then assume
     * the user is logged out
     */
    fun getUniqueLoginKey(): String? = prefs.getString(PrefConstants.PREF_UNIQUE_LOGIN, null)

    fun getCustomServer(): String? = prefs.getString(PrefConstants.PREF_CUSTOM_SERVER, null)

    fun saveUserDetails(
        context: Context,
        profile: UserDetails,
    ) {
        prefs.edit {
            putInt(PrefConstants.USER_AVERAGE_STORIES_PER_MONTH, profile.averageStoriesPerMonth)
            putString(PrefConstants.USER_BIO, profile.bio)
            putString(PrefConstants.USER_FEED_ADDRESS, profile.feedAddress)
            putString(PrefConstants.USER_FEED_TITLE, profile.feedTitle)
            putInt(PrefConstants.USER_FOLLOWER_COUNT, profile.followerCount)
            putInt(PrefConstants.USER_FOLLOWING_COUNT, profile.followingCount)
            putString(PrefConstants.USER_ID, profile.userId)
            putString(PrefConstants.USER_LOCATION, profile.location)
            putString(PrefConstants.USER_PHOTO_SERVICE, profile.photoService)
            putString(PrefConstants.USER_PHOTO_URL, profile.photoUrl)
            putInt(PrefConstants.USER_SHARED_STORIES_COUNT, profile.sharedStoriesCount)
            putInt(PrefConstants.USER_STORIES_LAST_MONTH, profile.storiesLastMonth)
            putInt(PrefConstants.USER_SUBSCRIBER_COUNT, profile.subscriptionCount)
            putString(PrefConstants.USER_USERNAME, profile.username)
            putString(PrefConstants.USER_WEBSITE, profile.website)
        }
        saveUserImage(context, profile.photoUrl)
    }

    fun getUserId(): String? = prefs.getString(PrefConstants.USER_ID, null)

    fun getUserName(): String? = prefs.getString(PrefConstants.USER_USERNAME, null)

    // PrefsRepo.kt: whether the last feed list described a team that TeamStateStore.kt kept in the database, so an
    // account on no team never reads the database for one. Cleared with every preference on logout.
    fun hasStoredTeamState(): Boolean = prefs.getBoolean(PrefConstants.TEAM_STATE_STORED, false)

    fun setHasStoredTeamState(stored: Boolean) {
        prefs.edit { putBoolean(PrefConstants.TEAM_STATE_STORED, stored) }
    }

    // PrefsRepo.kt: the team plan this account is on, the rates team plans are sold at and where they are managed on
    // the web (TeamBilling.kt TeamPlanViewer), from the last feed list, for the premium screen's "For teams" row and
    // the team dialog's links to the web. Cleared with every preference on logout.
    fun getTeamPlanViewer(): TeamPlanViewer = TeamPlanViewer.parse(prefs.getString(PrefConstants.TEAM_PLAN_VIEWER, null))

    fun setTeamPlanViewer(viewer: TeamPlanViewer) {
        prefs.edit { putString(PrefConstants.TEAM_PLAN_VIEWER, viewer.toJson()) }
    }

    fun getUserDetails(): UserDetails =
        UserDetails().apply {
            averageStoriesPerMonth = prefs.getInt(PrefConstants.USER_AVERAGE_STORIES_PER_MONTH, 0)
            bio = prefs.getString(PrefConstants.USER_BIO, null)
            feedAddress = prefs.getString(PrefConstants.USER_FEED_ADDRESS, null)
            feedTitle = prefs.getString(PrefConstants.USER_FEED_TITLE, null)
            followerCount = prefs.getInt(PrefConstants.USER_FOLLOWER_COUNT, 0)
            followingCount = prefs.getInt(PrefConstants.USER_FOLLOWING_COUNT, 0)
            id = prefs.getString(PrefConstants.USER_ID, null)
            location = prefs.getString(PrefConstants.USER_LOCATION, null)
            photoService = prefs.getString(PrefConstants.USER_PHOTO_SERVICE, null)
            photoUrl = prefs.getString(PrefConstants.USER_PHOTO_URL, null)
            sharedStoriesCount = prefs.getInt(PrefConstants.USER_SHARED_STORIES_COUNT, 0)
            storiesLastMonth = prefs.getInt(PrefConstants.USER_STORIES_LAST_MONTH, 0)
            subscriptionCount = prefs.getInt(PrefConstants.USER_SUBSCRIBER_COUNT, 0)
            username = prefs.getString(PrefConstants.USER_USERNAME, null)
            website = prefs.getString(PrefConstants.USER_WEBSITE, null)
        }

    private fun saveUserImage(
        context: Context,
        pictureUrl: String,
    ) {
        val bitmap: Bitmap
        try {
            val url = URL(pictureUrl)
            val connection = url.openConnection()
            connection.useCaches = true
            bitmap = BitmapFactory.decodeStream(connection.content as InputStream)

            val file = context.cacheDir
            val imageFile = File(file.path + "/userProfilePicture")
            bitmap.compress(CompressFormat.PNG, 100, FileOutputStream(imageFile))
        } catch (e: Exception) {
            // this can fail for a huge number of reasons, from storage problems to
            // missing image codecs. if it fails, a placeholder will be used
            Log.e(PrefsRepo::class.java.name, "couldn't save user profile image", e)
        }
    }

    @WorkerThread
    fun getUserImage(context: Context): Bitmap? = BitmapFactory.decodeFile(context.cacheDir.path + "/userProfilePicture")

    /**
     * Check to see if it has been sufficiently long since the last sync of the feed/folder
     * data to justify automatically syncing again.
     */
    fun isTimeToAutoSync(): Boolean {
        val lastTime = getLastSyncTime()
        return ((lastTime + AppConstants.AUTO_SYNC_TIME_MILLIS) < (Date()).time)
    }

    /** When SyncService.kt last loaded the feed list with counts. */
    fun getLastSyncTime(): Long = prefs.getLong(AppConstants.LAST_SYNC_TIME, 1L)

    /**
     * Make note that a sync of the feed/folder list has been completed, so we can track
     * how long it has been until another is needed.
     */
    fun updateLastSyncTime() {
        prefs.edit {
            putLong(AppConstants.LAST_SYNC_TIME, (Date()).time)
            // A feed/folder list sync also starts the unread story download.
            putLong(AppConstants.LAST_UNREAD_SYNC_TIME, (Date()).time)
        }
    }

    /** Whether the unread story download for offline reading is due, on the same schedule as the feed list sync. */
    fun isTimeToSyncUnreads(): Boolean {
        val lastTime = prefs.getLong(AppConstants.LAST_UNREAD_SYNC_TIME, 1L)
        return lastTime + AppConstants.AUTO_SYNC_TIME_MILLIS < Date().time
    }

    fun updateLastUnreadSyncTime() {
        prefs.edit { putLong(AppConstants.LAST_UNREAD_SYNC_TIME, (Date()).time) }
    }

    private fun getLastVacuumTime(): Long = prefs.getLong(PrefConstants.LAST_VACUUM_TIME, 1L)

    fun isTimeToVacuum(): Boolean {
        val lastTime = getLastVacuumTime()
        val now = (Date()).time
        return ((lastTime + AppConstants.VACUUM_TIME_MILLIS) < now)
    }

    fun updateLastVacuumTime() {
        prefs.edit { putLong(PrefConstants.LAST_VACUUM_TIME, (Date()).time) }
    }

    fun isTimeToCleanup(): Boolean {
        val lastTime = prefs.getLong(PrefConstants.LAST_CLEANUP_TIME, 1L)
        val nowTime = (Date()).time
        return (lastTime + AppConstants.CLEANUP_TIME_MILLIS) < nowTime
    }

    fun updateLastCleanupTime() {
        prefs.edit { putLong(PrefConstants.LAST_CLEANUP_TIME, (Date()).time) }
    }

    fun getStoryOrderForFeed(feedId: String): StoryOrder =
        StoryOrder.valueOf(
            prefs.getString(PrefConstants.FEED_STORY_ORDER_PREFIX + feedId, getDefaultStoryOrder(prefs).toString())!!,
        )

    fun getStoryOrderForFolder(folderName: String): StoryOrder =
        StoryOrder.valueOf(
            prefs.getString(PrefConstants.FOLDER_STORY_ORDER_PREFIX + folderName, getDefaultStoryOrder(prefs).toString())!!,
        )

    fun getReadFilterForFeed(feedId: String): ReadFilter =
        ReadFilter.valueOf(
            prefs.getString(PrefConstants.FEED_READ_FILTER_PREFIX + feedId, getDefaultReadFilter(prefs).toString())!!,
        )

    fun getReadFilterForFolder(folderName: String): ReadFilter =
        ReadFilter.valueOf(
            prefs.getString(PrefConstants.FOLDER_READ_FILTER_PREFIX + folderName, getDefaultReadFilter(prefs).toString())!!,
        )

    private fun setStoryOrderForFolder(
        folderName: String,
        newValue: StoryOrder,
    ) {
        prefs.edit { putString(PrefConstants.FOLDER_STORY_ORDER_PREFIX + folderName, newValue.toString()) }
    }

    private fun setStoryOrderForFeed(
        feedId: String,
        newValue: StoryOrder,
    ) {
        prefs.edit { putString(PrefConstants.FEED_STORY_ORDER_PREFIX + feedId, newValue.toString()) }
    }

    private fun setReadFilterForFolder(
        folderName: String,
        newValue: ReadFilter,
    ) {
        prefs.edit { putString(PrefConstants.FOLDER_READ_FILTER_PREFIX + folderName, newValue.toString()) }
    }

    private fun setReadFilterForFeed(
        feedId: String,
        newValue: ReadFilter,
    ) {
        prefs.edit { putString(PrefConstants.FEED_READ_FILTER_PREFIX + feedId, newValue.toString()) }
    }

    fun isStoryToolbarAtBottom(): Boolean = prefs.getString(PrefConstants.STORY_TOOLBAR_POSITION, "bottom") != "top"

    // PrefsRepo.kt migrates legacy GRID_C / GRID_M / GRID_F values into GRID and seeds sg_cols once if unset.
    private fun resolveStoryListStyle(raw: String?): StoryListStyle {
        val parsed = StoryListStyle.safeValueOf(raw)
        val legacyCols = parsed.legacyGridColumns()
        if (legacyCols != null) {
            if (prefs.getString("sg_cols", null).isNullOrEmpty()) {
                prefs.edit { putString("sg_cols", legacyCols) }
            }
            return StoryListStyle.GRID
        }
        return parsed.canonical()
    }

    fun getDefaultStoryListStyle(): StoryListStyle =
        resolveStoryListStyle(
            prefs.getString(PrefConstants.PREFERENCE_DEFAULT_STORY_LIST_STYLE, StoryListStyle.LIST.toString()),
        )

    fun setDefaultStoryListStyle(style: StoryListStyle) {
        prefs.edit { putString(PrefConstants.PREFERENCE_DEFAULT_STORY_LIST_STYLE, style.canonical().toString()) }
    }

    fun getStoryListStyleForFeed(feedId: String): StoryListStyle {
        val raw =
            prefs.getString(PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + feedId, null)
                ?: return getDefaultStoryListStyle()
        return resolveStoryListStyle(raw)
    }

    fun getStoryListStyleForFolder(folderName: String): StoryListStyle {
        val direct = prefs.getString(PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + folderName, null)
        if (direct != null) return resolveStoryListStyle(direct)
        val serverName = FolderPath.serverName(folderName)
        if (serverName.isNotEmpty() && serverName != folderName) {
            val serverRaw = prefs.getString(PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + serverName, null)
            if (serverRaw != null) return resolveStoryListStyle(serverRaw)
        }
        return getDefaultStoryListStyle()
    }

    private fun setStoryListStyleForFolder(
        folderName: String,
        newValue: StoryListStyle,
    ) {
        val canonical = newValue.canonical().toString()
        val serverName = FolderPath.serverName(folderName)
        prefs.edit {
            putString(PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + folderName, canonical)
            if (serverName.isNotEmpty() && serverName != folderName) {
                remove(PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + serverName)
            }
        }
    }

    private fun setStoryListStyleForFeed(
        feedId: String,
        newValue: StoryListStyle,
    ) {
        prefs.edit { putString(PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + feedId, newValue.canonical().toString()) }
    }

    /** Canonical server view_settings key matching Web (assetmodel.js) and iOS identically. */
    fun viewSettingsKey(fs: FeedSet?): String? = Companion.viewSettingsKey(fs)

    private fun storyListStylePrefKey(fs: FeedSet): String? =
        when {
            fs.singleFeed != null -> PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + fs.singleFeed
            fs.multipleFeeds != null && fs.folderName != null -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + fs.folderName
            fs.isAllNormal -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.ALL_STORIES_FOLDER_NAME
            fs.isAllSocial -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME
            fs.singleSocialFeed != null ->
                PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + fs.singleSocialFeed.key.removePrefix(APIConstants.VALUE_PREFIX_SOCIAL)
            fs.multipleSocialFeeds != null -> null
            fs.isAllRead -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.READ_STORIES_FOLDER_NAME
            fs.isAllSaved -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.SAVED_STORIES_FOLDER_NAME
            fs.singleSavedTag != null ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.SAVED_STORIES_FOLDER_NAME + ":" + fs.singleSavedTag
            fs.isGlobalShared -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME
            fs.isInfrequent -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.INFREQUENT_FOLDER_NAME
            fs.isTrending -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + fs.trendingPreferenceName
            fs.isDailyBriefing -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.DAILY_BRIEFING_FOLDER_NAME
            else -> null
        }

    fun hasStoryListStyleOverride(fs: FeedSet): Boolean {
        val key = storyListStylePrefKey(fs) ?: return false
        val hasStoredKey =
            prefs.contains(key) ||
                (
                    fs.multipleFeeds != null &&
                        fs.folderName != null &&
                        FolderPath.serverName(fs.folderName).let { serverName ->
                            serverName.isNotEmpty() &&
                                serverName != fs.folderName &&
                                prefs.contains(PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + serverName)
                        }
                )
        if (!hasStoredKey) return false
        return getStoryListStyle(fs) != getDefaultStoryListStyle()
    }

    fun clearStoryListStyleOverride(fs: FeedSet) {
        val key = storyListStylePrefKey(fs)
        val altFolderKey =
            if (fs.multipleFeeds != null && fs.folderName != null) {
                val serverName = FolderPath.serverName(fs.folderName)
                if (serverName.isNotEmpty() && serverName != fs.folderName) {
                    PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + serverName
                } else {
                    null
                }
            } else {
                null
            }
        prefs.edit {
            if (key != null) remove(key)
            if (altFolderKey != null) remove(altFolderKey)
        }
        viewSettingsKey(fs)?.let { removeCachedViewSettingField(it, "l") }
        markViewSettingsLocalWrite()
    }

    fun cachedServerLayout(feedId: String): String? {
        val obj = readCachedViewSettings()
        val entry = obj.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject ?: return null
        return entry.get("l")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
    }

    /**
     * PrefsRepo.kt mirrors Web's mobile_utils.should_save_mobile_layout: only POST
     * feed_layout_setting="list" when the cached server layout was "magazine" or "grid"
     * so an Android phone never clobbers a desktop "split" or "full" layout.
     */
    fun shouldSaveMobileLayout(
        feedId: String,
        newStyle: StoryListStyle,
    ): Boolean {
        val canonical = newStyle.canonical()
        if (canonical == StoryListStyle.MAGAZINE || canonical == StoryListStyle.GRID) return true
        val cached = cachedServerLayout(feedId)
        return cached == "magazine" || cached == "grid"
    }

    fun recordCachedServerLayout(
        feedId: String,
        layout: String,
    ) {
        val obj = readCachedViewSettings()
        val entry = obj.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
        entry.addProperty("l", layout)
        obj.add(feedId, entry)
        prefs.edit { putString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, obj.toString()) }
        markViewSettingsLocalWrite()
    }

    private fun removeCachedViewSettingField(
        feedId: String,
        field: String,
    ) {
        val obj = readCachedViewSettings()
        val entry = obj.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject ?: return
        if (!entry.has(field)) return
        entry.remove(field)
        if (entry.size() == 0) {
            obj.remove(feedId)
        } else {
            obj.add(feedId, entry)
        }
        prefs.edit { putString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, obj.toString()) }
    }

    private fun readCachedViewSettings(): JsonObject {
        val raw = prefs.getString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, null)
        if (raw.isNullOrEmpty()) return JsonObject()
        return try {
            JsonParser.parseString(raw).takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
        } catch (_: RuntimeException) {
            JsonObject()
        }
    }

    fun currentViewSettingsGeneration(): Long = viewSettingsWriteGeneration.get()

    fun markViewSettingsLocalWrite() {
        viewSettingsWriteGeneration.incrementAndGet()
    }

    internal fun beginRemoteViewSettingsWrite() {
        inFlightRemoteViewSettingsWrites.incrementAndGet()
    }

    internal fun endRemoteViewSettingsWrite() {
        inFlightRemoteViewSettingsWrites.updateAndGet { current -> (current - 1).coerceAtLeast(0) }
    }

    /**
     * PrefsRepo.kt adopts per-feed/folder layout ("l") and style overrides from /reader/feeds
     * user_profile.view_settings into SharedPreferences without clobbering in-flight local edits.
     */
    fun syncViewSettings(
        viewSettings: JsonObject?,
        expectedGeneration: Long? = null,
    ): Boolean {
        if (viewSettings == null) return false
        if (expectedGeneration != null && expectedGeneration != viewSettingsWriteGeneration.get()) {
            return false
        }
        if (inFlightRemoteViewSettingsWrites.get() > 0) {
            return false
        }
        val previousLayouts = parseSyncedLayouts(prefs.getString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, null))
        val sanitized = JsonObject()
        val nextLayouts = mutableMapOf<String, StoryListStyle>()
        viewSettings.entrySet().forEach { (feedId, element) ->
            if (!element.isJsonObject) return@forEach
            val entryObj = element.asJsonObject
            sanitized.add(feedId, entryObj)
            val layoutRaw =
                entryObj
                    .get("l")
                    ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
                    ?.asString
            if (!layoutRaw.isNullOrEmpty()) {
                nextLayouts[feedId] = serverLayoutToStoryListStyle(layoutRaw)
            }
        }
        prefs.edit {
            putString(PrefConstants.PREFERENCE_VIEW_SETTINGS_JSON, sanitized.toString())
            nextLayouts.forEach { (feedId, style) ->
                canonicalFeedIdToStoryListStylePrefKey(feedId)?.let { prefKey ->
                    putString(prefKey, style.canonical().toString())
                }
            }
            // Clear previously synced layout overrides removed on another device.
            previousLayouts.keys.forEach { feedId ->
                if (feedId !in nextLayouts) {
                    canonicalFeedIdToStoryListStylePrefKey(feedId)?.let { prefKey ->
                        remove(prefKey)
                    }
                }
            }
        }
        return true
    }

    private fun parseSyncedLayouts(raw: String?): Map<String, String> {
        if (raw.isNullOrEmpty()) return emptyMap()
        val root =
            try {
                JsonParser.parseString(raw).takeIf { it.isJsonObject }?.asJsonObject
            } catch (_: RuntimeException) {
                null
            } ?: return emptyMap()
        val result = mutableMapOf<String, String>()
        root.entrySet().forEach { (feedId, element) ->
            if (!element.isJsonObject) return@forEach
            val layout =
                element.asJsonObject
                    .get("l")
                    ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
                    ?.asString
            if (!layout.isNullOrEmpty()) {
                result[feedId] = layout
            }
        }
        return result
    }

    private fun serverLayoutToStoryListStyle(layout: String): StoryListStyle =
        when (layout.trim().lowercase()) {
            "magazine" -> StoryListStyle.MAGAZINE
            "grid" -> StoryListStyle.GRID
            else -> StoryListStyle.LIST
        }

    private fun canonicalFeedIdToStoryListStylePrefKey(feedId: String): String? =
        when {
            feedId.isEmpty() -> null
            feedId == "river:" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.ALL_STORIES_FOLDER_NAME
            feedId == "river:infrequent" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.INFREQUENT_FOLDER_NAME
            feedId == "river:blurblogs" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME
            feedId == "river:global" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME
            feedId == "river:daily-briefing" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.DAILY_BRIEFING_FOLDER_NAME
            feedId == "read" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.READ_STORIES_FOLDER_NAME
            feedId == "starred" -> PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.SAVED_STORIES_FOLDER_NAME
            feedId.startsWith("starred:") ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX +
                    PrefConstants.SAVED_STORIES_FOLDER_NAME +
                    ":" +
                    feedId.removePrefix("starred:")
            feedId == "trending:${FeedSet.TRENDING_WELL_READ}" ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.WIDELY_READ_STORIES_FOLDER_NAME
            feedId == "trending:${FeedSet.TRENDING_LONG_READS}" ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.LONG_READS_FOLDER_NAME
            feedId == "trending:${FeedSet.TRENDING_GOOD_READS}" ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + PrefConstants.GOOD_READS_FOLDER_NAME
            feedId.startsWith(APIConstants.VALUE_PREFIX_SOCIAL) ->
                PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + feedId.removePrefix(APIConstants.VALUE_PREFIX_SOCIAL)
            feedId.startsWith("river:") ->
                PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + feedId.removePrefix("river:")
            else -> PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + feedId
        }

    private fun getDefaultStoryOrder(prefs: SharedPreferences): StoryOrder =
        StoryOrder.valueOf(
            prefs.getString(PrefConstants.DEFAULT_STORY_ORDER, StoryOrder.NEWEST.toString())!!,
        )

    fun getDefaultStoryOrder(): StoryOrder = getDefaultStoryOrder(prefs)

    private fun getDefaultReadFilter(prefs: SharedPreferences): ReadFilter =
        ReadFilter.valueOf(
            prefs.getString(PrefConstants.DEFAULT_READ_FILTER, ReadFilter.ALL.toString())!!,
        )

    fun isEnableRowGlobalShared() = prefs.getBoolean(PrefConstants.ENABLE_ROW_GLOBAL_SHARED, true)

    fun isEnableRowInfrequent() = prefs.getBoolean(PrefConstants.ENABLE_ROW_INFREQUENT_STORIES, true)

    fun isEnableRowDailyBriefing() = prefs.getBoolean(PrefConstants.ENABLE_ROW_DAILY_BRIEFING, true)

    fun isEnableRowWidelyReadStories() = prefs.getBoolean(PrefConstants.ENABLE_ROW_WIDELY_READ_STORIES, true)

    fun isEnableRowLongReads() = prefs.getBoolean(PrefConstants.ENABLE_ROW_LONG_READS, true)

    fun isEnableRowGoodReads() = prefs.getBoolean(PrefConstants.ENABLE_ROW_GOOD_READS, true)

    fun isEnableRowTimelessReads() = prefs.getBoolean(PrefConstants.ENABLE_ROW_TIMELESS_READS, true)

    fun isShowTimelessReads() = getIsStaff() && isEnableRowTimelessReads()

    fun showPublicComments() = prefs.getBoolean(PrefConstants.SHOW_PUBLIC_COMMENTS, true)

    fun isReaderControlsAlwaysVisible() = prefs.getBoolean(PrefConstants.READER_CONTROLS_ALWAYS_VISIBLE, false)

    fun getReadingTextSize() = prefs.getFloat(PrefConstants.PREFERENCE_TEXT_SIZE, 1.0f)

    fun setReadingTextSize(size: Float) {
        prefs.edit { putFloat(PrefConstants.PREFERENCE_TEXT_SIZE, size) }
    }

    fun getListTextSize() = prefs.getFloat(PrefConstants.PREFERENCE_LIST_TEXT_SIZE, 1.0f)

    fun setListTextSize(size: Float) {
        prefs.edit { putFloat(PrefConstants.PREFERENCE_LIST_TEXT_SIZE, size) }
    }

    fun getInfrequentCutoff() = prefs.getInt(PrefConstants.PREFERENCE_INFREQUENT_CUTOFF, 30)

    fun setInfrequentCutoff(newValue: Int) {
        prefs.edit { putInt(PrefConstants.PREFERENCE_INFREQUENT_CUTOFF, newValue) }
    }

    fun getDefaultViewModeForFeed(feedId: String?): DefaultFeedView {
        if (feedId == null || feedId == "0") return DefaultFeedView.STORY
        return DefaultFeedView.valueOf(
            prefs.getString(PrefConstants.FEED_DEFAULT_FEED_VIEW_PREFIX + feedId, DefaultFeedView.STORY.toString())!!,
        )
    }

    fun setDefaultViewModeForFeed(
        feedId: String?,
        newValue: DefaultFeedView,
    ) {
        if (feedId == null || feedId == "0") return
        prefs.edit { putString(PrefConstants.FEED_DEFAULT_FEED_VIEW_PREFIX + feedId, newValue.toString()) }
    }

    /**
     * The order a list is asked for and shown in. A saved Relevance counts only for an account with relevance on a list
     * that offers it (relevance/RelevanceRules.kt activeOrder); otherwise the list is Newest first and the saved order
     * stays as it is.
     */
    fun getStoryOrder(fs: FeedSet): StoryOrder =
        RelevanceRules.activeOrder(savedStoryOrder(fs), RelevanceRules.hasPlan(this), RelevanceRules.offers(fs))

    private fun savedStoryOrder(fs: FeedSet): StoryOrder {
        if (fs.isAllNormal) {
            return getStoryOrderForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME)
        } else if (fs.singleFeed != null) {
            return getStoryOrderForFeed(fs.singleFeed)
        } else if (fs.multipleFeeds != null) {
            return getStoryOrderForFolder(fs.folderName)
        } else if (fs.isAllSocial) {
            return getStoryOrderForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME)
        } else if (fs.singleSocialFeed != null) {
            return getStoryOrderForFeed(fs.singleSocialFeed.key)
        } else if (fs.multipleSocialFeeds != null) {
            throw IllegalArgumentException("requests for multiple social feeds not supported")
        } else if (fs.isAllRead) {
            // dummy value, not really used
            return StoryOrder.NEWEST
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            return getStoryOrderForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME)
        } else if (fs.singleSavedTag != null) {
            return getStoryOrderForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME)
        } else if (fs.isGlobalShared) {
            return StoryOrder.NEWEST
        } else if (fs.isInfrequent) {
            return getStoryOrderForFolder(PrefConstants.INFREQUENT_FOLDER_NAME)
        } else if (fs.isTrending) {
            return getStoryOrderForFolder(fs.trendingPreferenceName)
        } else if (fs.isDailyBriefing) {
            return getStoryOrderForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME)
        } else {
            throw IllegalArgumentException("unknown type of feed set")
        }
    }

    fun updateStoryOrder(
        fs: FeedSet,
        newOrder: StoryOrder,
    ) {
        if (fs.isAllNormal) {
            setStoryOrderForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME, newOrder)
        } else if (fs.singleFeed != null) {
            setStoryOrderForFeed(fs.singleFeed, newOrder)
        } else if (fs.multipleFeeds != null) {
            setStoryOrderForFolder(fs.folderName, newOrder)
        } else if (fs.isAllSocial) {
            setStoryOrderForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME, newOrder)
        } else if (fs.singleSocialFeed != null) {
            setStoryOrderForFeed(fs.singleSocialFeed.key, newOrder)
        } else if (fs.multipleSocialFeeds != null) {
            throw IllegalArgumentException("multiple social feeds not supported")
        } else if (fs.isAllRead) {
            throw IllegalArgumentException("AllRead FeedSet type has fixed ordering")
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            setStoryOrderForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME, newOrder)
        } else if (fs.singleSavedTag != null) {
            setStoryOrderForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME, newOrder)
        } else if (fs.isTrending) {
            setStoryOrderForFolder(fs.trendingPreferenceName, newOrder)
        } else if (!fs.isGlobalShared) {
            throw IllegalArgumentException("GlobalShared FeedSet type has fixed ordering")
        } else if (fs.isInfrequent) {
            setStoryOrderForFolder(PrefConstants.INFREQUENT_FOLDER_NAME, newOrder)
        } else if (fs.isDailyBriefing) {
            setStoryOrderForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME, newOrder)
        } else {
            throw IllegalArgumentException("unknown type of feed set")
        }
    }

    fun getReadFilter(fs: FeedSet): ReadFilter {
        if (fs.isAllNormal) {
            return getReadFilterForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME)
        } else if (fs.singleFeed != null) {
            return getReadFilterForFeed(fs.singleFeed)
        } else if (fs.multipleFeeds != null) {
            return getReadFilterForFolder(fs.folderName)
        } else if (fs.isAllSocial) {
            return getReadFilterForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME)
        } else if (fs.singleSocialFeed != null) {
            return getReadFilterForFeed(fs.singleSocialFeed.key)
        } else if (fs.multipleSocialFeeds != null) {
            throw IllegalArgumentException("requests for multiple social feeds not supported")
        } else if (fs.isAllRead) {
            // it would make no sense to look for read stories in unread-only
            return ReadFilter.ALL
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            // saved stories view doesn't track read status
            return ReadFilter.ALL
        } else if (fs.singleSavedTag != null) {
            // saved stories view doesn't track read status
            return ReadFilter.ALL
        } else if (fs.isGlobalShared) {
            return getReadFilterForFolder(PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME)
        } else if (fs.isInfrequent) {
            return getReadFilterForFolder(PrefConstants.INFREQUENT_FOLDER_NAME)
        } else if (fs.isTrending) {
            return getReadFilterForFolder(fs.trendingPreferenceName)
        } else if (fs.isDailyBriefing) {
            return getReadFilterForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME)
        }
        throw IllegalArgumentException("unknown type of feed set")
    }

    fun updateReadFilter(
        fs: FeedSet,
        newFilter: ReadFilter,
    ) {
        if (fs.isAllNormal) {
            setReadFilterForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME, newFilter)
        } else if (fs.singleFeed != null) {
            setReadFilterForFeed(fs.singleFeed, newFilter)
        } else if (fs.multipleFeeds != null) {
            setReadFilterForFolder(fs.folderName, newFilter)
        } else if (fs.isAllSocial) {
            setReadFilterForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME, newFilter)
        } else if (fs.singleSocialFeed != null) {
            setReadFilterForFeed(fs.singleSocialFeed.key, newFilter)
        } else if (fs.multipleSocialFeeds != null) {
            setReadFilterForFolder(fs.folderName, newFilter)
        } else if (fs.isAllRead) {
            throw IllegalArgumentException("read filter not applicable to this type of feedset")
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            throw IllegalArgumentException("read filter not applicable to this type of feedset")
        } else if (fs.getSingleSavedTag() != null) {
            throw IllegalArgumentException("read filter not applicable to this type of feedset")
        } else if (fs.isGlobalShared) {
            setReadFilterForFolder(PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME, newFilter)
        } else if (fs.isInfrequent) {
            setReadFilterForFolder(PrefConstants.INFREQUENT_FOLDER_NAME, newFilter)
        } else if (fs.isTrending) {
            setReadFilterForFolder(fs.trendingPreferenceName, newFilter)
        } else if (fs.isDailyBriefing) {
            setReadFilterForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME, newFilter)
        } else {
            throw IllegalArgumentException("unknown type of feed set")
        }
    }

    fun getStoryListStyle(fs: FeedSet): StoryListStyle {
        if (fs.singleFeed != null) {
            return getStoryListStyleForFeed(fs.singleFeed)
        } else if (fs.multipleFeeds != null && fs.folderName != null) {
            return getStoryListStyleForFolder(fs.folderName)
        } else if (fs.isAllNormal) {
            return getStoryListStyleForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME)
        } else if (fs.isAllSocial) {
            return getStoryListStyleForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME)
        } else if (fs.singleSocialFeed != null) {
            return getStoryListStyleForFeed(fs.singleSocialFeed.key.removePrefix(APIConstants.VALUE_PREFIX_SOCIAL))
        } else if (fs.multipleSocialFeeds != null) {
            throw IllegalArgumentException("requests for multiple social feeds not supported")
        } else if (fs.isAllRead) {
            return getStoryListStyleForFolder(PrefConstants.READ_STORIES_FOLDER_NAME)
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            return getStoryListStyleForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME)
        } else if (fs.singleSavedTag != null) {
            return getStoryListStyleForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME + ":" + fs.singleSavedTag)
        } else if (fs.isGlobalShared) {
            return getStoryListStyleForFolder(PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME)
        } else if (fs.isInfrequent) {
            return getStoryListStyleForFolder(PrefConstants.INFREQUENT_FOLDER_NAME)
        } else if (fs.isTrending) {
            return getStoryListStyleForFolder(fs.trendingPreferenceName)
        } else if (fs.isDailyBriefing) {
            return getStoryListStyleForFolder(PrefConstants.DAILY_BRIEFING_FOLDER_NAME)
        } else {
            throw IllegalArgumentException("unknown type of feed set")
        }
    }

    fun updateStoryListStyle(
        fs: FeedSet,
        newListStyle: StoryListStyle,
    ) {
        if (fs.singleFeed != null) {
            setStoryListStyleForFeed(fs.singleFeed, newListStyle)
        } else if (fs.multipleFeeds != null && fs.folderName != null) {
            setStoryListStyleForFolder(fs.folderName, newListStyle)
        } else if (fs.isAllNormal) {
            setStoryListStyleForFolder(PrefConstants.ALL_STORIES_FOLDER_NAME, newListStyle)
        } else if (fs.isAllSocial) {
            setStoryListStyleForFolder(PrefConstants.ALL_SHARED_STORIES_FOLDER_NAME, newListStyle)
        } else if (fs.singleSocialFeed != null) {
            setStoryListStyleForFeed(fs.singleSocialFeed.key.removePrefix(APIConstants.VALUE_PREFIX_SOCIAL), newListStyle)
        } else if (fs.multipleSocialFeeds != null) {
            throw IllegalArgumentException("multiple social feeds not supported")
        } else if (fs.isAllRead) {
            setStoryListStyleForFolder(PrefConstants.READ_STORIES_FOLDER_NAME, newListStyle)
        } else if (fs.isAllSaved || fs.isAllHighlights) {
            setStoryListStyleForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME, newListStyle)
        } else if (fs.singleSavedTag != null) {
            setStoryListStyleForFolder(PrefConstants.SAVED_STORIES_FOLDER_NAME + ":" + fs.singleSavedTag, newListStyle)
        } else if (fs.isGlobalShared) {
            setStoryListStyleForFolder(PrefConstants.GLOBAL_SHARED_STORIES_FOLDER_NAME, newListStyle)
        } else if (fs.isInfrequent) {
            setStoryListStyleForFolder(PrefConstants.INFREQUENT_FOLDER_NAME, newListStyle)
        } else if (fs.isTrending) {
            setStoryListStyleForFolder(fs.trendingPreferenceName, newListStyle)
        } else if (fs.isDailyBriefing) {
            setStoryListStyleForFolder(PrefConstants.DAILY_BRIEFING_FOLDER_NAME, newListStyle)
        } else {
            throw IllegalArgumentException("unknown type of feed set")
        }
    }

    fun getStoryContentPreviewStyle(): StoryContentPreviewStyle =
        StoryContentPreviewStyle.valueOf(
            prefs.getString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, StoryContentPreviewStyle.MEDIUM.toString())!!,
        )

    fun setStoryContentPreviewStyle(value: StoryContentPreviewStyle) {
        prefs.edit { putString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, value.name) }
    }

    private fun isShowThumbnails() = getThumbnailStyle() != ThumbnailStyle.OFF

    fun setThumbnailStyle(value: ThumbnailStyle) {
        prefs.edit { putString(PrefConstants.STORIES_THUMBNAIL_STYLE, value.name) }
    }

    fun getThumbnailStyle(): ThumbnailStyle =
        ThumbnailStyle.valueOf(
            prefs.getString(PrefConstants.STORIES_THUMBNAIL_STYLE, ThumbnailStyle.RIGHT_LARGE.name)!!,
        )

    fun isAutoOpenFirstUnread() = prefs.getBoolean(PrefConstants.STORIES_AUTO_OPEN_FIRST, false)

    fun isReaderFullscreenEnabled() = prefs.getBoolean(PrefConstants.READER_FULLSCREEN, false)

    fun isStoryListFullscreenEnabled() = prefs.getBoolean(PrefConstants.STORY_LIST_FULLSCREEN, false)

    fun getStoryListSplitRatio() = prefs.getFloat(PrefConstants.STORY_LIST_SPLIT_RATIO, 0.4f)

    fun setStoryListSplitRatio(ratio: Float) {
        prefs.edit { putFloat(PrefConstants.STORY_LIST_SPLIT_RATIO, ratio) }
    }

    fun getFeedListWidthRatio() = prefs.getFloat(PrefConstants.FEED_LIST_WIDTH_RATIO, 0.4f)

    fun setFeedListWidthRatio(ratio: Float) {
        prefs.edit { putFloat(PrefConstants.FEED_LIST_WIDTH_RATIO, ratio) }
    }

    fun setStoryListFullscreenEnabled(enabled: Boolean) {
        prefs.edit { putBoolean(PrefConstants.STORY_LIST_FULLSCREEN, enabled) }
    }

    fun isFeedListFullscreenEnabled() = prefs.getBoolean(PrefConstants.FEED_LIST_FULLSCREEN, false)

    fun setFeedListFullscreenEnabled(enabled: Boolean) {
        prefs.edit { putBoolean(PrefConstants.FEED_LIST_FULLSCREEN, enabled) }
    }

    fun setReaderFullscreenEnabled(enabled: Boolean) {
        prefs.edit { putBoolean(PrefConstants.READER_FULLSCREEN, enabled) }
    }

    @JvmOverloads
    fun isMarkReadOnFeedScroll(fs: FeedSet? = null) = getMarkStoryReadBehavior(fs) == MarkStoryReadBehavior.ON_SCROLL

    @JvmOverloads
    fun setMarkReadOnScroll(
        value: Boolean,
        fs: FeedSet? = null,
    ) {
        setMarkStoryReadBehavior(if (value) MarkStoryReadBehavior.ON_SCROLL else MarkStoryReadBehavior.IMMEDIATELY, fs)
    }

    fun isOfflineEnabled() = prefs.getBoolean(PrefConstants.ENABLE_OFFLINE, false)

    fun isImagePrefetchEnabled() = prefs.getBoolean(PrefConstants.ENABLE_IMAGE_PREFETCH, false)

    /**
     * Compares the user's setting for when background data use is allowed against the
     * current network status and sees if it is okay to sync.
     */
    fun isBackgroundNetworkAllowed(context: Context): Boolean {
        val mode = prefs.getString(PrefConstants.NETWORK_SELECT, PrefConstants.NETWORK_SELECT_NOMONONME)!!

        val connMgr = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val activeInfo = connMgr.activeNetworkInfo

        // if we aren't even online, there is no way bg data will work
        if ((activeInfo == null) || (!activeInfo.isConnected)) return false

        // if user restricted use of mobile nets, make sure we aren't on one
        val type = activeInfo.type
        if (mode == PrefConstants.NETWORK_SELECT_NOMO) {
            if (!((type == ConnectivityManager.TYPE_WIFI) || (type == ConnectivityManager.TYPE_ETHERNET))) {
                return false
            }
        } else if (mode == PrefConstants.NETWORK_SELECT_NOMONONME) {
            if (!((type == ConnectivityManager.TYPE_WIFI) || (type == ConnectivityManager.TYPE_ETHERNET))) {
                return false
            }
            if (connMgr.isActiveNetworkMetered) {
                return false
            }
        }

        return true
    }

    fun isKeepOldStories() = prefs.getBoolean(PrefConstants.KEEP_OLD_STORIES, false)

    /** Whether the open list offers stories that arrive while it's open, in NewStoriesPill.kt. On for every device by default. */
    fun isNewStoriesPillEnabled() = prefs.getBoolean(PrefConstants.SHOW_NEW_STORIES, true)

    fun getMaxCachedAgeMillis(): Long {
        val `val` = prefs.getString(PrefConstants.CACHE_AGE_SELECT, PrefConstants.CACHE_AGE_SELECT_30D)!!
        if (`val` == PrefConstants.CACHE_AGE_SELECT_2D) return PrefConstants.CACHE_AGE_VALUE_2D
        if (`val` == PrefConstants.CACHE_AGE_SELECT_7D) return PrefConstants.CACHE_AGE_VALUE_7D
        if (`val` == PrefConstants.CACHE_AGE_SELECT_14D) return PrefConstants.CACHE_AGE_VALUE_14D
        if (`val` == PrefConstants.CACHE_AGE_SELECT_30D) return PrefConstants.CACHE_AGE_VALUE_30D
        return PrefConstants.CACHE_AGE_VALUE_30D
    }

    fun getFeedListOrder(): FeedListOrder =
        FeedListOrder.valueOf(
            prefs.getString(PrefConstants.FEED_LIST_ORDER, FeedListOrder.ALPHABETICAL.toString())!!,
        )

    fun getSelectedTheme(): ThemeValue {
        val value = prefs.getString(PrefConstants.THEME, ThemeValue.AUTO.name)!!
        // check for legacy hard-coded values. this can go away once installs of v152 or earlier are minimized
        if (value == "light") {
            setSelectedTheme(ThemeValue.LIGHT)
            return ThemeValue.LIGHT
        }
        if (value == "dark") {
            setSelectedTheme(ThemeValue.DARK)
            return ThemeValue.DARK
        }
        return ThemeValue.valueOf(value)
    }

    fun setSelectedTheme(value: ThemeValue) {
        // PrefsRepo.kt saves the theme and its remembered variant in one edit, so a theme listener never
        // sees the new theme beside the old variant.
        prefs.edit {
            putString(PrefConstants.THEME, value.name)
            // Track the most recently used light/dark variant for Auto mode
            when (value) {
                ThemeValue.LIGHT, ThemeValue.SEPIA -> putString(PrefConstants.THEME_LIGHT_VARIANT, value.name)
                ThemeValue.DARK, ThemeValue.BLACK -> putString(PrefConstants.THEME_DARK_VARIANT, value.name)
                ThemeValue.AUTO -> {} // no variant to track
            }
        }
    }

    /** PrefsRepo.kt reads the Light appearance row's choice: LIGHT (Normal) unless the reader picked SEPIA (Warm). */
    fun getThemeLightVariant(): ThemeValue =
        if (prefs.getString(PrefConstants.THEME_LIGHT_VARIANT, null) == ThemeValue.SEPIA.name) ThemeValue.SEPIA else ThemeValue.LIGHT

    /** PrefsRepo.kt reads the Dark appearance row's choice: DARK (Gray), Android's default, unless the reader picked BLACK. */
    fun getThemeDarkVariant(): ThemeValue =
        if (prefs.getString(PrefConstants.THEME_DARK_VARIANT, null) == ThemeValue.BLACK.name) ThemeValue.BLACK else ThemeValue.DARK

    /** PrefsRepo.kt applies Settings' Theme row: Light and Dark return to the variant last used on that side. */
    fun setThemeMode(mode: ThemeMode) {
        setSelectedTheme(ThemeAppearance.themeFor(mode, getThemeLightVariant(), getThemeDarkVariant()))
    }

    /**
     * PrefsRepo.kt applies Settings' Light and Dark appearance rows. A variant for the side on screen switches to it; one for the
     * other side, or chosen in Auto, is only remembered for when that side shows.
     */
    fun setThemeVariant(variant: ThemeValue) {
        val selected = getSelectedTheme()
        if (selected != ThemeValue.AUTO && ThemeAppearance.mode(selected) == ThemeAppearance.mode(variant)) {
            setSelectedTheme(variant)
            return
        }
        when (ThemeAppearance.mode(variant)) {
            ThemeMode.LIGHT -> prefs.edit { putString(PrefConstants.THEME_LIGHT_VARIANT, variant.name) }
            ThemeMode.DARK -> prefs.edit { putString(PrefConstants.THEME_DARK_VARIANT, variant.name) }
            ThemeMode.AUTO -> {}
        }
    }

    fun isThemeGestureEnabled() = prefs.getBoolean(PrefConstants.THEME_GESTURE, true)

    /** PrefsRepo.kt picks the theme a two-finger swipe (ThemeSwipeGesture.kt) switches to, or null when Settings turned it off. */
    fun themeAfterSwipe(
        showing: ThemeValue,
        fingersMovedDown: Boolean,
    ): ThemeValue? {
        if (!isThemeGestureEnabled()) return null
        return ThemeAppearance.afterSwipe(getSelectedTheme(), showing, getThemeLightVariant(), getThemeDarkVariant(), fingersMovedDown)
    }

    /**
     * Returns the effective theme, resolving [ThemeValue.AUTO] to the user's
     * preferred light variant (LIGHT or SEPIA) or dark variant (DARK or BLACK)
     * based on the system night mode.
     */
    fun getResolvedTheme(context: Context): ThemeValue {
        val selected = getSelectedTheme()
        if (selected != ThemeValue.AUTO) return selected
        val nightFlags = context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
        return if (nightFlags == Configuration.UI_MODE_NIGHT_YES) getThemeDarkVariant() else getThemeLightVariant()
    }

    fun getStateFilter(): StateFilter =
        StateFilter.valueOf(
            prefs.getString(PrefConstants.STATE_FILTER, StateFilter.SOME.toString())!!,
        )

    fun setStateFilter(newValue: StateFilter) {
        prefs.edit { putString(PrefConstants.STATE_FILTER, newValue.toString()) }
    }

    fun getVolumeKeyNavigation(): VolumeKeyNavigation =
        VolumeKeyNavigation.valueOf(
            prefs.getString(PrefConstants.VOLUME_KEY_NAVIGATION, VolumeKeyNavigation.OFF.toString())!!,
        )

    fun getMarkAllReadConfirmation(): MarkAllReadConfirmation =
        MarkAllReadConfirmation.valueOf(
            prefs.getString(PrefConstants.MARK_ALL_READ_CONFIRMATION, MarkAllReadConfirmation.FOLDER_ONLY.toString())!!,
        )

    fun isConfirmMarkRangeRead() = prefs.getBoolean(PrefConstants.MARK_RANGE_READ_CONFIRMATION, false)

    fun gestureAction(
        key: String,
        fallback: GestureAction,
    ): GestureAction {
        val saved = prefs.getString(key, fallback.name)
        return GestureAction.entries.firstOrNull { it.name == saved } ?: fallback
    }

    fun getLeftToRightGestureAction() = gestureAction(PrefConstants.LTR_GESTURE_ACTION, GestureAction.GEST_ACTION_BACK)

    fun getRightToLeftGestureAction() = gestureAction(PrefConstants.RTL_GESTURE_ACTION, GestureAction.GEST_ACTION_TOGGLE_READ)

    fun isFeedSwipesEnabled() = prefs.getBoolean("enable_feed_swipes", true)

    fun isStorySwipesEnabled() = prefs.getBoolean("enable_story_swipes", true)

    fun getFeedSwipeAction(right: Boolean) =
        gestureAction(
            if (right) "feed_swipe_right" else "feed_swipe_left",
            if (right) GestureAction.GEST_ACTION_NOTIFICATIONS else GestureAction.GEST_ACTION_MARKREAD,
        )

    fun getFeedLongPressAction() = gestureAction("feed_long_press", GestureAction.GEST_ACTION_MENU)

    fun getStoryLongPressAction() = gestureAction("story_long_press", GestureAction.GEST_ACTION_MENU)

    fun getReaderGesture(
        key: String,
        fallback: String,
    ): String = prefs.getString(key, fallback) ?: fallback

    fun isEnableNotifications() = prefs.getBoolean(PrefConstants.ENABLE_NOTIFICATIONS, false)

    /** DeviceNotifications.kt only prompts a device whose Enable notifications switch was never set, on or off. */
    fun hasNotificationsChoice() = prefs.contains(PrefConstants.ENABLE_NOTIFICATIONS)

    // PrefsRepo.kt reads the synced show_sideoption_ask_ai toggle, falling back to the old device-only one.
    fun isShowAskAi() =
        prefs.getBoolean(StoryButton.ASK_AI.prefKey, prefs.getBoolean(PrefConstants.SHOW_ASK_AI, true))

    fun isShowStoryButton(button: StoryButton): Boolean =
        if (button == StoryButton.ASK_AI) isShowAskAi() else prefs.getBoolean(button.prefKey, true)

    fun getAskAiModel(): String? = prefs.getString(PrefConstants.ASK_AI_MODEL, null)

    fun setAskAiModel(value: String) {
        prefs.edit { putString(PrefConstants.ASK_AI_MODEL, value) }
    }

    fun isBackgroundNeeded(context: Context) = isEnableNotifications() || isOfflineEnabled() || hasActiveAppWidgets(context)

    fun getFont(): Font = Font.getFont(getFontString())

    fun getFontString() = prefs.getString(PrefConstants.READING_FONT, Font.DEFAULT.toString())!!

    fun setFontString(newValue: String?) {
        prefs.edit { putString(PrefConstants.READING_FONT, newValue) }
    }

    fun setWidgetFeedIds(feedIds: Set<String?>?) {
        prefs.edit { putStringSet(PrefConstants.WIDGET_FEED_SET, feedIds) }
    }

    fun getWidgetFeedIds(): Set<String>? = prefs.getStringSet(PrefConstants.WIDGET_FEED_SET, null)

    // PrefsRepo.kt: team folder pinned to the home screen widget (widget/TeamWidgetHelper.kt).
    fun getWidgetTeamSelection(): TeamWidgetSelection? {
        val folderPath = prefs.getString(PrefConstants.WIDGET_TEAM_FOLDER_PATH, null)?.takeIf { it.isNotBlank() } ?: return null
        val displayTitle =
            prefs.getString(PrefConstants.WIDGET_TEAM_FOLDER_TITLE, null)?.takeIf { it.isNotBlank() }
                ?: FolderPath.leaf(folderPath).ifBlank { folderPath }
        val teamName = prefs.getString(PrefConstants.WIDGET_TEAM_NAME, null).orEmpty()
        val readMode =
            prefs.getString(PrefConstants.WIDGET_TEAM_READ_MODE, null)?.takeIf { it.isNotBlank() }
                ?: TeamState.MODE_SHARED
        return TeamWidgetSelection(
            folderPath = folderPath,
            displayTitle = displayTitle,
            teamName = teamName,
            readMode = readMode,
        )
    }

    fun setWidgetTeamSelection(selection: TeamWidgetSelection?) {
        if (selection == null || selection.folderPath.isBlank()) {
            clearWidgetTeamSelection()
            return
        }
        prefs.edit {
            putString(PrefConstants.WIDGET_TEAM_FOLDER_PATH, selection.folderPath)
            putString(PrefConstants.WIDGET_TEAM_FOLDER_TITLE, selection.displayTitle)
            putString(PrefConstants.WIDGET_TEAM_NAME, selection.teamName)
            putString(PrefConstants.WIDGET_TEAM_READ_MODE, selection.readMode)
        }
    }

    fun clearWidgetTeamSelection() {
        prefs.edit {
            remove(PrefConstants.WIDGET_TEAM_FOLDER_PATH)
            remove(PrefConstants.WIDGET_TEAM_FOLDER_TITLE)
            remove(PrefConstants.WIDGET_TEAM_NAME)
            remove(PrefConstants.WIDGET_TEAM_READ_MODE)
        }
    }

    fun removeWidgetData() {
        prefs.edit {
            if (prefs.contains(PrefConstants.WIDGET_FEED_SET)) {
                remove(PrefConstants.WIDGET_FEED_SET)
            }
            if (prefs.contains(PrefConstants.WIDGET_BACKGROUND)) {
                remove(PrefConstants.WIDGET_BACKGROUND)
            }
            remove(PrefConstants.WIDGET_TEAM_FOLDER_PATH)
            remove(PrefConstants.WIDGET_TEAM_FOLDER_TITLE)
            remove(PrefConstants.WIDGET_TEAM_NAME)
            remove(PrefConstants.WIDGET_TEAM_READ_MODE)
        }
    }

    fun getFeedChooserFeedOrder(): FeedOrderFilter =
        FeedOrderFilter.valueOf(
            prefs.getString(PrefConstants.FEED_CHOOSER_FEED_ORDER, FeedOrderFilter.NAME.toString())!!,
        )

    fun setFeedChooserFeedOrder(feedOrderFilter: FeedOrderFilter) {
        prefs.edit { putString(PrefConstants.FEED_CHOOSER_FEED_ORDER, feedOrderFilter.toString()) }
    }

    fun getFeedChooserListOrder(): ListOrderFilter =
        ListOrderFilter.valueOf(
            prefs.getString(PrefConstants.FEED_CHOOSER_LIST_ORDER, ListOrderFilter.ASCENDING.name)!!,
        )

    fun setFeedChooserListOrder(listOrderFilter: ListOrderFilter) {
        prefs.edit { putString(PrefConstants.FEED_CHOOSER_LIST_ORDER, listOrderFilter.toString()) }
    }

    fun getFeedChooserFolderView(): FolderViewFilter =
        FolderViewFilter.valueOf(
            prefs.getString(PrefConstants.FEED_CHOOSER_FOLDER_VIEW, FolderViewFilter.NESTED.name)!!,
        )

    fun setFeedChooserFolderView(folderViewFilter: FolderViewFilter) {
        prefs.edit { putString(PrefConstants.FEED_CHOOSER_FOLDER_VIEW, folderViewFilter.toString()) }
    }

    fun getWidgetBackground(): WidgetBackground =
        WidgetBackground.valueOf(
            prefs.getString(PrefConstants.WIDGET_BACKGROUND, WidgetBackground.DEFAULT.name)!!,
        )

    fun setWidgetBackground(widgetBackground: WidgetBackground) {
        prefs.edit { putString(PrefConstants.WIDGET_BACKGROUND, widgetBackground.toString()) }
    }

    fun getDefaultBrowser(): DefaultBrowser = DefaultBrowser.getDefaultBrowser(getDefaultBrowserString())

    private fun getDefaultBrowserString() = prefs.getString(PrefConstants.DEFAULT_BROWSER, DefaultBrowser.SYSTEM_DEFAULT.toString())!!

    fun setArchive(
        isArchive: Boolean,
        archiveExpire: Long?,
    ) {
        prefs.edit {
            putBoolean(PrefConstants.IS_ARCHIVE, isArchive)
            if (archiveExpire != null) {
                putLong(PrefConstants.SUBSCRIPTION_EXPIRE, archiveExpire)
            }
        }
    }

    fun getIsArchive() = prefs.getBoolean(PrefConstants.IS_ARCHIVE, false)

    fun setArchiveExtra(isArchiveExtra: Boolean) {
        prefs.edit { putBoolean(PrefConstants.IS_ARCHIVE_EXTRA, isArchiveExtra) }
    }

    /** PrefsRepo.kt: Premium Archive Extra, which getIsArchive() also reports as Archive. */
    fun getIsArchiveExtra() = prefs.getBoolean(PrefConstants.IS_ARCHIVE_EXTRA, false)

    fun isClusterMarkReadEnabled(): Boolean = getIsArchive() && prefs.getBoolean(PrefConstants.CLUSTER_MARK_READ, false)

    fun setPro(
        isPro: Boolean,
        proExpire: Long?,
    ) {
        prefs.edit {
            putBoolean(PrefConstants.IS_PRO, isPro)
            if (proExpire != null) {
                putLong(PrefConstants.SUBSCRIPTION_EXPIRE, proExpire)
            }
        }
    }

    fun getIsPro() = prefs.getBoolean(PrefConstants.IS_PRO, false)

    /**
     * This month's usage credits, saved whenever /reader/feeds or a credit endpoint sends them. The
     * server's credit keys are kept as sent, so a payload with only ai_credits, from an older
     * server, also clears any usage_credits and a stale month never wins.
     */
    fun setCreditsPayload(payload: CreditsEnvelope) {
        if (payload.resolve() == null) return
        prefs.edit {
            putString(PrefConstants.USAGE_CREDITS, Gson().toJson(payload))
            remove(PrefConstants.LEGACY_AI_CREDITS)
        }
    }

    fun getAiCredits(): AiCredits? {
        val json = prefs.getString(PrefConstants.USAGE_CREDITS, null) ?: return null
        // PrefsRepo.kt: a value saved in a shape this build can't read counts as not synced yet.
        return try {
            Gson().fromJson(json, CreditsEnvelope::class.java)?.resolve()
        } catch (_: JsonParseException) {
            null
        }
    }

    fun setIsStaff(isStaff: Boolean) {
        prefs.edit {
            putBoolean(PrefConstants.IS_STAFF, isStaff)
        }
    }

    fun getIsStaff() = prefs.getBoolean(PrefConstants.IS_STAFF, false)

    fun setPremium(
        isPremium: Boolean,
        premiumExpire: Long?,
    ) {
        prefs.edit {
            putBoolean(PrefConstants.IS_PREMIUM, isPremium)
            if (premiumExpire != null) {
                putLong(PrefConstants.SUBSCRIPTION_EXPIRE, premiumExpire)
            }
        }
    }

    fun getIsPremium() = prefs.getBoolean(PrefConstants.IS_PREMIUM, false)

    fun getSubscriptionExpire(): Long = prefs.getLong(PrefConstants.SUBSCRIPTION_EXPIRE, -1)

    fun hasSubscription() = getIsPremium() || getIsArchive() || getIsPro()

    fun hasInAppReviewed() = prefs.getBoolean(PrefConstants.IN_APP_REVIEW, false)

    fun setInAppReviewed() {
        prefs.edit { putBoolean(PrefConstants.IN_APP_REVIEW, true) }
    }

    fun getSpacingStyle(): SpacingStyle =
        SpacingStyle.fromStored(
            prefs.getString(PrefConstants.SPACING_STYLE, SpacingStyle.COMFORTABLE.name),
        )

    fun setSpacingStyle(spacingStyle: SpacingStyle) {
        prefs.edit { putString(PrefConstants.SPACING_STYLE, spacingStyle.toString()) }
    }

    /**
     * Check for logged in user.
     * @return whether a cookie is stored on disk
     * which gets saved when a user is authenticated.
     */
    fun hasCookie(): Boolean = getCookie() != null

    fun getCookie(): String? = prefs.getString(PrefConstants.PREF_COOKIE, null)

    @JvmOverloads
    fun getMarkStoryReadBehavior(fs: FeedSet? = null): MarkStoryReadBehavior {
        // PrefsRepo.kt: Timeless Reads keeps its own mark-read timing preference (defaulting to
        // selection-only, never scroll) independent of the global setting.
        if (fs?.isTimelessReads == true) {
            val stored =
                prefs.getString(
                    PrefConstants.TIMELESS_STORY_MARK_READ_BEHAVIOR,
                    MarkStoryReadBehavior.IMMEDIATELY.name,
                )
            return MarkStoryReadBehavior.entries.firstOrNull { it.name == stored }
                ?: MarkStoryReadBehavior.IMMEDIATELY
        }
        val stored = prefs.getString(PrefConstants.STORY_MARK_READ_BEHAVIOR, MarkStoryReadBehavior.IMMEDIATELY.name)
        val behavior = MarkStoryReadBehavior.entries.firstOrNull { it.name == stored } ?: MarkStoryReadBehavior.IMMEDIATELY
        // PrefsRepo.kt previously stored scrolling separately. Preserve explicit delays and manual mode.
        return if (behavior == MarkStoryReadBehavior.IMMEDIATELY && prefs.getBoolean(PrefConstants.STORIES_MARK_READ_ON_SCROLL, false)) {
            MarkStoryReadBehavior.ON_SCROLL
        } else {
            behavior
        }
    }

    @JvmOverloads
    fun setMarkStoryReadBehavior(
        behavior: MarkStoryReadBehavior,
        fs: FeedSet? = null,
    ) {
        if (fs?.isTimelessReads == true) {
            prefs.edit {
                putString(PrefConstants.TIMELESS_STORY_MARK_READ_BEHAVIOR, behavior.name)
            }
            return
        }
        prefs.edit {
            putString(PrefConstants.STORY_MARK_READ_BEHAVIOR, behavior.name)
            putBoolean(PrefConstants.STORIES_MARK_READ_ON_SCROLL, behavior == MarkStoryReadBehavior.ON_SCROLL)
        }
    }

    fun loadNextOnMarkRead(): Boolean = prefs.getBoolean(PrefConstants.LOAD_NEXT_ON_MARK_READ, false)

    fun setExtToken(token: String?) {
        prefs.edit {
            putString(PrefConstants.EXT_TOKEN, token)
        }
    }

    fun getExtToken(): String? = prefs.getString(PrefConstants.EXT_TOKEN, null)

    fun getBoolean(
        key: String,
        default: Boolean,
    ): Boolean = prefs.getBoolean(key, default)

    fun putBoolean(
        key: String,
        value: Boolean,
    ) = prefs.edit {
        putBoolean(key, value)
    }

    fun getString(
        key: String,
        default: String,
    ): String = prefs.getString(key, default) ?: default

    fun getLong(
        key: String,
        default: Long,
    ): Long = prefs.getLong(key, default)

    fun putLong(
        key: String,
        value: Long,
    ) = prefs.edit {
        putLong(key, value)
    }

    fun putString(
        key: String,
        value: String,
    ) = prefs.edit {
        putString(key, value)
    }

    companion object {
        // PrefsRepo.kt tracks monotonic local edits and in-flight remote writes so concurrent /reader/feeds
        // syncs never clobber a per-feed/folder layout or style override the reader just changed.
        private val viewSettingsWriteGeneration = AtomicLong(0L)
        private val inFlightRemoteViewSettingsWrites = AtomicInteger(0)

        @JvmStatic
        fun markViewSettingsWrite() {
            viewSettingsWriteGeneration.incrementAndGet()
        }

        /** Canonical view_settings feed_id key matching Web (assetmodel.js) and iOS identically. */
        fun viewSettingsKey(fs: FeedSet?): String? {
            if (fs == null) return null
            return when {
                fs.singleFeed != null -> fs.singleFeed
                fs.multipleFeeds != null && fs.folderName != null -> {
                    val serverFolder = FolderPath.serverName(fs.folderName).ifEmpty { fs.folderName }
                    "river:$serverFolder"
                }
                fs.isAllNormal -> "river:"
                fs.isInfrequent -> "river:infrequent"
                fs.isAllSocial -> "river:blurblogs"
                fs.isGlobalShared -> "river:global"
                fs.singleSocialFeed != null -> {
                    val key = fs.singleSocialFeed.key
                    if (key.startsWith(APIConstants.VALUE_PREFIX_SOCIAL)) {
                        key
                    } else {
                        "${APIConstants.VALUE_PREFIX_SOCIAL}$key"
                    }
                }
                fs.isAllRead -> "read"
                fs.isAllSaved -> "starred"
                fs.singleSavedTag != null -> "starred:${fs.singleSavedTag}"
                fs.isDailyBriefing -> "river:daily-briefing"
                fs.isTrending -> fs.trendingFeedId
                else -> null
            }
        }
    }
}
