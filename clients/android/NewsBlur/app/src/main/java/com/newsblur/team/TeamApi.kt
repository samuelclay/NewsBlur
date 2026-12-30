package com.newsblur.team

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.NetworkClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import javax.inject.Inject
import javax.inject.Singleton

/** TeamApi.kt: the team endpoints reading on a team calls (apps/team/urls.py). */
@Singleton
class TeamApi
    @Inject
    constructor(
        private val networkClient: NetworkClient,
    ) {
        /**
         * Puts back a bulk mark as read of team sites (POST /team/undo_mark_read, apps/team/views.py undo_mark_read):
         * {"code": 1, "restored_feed_ids": [...], "unchanged_feed_ids": [...]}, or {"code": -1, "reason", "message"}.
         * Returns what Undo says, TeamReadStatus.UndoResult.NoAnswer when no answer came.
         */
        suspend fun undoMarkRead(
            teamId: Long,
            undoId: Long,
        ): TeamReadStatus.UndoResult = withContext(Dispatchers.IO) { undo(teamId, undoId) }

        private suspend fun undo(
            teamId: Long,
            undoId: Long,
        ): TeamReadStatus.UndoResult {
            val values =
                ValueMultimap().apply {
                    put("team_id", teamId.toString())
                    put("undo_id", undoId.toString())
                }
            val response = networkClient.post(APIConstants.buildUrl(PATH_UNDO_MARK_READ), values)
            if (response.isError) return TeamReadStatus.undoResult(null, null, 0, 0)
            val answer =
                try {
                    JsonParser.parseString(response.responseBody) as? JsonObject
                } catch (e: com.google.gson.JsonParseException) {
                    null
                } ?: return TeamReadStatus.undoResult(null, null, 0, 0)
            val code = answer.get("code")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt
            val message = answer.get("message")?.takeIf { it.isJsonPrimitive }?.asString
            val restored = (answer.get("restored_feed_ids") as? JsonArray)?.size() ?: 0
            val unchanged = (answer.get("unchanged_feed_ids") as? JsonArray)?.size() ?: 0
            return TeamReadStatus.undoResult(code, message, restored, unchanged)
        }

        /**
         * One team folder request (TeamRequests.kt), off the main thread. Answers code 1 with the server's body, or the
         * refusal's reason and its own message ({"code": -1, "reason", "message"}), or no answer at all.
         */
        suspend fun send(request: TeamRequests.Request): Answer =
            withContext(Dispatchers.IO) {
                val values = ValueMultimap().apply { request.params.forEach { (key, value) -> put(key, value) } }
                val url = APIConstants.buildUrl(request.path)
                val upload = request.upload
                val response =
                    when {
                        !request.post -> networkClient.get(url, values)
                        upload != null -> networkClient.post(url, multipart(request.params, upload))
                        request.retry -> networkClient.post(url, values)
                        else -> networkClient.postWithoutRetry(url, values, ONCE_TIMEOUT_SECONDS)
                    }
                if (response.isError) return@withContext Answer(null, null, null, null, status = response.statusCode)
                val body =
                    try {
                        JsonParser.parseString(response.responseBody) as? JsonObject
                    } catch (e: com.google.gson.JsonParseException) {
                        null
                    } ?: return@withContext Answer(null, null, null, null)
                Answer(
                    code = body.get("code")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt,
                    reason = body.get("reason")?.takeIf { it.isJsonPrimitive }?.asString,
                    message = body.get("message")?.takeIf { it.isJsonPrimitive }?.asString,
                    body = body,
                )
            }

        // TeamApi.kt: the params and the file as a browser's form sends them (the web's upload_team_folder_icon). Sent
        // again after a lost answer, an icon's image sets the same icon, which changes nothing more.
        private fun multipart(
            params: List<Pair<String, String>>,
            upload: TeamRequests.Upload,
        ): MultipartBody =
            MultipartBody
                .Builder()
                .setType(MultipartBody.FORM)
                .apply { params.forEach { (key, value) -> addFormDataPart(key, value) } }
                .addFormDataPart(upload.field, upload.fileName, upload.bytes.toRequestBody(upload.mimeType.toMediaType()))
                .build()

        /** A team endpoint's answer: code null when none came. status is the HTTP status of one refused before any body, else 0. */
        data class Answer(
            val code: Int?,
            val reason: String?,
            val message: String?,
            val body: JsonObject?,
            val status: Int = 0,
        ) {
            val ok: Boolean get() = code != null && code >= 0
        }

        private companion object {
            const val PATH_UNDO_MARK_READ = "/team/undo_mark_read"

            // TeamApi.kt: how long a change sent once waits for its answer before it counts as no answer.
            const val ONCE_TIMEOUT_SECONDS = 30L
        }
    }
