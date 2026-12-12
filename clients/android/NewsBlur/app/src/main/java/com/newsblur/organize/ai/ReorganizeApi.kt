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
        suspend fun status(
            preview: Boolean = false,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer = request("/reorganize/status", scoped(previewParams(linkedMapOf(), preview), scope), post = false)

        // ReorganizeApi.kt: every lock the app saves on the reader's own folders is "skip" (contract CHANGELOG), so
        // "keep" goes out empty. On the team's folders [keep] is each of the team's "keep" locks still locked
        // (ReorganizeTeamLocks.split), since the server clears a list sent empty and they are every manager's.
        suspend fun saveLocks(
            skip: List<List<String>>,
            proposalId: String?,
            preview: Boolean = false,
            keep: List<List<String>> = emptyList(),
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer {
            val params = linkedMapOf("keep" to pathsJson(keep), "skip" to pathsJson(skip))
            if (proposalId != null) params["proposal_id"] = proposalId
            return request("/reorganize/locks", scoped(previewParams(params, preview), scope))
        }

        /** [setAside] is the team's ready proposal the reader agreed to set aside (team_proposals.py), sent only then. */
        suspend fun propose(
            form: ProposeForm,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
            setAside: String? = null,
        ): ReorganizeAnswer {
            val params =
                linkedMapOf(
                    "level" to form.level,
                    "find_dead" to form.findDead.toString(),
                    "find_sites" to form.findSites.toString(),
                    "site_amount" to form.siteAmount,
                    "max_folder_sites" to form.maxFolderSites.toString(),
                    "instructions" to form.instructions,
                )
            if (scope == ReorganizeScope.TEAM && setAside != null) params["set_aside"] = setAside
            return request("/reorganize/propose", scoped(params, scope))
        }

        suspend fun decide(
            proposalId: String,
            actions: List<ReorganizeIntent>,
            preview: Boolean = false,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer {
            val list = JsonArray()
            actions.forEach { list.add(it.toJson()) }
            val params = linkedMapOf("proposal_id" to proposalId, "actions" to list.toString())
            // ReorganizeApi.kt: most intents flip a choice, so a retry after a lost answer would flip it back. They're
            // sent once, as reader_organizer_ai.js and ReorganizeViewModel.swift send them, and a failure reloads what
            // the server saved (ReorganizeViewModel.kt).
            return request("/reorganize/decisions", scoped(previewParams(params, preview), scope), once = true)
        }

        suspend fun revise(
            proposalId: String,
            text: String,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer = request("/reorganize/revise", scoped(linkedMapOf("proposal_id" to proposalId, "request" to text), scope))

        // ReorganizeApi.kt: an apply or undo rewrites every folder at once and is never sent twice, as assetmodel.js
        // sends it: a lost answer is found out from status instead. The team's proposal is applied only with the
        // version of the choices the screen shows ([decisionsVersion], required there), and a reader's own with none.
        suspend fun apply(
            proposalId: String,
            decisionsVersion: Int? = null,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer {
            val params = linkedMapOf("proposal_id" to proposalId)
            if (decisionsVersion != null) params["decisions_version"] = decisionsVersion.toString()
            return request("/reorganize/apply", scoped(params, scope), once = true)
        }

        suspend fun undo(
            proposalId: String,
            scope: ReorganizeScope = ReorganizeScope.PERSONAL,
        ): ReorganizeAnswer = request("/reorganize/undo", scoped(linkedMapOf("proposal_id" to proposalId), scope), once = true)

        /** The organize growth prompt's "shown", "clicked" or "dismissed", counted for its rollout and never retried. */
        suspend fun promptEvent(event: String) {
            request("/reorganize/prompt", linkedMapOf("event" to event), once = true)
        }

        // ReorganizeApi.kt: on Team folders every request carries scope=team. The server reads it on status, locks and
        // propose, and finds the team's proposal by its id on the rest (apps/reorganize/views.py _asked_proposal), so
        // it changes nothing there. A reader's own requests carry no scope at all, as they always went.
        private fun scoped(
            params: LinkedHashMap<String, String>,
            scope: ReorganizeScope,
        ): LinkedHashMap<String, String> {
            if (scope == ReorganizeScope.TEAM) params["scope"] = ReorganizeScope.TEAM.param
            return params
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
