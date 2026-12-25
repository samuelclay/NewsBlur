package com.newsblur.activity

import android.os.SystemClock
import android.os.Looper
import android.util.Log
import android.view.View
import android.view.ViewPropertyAnimator
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import androidx.viewpager.widget.ViewPager
import com.newsblur.database.ReadingAdapter
import com.newsblur.databinding.ActivityReadingBinding
import com.newsblur.domain.Story
import com.newsblur.fragment.ReadingItemFragment
import com.newsblur.R
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.StorySplitView
import com.newsblur.util.UIUtils
import com.newsblur.util.withReaderSplitWindow
import com.newsblur.view.ReaderToastCardView
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.slot
import io.mockk.unmockkStatic
import io.mockk.verify
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReadingPreparedEntranceBackTest {
    @Test
    fun fullscreenPairedReaderBackSkipsThePhoneTranslation() {
        assertFalse(readerBackAnimationEnabled(inSplit = false, pairedReader = true))
    }

    @Test
    fun narrowPairedReaderBackSkipsPhoneTranslationEvenWhenTheFullscreenButtonIsUnavailable() {
        assertFalse(readerBackAnimationEnabled(inSplit = false, pairedReader = true, toggleAvailable = false, widthDp = 599))
    }

    @Test
    fun normalPhoneReaderBackKeepsThePhoneTranslation() {
        assertTrue(readerBackAnimationEnabled(inSplit = false, pairedReader = false))
    }

    @Test
    fun sideBySideReaderBackStillSkipsThePhoneTranslation() {
        assertFalse(readerBackAnimationEnabled(inSplit = true, pairedReader = true))
    }

    private fun readerBackAnimationEnabled(
        inSplit: Boolean,
        pairedReader: Boolean,
        toggleAvailable: Boolean = pairedReader,
        widthDp: Int = 840,
    ): Boolean = withReaderSplitWindow(widthDp = widthDp, pairedReader = pairedReader, inSplit = inSplit) { reading ->
        mockkStatic(StorySplitView::class)
        try {
            Reading::class.java.getDeclaredField("binding").apply {
                isAccessible = true
                set(reading, mockk<ActivityReadingBinding>(relaxed = true))
            }
            // ReadingPreparedEntranceBackTest.kt changes button availability independently of
            // the real pairing state: a hidden toggle must not make an opaque reader animate.
            every { StorySplitView.canToggleReaderFullscreen(reading) } returns toggleAvailable
            every { reading["isInteractiveReaderBackEnabled"]() } answers { callOriginal() }
            every { reading["shouldAnimateReaderBackFinish"]() } answers { callOriginal() }
            // ReadingPreparedEntranceBackTest.kt exercises the predicate used by Reading.finish().
            Reading::class.java.getDeclaredMethod("shouldAnimateReaderBackFinish").run {
                isAccessible = true
                invoke(reading) as Boolean
            }
        } finally {
            unmockkStatic(StorySplitView::class)
        }
    }

    @Test
    fun test_native_header_ready_enters_without_waiting_for_article_pixels() {
        mockkStatic(Log::class, SystemClock::class)
        every { Log.d(any(), any()) } returns 0
        every { SystemClock.uptimeMillis() } returns 1000L
        try {
            val fixture = Fixture()
            fixture.bindNativeHeader()
            fixture.reveal("native_ready")
            assertFalse("A laid-out title and controls must enter while the WebView is still preparing", fixture.waitingForEntrance())
            verify { fixture.surface.translationX = 1080f }
        } finally {
            unmockkStatic(Log::class, SystemClock::class)
        }
    }

    @Test
    fun elapsedLoadingDeadlineCannotRevealAnUnpreparedNativeHeader() {
        mockkStatic(Log::class, SystemClock::class)
        every { Log.d(any(), any()) } returns 0
        every { SystemClock.uptimeMillis() } returns 1000L
        try {
            val fixture = Fixture()
            fixture.timeout.run()
            assertTrue("Reading.kt must keep the titles visible until the native header is laid out", fixture.waitingForEntrance())
            verify(exactly = 0) { fixture.surface.alpha = 1f }
        } finally {
            unmockkStatic(Log::class, SystemClock::class)
        }
    }

    @Test
    fun slowTargetLoadingKeepsTheTitlesVisibleAndCancelExitsTheReader() {
        mockkStatic(Looper::class, UIUtils::class, ViewCompat::class)
        every { Looper.getMainLooper() } returns mockk(relaxed = true)
        every { UIUtils.dp2px(any(), any<Int>()) } answers { secondArg<Int>() }
        every { ViewCompat.getRootWindowInsets(any()) } returns null
        try {
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.DARK, ThemeValue.BLACK, ThemeValue.SEPIA)) {
                val fixture = Fixture(theme)
                val toast = mockk<ReaderToastCardView>(relaxed = true)
                val cancel = slot<() -> Unit>()
                every { fixture.reading.createPreparedEntranceToast() } returns toast
                every { fixture.reading.getString(R.string.loading) } returns "Loading…"
                every { fixture.reading.activeFeedBandColor(any()) } returns null
                every {
                    toast.show(
                        title = "Loading…",
                        subtitle = null,
                        style = ReaderToastCardView.Style.LOADING,
                        accentColor = null,
                        onCancel = capture(cancel),
                        showsDismissButton = false,
                        autoDismissMs = 0L,
                        theme = theme,
                    )
                } returns Unit
                every { fixture.reading["showPreparedEntranceLoading"]() } answers { callOriginal() }
                every { fixture.reading["dismissPreparedEntranceToast"]() } answers { callOriginal() }
                every { fixture.reading["clearPreparedLoading"]() } answers { callOriginal() }
                fixture.invoke("showPreparedEntranceLoading")
                assertTrue(fixture.waitingForEntrance())
                verify(exactly = 1) { fixture.surface.addView(toast, any<FrameLayout.LayoutParams>()) }
                verify(exactly = 0) { fixture.surface.alpha = 1f }

                cancel.captured.invoke()
                fixture.assertEntranceCanceled()
                verify(exactly = 1) { toast.hide(animated = false) }
            }
        } finally {
            unmockkStatic(ViewCompat::class, UIUtils::class, Looper::class)
        }
    }

    @Test
    fun committedBackDisarmsBothQueuedEntranceCallbacksBeforeAnimatingOut() {
        val fixture = Fixture()
        fixture.bindNativeHeader()

        fixture.reading.finish()

        fixture.assertEntranceCanceled()
        fixture.deliverAlreadyQueuedCallbacks()
        verify(exactly = 0) { fixture.surface.alpha = 1f }
    }

    @Test
    fun completingTheCustomBackGestureDisarmsBothQueuedEntranceCallbacks() {
        val fixture = Fixture()
        fixture.bindNativeHeader()

        fixture.invoke("completeInteractiveReaderBackSwipe")

        fixture.assertEntranceCanceled()
        fixture.deliverAlreadyQueuedCallbacks()
        verify(exactly = 0) { fixture.surface.alpha = 1f }
    }

    @Test
    fun cancelingThePredictiveGestureKeepsTheNormalEntrancePending() {
        val fixture = Fixture()

        fixture.invoke("cancelInteractiveReaderBackSwipe")

        assertTrue(fixture.waitingForEntrance())
        verify(exactly = 0) { fixture.surface.removeCallbacks(fixture.timeout) }
    }

    @Test
    fun anUnlaidOutNativeTitleCannotEnter() {
        val fixture = Fixture()
        fixture.bindNativeHeader(ready = false)
        fixture.reveal("native_ready")
        assertTrue(fixture.waitingForEntrance())
    }

    @Test
    fun committedBackBeforeBodyFadeRejectsItsVisibilityCallback() {
        val fixture = Fixture()
        fixture.bindNativeHeader()
        fixture.setField("waitingForPreparedEntrance", false)
        every { fixture.reading.onReaderArticleVisible(any()) } answers { callOriginal() }
        fixture.invoke("completeInteractiveReaderBackSwipe")
        fixture.reading.onReaderArticleVisible("1:target")
        verify(exactly = 0) { fixture.reading["resumeStoryDwell"]() }
        verify(exactly = 0) { fixture.reading["resumeCurrentStoryReadTimeTracking"]() }
    }

    @Test
    fun aChangedPendingTargetCannotEnterFromAnOldHeaderCallback() {
        val fixture = Fixture()
        fixture.bindNativeHeader()
        fixture.setField("storyHash", "1:new-target")
        fixture.reveal("native_ready")
        assertTrue(fixture.waitingForEntrance())
    }

    private class Fixture(theme: ThemeValue = ThemeValue.LIGHT) {
        val reading = mockk<Reading>(relaxed = true)
        val prefsRepo = mockk<PrefsRepo>(relaxed = true)
        val binding = mockk<ActivityReadingBinding>(relaxed = true)
        val traverseBar = ReadingTraverseBar(reading, binding, theme)
        val surface = mockk<FrameLayout>(relaxed = true)
        val timeout = Runnable { reveal("timeout") }

        init {
            every { prefsRepo.getResolvedTheme(reading) } returns theme
            every { reading.prefsRepo } returns prefsRepo
            setField("binding", binding)
            setField("waitingForPreparedEntrance", true)
            setField("preparedEntranceTimeout", timeout)
            setField("traverseBar", traverseBar)
            every { surface.width } returns 1080
            every { reading.finish() } answers { callOriginal() }
            every { reading["shouldAnimateReaderBackFinish"]() } returns true
            every { reading["interactiveBackSurface"]() } returns surface
            every { reading["completeInteractiveReaderBackSwipe"]() } answers { callOriginal() }
            every { reading["cancelInteractiveReaderBackSwipe"]() } answers { callOriginal() }
            every { reading["revealPreparedEntrance"](any<String>()) } answers { callOriginal() }
        }

        fun bindNativeHeader(ready: Boolean = true) {
            val adapter = mockk<ReadingAdapter>(relaxed = true)
            val pager = mockk<ViewPager>(relaxed = true)
            val fragment = mockk<ReadingItemFragment>(relaxed = true)
            val binding = mockk<ActivityReadingBinding>(relaxed = true)
            val animator = mockk<ViewPropertyAnimator>(relaxed = true)
            every { surface.animate() } returns animator
            every { animator.translationX(any()) } returns animator
            every { animator.setDuration(any()) } returns animator
            every { animator.setInterpolator(any()) } returns animator
            every { pager.currentItem } returns 0
            every { adapter.getStory(0) } returns Story().apply { storyHash = "1:target" }
            every { adapter.getExistingItem(0) } returns fragment
            every { fragment.isNativeHeaderReady("1:target") } returns ready
            every { fragment.isReadyForDisplay() } returns false
            every { fragment.isArticleVisible() } returns false
            setField("pager", pager)
            setField("readingAdapter", adapter)
            setField("binding", binding)
            setField("readerIsPaused", false)
            setField("waitingForInitialArticle", true)
        }

        fun assertEntranceCanceled() {
            assertFalse("Reading.kt must cancel preparation before the Back animation finishes", waitingForEntrance())
            verify(exactly = 1) { surface.removeCallbacks(timeout) }
        }

        fun deliverAlreadyQueuedCallbacks() {
            // Reading.kt can already have posted a native-header callback when Back is committed.
            timeout.run()
            reveal("native_ready")
        }

        fun waitingForEntrance(): Boolean =
            Reading::class.java.getDeclaredField("waitingForPreparedEntrance").run {
                isAccessible = true
                getBoolean(reading)
            }

        fun invoke(name: String) {
            Reading::class.java.getDeclaredMethod(name).run {
                isAccessible = true
                invoke(reading)
            }
        }

        fun reveal(reason: String) {
            Reading::class.java.getDeclaredMethod("revealPreparedEntrance", String::class.java).run {
                isAccessible = true
                invoke(reading, reason)
            }
        }

        fun setField(name: String, value: Any) {
            Reading::class.java.getDeclaredField(name).run {
                isAccessible = true
                set(reading, value)
            }
        }
    }
}
