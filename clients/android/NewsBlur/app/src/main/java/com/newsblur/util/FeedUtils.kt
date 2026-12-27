package com.newsblur.util

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.text.TextUtils
import com.newsblur.NbApplication
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Classifier
import com.newsblur.domain.Feed
import com.newsblur.domain.Story
import com.newsblur.fragment.ReadingActionConfirmationFragment
import com.newsblur.network.APIConstants
import com.newsblur.network.APIConstants.NULL_STORY_TEXT
import com.newsblur.network.FolderApi
import com.newsblur.network.FolderPath
import com.newsblur.network.StoryApi
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.NbSyncManager
import com.newsblur.service.NbSyncManager.UPDATE_METADATA
import com.newsblur.service.NbSyncManager.UPDATE_SOCIAL
import com.newsblur.service.NbSyncManager.UPDATE_STATUS
import com.newsblur.service.NbSyncManager.UPDATE_STORY
import com.newsblur.service.SyncService
import com.newsblur.service.SyncServiceState
import com.newsblur.team.TeamMarkReadDialogFragment
import com.newsblur.team.TeamReadStatus
import com.newsblur.team.TeamStateStore
import com.newsblur.team.TeamText
import com.newsblur.util.FeedExt.disableNotification
import com.newsblur.util.FeedExt.setNotifyFocus
import com.newsblur.util.FeedExt.setNotifyUnread

