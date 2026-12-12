package com.newsblur.organize.ai

import android.os.CancellationSignal
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.di.IconLoader
import com.newsblur.domain.Feed
import com.newsblur.network.NewsBlurSocketClient
import com.newsblur.organize.OrganizePromptGate
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamReorganizeOutcome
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

enum class ReorganizeScreen { SETUP, PROGRESS, REVIEW, CONFIRM, APPLIED, UNDONE }

enum class ReorganizeStep { SETUP, REVIEW, APPLY }

/** The revise box's error: its code, and for a refusal what it said about when the next revision can be made. */
data class ReviseError(
    val code: String,
    val nextDate: String? = null,
    val limit: Int? = null,
    val failed: Boolean = false,
)

/**
 * A line above the screen: why an apply or undo was refused or failed, or that the folders were restored. [text], when
 * set, says it instead of the code: a sentence the server sent, or a team's line such as who changed the proposal,
 * which is [plain], neither an error nor done.
 */
data class ReorganizeNotice(
    val code: String?,
    val done: Boolean,
    val text: UiText? = null,
    val plain: Boolean = false,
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
    /** Whose folders the tab is on; only an owner or manager of an active team ([teamRun]) ever moves to the team's. */
    val scope: ReorganizeScope = ReorganizeScope.PERSONAL,
    val teamRun: ReorganizeTeamRun? = null,
    /** The team's tree and superseded_undo, from the team's status, beside its proposal. */
    val teamStatus: ReorganizeTeamStatus? = null,
    /** The team's own locks as the server holds them, "keep" ones included (read_team_locks). */
    val teamLocks: ReorganizeTeamLocks? = null,
    /** The signed-in account, which every answer names, for "You" in the team's sentences. */
    val userId: Long? = null,
    /** The version of the team proposal's choices the review on screen shows, which its apply sends (adopt_decisions). */
    val decisionsVersion: Int? = null,
    /** The team's ready proposal the reader is asked about setting aside before a new run starts. */
    val setAsideOffer: ReorganizeProposal? = null,
    /** What the reader's own undo of the team's proposal answered, by that proposal's id, for the undone screen. */
    val undoAnswer: Pair<String, TeamReorganizeOutcome>? = null,
) {
    /** Which screen shows, as the web's current_screen picks it. */
    val screen: ReorganizeScreen
        get() {
            val status = proposal?.status
            return when {
                status == "working" -> ReorganizeScreen.PROGRESS
                status == "ready" && !revisitingSetup -> if (confirming) ReorganizeScreen.CONFIRM else ReorganizeScreen.REVIEW
                (status == "applying" || status == "applied") && !revisitingSetup -> ReorganizeScreen.APPLIED
                // ReorganizeViewModel.kt: the team's undone proposal says what its undo did, for every owner and
                // manager, where a reader's own goes back to Set up.
                status == "undone" && proposal?.team != null && !revisitingSetup -> ReorganizeScreen.UNDONE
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

    /**
     * A ready proposal can be set aside to start again, and returned to from setup; so can an applied one, and the
     * team's undone one (can_visit_step).
     */
    fun canVisit(step: ReorganizeStep): Boolean {
        if (applying || undoing) return false
        val ready = proposal?.status == "ready"
        val applied = proposal?.status == "applied"
        return when (step) {
            ReorganizeStep.SETUP ->
                (ready && (screen == ReorganizeScreen.REVIEW || screen == ReorganizeScreen.CONFIRM)) ||
                    (applied && screen == ReorganizeScreen.APPLIED) ||
                    (proposal?.status == "undone" && screen == ReorganizeScreen.UNDONE)
            ReorganizeStep.REVIEW -> ready && (screen == ReorganizeScreen.SETUP || screen == ReorganizeScreen.CONFIRM)
            ReorganizeStep.APPLY -> applied && screen == ReorganizeScreen.SETUP
        }
    }

    /** Whether the tab is on the team's folders. */
    val onTeam: Boolean get() = scope == ReorganizeScope.TEAM

    /** Whether the proposal on screen is the team's (its summary's scope). */
    val teamProposal: Boolean get() = proposal?.team != null

    /** The team's name, from the limits, or the team the reader may run it for. */
    val teamName: String get() = limits?.teamName ?: teamRun?.teamName.orEmpty()

    /** While an apply, undo, start or revision answers, the other scope can't be chosen (switch_scope). */
    val scopeLocked: Boolean get() = applying || undoing || proposing || revising

    /** A refusal or error code in words: the team's where they differ, on Team folders (error_message). */
    fun errorText(code: String?): UiText =
        if (onTeam) ReorganizeTeamText.errorMessage(code, teamName) else ReorganizeText.errorMessage(code)

    /** The setup screen's error: the last refusal, or why the latest run failed (setup_error_code). */
    val setupErrorCode: String?
        get() = errorCode ?: if (proposal?.status == "failed") proposal.error ?: "run_failed" else null

    /** The setup screen's error in words: a run of the team's that failed says why in words of its own (setup_error_text). */
    val setupErrorText: UiText?
        get() {
            val code = setupErrorCode ?: return null
            val proposal = proposal
            if (errorCode == null && proposal?.team != null && proposal.status == "failed") {
                return ReorganizeTeamText.runErrorMessage(code, proposal, teamName, userId)
            }
            return errorText(code)
        }

    /** Why a team folder at [path] is left out of every run, on Team folders only (left_out_reason). */
    fun leftOutReason(path: List<String>): String? = if (onTeam) teamStatus?.leftOutReason(path) else null

    /** What the undone screen says the team's undo did: the summary's, or the reader's own undo's answer. */
    val undoOutcome: TeamReorganizeOutcome?
        get() {
            val proposal = proposal?.takeIf { it.team != null } ?: return null
            return proposal.team?.undoOutcome ?: undoAnswer?.takeIf { it.first == proposal.id }?.second
        }

    val progress: ProposalProgress?
        get() {
            val polled = proposal?.progress ?: return liveProgress
            val live = liveProgress ?: return polled
            return if (live.done >= polled.done) live else polled
        }

    /** The setup rows as drawn: the server's locks with the reader's taps still on their way. */
    val setupFolders: List<SetupFolder>
        get() = setup?.folders.orEmpty().map { it.copy(lock = overlay.setupLock(it)) }

    /**
     * Why a run can't start now, or null (propose_refusal): on Team folders in the team's words, and on a manager's
     * own folders while the run their limits count as theirs is the team's. [date] is limits.next_date in words.
     */
    fun proposeRefusal(date: String?): UiText? {
        val sites = setup?.sitesSent ?: 0
        if (onTeam) return ReorganizeTeamText.proposeRefusal(limits, sites, date, teamName)
        if (limits?.running == true && teamRun != null && proposal?.status != "working") {
            return UiText.Res(R.string.organize_ai_team_run_working)
        }
        return ReorganizeText.proposeRefusal(limits, sites, date)
    }

    /** The revise box's error in words: on Team folders the team's, except the counted ceiling on revisions. */
    fun reviseErrorText(
        error: ReviseError,
        date: String?,
    ): UiText =
        if (onTeam && !(error.code == "daily_revisions" && error.limit != null)) {
            errorText(error.code)
        } else {
            ReorganizeText.reviseError(error.code, error.limit, date)
        }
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
 *
 * An owner or manager of a team (team_run in the status) can also move the tab to the team's folders, the same screens
 * on the team's tree, its locks and its one proposal, which any of them can open, revise, apply and undo. Every request
 * there carries scope=team (ReorganizeApi.kt). A switch starts the tab over on the other scope's status and drops the
 * answers of requests sent before it, so one run's proposal, locks and choices never show under the other.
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

        // ReorganizeViewModel.kt: the team's status loaded quietly after a teammate's change, at most once every
        // QUIET_LOAD_INTERVAL_MS (quiet_team_load); more asked for meanwhile wait for one more load after it.
        private var quietJob: Job? = null
        private var quietWaiting = false

        // ReorganizeViewModel.kt: goes up at every switch of scope, so an answer to a request sent before it changes
        // nothing (reset_run).
        private var scopeCount = 0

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
            val count = scopeCount
            val scope = state.value.scope
            loadJob =
                viewModelScope.launch {
                    val answer = api.status(wantsPreview, scope)
                    if (count != scopeCount) return@launch
                    mutable.update { it.copy(loading = false) }
                    when {
                        answer is ReorganizeAnswer.Done -> update(answer.status)
                        // The team's status refuses a reader who no longer owns or manages the team.
                        scope == ReorganizeScope.TEAM && answer is ReorganizeAnswer.Refused && isTeamRefusal(answer.reason) ->
                            leaveTeamRun(answer.reason)
                        !state.value.loaded -> mutable.update { it.copy(loadFailed = true) }
                        else -> updatePolling()
                    }
                }
        }

        /**
         * Takes the answer of status, locks, propose, revise, apply or undo, using whatever it carries. A status says
         * whether the reader may run the team's reorganization (team_run), and the team's status gives the team's tree
         * and locks beside its proposal. An answer without those keys, as from an older server, changes none of them.
         */
        private fun update(status: ReorganizeStatus) {
            mutable.update { current ->
                var next = current.copy(loaded = true, loadFailed = false)
                if (status.hasTeamRun) next = next.copy(teamRun = status.teamRun)
                if (status.userId != null) next = next.copy(userId = status.userId)
                if (current.onTeam && status.teamStatus != null) next = next.copy(teamStatus = status.teamStatus)
                if (status.limits != null) next = next.copy(limits = status.limits)
                if (status.setup != null && queue.idle) next = next.copy(setup = status.setup)
                if (current.onTeam && status.locks != null && queue.idle) next = next.copy(teamLocks = status.locks)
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
                next = next.copy(view = "folders", filter = "all", reviewError = null, overlay = ReviewOverlay(), decisionsVersion = null)
                if (proposal.revises != null) next = next.copy(reviseText = "")
                next = restoreFailedRevision(next, proposal)
            }
            val version = proposal?.team?.decisionsVersion
            val review =
                when {
                    proposal?.status != "ready" -> null
                    // Decisions still on their way: the screen keeps what it shows until their answer is drawn.
                    !queue.idle && current.review != null && previous?.id == proposal.id -> current.review
                    // A team's answer older than the choices on screen (a status sent before a save, answering after
                    // it) is left out, so the version an apply sends always belongs to the review shown.
                    current.review != null && previous?.id == proposal.id && !adopts(next.decisionsVersion, version) -> current.review
                    else -> {
                        next = next.copy(decisionsVersion = version)
                        proposal.review
                    }
                }
            // ReorganizeViewModel.kt: the question about setting aside the team's ready proposal names that one: once a
            // teammate applied or replaced it, or another proposal is current, it goes, so Propose asks about the one there is.
            val offer = next.setAsideOffer
            val stillOffered = proposal != null && proposal.id == offer?.id && proposal.status == "ready"
            if (offer != null && !stillOffered) next = next.copy(setAsideOffer = null)
            return next.copy(proposal = proposal, review = review)
        }

        /**
         * Whether an answer's [version] of a team proposal's choices may replace the [held] one (adopt_decisions): never
         * an older one. A reader's own proposal has no version, and every answer is taken.
         */
        private fun adopts(
            held: Int?,
            version: Int?,
        ): Boolean = held == null || version == null || version >= held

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

        // ReorganizeViewModel.kt: a team's apply still "applying" is settled by the next read of its status, so it is
        // polled too.
        private fun updatePolling() {
            val proposal = state.value.proposal
            if (proposal?.status == "working" || (proposal?.status == "applying" && proposal.team != null)) {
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

        // ReorganizeViewModel.kt: events for any proposal but the one on screen are ignored (handle_event), except on
        // the team's folders: every owner and manager hears the team's events, so one about another proposal (a run a
        // teammate started, or one that set this aside) and `changed` (a teammate saved a choice, revised, applied or
        // undid it, or it expired) load the team's status quietly, keeping choices not yet saved.
        private fun handleEvent(
            event: String,
            data: Any?,
        ) {
            val payload = data as? Map<*, *> ?: return
            val current = state.value
            if (current.onTeam) {
                val onScreen = current.proposal != null && payload["proposal_id"]?.toString() == current.proposal.id
                if (event == EVENT_CHANGED || !onScreen) {
                    if (event == EVENT_CHANGED) noteTeamChange(ReorganizePerson.from(payload["by"]))
                    quietTeamLoad()
                    return
                }
            }
            val proposal = current.proposal ?: return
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

        /** Who changed the team's proposal (`by` in the changed event), above the screen, unless it was the reader. */
        private fun noteTeamChange(by: ReorganizePerson?) {
            val current = state.value
            if (by == null || ReorganizeTeamText.isMe(by, current.userId) || current.applying || current.undoing) return
            mutable.update { it.copy(notice = ReorganizeNotice(null, done = false, text = ReorganizeTeamText.changedBy(by), plain = true)) }
        }

        /** A load of the team's status after a teammate's change: one now, and one more once the interval is up if asked. */
        private fun quietTeamLoad() {
            if (!state.value.onTeam) return
            if (quietJob?.isActive == true) {
                quietWaiting = true
                return
            }
            quietJob =
                viewModelScope.launch {
                    do {
                        quietWaiting = false
                        load(quiet = true)
                        delay(QUIET_LOAD_INTERVAL_MS)
                    } while (quietWaiting)
                }
        }

        // ============
        // = Team run =
        // ============

        /**
         * Moves the tab to the reader's own folders or the team's, which loads that status and starts over from its
         * screens (switch_scope). Nothing moves while an apply, undo, start or revision is answering, and only an owner
         * or manager of an active team (team_run) can choose the team's.
         */
        fun switchScope(scope: ReorganizeScope) {
            val current = state.value
            if (scope == current.scope || current.scopeLocked) return
            if (scope == ReorganizeScope.TEAM && current.teamRun == null) return
            resetRun()
            mutable.update { it.copy(scope = scope, notice = null) }
            load()
        }

        /**
         * Everything that belongs to one scope's proposal goes, and the next status brings the other's (reset_run).
         * Requests still out for the old one are let go and their answers dropped (scopeCount).
         */
        private fun resetRun() {
            scopeCount += 1
            loadJob?.cancel()
            pollJob?.cancel()
            pumpJob?.cancel()
            quietJob?.cancel()
            quietWaiting = false
            queue.clear()
            queueIdle.value = true
            reviewFor = null
            mutable.update {
                it.copy(
                    loaded = false,
                    loadFailed = false,
                    loading = false,
                    setup = null,
                    proposal = null,
                    review = null,
                    overlay = ReviewOverlay(),
                    form = it.form.copy(instructions = ""),
                    errorCode = null,
                    revisitingSetup = false,
                    confirming = false,
                    askingUndo = false,
                    showingSkipped = false,
                    reviewError = null,
                    reviseError = null,
                    reviseText = "",
                    view = "folders",
                    filter = "all",
                    liveProgress = null,
                    teamStatus = null,
                    teamLocks = null,
                    decisionsVersion = null,
                    setAsideOffer = null,
                    undoAnswer = null,
                )
            }
        }

        /** A refusal that means the reader can no longer run the team's reorganization: no seat for it now, or its plan ended. */
        private fun isTeamRefusal(reason: String?): Boolean = reason == "not_allowed" || reason == "team_inactive"

        /**
         * The reader was made a member, left the team, or the team's plan ended while the tab was open (leave_team_run): it
         * says why and goes to their own folders, whose status says whether the choice still shows.
         */
        private fun leaveTeamRun(reason: String?) {
            val text = ReorganizeTeamText.errorMessage(reason, state.value.teamName)
            resetRun()
            mutable.update {
                it.copy(scope = ReorganizeScope.PERSONAL, teamRun = null, notice = ReorganizeNotice(reason, done = false, text = text))
            }
            load()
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

        /**
         * Starts a run. On the team's folders a ready proposal waits for the team, so a new start first asks before it
         * is set aside (ask_set_aside), and names it as [setAside] only once the reader has said yes to that one.
         */
        fun propose(setAside: String? = null) {
            val current = state.value
            if (current.proposing || proposeRefusal(current) != null) return
            if (current.onTeam && setAside == null && current.proposal?.status == "ready") {
                mutable.update { it.copy(setAsideOffer = current.proposal) }
                return
            }
            mutable.update { it.copy(proposing = true, errorCode = null, notice = null, setAsideOffer = null) }
            val count = scopeCount
            val scope = current.scope
            viewModelScope.launch {
                val answer = api.propose(state.value.form, scope, setAside)
                mutable.update { it.copy(proposing = false) }
                if (count != scopeCount) return@launch
                when (answer) {
                    is ReorganizeAnswer.Done -> update(answer.status)
                    is ReorganizeAnswer.Refused -> {
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        val reason = answer.reason
                        val waiting = ReorganizeProposal.parse(answer.json.objectOrNull("proposal"))
                        when {
                            scope == ReorganizeScope.TEAM && isTeamRefusal(reason) -> leaveTeamRun(reason)
                            reason == "already_running" -> {
                                // The team's run someone else started shows on its progress screen, with who.
                                noteRunningBy(scope, answer.json)
                                load()
                            }
                            // A ready proposal of the team's the reader hasn't seen here: shown, with the question.
                            scope == ReorganizeScope.TEAM && reason == "proposal_waiting" && waiting != null ->
                                mutable.update { withProposal(it, waiting).copy(revisitingSetup = true, setAsideOffer = waiting) }
                            else -> {
                                // A refusal the fresh limits already explain, like this month's proposal being used, shows once.
                                val explained = proposeRefusal(state.value) != null
                                mutable.update { it.copy(errorCode = if (explained) null else reason ?: "request_failed") }
                            }
                        }
                    }
                    ReorganizeAnswer.Failed -> mutable.update { it.copy(errorCode = "request_failed") }
                }
            }
        }

        /** "Start a new proposal": the run starts, setting aside the team's ready proposal the reader was asked about. */
        fun confirmSetAside() {
            val offer = state.value.setAsideOffer ?: return
            propose(setAside = offer.id)
        }

        /** "Review it": the question goes, and the team's ready proposal shows. */
        fun reviewWaiting() {
            mutable.update { it.copy(setAsideOffer = null) }
            visitStep(ReorganizeStep.REVIEW)
        }

        /** Says who is making the team's proposal (`running_by` in a refusal), when it is someone else. */
        private fun noteRunningBy(
            scope: ReorganizeScope,
            json: JsonObject,
        ) {
            val person = ReorganizePerson.parse(json.objectOrNull("running_by"))
            if (scope != ReorganizeScope.TEAM || person == null || ReorganizeTeamText.isMe(person, state.value.userId)) return
            val text = ReorganizeTeamText.runningBy(person)
            mutable.update { it.copy(notice = ReorganizeNotice(null, done = false, text = text, plain = true)) }
        }

        /** Whether a proposal can't be started now; the sentence is ReorganizeState.proposeRefusal's. */
        private fun proposeRefusal(current: ReorganizeState): UiText? = current.proposeRefusal(current.limits?.nextDate)

        /**
         * The setup list's lock on a folder, flipped. Locking a folder drops the locks inside it, which its own covers. A
         * team folder a run leaves out takes no lock: it is left alone whatever its lock.
         */
        fun toggleSetupLock(folder: SetupFolder) {
            if (folder.lock == "inherited" || state.value.leftOutReason(folder.path) != null) return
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
            val current = state.value
            val own = current.setupFolders.filter { it.lock == "own" && current.leftOutReason(it.path) == null }.map { it.path }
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
            val scope = state.value.scope
            val answer = api.decide(proposalId, intents, wantsPreview, scope)
            if (proposalId != reviewFor) {
                queue.answered()
                return
            }
            when (answer) {
                is ReorganizeAnswer.Done -> {
                    // A team's proposal: the version of the choices this answer's review shows, which an apply sends.
                    val version = answer.json.get("decisions_version")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt
                    if (state.value.proposal?.team != null && version != null && adopts(state.value.decisionsVersion, version)) {
                        mutable.update { it.copy(decisionsVersion = version) }
                    }
                    if (queue.answered()) {
                        val review = answer.review
                        mutable.update { it.copy(review = review ?: it.review, overlay = queue.overlay, reviewError = null) }
                    }
                }
                is ReorganizeAnswer.Refused -> {
                    queue.decisionsFailed()
                    saveFailures += 1
                    val reason = answer.reason
                    if (scope == ReorganizeScope.TEAM && isTeamRefusal(reason)) {
                        leaveTeamRun(reason)
                        return
                    }
                    val shown =
                        if (scope == ReorganizeScope.TEAM) SHOWN_DECISION_REFUSALS + TEAM_DECISION_REFUSALS else SHOWN_DECISION_REFUSALS
                    val code = if (reason in shown) reason else "decisions_failed"
                    val review = answer.review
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

        private suspend fun sendLocks(locked: List<List<String>>) {
            val current = state.value
            val scope = current.scope
            val proposalId = current.proposal?.takeIf { it.status == "ready" }?.id
            // ReorganizeViewModel.kt: the team's "keep" locks still locked go back as "keep", since they are every owner's
            // and manager's and the server clears a list sent empty; the rest of what is locked goes as "skip".
            val (keep, skip) =
                if (scope == ReorganizeScope.TEAM) {
                    (current.teamLocks ?: ReorganizeTeamLocks(emptyList(), emptyList())).split(locked)
                } else {
                    emptyList<List<String>>() to locked
                }
            val answer = api.saveLocks(skip, proposalId, wantsPreview, keep, scope)
            if (scope == ReorganizeScope.TEAM && answer is ReorganizeAnswer.Refused && isTeamRefusal(answer.reason)) {
                queue.locksFailed()
                saveFailures += 1
                leaveTeamRun(answer.reason)
                return
            }
            when (answer) {
                is ReorganizeAnswer.Done -> {
                    val setup = answer.status.setup
                    val review = answer.review
                    if (queue.answered()) {
                        mutable.update {
                            it.copy(
                                // ReorganizeViewModel.kt: a lock save's setup has no team_folder, so the band stays.
                                setup = setup?.keepingTeamFolder(it.setup) ?: it.setup,
                                teamLocks = if (scope == ReorganizeScope.TEAM) answer.status.locks ?: it.teamLocks else it.teamLocks,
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
            val count = scopeCount
            val scope = current.scope
            viewModelScope.launch {
                if (!afterSaves() || count != scopeCount) {
                    mutable.update { it.copy(revising = false) }
                    return@launch
                }
                val answer = api.revise(proposal.id, request, scope)
                mutable.update { it.copy(revising = false) }
                if (count != scopeCount) return@launch
                when (answer) {
                    is ReorganizeAnswer.Done -> update(answer.status)
                    is ReorganizeAnswer.Refused -> {
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        val reason = answer.reason
                        when {
                            scope == ReorganizeScope.TEAM && isTeamRefusal(reason) -> leaveTeamRun(reason)
                            reason == "already_running" -> {
                                noteRunningBy(scope, answer.json)
                                load()
                            }
                            // The team's proposal ran out of its days or stopped being ready: its status shows what it is
                            // now, with the reason above it.
                            scope == ReorganizeScope.TEAM && reason in TEAM_REVISE_REFUSALS ->
                                showServerState(proposal.id, reason ?: "request_failed")
                            else -> {
                                val nextDate = answer.json.get("next_date")?.takeIf { it.isJsonPrimitive }?.asString
                                val limit = answer.json.get("limit")?.takeIf { it.isJsonPrimitive }?.asInt
                                mutable.update { it.copy(reviseError = ReviseError(reason ?: "request_failed", nextDate, limit)) }
                            }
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
            val count = scopeCount
            viewModelScope.launch {
                if (!afterSaves() || count != scopeCount) return@launch
                mutable.update { it.copy(confirming = true, notice = null) }
            }
        }

        /**
         * Applies the proposal on screen. The team's is applied only with the choices of the version the screen shows
         * (decisions_version), and one refused as changed since draws the review again from the answer.
         */
        fun apply() {
            val current = state.value
            val proposal = current.proposal
            if (current.applying || proposal == null || proposal.status != "ready") return
            mutable.update { it.copy(applying = true, notice = null) }
            val count = scopeCount
            val scope = current.scope
            val version = if (proposal.team != null) current.decisionsVersion else null
            viewModelScope.launch {
                val answer = api.apply(proposal.id, version, scope)
                mutable.update { it.copy(applying = false) }
                when (answer) {
                    is ReorganizeAnswer.Done -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        if (count == scopeCount) update(answer.status)
                    }
                    is ReorganizeAnswer.Refused -> {
                        val reason = answer.reason
                        // A refusal changed nothing, except already_applied, where another client may have applied it.
                        if (reason == "already_applied") events.trySend(ReorganizeEvent.FoldersChanged)
                        if (count != scopeCount) return@launch
                        ReorganizeLimits.parse(answer.json.objectOrNull("limits"))?.let { limits -> mutable.update { it.copy(limits = limits) } }
                        val changed = ReorganizeProposal.parse(answer.json.objectOrNull("proposal"))
                        when {
                            reason == "archive_required" -> Unit
                            scope == ReorganizeScope.TEAM && isTeamRefusal(reason) -> leaveTeamRun(reason)
                            // A teammate changed the choices since the screen drew them: the review is drawn again from
                            // the proposal as it is now, with its choices and their version.
                            scope == ReorganizeScope.TEAM && reason == "decisions_changed" && changed != null ->
                                redrawChangedChoices(changed)
                            // A hand over is moving the team's sites: nothing changed, and it can be tried again.
                            scope == ReorganizeScope.TEAM && reason == "team_moving" ->
                                mutable.update { it.copy(notice = ReorganizeNotice(reason, done = false)) }
                            else -> showServerState(proposal.id, if (reason == "not_ready") "apply_not_ready" else reason ?: "apply_failed")
                        }
                    }
                    ReorganizeAnswer.Failed -> {
                        // A request that failed may have applied some or all of it.
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        if (count == scopeCount) showServerState(proposal.id, "apply_failed")
                    }
                }
            }
        }

        /**
         * The apply was refused because the choices changed since the screen drew them (redraw_changed_choices): the
         * review and the version of its choices come from [changed], the summary the refusal carries, whatever the
         * screen held, and the notice says who changed them.
         */
        private fun redrawChangedChoices(changed: ReorganizeProposal) {
            queue.reset()
            mutable.update {
                val cleared = it.copy(decisionsVersion = null, confirming = false, revisitingSetup = false, overlay = ReviewOverlay())
                val text = ReorganizeTeamText.changedSince(changed.team?.decidedBy, it.userId)
                withProposal(cleared, changed).copy(notice = ReorganizeNotice("decisions_changed", done = false, text = text))
            }
        }

        /**
         * After a refusal or a failed request, shows the proposal as the server has it now, with [failure] above it.
         * [message], when given, says it instead: a team undo's refusal carries a sentence of its own, shown as sent.
         */
        private suspend fun showServerState(
            proposalId: String,
            failure: String,
            message: String? = null,
        ) {
            val count = scopeCount
            val scope = state.value.scope
            val said = message?.takeIf { it.isNotBlank() }?.let(UiText::Raw)
            mutable.update { it.copy(loading = true) }
            val answer = api.status(wantsPreview, scope)
            if (count != scopeCount) return
            mutable.update { it.copy(loading = false) }
            if (answer !is ReorganizeAnswer.Done) {
                if (scope == ReorganizeScope.TEAM && answer is ReorganizeAnswer.Refused && isTeamRefusal(answer.reason)) {
                    leaveTeamRun(answer.reason)
                    return
                }
                mutable.update { it.copy(notice = ReorganizeNotice(failure, done = false, text = said)) }
                return
            }
            val proposal = answer.status.proposal
            val same = proposal?.id == proposalId
            var code: String? = failure
            var notice: ReorganizeNotice? = null
            if (same && code == "apply_failed" && proposal?.status != "ready") code = null
            if (same && code == "undo_failed" && proposal?.status == "undone") {
                // The team's undone screen says what came of it.
                if (scope != ReorganizeScope.TEAM) notice = ReorganizeNotice(null, done = true)
                code = null
            }
            if (code != null) notice = ReorganizeNotice(code, done = false, text = said)
            update(answer.status)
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
            val current = state.value
            val proposal = current.proposal
            if (current.undoing || proposal == null || !proposal.canUndo) return
            mutable.update { it.copy(undoing = true, notice = null) }
            val count = scopeCount
            val scope = current.scope
            val team = proposal.team != null
            viewModelScope.launch {
                val answer = api.undo(proposal.id, scope)
                when (answer) {
                    is ReorganizeAnswer.Done -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false) }
                        if (count != scopeCount) return@launch
                        // The team's undone screen says what its undo put back and what it left; a reader's own goes
                        // back to Set up with its line.
                        if (team) mutable.update { it.copy(undoAnswer = proposal.id to TeamReorganizeOutcome.from(answer.json)) }
                        update(answer.status)
                        if (!team) mutable.update { it.copy(notice = ReorganizeNotice(null, done = true)) }
                    }
                    is ReorganizeAnswer.Refused -> {
                        val reason = answer.reason
                        // A refusal changed nothing, except not_applied, where another client may have undone it, and on
                        // a team already_undone, where another manager may have been first.
                        if (reason == "not_applied" || (team && reason == "already_undone")) events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false, askingUndo = false) }
                        if (count != scopeCount) return@launch
                        val message = if (team) answer.json.get("message")?.takeIf { it.isJsonPrimitive }?.asString else null
                        // A team's undo refused for the reader's seat says so and leaves the team's run. Any other refusal
                        // of the team's undo carries a sentence of its own (`message`), shown as sent.
                        if (team && reason == "not_allowed" && message == null) {
                            leaveTeamRun(reason)
                        } else {
                            showServerState(proposal.id, reason ?: "undo_failed", message)
                        }
                    }
                    ReorganizeAnswer.Failed -> {
                        events.trySend(ReorganizeEvent.FoldersChanged)
                        mutable.update { it.copy(undoing = false, askingUndo = false) }
                        if (count == scopeCount) showServerState(proposal.id, "undo_failed")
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

            // ReorganizeViewModel.kt: a teammate changed the team's proposal; only an owner's or manager's channel hears it.
            const val EVENT_CHANGED = "reorganize:changed"
            val EVENTS = listOf(EVENT_START, EVENT_PROGRESS, EVENT_READY, EVENT_ERROR, EVENT_CHANGED)

            // ReorganizeViewModel.kt: the least time between two quiet loads of the team's status after a teammate's change.
            const val QUIET_LOAD_INTERVAL_MS = 2_000L

            // ReorganizeViewModel.kt: the refusals of a decision save the review explains in their own words (send_decisions).
            val SHOWN_DECISION_REFUSALS = setOf("replaced", "already_applied", "not_ready", "not_found")

            // ReorganizeViewModel.kt: what only a decision save on the team's proposal is refused with that has words of its own.
            val TEAM_DECISION_REFUSALS = setOf("proposal_expired", "invalid_decisions")

            // ReorganizeViewModel.kt: a revision of the team's proposal refused because it stopped being ready shows the
            // team's status with the reason above it (revise in reader_organizer_ai.js).
            val TEAM_REVISE_REFUSALS = setOf("proposal_expired", "replaced", "already_applied", "not_ready", "not_found")
        }
    }

private fun JsonObject.objectOrNull(key: String): JsonObject? = get(key)?.takeIf { it.isJsonObject }?.asJsonObject
