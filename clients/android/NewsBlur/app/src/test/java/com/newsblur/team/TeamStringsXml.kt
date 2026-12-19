package com.newsblur.team

import com.newsblur.R
import org.w3c.dom.Element
import java.io.File
import java.util.Locale
import javax.xml.parsers.DocumentBuilderFactory

// TeamStringsXml.kt: the app's English strings, read from res/values/strings.xml, so a test can say a team sentence as
// a reader sees it: TeamActivityText.kt and TeamDialogRules.kt name resources, and Android's own Resources aren't there
// in a unit test.
object TeamStringsXml {
    private val document by lazy {
        val file =
            listOf("src/main/res/values/strings.xml", "app/src/main/res/values/strings.xml")
                .map(::File)
                .first { it.exists() }
        DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file)
    }

    private val strings: Map<String, String> by lazy {
        val nodes = document.getElementsByTagName("string")
        (0 until nodes.length).associate { index ->
            val element = nodes.item(index) as Element
            element.getAttribute("name") to unescape(element.textContent)
        }
    }

    private val plurals: Map<String, Map<String, String>> by lazy {
        val nodes = document.getElementsByTagName("plurals")
        (0 until nodes.length).associate { index ->
            val element = nodes.item(index) as Element
            val items = element.getElementsByTagName("item")
            element.getAttribute("name") to
                (0 until items.length).associate { item ->
                    val each = items.item(item) as Element
                    each.getAttribute("quantity") to unescape(each.textContent)
                }
        }
    }

    private fun unescape(text: String): String =
        text.replace("\\'", "'").replace("\\\"", "\"").replace("\\n", "\n").replace("\\?", "?")

    private fun name(
        type: Class<*>,
        id: Int,
    ): String = type.fields.first { it.getInt(null) == id }.name

    fun string(
        id: Int,
        vararg args: Any,
    ): String = String.format(Locale.US, strings.getValue(name(R.string::class.java, id)), *args)

    fun plural(
        id: Int,
        quantity: Int,
        vararg args: Any,
    ): String {
        val forms = plurals.getValue(name(R.plurals::class.java, id))
        return String.format(Locale.US, forms[if (quantity == 1) "one" else "other"] ?: forms.getValue("other"), *args)
    }

    /** Names joined as English joins a list, which ListFormatter does on a device. */
    fun names(names: List<String>): String =
        when (names.size) {
            0 -> ""
            1 -> names[0]
            2 -> "${names[0]} and ${names[1]}"
            else -> names.dropLast(1).joinToString(", ") + ", and " + names.last()
        }

    /**
     * A sentence of TeamActivityText.kt and the sentences that follow it, its arguments filled as TeamSheetViews.kt
     * fills them, without the bold. Counts listed as units are joined as English lists units, with commas only.
     */
    fun sentence(sentence: TeamActivityText.Sentence): String {
        val args = sentence.args.map(::value)
        val own =
            if (sentence.plural != 0) {
                plural(sentence.plural, sentence.quantity, *args.toTypedArray())
            } else {
                string(sentence.text, *args.toTypedArray())
            }
        val said = if (sentence.ended) string(R.string.team_activity_sentence_ended, own) else own
        return (listOf(said) + sentence.following.map(::sentence)).joinToString(" ")
    }

    private fun value(arg: TeamActivityText.Arg): String =
        when (arg) {
            is TeamActivityText.Arg.Text -> arg.value
            is TeamActivityText.Arg.Res -> string(arg.id)
            is TeamActivityText.Arg.Plural -> plural(arg.id, arg.quantity, arg.quantity)
            is TeamActivityText.Arg.Number -> arg.value.toString()
            is TeamActivityText.Arg.Names -> names(arg.names)
            is TeamActivityText.Arg.Units -> arg.counts.joinToString(", ") { plural(it.id, it.quantity, it.quantity) }
            // TeamStringsXml.kt: a month and its day as English writes them, in the zone the test runs in.
            is TeamActivityText.Arg.Day -> java.text.SimpleDateFormat("MMMM d", Locale.US).format(java.util.Date(arg.millis))
            is TeamActivityText.Arg.Joined -> names(arg.items.map(::value))
            is TeamActivityText.Arg.Said -> sentence(arg.sentence)
        }
}
