package com.newsblur.activity

import android.os.Bundle
import android.os.SystemClock
import android.view.Gravity
import android.view.ViewGroup
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.unit.dp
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

    override fun onCreate(savedInstanceBundle: Bundle?) {
        super.onCreate(savedInstanceBundle)
        val themeName = TimelessReadsState.themeNameForSlug(fs?.timelessThemeSlug)
        val baseTitle = resources.getString(R.string.timeless_reads_title)
        val toolbarTitle = if (themeName != null) "$baseTitle — $themeName" else baseTitle
        UIUtils.setupToolbar(this, R.drawable.ic_timeless_reads, toolbarTitle, false)

        val initialHash = intent?.getStringExtra(EXTRA_STORY_HASH)
        if (!initialHash.isNullOrBlank()) {
            currentHashFlow.value = initialHash
            activeStoryStartedMs = SystemClock.elapsedRealtime()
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
        }
    }

    override fun onPause() {
        flushCurrentStoryTelemetry()
        super.onPause()
    }

    private fun flushCurrentStoryTelemetry() {
        val hash = currentHashFlow.value ?: return
        if (activeStoryStartedMs <= 0L) return
        val elapsedMs = SystemClock.elapsedRealtime() - activeStoryStartedMs
        activeStoryStartedMs = SystemClock.elapsedRealtime()
        if (elapsedMs >= 800L) {
            lifecycleScope.launch(Dispatchers.IO) {
                TimelessReadsState.sendTelemetry(networkClient, hash, elapsedMs, opened = true)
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
                        Box(modifier = Modifier.padding(horizontal = 12.dp)) {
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
