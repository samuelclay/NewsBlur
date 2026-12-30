package com.newsblur.util

import com.google.gson.JsonParser
import com.google.gson.TypeAdapter
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonWriter

/**
 * RawJsonText.kt: a field kept as the JSON text the server sent, whatever its shape, for a value read later by rules
 * of its own (domain/Feed.java team_notifications and notification_own, read by team/TeamNotifyYours.kt). A JSON null
 * reads as null, and no shape the server sends can fail the feed list.
 */
class RawJsonText : TypeAdapter<String>() {
    override fun write(
        out: JsonWriter,
        value: String?,
    ) {
        if (value == null) out.nullValue() else out.jsonValue(value)
    }

    override fun read(reader: JsonReader): String? {
        val element = JsonParser.parseReader(reader)
        return if (element.isJsonNull) null else element.toString()
    }
}
