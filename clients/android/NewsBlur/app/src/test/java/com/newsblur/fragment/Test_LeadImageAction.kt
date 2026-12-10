package com.newsblur.fragment

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_LeadImageAction.kt guards header lead image tap and long-press routing in ReadingItemFragment.kt
 * so hiding the inline copy preserves enclosing links, full-res photo links, title text, and action sheets.
 */
class Test_LeadImageAction {
    @Test
    fun test_linked_webpage_opens_link_on_tap_and_viewer_with_actions_on_long_press() {
        val json =
            """{"src":"https://example.com/lead.jpg","browserSrc":"https://example.com/lead.jpg","alt":"Sunset","title":"Credit","link":"https://example.com/post","linksToPhoto":false,"naturalWidth":1200,"naturalHeight":800}"""

        val tap = resolveLeadImageAction("https://example.com/thumb.jpg", json, showActions = false, 400f, 200f)
        assertEquals(LeadImageAction.OpenLink("https://example.com/post"), tap)

        val longPress = resolveLeadImageAction("https://example.com/thumb.jpg", json, showActions = true, 400f, 200f)
        assertTrue(longPress is LeadImageAction.OpenViewer)
        longPress as LeadImageAction.OpenViewer
        assertEquals("https://example.com/lead.jpg", longPress.url)
        assertEquals("Sunset", longPress.title)
        assertEquals("Credit", longPress.hoverText)
        assertTrue(longPress.showActions)
        assertEquals("https://example.com/post", longPress.linkUrl)
        assertEquals(1200f, longPress.naturalWidth, 0.01f)
    }

    @Test
    fun test_linked_photo_promotes_full_url_and_keeps_cached_thumbnail() {
        val cached = "https://appassets.androidplatform.net/images/abc123.jpg"
        val json =
            """{"src":"$cached","browserSrc":"https://example.com/small.jpg","alt":"","title":"Caption","link":"https://example.com/full.jpg","linksToPhoto":true,"naturalWidth":0,"naturalHeight":0}"""

        val action = resolveLeadImageAction("https://example.com/small.jpg", json, showActions = false, 500f, 300f) as LeadImageAction.OpenViewer
        assertEquals("https://example.com/full.jpg", action.url)
        assertEquals(cached, action.thumbnailUrl)
        assertEquals("https://example.com/full.jpg", action.originalUrl)
        assertEquals("Caption", action.title)
        assertNull(action.linkUrl)
        assertEquals(500f, action.naturalWidth, 0.01f)
    }

    @Test
    fun test_rejects_non_web_links_and_handles_missing_inline_copy() {
        val unsafe =
            """{"src":"https://example.com/lead.jpg","browserSrc":"https://example.com/lead.jpg","alt":"","title":"","link":"javascript:alert(1)","linksToPhoto":false,"naturalWidth":800,"naturalHeight":600}"""
        val tapUnsafe = resolveLeadImageAction("https://example.com/lead.jpg", unsafe, showActions = false, 400f, 300f) as LeadImageAction.OpenViewer
        assertEquals("https://example.com/lead.jpg", tapUnsafe.url)
        assertNull(tapUnsafe.linkUrl)

        val fallback = resolveLeadImageAction("https://example.com/lead.jpg", "null", showActions = true, 400f, 300f) as LeadImageAction.OpenViewer
        assertEquals("https://example.com/lead.jpg", fallback.url)
        assertTrue(fallback.showActions)
        assertNull(fallback.linkUrl)
    }
}
