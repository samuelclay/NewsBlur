package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import androidx.core.graphics.ColorUtils
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.domain.Classifier
import com.newsblur.util.PrefConstants.ThemeValue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class Test_TrainingHeadline {
    @Test
    fun test_all_three_scores_stay_distinct_and_readable_on_each_theme_and_photo_headers() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val classifier =
            Classifier().apply {
                title["rain"] = Classifier.LIKE
                title["wind"] = Classifier.DISLIKE
                title["fog"] = Classifier.SUPER_DISLIKE
            }
        val headline = UIUtils.fromHtml("rain, wind and fog")
        for (theme in ThemeValue.entries.filterNot { it == ThemeValue.AUTO }) {
            val palette = StoryHeaderPalette.colors(context, theme)
            val cover = palette.textGround(StoryHeaderLayout.COVER, StoryHeaderPalette.SITE_FALLBACK)
            for (ground in setOf(palette.panel, palette.paper, cover)) {
                val result = UIUtils.colourTitleFromClassifier(headline, classifier, ground)
                val inks = result.getSpans(0, result.length, ForegroundColorSpan::class.java).map { it.foregroundColor }
                assertEquals(theme.name, 3, inks.distinct().size)
                assertTrue(theme.name, inks.all { ColorUtils.calculateContrast(it, ground) >= 4.5 })
            }
        }
    }

    @Test
    fun test_repeated_matches_use_decoded_words_and_keep_the_original_emphasis() {
        val title = UIUtils.fromHtml("<b>R&amp;D</b> and R&amp;D")
        val classifier =
            Classifier().apply {
                this.title["R&D"] = Classifier.LIKE
                this.title["amp"] = Classifier.DISLIKE
            }

        val result = UIUtils.colourTitleFromClassifier(title, classifier, Color.WHITE)

        assertEquals("R&D and R&D", result.toString())
        val bold = result.getSpans(0, result.length, StyleSpan::class.java).single()
        assertEquals(Typeface.BOLD, bold.style)
        assertEquals(0 to 3, result.getSpanStart(bold) to result.getSpanEnd(bold))
        val matches = result.getSpans(0, result.length, ForegroundColorSpan::class.java)
        assertEquals(listOf(0 to 3, 8 to 11), matches.map { result.getSpanStart(it) to result.getSpanEnd(it) }.sortedBy { it.first })
    }

    @Test
    fun test_overlapping_matches_color_only_visible_words_on_a_dark_header() {
        val title = UIUtils.fromHtml("<span>Fall color</span> forecast")
        val classifier =
            Classifier().apply {
                this.title["Fall color"] = Classifier.LIKE
                this.title["color"] = Classifier.SUPER_DISLIKE
                this.title["span"] = Classifier.DISLIKE
            }
        val ground = Color.rgb(96, 96, 96)

        val result = UIUtils.colourTitleFromClassifier(title, classifier, ground)

        assertEquals("Fall color forecast", result.toString())
        val matches = result.getSpans(0, result.length, ForegroundColorSpan::class.java)
        assertEquals(listOf(0 to 10, 5 to 10), matches.map { result.getSpanStart(it) to result.getSpanEnd(it) }.sortedBy { it.first })
        assertTrue(matches.all { ColorUtils.calculateContrast(it.foregroundColor, ground) >= 4.5 })
    }
}
