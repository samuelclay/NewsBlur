package com.newsblur.organize

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_OrganizeSegmented.kt: how OrganizeControls.kt's segmentWidths() shares a segmented switch's width, so a long
// label such as the dead sites' "Unsubscribe", or a long translation, isn't cut off on a tablet sidebar.
class Test_OrganizeSegmented {
    private fun widths(
        shares: List<Float>,
        available: Int,
    ): List<Float> = shares.map { it * available / shares.sum() }

    // Rule: when the labels can't share the width equally but fit side by side, every label gets at least its
    // one-line width. Breaks if the switch goes back to equal weights, which cut "Unsubscribe" to "Unsubscri…".
    @Test
    fun test_every_label_fits_on_one_line_when_they_fit_side_by_side() {
        val natural = listOf(60, 60, 130)
        val shares = widths(segmentWidths(natural, natural, 270), 270)
        natural.zip(shares).forEach { (needed, given) -> assertTrue("$needed > $given", given >= needed) }
    }

    // Rule: with too little room for every label on one line, each still gets its longest word, so a label wraps
    // between words and never breaks inside one ("Unsubscri / be"). Breaks if the spare room is shared by label
    // length without first reserving each longest word.
    @Test
    fun test_labels_wrap_only_between_words_when_they_do_not_fit_on_one_line() {
        val natural = listOf(140, 60, 150)
        val longestWord = listOf(80, 60, 70)
        val shares = widths(segmentWidths(natural, longestWord, 260), 260)
        longestWord.zip(shares).forEach { (needed, given) -> assertTrue("$needed > $given", given >= needed - 0.01f) }
    }

    // Rule: short labels that all fit in an equal share keep equal segments, as the web's segmented controls do.
    // Breaks if widths always follow label length.
    @Test
    fun test_short_labels_share_the_width_equally() {
        assertEquals(listOf(1f, 1f, 1f), segmentWidths(listOf(50, 70, 40), listOf(50, 70, 40), 300))
    }
}
