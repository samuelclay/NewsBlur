package com.newsblur.view

import android.content.Context
import android.text.Layout
import android.text.TextUtils
import android.text.method.SingleLineTransformationMethod
import android.text.method.TransformationMethod
import android.util.AttributeSet
import android.view.View
import android.view.accessibility.AccessibilityNodeInfo
import androidx.appcompat.widget.AppCompatTextView

/** Keep dates in StoryRowStyle.kt and StoryMagazineCardBinder.kt visible when the site or author runs out of room. */
class StoryBylineView(
    context: Context,
    attrs: AttributeSet?,
) : AppCompatTextView(context, attrs) {
    private var dateStart = -1
    private var hasSiteLabel = false
    private var lastWidthSpec = -1
    private var original: TransformationMethod? = null

    fun bind(
        byline: CharSequence,
        dateStart: Int,
        hasSiteLabel: Boolean,
        caps: Boolean,
    ) {
        isAllCaps = caps
        original = transformationMethod
        this.dateStart = dateStart
        this.hasSiteLabel = hasSiteLabel
        lastWidthSpec = -1
        text = byline
    }

    override fun onMeasure(
        widthMeasureSpec: Int,
        heightMeasureSpec: Int,
    ) {
        val resize = widthMeasureSpec != lastWidthSpec
        if (resize && transformationMethod !== original) transformationMethod = original
        lastWidthSpec = widthMeasureSpec
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        if (!resize || dateStart !in 0 until text.length || layout.getEllipsisCount(0) == 0) return

        val display = shorten(measuredWidth - compoundPaddingLeft - compoundPaddingRight)
        transformationMethod =
            object : SingleLineTransformationMethod() {
                override fun getTransformation(
                    source: CharSequence,
                    view: View,
                ): CharSequence = display
            }
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    private fun shorten(space: Int): CharSequence {
        val full = original?.getTransformation(text, this) ?: text
        val suffix = text.subSequence(dateStart, text.length)
        val date = original?.getTransformation(suffix, this) ?: suffix
        val body = full.subSequence(0, full.length - date.length)
        val room = space - Layout.getDesiredWidth(date, paint) - paint.measureText(" ")
        if (room < 0f) {
            val value = date.trimStart(' ', '·')
            return if (hasSiteLabel && date.trimStart().startsWith('·')) TextUtils.concat("·", value) else value
        }

        var shorter = TextUtils.ellipsize(body, paint, room, TextUtils.TruncateAt.END)
        // In StoryBylineView.kt a shortened Arabic word can end in a wider, unjoined glyph.
        if (Layout.getDesiredWidth(shorter, paint) > room) {
            shorter = TextUtils.ellipsize(body, paint, (room - paint.textSize).coerceAtLeast(0f), TextUtils.TruncateAt.END)
        }
        val beforeDots = shorter.trimEnd('…', ' ')
        if (beforeDots.endsWith('·')) shorter = beforeDots.dropLast(1).trimEnd()
        if (!hasSiteLabel && shorter.isBlank()) return date.trimStart(' ', '·')
        return TextUtils.concat(shorter, date)
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        if (transformationMethod !== original) info.text = original?.getTransformation(text, this) ?: text
    }
}
