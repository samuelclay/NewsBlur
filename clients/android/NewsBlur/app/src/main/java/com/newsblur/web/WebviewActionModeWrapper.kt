package com.newsblur.web

import android.graphics.Rect
import android.view.ActionMode
import android.view.Menu
import android.view.MenuItem
import android.view.View
import com.newsblur.R

class WebviewActionModeWrapper(
    private val wrapped: ActionMode.Callback?,
    private val delegate: WebviewActionDelegate?,
    private val canHideText: Boolean,
    private val selectionProvider: JsSelectionProvider, // should already handle any snapshot fallback internally
) : ActionMode.Callback2() {
    override fun onGetContentRect(
        mode: ActionMode,
        view: View,
        outRect: Rect,
    ) {
        if (wrapped is ActionMode.Callback2) {
            wrapped.onGetContentRect(mode, view, outRect)
        } else {
            super.onGetContentRect(mode, view, outRect)
        }
    }

    override fun onCreateActionMode(
        mode: ActionMode,
        menu: Menu,
    ): Boolean {
        val created = wrapped?.onCreateActionMode(mode, menu) ?: true
        inject(menu)
        return created
    }

    override fun onPrepareActionMode(
        mode: ActionMode,
        menu: Menu,
    ): Boolean {
        val prepared = wrapped?.onPrepareActionMode(mode, menu) ?: false
        inject(menu)
        return prepared
    }

    override fun onActionItemClicked(
        mode: ActionMode,
        item: MenuItem,
    ): Boolean {
        val action =
            when (item.itemId) {
                ID_MENU_WEB_SEARCH -> WebviewActionType.WEB_SEARCH
                ID_MENU_HIGHLIGHT -> WebviewActionType.HIGHLIGHT
                ID_MENU_QUOTE -> WebviewActionType.QUOTE
                ID_MENU_SEND_TO -> WebviewActionType.SEND_TO
                ID_MENU_HIDE_TEXT -> WebviewActionType.HIDE_TEXT
                else -> null
            } ?: return wrapped?.onActionItemClicked(mode, item) ?: false

        selectionProvider.getSelectedText { text ->
            if (text.isNotBlank()) delegate?.onAction(action, text)
            mode.finish()
        }
        return true
    }

    override fun onDestroyActionMode(mode: ActionMode) {
        wrapped?.onDestroyActionMode(mode)
    }

    private fun inject(menu: Menu) {
        if (menu.findItem(ID_MENU_HIGHLIGHT) == null) {
            menu
                .add(Menu.NONE, ID_MENU_HIGHLIGHT, Menu.NONE, R.string.menu_highlight)
                .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM)
        }
        if (menu.findItem(ID_MENU_QUOTE) == null) {
            menu
                .add(Menu.NONE, ID_MENU_QUOTE, Menu.NONE, R.string.menu_quote)
                .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM)
        }
        if (menu.findItem(ID_MENU_SEND_TO) == null) {
            menu
                .add(Menu.NONE, ID_MENU_SEND_TO, Menu.NONE, R.string.menu_send_to)
                .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM)
        }
        if (canHideText && menu.findItem(ID_MENU_HIDE_TEXT) == null) {
            menu
                .add(Menu.NONE, ID_MENU_HIDE_TEXT, Menu.NONE, R.string.menu_hide_text)
                .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM)
        }
        if (menu.findItem(ID_MENU_WEB_SEARCH) == null) {
            menu
                .add(Menu.NONE, ID_MENU_WEB_SEARCH, Menu.NONE, R.string.menu_web_search)
                .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM)
        }
    }

    companion object {
        const val ID_MENU_WEB_SEARCH: Int = 0xA11CE001.toInt()
        const val ID_MENU_HIGHLIGHT: Int = 0xA11CE002.toInt()
        const val ID_MENU_HIDE_TEXT: Int = 0xA11CE003.toInt()
        const val ID_MENU_QUOTE: Int = 0xA11CE004.toInt()
        const val ID_MENU_SEND_TO: Int = 0xA11CE005.toInt()
    }
}
