package com.newsblur.viewModel

import android.content.Context
import android.database.Cursor
import android.os.CancellationSignal
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonObject
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Feed
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamNotifyYours
import com.newsblur.team.TeamNotifyYoursSource
import com.newsblur.team.TeamRequests
import com.newsblur.team.TeamState
import com.newsblur.team.TeamStateStore
import com.newsblur.util.FeedUtils
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

@HiltViewModel
class NotificationsViewModel
    @Inject
    constructor(
        private val dbHelper: BlurDatabaseHelper,
        private val feedUtils: FeedUtils,
        private val teamApi: TeamApi,
        private val prefsRepo: PrefsRepo,
    ) : ViewModel() {
        private val cancellationSignal = CancellationSignal()

        private val _feeds = MutableStateFlow<Map<String, Feed>>(emptyMap())
        val feeds: StateFlow<Map<String, Feed>> = _feeds.asStateFlow()

        // NotificationsViewModel.kt: one more each time the team's parts of the screen change (TeamNotifyYoursSource.kt).
        private val _drawn = MutableStateFlow(0)
        val drawn: StateFlow<Int> = _drawn.asStateFlow()

        /** The team the person holds a seat on, read with the feeds; null on no team. */
        @Volatile
        var team: TeamState? = null
            private set

        /** A teammate's own team notifications: choices, the own setting on team sites, and "Your checkup". */
        val yours =
            TeamNotifyYoursSource(
                viewModelScope,
                object : TeamNotifyYoursSource.Host {
                    override fun teamId(): Long? = team?.teamId

                    override fun viewerId(): Long? = prefsRepo.getUserId()?.toLongOrNull()

                    override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = teamApi.send(request)

                    override suspend fun lay(map: JsonObject) {
                        withContext(Dispatchers.IO) { TeamNotifyYours.layOnFeeds(dbHelper, map) }
                        _feeds.emit(withContext(Dispatchers.IO) { readFeeds() })
                    }

                    override fun changed() {
                        _drawn.value += 1
                    }
                },
            )

        init {
            viewModelScope.launch {
                // NotificationsViewModel.kt: "Your checkup" is asked for once each time the screen opens, after the
                // team is read; an account on no team asks nothing.
                team = withContext(Dispatchers.IO) { TeamStateStore.current(dbHelper, prefsRepo) }
                _feeds.emit(withContext(Dispatchers.IO) { readFeeds() })
                yours.screenOpened()
            }
        }

        /** Saves the feed's notification setting; chosenFrequency only when the reader chose How often (NotificationFrequency.kt). */
        fun updateFeed(
            context: Context,
            feed: Feed,
            chosenFrequency: String? = null,
        ) {
            viewModelScope.launch(Dispatchers.IO) {
                feedUtils.updateFeedNotifications(context, feed, chosenFrequency)
            }
        }

        private fun readFeeds(): Map<String, Feed> =
            dbHelper.getFeedsCursor(cancellationSignal).use { cursor ->
                extractFeeds(cursor).filterValues(notificationFeedFilter)
            }

        private fun extractFeeds(cursor: Cursor): Map<String, Feed> =
            buildMap {
                if (!cursor.isBeforeFirst) return@buildMap

                while (cursor.moveToNext()) {
                    val feed = Feed.fromCursor(cursor)
                    this[feed.feedId] = feed
                }
            }

        // NotificationsViewModel.kt: the sites with a setting of the person's, and the team sites, whose rules the
        // screen shows even where the person has no setting of their own (TeamNotifyYours.listedAmongOwn).
        private val notificationFeedFilter: (Feed) -> Boolean = {
            it.active && (!it.notificationFilter.isNullOrBlank() || TeamNotifyYours.isTeamSite(it))
        }

        override fun onCleared() {
            cancellationSignal.cancel()
            super.onCleared()
        }
    }
