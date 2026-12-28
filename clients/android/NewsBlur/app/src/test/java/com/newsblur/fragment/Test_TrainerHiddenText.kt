package com.newsblur.fragment

import com.newsblur.fragment.TrainerHiddenText.Preview
import com.newsblur.web.decodeWebviewSelection
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TrainerHiddenText.kt: the trainer's Hide Text preview (TrainerHiddenText.kt) finds the
// passages the server removes, following the cases in apps/analyzer/test_hidden_text.py. A pattern
// matches within one paragraph or run between <br>s, across inline tags and entities, ignoring case
// and spacing, and a * between words takes the least text that lets the rest match.
class Test_TrainerHiddenText {
    private val wordpressFooter =
        "<p>The post <a href=\"https://example.com/a\">A Very Long Title</a> appeared first on " +
            "<a href=\"https://example.com\">Example Site</a>.</p>"

    private fun passages(
        html: String,
        pattern: String,
        isRegex: Boolean = false,
    ): List<String> {
        // These cases test matching, not the time budget, so a slow CI runner mustn't turn them into
        // TimedOut; test_runaway_regex_gives_up_instead_of_hanging_the_trainer gives its own short budget.
        val preview = TrainerHiddenText.preview(pattern, isRegex, TrainerHiddenText.lines(html), budgetMillis = 10_000)
        return (preview as Preview.Matches).passages
    }

    @Test
    fun test_selected_title_with_quotes_previews_the_original_footer() {
        val selection = decodeWebviewSelection(""""This article, \"News\", first appeared on Example"""")
        val html = "<p>This article, &quot;<a href='/story'>News</a>&quot;, first appeared on Example</p>"
        assertEquals(listOf("This article, \"News\", first appeared on Example"), passages(html, selection))
    }

    @Test
    fun test_wildcard_footer_spanning_links_is_one_passage() {
        assertEquals(
            listOf("The post A Very Long Title appeared first on Example Site."),
            passages("<p>Story body.</p>$wordpressFooter", "The post * appeared first on *"),
        )
    }

    @Test
    fun test_prefix_matches_without_the_rest_of_its_paragraph() {
        assertEquals(
            listOf("A lil somethin somethin:"),
            passages("<p>A lil somethin somethin: The real excerpt.</p>", "A lil somethin somethin:"),
        )
    }

    @Test
    fun test_trailing_wildcard_stops_at_the_end_of_its_paragraph() {
        assertEquals(
            listOf("Sponsored by Acme."),
            passages("<div>Sponsored by Acme.<p>Keep this paragraph.</p></div>", "Sponsored by *"),
        )
    }

    @Test
    fun test_wildcard_does_not_join_text_across_a_line_break() {
        assertEquals(
            emptyList<String>(),
            passages("<p>The post<br>Keep this line appeared first on here</p>", "The post * appeared"),
        )
    }

    @Test
    fun test_matching_ignores_case_spacing_and_entities() {
        assertEquals(
            listOf("THE  post\nTom & Jerry appeared first on Site"),
            passages("<p>THE  post\n<b>Tom &amp; Jerry</b> appeared first on Site</p>", "the post * appeared first on site"),
        )
    }

    @Test
    fun test_a_no_break_space_in_the_story_matches_a_space_in_the_pattern() {
        // Python's \s matches the no-break space an &nbsp; becomes, so the server removes this.
        assertEquals(listOf("Sponsored by Acme"), passages("<p>Sponsored&nbsp;by Acme</p>", "sponsored by acme"))
    }

    @Test
    fun test_a_wildcard_between_words_takes_the_least_text() {
        assertEquals(
            listOf("The post A appeared", "The post B appeared"),
            passages("<p>The post A appeared, The post B appeared</p>", "The post * appeared"),
        )
    }

    @Test
    fun test_a_passage_in_both_the_story_and_its_text_view_counts_once() {
        // TrainerHiddenTextSection.kt previews against the story body and the cached Text view together,
        // and the extracted article text often spaces the same footer differently.
        val storyBody = "<p>Story body.</p>$wordpressFooter"
        val textView = "<div>Article.</div><p>The post <a href=\"/a\">A Very Long Title</a>  appeared first on Example Site.</p>"
        val lines = TrainerHiddenText.lines(storyBody) + TrainerHiddenText.lines(textView)

        val preview = TrainerHiddenText.preview("The post * appeared first on *", isRegex = false, lines = lines)

        assertEquals(Preview.Matches(listOf("The post A Very Long Title appeared first on Example Site.")), preview)
    }

    @Test
    fun test_script_and_style_text_is_never_matched() {
        val html = "<p>Sponsored by Acme.</p><script>var ad = \"<p>Sponsored by Acme.</p>\";</script><style>/* Sponsored by */</style>"

        assertEquals(listOf("Sponsored by Acme."), passages(html, "Sponsored by *"))
    }

    @Test
    fun test_regex_ignores_case_and_runs_per_line() {
        assertEquals(
            listOf("ADVERTISEMENT: buy now"),
            passages("<p>ADVERTISEMENT: buy now</p><p>Advertisement aside, the story.</p>", "^advertisement:.*", isRegex = true),
        )
    }

    @Test
    fun test_pattern_with_nothing_but_wildcards_is_refused() {
        assertNull(TrainerHiddenText.compile(" * ", isRegex = false))
        assertNull(TrainerHiddenText.compile("**", isRegex = false))
        assertEquals(Preview.Invalid, TrainerHiddenText.preview("*", isRegex = false, lines = listOf("Anything at all")))
    }

    @Test
    fun test_runaway_regex_gives_up_instead_of_hanging_the_trainer() {
        val started = System.currentTimeMillis()

        val preview = TrainerHiddenText.preview("(x+x+)+y", isRegex = true, lines = listOf("x".repeat(5000)), budgetMillis = 100)

        assertEquals(Preview.TimedOut, preview)
        assertTrue(System.currentTimeMillis() - started < 2000)
    }
}
