package com.newsblur.database

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import androidx.core.content.ContextCompat
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.FeedListLayoutPalette
import com.newsblur.design.StoryCardPalette
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.domain.Story
import com.newsblur.fragment.ReadingStoryHeader
import com.newsblur.util.FeedListLayout
import com.newsblur.util.FeedListLayoutStyle
import com.newsblur.util.FeedListStyle
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryHeaderLead
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryRowLayout
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.abs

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

    private fun inMemoryAppearance(initial: Map<String, String> = emptyMap()): ReaderAppearance {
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

    @Test
    fun test_story_text_preserves_tone_and_read_order_even_at_the_faintest_settings() {
        val tones = listOf("black", "dark", "gray", "light", "lighter")
        val reads = listOf("weight", "soft", "fade", "dim", "ghost")
        for (tone in tones) {
            val unread = ReaderTextStyle.storyFade(tone, null)
            val fades = reads.map { ReaderTextStyle.storyFade(tone, it) }
            assertTrue("$tone Full must fade gently below unread: $unread vs ${fades.first()}", unread < fades.first())
            assertTrue("$tone $fades", fades.all { it in 0f..1f } && fades.zipWithNext().all { (a, b) -> a < b })
            val steps = (listOf(unread) + fades).zipWithNext().map { (a, b) -> b - a }
            assertTrue("$tone storyFade steps must be strictly linear: $steps", steps.all { abs(it - steps.first()) < 0.0001f })
            assertEquals(ReaderTextStyle.storyFade(tone, "dim"), ReaderTextStyle.storyFade(tone, "unknown"), 0f)
        }
        for (read in reads) {
            val fades = tones.map { ReaderTextStyle.storyFade(it, read) }
            assertTrue("$read $fades", fades.zipWithNext().all { (a, b) -> a < b })
        }
    }

    @Test
    fun test_read_scale_steps_linearly_across_all_five_options_with_dim_default() {
        val choices = listOf("weight", "soft", "fade", "dim", "ghost")

        // ReaderTextStyle.readKeep: 1.0 unread, linear 0.88 / 0.70 / 0.52 / 0.35 / 0.18, Dim (0.35) default.
        assertEquals(1.0f, ReaderTextStyle.readKeep(null), 0.0001f)
        val keeps = choices.map { ReaderTextStyle.readKeep(it) }
        assertEquals(listOf(0.88f, 0.70f, 0.52f, 0.35f, 0.18f), keeps)
        assertEquals(ReaderTextStyle.readKeep("dim"), ReaderTextStyle.readKeep("unknown"), 0.0001f)
        val keepDrops = keeps.zipWithNext().map { (a, b) -> a - b }
        assertTrue("readKeep must drop linearly: $keepDrops", keepDrops.all { it in 0.16f..0.19f })

        // StoryRowStyle.readOpacity & readBlendFor: unread stays 1f, Faded matches base, default matches Dim.
        val base = StoryCardPalette.colors(ThemeValue.LIGHT).readOpacity
        for (choice in choices) {
            assertEquals(1f, StoryRowStyle.readOpacity(base, isRead = false, blend = StoryRowStyle.readBlendFor(choice)), 0.0001f)
        }
        val blends = choices.map { StoryRowStyle.readBlendFor(it) }
        val blendSteps = blends.zipWithNext().map { (a, b) -> b - a }
        assertTrue("readBlendFor must step linearly: $blends", blendSteps.all { abs(it - 0.36f) < 0.0001f })
        assertEquals(StoryRowStyle.readBlendFor("dim"), StoryRowStyle.readBlendFor("unknown"), 0.0001f)

        val opacities = choices.map { StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor(it)) }
        assertEquals(base, opacities[2], 0.0001f)
        assertTrue("$opacities", opacities.zipWithNext().all { (a, b) -> a > b } && opacities.last() > 0f)

        // StoryRowStyle.readAlpha: 255 unread, strictly linear across all 5 read choices, default matches Dim.
        val fadedAlpha = (255f * 0.35f).toInt()
        val appearance = inMemoryAppearance()
        val rowStyle = StoryRowStyle(mockk(), appearance, mockk())
        val alphas =
            choices.map { choice ->
                appearance.set("st_read", choice)
                assertEquals(255, rowStyle.readAlpha(fadedAlpha, isRead = false))
                rowStyle.readAlpha(fadedAlpha, isRead = true)
            }
        assertTrue("Full must gently dim images below 255: $alphas", alphas.first() < 255)
        assertTrue("readAlpha must strictly decrease: $alphas", alphas.zipWithNext().all { (a, b) -> a > b } && alphas.last() >= 13)
        val alphaDrops = alphas.zipWithNext().map { (a, b) -> a - b }
        assertTrue("readAlpha drops must be linear within rounding: $alphaDrops", alphaDrops.max() - alphaDrops.min() <= 1)
        assertEquals(alphas[3], StoryRowStyle.readAlpha(fadedAlpha, isRead = true, choice = "unknown"))
    }

    @Test
    fun test_read_title_weight_stays_bold_on_standard_full_and_drops_only_on_wire_and_quiet() {
        val context = mockk<Context>()
        val layouts =
            mockk<StoryRowLayoutStyle> {
                every { titleTypeface(any(), any()) } returns null
            }
        val regular = mockk<Typeface>()
        val medium = mockk<Typeface>()
        val bold = mockk<Typeface>()
        mockkStatic(ResourcesCompat::class)
        try {
            every { ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) } returns regular
            every { ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) } returns medium
            every { ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas) } returns bold

            val appearance = inMemoryAppearance(mapOf("st_title" to "bold"))
            val rowStyle = StoryRowStyle(context, appearance, layouts)

            // Standard never drops read title weight, even under Full ("weight").
            for (choice in listOf("weight", "soft", "fade", "dim", "ghost")) {
                appearance.set("st_read", choice)
                assertEquals("Standard unread ($choice)", bold, rowStyle.titleTypeface(isRead = false, layout = StoryRowLayout.STANDARD))
                assertEquals("Standard read ($choice) must keep bold weight", bold, rowStyle.titleTypeface(isRead = true, layout = StoryRowLayout.STANDARD))
            }

            // Wire and Quiet still drop bold -> regular on read regardless of st_read.
            for (choice in listOf("weight", "dim")) {
                appearance.set("st_read", choice)
                assertEquals("Wire unread ($choice)", bold, rowStyle.titleTypeface(isRead = false, layout = StoryRowLayout.WIRE))
                assertEquals("Wire read ($choice) must drop to regular", regular, rowStyle.titleTypeface(isRead = true, layout = StoryRowLayout.WIRE))
                assertEquals("Quiet read ($choice) must drop to regular", regular, rowStyle.titleTypeface(isRead = true, layout = StoryRowLayout.QUIET))
            }
        } finally {
            unmockkStatic(ResourcesCompat::class)
        }

        // Card chrome drops the old readChoice == "weight" font-weight mode while keeping Quiet's forceLightRead.
        val cardRegular = mockk<Typeface>()
        val cardBold = mockk<Typeface>()
        val cardTypefaces =
            mockk<StoryCardTypefaces> {
                every { sans("regular") } returns cardRegular
                every { sans("bold") } returns cardBold
            }
        for (choice in listOf("weight", "soft", "fade", "dim", "ghost")) {
            assertFalse(StoryCardChrome.shouldLightenReadWeight(choice, isRead = true))
            assertEquals(
                cardBold,
                StoryCardChrome.resolveTitleTypeface(cardTypefaces, weight = "bold", readChoice = choice, isRead = true),
            )
        }
        assertEquals(
            cardRegular,
            StoryCardChrome.resolveTitleTypeface(cardTypefaces, weight = "bold", readChoice = "weight", isRead = true, forceLightRead = true),
        )
    }

    @Test
    fun test_cover_and_glass_fades_progressively_darken_read_photos_and_leave_unread_photos_untinted() {
        val choices = listOf("weight", "soft", "fade", "dim", "ghost")
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val palette = StoryCardPalette.colors(theme)
            val strengths = choices.map { palette.photoReadTint(it, isRead = true) ushr 24 }
            assertTrue("$theme Full must apply a gentle non-zero photo tint: $strengths", strengths.first() > 0)
            assertTrue("$theme $strengths", strengths.zipWithNext().all { (a, b) -> a < b })
            val tintSteps = strengths.zipWithNext().map { (a, b) -> b - a }
            assertTrue("$theme photoReadTint steps must be linear: $tintSteps", tintSteps.max() - tintSteps.min() <= 3)
            assertTrue(strengths.last() < 255)
            assertEquals(strengths[3], palette.photoReadTint("unknown", isRead = true) ushr 24)
            for (choice in choices) {
                assertEquals(0, palette.photoReadTint(choice, isRead = false) ushr 24)
                assertEquals(1f, StoryCardChrome.readContentAlpha(choice, palette.readOpacity, isRead = false), 0.0001f)
            }
            val opacity = choices.map { StoryCardChrome.readContentAlpha(it, palette.readOpacity, isRead = true) }
            assertEquals(listOf(0.88f, 0.70f, 0.52f, 0.35f, 0.18f), opacity)
            assertEquals(0.35f, StoryCardChrome.readContentAlpha("unknown", palette.readOpacity, isRead = true), 0.0001f)
        }
    }

    @Test
    fun test_poster_fade_preserves_the_same_strength_but_changes_direction_with_the_ink() {
        val palette = StoryCardPalette.colors(ThemeValue.LIGHT)
        for (choice in listOf("weight", "soft", "fade", "dim", "ghost")) {
            val dark = palette.photoReadTint(choice, isRead = true, ink = Color.WHITE)
            val light = palette.photoReadTint(choice, isRead = true, ink = Color.BLACK)
            assertTrue((dark ushr 24) > 0)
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

    @Test
    fun test_story_header_density_metrics_scale_strictly_monotonically_for_every_layout() {
        val densities = listOf(SpacingStyle.TIGHT, SpacingStyle.COMPACT, SpacingStyle.COMFORTABLE, SpacingStyle.ROOMY, SpacingStyle.AIRY)

        // Standard scales title top margin (5/7/10/14/18dp), bottom padding (4/6/8/11/14dp), and byline top (5/6/8/10/13dp) cleanly.
        val stdMetrics =
            densities.map { ReadingStoryHeader.densityMetrics(StoryHeaderLayout.STANDARD, "default", it, isWide = false, hasLead = false) }
        assertEquals(listOf(5, 7, 10, 14, 18), stdMetrics.map { it.titleTopMarginDp })
        assertEquals(listOf(4, 6, 8, 11, 14), stdMetrics.map { it.bottomDp })
        assertEquals(listOf(5, 6, 8, 10, 13), stdMetrics.map { it.bylineTopDp })

        val layoutVariants =
            mapOf(
                StoryHeaderLayout.COVER to listOf("default", "tall"),
                StoryHeaderLayout.TERMINAL to listOf("default", "boxed"),
                StoryHeaderLayout.CARD to listOf("default", "wide-thumb"),
                StoryHeaderLayout.SPLITHERO to listOf("default", "photo-left"),
                StoryHeaderLayout.DOSSIER to listOf("default", "grid-2x2"),
            )

        for (layout in StoryHeaderLayout.entries) {
            val variants = layoutVariants[layout] ?: listOf("default")
            for (variant in variants) {
                for (isWide in listOf(false, true)) {
                    val hasLead = layout.lead != StoryHeaderLead.NONE
                    val steps =
                        densities.map { spacing ->
                            ReadingStoryHeader.densityMetrics(layout, variant, spacing, isWide = isWide, hasLead = hasLead)
                        }
                    val label = "$layout/$variant/wide=$isWide"

                    // Outer vertical padding strictly increases across all 5 density steps.
                    val outerVertical = steps.map { it.topDp + it.bottomDp }
                    assertTrue("$label outer top+bottom must strictly increase: $outerVertical", outerVertical.zipWithNext().all { (a, b) -> a < b })
                    if (layout == StoryHeaderLayout.STANDARD) {
                        val titleTops = steps.map { it.titleTopMarginDp }
                        assertTrue("$label Standard titleTopMarginDp must strictly increase: $titleTops", titleTops.zipWithNext().all { (a, b) -> a < b })
                    }
                    if (layout == StoryHeaderLayout.OVERLAP) {
                        assertTrue("$label Overlap header top must stay >= 12dp: ${steps.map { it.topDp }}", steps.all { it.topDp >= 12 })
                    }

                    // Inter-element spacing strictly increases across all 5 density steps.
                    val interElementGap = steps.map { it.prefaceBottomDp + it.bylineTopDp + it.tagsTopDp }
                    assertTrue("$label inter-element gap must strictly increase: $interElementGap", interElementGap.zipWithNext().all { (a, b) -> a < b })
                    if (layout == StoryHeaderLayout.BYLINE) {
                        val titleRowTops = steps.map { it.titleRowTopMarginDp }
                        assertTrue("$label Byline titleRowTopMarginDp must strictly increase: $titleRowTops", titleRowTops.zipWithNext().all { (a, b) -> a < b })
                    }
                    if (layout == StoryHeaderLayout.DOSSIER) {
                        val dossierGaps = steps.map { it.dossierGridTopDp + it.dossierCellPadTopDp + it.dossierCellPadBottomDp }
                        assertTrue("$label Dossier spec bar padding must strictly increase: $dossierGaps", dossierGaps.zipWithNext().all { (a, b) -> a < b })
                    }
                    if (layout == StoryHeaderLayout.CARD || (layout == StoryHeaderLayout.TERMINAL && variant == "boxed")) {
                        val framePad = steps.map { it.frameTopPadDp + it.frameBottomPadDp }
                        assertTrue("$label frame padding must strictly increase: $framePad", framePad.zipWithNext().all { (a, b) -> a < b })
                    }

                    // Hero / photo height strictly increases across all 5 density steps for every photo layout.
                    val heroScales = steps.map { it.heroScale }
                    assertTrue("$label heroScale must strictly increase: $heroScales", heroScales.zipWithNext().all { (a, b) -> a < b })
                    when {
                        layout == StoryHeaderLayout.COVER -> {
                            val heights = steps.map { it.coverMinHeightDp }
                            assertTrue("$label Cover minHeight must strictly increase: $heights", heights.zipWithNext().all { (a, b) -> a < b })
                            // Fallback without lead image also keeps strictly monotonic header top+bottom.
                            val noLeadOuter =
                                densities.map { spacing ->
                                    val m = ReadingStoryHeader.densityMetrics(layout, variant, spacing, isWide = isWide, hasLead = false)
                                    m.topDp + m.bottomDp
                                }
                            assertTrue("$label Cover without lead must strictly increase: $noLeadOuter", noLeadOuter.zipWithNext().all { (a, b) -> a < b })
                        }
                        layout == StoryHeaderLayout.CARD -> {
                            val widths = steps.map { it.cardThumbWidthDp }
                            val heights = steps.map { it.cardThumbHeightDp }
                            assertTrue("$label Card thumb width must strictly increase: $widths", widths.zipWithNext().all { (a, b) -> a < b })
                            assertTrue("$label Card thumb height must strictly increase: $heights", heights.zipWithNext().all { (a, b) -> a < b })
                        }
                        layout == StoryHeaderLayout.SPLITHERO && isWide -> {
                            val heights = steps.map { it.splitHeroWideHeightDp }
                            assertTrue("$label SplitHero wide height must strictly increase: $heights", heights.zipWithNext().all { (a, b) -> a < b })
                        }
                        hasLead -> {
                            val renderedHeights = steps.map { 400f / it.leadAspectRatio }
                            assertTrue("$label lead image height must strictly increase: $renderedHeights", renderedHeights.zipWithNext().all { (a, b) -> a < b })
                        }
                    }
                }
            }
        }
    }

    @Test
    fun test_feed_list_folder_icons_render_on_every_layout_and_fall_back_only_when_off() {
        for (layout in FeedListLayout.entries) {
            val whenOn = FeedListLayoutStyle.folderIconPresentation(layout, showFolderIcon = true)
            assertEquals("$layout must show real folder icon when fl_foldericons is on", FeedListLayoutStyle.FolderIconMode.REAL_ICON, whenOn.mode)
            assertEquals("$layout folder name sits beside visible folder icon", 0f, whenOn.nameStartDp, 0f)
            if (layout == FeedListLayout.LEDGER) {
                assertEquals("Ledger folder icon clears leading count column", 54f, whenOn.iconStartDp, 0f)
                assertEquals(8f, whenOn.iconEndDp, 0f)
            } else {
                assertEquals(12f, whenOn.iconStartDp, 0f)
                assertEquals(12f, whenOn.iconEndDp, 0f)
            }

            val whenOff = FeedListLayoutStyle.folderIconPresentation(layout, showFolderIcon = false)
            if (layout == FeedListLayout.TERMINAL) {
                assertEquals(FeedListLayoutStyle.FolderIconMode.DISCLOSURE, whenOff.mode)
                assertEquals(0f, whenOff.nameStartDp, 0f)
            } else {
                assertEquals(FeedListLayoutStyle.FolderIconMode.HIDDEN, whenOff.mode)
                val expectedNameStart = if (layout == FeedListLayout.LEDGER) 54f else 14f
                assertEquals("$layout off nameStartDp", expectedNameStart, whenOff.nameStartDp, 0f)
            }
        }
    }

    @Test
    fun test_list_row_site_presentation_covers_all_four_states_across_river_and_single_feed() {
        // Wire default (icon-only): inline favicon shown, site name hidden.
        val wireIconOnly =
            StoryRowStyle.resolveSitePresentation(
                layout = StoryRowLayout.WIRE,
                variant = "default",
                stSiteIcon = true,
                stSiteName = false,
                singleFeed = false,
                siteTitle = "TechCrunch",
            )
        assertTrue(wireIconOnly.showBylineIcon)
        assertFalse(wireIconOnly.showSiteName)
        assertFalse(wireIconOnly.showSiteInByline)
        assertFalse(wireIconOnly.showEmblem)

        // Block default (emblem) vs slim-stripe (inline favicon) across all 4 states.
        val blockIconOnly =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.BLOCK, "default", true, false, false, "The Verge")
        assertTrue(blockIconOnly.showEmblem)
        assertFalse(blockIconOnly.showBylineIcon)
        assertFalse(blockIconOnly.showSiteInByline)

        val blockNameOnly =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.BLOCK, "default", false, true, false, "The Verge")
        assertFalse(blockNameOnly.showEmblem)
        assertFalse(blockNameOnly.showBylineIcon)
        assertTrue(blockNameOnly.showSiteInByline)

        val blockBothOff =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.BLOCK, "default", false, false, false, "The Verge")
        assertFalse(blockBothOff.showEmblem)
        assertFalse(blockBothOff.showBylineIcon)
        assertFalse(blockBothOff.showSiteInByline)

        val slimIconOnly =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.BLOCK, "slim-stripe", true, false, false, "The Verge")
        assertFalse(slimIconOnly.showEmblem)
        assertTrue(slimIconOnly.showBylineIcon)
        assertFalse(slimIconOnly.showSiteInByline)

        // Timeline emblem follows st_siteicon independently of st_site in both river and single-feed.
        val timelineBoth =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.TIMELINE, "default", true, true, false, "Ars")
        assertTrue(timelineBoth.showEmblem)
        assertTrue(timelineBoth.showSiteInByline)
        assertFalse(timelineBoth.showBylineIcon)

        val timelineNameOnly =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.TIMELINE, "default", false, true, false, "Ars")
        assertFalse(timelineNameOnly.showEmblem)
        assertTrue(timelineNameOnly.showSiteInByline)

        val timelineSingleOn =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.TIMELINE, "default", true, true, true, "Ars")
        assertTrue(timelineSingleOn.showEmblem)
        assertFalse(timelineSingleOn.showSiteName)
        assertFalse(timelineSingleOn.showSiteInByline)

        val timelineSingleOff =
            StoryRowStyle.resolveSitePresentation(StoryRowLayout.TIMELINE, "default", false, true, true, "Ars")
        assertFalse(timelineSingleOff.showEmblem)
        assertFalse(timelineSingleOff.showSiteName)

        // Chip enters snug icon-only chip mode ONLY when site icon is on and site name is hidden.
        val chipBoth = StoryRowStyle.resolveSitePresentation(StoryRowLayout.CHIP, "default", true, true, false, "Wired")
        assertTrue(chipBoth.showLabel)
        assertTrue(chipBoth.showBylineIcon)
        assertFalse(chipBoth.isChipIconOnly)

        val chipIconOnly = StoryRowStyle.resolveSitePresentation(StoryRowLayout.CHIP, "default", true, false, false, "Wired")
        assertFalse(chipIconOnly.showLabel)
        assertTrue(chipIconOnly.showBylineIcon)
        assertTrue(chipIconOnly.isChipIconOnly)

        val chipSingleIconOnly = StoryRowStyle.resolveSitePresentation(StoryRowLayout.CHIP, "default", true, true, true, "Wired")
        assertFalse(chipSingleIconOnly.showLabel)
        assertTrue(chipSingleIconOnly.showBylineIcon)
        assertTrue(chipSingleIconOnly.isChipIconOnly)

        val chipNameOnly = StoryRowStyle.resolveSitePresentation(StoryRowLayout.CHIP, "default", false, true, false, "Wired")
        assertTrue(chipNameOnly.showLabel)
        assertFalse(chipNameOnly.showBylineIcon)
        assertFalse(chipNameOnly.isChipIconOnly)

        val chipNeither = StoryRowStyle.resolveSitePresentation(StoryRowLayout.CHIP, "default", false, false, false, "Wired")
        assertFalse(chipNeither.showLabel)
        assertFalse(chipNeither.showBylineIcon)
        assertFalse(chipNeither.isChipIconOnly)

        // Terminal hides domain label when st_site is off while keeping favicon when st_siteicon is on.
        val terminalIconOnly = StoryRowStyle.resolveSitePresentation(StoryRowLayout.TERMINAL, "default", true, false, false, "HN")
        assertFalse(terminalIconOnly.showLabel)
        assertTrue(terminalIconOnly.showBylineIcon)

        val terminalNameOnly = StoryRowStyle.resolveSitePresentation(StoryRowLayout.TERMINAL, "default", false, true, false, "HN")
        assertTrue(terminalNameOnly.showLabel)
        assertFalse(terminalNameOnly.showBylineIcon)

        // Gazette Front Page and tagless Section move icon to byline when site kicker is hidden, and drop icon on name-only.
        for ((layout, variant) in listOf(StoryRowLayout.GAZETTE to "front-page", StoryRowLayout.SECTION to "default")) {
            val both = StoryRowStyle.resolveSitePresentation(layout, variant, true, true, false, "NYT", tags = null)
            assertTrue("$layout both iconOnKicker", both.iconOnKicker)
            assertFalse("$layout both showBylineIcon", both.showBylineIcon)

            val iconOnly = StoryRowStyle.resolveSitePresentation(layout, variant, true, false, false, "NYT", tags = null)
            assertFalse("$layout iconOnly showKickerSite", iconOnly.showKickerSite)
            assertFalse("$layout iconOnly iconOnKicker", iconOnly.iconOnKicker)
            assertTrue("$layout iconOnly showBylineIcon", iconOnly.showBylineIcon)

            val nameOnly = StoryRowStyle.resolveSitePresentation(layout, variant, false, true, false, "NYT", tags = null)
            assertTrue("$layout nameOnly showKickerSite", nameOnly.showKickerSite)
            assertFalse("$layout nameOnly iconOnKicker", nameOnly.iconOnKicker)
            assertFalse("$layout nameOnly showBylineIcon", nameOnly.showBylineIcon)

            val neither = StoryRowStyle.resolveSitePresentation(layout, variant, false, false, false, "NYT", tags = null)
            assertFalse("$layout neither showKickerSite", neither.showKickerSite)
            assertFalse("$layout neither iconOnKicker", neither.iconOnKicker)
            assertFalse("$layout neither showBylineIcon", neither.showBylineIcon)
        }

        // Single-feed Standard respects st_siteicon on/off while never showing site name.
        val singleStdOn = StoryRowStyle.resolveSitePresentation(StoryRowLayout.STANDARD, "default", true, true, true, "Blog")
        assertTrue(singleStdOn.showBylineIcon)
        assertFalse(singleStdOn.showSiteName)
        assertFalse(singleStdOn.showSiteInByline)

        val singleStdOff = StoryRowStyle.resolveSitePresentation(StoryRowLayout.STANDARD, "default", false, true, true, "Blog")
        assertFalse(singleStdOff.showBylineIcon)
        assertFalse(singleStdOff.showSiteName)
    }

    @Test
    fun test_story_indicators_use_standard_newsblur_drawables_and_tint_only_neutral_dark_surfaces() {
        // Card and list indicators map intelligence scores to NewsBlur's standard vector drawables.
        assertEquals(R.drawable.ic_indicator_focus, StoryCardChrome.indicatorDrawableRes(1))
        assertEquals(R.drawable.ic_indicator_focus, StoryCardChrome.indicatorDrawableRes(3))
        assertEquals(R.drawable.ic_indicator_unread, StoryCardChrome.indicatorDrawableRes(0))
        assertEquals(R.drawable.ic_indicator_hidden, StoryCardChrome.indicatorDrawableRes(-1))
        assertEquals(R.drawable.ic_indicator_hidden, StoryCardChrome.indicatorDrawableRes(-4))

        // Only neutral unread rings receive a surface tint on dark/colored cards; focus and hidden stay authentic.
        val darkTint = StoryCardChrome.surfaceNeutralUnreadTint(Color.WHITE)
        assertEquals(StoryCardChrome.DARK_SURFACE_UNREAD_TINT, darkTint)
        assertEquals(darkTint, StoryCardChrome.indicatorTint(0, darkTint))
        assertNull(StoryCardChrome.indicatorTint(0, null))
        assertNull(StoryCardChrome.indicatorTint(1, darkTint))
        assertNull(StoryCardChrome.indicatorTint(-1, darkTint))
        val darkInk = 0xEB18181A.toInt()
        assertEquals(darkInk, StoryCardChrome.surfaceNeutralUnreadTint(darkInk))
    }
}
