package com.newsblur.relevance

import android.content.Context
import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.StyleSpan
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import java.text.NumberFormat

/**
 * RelevanceText.kt: a sentence of "Why it's here" and "What relevance has learned" as data: a string or plural resource
 * and its arguments in order (%1$s, %2$s...), as the web's relevance_why.js sentence keeps a message and its values. An
 * argument is a value the server sent (a title, a username, a trained word), words of the app's own, a count, a share
 * or another sentence, such as "the title phrase %1$s" inside "Your training likes %1$s.". The rules
 * (RelevanceWhy.kt, RelevanceLearned.kt) build these without a Context, so unit tests read them; text() writes one out
 * in the reader's language, with the values named bold set in bold.
 */
object RelevanceText {
    sealed interface Part {
        data class Text(
            val value: String,
            val bold: Boolean = false,
        ) : Part

        data class Res(
            @StringRes val id: Int,
            val bold: Boolean = false,
        ) : Part

        data class Number(
            val value: Int,
        ) : Part

        /** A share of a whole, such as 40%, written the way the reader's language writes it. */
        data class Percent(
            val fraction: Double,
        ) : Part

        data class Nested(
            val phrase: Phrase,
            val bold: Boolean = false,
        ) : Part
    }

    data class Phrase(
        @StringRes val text: Int = 0,
        @PluralsRes val plural: Int = 0,
        val quantity: Int = 0,
        val args: List<Part> = emptyList(),
    )

    fun of(
        @StringRes text: Int,
        vararg args: Part,
    ) = Phrase(text = text, args = args.toList())

    fun plural(
        @PluralsRes plural: Int,
        quantity: Int,
        vararg args: Part,
    ) = Phrase(plural = plural, quantity = quantity, args = args.toList())

    /** The sentence in the reader's language, each value named bold set in bold. */
    fun text(
        context: Context,
        phrase: Phrase,
    ): CharSequence {
        val values =
            phrase.args.map { part ->
                when (part) {
                    is Part.Text -> part.value to part.bold
                    is Part.Res -> context.getString(part.id) to part.bold
                    is Part.Number -> NumberFormat.getIntegerInstance().format(part.value) to false
                    is Part.Percent -> NumberFormat.getPercentInstance().format(part.fraction) to false
                    is Part.Nested -> text(context, part.phrase) to part.bold
                }
            }
        val markers = values.indices.map { "\u0001$it\u0002" }
        val template =
            if (phrase.plural != 0) {
                context.resources.getQuantityString(phrase.plural, phrase.quantity, *markers.toTypedArray())
            } else {
                context.getString(phrase.text, *markers.toTypedArray())
            }
        val out = SpannableStringBuilder(template)
        markers.forEachIndexed { index, marker ->
            val (value, bold) = values[index]
            var start = out.indexOf(marker)
            while (start >= 0) {
                out.replace(start, start + marker.length, value)
                if (bold) out.setSpan(StyleSpan(Typeface.BOLD), start, start + value.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                start = out.indexOf(marker, start + value.length)
            }
        }
        return out
    }
}
