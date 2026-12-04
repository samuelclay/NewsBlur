package com.newsblur.preference

import android.content.SharedPreferences
import com.newsblur.util.ListTextSize
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.SpacingStyle
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Test_ReaderAppearance.kt covers the rules in ReaderAppearance.kt that a reader would notice breaking. */
class Test_ReaderAppearance {
    private val values = mutableMapOf<String, Any>()
    private val editor =
        mockk<SharedPreferences.Editor>(relaxed = true).apply {
            every { putString(any(), any()) } answers {
                values[firstArg()] = secondArg<String>()
                this@apply
            }
            every { putFloat(any(), any()) } answers {
                values[firstArg()] = secondArg<Float>()
                this@apply
            }
        }
    private val preferences =
        mockk<SharedPreferences> {
            every { getString(any(), any()) } answers { values[firstArg()] as? String ?: secondArg() }
            every { getFloat(any(), any()) } answers { values[firstArg()] as? Float ?: secondArg() }
            every { contains(any()) } answers { values.containsKey(firstArg()) }
            every { edit() } returns editor
        }
    private val appearance = ReaderAppearance(preferences)

    @Test
    fun test_story_list_follows_the_feed_list_size_only_until_the_feed_list_changes() {
        values["list_text_size"] = ListTextSize.L.size
        assertEquals(ListTextSize.L.size, appearance.titleTextSize)

        appearance.setFeedTextSize(ListTextSize.XS.size)

        assertEquals("xs", appearance.value(ReaderAppearance.FEED_SIZE))
        assertEquals(ListTextSize.L.size, appearance.titleTextSize)
    }

    @Test
    fun test_story_list_spacing_set_on_its_own_leaves_the_feed_list_alone() {
        appearance.setTitleSpacingStyle(SpacingStyle.COMPACT)

        assertEquals(SpacingStyle.COMPACT, appearance.titleSpacingStyle)
        assertEquals("comfortable", appearance.value(ReaderAppearance.FEED_SPACING))
    }

    @Test
    fun test_a_single_change_leaves_the_preset_and_applying_it_returns() {
        assertEquals("standard", appearance.currentPreset(ReaderAppearanceArea.FEEDS)?.name)

        appearance.set("fl_counts", "plain")
        assertNull(appearance.currentPreset(ReaderAppearanceArea.FEEDS))

        appearance.applyPreset("standard", ReaderAppearanceArea.FEEDS)
        assertEquals("standard", appearance.currentPreset(ReaderAppearanceArea.FEEDS)?.name)
        assertEquals("square", appearance.value("fl_counts"))
    }

    @Test
    fun test_every_preset_is_recognized_after_it_is_applied_and_stays_in_its_own_area() {
        ReaderAppearanceArea.entries.forEach { area ->
            ReaderAppearance.presets(area).forEach { preset ->
                appearance.applyPreset(preset.name, area)
                assertEquals(preset.name, appearance.currentPreset(area)?.name)
            }
            appearance.applyPreset("standard", area)
        }
        ReaderAppearanceArea.entries.forEach { area ->
            assertEquals("standard", appearance.currentPreset(area)?.name)
        }
    }

    @Test
    fun test_a_story_titles_preset_sets_spacing_without_moving_the_feed_list() {
        appearance.applyPreset("compact", ReaderAppearanceArea.TITLES)
        assertEquals(SpacingStyle.COMPACT, appearance.titleSpacingStyle)
        assertEquals("comfortable", appearance.value(ReaderAppearance.FEED_SPACING))

        appearance.applyPreset("headline", ReaderAppearanceArea.TITLES)
        assertEquals(SpacingStyle.COMFORTABLE, appearance.titleSpacingStyle)
    }

    @Test
    fun test_a_folder_style_saved_before_folders_had_a_color_reads_as_written() {
        values["fl_folders"] = "quiet"

        assertEquals("regular", appearance.value("fl_folders"))
    }

    @Test
    fun test_listeners_hear_the_changed_key_and_null_for_a_preset() {
        val heard = mutableListOf<String?>()
        val listener = ReaderAppearance.Listener { heard += it }
        ReaderAppearance.addListener(listener)
        try {
            appearance.set("sd_lede", "on")
            appearance.applyPreset("standard", ReaderAppearanceArea.DETAIL)
        } finally {
            ReaderAppearance.removeListener(listener)
        }
        assertEquals(listOf("sd_lede", null), heard)
    }
}
