package com.newsblur.organize.ai

import android.os.CancellationSignal
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonObject
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.di.IconLoader
import com.newsblur.domain.Feed
import com.newsblur.network.NewsBlurSocketClient
import com.newsblur.organize.OrganizePromptGate
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.ImageLoader
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Duration
import java.time.Instant
import javax.inject.Inject

enum class ReorganizeScreen { SETUP, PROGRESS, REVIEW, CONFIRM, APPLIED }

enum class ReorganizeStep { SETUP, REVIEW, APPLY }

/** The revise box's error: its code, and for a refusal what it said about when the next revision can be made. */
data class ReviseError(
    val code: String,
    val nextDate: String? = null,
    val limit: Int? = null,
    val failed: Boolean = false,
)

/** A line above the screen: why an apply or undo was refused or failed, or that the folders were restored. */
data class ReorganizeNotice(
    val code: String?,
    val done: Boolean,
)

data class ReorganizeState(
    val loaded: Boolean = false,
    val loadFailed: Boolean = false,
    val loading: Boolean = false,
    val limits: ReorganizeLimits? = null,
    val setup: ReorganizeSetup? = null,
    val proposal: ReorganizeProposal? = null,
    val review: Review? = null,
    val overlay: ReviewOverlay = ReviewOverlay(),
    val form: ProposeForm = ProposeForm(),
    val proposing: Boolean = false,
    val revising: Boolean = false,
    val applying: Boolean = false,
    val undoing: Boolean = false,
    val revisitingSetup: Boolean = false,
    val confirming: Boolean = false,
    val askingUndo: Boolean = false,
    val showingSkipped: Boolean = false,
    val errorCode: String? = null,
    val reviewError: String? = null,
    val reviseError: ReviseError? = null,
    val reviseText: String = "",
    val notice: ReorganizeNotice? = null,
    val view: String = "folders",
    val filter: String = "all",
    val liveProgress: ProposalProgress? = null,
    val favicons: Map<Int, String> = emptyMap(),
) {
    /** Which screen shows, as the web's current_screen picks it. */
    val screen: ReorganizeScreen
        get() {
            val status = proposal?.status
            return when {
                status == "working" -> ReorganizeScreen.PROGRESS
                status == "ready" && !revisitingSetup -> if (confirming) ReorganizeScreen.CONFIRM else ReorganizeScreen.REVIEW
                (status == "applying" || status == "applied") && !revisitingSetup -> ReorganizeScreen.APPLIED
                else -> ReorganizeScreen.SETUP
            }
        }

    val currentStep: ReorganizeStep
        get() =
            when (screen) {
                ReorganizeScreen.SETUP, ReorganizeScreen.PROGRESS -> ReorganizeStep.SETUP
                ReorganizeScreen.REVIEW -> ReorganizeStep.REVIEW
                else -> ReorganizeStep.APPLY
            }

    /** A ready proposal can be set aside to start again, and returned to from setup; so can an applied one (can_visit_step). */
    fun canVisit(step: ReorganizeStep): Boolean {
        if (applying || undoing) return false
        val ready = proposal?.status == "ready"
        val applied = proposal?.status == "applied"
        return when (step) {
            ReorganizeStep.SETUP ->
                (ready && (screen == ReorganizeScreen.REVIEW || screen == ReorganizeScreen.CONFIRM)) ||
                    (applied && screen == ReorganizeScreen.APPLIED)
            ReorganizeStep.REVIEW -> ready && (screen == ReorganizeScreen.SETUP || screen == ReorganizeScreen.CONFIRM)
            ReorganizeStep.APPLY -> applied && screen == ReorganizeScreen.SETUP
        }
    }

    /** The setup screen's error: the last refusal, or why the latest run failed (setup_error_code). */
    val setupErrorCode: String?
        get() = errorCode ?: if (proposal?.status == "failed") proposal.error ?: "run_failed" else null

    val progress: ProposalProgress?
        get() {
            val polled = proposal?.progress ?: return liveProgress
            val live = liveProgress ?: return polled
            return if (live.done >= polled.done) live else polled
        }

    /** The setup rows as drawn: the server's locks with the reader's taps still on their way. */
    val setupFolders: List<SetupFolder>
        get() = setup?.folders.orEmpty().map { it.copy(lock = overlay.setupLock(it)) }
}

