package com.newsblur.database

import android.content.Context
import android.graphics.Color
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.FeedListLayoutPalette
import com.newsblur.design.StoryCardPalette
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.domain.Story
import com.newsblur.util.FeedListStyle
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryRowLayout
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Test_StoryRowStyle.kt verifies read fades in StoryRowStyle.kt and StoryCardPalette.kt, tag contrast in
 * StoryHeaderPalette.kt and Terminal mixed-feed domain prefetch scoping in StoryViewAdapter.kt.
 */
class Test_StoryRowStyle {
    private fun withAndroidColors(checks: (Context) -> Unit) {
        val context = mockk<Context>()
        mockkStatic(ContextCompat::class, Color::class)
        try {
            // Resolve the opaque backgrounds from colors.xml so a palette change exercises the same tests.
            val document = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(File("src/main/res/values/colors.xml"))
            val colors = document.getElementsByTagName("color")
            val values = (0 until colors.length).map { colors.item(it) as Element }.associate { it.getAttribute("name") to it.textContent }
            val names = R.color::class.java.fields.associate { it.getInt(null) to it.name }
            every { ContextCompat.getColor(context, any()) } answers {
                val value = values.getValue(names.getValue(arg<Int>(1)))
                val hex = (if (value.startsWith("@color/")) values.getValue(value.substringAfter('/')) else value).removePrefix("#")
                val rgb = if (hex.length == 3) hex.map { "$it$it" }.joinToString("") else hex
                Color.BLACK or rgb.toInt(16)
            }
            every { Color.alpha(any<Int>()) } answers { firstArg<Int>() ushr 24 }
            every { Color.red(any<Int>()) } answers { firstArg<Int>() ushr 16 and 255 }
            every { Color.green(any<Int>()) } answers { firstArg<Int>() ushr 8 and 255 }
            every { Color.blue(any<Int>()) } answers { firstArg<Int>() and 255 }
            every { Color.argb(any<Int>(), any<Int>(), any<Int>(), any<Int>()) } answers {
                (arg<Int>(0) shl 24) or (arg<Int>(1) shl 16) or (arg<Int>(2) shl 8) or arg<Int>(3)
            }
            checks(context)
        } finally {
            unmockkStatic(ContextCompat::class, Color::class)
        }
    }

