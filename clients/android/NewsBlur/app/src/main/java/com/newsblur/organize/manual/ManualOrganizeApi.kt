package com.newsblur.organize.manual

import com.google.gson.JsonArray
import com.google.gson.JsonParser
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.NetworkClient
import java.io.IOException
import javax.inject.Inject

/**
 * ManualOrganizeApi.kt: the two endpoints the Manually Organize tab calls, as media/js/newsblur/common/assetmodel.js's
 * move_feeds_by_folder and delete_feeds_by_folder do (apps/reader/views.py). Both answer with the reader's folders
 * as they are after the change, which the tab shows straight away. Neither is retried: a repeated delete would take
 * a site out of a second folder.
 */
class ManualOrganizeApi
    @Inject
    constructor(
        private val client: NetworkClient,
    ) {
        suspend fun move(
            feedsByFolder: List<Placement>,
            toFolder: List<String>,
            newFolder: String?,
        ): OrganizerFolder {
            val values =
                ValueMultimap().apply {
                    put("feeds_by_folder", feedsByFolderJson(feedsByFolder))
                    // ManualOrganizeApi.kt: the web's folder picker values are "river:<folder name>", "river:" for the top level.
                    put("to_folder", "river:" + toFolder.lastOrNull().orEmpty())
                    if (!newFolder.isNullOrBlank()) put("new_folder", newFolder.trim())
                }
            return post("/reader/move_feeds_by_folder_to_folder", values)
        }

        suspend fun delete(feedsByFolder: List<Placement>): OrganizerFolder {
            val values = ValueMultimap().apply { put("feeds_by_folder", feedsByFolderJson(feedsByFolder)) }
            return post("/reader/delete_feeds_by_folder", values)
        }

        private suspend fun post(
            path: String,
            values: ValueMultimap,
        ): OrganizerFolder {
            val response = client.postWithoutRetry(APIConstants.buildUrl(path), values, READ_TIMEOUT_SECONDS)
            val body = response.responseBody
            if (response.isError || body.isNullOrBlank()) throw ManualOrganizeException()
            val json = runCatching { JsonParser.parseString(body).asJsonObject }.getOrNull() ?: throw ManualOrganizeException()
            val code = json.get("code")?.takeIf { it.isJsonPrimitive }?.asInt ?: 0
            val folders = json.get("folders")?.takeIf { it.isJsonArray }?.asJsonArray
            if (code <= 0 || folders == null) throw ManualOrganizeException()
            return organizerFolderFromServer(folders)
        }

        private companion object {
            // ManualOrganizeApi.kt: both endpoints also email the reader an OPML backup before they answer.
            const val READ_TIMEOUT_SECONDS = 60L
        }
    }

class ManualOrganizeException : IOException()

/** ManualOrganizeApi.kt: feeds_by_folder as the web sends it, [[feed_id, "folder name"], ...]. */
internal fun feedsByFolderJson(feedsByFolder: List<Placement>): String {
    val pairs = JsonArray()
    feedsByFolder.forEach { placement ->
        val pair = JsonArray()
        val numericId = placement.siteId.toLongOrNull()
        if (numericId != null) pair.add(numericId) else pair.add(placement.siteId)
        pair.add(placement.folderName)
        pairs.add(pair)
    }
    return pairs.toString()
}

/**
 * ManualOrganizeApi.kt: the server's nested folders, a list of feed ids and {"folder name": [...]} objects, as a
 * tree. A feed listed twice in one folder shows once.
 */
internal fun organizerFolderFromServer(
    items: JsonArray,
    path: List<String> = emptyList(),
): OrganizerFolder {
    val siteIds = mutableListOf<String>()
    val folders = mutableListOf<OrganizerFolder>()
    items.forEach { item ->
        when {
            item.isJsonPrimitive -> siteIds += item.asString
            item.isJsonObject ->
                item.asJsonObject.entrySet().forEach { (name, children) ->
                    if (children.isJsonArray) folders += organizerFolderFromServer(children.asJsonArray, path + name)
                }
        }
    }
    return OrganizerFolder(path, siteIds.distinct(), folders)
}