sealed interface ReorganizeEvent {
    /** An apply, an undo or a lock change changed the reader's folders: the feed list syncs again. */
    data object FoldersChanged : ReorganizeEvent
}

/**
 * ReorganizeViewModel.kt: the Reorganize with AI tab, as reader_organizer_ai.js runs the web dialog's tab. It loads the
 * status, follows a run by the socket's reorganize:* events and a poll every four seconds, sends the reader's taps
 * as intents one request at a time (ReorganizeQueue), and holds the screen's own state: the form, the view and filter,
 * the revise box and the apply and undo questions. Everything the review says comes from the server.
 */
@HiltViewModel
class ReorganizeViewModel
    @Inject
    constructor(
        private val api: ReorganizeApi,
        private val socketClient: NewsBlurSocketClient,
        private val prefsRepo: PrefsRepo,
        private val dbHelper: BlurDatabaseHelper,
        @param:IconLoader val iconLoader: ImageLoader,
    ) : ViewModel() {
        private val mutable = MutableStateFlow(ReorganizeState())
        val state: StateFlow<ReorganizeState> = mutable.asStateFlow()

        private val events = Channel<ReorganizeEvent>(Channel.BUFFERED)
        val eventFlow = events.receiveAsFlow()

        private val queue = ReorganizeQueue()
        private val queueIdle = MutableStateFlow(true)
        private var saveFailures = 0
        private var pumpJob: Job? = null
        private var pollJob: Job? = null
        private var loadJob: Job? = null
        private var reviewFor: String? = null
        private var started = false

        /** Opens the tab: the status loads and the socket's events for the run on screen are followed. */
        fun start() {
            if (started) return
            started = true
            // ReorganizeViewModel.kt: opening the tab makes the organize growth prompt moot (the server saves that on
            // status), so this device stops offering it before its next sync says so.
            OrganizePromptGate.moot(prefsRepo)
            prefsRepo.getUserName()?.let { socketClient.connect(username = it) }
            EVENTS.forEach { event -> socketClient.subscribe(event) { data -> handleEvent(event, data) } }
            loadFavicons()
            load()
        }

        override fun onCleared() {
            EVENTS.forEach(socketClient::unsubscribe)
            pollJob?.cancel()
            super.onCleared()
        }

        /** The reader's own sites' favicons, which the review draws beside each site, from the app's database. */
        fun loadFavicons() {
            viewModelScope.launch {
                val favicons =
                    withContext(Dispatchers.IO) {
                        runCatching {
                            val icons = HashMap<Int, String>()
                            dbHelper.getFeedsCursor(CancellationSignal()).use { cursor ->
                                while (cursor.moveToNext()) {
                                    val feed = Feed.fromCursor(cursor)
                                    val id = feed.feedId?.toIntOrNull() ?: continue
                                    feed.faviconUrl?.takeIf { it.isNotBlank() }?.let { icons[id] = it }
                                }
                            }
                            icons
                        }.getOrDefault(emptyMap())
                    }
                mutable.update { it.copy(favicons = favicons) }
            }
        }

        // ===========
        // = Loading =
        // ===========

        /** Loads the status. Until the tab has a screen, a load shows its own screen; later ones a quiet spinner. */
        fun load(quiet: Boolean = false) {
            loadJob?.cancel()
            if (state.value.loaded && !quiet) mutable.update { it.copy(loading = true) }
            if (!state.value.loaded) mutable.update { it.copy(loadFailed = false) }
            loadJob =
                viewModelScope.launch {
                    val answer = api.status(wantsPreview)
                    mutable.update { it.copy(loading = false) }
                    if (answer is ReorganizeAnswer.Done) {
                        update(answer.json)
                    } else if (!state.value.loaded) {
                        mutable.update { it.copy(loadFailed = true) }
                    } else {
                        updatePolling()
                    }
                }
        }

        /** Takes the answer of status, locks, propose, revise, apply or undo, using whatever it carries. */
        private fun update(json: JsonObject) {
            val status = ReorganizeStatus.parse(json)
            mutable.update { current ->
                var next = current.copy(loaded = true, loadFailed = false)
                if (status.limits != null) next = next.copy(limits = status.limits)
                if (status.setup != null && queue.idle) next = next.copy(setup = status.setup)
                if (status.hasProposal) next = withProposal(next, status.proposal)
                next
            }
            updatePolling()
        }

        private fun withProposal(
            current: ReorganizeState,
            proposal: ReorganizeProposal?,
        ): ReorganizeState {
            val previous = current.proposal
            var next = current
            val changed = previous == null || proposal == null || previous.id != proposal.id || previous.status != proposal.status
            if (changed) {
                next = next.copy(revisitingSetup = false, confirming = false, askingUndo = false, showingSkipped = false)
                if (proposal?.status == "failed") {
                    next = next.copy(form = ProposeForm.from(proposal))
                } else if (previous == null && proposal != null && proposal.maxFolderSites != null) {
                    // ReorganizeViewModel.kt: a folder's size is a standing preference, so the form opens on the last one used.
                    next = next.copy(form = next.form.copy(maxFolderSites = ProposeForm.folderSizeFrom(proposal.maxFolderSites)))
                }
                // A revision that fails leaves the proposal it revised as the current one, so its error goes beside the
                // revise box, with the reason the proposal names for its latest failed revision.
                if (previous?.revises != null && previous.status == "working" && proposal != null &&
                    proposal.id == previous.revises && proposal.status == "ready"
                ) {
                    val failed = proposal.failedRevision
                    val code = if (failed?.id == previous.id) failed?.error else null
                    next = next.copy(reviseError = ReviseError(code ?: current.errorCode ?: "run_failed", failed = true), errorCode = null)
                }
            }
            if (previous?.id != proposal?.id) next = next.copy(liveProgress = null)
            if (proposal?.status == "ready" && reviewFor != proposal.id) {
                reviewFor = proposal.id
                queue.reset()
                next = next.copy(view = "folders", filter = "all", reviewError = null, overlay = ReviewOverlay())
                if (proposal.revises != null) next = next.copy(reviseText = "")
                next = restoreFailedRevision(next, proposal)
            }
            val review =
                when {
                    proposal?.status != "ready" -> null
                    // Decisions still on their way: the screen keeps what it shows until their answer is drawn.
                    !queue.idle && current.review != null && previous?.id == proposal.id -> current.review
                    else -> proposal.review
                }
            return next.copy(proposal = proposal, review = review)
        }

        /** A reopened tab says why the last revision failed, with its request back in the box, while that's recent. */
        private fun restoreFailedRevision(
            current: ReorganizeState,
            proposal: ReorganizeProposal,
        ): ReorganizeState {
            val failed = proposal.failedRevision ?: return current
            val finished = runCatching { Instant.parse(failed.finishedDate) }.getOrNull() ?: return current
            if (Duration.between(finished, Instant.now()).toMinutes() > RECENT_FAILURE_MINUTES) return current
            var next = current
            if (next.reviseError == null) next = next.copy(reviseError = ReviseError(failed.error ?: "run_failed", failed = true))
            if (next.reviseText.isBlank()) next = next.copy(reviseText = failed.request.orEmpty())
            return next
        }

        private fun updatePolling() {
            if (state.value.proposal?.status == "working") {
                if (pollJob?.isActive == true) return
                pollJob =
                    viewModelScope.launch {
                        delay(POLL_INTERVAL_MS)
                        load(quiet = true)
                    }
            } else {
                pollJob?.cancel()
            }
        }

        // ReorganizeViewModel.kt: events for any proposal but the one on screen are ignored (handle_event).
        private fun handleEvent(
            event: String,
            data: Any?,
        ) {
            val payload = data as? Map<*, *> ?: return
            val proposal = state.value.proposal ?: return
            if (payload["proposal_id"]?.toString() != proposal.id) return
            when (event) {
                EVENT_PROGRESS -> {
                    val done = (payload["done"] as? Number)?.toInt() ?: return
                    val total = (payload["total"] as? Number)?.toInt() ?: 0
                    val incoming = ProposalProgress(payload["step"]?.toString(), done, total)
                    mutable.update {
                        val live = it.liveProgress
                        if (live == null || incoming.done >= live.done) it.copy(liveProgress = incoming) else it
                    }
                }
                EVENT_READY -> load()
                EVENT_ERROR -> {
                    mutable.update { it.copy(errorCode = payload["code"]?.toString() ?: "run_failed") }
                    load()
                }
            }
        }

        // =========
        // = Steps =
        // =========

        fun visitStep(step: ReorganizeStep) {
            if (!state.value.canVisit(step)) return
            mutable.update { it.copy(revisitingSetup = step == ReorganizeStep.SETUP, confirming = false, askingUndo = false, notice = null) }
        }

        // =========
        // = Setup =
        // =========

        fun setForm(form: ProposeForm) {
            mutable.update { it.copy(form = form.copy(instructions = form.instructions.take(ProposeForm.INSTRUCTIONS_LIMIT))) }
        }

        fun propose() {
            val current = state.value
            if (current.proposing || proposeRefusal(current) != null) return
            mutable.update { it.copy(proposing = true, errorCode = null, notice = null) }
            viewModelScope.launch {
                val answer = api.propose(state.value.form)
                mutable.update { it.copy(proposing = false) }
                when (answer) {
                    is ReorganizeAnswer.Done -> update(answer.json)
                    is ReorganizeAnswer.Refused -> {
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        if (answer.reason == "already_running") {
                            load()
                        } else {
                            // A refusal the fresh limits already explain, like this month's proposal being used, shows once.
                            val explained = proposeRefusal(state.value) != null
                            mutable.update { it.copy(errorCode = if (explained) null else answer.reason ?: "request_failed") }
                        }
                    }
                    ReorganizeAnswer.Failed -> mutable.update { it.copy(errorCode = "request_failed") }
                }
            }
        }

        /** Whether a proposal can't be started now; the sentence is ReorganizeText.proposeRefusal's. */
        private fun proposeRefusal(current: ReorganizeState): UiText? =
            ReorganizeText.proposeRefusal(current.limits, current.setup?.sitesSent ?: 0, current.limits?.nextDate)

        /** The setup list's lock on a folder, flipped. Locking a folder drops the locks inside it, which its own covers. */
        fun toggleSetupLock(folder: SetupFolder) {
            if (folder.lock == "inherited") return
            toggleLock(folder.path, folder.lock != "own")
        }

        fun toggleCardLock(card: ReviewCard) {
            val path = folderIdPath(card.folderId)?.takeIf { it.isNotEmpty() } ?: return
            if (card.lockTool != "toggle") return
            toggleLock(path, !state.value.overlay.cardLocked(card))
        }

        private fun toggleLock(
            path: List<String>,
            lock: Boolean,
        ) {
            val own = state.value.setupFolders.filter { it.lock == "own" }.map { it.path }
            val skip =
                own.filter { locked ->
                    val inside = locked.size >= path.size && locked.subList(0, path.size) == path
                    if (lock) !inside else locked != path
                } + if (lock) listOf(path) else emptyList()
            queue.saveLocks(skip, ReviewOverlay.LOCK + folderPathId(path) to ReviewOverlay.on(lock))
            publishQueue()
            pump()
        }

        // ==========
        // = Review =
        // ==========

        fun setView(view: String) {
            mutable.update {
                // ReorganizeViewModel.kt: In two folders is a filter of By folder and All moves only (set_review_view).
                val filter = if (it.filter == "both" && view != "preview") "all" else it.filter
                it.copy(view = view, filter = filter)
            }
            fetchPreview()
        }

        /** Whether requests that answer with a review ask for its Final preview: only while that view is showing. */
        private val wantsPreview: Boolean get() = state.value.view == "preview"

        /**
         * Brings the Final preview when the view shows it and the review on hand came without one. It waits for the
         * queue: the next decision it sends asks for the preview anyway, and a status read beside it could be older.
         */
        private fun fetchPreview() {
            val review = state.value.review ?: return
            if (!wantsPreview || review.hasPreview || !queue.idle || loadJob?.isActive == true) return
            load()
        }

        fun setFilter(filter: String) {
            mutable.update { it.copy(filter = filter) }
        }

        fun toggleMove(move: ReviewMove) = tap(ReorganizeIntent.toggleMove(move.id), ReviewOverlay.MOVE + move.id to ReviewOverlay.on(!state.value.overlay.moveTurnedDown(move)))

        fun route(
            move: ReviewMove,
            value: String,
        ) {
            if (state.value.overlay.route(move) == value) return
            tap(ReorganizeIntent.route(move.id, value), ReviewOverlay.ROUTE + move.id to value)
        }

        fun chooseFolder(
            move: ReviewMove,
            option: ChooserOption,
        ) = tap(ReorganizeIntent.chooseFolder(move.id, option.key), ReviewOverlay.CHOOSE + move.id to option.folderId)

        fun toggleOp(op: ReviewOp) = tap(ReorganizeIntent.toggleOp(op.id), ReviewOverlay.OP + op.id to ReviewOverlay.on(!state.value.overlay.opApproved(op)))

        fun dead(
            dead: ReviewDead,
            action: String,
        ) {
            if (state.value.overlay.deadAction(dead) == action) return
            tap(ReorganizeIntent.dead(dead.id, action), ReviewOverlay.DEAD + dead.id to action)
        }

        fun deadGroup(
            group: DeadGroup,
            action: String,
        ) {
            if (state.value.overlay.deadGroupPressed(group) == action) return
            tap(ReorganizeIntent.deadGroup(group.group, action), ReviewOverlay.DEAD_GROUP + group.group to action)
        }

        fun toggleAdd(add: ReviewAdd) = tap(ReorganizeIntent.toggleAdd(add.id), ReviewOverlay.ADD + add.id to ReviewOverlay.on(!state.value.overlay.addRejected(add)))

        fun toggleIcon(icon: ReviewIcon) {
            val skipped = state.value.overlay.iconState(icon) == "skipped"
            tap(ReorganizeIntent.toggleIcon(icon.id), ReviewOverlay.ICON + icon.id to if (skipped) "new" else "skipped")
        }

        fun bulk(
            card: ReviewCard,
            choice: String,
        ) = tap(
            ReorganizeIntent.bulk(card.folderId, choice, state.value.filter),
            ReviewOverlay.BULK + card.folderId + ":" + choice to ReviewOverlay.ON,
        )

        fun previewChange(site: PreviewSite) {
            val change = site.change ?: return
            val declined = state.value.overlay.previewDeclined(site)
            tap(ReorganizeIntent.previewChange(change.kind, change.id), ReviewOverlay.PREVIEW + change.kind + ":" + change.id to ReviewOverlay.on(!declined))
        }

        fun previewIcon(icon: ReviewIcon) = toggleIcon(icon)

        fun level(value: String) {
            val review = state.value.review ?: return
            if (state.value.overlay.level(review) == value) return
            tap(ReorganizeIntent.level(value), ReviewOverlay.LEVEL to value)
        }

        private fun tap(
            intent: ReorganizeIntent,
            drawn: Pair<String, String>,
        ) {
            if (state.value.proposal?.status != "ready" || state.value.review == null) return
            queue.add(intent, drawn)
            dismissReviseFailure()
            publishQueue()
            pump()
        }

        private fun publishQueue() {
            queueIdle.value = queue.idle
            mutable.update { it.copy(overlay = queue.overlay) }
        }

        /** Sends whatever waits, one request at a time, until nothing does. */
        private fun pump() {
            if (pumpJob?.isActive == true) return
            pumpJob =
                viewModelScope.launch {
                    while (true) {
                        val outgoing = queue.next() ?: break
                        when (outgoing) {
                            is Outgoing.Decisions -> sendDecisions(outgoing.intents)
                            is Outgoing.Locks -> sendLocks(outgoing.skip)
                        }
                    }
                    publishQueue()
                    fetchPreview()
                }
        }

        private suspend fun sendDecisions(intents: List<ReorganizeIntent>) {
            val proposalId = reviewFor
            if (proposalId == null) {
                queue.decisionsFailed()
                return
            }
            val answer = api.decide(proposalId, intents, wantsPreview)
            if (proposalId != reviewFor) {
                queue.answered()
                return
            }
            when (answer) {
                is ReorganizeAnswer.Done -> {
                    if (queue.answered()) {
                        val review = answer.json.objectOrNull("review")?.let(Review::parse)
                        mutable.update { it.copy(review = review ?: it.review, overlay = queue.overlay, reviewError = null) }
                    }
                }
                is ReorganizeAnswer.Refused -> {
                    queue.decisionsFailed()
                    saveFailures += 1
                    val reason = answer.reason
                    val code = if (reason in SHOWN_DECISION_REFUSALS) reason else "decisions_failed"
                    val review = answer.json.objectOrNull("review")?.let(Review::parse)
                    mutable.update { it.copy(review = review ?: it.review, overlay = queue.overlay, reviewError = code) }
                    if (review == null) load(quiet = true)
                }
                ReorganizeAnswer.Failed -> {
                    queue.decisionsFailed()
                    saveFailures += 1
                    mutable.update { it.copy(overlay = queue.overlay, reviewError = "decisions_failed") }
                    load(quiet = true)
                }
            }
            queueIdle.value = queue.idle
        }

        private suspend fun sendLocks(skip: List<List<String>>) {
            val proposalId = state.value.proposal?.takeIf { it.status == "ready" }?.id
            val answer = api.saveLocks(skip, proposalId, wantsPreview)
            when (answer) {
                is ReorganizeAnswer.Done -> {
                    val setup = ReorganizeSetup.parse(answer.json.objectOrNull("setup"))
                    val review = answer.json.objectOrNull("review")?.let(Review::parse)
                    if (queue.answered()) {
                        mutable.update {
                            it.copy(
                                setup = setup ?: it.setup,
                                review = if (proposalId != null && proposalId == reviewFor && review != null) review else it.review,
                                overlay = queue.overlay,
                                errorCode = if (it.errorCode == "locks_failed") null else it.errorCode,
                                reviewError = if (it.reviewError == "locks_failed") null else it.reviewError,
                            )
                        }
                    }
                }
                else -> {
                    queue.locksFailed()
                    saveFailures += 1
                    mutable.update {
                        it.copy(
                            overlay = queue.overlay,
                            errorCode = "locks_failed",
                            reviewError = if (it.screen == ReorganizeScreen.REVIEW) "locks_failed" else it.reviewError,
                        )
                    }
                    load(quiet = true)
                }
            }
            queueIdle.value = queue.idle
        }

        /** Waits until every tap has been saved. False when a save failed first, as the web's after_saves cancels. */
        private suspend fun afterSaves(): Boolean {
            val failures = saveFailures
            queueIdle.first { it }
            return saveFailures == failures
        }

        // ==========
        // = Revise =
        // ==========

        fun setReviseText(text: String) {
            mutable.update {
                var next = it.copy(reviseText = text.take(ProposeForm.INSTRUCTIONS_LIMIT))
                if (it.reviseError?.code == "empty_request" || it.reviseError?.failed == true) next = next.copy(reviseError = null)
                next
            }
        }

        private fun dismissReviseFailure() {
            if (state.value.reviseError?.failed == true) mutable.update { it.copy(reviseError = null) }
        }

        fun revise() {
            val current = state.value
            if (current.revising) return
            val proposal = current.proposal ?: return
            val request = current.reviseText.trim()
            if (request.isEmpty()) {
                mutable.update { it.copy(reviseError = ReviseError("empty_request")) }
                return
            }
            mutable.update { it.copy(revising = true, reviseError = null) }
            viewModelScope.launch {
                if (!afterSaves()) {
                    mutable.update { it.copy(revising = false) }
                    return@launch
                }
                val answer = api.revise(proposal.id, request)
                mutable.update { it.copy(revising = false) }
                when (answer) {
                    is ReorganizeAnswer.Done -> update(answer.json)
                    is ReorganizeAnswer.Refused -> {
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        if (answer.reason == "already_running") {
                            load()
                        } else {
                            val nextDate = answer.json.get("next_date")?.takeIf { it.isJsonPrimitive }?.asString
                            val limit = answer.json.get("limit")?.takeIf { it.isJsonPrimitive }?.asInt
                            mutable.update { it.copy(reviseError = ReviseError(answer.reason ?: "request_failed", nextDate, limit)) }
                        }
                    }
                    ReorganizeAnswer.Failed -> mutable.update { it.copy(reviseError = ReviseError("request_failed")) }
                }
            }
        }

        // ===========
        // = Applying =
        // ===========

        /** The Apply button: once every tap is saved, the confirm screen asks first. */
        fun confirmApply() {
            if (state.value.screen != ReorganizeScreen.REVIEW || state.value.applying) return
            viewModelScope.launch {
                if (!afterSaves()) return@launch
                mutable.update { it.copy(confirming = true, notice = null) }
            }
        }

        fun apply() {
            val proposal = state.value.proposal
            if (state.value.applying || proposal == null || proposal.status != "ready") return
            mutable.update { it.copy(applying = true, notice = null) }
            viewModelScope.launch {
                val answer = api.apply(proposal.id)
                mutable.update { it.copy(applying = false) }
                when (answer) {
                    is ReorganizeAnswer.Done -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        update(answer.json)
                    }
                    is ReorganizeAnswer.Refused -> {
                        val reason = answer.reason
                        // A refusal changed nothing, except already_applied, where another client may have applied it.
                        if (reason == "already_applied") events.trySend(ReorganizeEvent.FoldersChanged)
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        if (reason != "archive_required") {
                            showServerState(proposal.id, if (reason == "not_ready") "apply_not_ready" else reason ?: "apply_failed")
                        }
                    }
                    ReorganizeAnswer.Failed -> {
                        // A request that failed may have applied some or all of it.
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        showServerState(proposal.id, "apply_failed")
                    }
                }
            }
        }

        /** After a refusal or a failed request, shows the proposal as the server has it now, with [code] above it. */
        private suspend fun showServerState(
            proposalId: String,
            failure: String,
        ) {
            mutable.update { it.copy(loading = true) }
            val answer = api.status(wantsPreview)
            mutable.update { it.copy(loading = false) }
            if (answer !is ReorganizeAnswer.Done) {
                mutable.update { it.copy(notice = ReorganizeNotice(failure, done = false)) }
                return
            }
            val proposal = ReorganizeProposal.parse(answer.json.objectOrNull("proposal"))
            val same = proposal?.id == proposalId
            var code: String? = failure
            var notice: ReorganizeNotice? = null
            if (same && code == "apply_failed" && proposal?.status != "ready") code = null
            if (same && code == "undo_failed" && proposal?.status == "undone") {
                notice = ReorganizeNotice(null, done = true)
                code = null
            }
            if (code != null) notice = ReorganizeNotice(code, done = false)
            update(answer.json)
            mutable.update { it.copy(notice = notice) }
        }

        fun backToReview() = visitStep(ReorganizeStep.REVIEW)

        // ===========
        // = Undoing =
        // ===========

        fun askUndo() {
            if (state.value.proposal?.canUndo != true || state.value.undoing) return
            mutable.update { it.copy(askingUndo = true, notice = null) }
        }

        fun cancelUndo() {
            if (state.value.undoing) return
            mutable.update { it.copy(askingUndo = false) }
        }

        fun undo() {
            val proposal = state.value.proposal
            if (state.value.undoing || proposal == null || !proposal.canUndo) return
            mutable.update { it.copy(undoing = true, notice = null) }
            viewModelScope.launch {
                val answer = api.undo(proposal.id)
                when (answer) {
                    is ReorganizeAnswer.Done -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false) }
                        update(answer.json)
                        mutable.update { it.copy(notice = ReorganizeNotice(null, done = true)) }
                    }
                    is ReorganizeAnswer.Refused -> {
                        // A refusal changed nothing, except not_applied, where another client may have undone it.
                        if (answer.reason == "not_applied") events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false, askingUndo = false) }
                        showServerState(proposal.id, answer.reason ?: "undo_failed")
                    }
                    ReorganizeAnswer.Failed -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false, askingUndo = false) }
                        showServerState(proposal.id, "undo_failed")
                    }
                }
            }
        }

        fun toggleSkipped() {
            mutable.update { it.copy(showingSkipped = !it.showingSkipped) }
        }

        fun reorganizeAgain() = visitStep(ReorganizeStep.SETUP)

        companion object {
            const val POLL_INTERVAL_MS = 4_000L
            const val RECENT_FAILURE_MINUTES = 10L
            const val EVENT_START = "reorganize:start"
            const val EVENT_PROGRESS = "reorganize:progress"
            const val EVENT_READY = "reorganize:ready"
            const val EVENT_ERROR = "reorganize:error"
            val EVENTS = listOf(EVENT_START, EVENT_PROGRESS, EVENT_READY, EVENT_ERROR)

            // ReorganizeViewModel.kt: the refusals of a decision save the review explains in their own words (send_decisions).
            val SHOWN_DECISION_REFUSALS = setOf("replaced", "already_applied", "not_ready", "not_found")
        }
    }

private fun JsonObject.objectOrNull(key: String): JsonObject? = get(key)?.takeIf { it.isJsonObject }?.asJsonObject
