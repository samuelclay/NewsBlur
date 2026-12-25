package com.newsblur.web

import com.google.gson.JsonParser

enum class WebviewActionType {
    WEB_SEARCH,
    HIGHLIGHT,
    QUOTE,
    SEND_TO,
    HIDE_TEXT,
}

// NewsblurWebview.java gets a JSON string from evaluateJavascript. Removing just
// the outer quotes leaves backslashes in selections that contain quoted titles.
internal fun decodeWebviewSelection(value: String?): String {
    if (value.isNullOrEmpty() || value == "null") return ""
    return JsonParser.parseString(value).asString
}

fun interface WebviewActionDelegate {
    fun onAction(
        action: WebviewActionType,
        selectedText: String,
    )
}

fun interface SelectionCallback {
    fun accept(text: String)
}

fun interface JsSelectionProvider {
    fun getSelectedText(callback: SelectionCallback)
}
