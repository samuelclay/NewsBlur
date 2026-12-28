package com.newsblur.database

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.view.View
import android.widget.TextView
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
import com.newsblur.view.StoryBylineView
import com.newsblur.view.StoryCardImageView
import com.newsblur.view.StoryRowCanvas
import com.newsblur.widget.WidgetStoryRow
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import io.mockk.verify
import io.mockk.verifyOrder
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
    fun test_whole_story_read_alpha_fades_tinted_and_all_surfaces_toward_theme_background_without_charcoal() =
        withAndroidColors { context ->
            val site = 0xFF1E5AA8.toInt()
            val tones = listOf("black", "dark", "gray", "light", "lighter")
            val choices = listOf("weight", "soft", "fade", "dim", "ghost")
            val expectedAlphas = listOf(0.88f, 0.68f, 0.48f, 0.30f, 0.12f)

            fun rgbDistance(a: Int, b: Int): Int =
                abs(Color.red(a) - Color.red(b)) + abs(Color.green(a) - Color.green(b)) + abs(Color.blue(a) - Color.blue(b))

            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
                val rowPalette = StoryRowLayoutPalette.colors(context, theme)
                val cardPalette = StoryCardPalette.colors(theme)
                val tintedPaper = ColorUtils.compositeColors(rowPalette.wash(site, StoryRowLayoutPalette.TINT_UNREAD), rowPalette.paper)

                // Unread tones keep strong readability (>= 4.5) and strict tone order across all 4 themes.
                val unreadContrasts = tones.map { ColorUtils.calculateContrast(rowPalette.textOnTint(site, it), tintedPaper) }
                assertTrue("$theme unread $unreadContrasts", unreadContrasts.all { it >= 4.5 })
                assertTrue("$theme unread $unreadContrasts", unreadContrasts.zipWithNext().all { (a, b) -> a > b })

                val cardUnreadContrasts = tones.map { ColorUtils.calculateContrast(cardPalette.ink.tone(it), cardPalette.surface) }
                assertTrue("$theme card unread $cardUnreadContrasts", cardUnreadContrasts.all { it >= 4.5 })
                assertTrue("$theme card unread $cardUnreadContrasts", cardUnreadContrasts.zipWithNext().all { (a, b) -> a > b })

                // Compositing any finished card/row surface (Split Glass, Cover, Poster, Block, Tinted) at the unified
                // 5-step read alpha moves monotonically toward the theme canvas/paper — never darkening Light/Sepia toward #101012.
                val surfaces =
                    listOf(
                        "glass" to ColorUtils.compositeColors(cardPalette.glassBg, cardPalette.glassGradient(site, site, hasImage = false).first()) to cardPalette.gridCanvas,
                        "cover" to cardPalette.coverGradient(site).first() to cardPalette.gridCanvas,
                        "poster" to cardPalette.posterGradient(site, site).first() to cardPalette.gridCanvas,
                        "block" to site to rowPalette.paper,
                        "block_tile" to StoryRowLayoutPalette.BLOCK_TILE to rowPalette.paper,
                        "tinted" to tintedPaper to rowPalette.paper,
                    )
                for ((entry, background) in surfaces) {
                    val (label, surfaceColor) = entry
                    val unreadDist = rgbDistance(surfaceColor, background)
                    if (unreadDist < 20) continue
                    val distances =
                        expectedAlphas.map { alpha ->
                            val composited = ColorUtils.compositeColors(ReaderTextStyle.fade(surfaceColor, alpha), background)
                            rgbDistance(composited, background)
                        }
                    assertTrue("$theme/$label Full must fade below unread: $distances vs $unreadDist", distances.first() < unreadDist)
                    assertTrue("$theme/$label must move strictly toward theme background: $distances", distances.zipWithNext().all { (a, b) -> a > b })
                    assertTrue("$theme/$label Ghost must closely approach theme background: ${distances.last()} vs $unreadDist", distances.last() < unreadDist * 0.20)
                }

                // On Light & Sepia, Split Glass / Poster / Cover read fade must brighten toward paper, never drop luminance like a #101012 charcoal overlay.
                if (theme == ThemeValue.LIGHT || theme == ThemeValue.SEPIA) {
                    val darkPhotoSurface = cardPalette.coverGradient(site).first()
                    val lumSteps =
                        listOf(1.0f).plus(choices.map { ReaderTextStyle.readOpacity(it, isRead = true) }).map { alpha ->
                            ColorUtils.calculateLuminance(ColorUtils.compositeColors(ReaderTextStyle.fade(darkPhotoSurface, alpha), cardPalette.gridCanvas))
                        }
                    assertTrue("$theme Cover/Glass read fade must lighten toward theme background, not darken to charcoal: $lumSteps", lumSteps.zipWithNext().all { (a, b) -> a < b })
                }
            }

            // StoryCardPalette must not expose any charcoal photoReadTint / coverReadTint overlay methods.
            val paletteMethods = StoryCardPalette.Colors::class.java.declaredMethods.map { it.name }.toSet()
            assertFalse("photoReadTint must be removed", "photoReadTint" in paletteMethods)
            assertFalse("coverReadTint must be removed", "coverReadTint" in paletteMethods)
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
    fun test_read_scale_uses_exact_five_step_linear_alpha_across_list_grid_and_magazine() {
        val choices = listOf("weight", "soft", "fade", "dim", "ghost")
        val expected = listOf(0.88f, 0.68f, 0.48f, 0.30f, 0.12f)
        val expectedBytes = listOf(224, 173, 122, 77, 31)

        // Single source of truth in ReaderTextStyle.kt: 1.0f unread, 0.88 / 0.68 / 0.48 / 0.30 / 0.12 read, Dim (0.30f) default.
        assertEquals(1.0f, ReaderTextStyle.readOpacity("dim", isRead = false), 0.0001f)
        assertEquals(1.0f, ReaderTextStyle.readOpacity("ghost", isRead = false), 0.0001f)
        assertEquals(expected, choices.map { ReaderTextStyle.readOpacity(it) })
        assertEquals(0.30f, ReaderTextStyle.readOpacity(null), 0.0001f)
        assertEquals(0.30f, ReaderTextStyle.readOpacity("unknown"), 0.0001f)

        // List / Split (StoryRowStyle + StoryRowCanvas)
        val appearance = inMemoryAppearance()
        val rowStyle = StoryRowStyle(mockk(), appearance, mockk())
        val rowAlphas =
            choices.map { choice ->
                appearance.set("st_read", choice)
                assertEquals(1.0f, rowStyle.readOpacity(isRead = false), 0.0001f)
                rowStyle.readOpacity(isRead = true)
            }
        assertEquals(expected, rowAlphas)
        assertEquals(255, StoryRowCanvas.readLayerAlpha(1.0f))
        assertEquals(expectedBytes, rowAlphas.map { StoryRowCanvas.readLayerAlpha(it) })

        // Grid, Magazine, and shared Card Chrome all match the exact same 5-step scale with zero per-layout divergence.
        for (choice in choices) {
            assertEquals(1.0f, StoryCardChrome.readCardAlpha(choice, isRead = false), 0.0001f)
            assertEquals(1.0f, StoryGridCardBinder.readCardAlpha(choice, isRead = false), 0.0001f)
            assertEquals(1.0f, StoryMagazineCardBinder.readCardAlpha(choice, isRead = false), 0.0001f)
        }
        assertEquals(expected, choices.map { StoryCardChrome.readCardAlpha(it, isRead = true) })
        assertEquals(expected, choices.map { StoryGridCardBinder.readCardAlpha(it, isRead = true) })
        assertEquals(expected, choices.map { StoryMagazineCardBinder.readCardAlpha(it, isRead = true) })
        assertEquals(0.30f, StoryGridCardBinder.readCardAlpha("unknown", isRead = true), 0.0001f)
        assertEquals(0.30f, StoryMagazineCardBinder.readCardAlpha("unknown", isRead = true), 0.0001f)

        // Elevated card shadows scale smoothly down to near-zero on Ghost so Light/Sepia Ghost cards cast no heavy halo.
        val baseElevation = 10f
        assertEquals(baseElevation, StoryCardChrome.elevationForReadAlpha(baseElevation, 1.0f), 0.0001f)
        val elevations = expected.map { StoryCardChrome.elevationForReadAlpha(baseElevation, it) }
        assertTrue("Elevations must strictly decrease with read alpha: $elevations", elevations.zipWithNext().all { (a, b) -> a > b })
        assertTrue("Ghost elevation must be negligible (< 5% of base): ${elevations.last()}", elevations.last() < baseElevation * 0.05f)
        assertEquals(0f, StoryCardChrome.elevationForReadAlpha(0f, 0.30f), 0.0001f)
    }

    @Test
    fun test_inner_row_ink_and_card_image_tones_stay_unread_so_read_stories_never_double_dim() =
        withAndroidColors { context ->
            val appearance = inMemoryAppearance()
            val layouts =
                mockk<StoryRowLayoutStyle> {
                    every { colors(any()) } answers { StoryRowLayoutPalette.colors(context, firstArg()) }
                }
            val rowStyle = StoryRowStyle(context, appearance, layouts)
            val choices = listOf("weight", "soft", "fade", "dim", "ghost")
            val site = 0xFF2B6CB0.toInt()

            // Changing st_read never alters inner row text colors — only the single outer StoryRowCanvas.readAlpha dims them.
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
                val baseTitle = rowStyle.textColor("st_color", theme)
                val baseMeta = rowStyle.textColor("st_mcolor", theme)
                val basePreview = rowStyle.textColor("st_pcolor", theme)
                val baseTinted = rowStyle.textColor("st_color", theme, tint = site)
                val baseCover = rowStyle.textColor("st_color", theme, isCover = true)
                for (choice in choices) {
                    appearance.set("st_read", choice)
                    assertEquals("$theme/$choice title ink must not double-dim", baseTitle, rowStyle.textColor("st_color", theme))
                    assertEquals("$theme/$choice meta ink must not double-dim", baseMeta, rowStyle.textColor("st_mcolor", theme))
                    assertEquals("$theme/$choice preview ink must not double-dim", basePreview, rowStyle.textColor("st_pcolor", theme))
                    assertEquals("$theme/$choice tinted ink must not double-dim", baseTinted, rowStyle.textColor("st_color", theme, tint = site))
                    assertEquals("$theme/$choice cover ink must not double-dim", baseCover, rowStyle.textColor("st_color", theme, isCover = true))
                }
            }

            // StoryCardImageView has no Tone.READ or Tone.TERMINAL_READ filter that would double-dim read photos.
            assertEquals(listOf(StoryCardImageView.Tone.NORMAL, StoryCardImageView.Tone.TERMINAL), StoryCardImageView.Tone.entries)
        }

    @Test
    fun test_row_dividers_card_edge_rules_and_selection_ring_draw_outside_read_alpha_layer() {
        val canvas = mockk<Canvas>(relaxed = true)
        every { canvas.saveLayerAlpha(any(), any(), any(), any(), any()) } returns 42

        // Unread (1.0f): skips saveLayerAlpha completely, draws content and crisp overlay directly.
        val unreadEvents = mutableListOf<String>()
        StoryRowCanvas.drawWithReadLayer(
            canvas = canvas,
            width = 400,
            height = 120,
            readAlpha = 1.0f,
            drawContent = { faded -> unreadEvents += "content(faded=$faded)" },
            drawCrispBorders = { unreadEvents += "borders" },
            drawCrispOverlay = { unreadEvents += "overlay" },
        )
        verify(exactly = 0) { canvas.saveLayerAlpha(any(), any(), any(), any(), any()) }
        assertEquals(listOf("content(faded=false)", "overlay"), unreadEvents)

        // Read (Dim 0.30f -> 77): opens ONE saveLayerAlpha, draws row content inside, restores, then draws crisp dividers & selection ring.
        val readEvents = mutableListOf<String>()
        val readCanvas = mockk<Canvas>(relaxed = true)
        every { readCanvas.saveLayerAlpha(0f, 0f, 400f, 120f, 77) } answers {
            readEvents += "saveLayerAlpha(77)"
            99
        }
        every { readCanvas.restoreToCount(99) } answers {
            readEvents += "restoreToCount(99)"
        }
        StoryRowCanvas.drawWithReadLayer(
            canvas = readCanvas,
            width = 400,
            height = 120,
            readAlpha = ReaderTextStyle.readOpacity("dim", isRead = true),
            drawContent = { faded -> readEvents += "content(faded=$faded)" },
            drawCrispBorders = { readEvents += "borders" },
            drawCrispOverlay = { readEvents += "overlay" },
        )
        assertEquals(
            listOf("saveLayerAlpha(77)", "content(faded=true)", "restoreToCount(99)", "borders", "overlay"),
            readEvents,
        )
        verifyOrder {
            readCanvas.saveLayerAlpha(0f, 0f, 400f, 120f, 77)
            readCanvas.restoreToCount(99)
        }

        // Card overlay draws Folio/editorial edge hairlines and outer selection ring at full paint color without touching card alpha.
        val overlayCanvas = mockk<Canvas>(relaxed = true)
        val overlayPaint = mockk<Paint>(relaxed = true)
        val overlayRect = mockk<RectF>(relaxed = true)
        StoryCardChrome.drawCardOverlay(
            canvas = overlayCanvas,
            width = 300,
            height = 200,
            edgeRightColor = 0xFFC6C3B7.toInt(),
            edgeBottomColor = 0xFFDEDCD4.toInt(),
            edgeStrokePx = 2,
            selectionColor = 0xFF3B6FB8.toInt(),
            selectionStrokeWidth = 4f,
            selectionCornerRadius = 12f,
            paint = overlayPaint,
            rect = overlayRect,
        )
        verifyOrder {
            overlayPaint.color = 0xFFC6C3B7.toInt()
            overlayCanvas.drawRect(298f, 0f, 300f, 200f, overlayPaint)
            overlayPaint.color = 0xFFDEDCD4.toInt()
            overlayCanvas.drawRect(0f, 198f, 300f, 200f, overlayPaint)
            overlayPaint.style = Paint.Style.STROKE
            overlayPaint.strokeWidth = 4f
            overlayPaint.color = 0xFF3B6FB8.toInt()
            overlayCanvas.drawRoundRect(overlayRect, 10f, 10f, overlayPaint)
        }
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

    @Test
    fun test_feed_bar_spec_keeps_wcag_contrast_across_all_four_themes_and_intensities() =
        withAndroidColors { context ->
            val brightYellow = 0xFFFFEE55.toInt()
            val deepNavy = 0xFF1A2B55.toInt()
            assertEquals(0xFF111111.toInt(), StoryHeaderPalette.legibleBarInk(brightYellow, prefersBlack = true))
            assertEquals(0xFFFFFFFF.toInt(), StoryHeaderPalette.legibleBarInk(deepNavy, prefersBlack = false))

            val sites = listOf(brightYellow, deepNavy, 0xFF3958A8.toInt(), 0xFF2D7A4F.toInt(), 0xFFFFFFFF.toInt(), 0xFF111111.toInt())
            for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
                val palette = StoryHeaderPalette.colors(context, theme)
                for (intensity in listOf("soft", "medium", "rich", "dark")) {
                    for (site in sites) {
                        val spec =
                            palette.feedBarSpec(
                                layout = StoryHeaderLayout.STANDARD,
                                variant = "default",
                                colorIntensity = intensity,
                                barSize = "regular",
                                site = site,
                                fade = null,
                                border = null,
                                prefersBlackRichText = site == brightYellow || site == 0xFFFFFFFF.toInt(),
                            )
                        val contrast = ColorUtils.calculateContrast(spec.siteInk, spec.backgroundColor)
                        assertTrue(
                            "Theme $theme intensity $intensity site ${Integer.toHexString(site)} contrast $contrast < 4.5",
                            contrast >= 4.5,
                        )
                    }
                }
            }

            // Standard Classic gradient produces a vertical fade -> site gradient with shadow; Flat band stays flat.
            val lightPalette = StoryHeaderPalette.colors(context, ThemeValue.LIGHT)
            val classic =
                lightPalette.feedBarSpec(
                    layout = StoryHeaderLayout.STANDARD,
                    variant = "default",
                    colorIntensity = "rich",
                    barSize = "slim",
                    site = 0xFF3958A8.toInt(),
                    fade = 0xFF5776C6.toInt(),
                    border = 0xFF2A427E.toInt(),
                    prefersBlackRichText = false,
                )
            assertTrue(classic.isVerticalGradient)
            assertEquals(0xFF5776C6.toInt(), classic.gradientColors?.get(0))
            assertEquals(0xFF3958A8.toInt(), classic.gradientColors?.get(1))
            assertEquals(0xFF2A427E.toInt(), classic.textShadowColor)

            val flatBand =
                lightPalette.feedBarSpec(
                    layout = StoryHeaderLayout.BAND,
                    variant = "band",
                    colorIntensity = "rich",
                    barSize = "tall",
                    site = 0xFF3958A8.toInt(),
                    fade = 0xFF5776C6.toInt(),
                    border = 0xFF2A427E.toInt(),
                    prefersBlackRichText = false,
                )
            assertNull(flatBand.gradientColors)
            assertNull(flatBand.textShadowColor)
        }

    @Test
    fun test_split_byline_resolution_and_order_spec_across_river_single_feed_and_layouts() {
        // River views with visible site name split on every variable-place non-Wire layout (including LABEL styles and tagged Section).
        val splittable =
            listOf(
                Triple(StoryRowLayout.STANDARD, "default", null),
                Triple(StoryRowLayout.INBOX, "default", null),
                Triple(StoryRowLayout.TERMINAL, "default", null),
                Triple(StoryRowLayout.TINTED, "default", null),
                Triple(StoryRowLayout.CHIP, "default", null),
                Triple(StoryRowLayout.GAZETTE, "default", null),
                Triple(StoryRowLayout.INDEX, "default", null),
                Triple(StoryRowLayout.PULLQUOTE, "default", null),
                Triple(StoryRowLayout.CARD, "default", null),
                Triple(StoryRowLayout.SECTION, "default", arrayOf("Tech")),
            )
        for ((layout, variant, tags) in splittable) {
            val riverPres = StoryRowStyle.resolveSitePresentation(layout, variant, true, true, singleFeed = false, siteTitle = "Ars Technica", tags = tags)
            val split = StoryRowStyle.resolvePlace(layout, variant, "split", riverPres)
            assertEquals("$layout river split place", "split", split.place)
            assertTrue("$layout river must activate Split mode", split.isSplit)

            // Single-feed collapses Split to Below with no top site row.
            val singlePres = StoryRowStyle.resolveSitePresentation(layout, variant, true, true, singleFeed = true, siteTitle = "Ars Technica", tags = tags)
            val single = StoryRowStyle.resolvePlace(layout, variant, "split", singlePres)
            assertEquals("$layout single-feed collapses Split to below", "below", single.place)
            assertFalse("$layout single-feed must not activate Split mode", single.isSplit)

            // Site name off collapses Split to Below with no top site row.
            val noSitePres = StoryRowStyle.resolveSitePresentation(layout, variant, true, false, singleFeed = false, siteTitle = "Ars Technica", tags = tags)
            val noSite = StoryRowStyle.resolvePlace(layout, variant, "split", noSitePres)
            assertEquals("$layout st_site=off collapses Split to below", "below", noSite.place)
            assertFalse("$layout st_site=off must not activate Split mode", noSite.isSplit)
        }

        // Blank site title, Wire, and tagless Section (site already in kicker) never split and collapse to below.
        val blankSitePres = StoryRowStyle.resolveSitePresentation(StoryRowLayout.STANDARD, "default", true, true, false, "   ")
        assertEquals(StoryRowStyle.ResolvedPlace("below", false), StoryRowStyle.resolvePlace(StoryRowLayout.STANDARD, "default", "split", blankSitePres))

        val wirePres = StoryRowStyle.resolveSitePresentation(StoryRowLayout.WIRE, "default", true, true, false, "TechCrunch")
        assertEquals(StoryRowStyle.ResolvedPlace("below", false), StoryRowStyle.resolvePlace(StoryRowLayout.WIRE, "default", "split", wirePres))

        val taglessSectionPres = StoryRowStyle.resolveSitePresentation(StoryRowLayout.SECTION, "default", true, true, false, "NYT", tags = null)
        assertTrue(taglessSectionPres.showKickerSite)
        assertEquals(StoryRowStyle.ResolvedPlace("below", false), StoryRowStyle.resolvePlace(StoryRowLayout.SECTION, "default", "split", taglessSectionPres))

        // Fixed-place layouts keep their fixed placement even if st_place is "split".
        val fixedCases =
            listOf(
                Triple(StoryRowLayout.TIMELINE, "default", "above"),
                Triple(StoryRowLayout.DATELINE, "default", "below"),
                Triple(StoryRowLayout.BLOCK, "default", "below"),
                Triple(StoryRowLayout.COVER, "default", "between"),
                Triple(StoryRowLayout.DUPLEX, "default", "above"),
                Triple(StoryRowLayout.GAZETTE, "front-page", "below"),
                Triple(StoryRowLayout.CARD, "banner", "above"),
            )
        for ((layout, variant, expectedPlace) in fixedCases) {
            val pres = StoryRowStyle.resolveSitePresentation(layout, variant, true, true, false, "The Verge")
            assertEquals("$layout:$variant", StoryRowStyle.ResolvedPlace(expectedPlace, false), StoryRowStyle.resolvePlace(layout, variant, "split", pres))
        }

        // Author-date vs date-author formatting in normal, inline-label, and Split bottom rows.
        val stdAuthorDate = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "author-date", "Ars", "Jane", "2h", hasInlineLabel = false, showsInlineIcon = true)
        assertEquals("Ars  ·  Jane  ·  2h", stdAuthorDate.text)
        assertFalse(stdAuthorDate.dateBeforeAuthor)
        assertEquals(3, stdAuthorDate.siteEnd)
        assertEquals(12, stdAuthorDate.dateStart)
        assertEquals(3..7, stdAuthorDate.authorSeparator)

        val stdDateAuthor = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "date-author", "Ars", "Jane", "2h", hasInlineLabel = false, showsInlineIcon = true)
        assertEquals("Ars  ·  2h  ·  Jane", stdDateAuthor.text)
        assertTrue(stdDateAuthor.dateBeforeAuthor)
        assertEquals(3, stdDateAuthor.siteEnd)
        assertEquals(3, stdDateAuthor.dateStart)
        assertEquals(10..14, stdDateAuthor.authorSeparator)

        val terminalDateAuthor = StoryRowStyle.buildBylineSpec(StoryRowLayout.TERMINAL, "quiet", "date-author", null, "Jane", "09:14", hasInlineLabel = true, showsInlineIcon = false)
        assertEquals("   09:14   jane", terminalDateAuthor.text)
        assertTrue(terminalDateAuthor.dateBeforeAuthor)
        assertEquals(0, terminalDateAuthor.dateStart)
        assertEquals(8..10, terminalDateAuthor.authorSeparator)

        // Split bottom row has NO leading separator in either order, and hides cleanly when both Author and Date are absent.
        val splitAuthorDate = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "author-date", null, "Jane", "2h", hasInlineLabel = false, showsInlineIcon = false)
        assertEquals("Jane  ·  2h", splitAuthorDate.text)
        assertFalse(splitAuthorDate.dateBeforeAuthor)
        assertEquals(4, splitAuthorDate.dateStart)

        val splitDateAuthor = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "date-author", null, "Jane", "2h", hasInlineLabel = false, showsInlineIcon = false)
        assertEquals("2h  ·  Jane", splitDateAuthor.text)
        assertTrue(splitDateAuthor.dateBeforeAuthor)
        assertEquals(0, splitDateAuthor.dateStart)
        assertEquals(2..6, splitDateAuthor.authorSeparator)

        val splitTimeOnly = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "date-author", null, null, "2h", hasInlineLabel = false, showsInlineIcon = false)
        assertEquals("2h", splitTimeOnly.text)
        assertFalse(splitTimeOnly.dateBeforeAuthor)
        assertEquals(-1, splitTimeOnly.dateStart)

        val splitEmpty = StoryRowStyle.buildBylineSpec(StoryRowLayout.STANDARD, "site", "date-author", null, null, null, hasInlineLabel = false, showsInlineIcon = false)
        assertEquals("", splitEmpty.text)

        // st_meta == "time" in Split mode keeps time right-aligned when Author is present, and left-aligned inline when only Time is shown.
        val splitInboxBoth = StoryRowStyle.buildBylineSpec(StoryRowLayout.INBOX, "time", "date-author", null, "Jane", "2h", hasInlineLabel = false, showsInlineIcon = false)
        assertTrue(splitInboxBoth.timeOnRight)
        assertEquals("Jane", splitInboxBoth.text)
        assertFalse(splitInboxBoth.dateBeforeAuthor)

        val splitInboxTimeOnly = StoryRowStyle.buildBylineSpec(StoryRowLayout.INBOX, "time", "date-author", null, null, "2h", hasInlineLabel = false, showsInlineIcon = false)
        assertFalse(splitInboxTimeOnly.timeOnRight)
        assertEquals("2h", splitInboxTimeOnly.text)

        // Widget helper honors st_order cleanly.
        assertEquals(listOf("Jane", "2h"), WidgetStoryRow.orderedMetaParts("author-date", "Jane", "2h"))
        assertEquals(listOf("2h", "Jane"), WidgetStoryRow.orderedMetaParts("date-author", "Jane", "2h"))
        assertEquals(listOf("2h"), WidgetStoryRow.orderedMetaParts("date-author", null, "2h"))
        assertEquals(listOf("Jane"), WidgetStoryRow.orderedMetaParts("date-author", "Jane", null))
    }

    @Test
    fun test_date_before_author_byline_shortening_never_truncates_date_and_drops_dangling_separator() {
        val charWidth = 10f
        val measure: (CharSequence) -> Float = { it.length * charWidth }
        val truncate: (CharSequence, Float) -> CharSequence = { value, room ->
            val maxChars = (room / charWidth).toInt()
            when {
                value.length <= maxChars -> value
                maxChars <= 1 -> if (maxChars == 1) "…" else ""
                else -> value.subSequence(0, maxChars - 1).toString() + "…"
            }
        }
        val concat: (Array<CharSequence>) -> CharSequence = { parts -> parts.joinToString("") }

        fun shorten(
            prefix: String,
            rawDate: String,
            separator: String,
            author: String,
            hasSiteLabel: Boolean,
            space: Float,
        ): String =
            StoryBylineView
                .shortenDateBeforeAuthorText(
                    prefix = prefix,
                    rawDate = rawDate,
                    separator = separator,
                    author = author,
                    hasSiteLabel = hasSiteLabel,
                    space = space,
                    textSize = 12f,
                    gapWidth = charWidth,
                    measure = measure,
                    truncate = truncate,
                    concat = concat,
                ).toString()

        // Split / single-feed "2h ago  ·  Very Long Author Name": date stays intact while author ellipsizes at end.
        val splitShortened = shorten("", "2h ago", "  ·  ", "Alexandria Featherstonehaugh", hasSiteLabel = false, space = 220f)
        assertTrue("Date must never be truncated: $splitShortened", splitShortened.startsWith("2h ago"))
        assertTrue("Author must ellipsize cleanly at end: $splitShortened", splitShortened.endsWith("…"))

        // Too narrow for even 1 char of author: returns date alone with zero dangling separator or lone ellipsis.
        val dateOnly = shorten("", "2h ago", "  ·  ", "Alexandria", hasSiteLabel = false, space = 85f)
        assertEquals("2h ago", dateOnly)

        // Full river "Ars  ·  2h ago  ·  Very Long Author Name": short site and date stay intact, author truncates.
        val riverLongAuthor = shorten("Ars", "  ·  2h ago", "  ·  ", "Alexandria Featherstonehaugh", hasSiteLabel = false, space = 260f)
        assertTrue("Short site must stay intact: $riverLongAuthor", riverLongAuthor.startsWith("Ars"))
        assertTrue("Date must stay intact: $riverLongAuthor", "2h ago" in riverLongAuthor)
        assertTrue("Long author must ellipsize: $riverLongAuthor", riverLongAuthor.endsWith("…"))

        // Full river "Very Long Publication Name  ·  2h ago  ·  Jane": short author and date stay intact, site truncates.
        val riverLongSite = shorten("Very Long Publication Name", "  ·  2h ago", "  ·  ", "Jane", hasSiteLabel = false, space = 260f)
        assertTrue("Long site must ellipsize: $riverLongSite", riverLongSite.contains("…"))
        assertTrue("Date must stay intact: $riverLongSite", "2h ago" in riverLongSite)
        assertTrue("Short author must stay intact: $riverLongSite", riverLongSite.endsWith("Jane"))

        // Inline site label ("  ·  2h ago  ·  Long Author"): compacts leading dot and never leaves trailing dot when author drops.
        val inlineTight = shorten("", "  ·  2h ago", "  ·  ", "Alexandria", hasSiteLabel = true, space = 130f)
        assertTrue("Inline label must keep date intact: $inlineTight", "2h ago" in inlineTight)
        assertFalse("Must not end with dangling dot: $inlineTight", inlineTight.endsWith("·"))
        val inlineDateOnly = shorten("", "  ·  2h ago", "  ·  ", "Alexandria", hasSiteLabel = true, space = 85f)
        assertEquals("·2h ago", inlineDateOnly)
    }

    @Test
    fun test_split_top_site_label_colors_across_all_four_themes_and_layouts() =
        withAndroidColors { context ->
            val site = 0xFF1E5AA8.toInt()
            val titleColor = 0xFF111111.toInt()
            val bylineColor = 0xFF777777.toInt()
            val appearance = inMemoryAppearance()
            val resources =
                mockk<android.content.res.Resources>(relaxed = true).apply {
                    val config = mockk<android.content.res.Configuration>(relaxed = true)
                    val locales = mockk<android.os.LocaleList>(relaxed = true)
                    every { locales[0] } returns java.util.Locale.US
                    every { config.locales } returns locales
                    every { configuration } returns config
                    val metrics = android.util.DisplayMetrics().apply { density = 2f }
                    every { displayMetrics } returns metrics
                }
            every { context.resources } returns resources
            mockkStatic(android.text.format.DateFormat::class)
            try {
                every { android.text.format.DateFormat.is24HourFormat(context) } returns false
                val layouts = StoryRowLayoutStyle(context, appearance)

                for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
                    val palette = StoryRowLayoutPalette.colors(context, theme)
                    val expectedByLayout =
                        mapOf(
                            StoryRowLayout.STANDARD to bylineColor,
                            StoryRowLayout.GAZETTE to bylineColor,
                            StoryRowLayout.SECTION to bylineColor,
                            StoryRowLayout.INDEX to bylineColor,
                            StoryRowLayout.PULLQUOTE to bylineColor,
                            StoryRowLayout.CARD to bylineColor,
                            StoryRowLayout.INBOX to titleColor,
                            StoryRowLayout.TINTED to palette.textOnTint(site),
                            StoryRowLayout.TERMINAL to palette.siteInk(site),
                        )
                    for ((layout, expectedColor) in expectedByLayout) {
                        var appliedColor = Color.TRANSPARENT
                        val label =
                            mockk<TextView>(relaxed = true).apply {
                                every { visibility } returns View.VISIBLE
                                every { setTextColor(any<Int>()) } answers { appliedColor = firstArg() }
                            }
                        val canvas = mockk<StoryRowCanvas>(relaxed = true)
                        val views =
                            mockk<StoryRowViews>(relaxed = true).apply {
                                every { this@apply.layout } returns layout
                                every { siteColor } returns site
                                every { this@apply.label } returns label
                                every { this@apply.canvas } returns canvas
                                every { isChipIconOnly } returns false
                                every { kicker } returns null
                                every { clockLead } returns null
                                every { clockRest } returns null
                                every { emblem } returns null
                                every { blockGround } returns null
                            }
                        layouts.applyReadState(views, theme, isRead = false, titleColor = titleColor, bylineColor = bylineColor, siteTypeface = null)
                        assertEquals("$theme/$layout top site label color", expectedColor, appliedColor)
                    }
                }
            } finally {
                unmockkStatic(android.text.format.DateFormat::class)
            }
        }
}
