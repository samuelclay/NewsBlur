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

    override fun onCreate(savedInstanceBundle: Bundle?) {
        super.onCreate(savedInstanceBundle)
        val themeName = TimelessReadsState.themeNameForSlug(this, fs?.timelessThemeSlug)
        val baseTitle = resources.getString(R.string.timeless_reads_title)
        val toolbarTitle = if (themeName != null) "$baseTitle — $themeName" else baseTitle
        UIUtils.setupToolbar(this, R.drawable.ic_timeless_reads, toolbarTitle, false)

        if (!parked) {
            val restoredHash = savedInstanceBundle?.getString(STATE_READING_HASH)
            if (!restoredHash.isNullOrBlank()) {
                currentHashFlow.value = restoredHash
                readingTimer.restore(
                    hash = restoredHash,
                    savedAccumulatedMs = savedInstanceBundle.getLong(STATE_READING_ACCUMULATED_MS, 0L),
                    savedMaxDepth = savedInstanceBundle.getFloat(STATE_READING_MAX_DEPTH, 0f),
                    nowMs = SystemClock.elapsedRealtime(),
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
        sampleActiveStoryScrollDepth()
        val snap = readingTimer.snapshot(SystemClock.elapsedRealtime()) ?: return
        outState.putString(STATE_READING_HASH, snap.storyHash)
        outState.putLong(STATE_READING_ACCUMULATED_MS, snap.accumulatedMs)
        outState.putFloat(STATE_READING_MAX_DEPTH, snap.maxDepth)
    }

    override fun onPageSelected(position: Int) {
        if (parked) {
            super.onPageSelected(position)
            return
        }
        val nextHash = currentStoryAt(position)?.storyHash
        if (!nextHash.isNullOrBlank() && readingTimer.isTracking(nextHash)) {
            // TimelessReadsReading.kt: Retain the active timer and maxDepth when configuration
            // changes reselect the same essay instead of emitting a premature bounce.
            super.onPageSelected(position)
            currentHashFlow.value = nextHash
            readingTimer.resume(SystemClock.elapsedRealtime())
            return
        }
        flushCurrentStoryTelemetry()
        super.onPageSelected(position)
        if (!nextHash.isNullOrBlank()) {
            currentHashFlow.value = nextHash
            readingTimer.start(nextHash, SystemClock.elapsedRealtime())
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
            sampleActiveStoryScrollDepth()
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
        sampleActiveStoryScrollDepth()
        readingTimer.pause(SystemClock.elapsedRealtime())
        super.onPause()
    }

    override fun onStop() {
        if (isFinishing) {
            flushCurrentStoryTelemetry()
        }
        super.onStop()
    }

    override fun onDestroy() {
        flushCurrentStoryTelemetry()
        super.onDestroy()
    }

    private fun sampleActiveStoryScrollDepth() {
        val activeHash = currentHashFlow.value ?: return
        val fragment = readingFragment ?: return
        if (fragment.story?.storyHash != activeHash) return
        val depth = fragment.currentScrollDepth() ?: return
        readingTimer.recordDepth(depth)
    }

    private fun flushCurrentStoryTelemetry() {
        sampleActiveStoryScrollDepth()
        val completed = readingTimer.finish(SystemClock.elapsedRealtime()) ?: return
        telemetryScope.launch {
            TimelessReadsState.sendTelemetry(
                networkClient,
                completed.storyHash,
                completed.elapsedMs,
                depth = completed.maxDepth,
                opened = true,
            )
        }
    }

    private fun mountFeedbackBar() {
        val root = findViewById<ViewGroup>(android.R.id.content)?.getChildAt(0) as? CoordinatorLayout ?: return
        val resolvedTheme = prefsRepo.getResolvedTheme(this)
        val composeView =
            ComposeView(this).apply {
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
                            onVote = { vote ->
                                lifecycleScope.launch(Dispatchers.IO) {
                                    TimelessReadsState.sendFeedback(networkClient, hash, vote)
                                }
                            },
                            onTopicAction = { action, label ->
                                lifecycleScope.launch(Dispatchers.IO) {
                                    TimelessReadsState.updateInterest(networkClient, action, label)
                                }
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
    }
}
