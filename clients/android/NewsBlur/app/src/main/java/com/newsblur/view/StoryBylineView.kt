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

/** Keep each field visible in StoryRowStyle.kt, StoryGridCardBinder.kt and StoryMagazineCardBinder.kt. */
class StoryBylineView(
    context: Context,
    attrs: AttributeSet?,
) : AppCompatTextView(context, attrs) {
    private var dateStart = -1
    private var hasSiteLabel = false
    private var fields = emptyList<String>()
    private var lastWidthSpec = -1
    private var original: TransformationMethod? = null

    fun bind(
        byline: CharSequence,
        dateStart: Int,
        hasSiteLabel: Boolean,
        caps: Boolean,
    ) {
        fields = emptyList()
        isAllCaps = caps
        original = transformationMethod
        this.dateStart = dateStart
        this.hasSiteLabel = hasSiteLabel
        lastWidthSpec = -1
        text = byline
    }

    /** Keep the full text for accessibility, including when a long first field would crowd out a later one. */
    fun bindFields(vararg values: String?) {
        val parts = values.mapNotNull { it?.trim()?.takeIf(String::isNotEmpty) }
        bind(parts.joinToString(" · "), dateStart = -1, hasSiteLabel = false, caps = false)
        fields = parts
        maxLines = if (parts.size > 1) 2 else 1
    }

    override fun onMeasure(
        widthMeasureSpec: Int,
        heightMeasureSpec: Int,
    ) {
        val resize = widthMeasureSpec != lastWidthSpec
        if (resize && transformationMethod !== original) transformationMethod = original
        lastWidthSpec = widthMeasureSpec
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        if (!resize || layout.lineCount == 0) return
        val space = measuredWidth - compoundPaddingLeft - compoundPaddingRight
        val display =
            when {
                fields.size > 1 && (layout.lineCount > 1 || layout.getEllipsisCount(0) > 0) -> wrapFields(space)
                dateStart in text.indices && layout.getEllipsisCount(0) > 0 -> shorten(space)
                else -> return
            }
        transformationMethod =
            object : SingleLineTransformationMethod() {
                override fun getTransformation(
                    source: CharSequence,
                    view: View,
                ): CharSequence = display
            }
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    /** Keep a short field intact and only shorten its neighbor. Quiet can have two pairs of labels. */
    private fun wrapFields(space: Int): CharSequence {
        fun fit(line: List<String>): String {
            val full = line.joinToString(" · ")
            if (paint.measureText(full) <= space) return full
            if (line.size == 1) return TextUtils.ellipsize(full, paint, space.toFloat(), TextUtils.TruncateAt.END).toString()
            val room = (space - paint.measureText(" · ") - 1f).coerceAtLeast(0f)
            val first = line.first()
            val second = line.last()
            val left = minOf(paint.measureText(first), maxOf(room / 2, room - paint.measureText(second)))
            val start = TextUtils.ellipsize(first, paint, left, TextUtils.TruncateAt.END)
            val end = TextUtils.ellipsize(second, paint, room - left, TextUtils.TruncateAt.END)
            return listOf(start, end).filter { it.isNotBlank() }.joinToString(" · ")
        }
        val split = if (fields.size == 3 && paint.measureText(fields.take(2).joinToString(" · ")) <= space) 2 else fields.size / 2
        return fit(fields.take(split)) + "\n" + fit(fields.drop(split))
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
