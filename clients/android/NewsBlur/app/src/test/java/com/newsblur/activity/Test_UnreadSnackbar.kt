package com.newsblur.activity

import android.os.Handler
import android.os.Looper
import android.view.View
import android.widget.FrameLayout
import androidx.coordinatorlayout.widget.CoordinatorLayout
import androidx.core.view.ViewCompat
import com.newsblur.R
import com.newsblur.databinding.ActivityReadingBinding
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.UIUtils
import com.newsblur.view.ReaderToastCardView
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import io.mockk.verify
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Test_UnreadSnackbar.kt verifies the reading-progress unread count toast uses the unified
 * 6F ReaderToastCardView across all 4 themes and clears the bottom traverse overlay.
 */
class Test_UnreadSnackbar {
    @Before
    fun setUp() {
        mockkStatic(Looper::class, UIUtils::class, ViewCompat::class)
        every { Looper.getMainLooper() } returns mockk<Looper>()
        mockkConstructor(Handler::class)
        every { UIUtils.dp2px(any(), any<Int>()) } answers { secondArg<Int>() }
        every { UIUtils.dp2px(any(), any<Float>()) } answers { secondArg<Float>() }
        every { ViewCompat.getRootWindowInsets(any()) } returns null
    }

    @After
    fun tearDown() {
        unmockkStatic(ViewCompat::class, UIUtils::class, Looper::class)
        unmockkConstructor(Handler::class)
    }

    @Test
    fun test_unread_count_uses_coordinator_params_and_preserves_anchor_and_theme() {
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.DARK, ThemeValue.BLACK, ThemeValue.SEPIA)) {
            val fixture = Fixture(theme)

            fixture.show()

            assertTrue("Toast bottom margin must clear the bottom traverse overlay", fixture.params.bottomMargin >= 60)
            verify { fixture.toastCard.layoutParams = fixture.params }
            verify(exactly = 1) {
                fixture.toastCard.show(
                    title = "2 unread stories",
                    subtitle = null,
                    style = ReaderToastCardView.Style.INFO,
                    accentColor = null,
                    onCancel = null,
                    showsDismissButton = false,
                    autoDismissMs = 1500L,
                    theme = theme,
                )
            }
        }
    }

    @Test
    fun test_tapping_again_updates_the_visible_unread_count() {
        val fixture = Fixture(ThemeValue.LIGHT)
        fixture.show()
        every { fixture.reading getProperty "unreadCount" } returns 1

        fixture.show()

        verify(exactly = 1) {
            fixture.toastCard.show(
                title = "1 unread story",
                subtitle = null,
                style = ReaderToastCardView.Style.INFO,
                accentColor = null,
                onCancel = null,
                showsDismissButton = false,
                autoDismissMs = 1500L,
                theme = ThemeValue.LIGHT,
            )
        }
    }

    private class Fixture(theme: ThemeValue) {
        val reading = mockk<Reading>(relaxed = true)
        val prefsRepo = mockk<PrefsRepo>(relaxed = true)
        val toastCard = mockk<ReaderToastCardView>(relaxed = true)
        val overlay = mockk<FrameLayout>(relaxed = true)
        val params = mockk<CoordinatorLayout.LayoutParams>(relaxed = true)
        private val binding = mockk<ActivityReadingBinding>(relaxed = true)

        init {
            every { prefsRepo.getResolvedTheme(reading) } returns theme
            every { reading.prefsRepo } returns prefsRepo
            every { overlay.visibility } returns View.VISIBLE
            every { overlay.alpha } returns 1f
            every { overlay.height } returns 44
            every { toastCard.layoutParams } returns params
            ActivityReadingBinding::class.java.getDeclaredField("contentBottomOverlay").apply {
                isAccessible = true
                set(binding, overlay)
            }
            ActivityReadingBinding::class.java.getDeclaredField("readingToastCard").apply {
                isAccessible = true
                set(binding, toastCard)
            }
            every { reading getProperty "unreadCount" } returns 2
            every { reading.getString(R.string.overlay_count_toast_1) } returns "%d unread story"
            every { reading.getString(R.string.overlay_count_toast_N) } returns "%d unread stories"
            every { reading.activeFeedBandColor(any()) } returns null
            every { reading.showReaderToast(any(), any(), any(), any(), any(), any(), any()) } answers { callOriginal() }
            every { reading["updateReaderToastBottomMargin"]() } answers { callOriginal() }
            every { reading["showUnreadSnackbar"]() } answers { callOriginal() }
            setField("binding", binding)
        }

        fun show() {
            Reading::class.java.getDeclaredMethod("showUnreadSnackbar").apply {
                isAccessible = true
                invoke(reading)
            }
        }

        private fun setField(name: String, value: Any) {
            Reading::class.java.getDeclaredField(name).apply {
                isAccessible = true
                set(reading, value)
            }
        }
    }
}
