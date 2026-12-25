package com.newsblur.database

import android.animation.Animator
import android.animation.TimeInterpolator
import android.animation.ValueAnimator
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import android.view.View
import android.view.ViewGroup
import android.view.animation.DecelerateInterpolator
import android.widget.ImageView
import android.widget.TextView
import com.newsblur.activity.NbActivity
import com.newsblur.design.StoryCardPalette
import com.newsblur.domain.Story
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedUtils
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryClusterBadgeViewBinder
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StoryUtils
import com.newsblur.util.UIUtils
import com.newsblur.util.ViewUtils
import com.newsblur.view.StoryRowCanvas
import com.newsblur.view.StoryThumbnailView
import io.mockk.Runs
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkObject
import io.mockk.mockkStatic
import io.mockk.unmockkAll
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Test_StoryReadStateTransitions.kt verifies smooth 280ms ease-out read/unread fades across
 * StoryReadStateAnimator.kt, StoryRowCanvas.kt, StoryGridCardBinder.kt, StoryMagazineCardBinder.kt,
 * and StoryViewAdapter.kt (List/Split, Grid, Magazine, and Cluster rows) while ensuring recycled
 * ViewHolders and different story hashes cancel active fades and snap immediately with zero flash.
 */
class Test_StoryReadStateTransitions {
    private val createdAnimators = mutableListOf<FakeAnimator>()

    @Before
    fun setUp() {
        createdAnimators.clear()
        mockkConstructor(
            DecelerateInterpolator::class,
            android.graphics.drawable.GradientDrawable::class,
            android.graphics.ColorMatrix::class,
            android.graphics.ColorMatrixColorFilter::class,
        )
        every { anyConstructed<android.graphics.drawable.GradientDrawable>().setShape(any()) } just Runs
        every { anyConstructed<android.graphics.drawable.GradientDrawable>().setCornerRadius(any()) } just Runs
        every { anyConstructed<android.graphics.drawable.GradientDrawable>().setColor(any<Int>()) } just Runs
        every { anyConstructed<android.graphics.ColorMatrix>().setSaturation(any()) } just Runs
        every { anyConstructed<android.graphics.ColorMatrix>().postConcat(any()) } just Runs
        // Initialize StoryCardImageView's companion filter outside MockK every { ... } recording blocks.
        Class.forName(com.newsblur.view.StoryCardImageView::class.java.name)
        mockkStatic(
            ValueAnimator::class,
            ViewUtils::class,
            Color::class,
            UIUtils::class,
            StoryUtils::class,
        )
        mockkObject(StoryClusterBadgeViewBinder)
        every { ValueAnimator.areAnimatorsEnabled() } returns true
        every { ViewUtils.isPowerSaveMode(any()) } returns false
        every { ValueAnimator.ofFloat(any(), any()) } answers {
            val args = firstArg<FloatArray>()
            FakeAnimator(args[0], args[1]).also(createdAnimators::add).mock
        }
        every { Color.parseColor(any()) } answers {
            val hex = firstArg<String>().removePrefix("#")
            (if (hex.length == 6) "FF$hex" else hex).toLong(16).toInt()
        }
        every { Color.alpha(any<Int>()) } answers { firstArg<Int>() ushr 24 }
        every { Color.red(any<Int>()) } answers { firstArg<Int>() ushr 16 and 255 }
        every { Color.green(any<Int>()) } answers { firstArg<Int>() ushr 8 and 255 }
        every { Color.blue(any<Int>()) } answers { firstArg<Int>() and 255 }
        every { Color.argb(any<Int>(), any<Int>(), any<Int>(), any<Int>()) } answers {
            (arg<Int>(0) shl 24) or (arg<Int>(1) shl 16) or (arg<Int>(2) shl 8) or arg<Int>(3)
        }
        every { UIUtils.dp2px(any(), any<Int>()) } answers { secondArg() }
        every { UIUtils.dp2px(any(), any<Float>()) } answers { secondArg() }
        every { UIUtils.decodeColourValue(any(), any()) } answers { secondArg() }
        every { StoryUtils.formatRelativeShortDate(any(), any()) } returns "1m"
        every { StoryClusterBadgeViewBinder.bind(any(), any(), any(), any(), any()) } just Runs
        every { StoryClusterBadgeViewBinder.endAnchorId(any(), any(), any()) } returns 1
    }

    @After
    fun tearDown() {
        unmockkAll()
    }

