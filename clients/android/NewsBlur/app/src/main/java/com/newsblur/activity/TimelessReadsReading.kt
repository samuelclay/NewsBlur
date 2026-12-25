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
import com.newsblur.util.TimelessReadsState
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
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
    private var activeStoryStartedMs: Long = 0L
    private var activeStoryMaxDepth: Float = 0f

    override fun onCreate(savedInstanceBundle: Bundle?) {
        super.onCreate(savedInstanceBundle)
        val themeName = TimelessReadsState.themeNameForSlug(this, fs?.timelessThemeSlug)
        val baseTitle = resources.getString(R.string.timeless_reads_title)
        val toolbarTitle = if (themeName != null) "$baseTitle — $themeName" else baseTitle
        UIUtils.setupToolbar(this, R.drawable.ic_timeless_reads, toolbarTitle, false)

        val initialHash = intent?.getStringExtra(EXTRA_STORY_HASH)
        if (!initialHash.isNullOrBlank()) {
            currentHashFlow.value = initialHash
            activeStoryStartedMs = SystemClock.elapsedRealtime()
            activeStoryMaxDepth = 0f
        }

        mountFeedbackBar()
    }

    override fun onPageSelected(position: Int) {
        flushCurrentStoryTelemetry()
        super.onPageSelected(position)
        val nextHash = currentStoryAt(position)?.storyHash
        if (!nextHash.isNullOrBlank()) {
            currentHashFlow.value = nextHash
            activeStoryStartedMs = SystemClock.elapsedRealtime()
            activeStoryMaxDepth = 0f
        }
    }

    override fun scrollChanged(
        hPos: Int,
        vPos: Int,
        currentWidth: Int,
        currentHeight: Int,
    ) {
        super.scrollChanged(hPos, vPos, currentWidth, currentHeight)
        sampleActiveStoryScrollDepth()
    }

    override fun onResume() {
        super.onResume()
        if (!currentHashFlow.value.isNullOrBlank() && activeStoryStartedMs <= 0L) {
            activeStoryStartedMs = SystemClock.elapsedRealtime()
        }
    }

    override fun onPause() {
        flushCurrentStoryTelemetry(resetTimer = false)
        super.onPause()
    }

    private fun sampleActiveStoryScrollDepth() {
        val activeHash = currentHashFlow.value ?: return
        val fragment = readingFragment ?: return
        if (fragment.story?.storyHash != activeHash) return
        val depth = fragment.currentScrollDepth() ?: return
        if (depth > activeStoryMaxDepth) {
            activeStoryMaxDepth = depth
        }
    }

    private fun flushCurrentStoryTelemetry(resetTimer: Boolean = true) {
        val hash = currentHashFlow.value ?: return
        if (activeStoryStartedMs <= 0L) return
        sampleActiveStoryScrollDepth()
        val elapsedMs = SystemClock.elapsedRealtime() - activeStoryStartedMs
        val maxDepth = activeStoryMaxDepth
        activeStoryStartedMs = if (resetTimer) SystemClock.elapsedRealtime() else 0L
        if (resetTimer) {
            activeStoryMaxDepth = 0f
        }
        if (elapsedMs >= 800L) {
            lifecycleScope.launch(Dispatchers.IO) {
                TimelessReadsState.sendTelemetry(
                    networkClient,
                    hash,
                    elapsedMs,
                    depth = maxDepth,
                    opened = true,
                )
            }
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
}
