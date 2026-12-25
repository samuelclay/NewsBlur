package com.newsblur.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

/**
 * Test_StoryRowFacts.kt covers what a story row works out for itself (StoryRowLayout.kt StoryRowFacts), which has
 * to agree with the web's story_title_view.js row_pieces so a row reads the same on both, and which part of a
 * folder's card a feed list row is (FeedListLayout.kt).
 */
class Test_StoryRowFacts {
    private val zone = TimeZone.getTimeZone("America/Los_Angeles")
    private val facts = StoryRowFacts(Locale.US, zone, is24Hour = false)

    private fun at(
        day: Int,
        hour: Int,
        minute: Int,
    ): Long =
        Calendar.getInstance(zone).apply {
            clear()
            set(2026, Calendar.DECEMBER, day, hour, minute)
        }.timeInMillis

    // Saturday, December 5, 2026, in the afternoon.
    private val now = at(5, 15, 0)

    @Test
    fun test_datelines_clock_leads_with_the_time_today_the_weekday_this_week_and_the_date_before() {
        assertEquals("9:14", facts.clockLead(at(5, 9, 14), now))
        assertEquals("AM", facts.clockRest(at(5, 9, 14), now))

        assertEquals("Fri", facts.clockLead(at(4, 18, 30), now))
        assertEquals("6:30 PM", facts.clockRest(at(4, 18, 30), now))

        assertEquals("Nov 24", facts.clockLead(at(-6, 7, 5), now))
        assertEquals("7:05 AM", facts.clockRest(at(-6, 7, 5), now))
    }

    @Test
    fun test_a_story_from_late_yesterday_is_not_given_todays_clock() {
        // Ten minutes before midnight is under a day ago, and still yesterday.
        assertEquals("Fri", facts.clockLead(at(4, 23, 50), at(5, 0, 20)))
    }

    @Test
    fun test_a_reader_on_a_24_hour_clock_gets_no_am_or_pm() {
        val twentyFour = StoryRowFacts(Locale.US, zone, is24Hour = true)

        assertEquals("18:30", twentyFour.clockLead(at(5, 18, 30), at(5, 20, 0)))
        assertEquals("", twentyFour.clockRest(at(5, 18, 30), at(5, 20, 0)))
        assertEquals("18:30", twentyFour.clockRest(at(4, 18, 30), now))
    }

    @Test
    fun test_terminals_stamp_sorts_as_text_and_names_the_day_once_it_is_not_today() {
        assertEquals("09:14", facts.stamp(at(5, 9, 14), now))
        assertEquals("2026-12-04 18:30", facts.stamp(at(4, 18, 30), now))
    }

    @Test
    fun test_a_section_is_labelled_with_its_first_tag_and_with_its_site_when_it_has_none() {
        assertEquals("Science", StoryRowFacts.kicker(arrayOf("", " Science ", "Space"), "Ars Technica"))
        assertEquals(false, StoryRowFacts.isKickerSite(arrayOf("", "Science")))

        assertEquals("Ars Technica", StoryRowFacts.kicker(arrayOf(""), "Ars Technica"))
        assertEquals(true, StoryRowFacts.isKickerSite(arrayOf("")))
        // A single site's list names no site, so an untagged story there has no label at all.
        assertNull(StoryRowFacts.kicker(null, null))
    }

    @Test
    fun test_a_card_is_closed_by_its_last_row_wherever_that_row_is() {
        // An open folder with sites: the folder starts the card and its last site closes it.
        assertEquals(FeedListLayout.CARD_TOP, FeedListLayout.cardPart(isTopFolder = true, hasRowsAfter = true))
        assertEquals(FeedListLayout.CARD_MIDDLE, FeedListLayout.cardPart(isTopFolder = false, hasRowsAfter = true))
        assertEquals(FeedListLayout.CARD_BOTTOM, FeedListLayout.cardPart(isTopFolder = false, hasRowsAfter = false))
        // A closed folder is a whole card on its own.
        assertEquals(FeedListLayout.CARD_ONLY, FeedListLayout.cardPart(isTopFolder = true, hasRowsAfter = false))
    }
}
