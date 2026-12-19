package com.newsblur.view

import android.animation.Animator
import android.animation.ValueAnimator
import android.content.Context
import android.content.res.Resources
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.drawable.Drawable
import android.os.SystemClock
import android.view.View
import android.view.ViewGroupOverlay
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
import io.mockk.coEvery
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkObject
import io.mockk.mockkStatic
import io.mockk.slot
import io.mockk.unmockkAll
import io.mockk.verify
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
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
        mockkConstructor(ValueAnimator::class, LinearInterpolator::class, Rect::class, Paint::class)
        every { anyConstructed<Paint>().alpha = any() } just Runs
        every { anyConstructed<Paint>().color = any() } just Runs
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

    // While the tapped top inline row collapses from H_row -> 0, existing stories below must start at y = H_row
    // (never snapping to 0) and touch every arriving new row above them on every 5ms frame until settling at 0.
    @Test
    fun test_pushOffsetsWithCollapsingRow_startsExistingRowsAtPillHeightWithZeroSnapAndTouchesEveryFrame() {
        val pillHeight = 144f
        val heights = floatArrayOf(200f, 200f, 180f)
        val newHeight = 400f
        val total = NewStoriesTimeline.totalMs(2)

        val startProgress = floatArrayOf(0f, 0f, 1f)
        val startOffsets = NewStoriesTimeline.pushOffsetsWithCollapsingRow(heights, startProgress, pillHeight, 0f)
        assertEquals(
            "existing row 1 must have upward offset H_new - H_row so it starts at y = H_row without snapping to 0",
            newHeight - pillHeight,
            startOffsets[2],
            0.01f,
        )
        assertEquals(
            "existing row 1 must render at exact pill height at t = 0",
            pillHeight,
            newHeight - startOffsets[2],
            0.01f,
        )

        var elapsed = 0f
        while (elapsed <= total) {
            val newProgress = NewStoriesTimeline.rowProgress(2, elapsed)
            val progress = floatArrayOf(newProgress[0], newProgress[1], 1f)
            val offsets = NewStoriesTimeline.pushOffsetsWithCollapsingRow(heights, progress, pillHeight, elapsed)
            val remaining = NewStoriesTimeline.remainingCollapsingHeight(pillHeight, elapsed)

            var edge = remaining
            var finalTop = 0f
            for (row in heights.indices) {
                val hidden = heights[row] * (1f - progress[row])
                val visibleTop = finalTop - offsets[row] + hidden
                assertEquals("row $row visible top at ${elapsed}ms must touch above edge", edge, visibleTop, 0.01f)
                edge = finalTop + heights[row] - offsets[row]
                finalTop += heights[row]
            }

            val revealedNew = heights[0] * progress[0] + heights[1] * progress[1]
            val existingRowTop = newHeight - offsets[2]
            assertEquals(
                "existing row 1 top at ${elapsed}ms must equal remainingPillHeight + revealed new rows",
                remaining + revealedNew,
                existingRowTop,
                0.01f,
            )
            elapsed += 5f
        }

        val endOffsets = NewStoriesTimeline.pushOffsetsWithCollapsingRow(heights, floatArrayOf(1f, 1f, 1f), pillHeight, total)
        assertEquals(0f, NewStoriesTimeline.remainingCollapsingHeight(pillHeight, total), 0.01f)
        endOffsets.forEach { assertEquals(0f, it, 0.01f) }

        // Even when a single compact new story is shorter than the collapsing pill (H_new < H_row), existing row 1
        // must still start at y = H_row (negative offset, positive translationY) and glide down-to-up smoothly to H_new.
        val shortHeights = floatArrayOf(90f, 180f)
        val shortStart = NewStoriesTimeline.pushOffsetsWithCollapsingRow(shortHeights, floatArrayOf(0f, 1f), pillHeight, 0f)
        assertEquals(90f - pillHeight, shortStart[1], 0.01f)
        assertEquals(pillHeight, 90f - shortStart[1], 0.01f)
        val shortEnd =
            NewStoriesTimeline.pushOffsetsWithCollapsingRow(
                shortHeights,
                floatArrayOf(1f, 1f),
                pillHeight,
                NewStoriesTimeline.totalMs(1),
            )
        shortEnd.forEach { assertEquals(0f, it, 0.01f) }
    }

    // Starting NewStoriesEntrance with a CollapsingInlineRow must translate existing story rows from y = H_row
    // (NOT 0), clip arriving new rows directly beneath the collapsing pill, attach the overlay, and clean up on finish.
    @Test
    fun test_entranceWithCollapsingRow_translatesExistingRowsFromPillHeightAndClipsNewRowsBelowCollapsingPill() {
        val pillHeight = 144
        val fixture =
            EntranceFixture(
                spanCount = 1,
                listHeight = 900,
                rows =
                    listOf(
                        FakeChild(position = 0, left = 0, top = 0, width = 400, height = 200, bottom = 200, storyHash = "s:new0"),
                        FakeChild(position = 1, left = 0, top = 200, width = 400, height = 200, bottom = 400, storyHash = "s:new1"),
                        FakeChild(position = 2, left = 0, top = 400, width = 400, height = 200, bottom = 600, storyHash = "s:old0"),
                    ),
                newStoryHashes = setOf("s:new0", "s:new1"),
            )
        val collapsingBitmap = mockk<Bitmap>(relaxed = true)
        every { collapsingBitmap.isRecycled } returns false
        val collapsingRow =
            NewStoriesEntrance.CollapsingInlineRow(
                bitmap = collapsingBitmap,
                left = 0,
                top = 0,
                width = 400,
                height = pillHeight,
                decoratedHeight = pillHeight,
                backgroundColor = Color.TRANSPARENT,
            )

        val entrance =
            NewStoriesEntrance.start(
                fixture.list,
                fixture.adapter,
                setOf("s:new0", "s:new1"),
                atTop = true,
                collapsingRow = collapsingRow,
            )
        assertNotNull("start with collapsingRow must return an active entrance", entrance)
        assertTrue(fixture.firePreDraw())

        val overlaySlot = slot<Drawable>()
        verify(exactly = 1) { fixture.overlay.add(capture(overlaySlot)) }

        val startCanvas = mockk<Canvas>(relaxed = true)
        overlaySlot.captured.draw(startCanvas)
        verify(exactly = 1) { startCanvas.clipRect(0f, 0f, 400f, pillHeight.toFloat()) }
        verify(exactly = 1) { startCanvas.drawBitmap(collapsingBitmap, 0f, 0f, any()) }

        val new0 = fixture.rows[0]
        val new1 = fixture.rows[1]
        val old0 = fixture.rows[2]

        // At t = 0ms: existing story starts at y = 400 + (-256) = 144 (exact pill height, zero snap to 0!).
        assertEquals(-(400f - pillHeight), old0.translationY, 0.01f)
        assertEquals(pillHeight.toFloat(), old0.top + old0.translationY, 0.01f)
        assertEquals(0f, new0.alpha, 0.01f)
        assertEquals(0f, new1.alpha, 0.01f)
        assertEquals(200, new0.clipBounds?.top)
        assertEquals(200, new1.clipBounds?.top)

        // Mid-animation: collapsing pill sits at [0, remaining], new rows emerge directly underneath, old row touches below.
        val midMs = NewStoriesTimeline.DURATION_MS / 2f
        fixture.advanceTo(midMs)
        val remainingMid = NewStoriesTimeline.remainingCollapsingHeight(pillHeight.toFloat(), midMs)
        val newProgressMid = NewStoriesTimeline.rowProgress(2, midMs)
        val revealedMid = 200f * newProgressMid[0] + 200f * newProgressMid[1]
        assertEquals(remainingMid + revealedMid, old0.top + old0.translationY, 0.01f)
        val new0VisibleTop = new0.top + new0.translationY + (new0.clipBounds?.top ?: 0)
        assertEquals(remainingMid, new0VisibleTop, 1.0f)
        val new1VisibleTop = new1.top + new1.translationY + (new1.clipBounds?.top ?: 0)
        assertEquals(remainingMid + 200f * newProgressMid[0], new1VisibleTop, 1.0f)

        val midCanvas = mockk<Canvas>(relaxed = true)
        overlaySlot.captured.draw(midCanvas)
        verify(exactly = 1) { midCanvas.clipRect(0f, 0f, 400f, remainingMid) }
        verify(exactly = 1) { midCanvas.drawBitmap(collapsingBitmap, 0f, -(pillHeight - remainingMid), any()) }

        // At t = total: all rows reach final layout positions, clips clear, and finish() removes the overlay cleanly.
        val totalMs = NewStoriesTimeline.totalMs(2)
        fixture.advanceTo(totalMs)
        assertEquals(0f, new0.translationY, 0.01f)
        assertEquals(0f, new1.translationY, 0.01f)
        assertEquals(0f, old0.translationY, 0.01f)
        assertEquals(1f, new0.alpha, 0.01f)
        assertEquals(1f, new1.alpha, 0.01f)
        assertNull(new0.clipBounds)
        assertNull(new1.clipBounds)

        val endCanvas = mockk<Canvas>(relaxed = true)
        overlaySlot.captured.draw(endCanvas)
        verify(exactly = 0) { endCanvas.drawBitmap(any<Bitmap>(), any<Float>(), any<Float>(), any()) }

        fixture.finishAnimation()
        verify(exactly = 1) { fixture.overlay.remove(overlaySlot.captured) }
        assertEquals(0, fixture.extraEndSpacePx)
    }

    // Tapping the top inline row must defer removing the row from the adapter while RealtimeUpdates IO and story
    // commit are in flight, then clear cleanly on commit handoff or immediately if TapResult.None is returned.
    @OptIn(ExperimentalCoroutinesApi::class)
    @Test
    fun test_tappingInlineRowDefersRemovalUntilCommitOrNone() =
        runTest {
            mockkObject(NewStoriesPill.Companion)
            every { NewStoriesPill.style(any()) } just Runs
            every { ReaderMotion.visibility(any(), any()) } answers {
                firstArg<View>().visibility = secondArg()
            }

            val dispatcher = StandardTestDispatcher(testScheduler)
            val feedSet = FeedSet.singleFeed("42")
            val pillView = mockk<TextView>(relaxed = true)
            val resources = mockk<Resources>(relaxed = true)
            every { resources.getQuantityString(any(), any(), *anyVararg()) } returns "2 new stories"
            every { pillView.resources } returns resources
            every { pillView.layoutParams } returns null
            every { pillView.isAttachedToWindow } returns true
            val postedTimeouts = mutableListOf<Runnable>()
            every { pillView.postDelayed(any(), eq(1_500L)) } answers {
                postedTimeouts.add(firstArg())
                true
            }

            val realtimeUpdates = mockk<RealtimeUpdates>(relaxed = true)
            every { realtimeUpdates.readingSession() } returns 7L

            val inlineRowCounts = mutableListOf<Int>()
            val addedBatches = mutableListOf<List<String>>()
            var beforeTapCalls = 0
            lateinit var controller: NewStoriesPill
            controller =
                NewStoriesPill(
                    fragment = mockk<Fragment>(relaxed = true),
                    pill = pillView,
                    bottomAnchor = mockk<View>(relaxed = true),
                    realtimeUpdates = realtimeUpdates,
                    dbHelper = mockk<BlurDatabaseHelper>(relaxed = true),
                    feedSet = { feedSet },
                    onStoriesAdded = { hashes, _ -> addedBatches.add(hashes) },
                    onReplacedWithNewest = {},
                    onInlineRowChanged = { count, _ ->
                        inlineRowCounts.add(count)
                        if (count > 0) controller.setInlineRowOnScreen(true)
                    },
                    onBeforeTapInlineRow = { beforeTapCalls += 1 },
                )
            controller.ioDispatcher = dispatcher
            controller.tapScope = this

            // Case 1: TapResult.Insert defers inline-row removal through IO and onStoriesAdded until commit handoff.
            controller.render(RealtimeUpdates.NewStories(feedSet, listOf("42:1", "42:2"), Placement.TOP, 0))
            assertEquals(listOf(2), inlineRowCounts)
            inlineRowCounts.clear()

            val tapGate = CompletableDeferred<RealtimeUpdates.TapResult>()
            coEvery { realtimeUpdates.takeNewStoriesForTap(feedSet) } coAnswers {
                // RealtimeUpdates clears _newStories to NONE inside takeNewStoriesForTap before returning.
                controller.render(RealtimeUpdates.NewStories.NONE)
                tapGate.await()
            }
            every { realtimeUpdates.addToOpenList(listOf("42:1", "42:2"), 7L) } returns true

            controller.tap()
            assertEquals("onBeforeTapInlineRow must run before tap IO starts", 1, beforeTapCalls)

            // Let takeNewStoriesForTap start and emit render(NONE) while IO is still suspended on tapGate.
            testScheduler.runCurrent()
            assertTrue(
                "inline row must NOT be removed while tap IO is in flight",
                inlineRowCounts.isEmpty(),
            )

            // Complete tap IO with Insert: onStoriesAdded runs, and removal stays deferred until commit handoff!
            tapGate.complete(RealtimeUpdates.TapResult.Insert(listOf("42:1", "42:2"), Placement.TOP))
            advanceUntilIdle()
            assertEquals(listOf(listOf("42:1", "42:2")), addedBatches)
            assertTrue(
                "inline row removal must stay deferred until ItemSetFragment commits the added stories",
                inlineRowCounts.isEmpty(),
            )

            // Once ItemSetFragment commits and calls finishDeferredInlineRowRemoval(), the inline row clears once.
            assertTrue(
                "finishDeferredInlineRowRemoval must report true when deferral was still active at commit time",
                controller.finishDeferredInlineRowRemoval(),
            )
            assertEquals(listOf(0), inlineRowCounts)
            assertFalse(
                "a second finishDeferredInlineRowRemoval call must report false",
                controller.finishDeferredInlineRowRemoval(),
            )

            // Case 2: TapResult.None also suppresses early removal during IO, then clears cleanly on completion.
            inlineRowCounts.clear()
            controller.render(RealtimeUpdates.NewStories(feedSet, listOf("42:3"), Placement.TOP, 0))
            assertEquals(listOf(1), inlineRowCounts)
            inlineRowCounts.clear()

            val noneGate = CompletableDeferred<RealtimeUpdates.TapResult>()
            coEvery { realtimeUpdates.takeNewStoriesForTap(feedSet) } coAnswers {
                controller.render(RealtimeUpdates.NewStories.NONE)
                noneGate.await()
            }

            controller.tap()
            testScheduler.runCurrent()
            assertTrue("inline row must NOT clear early while TapResult.None IO is in flight", inlineRowCounts.isEmpty())

            noneGate.complete(RealtimeUpdates.TapResult.None)
            advanceUntilIdle()
            assertEquals("TapResult.None must immediately release deferral and remove the inline row", listOf(0), inlineRowCounts)

            // Case 3: If the 1.5s deferral timeout fires before DiffUtil commits, the inline row is removed early
            // and the late commit's finishDeferredInlineRowRemoval() returns false so no stale snapshot replays.
            inlineRowCounts.clear()
            postedTimeouts.clear()
            controller.render(RealtimeUpdates.NewStories(feedSet, listOf("42:4"), Placement.TOP, 0))
            assertEquals(listOf(1), inlineRowCounts)
            inlineRowCounts.clear()

            coEvery { realtimeUpdates.takeNewStoriesForTap(feedSet) } coAnswers {
                controller.render(RealtimeUpdates.NewStories.NONE)
                RealtimeUpdates.TapResult.Insert(listOf("42:4"), Placement.TOP)
            }
            every { realtimeUpdates.addToOpenList(listOf("42:4"), 7L) } returns true

            controller.tap()
            advanceUntilIdle()
            assertTrue("inline row stays deferred waiting for DiffUtil commit", inlineRowCounts.isEmpty())
            assertEquals("tap must schedule the 1.5s deferral timeout", 1, postedTimeouts.size)

            // Simulate the slow-reload timeout firing before DiffUtil finishes committing.
            postedTimeouts.single().run()
            assertEquals("timeout must remove the deferred inline row immediately", listOf(0), inlineRowCounts)
            assertFalse(
                "late commit after timeout must see finishDeferredInlineRowRemoval() == false so stale snapshot is dropped",
                controller.finishDeferredInlineRowRemoval(),
            )
        }

    private class FakeChild(
        val position: Int,
        val left: Int,
        val top: Int,
        val width: Int,
        val height: Int,
        val bottom: Int,
        val storyHash: String? = null,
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
        newStoryHashes: Set<String> = emptySet(),
    ) {
        val list: RecyclerView = mockk(relaxed = true)
        val layoutManager: StoryGridLayoutManager = mockk(relaxed = true)
        val adapter: StoryViewAdapter = mockk(relaxed = true)
        val itemAnimator: RecyclerView.ItemAnimator = mockk(relaxed = true)
        val viewTreeObserver: ViewTreeObserver = mockk(relaxed = true)
        val overlay: ViewGroupOverlay = mockk(relaxed = true)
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
            every { list.overlay } returns overlay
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
            every { adapter.newStoriesRowPosition } returns if (newStoryHashes.isEmpty()) 0 else -1
            every { adapter.storyHashAtDisplayPosition(any()) } answers {
                val pos = firstArg<Int>()
                rows.firstOrNull { it.position == pos }?.storyHash
            }
            every { adapter.displayPositionsOfStories(any()) } answers {
                val target = firstArg<Set<String>>()
                rows.filter { it.storyHash != null && it.storyHash in target }.map { it.position }
            }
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
