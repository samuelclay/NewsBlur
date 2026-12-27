package com.newsblur.fragment

import android.Manifest
import android.annotation.SuppressLint
import android.content.SharedPreferences
import android.content.SharedPreferences.OnSharedPreferenceChangeListener
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.core.content.edit
import androidx.fragment.app.Fragment
import androidx.lifecycle.ProcessLifecycleOwner
import androidx.lifecycle.lifecycleScope
import com.newsblur.R
import com.newsblur.compose.SettingsScreen
import com.newsblur.compose.SettingsUiState
import com.newsblur.compose.buildSettingsUiState
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.toVariant
import com.newsblur.listen.ListenManager
import com.newsblur.listen.ListenVoiceSettingsFragment
import com.newsblur.listen.ListenVoiceSettingsViewModel
import com.newsblur.network.UserApi
import com.newsblur.preference.ClusterMarkReadPreference
import com.newsblur.preference.ListenPrefKeys
import com.newsblur.preference.ListenPreferences
import com.newsblur.realtime.RealtimeUpdates
import com.newsblur.preference.PrefsRepo
import com.newsblur.push.NotificationDevice
import com.newsblur.push.PushMessaging
import com.newsblur.service.SyncServiceState
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamPersonalEmailActions
import com.newsblur.team.TeamPersonalEmailSource
import com.newsblur.team.TeamStateStore
import com.newsblur.util.AppIconAppearanceMode
import com.newsblur.util.AppIconFlavor
import com.newsblur.util.AppIconManager
import com.newsblur.util.DeviceNotifications
import com.newsblur.util.FeedUtils.Companion.triggerSync
import com.newsblur.util.LanguageSettings
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.NotificationUtils
import com.newsblur.util.PrefConstants
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryClusterDisplayDecision
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.ThumbnailStyle
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

@AndroidEntryPoint
class SettingsFragment : Fragment() {
    @Inject
    lateinit var dbHelper: BlurDatabaseHelper

    @Inject
    lateinit var syncServiceState: SyncServiceState

    @Inject
    lateinit var prefsRepo: PrefsRepo

    @Inject
    lateinit var realtimeUpdates: RealtimeUpdates

    @Inject
    lateinit var sharedPreferences: SharedPreferences

    @Inject
    lateinit var userApi: UserApi

    @Inject
    lateinit var listenPreferences: ListenPreferences

    @Inject
    lateinit var listenManager: ListenManager

    @Inject
    lateinit var teamApi: TeamApi

    private var uiState by mutableStateOf(SettingsUiState())

    // SettingsFragment.kt: the personal email a team that requires single sign-on asks for, from the signed in account's
    // one holder, which the team dialog's Members tab draws too (team/TeamPersonalEmailSource.kt); null draws nothing.
    private var personalEmailView by mutableStateOf<TeamPersonalEmailSource.View?>(null)
    private var personalEmail: TeamPersonalEmailSource? = null
    private var stopWatchingPersonalEmail: (() -> Unit)? = null
    private var clusterMarkReadSaving = false
    private val clusterMarkReadPreference by lazy { ClusterMarkReadPreference(prefsRepo, userApi) }

    private val preferenceChangeListener =
        OnSharedPreferenceChangeListener { _, _ ->
            refreshUiState()
        }

    private val requestPermissionLauncher =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { isGranted: Boolean ->
            // NotificationDevice.kt reports a permission refused once asked as denied, and one never asked as not_asked.
            NotificationDevice.markPermissionAsked(requireContext())
            if (!isGranted) {
                Toast
                    .makeText(requireContext(), R.string.notification_permissions_context, Toast.LENGTH_SHORT)
                    .show()
            }
            updateNotificationsPreference(isGranted)
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        refreshUiState()
        showPersonalEmail(savedInstanceState)
    }

    // SettingsFragment.kt: an account the feed list put on a team (its team kept in memory, or the preference saying one
    // is stored) reads its personal email when Settings opens; one on no team asks nothing and gets no Account section.
    // Settings made again (a rotation) keeps what it read and what was typed.
    private fun onTeam(): Boolean = TeamStateStore.peek() != null || prefsRepo.hasStoredTeamState()

