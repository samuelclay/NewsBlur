package com.newsblur.view

import android.view.View
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class StoryGridLayoutManagerTest {
    @Test
    fun scrollStartsAtTheVisibleStoryAfterAPrepend() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.runOnMainSync {
            val list = RecyclerView(instrumentation.targetContext)
            lateinit var layout: StoryGridLayoutManager
            var markOnScroll = true
            layout = StoryGridLayoutManager(list.context, 1) {
                if (markOnScroll) layout.findFirstVisibleItemPosition() else RecyclerView.NO_POSITION
            }
            list.layoutManager = layout
            var storyCount = 12
            val rows =
                object : RecyclerView.Adapter<RecyclerView.ViewHolder>() {
                    override fun getItemCount() = storyCount

                    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): RecyclerView.ViewHolder {
                        val row = View(parent.context)
                        row.layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 100)
                        return object : RecyclerView.ViewHolder(row) {}
                    }

                    override fun onBindViewHolder(holder: RecyclerView.ViewHolder, position: Int) = Unit
                }
            list.adapter = rows
            fun layoutList() {
                val size = View.MeasureSpec.makeMeasureSpec(300, View.MeasureSpec.EXACTLY)
                list.measure(size, size)
                list.layout(0, 0, 300, 300)
            }
            layoutList()
            layout.scrollToPositionWithOffset(2, 0)
            layoutList()
            storyCount += 2
            rows.notifyItemRangeInserted(0, 2)

            list.scrollBy(0, 200)

            assertEquals(4, layout.firstMarkableBeforeScroll)
            assertEquals(6, layout.findFirstVisibleItemPosition())

            markOnScroll = false
            list.scrollBy(0, 100)
            assertEquals(7, layout.findFirstVisibleItemPosition())
            assertEquals(RecyclerView.NO_POSITION, layout.firstMarkableBeforeScroll)
        }
    }
}
