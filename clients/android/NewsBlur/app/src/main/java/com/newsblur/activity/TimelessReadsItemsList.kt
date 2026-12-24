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
        val intentFs = intent?.getSerializableExtra(EXTRA_FEED_SET) as? com.newsblur.util.FeedSet
        TimelessReadsState.initializeForFeedSet(
            themeSlug = intentFs?.timelessThemeSlug,
            isArchive = prefsRepo.getIsArchive(),
        )
        super.onCreate(bundle)
        mountTimelessFilterBar()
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
                    lifecycleScope.launch(Dispatchers.IO) {
                        TimelessReadsState.updateInterest(networkClient, action, label)
                    }
                    restartReadingSession()
                },
                onAddCustomInterest = { label ->
                    lifecycleScope.launch(Dispatchers.IO) {
                        TimelessReadsState.updateInterest(networkClient, "add_custom", label)
                    }
                    restartReadingSession()
                },
            )
        }
    }
}
