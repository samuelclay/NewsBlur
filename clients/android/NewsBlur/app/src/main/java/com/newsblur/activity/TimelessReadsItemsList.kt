package com.newsblur.activity

import android.view.View
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.platform.ComposeView
import androidx.lifecycle.lifecycleScope
import com.newsblur.compose.TimelessFilterBar
import com.newsblur.network.NetworkClient
import com.newsblur.util.FeedSet
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.TimelessReadsState
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * TimelessReadsItemsList.kt is the dedicated phone/direct-launch activity for Timeless Reads and
 * provides the shared Compose filter-bar mounting helper used by ItemsList.java on both creation
 * and tablet in-place list switching (switchStoryList).
 */
@AndroidEntryPoint
class TimelessReadsItemsList : ItemsList() {
    companion object {
        @JvmStatic
        fun syncFilterBar(
            activity: ItemsList,
            composeView: ComposeView,
            fs: FeedSet?,
            networkClient: NetworkClient,
            resolvedTheme: ThemeValue,
        ) {
            if (fs == null || !fs.isTimelessReads) {
                composeView.setContent {}
                composeView.visibility = View.GONE
                return
            }
            composeView.visibility = View.VISIBLE
            composeView.setContent {
                val filters by TimelessReadsState.filters.collectAsState()
                val profile by TimelessReadsState.profile.collectAsState()
                TimelessFilterBar(
                    theme = resolvedTheme,
                    filters = filters,
                    profile = profile,
                    onSortSelected = { sort ->
                        TimelessReadsState.setSort(sort)
                        activity.restartReadingSession()
                    },
                    onReadingTimeSelected = { bucket ->
                        TimelessReadsState.setReadingTime(bucket)
                        activity.restartReadingSession()
                    },
                    onQuerySubmitted = { query ->
                        TimelessReadsState.setQuery(query)
                        activity.syncSearchQueryFromTimelessBar(query)
                        activity.restartReadingSession()
                    },
                    onToggleTag = { tag ->
                        TimelessReadsState.toggleTag(tag)
                        activity.restartReadingSession()
                    },
                    onTopicAction = { action, label ->
                        activity.lifecycleScope.launch {
                            // TimelessReadsItemsList.kt: Await the server profile update before restarting
                            // the reading session so /timeless/stories does not return a stale profile.
                            withContext(Dispatchers.IO) {
                                TimelessReadsState.updateInterest(networkClient, action, label)
                            }
                            activity.restartReadingSession()
                        }
                    },
                    onAddCustomInterest = { label ->
                        activity.lifecycleScope.launch {
                            withContext(Dispatchers.IO) {
                                TimelessReadsState.updateInterest(networkClient, "add_custom", label)
                            }
                            activity.restartReadingSession()
                        }
                    },
                    onDeleteRecentSearch = { query, clearAll ->
                        activity.lifecycleScope.launch(Dispatchers.IO) {
                            TimelessReadsState.deleteSearchHistory(
                                networkClient = networkClient,
                                query = query,
                                clearAll = clearAll,
                            )
                        }
                    },
                )
            }
        }
    }
}
