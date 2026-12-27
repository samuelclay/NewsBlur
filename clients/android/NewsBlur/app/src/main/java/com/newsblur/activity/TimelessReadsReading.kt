package com.newsblur.activity

import android.os.Bundle
import android.os.SystemClock
import android.view.Gravity
import android.view.ViewGroup
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.platform.ComposeView
import androidx.coordinatorlayout.widget.CoordinatorLayout
import androidx.lifecycle.lifecycleScope
import com.newsblur.R
import com.newsblur.compose.TimelessStoryFeedbackBar
import com.newsblur.domain.Story
import com.newsblur.network.NetworkClient
import com.newsblur.util.TimelessReadingTimer
import com.newsblur.util.TimelessReadsState
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * TimelessReadsReading.kt displays Timeless Reads essays with a themed More like this / Less like
 * this + topic steering bar and reports dwell telemetry to /timeless/telemetry.
 */
@AndroidEntryPoint
class TimelessReadsReading : Reading() {
    @Inject
    lateinit var networkClient: NetworkClient

    private val currentHashFlow = MutableStateFlow<String?>(null)
    private val readingTimer = TimelessReadingTimer()
    private val telemetryScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var isRecreating = false

    override fun onCreate(savedInstanceBundle: Bundle?) {
        super.onCreate(savedInstanceBundle)
        val themeSlug = fs?.timelessThemeSlug
        val themeName = TimelessReadsState.themeNameForSlug(this, themeSlug)
        val baseTitle = resources.getString(R.string.timeless_reads_title)
        val toolbarTitle = if (themeName != null) "$baseTitle — $themeName" else baseTitle
        val pill = TimelessReadsState.buildThemePillDrawable(this, themeSlug, prefsRepo.getResolvedTheme(this))
        if (pill != null) {
            UIUtils.setupToolbar(this, pill, toolbarTitle, false)
        } else {
            UIUtils.setupToolbar(this, R.drawable.ic_timeless_reads, toolbarTitle, false)
        }

        TimelessReadsState.attachReadingTimer(readingTimer)

        if (!parked) {
            val restoredHash = savedInstanceBundle?.getString(STATE_READING_HASH)
            if (!restoredHash.isNullOrBlank()) {
                currentHashFlow.value = restoredHash
                readingTimer.restore(
                    hash = restoredHash,
                    savedAccumulatedMs = savedInstanceBundle.getLong(STATE_READING_ACCUMULATED_MS, 0L),
                    savedMaxDepth = savedInstanceBundle.getFloat(STATE_READING_MAX_DEPTH, 0f),
                    nowMs = SystemClock.elapsedRealtime(),
                    savedStartedSaved = savedInstanceBundle.getBoolean(STATE_READING_STARTED_SAVED, false),
                    savedStartedShared = savedInstanceBundle.getBoolean(STATE_READING_STARTED_SHARED, false),
                    savedCurrentSaved = savedInstanceBundle.getBoolean(STATE_READING_SAVED, false),
                    savedCurrentShared = savedInstanceBundle.getBoolean(STATE_READING_SHARED, false),
                    savedBaselineHydrated = savedInstanceBundle.getBoolean(STATE_READING_BASELINE_HYDRATED, true),
                )
            } else {
                val initialHash = intent?.getStringExtra(EXTRA_STORY_HASH)
                if (!initialHash.isNullOrBlank()) {
                    currentHashFlow.value = initialHash
                    readingTimer.start(initialHash, SystemClock.elapsedRealtime())
                }
            }
        }

        mountFeedbackBar()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        sampleActiveStoryState()
        val snap = readingTimer.snapshot(SystemClock.elapsedRealtime()) ?: return
        outState.putString(STATE_READING_HASH, snap.storyHash)
        outState.putLong(STATE_READING_ACCUMULATED_MS, snap.accumulatedMs)
        outState.putFloat(STATE_READING_MAX_DEPTH, snap.maxDepth)
        outState.putBoolean(STATE_READING_STARTED_SAVED, snap.startedSaved)
        outState.putBoolean(STATE_READING_STARTED_SHARED, snap.startedShared)
        outState.putBoolean(STATE_READING_SAVED, snap.saved)
        outState.putBoolean(STATE_READING_SHARED, snap.shared)
        outState.putBoolean(STATE_READING_BASELINE_HYDRATED, snap.baselineHydrated)
    }

