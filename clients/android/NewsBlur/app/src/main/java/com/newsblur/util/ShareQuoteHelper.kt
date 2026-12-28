package com.newsblur.util

/**
 * ShareQuoteHelper.kt handles extracting, formatting, and escaping single quoted passages
 * for NewsBlur story sharing (ShareDialogFragment.java, ReadingAction.kt, SetupCommentSectionTask.kt)
 * and external "Send to…" quote sharing (FeedUtils.kt).
 */
object ShareQuoteHelper {
    private val LEADING_BLOCKQUOTE_REGEX =
        Regex("^\\s*<blockquote\\b[^>]*>(.*?)</blockquote>\\s*(.*)$", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val HTML_TAG_REGEX = Regex("</?[a-zA-Z][^>]*>")
    private val HTML_ENTITY_REGEX = Regex("&(?:#x([0-9a-fA-F]+)|#([0-9]+)|([a-zA-Z]+));")

    private val NAMED_ENTITIES =
        mapOf(
            "amp" to "&",
            "lt" to "<",
            "gt" to ">",
            "quot" to "\"",
            "apos" to "'",
            "nbsp" to "\u00A0",
            "mdash" to "\u2014",
            "ndash" to "\u2013",
            "ldquo" to "\u201C",
            "rdquo" to "\u201D",
            "lsquo" to "\u2018",
            "rsquo" to "\u2019",
            "hellip" to "\u2026",
        )

    /**
     * Splits any leading `<blockquote>...</blockquote>` out of [rawHtml], unescaping HTML
     * entities cleanly in a single pass so entities are never double-unescaped.
     *
     * Returns `(plainQuote, commentBody)`.
     */
    @JvmStatic
    fun extractQuoteAndComment(rawHtml: String?): Pair<String, String> {
        if (rawHtml.isNullOrBlank()) return "" to ""
        val match = LEADING_BLOCKQUOTE_REGEX.matchEntire(rawHtml) ?: return "" to rawHtml.trim()
        val plainQuote = unescapeHtml(stripHtmlTags(match.groupValues[1])).trim()
        val commentBody = match.groupValues[2].trim()
        return plainQuote to commentBody
    }

    /**
     * Converts a server-linkified comment body back to plain editable text for the share dialog
     * without collapsing newlines or mangling literal `<` / `>` comparisons.
     */
    @JvmStatic
    fun plainCommentForEditing(commentBody: String?): String {
        if (commentBody.isNullOrBlank()) return ""
        return unescapeHtml(stripHtmlTags(commentBody)).trim()
    }

    /**
     * Escapes [quote] cleanly once and combines it with [comment] into the backwards-compatible
     * `<blockquote>...</blockquote>\ncomment` representation stored in local placeholders and
     * the offline ReadingAction queue.
     */
    @JvmStatic
    fun buildCommentsWithQuote(
        quote: String?,
        comment: String?,
    ): String {
        val cleanQuote = quote?.trim().orEmpty()
        val cleanComment = comment?.trim().orEmpty()
        if (cleanQuote.isEmpty()) return cleanComment

        val blockquote = "<blockquote>${escapeHtml(cleanQuote)}</blockquote>"
        return if (cleanComment.isEmpty()) blockquote else "$blockquote\n$cleanComment"
    }

    /**
     * Formats a selected or highlighted passage for Android's ACTION_SEND chooser:
     * `“Quoted passage” — Story Title\nhttps://permalink`
     */
    @JvmStatic
    fun formatSendQuoteText(
        quote: String,
        storyTitle: String?,
        permalink: String?,
    ): String {
        val cleanQuote = quote.trim()
        if (cleanQuote.isEmpty()) return ""

        val cleanTitle = storyTitle?.let { unescapeHtml(stripHtmlTags(it)).trim() }.orEmpty()
        val cleanPermalink = permalink?.trim().orEmpty()

        val sb = StringBuilder()
        sb.append('\u201C').append(cleanQuote).append('\u201D')
        if (cleanTitle.isNotEmpty()) {
            sb.append(" \u2014 ").append(cleanTitle)
        }
        if (cleanPermalink.isNotEmpty()) {
            sb.append('\n').append(cleanPermalink)
        }
        return sb.toString()
    }

    internal fun escapeHtml(text: String): String {
        val sb = StringBuilder(text.length)
        for (ch in text) {
            when (ch) {
                '&' -> sb.append("&amp;")
                '<' -> sb.append("&lt;")
                '>' -> sb.append("&gt;")
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }

    internal fun unescapeHtml(text: String): String {
        if (!text.contains('&')) return text
        return HTML_ENTITY_REGEX.replace(text) { match ->
            val hex = match.groupValues[1]
            val dec = match.groupValues[2]
            val named = match.groupValues[3]
            when {
                hex.isNotEmpty() -> decodeCodePoint(hex.toIntOrNull(16)) ?: match.value
                dec.isNotEmpty() -> decodeCodePoint(dec.toIntOrNull(10)) ?: match.value
                else -> NAMED_ENTITIES[named.lowercase()] ?: match.value
            }
        }
    }

    internal fun stripHtmlTags(html: String): String =
        if (html.contains('<')) HTML_TAG_REGEX.replace(html, "") else html

    private fun decodeCodePoint(codePoint: Int?): String? {
        if (codePoint == null || !Character.isValidCodePoint(codePoint)) return null
        return String(Character.toChars(codePoint))
    }
}