class FeedUtils(
    private val dbHelper: BlurDatabaseHelper,
    private val folderApi: FolderApi,
    private val prefsRepo: PrefsRepo,
    private val syncServiceState: SyncServiceState,
    private val tryFeedStore: TryFeedStore,
    private val storyApi: StoryApi,
) {
    private enum class StoryReadRemoteMode {
        QUEUED,
        IMMEDIATE,
    }

    // this is gross, but the feedset can't hold a folder title
    // without being mistaken for a folder feed.
    // The alternative is to pass it through alongside all instances
    // of the feedset
    @JvmField
    var currentFolderName: String? = null

    fun prepareReadingSession(
        fs: FeedSet?,
        resetFirst: Boolean,
    ) {
        NBScope.executeAsyncTask(
            doInBackground = {
                try {
                    if (resetFirst) syncServiceState.resetReadingSession(dbHelper)
                    fs?.let { feedSet ->
                        if (feedSet.isDailyBriefing || feedSet.isTrending) {
                            return@let
                        }
                        synchronized(syncServiceState.pendingFeedMutex) {
                            val cursorFilters = CursorFilters(prefsRepo, feedSet)
                            if (feedSet != dbHelper.getSessionFeedSet()) {
                                Log.d(FeedUtils::class.simpleName, "preparing new reading session")
                                // the next fetch will be the start of a new reading session; clear it so it
                                // will be re-primed
                                dbHelper.clearStorySession()
                                // don't just rely on the auto-prepare code when fetching stories, it might be called
                                // after we insert our first page and not trigger
                                // FeedUtils.kt: a list in relevance order starts from its first page, with a new snapshot,
                                // never from stories cached in date order, which have no place among its groups.
                                if (cursorFilters.storyOrder != StoryOrder.RELEVANCE) {
                                    dbHelper.prepareReadingSession(fs, cursorFilters.stateFilter, cursorFilters.readFilter)
                                } else {
                                    syncServiceState.restartPaging(feedSet)
                                }
                                // note which feedset we are loading so we can trigger another reset when it changes
                                dbHelper.sessionFeedSet = fs
                                NbSyncManager.submitUpdate(UPDATE_STORY or UPDATE_STATUS)
                            }
                        }
                    }
                } catch (_: Exception) {
                    // this is a UI hinting call and might fail if the DB is being reset, but that is fine
                }
            },
        )
    }

    fun setStorySaved(
        storyHash: String?,
        saved: Boolean,
        context: Context,
        highlights: List<String>,
    ) {
        val userTags =
            buildList {
                currentFolderName?.let { add(it) }
            }
        setStorySaved(storyHash, saved, context, highlights, userTags)
    }

    fun setStorySaved(
        story: Story,
        saved: Boolean,
        context: Context,
        highlights: List<String>,
        userTags: List<String>,
    ) {
        setStorySaved(story.storyHash, saved, context, highlights, userTags)
    }

    private fun setStorySaved(
        storyHash: String?,
        saved: Boolean,
        context: Context,
        highlights: List<String>,
        userTags: List<String>,
    ) {
        if (storyHash == null) {
            Log.w(FeedUtils::class.java.name, "setStorySaved: storyHash is null")
            return
        }

        TimelessReadsState.recordStorySaved(storyHash, saved)

        NBScope.executeAsyncTask(
            doInBackground = {
                val ra =
                    if (saved) {
                        ReadingAction.SaveStory(storyHash, highlights, userTags)
                    } else {
                        ReadingAction.UnsaveStory(storyHash)
                    }
                ra.doLocal(dbHelper, prefsRepo)
                dbHelper.enqueueAction(ra)
            },
            onPostExecute = {
                syncUpdateStatus(UPDATE_STORY)
                triggerSync(context)
            },
        )
    }

    fun markStoryUnread(
        story: Story,
        context: Context,
    ) {
        NBScope.executeAsyncTask(
            doInBackground = {
                setStoryReadState(story, context, false)
            },
        )
    }

    @JvmOverloads
    fun markStoryAsRead(
        story: Story,
        context: Context,
        readTimesJson: String? = null,
    ) {
        NBScope.executeAsyncTask(
            doInBackground = {
                setStoryReadState(story, context, true, readTimesJson, StoryReadRemoteMode.QUEUED)
            },
        )
    }

    fun syncStoryAsRead(
        story: Story,
        context: Context,
        readTimesJson: String? = null,
    ) {
        NBScope.executeAsyncTask(
            doInBackground = {
                syncStoryAsReadNow(story, context, readTimesJson)
            },
        )
    }

    internal suspend fun syncStoryAsReadNow(
        story: Story,
        context: Context,
        readTimesJson: String? = null,
    ) {
        setStoryReadState(story, context, true, readTimesJson, StoryReadRemoteMode.IMMEDIATE)
    }

    private suspend fun setStoryReadState(
        story: Story,
        context: Context,
        read: Boolean,
        readTimesJson: String? = null,
        remoteMode: StoryReadRemoteMode = StoryReadRemoteMode.QUEUED,
    ) {
        val actionTime = System.currentTimeMillis()
        try {
            // this shouldn't throw errors, but crash logs suggest something is racing it for DB resources.
            // capture logs in hopes of finding the correlated action
            dbHelper.touchStory(story.storyHash)
        } catch (e: Exception) {
            Log.e(FeedUtils::class.java.name, "error touching story state in DB", e)
        }
        if (story.read == read) {
            if (read && remoteMode == StoryReadRemoteMode.IMMEDIATE && !readTimesJson.isNullOrBlank()) {
                submitReadTimesNow(context, readTimesJson)
            }
            return
        }

        // update unread state and unread counts in the local DB
        val readHashes = if (read) ClusterReadSelection.hashes(story, prefsRepo) else listOf(story.storyHash)
        val impactedFeeds = dbHelper.applyStoryReadHashes(readHashes, read, true)
        // FeedUtils.kt: a team story lists its reader at once, as the server will (TeamReadStatus.kt withReader), online
        // or not. Only a team's member reads team stories, so an account on no team does nothing more here.
        if (read && TeamStateStore.peek() != null) {
            prefsRepo.getUserId()?.toLongOrNull()?.let { viewerId ->
                dbHelper.addStoryTeamReader(readHashes, viewerId, actionTime / 1000L)
            }
        }
        syncUpdateStatus(UPDATE_STORY or UPDATE_METADATA)
        syncServiceState.addRecountCandidates(impactedFeeds)

        if (read) {
            syncStoryReadRemote(story.storyHash, readTimesJson, context, remoteMode, readHashes, actionTime)
        } else {
            dbHelper.enqueueAction(ReadingAction.MarkStoryUnread(story.storyHash))
            triggerSync(context)
        }
    }

    fun flushStoryReadTimes(
        context: Context,
        readTimesJson: String?,
        sendImmediately: Boolean = false,
    ) {
        if (readTimesJson.isNullOrBlank()) return

        NBScope.executeAsyncTask(
            doInBackground = {
                if (sendImmediately) {
                    submitReadTimesNow(context, readTimesJson)
                } else {
                    queueReadTimesForRetry(readTimesJson, context)
                }
            },
        )
    }

    internal suspend fun submitReadTimesNow(
        context: Context,
        readTimesJson: String,
    ) {
        val response = storyApi.submitReadTimes(readTimesJson)
        if (shouldQueueForRetry(response)) {
            queueReadTimesForRetry(readTimesJson, context)
        }
    }

    private suspend fun syncStoryReadRemote(
        storyHash: String,
        readTimesJson: String?,
        context: Context,
        remoteMode: StoryReadRemoteMode,
        readHashes: List<String>,
        actionTime: Long,
    ) {
        when (remoteMode) {
            StoryReadRemoteMode.QUEUED -> queueStoryReadForRetry(storyHash, readTimesJson, context, readHashes, actionTime)
            StoryReadRemoteMode.IMMEDIATE -> {
                val response = storyApi.markStoryAsRead(storyHash, readTimesJson)
                if (shouldQueueForRetry(response)) {
                    queueStoryReadForRetry(storyHash, readTimesJson, context, readHashes, actionTime)
                } else if (response != null && !response.isError) {
                    val hashes = response.storyHashes?.toList().orEmpty()
                    if (hashes.isNotEmpty()) {
                        syncServiceState.addRecountCandidates(dbHelper.applyStoryReadHashes(hashes, true, true, actionTime))
                        syncUpdateStatus(UPDATE_STORY or UPDATE_METADATA)
                    }
                }
            }
        }
    }

    private fun shouldQueueForRetry(response: NewsBlurResponse?): Boolean =
        response == null || response.isProtocolError

    private fun queueStoryReadForRetry(
        storyHash: String,
        readTimesJson: String?,
        context: Context,
        readHashes: List<String>,
        actionTime: Long,
    ) {
        dbHelper.enqueueAction(ReadingAction.MarkStoryRead(storyHash, readTimesJson, time = actionTime, relatedStoryHashes = readHashes))
        triggerSync(context)
    }

    private fun queueReadTimesForRetry(
        readTimesJson: String,
        context: Context,
    ) {
        dbHelper.enqueueAction(ReadingAction.ReportStoryReadTimes(readTimesJson))
        triggerSync(context)
    }

    fun markRead(
        activity: NbActivity,
        fs: FeedSet,
        olderThan: Long?,
        newerThan: Long?,
        choicesRid: Int,
    ) = markRead(activity, fs, olderThan, newerThan, choicesRid, null)

    /**
     * Marks some or all of the stories in a FeedSet as read for an activity, handling confirmation dialogues as necessary.
     */
    fun markRead(
        activity: NbActivity,
        fs: FeedSet,
        olderThan: Long?,
        newerThan: Long?,
        choicesRid: Int,
        callback: ReadingActionListener?,
    ) {
        val ra: ReadingAction =
            if (fs.isAllNormal && (olderThan != null || newerThan != null)) {
                // the mark-all-read API doesn't support range bounding, so we need to pass each and every
                // feed ID to the API instead.
                val newFeedSet = FeedSet.folder("all", dbHelper.allActiveFeeds)
                ReadingAction.MarkFeedRead(newFeedSet, olderThan, newerThan)
            } else {
                if (fs.isFolder) {
                    val feedIds = fs.multipleFeeds
                    val allActiveFeedIds = dbHelper.allActiveFeeds
                    val activeFeedIds: MutableSet<String> = HashSet()
                    activeFeedIds.addAll(feedIds)
                    activeFeedIds.retainAll(allActiveFeedIds)
                    val filteredFs = FeedSet.folder(fs.folderName, activeFeedIds)
                    ReadingAction.MarkFeedRead(filteredFs, olderThan, newerThan)
                } else {
                    ReadingAction.MarkFeedRead(fs, olderThan, newerThan)
                }
            }
        // is it okay to just do the mark? otherwise we will seek confirmation
        var doImmediate = true
        // if set, this message will be displayed instead of the options to actually mark read. used in
        // situations where marking all read is almost certainly not what the user wants to do
        var optionalOverrideMessage: String? = null
        if (olderThan != null || newerThan != null) {
            // if this is a range mark, check that option
            if (prefsRepo.isConfirmMarkRangeRead()) doImmediate = false
        } else {
            // if this is an all mark, check that option
            val confirmation = prefsRepo.getMarkAllReadConfirmation()
            if (confirmation.feedSetRequiresConfirmation(fs)) doImmediate = false
        }
        // marks hit all stories, even when filtering via search, so warn
        if (fs.searchQuery != null) {
            doImmediate = false
            optionalOverrideMessage = activity.resources.getString(R.string.search_mark_read_warning)
        }
        // FeedUtils.kt: a mark that reaches teammates asks the team's question instead, whatever the preference says,
        // and inside a search too: the mark covers the whole site or folder, which the question names.
        if (askTeamFirst(activity, ra, fs, olderThan != null || newerThan != null, callback)) return
        if (doImmediate) {
            doAction(ra, activity)
            callback?.onReadingActionCompleted()
        } else {
            val title: String? =
                when {
                    fs.isAllNormal -> {
                        activity.resources.getString(R.string.all_stories)
                    }

                    fs.isFolder -> {
                        fs.folderName
                    }

                    fs.isSingleSocial -> {
                        dbHelper.getSocialFeed(fs.singleSocialFeed.key)?.feedTitle ?: ""
                    }

                    else -> {
                        dbHelper.getFeed(fs.singleFeed)?.title ?: ""
                    }
                }
            val dialog = ReadingActionConfirmationFragment.newInstance(ra, title, optionalOverrideMessage, choicesRid, callback)
            dialog.show(activity.supportFragmentManager, "dialog")
        }
    }

    /**
     * Asks before a mark as read that reaches teammates (TeamMarkReadDialogFragment.kt) and returns true, or returns
     * false when it reaches none: no team site among its sites, or nobody but the reader reads them with the team. The
     * mark asked about carries what it marked, for the notice after it (TeamMarkNotices.kt). On no team it asks nothing.
     */
    fun askTeamFirst(
        activity: NbActivity,
        ra: ReadingAction,
        fs: FeedSet,
        range: Boolean,
        callback: ReadingActionListener?,
    ): Boolean {
        val team = TeamStateStore.peek() ?: return false
        if (ra !is ReadingAction.MarkFeedRead) return false
        val feedIds = if (ra.feedSet.isAllNormal) dbHelper.allActiveFeeds else ra.feedSet.allFeeds.orEmpty()
        val title =
            when {
                range -> null
                fs.isAllNormal -> activity.getString(R.string.all_stories)
                fs.isFolder -> FolderPath.leaf(fs.folderName)
                else -> dbHelper.getFeed(fs.singleFeed)?.title
            }
        val question = TeamReadStatus.markQuestion(feedIds, team.siteReaders, prefsRepo.getUserId()?.toLongOrNull(), title) ?: return false
        val scope =
            when {
                range -> TeamReadStatus.Scope.SOME
                fs.isAllNormal -> TeamReadStatus.Scope.EVERYTHING
                else -> TeamReadStatus.Scope.ALL
            }
        val asked = ra.copy(teamTitle = title, teamScope = scope.name, teamId = team.teamId, teamUserId = prefsRepo.getUserId())
        TeamMarkReadDialogFragment
            .newInstance(asked, TeamText(activity).markQuestion(question), callback != null)
            .show(activity.supportFragmentManager, "team_mark_read")
        return true
    }

    fun disableNotifications(
        context: Context,
        feed: Feed,
    ) {
        feed.disableNotification()
        updateFeedNotifications(context, feed)
    }

    fun enableUnreadNotifications(
        context: Context,
        feed: Feed,
    ) {
        feed.setNotifyUnread()
        updateFeedNotifications(context, feed)
        // DeviceNotifications.kt: the feed stays silent until this device has notifications on too.
        DeviceNotifications.turnOn(context, prefsRepo)
    }

    fun enableFocusNotifications(
        context: Context,
        feed: Feed,
    ) {
        feed.setNotifyFocus()
        updateFeedNotifications(context, feed)
        DeviceNotifications.turnOn(context, prefsRepo)
    }

    /**
     * Saves a site's notification setting as it is now: its channels and filter, and its frequency only when the
     * reader chose one (NotificationFrequency.kt), since a request without it keeps the frequency the server has. With
     * every channel off, the server deletes the setting, frequency and all, so the feed forgets its frequency too.
     */
    fun updateFeedNotifications(
        context: Context,
        feed: Feed,
        chosenFrequency: String? = null,
    ) {
        if (feed.notificationTypes.isNullOrEmpty()) feed.notificationFrequency = null
        NBScope.executeAsyncTask(
            doInBackground = {
                dbHelper.updateFeed(feed)
                val ra = ReadingAction.SetNotify(feed.feedId, feed.notificationTypes, feed.notificationFilter, chosenFrequency)
                doAction(ra, context)
            },
        )
    }

    fun doAction(
        ra: ReadingAction?,
        context: Context,
    ) {
        requireNotNull(ra) { "ReadingAction must not be null" }
        NBScope.executeAsyncTask(
            doInBackground = {
                dbHelper.enqueueAction(ra)
                val impact = ra.doLocal(dbHelper, prefsRepo)
                syncUpdateStatus(impact)
                triggerSync(context)
            },
        )
    }

    fun updateClassifier(
        feedId: String?,
        classifier: Classifier?,
        fs: FeedSet?,
        // The story trainer's story, which a Hide Text change refetches first (util/ReadingAction.kt).
        storyHash: String?,
        context: Context,
    ) {
        val ra = ReadingAction.UpdateIntel(feedId, classifier, fs, storyHash)
        doAction(ra, context)
    }

    fun renameFeed(
        context: Context,
        feedId: String,
        newFeedName: String,
    ) {
        val ra = ReadingAction.RenameFeed(feedId, newFeedName)
        dbHelper.enqueueAction(ra)
        val impact = ra.doLocal(dbHelper, prefsRepo)
        syncUpdateStatus(impact)
        syncServiceState.forceFeedsFolders()
        triggerSync(context)
    }

    fun sendStoryUrl(
        story: Story?,
        context: Context,
    ) {
        if (story == null) return
        val intent = Intent(Intent.ACTION_SEND)
        intent.type = "text/plain"
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        intent.putExtra(Intent.EXTRA_SUBJECT, story.title)
        intent.putExtra(Intent.EXTRA_TEXT, story.permalink)
        context.startActivity(Intent.createChooser(intent, "Send using"))
    }

    fun sendStoryQuote(
        story: Story?,
        quote: String,
        context: Context,
    ) {
        val formatted = ShareQuoteHelper.formatSendQuoteText(quote, story?.title, story?.permalink)
        if (formatted.isEmpty()) return
        val intent = Intent(Intent.ACTION_SEND)
        intent.type = "text/plain"
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (!story?.title.isNullOrEmpty()) {
            intent.putExtra(Intent.EXTRA_SUBJECT, UIUtils.fromHtml(story!!.title).toString())
        }
        intent.putExtra(Intent.EXTRA_TEXT, formatted)
        context.startActivity(Intent.createChooser(intent, context.getString(R.string.menu_send_to)))
    }

    fun sendStoryFull(
        story: Story?,
        context: Context,
    ) {
        if (story == null) return
        var body = getStoryText(story.storyHash)
        if (body.isNullOrEmpty() || body == NULL_STORY_TEXT) {
            body = getStoryContent(story.storyHash)
        }
        val intent = Intent(Intent.ACTION_SEND)
        intent.type = "text/plain"
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        intent.putExtra(Intent.EXTRA_SUBJECT, story.title)
        intent.putExtra(
            Intent.EXTRA_TEXT,
            String.format(context.resources.getString(R.string.send_full), story.title, story.permalink, UIUtils.fromHtml(body)),
        )
        context.startActivity(Intent.createChooser(intent, "Send using"))
    }

    fun replyToComment(
        storyId: String?,
        feedId: String?,
        commentUserId: String?,
        replyText: String?,
        context: Context,
    ) {
        val ra = ReadingAction.ReplyToComment(storyId, feedId, commentUserId, replyText)
        dbHelper.enqueueAction(ra)
        ra.doLocal(dbHelper, prefsRepo)
        syncUpdateStatus(UPDATE_SOCIAL)
        triggerSync(context)
    }

    fun updateReply(
        context: Context,
        story: Story,
        commentUserId: String?,
        replyId: String?,
        replyText: String?,
    ) {
        val ra = ReadingAction.EditReply(story.id, story.feedId, commentUserId, replyId, replyText)
        dbHelper.enqueueAction(ra)
        ra.doLocal(dbHelper, prefsRepo)
        syncUpdateStatus(UPDATE_SOCIAL)
        triggerSync(context)
    }

    fun deleteReply(
        context: Context,
        story: Story,
        commentUserId: String?,
        replyId: String?,
    ) {
        val ra = ReadingAction.DeleteReply(story.id, story.feedId, commentUserId, replyId)
        dbHelper.enqueueAction(ra)
        ra.doLocal(dbHelper, prefsRepo)
        syncUpdateStatus(UPDATE_SOCIAL)
        triggerSync(context)
    }

    fun moveFeedToFolders(
        context: Context,
        feedId: String?,
        toFolders: Set<String>,
        inFolders: Set<String>,
    ) {
        if (toFolders.isEmpty()) return
        NBScope.executeAsyncTask(
            doInBackground = {
                folderApi.moveFeedToFolders(feedId, toFolders, inFolders)
            },
            onPostExecute = {
                syncServiceState.forceFeedsFolders()
                triggerSync(context)
            },
        )
    }

    fun muteFeeds(
        context: Context,
        feedIds: Set<String>,
    ) {
        updateFeedActiveState(context, feedIds, false)
    }

    fun unmuteFeeds(
        context: Context,
        feedIds: Set<String>,
    ) {
        updateFeedActiveState(context, feedIds, true)
    }

    private fun updateFeedActiveState(
        context: Context,
        feedIds: Set<String>,
        active: Boolean,
    ) {
        NBScope.executeAsyncTask(
            doInBackground = {
                // Use individual feed mute/unmute actions for safety
                // This prevents accidentally muting other feeds if the local feed list is incomplete
                for (feedId in feedIds) {
                    val ra: ReadingAction =
                        if (active) {
                            ReadingAction.UnmuteFeed(feedId)
                        } else {
                            ReadingAction.MuteFeed(feedId)
                        }

                    dbHelper.enqueueAction(ra)
                    ra.doLocal(dbHelper, prefsRepo)
                }
            },
            onPostExecute = {
                syncUpdateStatus(UPDATE_METADATA)
                triggerSync(context)
            },
        )
    }

    fun instaFetchFeed(
        context: Context,
        feedId: String?,
    ) {
        val ra = ReadingAction.InstaFetch(feedId)
        dbHelper.enqueueAction(ra)
        ra.doLocal(dbHelper, prefsRepo)
        syncUpdateStatus(UPDATE_METADATA)
        triggerSync(context)
    }

    fun getStoryText(hash: String?): String? = dbHelper.getStoryText(hash)

    fun getStoryContent(hash: String?): String? = dbHelper.getStoryContent(hash)

    fun getStoryThumbnailUrl(hash: String?): String? = dbHelper.getStoryThumbnailUrl(hash)

    /**
     * Because story objects have to join on the feeds table to get feed metadata, there are times
     * where standalone stories are missing this info and it must be re-fetched.  This is costly
     * and should be avoided where possible.
     */
    fun getFeedTitle(feedId: String?): String? = dbHelper.getFeed(feedId)?.title ?: tryFeedStore.get()?.takeIf { it.feedId == feedId }?.title

    fun getFeed(feedId: String?): Feed? = dbHelper.getFeed(feedId) ?: tryFeedStore.get()?.takeIf { it.feedId == feedId }

    // FeedUtils.kt resolves site links in batched SQLite queries for Terminal mixed-feed rows, falling back to tryFeedStore.
    fun getFeedLinks(feedIds: Collection<String>): Map<String, String> {
        if (feedIds.isEmpty()) return emptyMap()
        val links = dbHelper.getFeedLinks(feedIds)
        val tryFeed = tryFeedStore.get()
        if (tryFeed == null || tryFeed.feedId !in feedIds || tryFeed.feedId in links) {
            return links
        }
        val tryLink = tryFeed.feedLink?.takeIf { it.isNotEmpty() } ?: tryFeed.address.orEmpty()
        return HashMap(links).apply { put(tryFeed.feedId, tryLink) }
    }

    fun getActiveFeedIds(): Set<String> = dbHelper.getAllActiveFeeds()

    fun openStatistics(
        context: Context?,
        prefsRepo: PrefsRepo,
        feedId: String,
    ) {
        val url = APIConstants.buildUrl(APIConstants.PATH_FEED_STATISTICS + feedId)
        UIUtils.handleUri(context, prefsRepo, Uri.parse(url))
    }

    fun syncUpdateStatus(update: Int) {
        if (NbApplication.isAppForeground) {
            NbSyncManager.submitUpdate(update)
        }
    }

    companion object {
        @JvmStatic
        fun triggerSync(context: Context) {
            // NB: when our minSDKversion hits 28, it could be possible to start the service via the JobScheduler
            // with the setImportantWhileForeground() flag via an enqueue() and get rid of all legacy startService
            // code paths
            try {
                val i = Intent(context, SyncService::class.java)
                context.startService(i)
            } catch (e: IllegalStateException) {
                // BackgroundServiceStartNotAllowedException
                Log.e(this, "triggerSync error: ${e.message}")
            }
        }

        /**
         * Infer the feed ID for a story from the story's hash.  Useful for APIs
         * that takes a feed ID and story ID and only the story hash is known.
         *
         * TODO: this has a smell to it. can't all APIs just accept story hashes?
         */
        @JvmStatic
        fun inferFeedId(storyHash: String?): String? {
            val parts = TextUtils.split(storyHash, ":")
            return if (parts.size != 2) null else parts[0]
        }

        /**
         * Copy of TextUtils.equals because of Java for unit tests
         */
        @JvmStatic
        fun textUtilsEquals(
            a: CharSequence?,
            b: CharSequence?,
        ): Boolean {
            if (a === b) return true
            return if (a != null && b != null && a.length == b.length) {
                if (a is String && b is String) {
                    a == b
                } else {
                    for (i in a.indices) {
                        if (a[i] != b[i]) return false
                    }
                    true
                }
            } else {
                false
            }
        }
    }
}
