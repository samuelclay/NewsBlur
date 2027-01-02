package com.newsblur.web

import android.graphics.Rect
import android.view.ActionMode
import android.view.View
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class Test_WebviewActionModeWrapper {
    @Test
    fun test_floatingToolbarFollowsTheCurrentTextSelection() {
        val webView = mockk<View>()
        val mode = mockk<ActionMode>()
        var selectionTop = 420
        val selection = mockk<ActionMode.Callback2>()
        every { selection.onGetContentRect(mode, webView, any()) } answers {
            lastArg<Rect>().top = selectionTop
        }
        val callback: ActionMode.Callback = WebviewActionModeWrapper(selection, null, false) {}

        assertTrue("Android needs Callback2 to locate the selected text", callback is ActionMode.Callback2)
        val bounds = mockk<Rect>()
        (callback as ActionMode.Callback2).onGetContentRect(mode, webView, bounds)
        assertEquals(selectionTop, bounds.top)
        selectionTop = 890
        callback.onGetContentRect(mode, webView, bounds)
        assertEquals(selectionTop, bounds.top)
    }
}
