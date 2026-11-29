package com.newsblur.fragment

import java.util.regex.Pattern
import java.util.regex.PatternSyntaxException

/**
 * What a Hide Text pattern removes from a story, for the trainer's live preview
 * (TrainerHiddenTextSection.kt). The server does the removing; this mirrors its matching so the
 * reader sees the passages before saving: compile_hidden_text_pattern and _text_lines in
 * apps/analyzer/hidden_text.py, as media/js/newsblur/reader/reader_classifier.js ports them.
 *
 * A pattern matches within one line: each block element, and each run of text between two <br>s
 * or <hr>s, is its own line. A plain pattern ignores case, any whitespace in it matches any
 * whitespace, and * matches any text in the line. A regex ignores case and its dot matches newlines.
 */
object TrainerHiddenText {
    sealed class Preview {
        /** A plain pattern with nothing but *, or a regex that doesn't compile. The server refuses both. */
        object Invalid : Preview()

        /** The passages the pattern would remove, in story order. */
        data class Matches(
            val passages: List<String>,
        ) : Preview()

        /** A regex ran past TrainerPhrase.REGEX_BUDGET_MILLIS, so what it removes is unknown. */
        object TimedOut : Preview()
    }

    // Python's \s matches every Unicode space, like the no-break space an &nbsp; becomes. Java's
    // \s only does on Android (ICU), so plain patterns spell the spaces out to match on both.
    private const val SPACE = "[\\s\\u0085\\u00A0\\u1680\\u2000-\\u200A\\u2028\\u2029\\u202F\\u205F\\u3000]"
    private val spaces = Regex("$SPACE+")

    // apps/analyzer/hidden_text.py PATTERN_FLAGS: regex.IGNORECASE | regex.DOTALL on str patterns.
    private const val FLAGS = Pattern.CASE_INSENSITIVE or Pattern.UNICODE_CASE or Pattern.DOTALL

    /** apps/analyzer/views.py save_classifier refuses longer patterns (MClassifierHiddenText.text). */
    const val MAX_PATTERN_LENGTH = 255

    /** The pattern as the server compiles it, or null when the server would refuse it. */
    @JvmStatic
    fun compile(
        pattern: String,
        isRegex: Boolean,
    ): Pattern? {
        if (pattern.isEmpty()) return null
        if (isRegex) {
            return try {
                Pattern.compile(pattern, FLAGS)
            } catch (_: PatternSyntaxException) {
                null
            }
        }
        val parts = pattern.split("*")
        // "*" alone would empty every paragraph it touched.
        if (parts.all { words(it).isEmpty() }) return null
        val pieces = StringBuilder()
        parts.forEachIndexed { index, part ->
            val words = words(part)
            if (words.isNotEmpty()) pieces.append(words.joinToString("$SPACE+") { Pattern.quote(it) })
            if (index < parts.lastIndex) {
                // A leading or trailing * reaches the line's edge; one between words takes the
                // least text that lets the rest of the pattern match.
                val isEdge = (index == 0 && words.isEmpty()) || (index == parts.lastIndex - 1 && words(parts.last()).isEmpty())
                pieces.append(if (isEdge) "$SPACE*.*$SPACE*" else "$SPACE*.*?$SPACE*")
            }
        }
        return Pattern.compile(pieces.toString(), FLAGS)
    }

    /** Whether the server would save [pattern], which it refuses when it can't compile it or it's too long. */
    @JvmStatic
    fun canSave(
        pattern: String,
        isRegex: Boolean,
    ): Boolean = pattern.length <= MAX_PATTERN_LENGTH && compile(pattern, isRegex) != null

    /**
     * The passages [pattern] would remove from [lines], from lines(). Runs on the trainer's regex
     * threads with a time budget, since a regex can backtrack for minutes; call it off the main thread.
     *
     * Each passage counts once: the story body and its Text view usually carry the same footer, and
     * TrainerHiddenTextSection.kt reads both, so text that differs only in spacing is one passage.
     */
    @JvmStatic
    fun preview(
        pattern: String,
        isRegex: Boolean,
        lines: List<String>,
        budgetMillis: Long = TrainerPhrase.REGEX_BUDGET_MILLIS,
    ): Preview {
        val compiled = compile(pattern, isRegex) ?: return Preview.Invalid
        val passages =
            TrainerPhrase.runWithinBudget(budgetMillis) { deadline ->
                // _find_removals skips lines with nothing but whitespace.
                lines.filter { it.isNotBlank() }.flatMap { line ->
                    val matcher = compiled.matcher(TrainerPhrase.DeadlineText(line, deadline))
                    buildList {
                        while (matcher.find()) {
                            if (matcher.end() > matcher.start()) add(matcher.group())
                        }
                    }
                }
            }
        if (passages == null) return Preview.TimedOut
        return Preview.Matches(passages.distinctBy { it.trim().replace(spaces, " ") })
    }

