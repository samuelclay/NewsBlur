package com.newsblur.util

import com.newsblur.domain.Story
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * Test_StoryHeaderFacts.kt covers what a story header works out for itself (StoryHeaderLayout.kt
 * StoryHeaderFacts), which has to agree with the web's stories.js so a story reads the same on both.
 */
class Test_StoryHeaderFacts {
    private fun words(count: Int): String = (1..count).joinToString(" ") { "word" }

    @Test
    fun test_reading_time_counts_the_words_a_reader_sees_and_never_reads_as_none() {
        // 480 words is two minutes. The markup around them, however long, is not read.
        val story = "<p class=\"a b c d e f g h\"><img src=\"x\" alt=\"one two three\">" + words(480) + "</p>"
        assertEquals(2, StoryHeaderFacts.readingMinutes(story))

        assertEquals(1, StoryHeaderFacts.readingMinutes("<p>Short.</p>"))
        assertEquals(1, StoryHeaderFacts.readingMinutes(null))
    }

    @Test
    fun test_word_count_handles_adjacent_tags_whitespace_and_unclosed_brackets() {
        assertEquals(0, StoryHeaderFacts.wordCount(null))
        assertEquals(0, StoryHeaderFacts.wordCount(""))
        assertEquals(2, StoryHeaderFacts.wordCount("<p>one</p><p>two</p>"))
        assertEquals(2, StoryHeaderFacts.wordCount("foo<b>bar</b>"))
        assertEquals(3, StoryHeaderFacts.wordCount("  alpha\t\nbeta\r\ngamma  "))
        assertEquals(3, StoryHeaderFacts.wordCount("1 < 2"))
        // Repeated unclosed angle brackets stay linear instead of rescanning to the end.
        assertEquals(1, StoryHeaderFacts.wordCount("<".repeat(10_000)))
    }

    @Test
    fun test_a_story_age_is_counted_in_the_largest_unit_that_has_passed() {
        val now = 1_800_000_000_000L

        fun age(seconds: Long) = StoryHeaderFacts.age(now - seconds * 1000, now)

        assertEquals(StoryHeaderFacts.Age(0, StoryHeaderFacts.Age.Unit.MINUTE), age(20))
        assertEquals(StoryHeaderFacts.Age(59, StoryHeaderFacts.Age.Unit.MINUTE), age(59 * 60))
        // An hour and a half rounds up to two hours, as the web rounds it.
        assertEquals(StoryHeaderFacts.Age(2, StoryHeaderFacts.Age.Unit.HOUR), age(90 * 60))
        assertEquals(StoryHeaderFacts.Age(1, StoryHeaderFacts.Age.Unit.DAY), age(86_400))
        assertEquals(StoryHeaderFacts.Age(3, StoryHeaderFacts.Age.Unit.MONTH), age(92L * 86_400))
        assertEquals(StoryHeaderFacts.Age(2, StoryHeaderFacts.Age.Unit.YEAR), age(2L * 31_536_000))
    }

    @Test
    fun test_a_site_address_is_named_without_its_scheme_www_or_path() {
        assertEquals("example.com", StoryHeaderFacts.siteDomain("https://www.example.com/blog/?page=2#top"))
        assertEquals("news.example.org", StoryHeaderFacts.siteDomain("HTTP://news.example.org"))
        assertEquals("", StoryHeaderFacts.siteDomain(null))
    }

    @Test
    fun test_a_video_poster_standing_in_as_the_thumbnail_is_not_a_lead_image() {
        // Story.java gives a story with a video and no image the video's poster as its thumbnail.
        val video = Story().apply { content = "<iframe src=\"https://www.youtube.com/embed/abc123\"></iframe>" }
        val photo = Story().apply { imageUrls = arrayOf("https://example.com/lead.jpg") }

        assertNull(StoryHeaderFacts.leadImage(Story.guessStoryThumbnailURL(video)))
        assertEquals("https://example.com/lead.jpg", StoryHeaderFacts.leadImage(Story.guessStoryThumbnailURL(photo)))
    }
}
