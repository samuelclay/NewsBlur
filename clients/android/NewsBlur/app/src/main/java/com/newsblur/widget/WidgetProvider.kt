package com.newsblur.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.util.Log
import android.view.View
import androidx.annotation.VisibleForTesting
import androidx.core.content.ContextCompat
import com.newsblur.R
import com.newsblur.activity.AllStoriesItemsList
import com.newsblur.activity.FolderItemsList
import com.newsblur.activity.ItemsList
import com.newsblur.activity.WidgetConfig
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamStateStore
import com.newsblur.util.FeedSet
import com.newsblur.util.LanguageSettings
import com.newsblur.util.PendingIntentUtils.getImmutableBroadcast
import com.newsblur.util.PendingIntentUtils.getMutableBroadcast
import com.newsblur.util.WidgetBackground
import com.newsblur.widget.WidgetUtils.checkWidgetUpdateAlarm
import dagger.hilt.android.AndroidEntryPoint
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import javax.inject.Inject

@AndroidEntryPoint
class WidgetProvider : AppWidgetProvider() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    @Inject
    lateinit var dbHelper: BlurDatabaseHelper

    /**
     * Called when the BroadcastReceiver receives an Intent broadcast.
     */
    override fun onReceive(
        context: Context,
        intent: Intent,
    ) {
        Log.d(this.javaClass.name, "onReceive")
        if (intent.action == WidgetUtils.ACTION_OPEN_STORY) {
            val storyHash = intent.getStringExtra(WidgetUtils.EXTRA_ITEM_ID)
            val appContext = context.applicationContext
            runOffMainThread {
                val activeSelection = resolveActiveTeamSelection(appContext, refreshIfCleared = true)
                val feedIds = resolveWidgetFeedIds(activeSelection)
                val feedSet = TeamWidgetHelper.buildWidgetFeedSet(activeSelection, feedIds)
                appContext.startActivity(buildLaunchIntent(appContext, activeSelection, feedSet, storyHash = storyHash))
            }
        } else if (intent.action == WidgetUtils.ACTION_OPEN_TEAM_FOLDER) {
            val appContext = context.applicationContext
            runOffMainThread {
                val activeSelection = resolveActiveTeamSelection(appContext, refreshIfCleared = true)
                val feedIds = resolveWidgetFeedIds(activeSelection)
                val feedSet = TeamWidgetHelper.buildWidgetFeedSet(activeSelection, feedIds)
                appContext.startActivity(buildLaunchIntent(appContext, activeSelection, feedSet, storyHash = null))
            }
        } else if (intent.action == WidgetUtils.ACTION_OPEN_CONFIG) {
            Intent(context, WidgetConfig::class.java)
                .apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }.also {
                    context.applicationContext.startActivity(it)
                }
        }
        super.onReceive(context, intent)
    }

    /**
     * This is called to update the App Widget at intervals defined by the updatePeriodMillis attribute
     */
    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        // update each of the app widgets with the remote adapter
        Log.d(this.javaClass.name, "onUpdate")
        checkWidgetUpdateAlarm(context)
        val appContext = context.applicationContext
        val ids = appWidgetIds.copyOf()
        runOffMainThread {
            updateWidgetsOffMainThread(appContext, appWidgetManager, ids)
        }
        super.onUpdate(context, appWidgetManager, appWidgetIds)
    }

    private fun updateWidgetsOffMainThread(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        val widgetBackground = prefsRepo.getWidgetBackground()
        val activeSelection = resolveActiveTeamSelection(context, refreshIfCleared = false)
        if (activeSelection != null) {
            syncTeamFolderWidgetFeeds(activeSelection)
        }
        val feedIds = prefsRepo.getWidgetFeedIds()
        // WidgetProvider.kt runs outside any activity, so it resolves the empty view text in the app language.
        val strings = LanguageSettings.localizedContext(context)
        for (appWidgetId in appWidgetIds) {
            // Set up the intent that starts the WidgetRemoteViewService, which will
            // provide the views for this collection.
            val intent =
                Intent(context, WidgetRemoteViewsService::class.java).apply {
                    // Add the app widget ID to the intent extras.
                    putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                    data = Uri.parse(toUri(Intent.URI_INTENT_SCHEME))
                }

            // Instantiate the RemoteViews object for the app widget layout.
            val rv = WidgetRemoteViews(context.packageName, R.layout.view_app_widget)
            if (widgetBackground == WidgetBackground.DEFAULT) {
                rv.setViewBackgroundColor(R.id.container_widget, ContextCompat.getColor(context, R.color.widget_background))
            } else if (widgetBackground == WidgetBackground.TRANSPARENT) {
                rv.setViewBackgroundColor(R.id.container_widget, Color.TRANSPARENT)
            }

            // WidgetProvider.kt: show the team folder header strip only when a team folder is active.
            if (activeSelection != null) {
                rv.setViewVisibility(R.id.widget_team_header, View.VISIBLE)
                rv.setTextViewText(R.id.widget_team_folder_title, activeSelection.displayTitle)
                rv.setTextViewText(
                    R.id.widget_team_folder_subtitle,
                    TeamWidgetHelper.headerSubtitle(strings, activeSelection),
                )
                val teamFolderIntent =
                    Intent(context, WidgetProvider::class.java).apply {
                        action = WidgetUtils.ACTION_OPEN_TEAM_FOLDER
                        putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                    }
                val teamFolderPendingIntent =
                    getImmutableBroadcast(
                        context,
                        WidgetUtils.RC_WIDGET_TEAM_FOLDER,
                        teamFolderIntent,
                        PendingIntent.FLAG_UPDATE_CURRENT,
                    )
                rv.setOnClickPendingIntent(R.id.widget_team_header, teamFolderPendingIntent)
            } else {
                rv.setViewVisibility(R.id.widget_team_header, View.GONE)
            }

            // Set up the RemoteViews object to use a RemoteViews adapter.
            // This adapter connects to a RemoteViewsService through the
            // specified intent. This is how you populate the data.
            rv.setRemoteAdapter(R.id.widget_list, intent)

            // The empty view is displayed when the collection has no items.
            // It should be in the same layout used to instantiate the RemoteViews
            // object above.
            rv.setEmptyView(R.id.widget_list, R.id.widget_empty_view)
            val emptyText =
                when {
                    activeSelection != null && feedIds != null && feedIds.isEmpty() -> R.string.team_widget_empty_folder
                    feedIds != null && feedIds.isEmpty() -> R.string.title_widget_setup
                    else -> R.string.title_widget_loading
                }
            rv.setTextViewText(R.id.widget_empty_view, strings.getString(emptyText))

            val configIntent = Intent(context, WidgetProvider::class.java)
            configIntent.action = WidgetUtils.ACTION_OPEN_CONFIG
            val configIntentTemplate =
                getImmutableBroadcast(context, WidgetUtils.RC_WIDGET_CONFIG, configIntent, PendingIntent.FLAG_UPDATE_CURRENT)
            rv.setOnClickPendingIntent(R.id.widget_empty_view, configIntentTemplate)

            // This section makes it possible for items to have individualized behavior.
            // It does this by setting up a pending intent template. Individuals items of a collection
            // cannot set up their own pending intents. Instead, the collection as a whole sets
            // up a pending intent template, and the individual items set a fillInIntent
            // to create unique behavior on an item-by-item basis.
            val touchIntent =
                Intent(context, WidgetProvider::class.java).apply {
                    // Set the action for the intent.
                    // When the user touches a particular view, it will have the effect of
                    // broadcasting ACTION_OPEN_STORY.
                    action = WidgetUtils.ACTION_OPEN_STORY
                    putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                }

            val touchIntentTemplate =
                getMutableBroadcast(
                    context,
                    WidgetUtils.RC_WIDGET_STORY,
                    touchIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT,
                )
            rv.setPendingIntentTemplate(R.id.widget_list, touchIntentTemplate)
            appWidgetManager.updateAppWidget(appWidgetId, rv)
            appWidgetManager.notifyAppWidgetViewDataChanged(appWidgetId, R.id.widget_list)
        }
    }

    private fun runOffMainThread(work: () -> Unit) {
        val pendingResult = goAsync()
        executor.execute {
            try {
                work()
            } finally {
                pendingResult?.finish()
            }
        }
    }

    override fun onDeleted(
        context: Context?,
        appWidgetIds: IntArray?,
    ) {
        super.onDeleted(context, appWidgetIds)
    }

    private fun resolveActiveTeamSelection(
        context: Context,
        refreshIfCleared: Boolean,
    ): TeamWidgetSelection? {
        val stored = prefsRepo.getWidgetTeamSelection() ?: return null
        val team = TeamStateStore.current(dbHelper, prefsRepo)
        val resolved = TeamWidgetHelper.resolveTeamSelection(stored, team)
        if (resolved == null) {
            prefsRepo.clearWidgetTeamSelection()
            if (refreshIfCleared) {
                WidgetUtils.updateWidget(context)
            }
            return null
        }
        if (resolved != stored) {
            prefsRepo.setWidgetTeamSelection(resolved)
        }
        return resolved
    }

    internal fun resolveWidgetFeedIds(selection: TeamWidgetSelection?): Set<String>? {
        if (selection == null) return prefsRepo.getWidgetFeedIds()
        val activeFolderFeeds = dbHelper.getActiveFeedIdsForFolder(selection.folderPath)
        if (!activeFolderFeeds.isNullOrEmpty()) return activeFolderFeeds
        return prefsRepo.getWidgetFeedIds()
    }

    internal fun syncTeamFolderWidgetFeeds(selection: TeamWidgetSelection) {
        val activeFolderFeeds = dbHelper.getActiveFeedIdsForFolder(selection.folderPath) ?: return
        if (activeFolderFeeds != prefsRepo.getWidgetFeedIds()) {
            prefsRepo.setWidgetFeedIds(activeFolderFeeds)
        }
    }

    companion object {
        @VisibleForTesting
        internal var executor: Executor = Executors.newSingleThreadExecutor()

        internal data class LaunchSpec(
            val targetActivity: Class<*>,
            val folderName: String?,
            val flags: Int,
            val storyHash: String?,
        )

        internal fun launchSpec(
            activeSelection: TeamWidgetSelection?,
            feedSet: FeedSet,
            storyHash: String?,
        ): LaunchSpec {
            val isFolderRoute = activeSelection != null && feedSet.isFolder
            return LaunchSpec(
                targetActivity = if (isFolderRoute) FolderItemsList::class.java else AllStoriesItemsList::class.java,
                folderName = if (isFolderRoute) activeSelection!!.folderPath else null,
                flags =
                    if (isFolderRoute) {
                        Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
                    } else {
                        Intent.FLAG_ACTIVITY_NEW_TASK
                    },
                storyHash = storyHash,
            )
        }

        internal fun buildLaunchIntent(
            context: Context,
            activeSelection: TeamWidgetSelection?,
            feedSet: FeedSet,
            storyHash: String?,
        ): Intent {
            val spec = launchSpec(activeSelection, feedSet, storyHash)
            return Intent(context, spec.targetActivity).apply {
                putExtra(ItemsList.EXTRA_FEED_SET, feedSet)
                spec.folderName?.let { putExtra(FolderItemsList.EXTRA_FOLDER_NAME, it) }
                spec.storyHash?.let {
                    putExtra(ItemsList.EXTRA_STORY_HASH, it)
                    putExtra(ItemsList.EXTRA_WIDGET_STORY, true)
                }
                addFlags(spec.flags)
            }
        }
    }
}