    override fun onPageSelected(position: Int) {
        if (parked) {
            super.onPageSelected(position)
            return
        }
        val nextStory = currentStoryAt(position)
        val nextHash = nextStory?.storyHash
        if (!nextHash.isNullOrBlank() && readingTimer.isTracking(nextHash)) {
            // TimelessReadsReading.kt: Retain the active timer and maxDepth when configuration
            // changes reselect the same essay instead of emitting a premature bounce.
            super.onPageSelected(position)
            currentHashFlow.value = nextHash
            readingTimer.hydrateBaseline(
                hash = nextHash,
                initialSaved = nextStory.starred,
                initialShared = isStorySharedByCurrentUser(nextStory),
            )
            readingTimer.resume(SystemClock.elapsedRealtime())
            return
        }
        flushCurrentStoryTelemetry()
        super.onPageSelected(position)
        if (!nextHash.isNullOrBlank()) {
            currentHashFlow.value = nextHash
            readingTimer.start(
                hash = nextHash,
                nowMs = SystemClock.elapsedRealtime(),
                initialSaved = nextStory.starred,
                initialShared = isStorySharedByCurrentUser(nextStory),
            )
        }
    }

    override fun park() {
        // TimelessReadsReading.kt: Flush and clear the Timeless dwell timer when the split
        // reader is parked behind another feed so hidden browsing time is never credited to it.
        flushCurrentStoryTelemetry()
        currentHashFlow.value = null
        super.park()
    }

    override fun scrollChanged(
        hPos: Int,
        vPos: Int,
        currentWidth: Int,
        currentHeight: Int,
    ) {
        super.scrollChanged(hPos, vPos, currentWidth, currentHeight)
        if (!parked) {
            sampleActiveStoryState()
        }
    }

    override fun onResume() {
        super.onResume()
        if (parked) return
        readingTimer.resume(SystemClock.elapsedRealtime())
    }

    override fun onPause() {
        // TimelessReadsReading.kt pauses active dwell accounting on temporary backgrounding
        // instead of emitting a partial bounce observation before the reader returns.
        sampleActiveStoryState()
        readingTimer.pause(SystemClock.elapsedRealtime())
        super.onPause()
    }

    override fun recreate() {
        // TimelessReadsReading.kt: Theme changes call UIUtils.restartActivity -> Activity.recreate(),
        // which preserves the timer via onSaveInstanceState; suppress onDestroy flushing so the
        // replacement activity finishes the single observation instead of recording a premature bounce.
        isRecreating = true
        super.recreate()
    }

    override fun onStop() {
        if (isFinishing) {
            flushCurrentStoryTelemetry()
        }
        super.onStop()
    }

    override fun onDestroy() {
        if (TimelessReadingTimer.shouldFlushOnDestroy(isChangingConfigurations, isRecreating)) {
            flushCurrentStoryTelemetry()
        }
        TimelessReadsState.detachReadingTimer(readingTimer)
        super.onDestroy()
    }

    private fun isStorySharedByCurrentUser(story: Story?): Boolean {
        val userId = prefsRepo.getUserId()
        if (userId.isNullOrBlank()) return false
        return story?.sharedUserIds?.any { it == userId } == true
    }

    private fun sampleActiveStoryState() {
        val activeHash = currentHashFlow.value ?: return
        val fragment = readingFragment ?: return
        val story = fragment.story ?: return
        if (story.storyHash != activeHash) return
        readingTimer.syncObservedState(
            hash = activeHash,
            observedSaved = story.starred,
            observedShared = isStorySharedByCurrentUser(story),
        )
        val depth = fragment.currentScrollDepth() ?: return
        readingTimer.recordDepth(depth)
    }

