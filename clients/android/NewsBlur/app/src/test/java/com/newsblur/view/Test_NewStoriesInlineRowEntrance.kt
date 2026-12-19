package com.newsblur.view

import android.animation.Animator
import android.animation.ValueAnimator
import android.content.Context
import android.content.res.Resources
import android.graphics.Rect
import android.os.SystemClock
import android.view.View
import android.view.ViewTreeObserver
import android.view.animation.LinearInterpolator
import android.widget.TextView
import androidx.fragment.app.Fragment
import androidx.recyclerview.widget.RecyclerView
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.database.StoryViewAdapter
import com.newsblur.realtime.RealtimeUpdates
import com.newsblur.realtime.RealtimeUpdates.NewStories.Placement
import com.newsblur.util.FeedSet
import io.mockk.Runs
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkObject
import io.mockk.mockkStatic
import io.mockk.slot
import io.mockk.unmockkAll
import io.mockk.verify
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class Test_NewStoriesInlineRowEntrance {
    @Before
    fun setUp() {
        mockkStatic(SystemClock::class, ReaderMotion::class)
        every { SystemClock.uptimeMillis() } returns 1_000L
        every { ReaderMotion.canSlide(any()) } returns true
        mockkConstructor(ValueAnimator::class, LinearInterpolator::class, Rect::class)
        every { anyConstructed<ValueAnimator>().setFloatValues(*anyFloatVararg()) } just Runs
        every { anyConstructed<ValueAnimator>().setDuration(any()) } answers {
            self as ValueAnimator
        }
        every { anyConstructed<ValueAnimator>().setInterpolator(any()) } just Runs
        every { anyConstructed<ValueAnimator>().removeAllUpdateListeners() } just Runs
        every { anyConstructed<ValueAnimator>().removeAllListeners() } just Runs
        every { anyConstructed<ValueAnimator>().cancel() } just Runs
        every { anyConstructed<ValueAnimator>().start() } just Runs
    }

    @After
    fun tearDown() = unmockkAll()

    // Test_NewStoriesInlineRowEntrance.kt protects the entrance trigger rule: only a newly inserted top inline row
    // while the reader sits at the top edge should grow in; count bumps, bottom rows, and scrolled lists must not.
    @Test
    fun test_shouldGrowInlineRowAtTop_onlyTriggersForFreshTopRowAtTopOfList() {
        assertTrue(
            "fresh top row at the top of the list should grow in",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 3,
                atTop = true,
                canScrollUp = false,
                firstVisiblePosition = 0,
            ),
        )
        assertTrue(
            "fresh top row before initial layout (NO_POSITION) should grow in",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 1,
                atTop = true,
                canScrollUp = false,
                firstVisiblePosition = RecyclerView.NO_POSITION,
            ),
        )
        assertFalse(
            "updating an already visible inline row's count must not replay the entrance",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = false,
                count = 5,
                atTop = true,
                canScrollUp = false,
                firstVisiblePosition = 0,
            ),
        )
        assertFalse(
            "oldest-first bottom inline row must not use the top grow-in",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 3,
                atTop = false,
                canScrollUp = false,
                firstVisiblePosition = 0,
            ),
        )
        assertFalse(
            "list scrolled slightly away from the top edge must not jump to position 0",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 3,
                atTop = true,
                canScrollUp = true,
                firstVisiblePosition = 0,
            ),
        )
        assertFalse(
            "list scrolled past item 0 must not jump to position 0",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 3,
                atTop = true,
                canScrollUp = false,
                firstVisiblePosition = 1,
            ),
        )
        assertFalse(
            "zero count removes the row and must not trigger an entrance",
            NewStoriesEntrance.shouldGrowInlineRowAtTop(
                wasAbsent = true,
                count = 0,
                atTop = true,
                canScrollUp = false,
                firstVisiblePosition = 0,
            ),
        )
    }

    // In 1-column List mode, the inline row must clip away from its top edge as it grows down while every story row
    // below starts at its original visual position (-rowHeight) and glides seamlessly to 0.
    @Test
    fun test_inlineRowListEntrance_clipsTopEdgeAndPushesStoryRowsDown() {
        val fixture =
            EntranceFixture(
                spanCount = 1,
                listHeight = 800,
                rows =
                    listOf(
                        FakeChild(position = 0, left = 0, top = 0, width = 400, height = 120, bottom = 120),
                        FakeChild(position = 1, left = 0, top = 120, width = 400, height = 200, bottom = 320),
                        FakeChild(position = 2, left = 0, top = 320, width = 400, height = 200, bottom = 520),
                    ),
            )

        val entrance = NewStoriesEntrance.startForInlineRow(fixture.list, fixture.adapter)
        assertNotNull("startForInlineRow must start when inline row is present", entrance)
        assertEquals(800, fixture.extraEndSpacePx)

        assertTrue(fixture.firePreDraw())
        verify(exactly = 1) { fixture.itemAnimator.endAnimations() }

        val inlineRow = fixture.rows[0]
        val story0 = fixture.rows[1]
        val story1 = fixture.rows[2]

        // At t = 0ms: inline row is completely clipped at the top edge and faded out; story rows sit at y = 0, 200.
        assertEquals(-120f, inlineRow.translationY, 0.01f)
        assertEquals(0f, inlineRow.translationX, 0.01f)
        assertEquals(0f, inlineRow.alpha, 0.01f)
        assertNotNull("inline row must be clipped at start", inlineRow.clipBounds)
        assertEquals(120, inlineRow.clipBounds!!.top)
        assertEquals(-120f, story0.translationY, 0.01f)
        assertEquals(0f, story0.translationX, 0.01f)
        assertEquals(-120f, story1.translationY, 0.01f)
        assertEquals(0f, story1.translationX, 0.01f)
        assertNull(story0.clipBounds)

        // At t = 160ms (midpoint of 320ms): inline row partially revealed from top edge, stories touching below.
        val midMs = NewStoriesTimeline.DURATION_MS / 2f
        fixture.advanceTo(midMs)
        val expectedProgress = NewStoriesTimeline.ease(0.5f)
        val expectedHidden = 120f * (1f - expectedProgress)
        assertEquals(-expectedHidden, inlineRow.translationY, 0.01f)
        assertEquals(expectedProgress, inlineRow.alpha, 0.01f)
        assertNotNull(inlineRow.clipBounds)
        assertTrue("clipTop must shrink mid-animation", inlineRow.clipBounds!!.top in 1 until 120)
        assertEquals(expectedHidden.toInt(), inlineRow.clipBounds!!.top)
        assertEquals(-expectedHidden, story0.translationY, 0.01f)
        assertEquals(-expectedHidden, story1.translationY, 0.01f)
        assertEquals(0f, story0.translationX, 0.01f)

        // At t = 320ms and end: everything rests cleanly at final layout positions and clip is restored.
        fixture.advanceTo(NewStoriesTimeline.DURATION_MS)
        assertEquals(0f, inlineRow.translationY, 0.01f)
        assertEquals(1f, inlineRow.alpha, 0.01f)
        assertNull("clipBounds must clear once fully revealed", inlineRow.clipBounds)
        assertEquals(0f, story0.translationY, 0.01f)
        assertEquals(0f, story1.translationY, 0.01f)

        fixture.finishAnimation()
        assertEquals(0, fixture.extraEndSpacePx)
    }

    // In a 2-column Grid, DisplayItem.NewStoriesRow spans all columns (full width). Every story tile row below must
    // push straight down without any horizontal column-shift correction (translationX == 0f for every tile).
    @Test
    fun test_inlineRowTwoColumnGridEntrance_pushesAllColumnsStraightDownWithoutHorizontalShift() {
        val fixture =
            EntranceFixture(
                spanCount = 2,
                listHeight = 900,
                rows =
                    listOf(
                        FakeChild(position = 0, left = 16, top = 16, width = 968, height = 120, bottom = 136),
                        FakeChild(position = 1, left = 16, top = 136, width = 476, height = 204, bottom = 356),
                        FakeChild(position = 2, left = 508, top = 136, width = 476, height = 204, bottom = 356),
                        FakeChild(position = 3, left = 16, top = 356, width = 476, height = 204, bottom = 576),
                        FakeChild(position = 4, left = 508, top = 356, width = 476, height = 204, bottom = 576),
                    ),
            )

        val entrance = NewStoriesEntrance.startForInlineRow(fixture.list, fixture.adapter)
        assertNotNull(entrance)
        assertTrue(fixture.firePreDraw())

        val inlineRow = fixture.rows[0]
        val tiles = fixture.rows.drop(1)

        // Start frame: inline row clipped, all 4 tiles shifted straight up by -120px with zero horizontal shift.
        assertEquals(-120f, inlineRow.translationY, 0.01f)
        assertEquals(0f, inlineRow.alpha, 0.01f)
        assertEquals(120, inlineRow.clipBounds?.top)
        for (tile in tiles) {
            assertEquals("tile ${tile.position} must not shift horizontally", 0f, tile.translationX, 0.01f)
            assertEquals("tile ${tile.position} must start pushed up by inline row height", -120f, tile.translationY, 0.01f)
        }

        // Mid-animation: tiles stay strictly aligned in their columns while gliding straight down.
        val midMs = NewStoriesTimeline.DURATION_MS / 2f
        fixture.advanceTo(midMs)
        val expectedProgress = NewStoriesTimeline.ease(0.5f)
        val expectedHidden = 120f * (1f - expectedProgress)
        assertEquals(-expectedHidden, inlineRow.translationY, 0.01f)
        assertEquals(expectedProgress, inlineRow.alpha, 0.01f)
        assertEquals(expectedHidden.toInt(), inlineRow.clipBounds?.top)
        for (tile in tiles) {
            assertEquals("tile ${tile.position} must keep translationX == 0 mid-flight", 0f, tile.translationX, 0.01f)
            assertEquals("tile ${tile.position} must glide down with the inline row", -expectedHidden, tile.translationY, 0.01f)
        }

        // End of animation: all tiles settle at (0, 0) and clipBounds clears.
        fixture.advanceTo(NewStoriesTimeline.DURATION_MS)
        fixture.finishAnimation()
        assertNull(inlineRow.clipBounds)
        assertEquals(1f, inlineRow.alpha, 0.01f)
        for (row in fixture.rows) {
            assertEquals(0f, row.translationX, 0.01f)
            assertEquals(0f, row.translationY, 0.01f)
        }
    }

    // NewStoriesPill.render() must update the inline row before deciding whether to show the floating pill so that
    // inserting the inline row at the visible top edge never flashes the floating pill for even a single frame.
    @Test
    fun test_inlineRowRenderOrder_neverFlashesFloatingPillWhenRowAppearsAtTop() {
        mockkObject(NewStoriesPill.Companion)
        every { NewStoriesPill.style(any()) } just Runs
        every { ReaderMotion.visibility(any(), any()) } answers {
            firstArg<View>().visibility = secondArg()
        }

        val feedSet = FeedSet.singleFeed("42")
        val pillView = mockk<TextView>(relaxed = true)
        val resources = mockk<Resources>(relaxed = true)
        every { resources.getQuantityString(any(), any(), *anyVararg()) } returns "3 new stories"
        every { pillView.resources } returns resources
        every { pillView.layoutParams } returns null
        every { pillView.isAttachedToWindow } returns true

        var currentVisibility = View.GONE
        val visibilityHistory = mutableListOf<Int>()
        every { pillView.visibility } answers { currentVisibility }
        every { pillView.visibility = any() } answers {
            currentVisibility = firstArg()
            visibilityHistory.add(currentVisibility)
        }

        var rowGrewAtTop = true
        lateinit var controller: NewStoriesPill
        controller =
            NewStoriesPill(
                fragment = mockk<Fragment>(relaxed = true),
                pill = pillView,
                bottomAnchor = mockk<View>(relaxed = true),
                realtimeUpdates = mockk<RealtimeUpdates>(relaxed = true),
                dbHelper = mockk<BlurDatabaseHelper>(relaxed = true),
                feedSet = { feedSet },
                onStoriesAdded = { _, _ -> },
                onReplacedWithNewest = {},
                onInlineRowChanged = { count, _ ->
                    if (count > 0 && rowGrewAtTop) {
                        controller.setInlineRowOnScreen(true)
                    }
                },
            )

        // Arrival at the top edge: inline row grows in and reports itself on screen; pill must never become VISIBLE.
        controller.render(RealtimeUpdates.NewStories(feedSet, listOf("42:1", "42:2", "42:3"), Placement.TOP, 0))
        assertFalse(
            "floating pill must never flash VISIBLE while the top inline row grows in",
            visibilityHistory.contains(View.VISIBLE),
        )
        assertEquals(View.GONE, currentVisibility)

        // Clearing stories (count == 0) resets state so a later arrival while scrolled down shows the floating pill.
        controller.render(RealtimeUpdates.NewStories.NONE)
        rowGrewAtTop = false
        visibilityHistory.clear()
        controller.render(RealtimeUpdates.NewStories(feedSet, listOf("42:4"), Placement.TOP, 0))
        assertTrue(
            "floating pill must show when stories arrive while scrolled away from the top",
            visibilityHistory.contains(View.VISIBLE),
        )
    }

    private class FakeChild(
        val position: Int,
        val left: Int,
        val top: Int,
        val width: Int,
        val height: Int,
        val bottom: Int,
    ) {
        var translationX = 0f
        var translationY = 0f
        var alpha = 1f
        var clipBounds: Rect? = null
        val view: View = mockk(relaxed = true)

        init {
            every { view.isAttachedToWindow } returns true
            every { view.top } returns top
            every { view.width } returns width
            every { view.height } returns height
            every { view.translationX } answers { translationX }
            every { view.translationX = any() } answers { translationX = firstArg() }
            every { view.translationY } answers { translationY }
            every { view.translationY = any() } answers { translationY = firstArg() }
            every { view.alpha } answers { alpha }
            every { view.alpha = any() } answers { alpha = firstArg() }
            every { view.clipBounds } answers { clipBounds }
            every { view.clipBounds = any() } answers { clipBounds = firstArg() }
        }
    }

    private class EntranceFixture(
        spanCount: Int,
        listHeight: Int,
        val rows: List<FakeChild>,
    ) {
        val list: RecyclerView = mockk(relaxed = true)
        val layoutManager: StoryGridLayoutManager = mockk(relaxed = true)
        val adapter: StoryViewAdapter = mockk(relaxed = true)
        val itemAnimator: RecyclerView.ItemAnimator = mockk(relaxed = true)
        val viewTreeObserver: ViewTreeObserver = mockk(relaxed = true)
        private val preDrawSlot = slot<ViewTreeObserver.OnPreDrawListener>()
        private val updateListenerSlot = slot<ValueAnimator.AnimatorUpdateListener>()
        private val animatorListenerSlot = slot<Animator.AnimatorListener>()
        private val fakeAnimator: ValueAnimator = mockk(relaxed = true)
        var extraEndSpacePx = 0

        init {
            every { list.context } returns mockk<Context>(relaxed = true)
            every { list.layoutManager } returns layoutManager
            every { list.adapter } returns adapter
            every { list.itemAnimator } returns itemAnimator
            every { list.viewTreeObserver } returns viewTreeObserver
            every { viewTreeObserver.isAlive } returns true
            every { viewTreeObserver.addOnPreDrawListener(capture(preDrawSlot)) } just Runs
            every { list.isAttachedToWindow } returns true
            every { list.height } returns listHeight
            every { list.isLayoutRequested } returns false
            every { list.hasPendingAdapterUpdates() } returns false
            every { list.childCount } returns rows.size
            every { list.getChildAt(any()) } answers { rows[firstArg()].view }
            every { list.getChildAdapterPosition(any()) } answers {
                val target = firstArg<View>()
                rows.firstOrNull { it.view === target }?.position ?: RecyclerView.NO_POSITION
            }
            every { layoutManager.spanCount } returns spanCount
            every { layoutManager.extraEndSpacePx } answers { extraEndSpacePx }
            every { layoutManager.extraEndSpacePx = any() } answers { extraEndSpacePx = firstArg() }
            for (row in rows) {
                every { layoutManager.getDecoratedLeft(row.view) } returns row.left
                every { layoutManager.getDecoratedTop(row.view) } returns row.top
                every { layoutManager.getDecoratedBottom(row.view) } returns row.bottom
            }
            every { adapter.itemCount } returns rows.size
            every { adapter.newStoriesRowPosition } returns 0
            every { anyConstructed<ValueAnimator>().addUpdateListener(capture(updateListenerSlot)) } just Runs
            every { anyConstructed<ValueAnimator>().addListener(capture(animatorListenerSlot)) } just Runs
        }

        fun firePreDraw(): Boolean = preDrawSlot.captured.onPreDraw()

        fun advanceTo(elapsedMs: Float) {
            every { fakeAnimator.animatedValue } returns elapsedMs
            updateListenerSlot.captured.onAnimationUpdate(fakeAnimator)
        }

        fun finishAnimation() {
            animatorListenerSlot.captured.onAnimationEnd(fakeAnimator)
        }
    }
}
