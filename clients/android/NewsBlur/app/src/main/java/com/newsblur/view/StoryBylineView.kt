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
    private var authorSeparator: IntRange? = null
    private var hasSiteLabel = false
    private var fields = emptyList<String>()
    private var lastWidthSpec = -1
    private var original: TransformationMethod? = null

    fun bind(
        byline: CharSequence,
        dateStart: Int,
        hasSiteLabel: Boolean,
        caps: Boolean,
        authorSeparator: IntRange? = null,
    ) {
        fields = emptyList()
        isAllCaps = caps
        original = transformationMethod
        this.dateStart = dateStart
        this.authorSeparator = authorSeparator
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
                (dateStart in text.indices || authorSeparator != null || hasSiteLabel) && layout.getEllipsisCount(0) > 0 -> shorten(space)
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
            if (line.size == 1) return ellipsize(full, (space - 1f).coerceAtLeast(0f)).toString()
            return fitPair(line.first(), " · ", line.last(), space.toFloat()).toString()
        }
        val split = if (fields.size == 3 && paint.measureText(fields.take(2).joinToString(" · ")) <= space) 2 else fields.size / 2
        return fit(fields.take(split)) + "\n" + fit(fields.drop(split))
    }

    private fun fitPair(
        first: CharSequence,
        separator: CharSequence,
        second: CharSequence,
        space: Float,
    ): CharSequence {
        val room = (space - Layout.getDesiredWidth(separator, paint) - 1f).coerceAtLeast(0f)
        val firstWidth = Layout.getDesiredWidth(first, paint)
        val secondWidth = Layout.getDesiredWidth(second, paint)
        // A translated date in StoryBylineView.kt can need more than half a line. Leave room for the other label.
        val available = maxOf(room / 2, room - 2.5f * paint.textSize)
        val left =
            when {
                firstWidth < secondWidth && firstWidth <= available -> firstWidth
                secondWidth < firstWidth && secondWidth <= available -> room - secondWidth
                else -> room / 2
            }
        val start = ellipsize(first, left)
        val end = ellipsize(second, room - left)
        if (start.isBlank()) return end
        if (end.isBlank()) return start
        return TextUtils.concat(start, separator, end)
    }

    private fun shorten(space: Int): CharSequence {
        fun styled(part: CharSequence): CharSequence = original?.getTransformation(part, this) ?: part

        val suffix = styled(text.subSequence(dateStart, text.length))
        val body = styled(text.subSequence(0, dateStart))
        val gapWidth = paint.measureText(" ")
        val tight = space - Layout.getDesiredWidth(suffix, paint) < 8 * paint.textSize

        fun compact(value: CharSequence): CharSequence {
            if (!tight || value.isEmpty()) return value
            val joiner = if (value.trimStart().startsWith('·')) "·" else " "
            return TextUtils.concat(joiner, value.trimStart(' ', '·'))
        }

        val date = if (authorSeparator != null || hasSiteLabel) compact(suffix) else suffix
        val room = space - Layout.getDesiredWidth(date, paint) - gapWidth
        authorSeparator?.let { gap ->
            val site = styled(text.subSequence(0, gap.first))
            val author = styled(text.subSequence(gap.last + 1, dateStart))
            val separator = text.subSequence(gap.first, gap.last + 1)
            val joiner = if (tight) separator.trim().ifEmpty { " " } else separator
            val pair = fitPair(site, joiner, author, room)
            if (pair.isNotBlank()) return TextUtils.concat(pair, date)
        }
        if (room < 0f) {
            val value = date.trimStart(' ', '·')
            return if (hasSiteLabel && date.trimStart().startsWith('·')) TextUtils.concat("·", value) else value
        }

        var shorter = ellipsize(if (hasSiteLabel) compact(body) else body, room)
        val beforeDots = shorter.trimEnd('…', ' ')
        if (beforeDots.endsWith('·')) shorter = beforeDots.dropLast(1).trimEnd()
        if (!hasSiteLabel && shorter.isBlank()) return date.trimStart(' ', '·')
        return TextUtils.concat(shorter, date)
    }

    private fun ellipsize(
        value: CharSequence,
        room: Float,
    ): CharSequence {
        // In StoryBylineView.kt a shortened Arabic word can end in a wider, unjoined glyph.
        var width = room
        while (width > 0f) {
            val shorter = TextUtils.ellipsize(value, paint, width, TextUtils.TruncateAt.END)
            if (Layout.getDesiredWidth(shorter, paint) <= room) return shorter
            width -= paint.textSize.coerceAtLeast(1f)
        }
        return ""
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        if (transformationMethod !== original) info.text = original?.getTransformation(text, this) ?: text
    }
}