    /** The story's text split into the lines a pattern matches within, in document order. */
    @JvmStatic
    fun lines(html: String?): List<String> {
        if (html.isNullOrEmpty()) return emptyList()
        return LineReader(html).read()
    }

    private fun words(part: String): List<String> = part.split(spaces).filter { it.isNotEmpty() }

    // _text_lines in apps/analyzer/hidden_text.py.
    private val BLOCK_TAGS =
        tags(
            "address article aside blockquote caption dd details div dl dt figcaption figure footer h1 h2 h3 h4 h5 h6 " +
                "header li main nav ol p pre section summary table td th tr ul",
        )
    private val LINE_BREAK_TAGS = tags("br hr")
    private val SKIPPED_TAGS = tags("script style template noscript")

    // Python's html.parser reads these as raw text up to their closing tag.
    private val RAW_TEXT_TAGS = tags("script style")

    // Elements with no content, BeautifulSoup's empty-element tags, so text after them isn't inside them.
    private val VOID_TAGS =
        tags(
            "area base basefont bgsound br col command embed frame hr image img input keygen link menuitem meta param " +
                "source spacer track wbr",
        )

    private fun tags(names: String): Set<String> = names.split(" ").toSet()

    /**
     * A small HTML reader that walks the story's tags and text the way BeautifulSoup's html.parser
     * builds its tree: tags nest as written (nothing closes implicitly), a closing tag closes the
     * nearest open tag of its name, and stray closing tags are ignored. Each run of text belongs to
     * its nearest open block element.
     */
    private class LineReader(
        private val html: String,
    ) {
        private data class OpenTag(
            val name: String,
            val id: Int,
        )

        private val lines = mutableListOf<String>()
        private val current = StringBuilder()
        private var hasCurrent = false
        private var currentBlock: Int? = null
        private var pendingBreak = false
        private val open = mutableListOf<OpenTag>()
        private var nextId = 0

        fun read(): List<String> {
            var index = 0
            while (index < html.length) {
                val tagStart = html.indexOf('<', index)
                if (tagStart < 0) {
                    addText(html.substring(index))
                    break
                }
                if (tagStart > index) addText(html.substring(index, tagStart))
                index = readMarkup(tagStart)
            }
            if (hasCurrent) lines.add(current.toString())
            return lines
        }

        /** Reads the markup at [start], a '<', and returns where the text after it begins. */
        private fun readMarkup(start: Int): Int {
            val next = html.getOrNull(start + 1)
            return when {
                html.startsWith("<!--", start) -> skipPast("-->", start + 4)
                html.startsWith("<![CDATA[", start) -> skipPast("]]>", start + 9)
                next == '!' || next == '?' -> skipPast(">", start + 2)
                next == '/' && html.getOrNull(start + 2)?.isLetter() == true -> closeTag(start)
                next?.isLetter() == true -> openTag(start)
                else -> {
                    // A '<' that starts no tag is text.
                    addText("<")
                    start + 1
                }
            }
        }

        private fun openTag(start: Int): Int {
            val name = tagName(start + 1)
            val end = tagEnd(start)
            if (name in LINE_BREAK_TAGS) pendingBreak = true
            val selfClosing = end > start && html[end - 1] == '/'
            if (name in VOID_TAGS || selfClosing) return end + 1
            open.add(OpenTag(name, nextId++))
            if (name in RAW_TEXT_TAGS) {
                // Script and style content is never story text; their closing tag pops them.
                val close = html.indexOf("</$name", end + 1, ignoreCase = true)
                return if (close < 0) html.length else close
            }
            return end + 1
        }

        private fun closeTag(start: Int): Int {
            val name = tagName(start + 2)
            val opened = open.indexOfLast { it.name == name }
            if (opened >= 0) open.subList(opened, open.size).clear()
            return tagEnd(start) + 1
        }

        private fun tagName(from: Int): String {
            var end = from
            while (end < html.length && (html[end].isLetterOrDigit() || html[end] == '-' || html[end] == ':')) end++
            return html.substring(from, end).lowercase()
        }

        /** The '>' closing the tag at [start], skipping any inside quoted attribute values. */
        private fun tagEnd(start: Int): Int {
            var quote: Char? = null
            var index = start + 1
            while (index < html.length) {
                val char = html[index]
                when {
                    quote != null -> if (char == quote) quote = null
                    char == '>' -> return index
                    (char == '"' || char == '\'') && opensValue(index) -> quote = char
                }
                index++
            }
            return html.length - 1
        }

        // A quote right after = or a space opens an attribute value; one inside an unquoted value doesn't.
        private fun opensValue(index: Int): Boolean {
            val before = html.getOrNull(index - 1) ?: return false
            return before == '=' || before.isWhitespace()
        }

        private fun skipPast(
            terminator: String,
            from: Int,
        ): Int {
            val end = html.indexOf(terminator, from)
            return if (end < 0) html.length else end + terminator.length
        }

        private fun addText(raw: String) {
            if (open.any { it.name in SKIPPED_TAGS }) return
            val block = open.lastOrNull { it.name in BLOCK_TAGS }?.id
            if (hasCurrent && (pendingBreak || block != currentBlock)) {
                lines.add(current.toString())
                current.clear()
            }
            current.append(decodeEntities(raw))
            hasCurrent = true
            currentBlock = block
            pendingBreak = false
        }
    }