    private fun flushCurrentStoryTelemetry() {
        sampleActiveStoryState()
        val completed = readingTimer.finish(SystemClock.elapsedRealtime()) ?: return
        telemetryScope.launch {
            TimelessReadsState.sendTelemetry(
                networkClient,
                completed.storyHash,
                completed.elapsedMs,
                depth = completed.maxDepth,
                opened = true,
                saved = completed.saved,
                shared = completed.shared,
                newlyActed = completed.newlyActed,
            )
        }
    }

    private fun mountFeedbackBar() {
        val root = findViewById<ViewGroup>(android.R.id.content)?.getChildAt(0) as? CoordinatorLayout ?: return
        val resolvedTheme = prefsRepo.getResolvedTheme(this)
        val composeView =
            ComposeView(this).apply {
                id = R.id.timeless_feedback_bar
                addOnLayoutChangeListener { _, _, top, _, bottom, _, oldTop, _, oldBottom ->
                    if (top != oldTop || bottom != oldBottom) {
                        // TimelessReadsReading.kt: Prompt EdgeToEdgeUtil's reader footer inset pass
                        // whenever the Timeless feedback bar's height or visibility changes.
                        window.decorView.invalidate()
                    }
                }
                setContent {
                    val activeHash by currentHashFlow.collectAsState()
                    val metaVersion by TimelessReadsState.metaVersion.collectAsState()
                    val profile by TimelessReadsState.profile.collectAsState()
                    val hash = activeHash
                    if (!hash.isNullOrBlank()) {
                        // metaVersion triggers recomposition when local votes or story metadata arrive
                        val meta = metaVersion.let { TimelessReadsState.getStoryMeta(hash) }
                        TimelessStoryFeedbackBar(
                            theme = resolvedTheme,
                            meta = meta,
                            profile = profile,
                            canSteerTopics =
                                TimelessReadsState.canSteerStoryTopics(profile, prefsRepo.getIsArchive()),
                            onVote = { vote ->
                                lifecycleScope.launch(Dispatchers.IO) {
                                    TimelessReadsState.sendFeedback(networkClient, hash, vote)
                                }
                            },
                            onTopicAction = { action, label ->
                                lifecycleScope.launch {
                                    val updated =
                                        kotlinx.coroutines.withContext(Dispatchers.IO) {
                                            TimelessReadsState.updateInterest(networkClient, action, label)
                                        }
                                    if (!updated && TimelessReadsState.profile.value.archiveRequired) {
                                        UIUtils.startSubscriptionActivity(this@TimelessReadsReading)
                                    }
                                }
                            },
                            onRequireArchive = {
                                UIUtils.startSubscriptionActivity(this@TimelessReadsReading)
                            },
                        )
                    }
                }
            }
        val params =
            CoordinatorLayout.LayoutParams(
                CoordinatorLayout.LayoutParams.MATCH_PARENT,
                CoordinatorLayout.LayoutParams.WRAP_CONTENT,
            ).apply {
                gravity = Gravity.BOTTOM
                bottomMargin = UIUtils.dp2px(this@TimelessReadsReading, 64)
            }
        root.addView(composeView, params)
    }

    companion object {
        private const val STATE_READING_HASH = "timeless_reading_hash"
        private const val STATE_READING_ACCUMULATED_MS = "timeless_reading_accumulated_ms"
        private const val STATE_READING_MAX_DEPTH = "timeless_reading_max_depth"
        private const val STATE_READING_STARTED_SAVED = "timeless_reading_started_saved"
        private const val STATE_READING_STARTED_SHARED = "timeless_reading_started_shared"
        private const val STATE_READING_SAVED = "timeless_reading_saved"
        private const val STATE_READING_SHARED = "timeless_reading_shared"
        private const val STATE_READING_BASELINE_HYDRATED = "timeless_reading_baseline_hydrated"
    }
}
