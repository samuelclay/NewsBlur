package com.newsblur.organize.ai

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.NetworkClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import javax.inject.Inject

/**
 * ReorganizeApi.kt: the endpoints of apps/reorganize/views.py the Reorganize with AI tab calls, as the web's
 * assetmodel.js reorganize_* functions call them. Each answer is [ReorganizeAnswer.Done] for `code: 1`,
 * [ReorganizeAnswer.Refused] for `code: -1` with its reason, or [ReorganizeAnswer.Failed] when the request never got
 * an answer it could read.
 */
class ReorganizeApi
    @Inject
    constructor(
        private val client: NetworkClient,
    ) {
        // ReorganizeApi.kt: the Final preview names every site the reader follows, so status, locks and decisions ask
        // for it (`preview=1`, apps/reorganize/views.py _wants_preview) only while the review shows that view.
        suspend fun status(preview: Boolean = false): ReorganizeAnswer =
            request("/reorganize/status", previewParams(linkedMapOf(), preview), post = false)

        // ReorganizeApi.kt: every lock the app saves is "skip" (contract CHANGELOG), so "keep" always goes out empty.
        suspend fun saveLocks(
            skip: List<List<String>>,
            proposalId: String?,
            preview: Boolean = false,
        ): ReorganizeAnswer {
            val params = linkedMapOf("keep" to "[]", "skip" to pathsJson(skip))
            if (proposalId != null) params["proposal_id"] = proposalId
            return request("/reorganize/locks", previewParams(params, preview))
        }

        suspend fun propose(form: ProposeForm): ReorganizeAnswer =
            request(
                "/reorganize/propose",
                linkedMapOf(
                    "level" to form.level,
                    "find_dead" to form.findDead.toString(),
                    "find_sites" to form.findSites.toString(),
                    "site_amount" to form.siteAmount,
                    "max_folder_sites" to form.maxFolderSites.toString(),
                    "instructions" to form.instructions,
                ),
            )

        suspend fun decide(
            proposalId: String,
            actions: List<ReorganizeIntent>,
            preview: Boolean = false,
        ): ReorganizeAnswer {
            val list = JsonArray()
            actions.forEach { list.add(it.toJson()) }
            val params = linkedMapOf("proposal_id" to proposalId, "actions" to list.toString())
            // ReorganizeApi.kt: most intents flip a choice, so a retry after a lost answer would flip it back. They're
            // sent once, as reader_organizer_ai.js and ReorganizeViewModel.swift send them, and a failure reloads what
            // the server saved (ReorganizeViewModel.kt).
            return request("/reorganize/decisions", previewParams(params, preview), once = true)
        }

        suspend fun revise(
            proposalId: String,
            text: String,
        ): ReorganizeAnswer = request("/reorganize/revise", linkedMapOf("proposal_id" to proposalId, "request" to text))

        // ReorganizeApi.kt: an apply or undo rewrites every folder at once and is never sent twice, as assetmodel.js
        // sends it: a lost answer is found out from status instead.
        suspend fun apply(proposalId: String): ReorganizeAnswer =
            request("/reorganize/apply", linkedMapOf("proposal_id" to proposalId), once = true)

        suspend fun undo(proposalId: String): ReorganizeAnswer =
            request("/reorganize/undo", linkedMapOf("proposal_id" to proposalId), once = true)

        /** The organize growth prompt's "shown", "clicked" or "dismissed", counted for its rollout and never retried. */
        suspend fun promptEvent(event: String) {
            request("/reorganize/prompt", linkedMapOf("event" to event), once = true)
        }

        private fun previewParams(
            params: LinkedHashMap<String, String>,
            preview: Boolean,
        ): LinkedHashMap<String, String> {
            if (preview) params["preview"] = "1"
            return params
        }

        private suspend fun request(
            path: String,
            params: Map<String, String> = emptyMap(),
            post: Boolean = true,
            once: Boolean = false,
        ): ReorganizeAnswer {
            val values = ValueMultimap().apply { params.forEach { (key, value) -> put(key, value) } }
            val url = APIConstants.buildUrl(path)
            // ReorganizeApi.kt: NetworkClient reads the answer on the calling thread, so every request leaves the main one,
            // and the answer is parsed there too: a big account's review is megabytes and takes a while to read.
            return try {
                withContext(Dispatchers.IO) {
                    val response =
                        when {
                            !post -> client.get(url, values)
                            once -> client.postWithoutRetry(url, values, APPLY_TIMEOUT_SECONDS)
                            else -> client.post(url, values)
                        }
                    answer(response.responseBody)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ReorganizeAnswer.Failed
            }
        }

        private fun answer(body: String?): ReorganizeAnswer {
            if (body.isNullOrBlank()) return ReorganizeAnswer.Failed
            val json = runCatching { JsonParser.parseString(body).asJsonObject }.getOrNull() ?: return ReorganizeAnswer.Failed
            val code = json.get("code")?.takeIf { it.isJsonPrimitive }?.asInt
            return when {
                code == 1 -> ReorganizeAnswer.Done(json)
                code == -1 -> ReorganizeAnswer.Refused(json.get("reason")?.takeIf { it.isJsonPrimitive }?.asString, json)
                else -> ReorganizeAnswer.Failed
            }
        }

        private fun pathsJson(paths: List<List<String>>): String {
            val list = JsonArray()
            paths.forEach { path -> list.add(JsonArray().apply { path.forEach(::add) }) }
            return list.toString()
        }

        private companion object {
            const val APPLY_TIMEOUT_SECONDS = 60L
        }
    }

sealed interface ReorganizeAnswer {
    // ReorganizeApi.kt: an answer is read into its status and review where it is made, off the main thread.
    data class Done(
        val json: JsonObject,
    ) : ReorganizeAnswer {
        val status: ReorganizeStatus = ReorganizeStatus.parse(json)
        val review: Review? = reviewIn(json)
    }

    data class Refused(
        val reason: String?,
        val json: JsonObject,
    ) : ReorganizeAnswer {
        val review: Review? = reviewIn(json)
    }

    data object Failed : ReorganizeAnswer
}

/** The review a decisions or locks answer carries at its top level. */
private fun reviewIn(json: JsonObject): Review? = json.get("review")?.takeIf { it.isJsonObject }?.asJsonObject?.let(Review::parse)

/** The setup form, sent as POST /reorganize/propose's fields. `maxFolderSites` 0 is no limit. */
data class ProposeForm(
    val level: String = "reorganize",
    val findDead: Boolean = true,
    val findSites: Boolean = true,
    val siteAmount: String = "some",
    val maxFolderSites: Int = FOLDER_SIZE_FALLBACK,
    val instructions: String = "",
) {
    companion object {
        // ReorganizeApi.kt: the web's FOLDER_SIZE (reader_organizer_ai.js): 20 to 200 sites in steps of 10, then no limit.
        const val FOLDER_SIZE_MIN = 20
        const val FOLDER_SIZE_MAX = 200
        const val FOLDER_SIZE_STEP = 10
        const val FOLDER_SIZE_FALLBACK = 50
        const val INSTRUCTIONS_LIMIT = 4000
        val SITE_AMOUNTS = listOf("few", "some", "many")

        /** A proposal's folder size as the slider can show it, or the fallback (folder_size_from). */
        fun folderSizeFrom(value: Int?): Int {
            if (value == 0) return 0
            val onStop = value != null && value in FOLDER_SIZE_MIN..FOLDER_SIZE_MAX && (value - FOLDER_SIZE_MIN) % FOLDER_SIZE_STEP == 0
            return if (onStop) value!! else FOLDER_SIZE_FALLBACK
        }

        /** A failed run's settings, so trying again starts from what the reader asked for (prefill_form). */
        fun from(proposal: ReorganizeProposal): ProposeForm =
            ProposeForm(
                level = proposal.level ?: "reorganize",
                findDead = proposal.findDead,
                findSites = proposal.findSites,
                siteAmount = proposal.siteAmount?.takeIf { it in SITE_AMOUNTS } ?: "some",
                maxFolderSites = folderSizeFrom(proposal.maxFolderSites),
                instructions = proposal.instructions,
            )
    }
}
