package com.newsblur.util

import android.content.res.Configuration
import android.text.TextUtils
import com.google.gson.Gson
import com.newsblur.design.ListenPalette
import com.newsblur.domain.Classifier
import com.newsblur.domain.Story
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CodingErrorAction

object StoryUtil {
    @JvmStatic
    fun truncateContent(value: String): String {
        val maxBytes = 1024 * 300 // 300 kbs
        val bytes = value.encodeToByteArray()
        if (bytes.size <= maxBytes) return value
        val byteBuffer = ByteBuffer.wrap(bytes, 0, maxBytes)
        val charBuffer = CharBuffer.allocate(maxBytes)
        val decoder = Charsets.UTF_8.newDecoder()
        decoder.onMalformedInput(CodingErrorAction.IGNORE)
        decoder.decode(byteBuffer, charBuffer, true)
        decoder.flush(charBuffer)
        return String(charBuffer.array(), 0, charBuffer.position())
    }

    fun getStoryHashes(stories: List<Story>): Set<String> = stories.map { it.storyHash }.toSet()

    fun getOldestStoryTimestamp(stories: List<Story>): Long = stories.minByOrNull { it.timestamp }?.timestamp ?: System.currentTimeMillis()

    fun getNewestStoryTimestamp(stories: MutableList<Story>): Long = stories.maxByOrNull { it.timestamp }?.timestamp ?: 0L

    @JvmStatic
    fun nullSafeJoin(
        delimiter: CharSequence,
        tokens: Array<Any?>?,
    ): String {
        if (tokens.isNullOrEmpty()) return ""
        return TextUtils.join(delimiter, tokens)
    }

    suspend fun buildMinimalHtml(
        storyHtml: String,
        fontCss: String,
        themeValue: PrefConstants.ThemeValue,
        nightMask: Int,
        enableHighlights: Boolean,
        classifier: Classifier? = null,
        interfaceRtl: Boolean = false,
        mediaLabels: Map<String, String> = emptyMap(),
        bodyClasses: String = "",
        leadImage: String? = null,
    ): String =
        withContext(Dispatchers.Default) {
            val sb = StringBuilder(8 * 1024)
            // StoryUtil.kt gives the page the interface direction (Arabic, Hebrew) and lets the story
            // itself take the direction of its own text, so an English story still reads left to right.
            sb.append(if (interfaceRtl) "<html dir=\"rtl\"><head>" else "<html><head>")
            sb.append(
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, maximum-scale=1, minimum-scale=1, user-scalable=0\"/>",
            )
            sb.append(fontCss)
            sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"reading.css\"/>")

            when (themeValue) {
                PrefConstants.ThemeValue.LIGHT -> sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"light_reading.css\"/>")
                PrefConstants.ThemeValue.SEPIA -> sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"sepia_reading.css\"/>")
                PrefConstants.ThemeValue.DARK -> sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"dark_reading.css\"/>")
                PrefConstants.ThemeValue.BLACK -> sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"black_reading.css\"/>")
                PrefConstants.ThemeValue.AUTO ->
                    when (nightMask) {
                        Configuration.UI_MODE_NIGHT_YES ->
                            sb.append(
                                "<link rel=\"stylesheet\" type=\"text/css\" href=\"dark_reading.css\"/>",
                            )
                        else -> sb.append("<link rel=\"stylesheet\" type=\"text/css\" href=\"light_reading.css\"/>")
                    }
            }

            // StoryUtil.kt styles Listen's follow-along highlight from ListenPalette.kt's theme colors.
            val highlightTheme =
                when {
                    themeValue != PrefConstants.ThemeValue.AUTO -> themeValue
                    nightMask == Configuration.UI_MODE_NIGHT_YES -> PrefConstants.ThemeValue.DARK
                    else -> PrefConstants.ThemeValue.LIGHT
                }
            sb.append("<style>").append(ListenPalette.highlightCss(highlightTheme)).append("</style>")
            // StoryUtil.kt styles storyMedia.js's audio card the same way.
            sb.append("<style>").append(ListenPalette.mediaCardCss(highlightTheme)).append("</style>")
            // StoryUtil.kt names the Story style choices on the body (NB-sd-lede-on) for reading.css.
            sb.append("</head><body class=\"").append(bodyClasses).append("\"")
            // StoryUtil.kt names the story's lead image, so storyDetailView.js can mark the story's own copy of
            // it and reading.css can leave that copy out while the header draws the image (ReadingStoryHeader.kt).
            if (!leadImage.isNullOrEmpty()) {
                sb.append(" data-nb-lead=\"").append(leadImage.replace("&", "&amp;").replace("\"", "&quot;").replace("<", "&lt;").replace(">", "&gt;")).append("\"")
            }
            sb.append("><div class=\"NB-story\" dir=\"auto\">")
            sb.append(storyHtml)
            sb.append("<script src=\"mark.min.js\"></script>")
            if (enableHighlights) {
                sb.append("<script src=\"storyHighlights.js\"></script>")
            }
            sb.append("<script src=\"classifierHighlights.js\"></script>")
            if (classifier != null && classifier.hasStoryTextHighlights()) {
                sb.append("<script>document.addEventListener('DOMContentLoaded',function(){NB_applyClassifiers(")
                sb.append(classifierToJson(classifier))
                sb.append(");});</script>")
            }
            sb.append("<script type=\"text/javascript\" src=\"storyDetailView.js\"></script>")
            sb.append("<script type=\"text/javascript\" src=\"listenFollowAlong.js\"></script>")
            // storyMedia.js labels its audio cards in the interface language, from strings.xml. Gson escapes < and >,
            // so a label can't close the script.
            sb.append("<script>window.NB_media_labels=").append(Gson().toJson(mediaLabels)).append(";</script>")
            sb.append("<script type=\"text/javascript\" src=\"storyMedia.js\"></script>")
            sb.append("</div></body></html>")
            sb.toString()
        }

    fun classifierToJson(classifier: Classifier): String {
        val payload = linkedMapOf<String, Map<String, Int>>()

        fun putMap(name: String, map: Map<String, Int>) {
            if (map.isEmpty()) return
            payload[name] = LinkedHashMap(map)
        }

        putMap("texts", classifier.texts)
        putMap("text_regex", classifier.textRegex)

        // Android story body highlighting should match the web reader: only text classifiers apply
        // inside story content. Title, author, URL, and tag classifiers are shown elsewhere.
        return Gson().toJson(payload)
    }
}