    private fun showPersonalEmail(savedInstanceState: Bundle?) {
        if (!onTeam()) return
        val source = TeamPersonalEmailSource.signedIn(requireContext(), prefsRepo, teamApi)
        personalEmail = source
        savedInstanceState?.getString(STATE_PERSONAL_EMAIL_DRAFT)?.let(source::restoreDraft)
        source.shownIn(onTeam = true, opening = savedInstanceState == null)
        stopWatchingPersonalEmail = source.watch { personalEmailView = source.view(onTeam()) }
        personalEmailView = source.view(onTeam = true)
    }

    private val personalEmailActions by lazy {
        TeamPersonalEmailActions(
            draft = { typed ->
                personalEmail?.draft = typed
                personalEmailView = personalEmailView?.copy(draft = typed)
            },
            add = { personalEmail?.add() },
            sendAgain = { personalEmail?.sendAgain() },
            edit = { open -> personalEmail?.edit(open) },
            askRemove = { personalEmail?.askRemove() },
            confirmRemove = { personalEmail?.confirmRemove() },
            cancelRemove = { personalEmail?.cancelRemove() },
        )
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        personalEmail?.draft?.takeIf { it.isNotEmpty() }?.let { outState.putString(STATE_PERSONAL_EMAIL_DRAFT, it) }
    }

    override fun onDestroy() {
        stopWatchingPersonalEmail?.invoke()
        super.onDestroy()
    }

    override fun onStart() {
        super.onStart()
        sharedPreferences.registerOnSharedPreferenceChangeListener(preferenceChangeListener)
    }

    override fun onStop() {
        sharedPreferences.unregisterOnSharedPreferenceChangeListener(preferenceChangeListener)
        super.onStop()
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View =
        ComposeView(requireContext()).apply {
            // SettingsFragment.kt gives Compose's saved-state registry the same owner key after recreation.
            id = R.id.settings_compose_view
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                NewsBlurTheme(
                    variant = prefsRepo.getSelectedTheme().toVariant(),
                    dynamic = false,
                ) {
                    SettingsScreen(
                        state = uiState,
                        onLanguageSelected = ::updateLanguage,
                        onBooleanChanged = ::updateBooleanPreference,
                        onStringChanged = ::updateStringPreference,
                        onThemeModeSelected = prefsRepo::setThemeMode,
                        onThemeVariantSelected = prefsRepo::setThemeVariant,
                        onStoryClusteringEnabledChanged = ::updateStoryClusteringEnabled,
                        onClusterModeChanged = ::updateClusterMode,
                        onAppIconSelected = ::updateAppIcon,
                        onAppIconUpgrade = ::showSubscription,
                        onDeleteOfflineStories = ::deleteOfflineStories,
                        onListenVoices = ::openListenVoices,
                        personalEmail = personalEmailView,
                        personalEmailActions = personalEmailActions,
                        onOpenStoryTitlesStyle = ::openStoryTitlesStyle,
                    )
                }
            }
        }

    private fun refreshUiState() {
        val context = context ?: return
        uiState = buildSettingsUiState(context, prefsRepo, sharedPreferences).copy(clusterMarkReadSaving = clusterMarkReadSaving)
    }

