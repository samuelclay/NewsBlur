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
open class StoryBylineView(
    context: Context,
    attrs: AttributeSet?,
) : AppCompatTextView(context, attrs) {
    private var dateStart = -1
    private var authorSeparator: IntRange? = null
    private var hasSiteLabel = false
    private var dateBeforeAuthor = false
    private var fields = emptyList<String>()
    private var inlineQuiet: List<String>? = null
    private var lastWidthSpec = -1

    private class Shortened(
        val original: TransformationMethod?,
        val display: CharSequence,
    ) : SingleLineTransformationMethod() {
        override fun getTransformation(
            source: CharSequence,
            view: View,
        ): CharSequence = display
    }

    fun bind(
        byline: CharSequence,
        dateStart: Int,
        hasSiteLabel: Boolean,
        caps: Boolean,
        authorSeparator: IntRange? = null,
        dateBeforeAuthor: Boolean = false,
    ) {
        fields = emptyList()
        inlineQuiet = null
        isAllCaps = caps
        this.dateStart = dateStart
        this.authorSeparator = authorSeparator
        this.hasSiteLabel = hasSiteLabel
        this.dateBeforeAuthor = dateBeforeAuthor
        text = byline
    }

    /** Keep the full text for accessibility, including when a long first field would crowd out a later one. */
    fun bindFields(vararg values: String?) {
        val parts = values.mapNotNull { it?.trim()?.takeIf(String::isNotEmpty) }
        bind(parts.joinToString(" · "), dateStart = -1, hasSiteLabel = false, caps = false)
        fields = parts
        maxLines = if (parts.size > 1) 2 else 1
    }

    fun bindQuiet(
        site: String?,
        author: String?,
        date: String?,
        tag: String?,
        isWide: Boolean,
    ) {
        bindFields(site, author, date, tag)
        if (!isWide && fields.size > 1) inlineQuiet = listOf(site, author, date, tag).map { it.orEmpty().trim() }
    }

    override fun setText(
        text: CharSequence?,
        type: BufferType?,
    ) {
        // Android passes the same text when installing a transformation. New labels from StoryMagazineCardBinder.kt
        // need a fresh measure even if the old label fit and the card's dimensions haven't changed.
        if (text !== this.text) {
            (transformationMethod as? Shortened)?.let { transformationMethod = it.original }
            requestLayout()
        }
        super.setText(text, type)
    }

    override fun onTextChanged(
        text: CharSequence?,
        start: Int,
        lengthBefore: Int,
        lengthAfter: Int,
    ) {
        super.onTextChanged(text, start, lengthBefore, lengthAfter)
        lastWidthSpec = -1
    }

    override fun onMeasure(
        widthMeasureSpec: Int,
        heightMeasureSpec: Int,
    ) {
        val resize = widthMeasureSpec != lastWidthSpec
        val previous = transformationMethod as? Shortened
        if (resize && previous != null) transformationMethod = previous.original
        lastWidthSpec = widthMeasureSpec
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        if (!resize || layout.lineCount == 0) return
        val space = measuredWidth - compoundPaddingLeft - compoundPaddingRight
        val display =
            when {
                fields.size > 1 && (layout.lineCount > 1 || layout.getEllipsisCount(0) > 0) -> wrapFields(space)
                (dateStart in text.indices || authorSeparator != null || hasSiteLabel) && layout.getEllipsisCount(0) > 0 -> shorten(space)
                layout.getEllipsisCount(0) > 0 && layout.getLineWidth(0) > space + 1 ->
                    ellipsize(transformationMethod?.getTransformation(text, this) ?: text, space - 1f, ellipsize)
                else -> return
            }
        transformationMethod = Shortened(transformationMethod, display)
        lastWidthSpec = widthMeasureSpec
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    private fun minimumWidth(value: CharSequence): Float {
        if (value.isEmpty()) return 0f
        val first = value.subSequence(0, TextUtils.getOffsetAfter(value, 0))
        return minOf(Layout.getDesiredWidth(value, paint), Layout.getDesiredWidth("$first…", paint) + 1f)
    }

    /** In StoryMagazineCardBinder.kt's Quiet layout, reserve the date and author before sharing the rest. */
    private fun fitQuiet(
        labels: List<String>,
        space: Int,
    ): String? {
        fun width(value: String) = Layout.getDesiredWidth(value, paint)

        val (site, author, date, tag) = labels
        val siteWidth = width(site)
        val tagWidth = width(tag)
        val authorWidth = width(author)
        val available = space - width(date) - 1f
        val gaps = fields.size - 1
        val siteMin = minimumWidth(site)
        val tagMin = minimumWidth(tag)
        val preferred = authorWidth + siteMin + tagMin
        val separator = if (preferred + gaps * width(" · ") <= available) " · " else "·"
        val room = available - gaps * width(separator)
        if (room < siteMin + tagMin) return null
        val authorRoom = minOf(authorWidth, room - siteMin - tagMin)
        val rest = room - authorRoom
        val siteRoom = minOf(siteWidth, rest - tagMin, maxOf(rest / 2, rest - tagWidth, siteMin))
        val result =
            listOf(ellipsize(site, siteRoom), ellipsize(author, authorRoom), date, ellipsize(tag, rest - siteRoom))
                .filter { it.isNotBlank() && it != "…" }
        return if (result.size == fields.size) result.joinToString(separator) else null
    }

    private fun wrapFields(space: Int): CharSequence {
        val labels = inlineQuiet
        if (labels != null) fitQuiet(labels, space)?.let { return it }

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
        val date = inlineQuiet?.get(2)
        val left =
            when {
                first == date && firstWidth + minimumWidth(second) <= room -> firstWidth
                second == date && secondWidth + minimumWidth(first) <= room -> room - secondWidth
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
        fun styled(part: CharSequence): CharSequence = transformationMethod?.getTransformation(part, this) ?: part

        if (dateBeforeAuthor) {
            authorSeparator?.let { gap ->
                val prefix = if (dateStart in 0..gap.first) styled(text.subSequence(0, dateStart)) else ""
                val rawDate = styled(text.subSequence(dateStart.coerceIn(0, gap.first), gap.first))
                val separator = text.subSequence(gap.first, gap.last + 1)
                val author = styled(text.subSequence(gap.last + 1, text.length))
                return shortenDateBeforeAuthorText(
                    prefix = prefix,
                    rawDate = rawDate,
                    separator = separator,
                    author = author,
                    hasSiteLabel = hasSiteLabel,
                    space = space.toFloat(),
                    textSize = paint.textSize,
                    gapWidth = paint.measureText(" "),
                    measure = { Layout.getDesiredWidth(it, paint) },
                    truncate = { value, room -> ellipsize(value, room) },
                    concat = { parts -> TextUtils.concat(*parts) },
                )
            }
        }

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
        where: TextUtils.TruncateAt = TextUtils.TruncateAt.END,
    ): CharSequence {
        // In StoryBylineView.kt a shortened Arabic word can end in a wider, unjoined glyph.
        var width = room
        while (width > 0f) {
            val shorter = TextUtils.ellipsize(value, paint, width, where)
            if (Layout.getDesiredWidth(shorter, paint) <= room) return shorter
            width -= (paint.textSize / 4f).coerceAtLeast(1f)
        }
        return ""
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        val shortened = transformationMethod as? Shortened ?: return
        info.text = shortened.original?.getTransformation(text, this) ?: text
    }

    companion object {
        /**
         * Shortens a `st_order == "date-author"` byline (`Site · Date · Author`, ` · Date · Author`, or
         * `Date · Author`) in StoryBylineView.kt so the date is never truncated away and the author
         * (and site when present) ellipsizes cleanly without leaving a dangling separator.
         */
        internal fun shortenDateBeforeAuthorText(
            prefix: CharSequence,
            rawDate: CharSequence,
            separator: CharSequence,
            author: CharSequence,
            hasSiteLabel: Boolean,
            space: Float,
            textSize: Float,
            gapWidth: Float,
            measure: (CharSequence) -> Float,
            truncate: (CharSequence, Float) -> CharSequence,
            concat: (Array<CharSequence>) -> CharSequence,
        ): CharSequence {
            val tight = space - measure(rawDate) < 8 * textSize

            fun compact(value: CharSequence): CharSequence {
                if (!tight || value.isEmpty()) return value
                val joiner = if (value.trimStart().startsWith('·')) "·" else " "
                return concat(arrayOf(joiner, value.trimStart(' ', '·')))
            }

            fun dateOnly(date: CharSequence): CharSequence {
                val trimmed = date.trimStart(' ', '·')
                return if (hasSiteLabel && date.trimStart().startsWith('·')) concat(arrayOf("·", trimmed)) else trimmed
            }

            fun isVisible(value: CharSequence): Boolean = value.isNotBlank() && value.toString() != "…"

            val date = if (prefix.isNotEmpty() || hasSiteLabel) compact(rawDate) else rawDate
            val joiner = if (tight) separator.trim().ifEmpty { " " } else separator
            val room = space - measure(date) - gapWidth
            if (room <= 0f) return dateOnly(date)

            val joinerWidth = measure(joiner)
            if (prefix.isNotEmpty()) {
                val pairRoom = (room - joinerWidth).coerceAtLeast(0f)
                val siteWidth = measure(prefix)
                val authorWidth = measure(author)
                val available = maxOf(pairRoom / 2, pairRoom - 2.5f * textSize)
                val siteShare =
                    when {
                        siteWidth + authorWidth <= pairRoom -> siteWidth
                        siteWidth < authorWidth && siteWidth <= available -> siteWidth
                        authorWidth < siteWidth && authorWidth <= available -> pairRoom - authorWidth
                        else -> pairRoom / 2
                    }
                val shortSite = truncate(prefix, siteShare)
                val remainingForAuthor = (pairRoom - measure(shortSite)).coerceAtLeast(0f)
                val shortAuthor = truncate(author, remainingForAuthor)
                val hasSite = isVisible(shortSite)
                val hasAuthor = isVisible(shortAuthor)
                if (hasSite && hasAuthor) return concat(arrayOf(shortSite, date, joiner, shortAuthor))
                if (hasSite) {
                    val expandedSite = truncate(prefix, room)
                    if (isVisible(expandedSite)) return concat(arrayOf(expandedSite, date))
                }
                if (hasAuthor) {
                    val cleanDate = dateOnly(date)
                    val authorRoom = (space - measure(cleanDate) - joinerWidth - gapWidth).coerceAtLeast(0f)
                    val expandedAuthor = truncate(author, authorRoom)
                    if (isVisible(expandedAuthor)) return concat(arrayOf(cleanDate, joiner, expandedAuthor))
                }
                return dateOnly(date)
            }

            val authorRoom = room - joinerWidth
            if (authorRoom <= 0f) return dateOnly(date)
            val shortAuthor = truncate(author, authorRoom)
            if (!isVisible(shortAuthor)) return dateOnly(date)
            return concat(arrayOf(date, joiner, shortAuthor))
        }
    }
}