    @Test
    fun test_header_rules_keep_visible_site_colors_and_correct_only_low_contrast_ones() =
        withAndroidColors { context ->
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.DARK, ThemeValue.BLACK, ThemeValue.SEPIA)) {
                val palette = StoryHeaderPalette.colors(context, theme)
                for (site in listOf(0xFF00183F.toInt(), 0xFF467457.toInt(), 0xFFFFF5E7.toInt())) {
                    val cases =
                        listOf(
                            Triple(StoryHeaderLayout.NIGHT, "dark", palette.night),
                            Triple(StoryHeaderLayout.SPINE, "light", palette.siteWash(site)),
                            Triple(StoryHeaderLayout.SPINE, "none", palette.paper),
                            Triple(StoryHeaderLayout.DATELINE, "none", palette.paper),
                            Triple(StoryHeaderLayout.DATELINE, "light", palette.siteWash(site)),
                            Triple(StoryHeaderLayout.DATELINE, "dark", StoryHeaderPalette.darkTintGradient(site)[0]),
                            Triple(StoryHeaderLayout.TINTED, "light", palette.siteWash(site)),
                            Triple(StoryHeaderLayout.POSTER, "dark", StoryHeaderPalette.darkTintGradient(site)[0]),
                        )
                    for ((layout, tint, ground) in cases) {
                        val rule = palette.siteRule(layout, site, tint)
                        val contrast = ColorUtils.calculateContrast(rule, ground)
                        assertTrue("$theme $layout/$tint $contrast", contrast >= 3.0)
                        if (ColorUtils.calculateContrast(site, ground) >= 3.0) assertEquals("$theme $layout/$tint", site, rule)
                    }
                    // Dark tint gradient must keep both stops readable behind white ink across all site colors.
                    val gradient = StoryHeaderPalette.darkTintGradient(site)
                    assertTrue("$theme darkTint hi contrast", ColorUtils.calculateContrast(Color.WHITE, gradient[0]) >= 4.5)
                    assertTrue("$theme darkTint lo contrast", ColorUtils.calculateContrast(Color.WHITE, gradient[1]) >= 4.5)
                }
            }
        }

    @Test
    fun test_tinted_tag_contrast_includes_the_pill_over_the_header_wash() =
        withAndroidColors { context ->
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.DARK, ThemeValue.BLACK, ThemeValue.SEPIA)) {
                val palette = StoryHeaderPalette.colors(context, theme)
                for (site in listOf(0xFFDD6677.toInt(), 0xFF467457.toInt(), 0xFF888888.toInt())) {
                    val tag = palette.tintedTag(site, "pill")
                    val ground = ColorUtils.compositeColors(tag.fill, palette.siteWash(site))
                    val contrast = ColorUtils.calculateContrast(tag.ink, ground)
                    assertTrue("$theme ${site.toUInt().toString(16)} $contrast", contrast >= 4.5)
                }
            }
        }

    @Test
    fun test_tinted_ghost_keeps_all_five_tones_distinct_and_visibly_dims_read_text() =
        withAndroidColors { context ->
            val site = 0xFF11BBBB.toInt()
            val tones = listOf("black", "dark", "gray", "light", "lighter")
            val reads = listOf("weight", "soft", "fade", "dim", "ghost")
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.DARK, ThemeValue.BLACK, ThemeValue.SEPIA)) {
                val palette = StoryRowLayoutPalette.colors(context, theme)
                val unreadPaper = ColorUtils.compositeColors(palette.wash(site, StoryRowLayoutPalette.TINT_UNREAD), palette.paper)
                val readPaper = ColorUtils.compositeColors(palette.wash(site, StoryRowLayoutPalette.TINT_READ), palette.paper)

                // Unread tones keep strong readability (>= 4.5) and strict tone order.
                val unreadContrasts = tones.map { ColorUtils.calculateContrast(palette.textOnTint(site, null, it), unreadPaper) }
                assertTrue("$theme unread $unreadContrasts", unreadContrasts.all { it >= 4.5 })
                assertTrue("$theme unread $unreadContrasts", unreadContrasts.zipWithNext().all { (a, b) -> a > b })

                // Read stories visibly dim across weight -> soft -> fade -> dim -> ghost while preserving tone order.
                var prev: List<Double>? = null
                val titleByRead = mutableMapOf<String, Double>()
                for (read in reads) {
                    val contrasts = tones.map { ColorUtils.calculateContrast(palette.textOnTint(site, read, it), readPaper) }
                    assertTrue("$theme $read $contrasts", contrasts.all { it >= 1.15 })
                    assertTrue("$theme $read $contrasts", contrasts.zipWithNext().all { (a, b) -> a > b })
                    prev?.let { previous ->
                        assertTrue("$theme $read must dim below prior step: $contrasts vs $previous", contrasts.zip(previous).all { (cur, p) -> cur < p })
                    }
                    titleByRead[read] = contrasts.first()
                    prev = contrasts
                }
                assertTrue("$theme ghost headline must visibly fade: ${titleByRead["ghost"]}", titleByRead.getValue("ghost") < 3.5)
                assertTrue(
                    "$theme fade headline must drop noticeably below weight: ${titleByRead["fade"]} vs ${titleByRead["weight"]}",
                    titleByRead.getValue("fade") < titleByRead.getValue("weight") * 0.6,
                )
            }
        }

    @Test
    fun test_story_text_preserves_tone_and_read_order_even_at_the_faintest_settings() {
        val tones = listOf("black", "dark", "gray", "light", "lighter")
        val reads = listOf("weight", "soft", "fade", "dim", "ghost")
        for (tone in tones) {
            val fades = reads.map { ReaderTextStyle.storyFade(tone, it) }
            assertEquals(ReaderTextStyle.storyFade(tone, null), fades.first(), 0f)
            assertTrue("$tone $fades", fades.all { it in 0f..1f } && fades.zipWithNext().all { (a, b) -> a < b })
        }
        for (read in reads) {
            val fades = tones.map { ReaderTextStyle.storyFade(it, read) }
            assertTrue("$read $fades", fades.zipWithNext().all { (a, b) -> a < b })
        }
    }

    @Test
    fun test_read_opacity_scales_by_fade_choice_and_keeps_unread_opaque() {
        val base = StoryCardPalette.colors(ThemeValue.LIGHT).readOpacity
        for (choice in listOf("fade", "soft", "weight", "dim", "ghost")) {
            assertEquals(1f, StoryRowStyle.readOpacity(base, isRead = false, blend = StoryRowStyle.readBlendFor(choice)), 0.0001f)
        }
        val weight = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("weight"))
        val soft = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("soft"))
        val fade = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("fade"))
        val dim = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("dim"))
        val ghost = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("ghost"))

        assertEquals(base, fade, 0.0001f)
        assertTrue(weight > soft && soft > fade && fade > dim && dim > ghost && ghost > 0f)
    }

    @Test
    fun test_cover_and_glass_fades_progressively_darken_read_photos_and_leave_unread_photos_untinted() {
        val choices = listOf("weight", "soft", "fade", "dim", "ghost")
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val palette = StoryCardPalette.colors(theme)
            val strengths = choices.map { palette.photoReadTint(it, isRead = true) ushr 24 }
            assertEquals(0, strengths.first())
            assertTrue("$theme $strengths", strengths.zipWithNext().all { (a, b) -> a < b })
            assertTrue(strengths.last() < 255)
            for (choice in choices) {
                assertEquals(0, palette.photoReadTint(choice, isRead = false) ushr 24)
            }
            val opacity = choices.map { StoryCardChrome.readContentAlpha(it, palette.readOpacity, isRead = true) }
            assertTrue("$theme $opacity", opacity.zipWithNext().all { (a, b) -> a > b })
        }
    }

    @Test
    fun test_poster_fade_preserves_the_same_strength_but_changes_direction_with_the_ink() {
        val palette = StoryCardPalette.colors(ThemeValue.LIGHT)
        for (choice in listOf("soft", "fade", "dim", "ghost")) {
            val dark = palette.photoReadTint(choice, isRead = true, ink = Color.WHITE)
            val light = palette.photoReadTint(choice, isRead = true, ink = Color.BLACK)
            assertEquals(dark ushr 24, light ushr 24)
            for (shift in listOf(0, 8, 16)) {
                assertTrue((dark ushr shift and 255) < 128)
                assertTrue((light ushr shift and 255) > 128)
            }
        }
    }

    @Test
    fun test_terminal_domain_prefetch_runs_only_for_mixed_feed_row_lists_and_deduplicates() {
        val stories =
            listOf(
                Story().apply { feedId = "10" },
                Story().apply { feedId = "10" },
                Story().apply { feedId = "20" },
                Story().apply { feedId = "30" },
                Story().apply {
                    feedId = "40"
                    isBriefingSummary = true
                },
                Story().apply { feedId = "" },
            )
        val cached = setOf("20")

        assertEquals(
            setOf("10", "30"),
            uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = false, StoryRowLayout.TERMINAL, stories, cached),
        )
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = true, StoryRowLayout.TERMINAL, stories, cached).isEmpty())
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.GRID_M, singleFeed = false, StoryRowLayout.TERMINAL, stories, cached).isEmpty())
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = false, StoryRowLayout.STANDARD, stories, cached).isEmpty())
    }

    @Test
    fun test_unread_count_badges_keep_white_digits_and_preserve_plain_hues() =
        withAndroidColors { context ->
            // Focus green, saved blue, neutral gray, and saturated site colors keep crisp white digits;
            // only genuinely pale site colors switch to dark ink.
            assertEquals(Color.WHITE, FeedListLayoutPalette.countText(0xFF6EA74A.toInt()))
            assertEquals(Color.WHITE, FeedListLayoutPalette.countText(0xFF11448B.toInt()))
            assertEquals(Color.WHITE, FeedListLayoutPalette.countText(0xFFB3B6AD.toInt()))
            assertEquals(Color.WHITE, FeedListLayoutPalette.countText(0xFFE67E22.toInt()))
            assertTrue(FeedListLayoutPalette.countText(0xFFFEF08A.toInt()) != Color.WHITE)
            assertTrue(FeedListLayoutPalette.countText(Color.WHITE) != Color.WHITE)

            // Every theme uses crisp light/white digits on neutral badges at full strength, keeps plain green vibrant,
            // and switches faded badges (strength 0.5) to high-contrast ink so digits remain legible on light and sepia.
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
                val palette = FeedListLayoutPalette.colors(context, theme)
                assertTrue("Neutral badge digits must be light/white in $theme", ColorUtils.calculateLuminance(palette.neutralBadgeText) > 0.75)
                assertEquals(
                    palette.neutralBadgeText,
                    FeedListStyle.badgeTextColor(palette.countFill(palette.neutralBadgeFill, 1f), palette.neutralBadgeText, 1f),
                )
                for (baseFill in listOf(palette.neutralBadgeFill, 0xFF6EA74A.toInt(), 0xFF11448B.toInt())) {
                    val fadedFill = palette.countFill(baseFill, 0.5f)
                    val fadedText = FeedListStyle.badgeTextColor(fadedFill, Color.WHITE, 0.5f)
                    val composited = ColorUtils.compositeColors(fadedText, fadedFill)
                    val contrast = ColorUtils.calculateContrast(composited, fadedFill)
                    assertTrue("Faded badge digits must stay legible in $theme (contrast=$contrast)", contrast >= 4.5)
                }
                val plainGreen = palette.plainCount(if (palette.isDark) 0xFF7FC75A.toInt() else 0xFF4F8A2C.toInt(), 1f)
                assertTrue("Plain focus count must keep its green hue in $theme", Color.green(plainGreen) > Color.red(plainGreen) + 40)
            }
        }
}