    private fun updateLanguage(language: String) {
        val context = requireContext().applicationContext
        // SettingsFragment.kt marks the choice pending before saving it, so a feed refresh already in flight
        // cannot revert it. SyncService.kt clears the flag after its next refresh saves the same language.
        LanguageSettings.select(context, language, pending = true)
        // Switching languages recreates this screen, so the save outlives the fragment.
        ProcessLifecycleOwner.get().lifecycleScope.launch {
            val saved = withContext(Dispatchers.IO) { userApi.setPreference("language", language) }
            if (!saved) {
                val message = LanguageSettings.localizedContext(context).getString(R.string.language_save_failed)
                Toast.makeText(context, message, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun updateBooleanPreference(
        key: String,
        value: Boolean,
    ) {
        if (key == PrefConstants.CLUSTER_MARK_READ) {
            updateClusterMarkReadPreference(value)
            return
        }
        if (key == PrefConstants.ENABLE_NOTIFICATIONS) {
            handleNotificationsPreferenceChange(value)
            return
        }
        // SettingsFragment.kt syncs story buttons and Listen choices with the web and iOS.
        if (key in StoryButton.prefKeys || key in ListenPrefKeys.booleans) {
            listenPreferences.saveInBackground(mapOf(key to value))
            refreshUiState()
            return
        }
        prefsRepo.putBoolean(key, value)
        // SettingsFragment.kt: turning the new stories pill off hides it and drops what it was holding.
        if (key == PrefConstants.SHOW_NEW_STORIES) realtimeUpdates.newStoriesSettingChanged()
        refreshUiState()
    }

    private fun updateStringPreference(
        key: String,
        value: String,
    ) {
        if (key == PrefConstants.STORY_MARK_READ_BEHAVIOR) {
            prefsRepo.setMarkStoryReadBehavior(MarkStoryReadBehavior.valueOf(value))
        } else if (key == PrefConstants.STORIES_SHOW_PREVIEWS_STYLE) {
            // SettingsFragment.kt routes preview/thumbnail edits through ReaderAppearance so pinned keys and open lists update.
            runCatching { StoryContentPreviewStyle.valueOf(value) }
                .onSuccess { ReaderAppearance(requireContext()).setTitlePreviewStyle(it) }
                .onFailure { sharedPreferences.edit { putString(key, value) } }
        } else if (key == PrefConstants.STORIES_THUMBNAIL_STYLE) {
            runCatching { ThumbnailStyle.valueOf(value) }
                .onSuccess { ReaderAppearance(requireContext()).setTitleThumbnailStyle(it) }
                .onFailure { sharedPreferences.edit { putString(key, value) } }
        } else if (key == ListenPrefKeys.SPEED) {
            value.toDoubleOrNull()?.let(listenManager::setSpeed)
        } else if (key == ListenPrefKeys.DELIVERY) {
            listenPreferences.saveInBackground(mapOf(key to value))
        } else {
            sharedPreferences.edit { putString(key, value) }
        }
        refreshUiState()
    }

    private fun updateStoryClusteringEnabled(enabled: Boolean) {
        val currentClusterMode = prefsRepo.getString(PrefConstants.CLUSTER_MODE, StoryClusterDisplayDecision.CLUSTER_MODE_RELATED)
        updateStoryClusteringPreference(enabled, currentClusterMode)
    }

    private fun updateClusterMode(clusterMode: String) {
        updateStoryClusteringPreference(true, clusterMode)
    }

    private fun updateClusterMarkReadPreference(enabled: Boolean) {
        if (clusterMarkReadSaving || !prefsRepo.getIsArchive()) return
        clusterMarkReadSaving = true
        refreshUiState()
        lifecycleScope.launch {
            try {
                val saved = withContext(Dispatchers.IO) { clusterMarkReadPreference.setEnabled(enabled) }
                if (saved) {
                    syncServiceState.forceFeedsFolders()
                    context?.let { triggerSync(it) }
                } else {
                    context?.let {
                        Toast.makeText(it, R.string.settings_cluster_mark_read_save_failed, Toast.LENGTH_SHORT).show()
                    }
                }
            } finally {
                clusterMarkReadSaving = false
                refreshUiState()
            }
        }
    }

    private fun updateAppIcon(
        flavor: AppIconFlavor,
        mode: AppIconAppearanceMode,
    ) {
        try {
            AppIconManager.setAppIcon(requireContext(), flavor, mode)
            refreshUiState()
        } catch (_: RuntimeException) {
            Toast
                .makeText(requireContext(), R.string.settings_app_icon_save_failed, Toast.LENGTH_SHORT)
                .show()
        }
    }

    private fun openListenVoices() {
        ListenVoiceSettingsFragment.show(
            parentFragmentManager,
            storyHash = null,
            language = ListenVoiceSettingsViewModel.languageFor(java.util.Locale.getDefault()),
        )
    }

    private fun openStoryTitlesStyle() {
        ReaderStyleSheet.show(
            parentFragmentManager,
            ReaderAppearanceArea.forStoryListStyle(prefsRepo.getDefaultStoryListStyle()),
        )
    }

    private fun showSubscription() {
        UIUtils.startSubscriptionActivity(requireContext())
    }

    private fun updateStoryClusteringPreference(
        desiredEnabled: Boolean,
        desiredClusterMode: String,
    ) {
        val previousEnabled = prefsRepo.getBoolean(PrefConstants.STORY_CLUSTERING, true)
        val previousClusterMode = prefsRepo.getString(PrefConstants.CLUSTER_MODE, StoryClusterDisplayDecision.CLUSTER_MODE_RELATED)

        if (previousEnabled == desiredEnabled && previousClusterMode == desiredClusterMode) {
            return
        }

        prefsRepo.putBoolean(PrefConstants.STORY_CLUSTERING, desiredEnabled)
        if (desiredEnabled) {
            prefsRepo.putString(PrefConstants.CLUSTER_MODE, desiredClusterMode)
        }
        refreshUiState()

        viewLifecycleOwner.lifecycleScope.launch {
            val saved =
                withContext(Dispatchers.IO) {
                    saveStoryClusteringPreference(
                        previousEnabled = previousEnabled,
                        desiredEnabled = desiredEnabled,
                        previousClusterMode = previousClusterMode,
                        desiredClusterMode = desiredClusterMode,
                    )
                }

            if (saved) {
                syncServiceState.resetFetchState(syncServiceState.lastFeedSet)
                syncServiceState.forceFeedsFolders()
                triggerSync(requireContext())
            } else {
                prefsRepo.putBoolean(PrefConstants.STORY_CLUSTERING, previousEnabled)
                prefsRepo.putString(PrefConstants.CLUSTER_MODE, previousClusterMode)
                refreshUiState()
                Toast
                    .makeText(requireContext(), R.string.settings_story_clustering_save_failed, Toast.LENGTH_SHORT)
                    .show()
            }
        }
    }

    private fun deleteOfflineStories() {
        dbHelper.deleteStories()
        syncServiceState.forceFeedsFolders()
        triggerSync(requireContext())
        Toast
            .makeText(requireContext(), R.string.menu_delete_offline_stories_confirmation, Toast.LENGTH_SHORT)
            .show()
        refreshUiState()
    }

    @SuppressLint("InlinedApi")
    private fun handleNotificationsPreferenceChange(enable: Boolean) {
        val askForPermission = enable && !NotificationUtils.hasPermissions(requireContext())
        val showRationale = NotificationUtils.shouldShowRationale(this)

        when {
            askForPermission && showRationale -> showNotificationRationaleDialog()
            askForPermission -> requestPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            else -> updateNotificationsPreference(enable)
        }
    }

    private fun updateNotificationsPreference(enabled: Boolean) {
        prefsRepo.putBoolean(PrefConstants.ENABLE_NOTIFICATIONS, enabled)
        // PushMessaging.kt registers this device for pushes, or forgets it when notifications go off.
        PushMessaging.sync(requireContext())
        refreshUiState()
    }

    private suspend fun saveStoryClusteringPreference(
        previousEnabled: Boolean,
        desiredEnabled: Boolean,
        previousClusterMode: String,
        desiredClusterMode: String,
    ): Boolean {
        val appliedChanges = mutableListOf<Pair<String, String>>()

        if (previousEnabled != desiredEnabled) {
            val saved = userApi.setPreference(PrefConstants.STORY_CLUSTERING, desiredEnabled.toString())
            if (!saved) return false
            appliedChanges += PrefConstants.STORY_CLUSTERING to previousEnabled.toString()
        }

        if (desiredEnabled && previousClusterMode != desiredClusterMode) {
            val saved = userApi.setPreference(PrefConstants.CLUSTER_MODE, desiredClusterMode)
            if (!saved) {
                rollbackStoryClusteringPreference(appliedChanges)
                return false
            }
            appliedChanges += PrefConstants.CLUSTER_MODE to previousClusterMode
        }

        return true
    }

    private suspend fun rollbackStoryClusteringPreference(appliedChanges: List<Pair<String, String>>) {
        appliedChanges
            .asReversed()
            .forEach { (key, value) ->
                userApi.setPreference(key, value)
            }
    }

    private fun showNotificationRationaleDialog() = DeviceNotifications.showPermissionRationale(requireActivity())

    private companion object {
        const val STATE_PERSONAL_EMAIL_DRAFT = "team_personal_email_draft"
    }
}