    @Test
    fun test_animator_runs_280ms_decelerate_fade_and_snaps_when_not_animated_or_disabled() {
        var enabled = true
        val applied = mutableListOf<Float>()
        val animator =
            StoryReadStateAnimator(
                animationsEnabled = { enabled },
                createAnimator = { from, to -> FakeAnimator(from, to).also(createdAnimators::add).mock },
            )

        // Animated read fade: starts at 1.0f (never snaps to 0.30f), uses 280ms DecelerateInterpolator.
        animator.animateFloat(1.0f, 0.30f, animated = true) { applied += it }
        assertEquals(1, createdAnimators.size)
        val fadeDown = createdAnimators.single()
        assertTrue(fadeDown.started)
        assertEquals(280L, fadeDown.duration)
        assertTrue(fadeDown.interpolator is DecelerateInterpolator)
        assertEquals(listOf(1.0f), applied)
        assertTrue(animator.isRunning)
        assertTrue(animator.isAnimatingTo(0.30f))

        fadeDown.emit(0.58f, playTimeMs = 100L)
        assertEquals(listOf(1.0f, 0.58f), applied)
        assertEquals(180L, animator.remainingDurationMs())

        // Reversing mid-fade cancels the old animator and fades smoothly from the current alpha (0.58f -> 1.0f).
        animator.animateFloat(0.58f, 1.0f, animated = true) { applied += it }
        assertTrue(fadeDown.canceled)
        assertEquals(2, createdAnimators.size)
        val fadeUp = createdAnimators.last()
        assertEquals(0.58f, fadeUp.from, 0.0001f)
        assertEquals(1.0f, fadeUp.to, 0.0001f)
        assertEquals(280L, fadeUp.duration)
        assertTrue(fadeUp.interpolator is DecelerateInterpolator)
        // A late tick on the cancelled animator cannot overwrite the active fade.
        fadeDown.emit(0.30f)
        assertEquals(0.58f, applied.last(), 0.0001f)

        fadeUp.emit(1.0f)
        fadeUp.finish()
        assertFalse(animator.isRunning)
        assertEquals(1.0f, applied.last(), 0.0001f)

        // Non-animated bind snaps cleanly without starting a ValueAnimator.
        applied.clear()
        animator.animateFloat(1.0f, 0.30f, animated = false) { applied += it }
        assertEquals(2, createdAnimators.size)
        assertEquals(listOf(0.30f), applied)

        // Disabled system animations / power save snap cleanly even when animated = true.
        enabled = false
        applied.clear()
        animator.animateFloat(0.30f, 1.0f, animated = true) { applied += it }
        assertEquals(2, createdAnimators.size)
        assertEquals(listOf(1.0f), applied)
    }

