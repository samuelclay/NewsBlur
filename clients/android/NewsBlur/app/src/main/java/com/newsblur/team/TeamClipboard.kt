package com.newsblur.team

import android.content.ClipData
import android.content.ClipDescription
import android.os.Build
import android.os.PersistableBundle

/**
 * TeamClipboard.kt: the clip a secret goes to the clipboard in (a channel's signing secret, the SCIM token), made by
 * TeamDialogActivity.copySensitive. The text is exactly what was given, and on Android 13 and later the clip is marked
 * sensitive (ClipDescription.EXTRA_IS_SENSITIVE), so the system's clipboard preview doesn't show it. It is a plain copy,
 * cleared by no timer.
 */
object TeamClipboard {
    fun sensitive(
        label: String,
        value: String,
        sdk: Int = Build.VERSION.SDK_INT,
    ): ClipData {
        val clip = ClipData.newPlainText(label, value)
        if (sdk >= Build.VERSION_CODES.TIRAMISU) {
            clip.description.extras = PersistableBundle().apply { putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
        }
        return clip
    }
}