    private val ENTITY = Regex("&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});?")

    /**
     * Decodes character references and the named entities stories use. Others stay as written,
     * which only means a pattern containing that character previews no match there.
     */
    @JvmStatic
    fun decodeEntities(text: String): String {
        if ('&' !in text) return text
        return ENTITY.replace(text) { match ->
            val body = match.groupValues[1]
            val codePoint =
                when {
                    body.startsWith("#x") || body.startsWith("#X") -> body.substring(2).toIntOrNull(16)
                    body.startsWith("#") -> body.substring(1).toIntOrNull()
                    else -> NAMED_ENTITIES[body]
                }
            if (codePoint == null || codePoint == 0 || !Character.isValidCodePoint(codePoint)) {
                match.value
            } else {
                String(Character.toChars(codePoint))
            }
        }
    }

    // HTML 4's Latin-1 entities, which name the code points 160 to 255 in order.
    private val LATIN_1_ENTITIES =
        (
            "nbsp iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr deg plusmn " +
                "sup2 sup3 acute micro para middot cedil sup1 ordm raquo frac14 frac12 frac34 iquest Agrave " +
                "Aacute Acirc Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml " +
                "ETH Ntilde Ograve Oacute Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN " +
                "szlig agrave aacute acirc atilde auml aring aelig ccedil egrave eacute ecirc euml igrave iacute " +
                "icirc iuml eth ntilde ograve oacute ocirc otilde ouml divide oslash ugrave uacute ucirc uuml " +
                "yacute thorn yuml"
        ).split(" ")

    // The other named entities stories use, as name=code point.
    private val OTHER_ENTITIES =
        (
            "quot=34 amp=38 apos=39 lt=60 gt=62 OElig=338 oelig=339 Scaron=352 scaron=353 Yuml=376 fnof=402 circ=710 " +
                "tilde=732 ensp=8194 emsp=8195 thinsp=8201 zwnj=8204 zwj=8205 lrm=8206 rlm=8207 ndash=8211 mdash=8212 " +
                "lsquo=8216 rsquo=8217 sbquo=8218 ldquo=8220 rdquo=8221 bdquo=8222 dagger=8224 Dagger=8225 bull=8226 " +
                "hellip=8230 permil=8240 prime=8242 Prime=8243 lsaquo=8249 rsaquo=8250 euro=8364 trade=8482 larr=8592 " +
                "rarr=8594"
        ).split(" ")

    private val NAMED_ENTITIES: Map<String, Int> =
        LATIN_1_ENTITIES.withIndex().associate { (index, name) -> name to 160 + index } +
            OTHER_ENTITIES.associate { entry ->
                val (name, codePoint) = entry.split("=")
                name to codePoint.toInt()
            }
}