    @Test
    fun test_payload_bind_animates_read_transitions_across_list_grid_magazine_and_cluster_rows() {
        val env = AdapterEnv()

        // 1. List / Split row (StoryRowViewHolder)
        val listHolder = env.listRowHolder(initialHash = "1:list", initialRead = false, initialAlpha = 1.0f)
        env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story("1:list", read = true), 0))
        env.adapter.onBindViewHolder(listHolder, 0, mutableListOf(StoryViewAdapter.ReadStatePayload))
        assertEquals("List ReadStatePayload must start a 280ms ease-out fade", 1, createdAnimators.size)
        assertEquals(1.0f, createdAnimators.last().from, 0.0001f)
        assertEquals(0.30f, createdAnimators.last().to, 0.0001f)
        assertEquals(280L, createdAnimators.last().duration)
        assertTrue(createdAnimators.last().interpolator is DecelerateInterpolator)
        assertEquals(1.0f, listHolder.rowViews.canvas.readAlpha, 0.0001f)
        createdAnimators.last().emit(0.30f)
        createdAnimators.last().finish()
        assertEquals(0.30f, listHolder.rowViews.canvas.readAlpha, 0.0001f)

        // 2. Grid card (StoryTileViewHolder)
        val gridHolder = env.gridHolder(initialHash = "1:grid", initialRead = false, initialAlpha = 1.0f)
        env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story("1:grid", read = true), 0))
        env.adapter.onBindViewHolder(gridHolder, 0, mutableListOf(StoryViewAdapter.ReadStatePayload))
        assertEquals("Grid ReadStatePayload must start a 280ms ease-out fade", 2, createdAnimators.size)
        assertEquals(1.0f, createdAnimators.last().from, 0.0001f)
        assertEquals(0.30f, createdAnimators.last().to, 0.0001f)
        assertEquals(280L, createdAnimators.last().duration)
        assertTrue(createdAnimators.last().interpolator is DecelerateInterpolator)
        createdAnimators.last().emit(0.30f)
        createdAnimators.last().finish()
        assertEquals(0.30f, gridHolder.cardView.readAlpha, 0.0001f)

        // 3. Magazine card (StoryMagazineViewHolder)
        val magHolder = env.magazineHolder(initialHash = "1:mag", initialRead = false, initialAlpha = 1.0f)
        env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story("1:mag", read = true), 0))
        env.adapter.onBindViewHolder(magHolder, 0, mutableListOf(StoryViewAdapter.ReadStatePayload))
        assertEquals("Magazine ReadStatePayload must start a 280ms ease-out fade", 3, createdAnimators.size)
        assertEquals(1.0f, createdAnimators.last().from, 0.0001f)
        assertEquals(0.30f, createdAnimators.last().to, 0.0001f)
        assertEquals(280L, createdAnimators.last().duration)
        assertTrue(createdAnimators.last().interpolator is DecelerateInterpolator)
        createdAnimators.last().emit(0.30f)
        createdAnimators.last().finish()
        assertEquals(0.30f, magHolder.cardView.readAlpha, 0.0001f)

        // 4. Cluster row (ClusterRowViewHolder) uses unified 5-step readOpacity scale + 280ms ease-out fade.
        val clusterHolder = env.clusterHolder(initialHash = "2:cluster", initialRead = false, initialAlpha = 1.0f)
        val choices = listOf("weight" to 0.88f, "soft" to 0.68f, "fade" to 0.48f, "dim" to 0.30f, "ghost" to 0.12f)
        for ((choice, expectedAlpha) in choices) {
            env.appearance.set("st_read", choice)
            clusterHolder.readAlpha = 1.0f
            clusterHolder.boundReadState = false
            val beforeCount = createdAnimators.size
            env.items.setAll(StoryViewAdapter.DisplayItem.ClusterRow(clusterStory("2:cluster", read = true), 0, "1:parent"))
            env.adapter.onBindViewHolder(clusterHolder, 0, mutableListOf(StoryViewAdapter.ReadStatePayload))
            assertEquals("Cluster ReadStatePayload ($choice) must animate", beforeCount + 1, createdAnimators.size)
            val anim = createdAnimators.last()
            assertEquals(1.0f, anim.from, 0.0001f)
            assertEquals(expectedAlpha, anim.to, 0.0001f)
            assertEquals(280L, anim.duration)
            assertTrue(anim.interpolator is DecelerateInterpolator)
            anim.emit(expectedAlpha)
            anim.finish()
            assertEquals(expectedAlpha, clusterHolder.readAlpha, 0.0001f)
        }

        // RowNumberPayload alone must NOT disturb an active ClusterRow fade.
        env.appearance.set("st_read", "dim")
        env.items.setAll(StoryViewAdapter.DisplayItem.ClusterRow(clusterStory("2:cluster", read = false), 0, "1:parent"))
        env.adapter.onBindViewHolder(clusterHolder, 0, mutableListOf(StoryViewAdapter.ReadStatePayload))
        val activeClusterFade = createdAnimators.last()
        val countBeforeRenumber = createdAnimators.size
        env.adapter.onBindViewHolder(clusterHolder, 0, mutableListOf(StoryViewAdapter.RowNumberPayload))
        assertFalse("RowNumberPayload must not cancel an in-flight ClusterRow fade", activeClusterFade.canceled)
        assertEquals(countBeforeRenumber, createdAnimators.size)
    }

    @Test
    fun test_full_bind_animates_same_story_read_flip_and_snaps_on_different_story_or_recycle_for_all_four_holders() {
        val env = AdapterEnv()

        fun verifyFullBindLifecycle(
            label: String,
            createFreshHolder: () -> androidx.recyclerview.widget.RecyclerView.ViewHolder,
            bindItem: (androidx.recyclerview.widget.RecyclerView.ViewHolder, String, Boolean) -> Unit,
            currentAlpha: (androidx.recyclerview.widget.RecyclerView.ViewHolder) -> Float,
            isRunning: (androidx.recyclerview.widget.RecyclerView.ViewHolder) -> Boolean,
        ) {
            createdAnimators.clear()
            val holder = createFreshHolder()

            // 1. First bind snaps immediately (no ValueAnimator).
            bindItem(holder, "1:a", false)
            assertEquals("$label first bind must snap", 0, createdAnimators.size)
            assertEquals(1.0f, currentAlpha(holder), 0.0001f)

            // 2. Full rebind of SAME storyHash with flipped read=true smoothly animates 1.0f -> 0.30f over 280ms.
            bindItem(holder, "1:a", true)
            assertEquals("$label same-story full bind on unread->read must animate", 1, createdAnimators.size)
            val fadeToRead = createdAnimators.last()
            assertEquals(1.0f, fadeToRead.from, 0.0001f)
            assertEquals(0.30f, fadeToRead.to, 0.0001f)
            assertEquals(280L, fadeToRead.duration)
            assertTrue(fadeToRead.interpolator is DecelerateInterpolator)
            assertEquals("$label must start at 1.0f without snapping", 1.0f, currentAlpha(holder), 0.0001f)

            // 3. Mid-fade full rebind of SAME storyHash with unchanged read=true preserves remaining duration.
            fadeToRead.emit(0.58f, playTimeMs = 100L)
            assertEquals(0.58f, currentAlpha(holder), 0.0001f)
            bindItem(holder, "1:a", true)
            assertEquals("$label mid-fade full rebind must continue smoothly", 2, createdAnimators.size)
            val continued = createdAnimators.last()
            assertEquals(0.58f, continued.from, 0.0001f)
            assertEquals(0.30f, continued.to, 0.0001f)
            assertEquals(180L, continued.duration)
            continued.emit(0.30f)
            continued.finish()
            assertEquals(0.30f, currentAlpha(holder), 0.0001f)

            // 4. Full rebind of SAME storyHash flipping read -> unread animates 0.30f -> 1.0f over 280ms.
            bindItem(holder, "1:a", false)
            assertEquals("$label same-story full bind on read->unread must animate", 3, createdAnimators.size)
            val fadeToUnread = createdAnimators.last()
            assertEquals(0.30f, fadeToUnread.from, 0.0001f)
            assertEquals(1.0f, fadeToUnread.to, 0.0001f)
            assertEquals(280L, fadeToUnread.duration)
            assertEquals(0.30f, currentAlpha(holder), 0.0001f)

            // 5. Binding a DIFFERENT storyHash mid-fade cancels the old fade and snaps immediately (zero stale flash).
            fadeToUnread.emit(0.65f, playTimeMs = 90L)
            bindItem(holder, "2:b", true)
            assertTrue("$label binding a different story must cancel in-flight fade", fadeToUnread.canceled)
            assertEquals("$label binding a different story must NOT start a fade", 3, createdAnimators.size)
            assertFalse(isRunning(holder))
            assertEquals("$label different story must snap immediately to target read alpha", 0.30f, currentAlpha(holder), 0.0001f)

            // 6. Recycling cancels any in-flight animation and resets readAlpha; rebinding even the SAME hash snaps.
            bindItem(holder, "2:b", false)
            assertEquals(4, createdAnimators.size)
            val activeBeforeRecycle = createdAnimators.last()
            activeBeforeRecycle.emit(0.60f)
            env.adapter.onViewRecycled(holder)
            assertTrue("$label recycle must cancel in-flight animation", activeBeforeRecycle.canceled)
            assertEquals("$label recycle must reset readAlpha to 1f", 1.0f, currentAlpha(holder), 0.0001f)
            bindItem(holder, "2:b", true)
            assertEquals("$label rebind after recycle must snap, never animate stale state", 4, createdAnimators.size)
            assertEquals(0.30f, currentAlpha(holder), 0.0001f)
        }

        // List / Split
        verifyFullBindLifecycle(
            label = "List/Split",
            createFreshHolder = { env.listRowHolder(initialHash = null, initialRead = null, initialAlpha = 1.0f) },
            bindItem = { holder, hash, read ->
                env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story(hash, read), 0))
                env.adapter.onBindViewHolder(holder, 0)
            },
            currentAlpha = { (it as StoryViewAdapter.StoryRowViewHolder).rowViews.canvas.readAlpha },
            isRunning = { (it as StoryViewAdapter.StoryRowViewHolder).readStateAnimator.isRunning },
        )

        // Grid
        verifyFullBindLifecycle(
            label = "Grid",
            createFreshHolder = { env.gridHolder(initialHash = null, initialRead = null, initialAlpha = 1.0f) },
            bindItem = { holder, hash, read ->
                env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story(hash, read), 0))
                env.adapter.onBindViewHolder(holder, 0)
            },
            currentAlpha = { (it as StoryViewAdapter.StoryTileViewHolder).cardView.readAlpha },
            isRunning = { (it as StoryViewAdapter.StoryTileViewHolder).readStateAnimator.isRunning },
        )

        // Magazine
        verifyFullBindLifecycle(
            label = "Magazine",
            createFreshHolder = { env.magazineHolder(initialHash = null, initialRead = null, initialAlpha = 1.0f) },
            bindItem = { holder, hash, read ->
                env.items.setAll(StoryViewAdapter.DisplayItem.StoryRow(story(hash, read), 0))
                env.adapter.onBindViewHolder(holder, 0)
            },
            currentAlpha = { (it as StoryViewAdapter.StoryMagazineViewHolder).cardView.readAlpha },
            isRunning = { (it as StoryViewAdapter.StoryMagazineViewHolder).readStateAnimator.isRunning },
        )

        // Cluster
        verifyFullBindLifecycle(
            label = "Cluster",
            createFreshHolder = { env.clusterHolder(initialHash = null, initialRead = null, initialAlpha = 1.0f) },
            bindItem = { holder, hash, read ->
                env.items.setAll(StoryViewAdapter.DisplayItem.ClusterRow(clusterStory(hash, read), 0, "1:parent"))
                env.adapter.onBindViewHolder(holder, 0)
            },
            currentAlpha = { (it as StoryViewAdapter.ClusterRowViewHolder).readAlpha },
            isRunning = { (it as StoryViewAdapter.ClusterRowViewHolder).readStateAnimator.isRunning },
        )
    }

    @Test
    fun test_story_row_canvas_clear_decor_preserves_read_alpha_for_full_rebind_fades() {
        val canvas = mockk<StoryRowCanvas>(relaxed = true)
        var alpha = 0.30f
        every { canvas.readAlpha } answers { alpha }
        every { canvas.readAlpha = any() } answers { alpha = firstArg() }
        every { canvas.clearDecor() } answers { callOriginal() }

        canvas.clearDecor()

        assertEquals(
            "StoryRowCanvas.clearDecor must not reset readAlpha back to 1f during a same-story full rebind",
            0.30f,
            canvas.readAlpha,
            0.0001f,
        )
    }

    private class AdapterEnv {
        val appearance: ReaderAppearance = inMemoryAppearance(mapOf("st_read" to "dim", "sg_read" to "dim", "sm_read" to "dim"))
        val context = mockk<NbActivity>(relaxed = true)
        val prefs = mockk<PrefsRepo>(relaxed = true)
        val feedUtils = mockk<FeedUtils>(relaxed = true)
        val rowLayouts = mockk<StoryRowLayoutStyle>(relaxed = true)
        val rowStyle = mockk<StoryRowStyle>(relaxed = true)
        val gridBinder = mockk<StoryGridCardBinder>(relaxed = true)
        val magBinder = mockk<StoryMagazineCardBinder>(relaxed = true)
        val items = mutableListOf<StoryViewAdapter.DisplayItem>()
        val adapter = mockk<StoryViewAdapter>(relaxed = true)

        init {
            every { prefs.getResolvedTheme(any()) } returns ThemeValue.LIGHT
            every { rowStyle.readOpacity(any()) } answers {
                ReaderTextStyle.readOpacity(appearance.value("st_read"), firstArg())
            }
            every { rowStyle.textColor(any(), any(), any(), any()) } returns Color.BLACK
            every { rowStyle.titleTypeface(any(), any()) } returns mockk<Typeface>()
            every { rowStyle.siteTypeface() } returns mockk<Typeface>()
            every { rowLayouts.applyReadAlpha(any(), any()) } answers {
                firstArg<StoryRowViews>().canvas.readAlpha = secondArg()
            }
            every {
                gridBinder.applyReadState(any(), any(), any(), any(), any(), any(), any(), any(), any())
            } answers {
                val cardView = arg<StoryGridCardView>(0)
                val data = arg<StoryCardBindData>(1)
                val readChoice = arg<String>(2)
                val animator = arg<StoryReadStateAnimator?>(5)
                val animated = arg<Boolean>(6)
                val fromAlpha = arg<Float>(7)
                val durationMs = arg<Long>(8)
                val targetAlpha = StoryGridCardBinder.readCardAlpha(readChoice, data.isRead)
                if (animator != null) {
                    animator.animateFloat(fromAlpha, targetAlpha, animated, durationMs) { cardView.readAlpha = it }
                } else {
                    cardView.readAlpha = targetAlpha
                }
            }
            every {
                gridBinder.bind(any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any())
            } answers {
                val cardView = arg<StoryGridCardView>(0)
                val data = arg<StoryCardBindData>(1)
                val animator = arg<StoryReadStateAnimator?>(9)
                val animated = arg<Boolean>(10)
                val fromAlpha = arg<Float>(11)
                val durationMs = arg<Long>(12)
                cardView.lastBindData = data
                cardView.lastReadChoice = appearance.value("sg_read")
                gridBinder.applyReadState(
                    cardView = cardView,
                    data = data,
                    readChoice = cardView.lastReadChoice,
                    layout = StoryGridCardLayout.STANDARD,
                    hasImage = false,
                    animator = animator,
                    animated = animated,
                    fromReadAlpha = fromAlpha,
                    durationMs = durationMs,
                )
            }
            every {
                magBinder.applyReadState(any(), any(), any(), any(), any(), any(), any(), any())
            } answers {
                val cardView = arg<StoryMagazineCardView>(0)
                val data = arg<StoryCardBindData>(1)
                val readChoice = arg<String>(2)
                val animator = arg<StoryReadStateAnimator?>(4)
                val animated = arg<Boolean>(5)
                val fromAlpha = arg<Float>(6)
                val durationMs = arg<Long>(7)
                val targetAlpha = StoryMagazineCardBinder.readCardAlpha(readChoice, data.isRead)
                if (animator != null) {
                    animator.animateFloat(fromAlpha, targetAlpha, animated, durationMs) { cardView.readAlpha = it }
                } else {
                    cardView.readAlpha = targetAlpha
                }
            }
            every {
                magBinder.bind(any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any())
            } answers {
                val cardView = arg<StoryMagazineCardView>(0)
                val data = arg<StoryCardBindData>(1)
                val animator = arg<StoryReadStateAnimator?>(9)
                val animated = arg<Boolean>(10)
                val fromAlpha = arg<Float>(11)
                val durationMs = arg<Long>(12)
                cardView.lastBindData = data
                cardView.lastReadChoice = appearance.value("sm_read")
                magBinder.applyReadState(
                    cardView = cardView,
                    data = data,
                    readChoice = cardView.lastReadChoice,
                    layout = StoryMagazineLayout.STANDARD,
                    animator = animator,
                    animated = animated,
                    fromReadAlpha = fromAlpha,
                    durationMs = durationMs,
                )
            }

            setAdapterField("context", context)
            setAdapterField("prefsRepo", prefs)
            setAdapterField("feedUtils", feedUtils)
            setAdapterField("appearance", appearance)
            setAdapterField("rowStyle", rowStyle)
            setAdapterField("rowLayouts", rowLayouts)
            setAdapterField("gridCardBinder\$delegate", lazyOf(gridBinder))
            setAdapterField("magazineCardBinder\$delegate", lazyOf(magBinder))
            setAdapterField("displayItems", items)
            setAdapterField("stories", mutableListOf<Story>())
            setAdapterField("footerViews", mutableListOf<View>())
            setAdapterField("clusterThumbnailUrls", mutableMapOf<String, String?>())
            setAdapterField("failedCardThumbnailUrls", mutableSetOf<String>())
            setAdapterField("titleCache", StoryTitleCache { it })
            setAdapterField("spacingStyle", SpacingStyle.COMFORTABLE)
            setAdapterField("textSize", 1.0f)
            setAdapterField("ignoreReadStatus", false)
            setAdapterField("ignoreIntel", false)

            every { adapter.storyCount } answers { items.size }
            every { adapter["visibleDisplayItemCount"]() } answers { items.size }
            every { adapter getProperty "gridCardBinder" } returns gridBinder
            every { adapter getProperty "magazineCardBinder" } returns magBinder
            every { adapter.onBindViewHolder(any(), any(), any()) } answers { callOriginal() }
            every { adapter.onBindViewHolder(any(), any()) } answers { callOriginal() }
            every { adapter.onViewRecycled(any()) } answers { callOriginal() }
            every {
                adapter["bindReadState"](
                    any<StoryViewAdapter.StoryViewHolder>(),
                    any<Story>(),
                    any<Boolean>(),
                    anyNullable<Float>(),
                    any<Long>(),
                )
            } answers { callOriginal() }
            every { adapter["bindGridCard"](any<StoryViewAdapter.StoryTileViewHolder>(), any<Story>(), any<Int>(), any<ReadTransitionPlan>()) } answers {
                callOriginal()
            }
            every { adapter["bindMagazineCard"](any<StoryViewAdapter.StoryMagazineViewHolder>(), any<Story>(), any<Int>(), any<ReadTransitionPlan>()) } answers {
                callOriginal()
            }
            every { adapter["buildCardBindData"](any<Story>(), any<Int>(), any<Boolean>()) } answers {
                val s = arg<Story>(0)
                cardBindData(s, arg(1))
            }
            every { adapter["bindCommon"](any<StoryViewAdapter.StoryViewHolder>(), any<Story>()) } returns Unit
            every { adapter["bindRow"](any<StoryViewAdapter.StoryRowViewHolder>(), any<Story>(), any<Int>()) } answers {
                // Exercise StoryRowCanvas.clearDecor during full List row binds to verify readAlpha is never wiped.
                arg<StoryViewAdapter.StoryRowViewHolder>(0).rowViews.canvas.clearDecor()
            }
            every { adapter["bindClusterRow"](any<StoryViewAdapter.ClusterRowViewHolder>(), any<StoryViewAdapter.DisplayItem.ClusterRow>()) } answers {
                callOriginal()
            }
            every {
                adapter["bindClusterReadState"](any<StoryViewAdapter.ClusterRowViewHolder>(), any<Story.ClusterStory>(), any<Boolean>(), any<Float>(), any<Long>())
            } answers { callOriginal() }
            every { adapter["bindClusterPreview"](any<StoryViewAdapter.ClusterRowViewHolder>(), anyNullable<String>()) } returns Unit
            every { adapter["bindFeedIcon"](anyNullable<com.newsblur.domain.Feed>(), any<ImageView>(), any<Int>()) } returns Unit
        }

        private fun setAdapterField(name: String, value: Any?) {
            StoryViewAdapter::class.java.getDeclaredField(name).apply { isAccessible = true }.set(adapter, value)
        }

        private fun newAnimator(): StoryReadStateAnimator =
            StoryReadStateAnimator(
                animationsEnabled = { ValueAnimator.areAnimatorsEnabled() && !ViewUtils.isPowerSaveMode(context) },
            )

        fun listRowHolder(
            initialHash: String?,
            initialRead: Boolean?,
            initialAlpha: Float,
        ): StoryViewAdapter.StoryRowViewHolder {
            val holder = mockk<StoryViewAdapter.StoryRowViewHolder>(relaxed = true)
            val canvas = mockk<StoryRowCanvas>(relaxed = true)
            var readAlpha = initialAlpha
            every { canvas.readAlpha } answers { readAlpha }
            every { canvas.readAlpha = any() } answers { readAlpha = firstArg() }
            every { canvas.clearDecor() } answers { callOriginal() }
            val rowViews = mockk<StoryRowViews>(relaxed = true)
            every { rowViews.canvas } returns canvas
            every { rowViews.layout } returns StoryRowLayout.STANDARD
            every { rowViews.bylineTime } returns mockk<TextView>(relaxed = true)
            val animator = newAnimator()
            setHolderFields(holder, initialHash, initialRead, animator)
            every { holder.rowViews } returns rowViews
            every { holder.storySnippet } returns mockk<TextView>(relaxed = true)
            every { holder.storyTitleView } returns mockk<TextView>(relaxed = true)
            every { holder.feedTitleView } returns mockk<TextView>(relaxed = true)
            every { holder.intelDot } returns mockk<ImageView>(relaxed = true)
            every { holder.feedIconView } returns mockk<ImageView>(relaxed = true)
            every { holder.thumbViewLeft } returns null
            every { holder.thumbViewRight } returns null
            every { holder.thumbTileView } returns null
            every { holder.leftBarOne } returns null
            every { holder.leftBarTwo } returns null
            return holder
        }

        fun gridHolder(
            initialHash: String?,
            initialRead: Boolean?,
            initialAlpha: Float,
        ): StoryViewAdapter.StoryTileViewHolder {
            val holder = mockk<StoryViewAdapter.StoryTileViewHolder>(relaxed = true)
            val cardView = mockk<StoryGridCardView>(relaxed = true)
            var readAlpha = initialAlpha
            var lastBindData: StoryCardBindData? = initialHash?.let { cardBindData(story(it, initialRead ?: false), 0) }
            var lastReadChoice = appearance.value("sg_read")
            every { cardView.readAlpha } answers { readAlpha }
            every { cardView.readAlpha = any() } answers { readAlpha = firstArg() }
            every { cardView.lastBindData } answers { lastBindData }
            every { cardView.lastBindData = any() } answers { lastBindData = firstArg() }
            every { cardView.lastReadChoice } answers { lastReadChoice }
            every { cardView.lastReadChoice = any() } answers { lastReadChoice = firstArg() }
            every { cardView.imageView } returns null
            val animator = newAnimator()
            setHolderFields(holder, initialHash, initialRead, animator)
            every { holder.cardView } returns cardView
            return holder
        }

        fun magazineHolder(
            initialHash: String?,
            initialRead: Boolean?,
            initialAlpha: Float,
        ): StoryViewAdapter.StoryMagazineViewHolder {
            val holder = mockk<StoryViewAdapter.StoryMagazineViewHolder>(relaxed = true)
            val cardView = mockk<StoryMagazineCardView>(relaxed = true)
            var readAlpha = initialAlpha
            var lastBindData: StoryCardBindData? = initialHash?.let { cardBindData(story(it, initialRead ?: false), 0) }
            var lastReadChoice = appearance.value("sm_read")
            every { cardView.readAlpha } answers { readAlpha }
            every { cardView.readAlpha = any() } answers { readAlpha = firstArg() }
            every { cardView.lastBindData } answers { lastBindData }
            every { cardView.lastBindData = any() } answers { lastBindData = firstArg() }
            every { cardView.lastReadChoice } answers { lastReadChoice }
            every { cardView.lastReadChoice = any() } answers { lastReadChoice = firstArg() }
            every { cardView.imageView } returns null
            val animator = newAnimator()
            setHolderFields(holder, initialHash, initialRead, animator)
            every { holder.cardView } returns cardView
            return holder
        }

        fun clusterHolder(
            initialHash: String?,
            initialRead: Boolean?,
            initialAlpha: Float,
        ): StoryViewAdapter.ClusterRowViewHolder {
            val holder = mockk<StoryViewAdapter.ClusterRowViewHolder>(relaxed = true)
            val root = mockk<View>(relaxed = true)
            val card = mockk<View>(relaxed = true)
            var cardAlpha = initialAlpha
            every { card.alpha } answers { cardAlpha }
            every { card.alpha = any() } answers { cardAlpha = firstArg() }
            every { root.layoutParams } returns mockk<ViewGroup.LayoutParams>(relaxed = true)
            every { card.layoutParams } returns mockk<ViewGroup.MarginLayoutParams>(relaxed = true)
            val sentiment = mockk<ImageView>(relaxed = true)
            every { sentiment.layoutParams } returns mockk<ViewGroup.LayoutParams>(relaxed = true)
            val animator = newAnimator()
            var boundStoryHash = initialHash
            var boundReadState = initialRead
            var cluster: Story.ClusterStory? = initialHash?.let { clusterStory(it, initialRead ?: false) }
            var readAlpha = initialAlpha
            setItemView(holder, root)
            every { holder.root } returns root
            every { holder.card } returns card
            every { holder.outerBar } returns mockk(relaxed = true)
            every { holder.innerBar } returns mockk(relaxed = true)
            every { holder.sentiment } returns sentiment
            every { holder.feedIcon } returns mockk(relaxed = true)
            every { holder.preview } returns mockk<StoryThumbnailView>(relaxed = true)
            every { holder.badge } returns mockk(relaxed = true)
            every { holder.title } returns mockk(relaxed = true)
            every { holder.date } returns mockk(relaxed = true)
            every { holder.readStateAnimator } returns animator
            every { holder.clusterStory } answers { cluster }
            every { holder.clusterStory = any() } answers { cluster = firstArg() }
            every { holder.boundStoryHash } answers { boundStoryHash }
            every { holder.boundStoryHash = any() } answers { boundStoryHash = firstArg() }
            every { holder.boundReadState } answers { boundReadState }
            every { holder.boundReadState = any() } answers { boundReadState = firstArg() }
            every { holder.readAlpha } answers { readAlpha }
            every { holder.readAlpha = any() } answers {
                val clamped = firstArg<Float>().coerceIn(0f, 1f)
                readAlpha = clamped
                card.alpha = clamped
            }
            return holder
        }

        private fun setItemView(
            holder: androidx.recyclerview.widget.RecyclerView.ViewHolder,
            view: View,
        ) {
            androidx.recyclerview.widget.RecyclerView.ViewHolder::class.java
                .getDeclaredField("itemView")
                .apply { isAccessible = true }
                .set(holder, view)
        }

        private fun setHolderFields(
            holder: StoryViewAdapter.StoryViewHolder,
            initialHash: String?,
            initialRead: Boolean?,
            animator: StoryReadStateAnimator,
        ) {
            var storyRef: Story? = initialHash?.let { story(it, initialRead ?: false) }
            var boundHash = initialHash
            var boundRead = initialRead
            setItemView(holder, mockk(relaxed = true))
            every { holder.readStateAnimator } returns animator
            every { holder.story } answers { storyRef }
            every { holder.story = any() } answers { storyRef = firstArg() }
            every { holder.boundStoryHash } answers { boundHash }
            every { holder.boundStoryHash = any() } answers { boundHash = firstArg() }
            every { holder.boundReadState } answers { boundRead }
            every { holder.boundReadState = any() } answers { boundRead = firstArg() }
        }
    }

    private class FakeAnimator(
        val from: Float,
        val to: Float,
    ) {
        var duration: Long = 0L
        var currentPlayTime: Long = 0L
        var interpolator: TimeInterpolator? = null
        var started = false
        var canceled = false
        var currentValue: Float = from
        private val updateListeners = mutableListOf<ValueAnimator.AnimatorUpdateListener>()
        private val animatorListeners = mutableListOf<Animator.AnimatorListener>()

        val mock: ValueAnimator =
            mockk(relaxed = true) {
                every { setDuration(any()) } answers {
                    this@FakeAnimator.duration = firstArg()
                    this@mockk
                }
                every { getDuration() } answers { this@FakeAnimator.duration }
                every { getCurrentPlayTime() } answers { this@FakeAnimator.currentPlayTime }
                every { setInterpolator(any()) } answers {
                    this@FakeAnimator.interpolator = firstArg()
                }
                every { addUpdateListener(any()) } answers {
                    updateListeners += firstArg<ValueAnimator.AnimatorUpdateListener>()
                }
                every { removeAllUpdateListeners() } answers { updateListeners.clear() }
                every { addListener(any()) } answers {
                    animatorListeners += firstArg<Animator.AnimatorListener>()
                }
                every { removeAllListeners() } answers { animatorListeners.clear() }
                every { animatedValue } answers { currentValue }
                every { start() } answers { started = true }
                every { cancel() } answers {
                    canceled = true
                    animatorListeners.toList().forEach { it.onAnimationCancel(this@mockk) }
                }
            }

        fun emit(
            value: Float,
            playTimeMs: Long = currentPlayTime,
        ) {
            currentValue = value
            currentPlayTime = playTimeMs
            updateListeners.toList().forEach { it.onAnimationUpdate(mock) }
        }

        fun finish() {
            check(animatorListeners.isNotEmpty()) { "FakeAnimator captured no AnimatorListener" }
            animatorListeners.toList().forEach { it.onAnimationEnd(mock) }
        }
    }

    companion object {
        private fun MutableList<StoryViewAdapter.DisplayItem>.setAll(item: StoryViewAdapter.DisplayItem) {
            clear()
            add(item)
        }

        private fun story(
            hash: String,
            read: Boolean,
        ) = Story().apply {
            storyHash = hash
            feedId = hash.substringBefore(':')
            id = hash
            this.read = read
            title = "Story $hash"
            authors = "Author"
            shortContent = "Preview text"
            sharedUserIds = emptyArray()
        }

        private fun clusterStory(
            hash: String,
            read: Boolean,
        ) = Story.ClusterStory().apply {
            storyHash = hash
            feedId = hash.substringBefore(':')
            this.read = read
            title = "Cluster $hash"
            timestamp = 1_000L
        }

        private fun cardBindData(
            story: Story,
            storyIndex: Int,
        ) = StoryCardBindData(
            story = story,
            storyIndex = storyIndex,
            indexLabel = "01",
            title = story.title ?: "",
            preview = story.shortContent ?: "",
            siteTitle = "Site",
            siteDomain = "example.com",
            author = story.authors ?: "",
            shortTime = "1m",
            clockTime = "12:00",
            tag = "",
            siteColor = Color.BLUE,
            siteColor2 = Color.DKGRAY,
            thumbnailUrl = null,
            isRead = story.read,
            intelScore = 0,
            ignoreIntel = false,
            isSaved = false,
            isShared = false,
            singleFeed = false,
            theme = ThemeValue.LIGHT,
            palette = StoryCardPalette.colors(ThemeValue.LIGHT),
            textScale = 1.0f,
        )

        private fun inMemoryAppearance(initial: Map<String, String>): ReaderAppearance {
            val store = initial.toMutableMap<String, Any>()
            val editor =
                mockk<SharedPreferences.Editor>(relaxed = true).apply {
                    every { putString(any(), any()) } answers {
                        store[firstArg()] = secondArg<String>()
                        this@apply
                    }
                }
            val prefs =
                mockk<SharedPreferences> {
                    every { getString(any(), any()) } answers { store[firstArg()] as? String ?: secondArg() }
                    every { getFloat(any(), any()) } answers { store[firstArg()] as? Float ?: secondArg() }
                    every { contains(any()) } answers { store.containsKey(firstArg()) }
                    every { edit() } returns editor
                }
            return ReaderAppearance(prefs)
        }
    }
}
