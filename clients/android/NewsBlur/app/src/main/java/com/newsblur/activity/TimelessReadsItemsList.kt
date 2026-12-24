package com.newsblur.activity

import android.os.Bundle
import android.view.View
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.lifecycleScope
import com.newsblur.compose.TimelessFilterBar
import com.newsblur.network.NetworkClient
import com.newsblur.util.TimelessReadsState
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

/**
 * TimelessReadsItemsList.kt hosts the Timeless Reads story list and mounts the Compose
 * TimelessFilterBar (semantic/keyword search, sort, reading time, and boost/mute steering)
 * inside activity_itemslist.xml.
 */
@AndroidEntryPoint
class TimelessReadsItemsList : ItemsList() {
    @Inject
    lateinit var networkClient: NetworkClient

    override fun onCreate(bundle: Bundle?) {
        super.onCreate(bundle)
        mountTimelessFilterBar()
    }

    override fun onBeforePrepareReadingSession() {
        // TimelessReadsItemsList.kt: Run after super.onCreate() Hilt injection so prefsRepo is
        // initialized before configuring filter state and starting the first Timeless fetch.
        TimelessReadsState.initializeForFeedSet(
            themeSlug = fs?.timelessThemeSlug,
            isArchive = prefsRepo.getIsArchive(),
        )
    }

    private fun mountTimelessFilterBar() {
        val composeView = binding.itemlistTimelessFilterCompose
        composeView.visibility = View.VISIBLE
        val resolvedTheme = prefsRepo.getResolvedTheme(this)
        composeView.setContent {
            val filters by TimelessReadsState.filters.collectAsState()
            val profile by TimelessReadsState.profile.collectAsState()
            TimelessFilterBar(
                theme = resolvedTheme,
                filters = filters,
                profile = profile,
                onSortSelected = { sort ->
                    TimelessReadsState.setSort(sort)
                    restartReadingSession()
                },
                onReadingTimeSelected = { bucket ->
                    TimelessReadsState.setReadingTime(bucket)
                    restartReadingSession()
                },
                onQuerySubmitted = { query ->
                    TimelessReadsState.setQuery(query)
                    fs?.setSearchQuery(query.ifBlank { null })
                    restartReadingSession()
                },
                onToggleTag = { tag ->
                    TimelessReadsState.toggleTag(tag)
                    restartReadingSession()
                },
                onTopicAction = { action, label ->
                    lifecycleScope.launch {
                        // TimelessReadsItemsList.kt: Await the server profile update before restarting
                        // the reading session so /timeless/stories does not return a stale profile.
                        withContext(Dispatchers.IO) {
                            TimelessReadsState.updateInterest(networkClient, action, label)
                        }
                        restartReadingSession()
                    }
                },
                onAddCustomInterest = { label ->
                    lifecycleScope.launch {
                        withContext(Dispatchers.IO) {
                            TimelessReadsState.updateInterest(networkClient, "add_custom", label)
                        }
                        restartReadingSession()
                    }
                },
            )
        }
    }
}
