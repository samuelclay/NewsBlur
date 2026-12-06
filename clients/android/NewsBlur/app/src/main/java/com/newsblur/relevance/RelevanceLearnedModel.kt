package com.newsblur.relevance

import androidx.annotation.StringRes
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.relevance.RelevanceLearned.AddDraft
import com.newsblur.relevance.RelevanceLearned.ContributionRow
import com.newsblur.relevance.RelevanceLearned.Edit
import com.newsblur.relevance.RelevanceLearned.EditorDraft
import com.newsblur.relevance.RelevanceLearned.Failure
import com.newsblur.relevance.RelevanceLearned.InterestRow
import com.newsblur.relevance.RelevanceLearned.Kind
import com.newsblur.relevance.RelevanceLearned.Page
import com.newsblur.relevance.RelevanceLearned.PressRow
import com.newsblur.relevance.RelevanceLearned.Profile
import com.newsblur.relevance.RelevanceLearned.Tab
import com.newsblur.relevance.RelevanceText.Phrase
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamRequests
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Instant

/**
 * RelevanceLearnedModel.kt: the state of "What relevance has learned" (RelevanceLearnedActivity.kt) and every request
 * it sends, the web's reader_relevance.js without its drawing. Lists are kept by what they list and whose profile, so
 * switching between Yours and the team never mixes their rows, and an answer is kept only by the list that asked for it
 * while it is that list's latest request. Each side's interests take one edit at a time, since each names the revision
 * of the last answer the list took. A press made here goes out through the one store of presses still being made that
 * the story list shares (RelevanceLists.presses), with its side, and shows on the story list's copies of the story when
 * that side ranks the story's site there. changed() is called after every change of state, for the screen to draw it.
 * scope runs the screen's own requests and lives as long as the screen's state does (RelevanceLearnedActivity.kt keeps
 * it across a turn of the device); pressScope runs a press's request and the shared store's step after its answer, and
 * outlives the screen (RelevanceLists.appScope), so a press made here is settled in the store after the screen closes.
 */
class RelevanceLearnedModel(
    private val send: suspend (TeamRequests.Request) -> TeamApi.Answer,
    private val scope: CoroutineScope,
    private val viewerId: Long?,
    private val viewerName: String?,
    val teamName: String?,
    private val isTeamSite: (String) -> Boolean,
    private val storiesChanged: () -> Unit,
    private val changed: () -> Unit,
    openingTab: Tab = Tab.INTERESTS,
    openingScope: String = RelevanceLearned.PERSONAL,
    private val pressScope: CoroutineScope = scope,
) {
    val onTeam: Boolean = teamName != null
    var tab: Tab = openingTab
        private set
    var side: String = if (onTeam) openingScope else RelevanceLearned.PERSONAL
        private set

    private val pages = mutableMapOf<Pair<Kind, String>, Page>()
    private val profiles = mutableMapOf<String, Profile>()

    /** The Interests tab's own state on a side: the edit waiting, the drafts, which stories show, whether Removed is open. */
    class InterestState {
        var pending: Edit? = null
        var add = AddDraft()
        val editing = mutableMapOf<String, EditorDraft>()

        // RelevanceLearnedModel.kt: each open editor's label and description as the row had them when it opened, what
        // Save compares with (RelevanceLearned.kt editorEdit).
        val opened = mutableMapOf<String, EditorDraft>()
        val evidence = mutableSetOf<String>()
        var removedOpen = false
    }

    private val interestStates = mutableMapOf<String, InterestState>()

    enum class NoteKind { SAVED, FAILED }

    /** What an action on a row just did, under it: saved with Undo, or why it wasn't, with Retry or Save again. */
    data class Note(
        val kind: NoteKind,
        val phrase: Phrase?,
        val message: String?,
        @StringRes val action: Int? = null,
        val retry: (() -> Unit)? = null,
    )

    private val notes = mutableMapOf<String, Note>()
    private val noteTimers = mutableMapOf<String, Job>()

    // RelevanceLearnedModel.kt: a contribution changed on the screen: what the server last confirmed, the latest choice
    // not yet confirmed (what the row shows), and whether a request for it is out, since only one goes at a time. stamp
    // is the number of the side's latest page request of What you taught's contributions when the server last
    // confirmed it (applyStates): a page asked by then is older than that answer.
    private class ContributionState(
        var confirmed: Boolean,
        var pending: Boolean? = null,
        var sending: Boolean = false,
        var stamp: Int? = null,
    )

    private val contributionStates = mutableMapOf<String, ContributionState>()

    /** What the server last confirmed of a press made here, for a failure to go back to. */
    private data class Confirmed(
        val value: Int,
        val userId: Long?,
        val username: String?,
        val date: String?,
    )

    private val confirmedPresses = mutableMapOf<String, Confirmed>()

    // RelevanceLearnedModel.kt: a press saved here, kept per list of presses (More and less, and the person's own) and
    // story, as the web's press_records: what the server confirmed, and the number of that list's latest page request
    // at the answer (applyStates). Each list judges its own pages against its own record.
    private data class PressRecord(
        val confirmed: Confirmed,
        val stamp: Int,
    )

    private data class PressRecordKey(
        val kind: Kind,
        val side: String,
        val storyHash: String,
    )

    private val pressRecords = mutableMapOf<PressRecordKey, PressRecord>()
    private var takenCount = 0

    data class ResetState(
        val asking: Boolean = false,
        val word: String = "",
        val busy: Boolean = false,
        val failure: Failure? = null,
        @StringRes val done: Int? = null,
    )

    private val resets = mutableMapOf<String, ResetState>()

    // ===== Reading the state =====

    fun page(
        kind: Kind,
        side: String = this.side,
    ): Page = pages[kind to side] ?: Page()

    fun profile(side: String = this.side): Profile = profiles[side] ?: Profile()

    fun interestState(side: String = this.side): InterestState = interestStates.getOrPut(side) { InterestState() }

    fun note(key: String): Note? = notes[key]

    fun reset(side: String = this.side): ResetState = resets[side] ?: ResetState()

    fun noteKey(
        side: String,
        rowKey: String,
    ): String = "$side:$rowKey"

    fun interestNoteKey(
        side: String,
        interestId: String?,
    ): String = "$side:interest:${interestId ?: "add"}"

    /** Notes about an edit of an interest the list no longer holds, shown at the top of the list. */
    fun orphanInterestNotes(side: String = this.side): List<Note> {
        val ids = page(Kind.INTERESTS, side).rowsOf<InterestRow>().map { it.id }.toSet()
        val prefix = "$side:interest:"
        return notes.filterKeys { it.startsWith(prefix) && it.removePrefix(prefix) != "add" && it.removePrefix(prefix) !in ids }.values.toList()
    }

    // ===== Opening, tabs and sides =====

    fun open() {
        loadProfileOnce(side)
        loadTab()
    }

    fun switchTab(chosen: Tab) {
        if (chosen == tab) return
        tab = chosen
        changed()
        loadTab()
    }

    fun switchSide(chosen: String) {
        if (chosen == side || (chosen == RelevanceLearned.TEAM && !onTeam)) return
        side = chosen
        changed()
        loadProfileOnce(chosen)
        loadTab()
    }

    // RelevanceLearnedModel.kt: the header of a side is asked once, when the side is first shown, whichever tab is
    // open, and so are its interests, which the header needs and the Interests tab shows.
    private fun loadProfileOnce(side: String) {
        val profile = profile(side)
        if (!profile.loaded && !profile.loading && profile.failure == null) loadProfile(side)
        val interests = page(Kind.INTERESTS, side)
        if (!interests.loaded && !interests.loading && interests.failure == null) loadList(Kind.INTERESTS, false, side)
    }

    fun loadProfile(side: String = this.side) {
        val started = RelevanceLearned.profileStarted(profile(side))
        profiles[side] = started
        changed()
        scope.launch {
            val answer = send(TeamRequests.Request("/relevance/profile", listOf("scope" to side), post = false))
            if (profile(side).sequence != started.sequence) return@launch
            val body = answer.body
            profiles[side] =
                if (answer.ok && body != null) {
                    RelevanceLearned.profileLoaded(profile(side), body)
                } else {
                    RelevanceLearned.profileFailed(profile(side), answer.code, answer.message)
                }
            changed()
        }
    }

    /** The lists the open tab needs for the side shown, each read once, then a page at a time. */
    fun loadTab() {
        for (kind in RelevanceLearned.tabLists(tab, side)) {
            val page = page(kind)
            if (!page.loaded && !page.loading && page.failure == null) loadList(kind, false, side)
        }
    }

    /** Try again after a tab's first page didn't come. */
    fun retryTab() {
        for (kind in RelevanceLearned.tabLists(tab, side)) {
            val page = page(kind)
            if (!page.loaded && !page.loading) loadList(kind, false, side)
        }
    }

    fun showMore(kind: Kind) {
        val page = page(kind)
        if (page.loading || !(page.hasMore || page.failure?.retry == true)) return
        loadList(kind, page.loaded, side)
    }

    /**
     * One page of a list, the first or (more) the next. An answer is kept only while it is that list's latest request,
     * so a page that arrives after the list started again is set aside. Its rows then show what the screen's own
     * presses and changes left them as.
     */
    fun loadList(
        kind: Kind,
        more: Boolean,
        side: String,
    ) {
        val before = page(kind, side)
        val started = RelevanceLearned.pageStarted(before, more)
        pages[kind to side] = started
        changed()
        scope.launch {
            val answer = send(TeamRequests.Request(kind.path, RelevanceLearned.pageParams(before, kind, side, more), post = false))
            if (page(kind, side).sequence != started.sequence) return@launch
            val body = answer.body
            if (answer.ok && body != null) {
                pages[kind to side] = RelevanceLearned.pageLoaded(page(kind, side), kind, body)
                if (kind == Kind.INTERESTS) followEditors(side)
                applyStates(side, kind, started.sequence)
            } else {
                val failed = RelevanceLearned.pageFailed(page(kind, side), answer.code, answer.reason, answer.message)
                pages[kind to side] = failed
                if (failed.reload) {
                    loadList(kind, false, side)
                    return@launch
                }
            }
            changed()
        }
    }

    // ===== The header =====

    /** Whether the side's interests rank stories, which the header's "Nothing to go on yet" waits for. */
    fun rankedByInterests(side: String = this.side): Boolean? = RelevanceLearned.interestsRank(pages[Kind.INTERESTS to side])

    /** How many presses the header counts on a side, with the screen's saved presses since, or null before it says. */
    fun headerPresses(side: String = this.side): Int? {
        val profile = profile(side)
        val answer = profile.answer ?: return null
        if (profile.exists != true) return null
        return maxOf(0, (RelevanceWhy.int(answer, "presses") ?: 0) + profile.pressDelta)
    }

    // ===== Interests =====

    private fun interestRow(
        side: String,
        interestId: String,
    ): InterestRow? = page(Kind.INTERESTS, side).rowsOf<InterestRow>().firstOrNull { it.id == interestId }

    /** More or Less, or a strength, chosen on an interest: one request each. */
    fun editInterestField(
        interestId: String,
        direction: Int? = null,
        strength: Int? = null,
    ) {
        val row = interestRow(side, interestId) ?: return
        if (direction != null && direction != row.direction) {
            sendInterestEdit(Edit("edit", interestId, direction = direction), side)
        } else if (strength != null && strength != row.strength) {
            sendInterestEdit(Edit("edit", interestId, strength = strength), side)
        }
    }

    /** Pause, Resume, Remove or Restore on an interest. */
    fun changeInterest(
        interestId: String,
        action: String,
    ) {
        if (interestRow(side, interestId) == null) return
        sendInterestEdit(Edit(action, interestId), side)
    }

    fun openEditor(interestId: String) {
        val row = interestRow(side, interestId) ?: return
        val state = interestState()
        if (state.pending != null) return
        state.editing[interestId] = EditorDraft(row.label, row.description)
        state.opened[interestId] = EditorDraft(row.label, row.description)
        changed()
    }

    fun editDraft(
        interestId: String,
        draft: EditorDraft,
    ) {
        if (interestState().editing.containsKey(interestId)) interestState().editing[interestId] = draft
    }

    fun closeEditor(interestId: String) {
        val state = interestState()
        val pending = state.pending
        if (pending != null && pending.interestId == interestId && (pending.label != null || pending.description != null)) return
        state.editing.remove(interestId)
        state.opened.remove(interestId)
        clearNote(interestNoteKey(side, interestId))
        changed()
    }

    /** Save on an interest edited in place sends the fields the reader changed since it opened; with none, it closes. */
    fun saveEditor(
        interestId: String,
        side: String = this.side,
    ) {
        val state = interestState(side)
        val draft = state.editing[interestId] ?: return
        val opened = state.opened[interestId] ?: return
        if (interestRow(side, interestId) == null) return
        val edit = RelevanceLearned.editorEdit(interestId, opened, draft)
        if (edit == null) {
            closeEditor(interestId)
            return
        }
        sendInterestEdit(edit, side)
    }

    fun addDraft(
        draft: AddDraft,
        side: String = this.side,
    ) {
        interestState(side).add = draft
    }

    /** Add with what is typed, More or Less and its strength. With nothing typed it sends nothing: returns false. */
    fun addInterest(side: String = this.side): Boolean {
        val edit = RelevanceLearned.addEdit(interestState(side).add) ?: return false
        return sendInterestEdit(edit, side)
    }

    fun toggleEvidence(interestId: String) {
        val open = interestState().evidence
        if (!open.remove(interestId)) open += interestId
        changed()
    }

    fun toggleRemoved() {
        interestState().removedOpen = !interestState().removedOpen
        changed()
    }

    // RelevanceLearnedModel.kt: Save again or Try again after an edit wasn't made: an add, or a label or description
    // edited in place, sends what its field holds now; any other edit, More or Less and a strength among them (action
    // "edit" too, and made while an editor may be open), is sent again as it was. Each names the revision the list
    // holds now.
    private fun resendInterest(
        edit: Edit,
        side: String,
    ) {
        val inPlace = edit.label != null || edit.description != null
        when {
            edit.action == "add" -> addInterest(side)
            edit.action == "edit" && inPlace && interestState(side).editing.containsKey(edit.interestId) -> saveEditor(edit.interestId!!, side)
            else -> sendInterestEdit(edit, side)
        }
    }

    // RelevanceLearnedModel.kt: once the list holds a side's interests as they are now, each open editor's fields the
    // reader left alone follow them (RelevanceLearned.kt editorFollows).
    private fun followEditors(side: String) {
        val state = interestState(side)
        for (interestId in state.editing.keys.toList()) {
            val row = interestRow(side, interestId) ?: continue
            val opened = state.opened[interestId] ?: continue
            val (nowOpened, nowDraft) = RelevanceLearned.editorFollows(opened, state.editing.getValue(interestId), row)
            state.opened[interestId] = nowOpened
            state.editing[interestId] = nowDraft
        }
    }

    /**
     * One edit of a side's interests, naming the revision of the last answer the list took. It shows at once and the
     * next waits for its answer. The answer is the side's interests as they are now, which the list takes: an added
     * interest, or a description edited in place, says what became of what was typed, and an edit in place closes. A
     * refusal says the server's words where the edit was made and keeps what was typed: interests_changed brings the
     * interests as they are now, which the list takes, and offers Save again; an interest no longer there asks for the
     * list again. No answer offers Try again. An answer that comes after the list was asked for again is set aside.
     * Returns whether the edit went out.
     */
    fun sendInterestEdit(
        edit: Edit,
        side: String,
    ): Boolean {
        val state = interestState(side)
        val page = pages[Kind.INTERESTS to side]
        if (state.pending != null || page == null || !page.loaded) return false
        val place = interestNoteKey(side, edit.interestId)
        val before = page.rowsOf<InterestRow>().map { it.id }.toSet()
        val sequence = page.sequence
        state.pending = edit
        clearNote(place)
        changed()
        scope.launch {
            val answer = send(TeamRequests.Request("/relevance/interest", RelevanceLearned.interestRequest(edit, side, page.revision), retry = false))
            state.pending = null
            val current = page(Kind.INTERESTS, side).sequence == sequence
            val body = answer.body
            if (answer.ok && body != null) {
                if (!current) {
                    changed()
                    return@launch
                }
                pages[Kind.INTERESTS to side] = interestsTaken(side, body)
                followEditors(side)
                val rows = page(Kind.INTERESTS, side).rowsOf<InterestRow>()
                if (edit.action == "add") {
                    state.add = AddDraft()
                    RelevanceLearned.addedRow(rows, before, viewerId)?.let { added ->
                        RelevanceLearned.addedNote(added, edit.text)?.let { showNote(interestNoteKey(side, added.id), Note(NoteKind.SAVED, RelevanceText.of(it), null), NOTE_SECONDS) }
                    }
                } else if (edit.label != null || edit.description != null) {
                    state.editing.remove(edit.interestId)
                    state.opened.remove(edit.interestId)
                    if (edit.description != null) {
                        RelevanceLearned.editedNote(rows.firstOrNull { it.id == edit.interestId }, edit.description)?.let {
                            showNote(place, Note(NoteKind.SAVED, RelevanceText.of(it), null), NOTE_SECONDS)
                        }
                    }
                }
            } else {
                val refusal = RelevanceLearned.interestRefusal(answer.code, answer.reason, answer.message, body?.has("interests") == true)
                // RelevanceLearnedModel.kt: a list asked for again meanwhile keeps its new answer; the refusal only says why.
                if (current && refusal.takes && body != null) {
                    pages[Kind.INTERESTS to side] = interestsTaken(side, body)
                    followEditors(side)
                } else if (current && refusal.reload) {
                    loadList(Kind.INTERESTS, false, side)
                }
                clearNote(place)
                notes[place] =
                    Note(
                        NoteKind.FAILED,
                        RelevanceText.of(refusal.text),
                        refusal.message,
                        refusal.action,
                        if (refusal.action != null) ({ resendInterest(edit, side) }) else null,
                    )
            }
            changed()
        }
        return true
    }

    // RelevanceLearnedModel.kt: an edit's answer, or an interests_changed refusal carrying the interests as they are
    // now, is the list from then on: every row, the revision and the rest, as the tab's own answer is.
    private fun interestsTaken(
        side: String,
        body: JsonObject,
    ): Page = RelevanceLearned.pageLoaded(page(Kind.INTERESTS, side).copy(more = false), Kind.INTERESTS, body)

    // ===== Presses =====

    // RelevanceLearnedModel.kt: a story's rows in a side's press lists: More and less's, and on the team's the person's
    // own (MINE), which can both list it.
    private fun pressRows(
        side: String,
        storyHash: String,
    ): List<PressRow> =
        listOf(Kind.HISTORY, Kind.MINE).mapNotNull { kind -> pages[kind to side]?.rowsOf<PressRow>()?.firstOrNull { it.storyHash == storyHash } }

    private fun feedOf(storyHash: String): String = storyHash.substringBefore(':')

    private fun showsInList(
        side: String,
        storyHash: String,
    ): Boolean = RelevanceLearned.showsOnLoadedStory(side, isTeamSite(feedOf(storyHash)))

    /**
     * Where a press waits in the store the story list shares: under the story's hash when this side ranks the story's
     * site in the story list, so a press here and one on the story's row decide for each other, whichever was made last;
     * under the side and the hash otherwise, since the story list's rows show the other side's press.
     */
    fun storeKey(
        side: String,
        storyHash: String,
    ): String = if (showsInList(side, storyHash)) storyHash else "$side:$storyHash"

    /** More like this (1) or Less like this (-1) on a row of More and less, which switches or clears it, or 0 to clear. */
    fun pressFromList(
        storyHash: String,
        pressed: Int,
    ) {
        val row = pressRows(side, storyHash).firstOrNull() ?: return
        val after = if (pressed != RelevancePress.NONE) RelevancePress.nextValue(row.value, pressed) else RelevancePress.NONE
        if (after == row.value) return
        sendPress(RelevancePress.Press(storyHash, row.value, after, scope = side), side, fromVotes = tab == Tab.VOTES)
    }

    /** Remove on one of the person's own presses in What you taught clears it, and Undo presses it again as it was. */
    fun removePress(
        storyHash: String,
        restore: Boolean,
    ) {
        val row = pressRows(side, storyHash).firstOrNull() ?: return
        if (restore && row.value == RelevancePress.NONE) {
            sendPress(RelevancePress.Press(storyHash, RelevancePress.NONE, row.lastValue, scope = side), side, fromVotes = false)
        } else if (!restore && row.value != RelevancePress.NONE) {
            sendPress(RelevancePress.Press(storyHash, row.value, RelevancePress.NONE, scope = side), side, fromVotes = false)
        }
    }

    /**
     * A press shows at once, on its rows here and on the story list's copies, and goes out in the side of the list it
     * was made in, through the store the story list shares: one request per story at a time, a press made meanwhile
     * going after its answer when it still differs from what the server holds. The request and the store's step after
     * it run in pressScope, so they finish after the screen closes. The answer that leaves the story settled decides
     * what its rows say: in More and less a saved one says what it did with Undo, and a refused or failed one puts the
     * rows back to what the server last confirmed and says why. Every saved press moves the counts (the person's own
     * presses the lists keep and the header's) and is recorded for a page asked before its answer (applyStates).
     */
    private fun sendPress(
        press: RelevancePress.Press,
        side: String,
        fromVotes: Boolean,
    ) {
        val row = pressRows(side, press.storyHash).firstOrNull() ?: return
        val key = storeKey(side, press.storyHash)
        val generation = RelevanceLists.generation
        val store = RelevanceLists.presses
        confirmedPresses.getOrPut(key) { Confirmed(row.value, row.userId, row.username, row.date) }
        val start = { _: Int -> requestPress(press, side, fromVotes, key, generation, store) }
        store.send(key, press.after, held = RelevancePress.Store.Held(row.value, row.username), start = start)?.let(start)
        draw(side, press.storyHash, press.after)
        clearNote(noteKey(side, press.storyHash))
        if (showsInList(side, press.storyHash)) storiesChanged()
        changed()
    }

    private fun requestPress(
        press: RelevancePress.Press,
        side: String,
        fromVotes: Boolean,
        key: String,
        generation: Long,
        store: RelevancePress.Store,
    ) {
        val shows = showsInList(side, press.storyHash)
        pressScope.launch {
            val answer = send(TeamRequests.Request(PRESS_PATH, RelevancePress.params(press), retry = false))
            if (RelevanceLists.generation != generation) return@launch
            val body = answer.body
            if (!answer.ok || body == null) {
                val answered = store.failed(key) ?: return@launch
                if (answered.next == null) {
                    val confirmed = confirmedPresses.remove(key)
                    pressRows(side, press.storyHash).forEach { each ->
                        each.value = answered.held.value
                        confirmed?.let {
                            each.userId = it.userId
                            each.username = it.username
                            each.date = it.date
                        }
                    }
                    if (shows) {
                        RelevanceLists.setHeld(press.storyHash, answered.held)
                        storiesChanged()
                    }
                }
                answered.next?.invoke()
                if (answered.latest) {
                    val refused = answer.code != null && !answer.message.isNullOrBlank()
                    showNote(
                        noteKey(side, press.storyHash),
                        Note(
                            NoteKind.FAILED,
                            if (refused) null else RelevanceText.of(R.string.relevance_not_saved),
                            if (refused) answer.message else null,
                            if (refused) null else R.string.relevance_retry,
                            if (refused) null else ({ retryPress(press, side, fromVotes) }),
                        ),
                        RelevancePress.UNDO_MILLIS / 1000,
                    )
                }
                changed()
                return@launch
            }
            val value = body.get("value")?.takeIf { it.isJsonPrimitive }?.asInt ?: press.after
            val before = confirmedPresses[key] ?: Confirmed(press.before, null, null, null)
            val after =
                if (value == RelevancePress.NONE) before.copy(value = value) else Confirmed(value, viewerId, viewerName, Instant.now().toString())
            val held = RelevancePress.Store.Held(after.value, after.username)
            val answered = store.saved(key, held) ?: return@launch
            confirmedPresses[key] = after
            pressSaved(side, press.storyHash, before, after)
            // RelevanceLearnedModel.kt: each list of presses the side has records the answer with its own stamp; a list
            // not asked for yet will only have pages newer than it.
            for (kind in listOf(Kind.HISTORY, Kind.MINE)) {
                val list = pages[kind to side] ?: continue
                pressRecords[PressRecordKey(kind, side, press.storyHash)] = PressRecord(after, list.sequence)
            }
            if (shows) {
                RelevanceLists.setHeld(press.storyHash, held)
                storiesChanged()
            }
            answered.next?.invoke()
            if (answered.next == null) {
                confirmedPresses.remove(key)
                draw(side, press.storyHash, after.value, after)
                if (fromVotes) {
                    val notice = RelevancePress.savedNotice(press, 0)
                    showNote(
                        noteKey(side, press.storyHash),
                        Note(
                            NoteKind.SAVED,
                            RelevanceText.of(notice.text),
                            null,
                            if (notice.undo) R.string.relevance_undo else null,
                            if (notice.undo) ({ undoPress(press, side) }) else null,
                        ),
                        RelevancePress.UNDO_MILLIS / 1000,
                    )
                }
            }
            changed()
        }
    }

    private fun undoPress(
        press: RelevancePress.Press,
        side: String,
    ) {
        sendPress(RelevancePress.undo(press, "[]"), side, fromVotes = true)
    }

    private fun retryPress(
        press: RelevancePress.Press,
        side: String,
        fromVotes: Boolean,
    ) {
        val row = pressRows(side, press.storyHash).firstOrNull() ?: return
        sendPress(press.copy(before = row.value), side, fromVotes)
    }

    // RelevanceLearnedModel.kt: a story's rows show its latest press while it waits, or what the server confirmed, with
    // who made the press it holds and when. A teammate's press the person made theirs joins their own presses in What
    // you taught at once, also when that list was loaded before.
    private fun draw(
        side: String,
        storyHash: String,
        value: Int,
        confirmed: Confirmed? = null,
    ) {
        val rows = pressRows(side, storyHash).toMutableList()
        rows.forEach { row ->
            row.value = value
            if (value != RelevancePress.NONE) row.lastValue = value
            confirmed?.takeIf { it.value != RelevancePress.NONE }?.let {
                row.userId = it.userId
                row.username = it.username
                row.date = it.date
            }
        }
    }

    // RelevanceLearnedModel.kt: a saved press moves the counts: the person's own presses the lists keep and every press
    // on the side, which the header counts. On the team's a teammate's press the person switched is theirs from then on.
    private fun pressSaved(
        side: String,
        storyHash: String,
        before: Confirmed,
        after: Confirmed,
    ) {
        val stands = { c: Confirmed -> if (c.value != RelevancePress.NONE) 1 else 0 }
        val own = { c: Confirmed -> if (c.value != RelevancePress.NONE && c.userId == viewerId) 1 else 0 }
        val standing = stands(after) - stands(before)
        val ownChange = own(after) - own(before)
        if (side == RelevanceLearned.TEAM && before.userId != viewerId && after.userId == viewerId && after.value != RelevancePress.NONE) {
            takenCount += 1
            val rows = pressRows(side, storyHash)
            rows.forEach { it.taken = takenCount }
            val mine = pages[Kind.MINE to side]
            if (mine != null && mine.loaded && mine.rowsOf<PressRow>().none { it.storyHash == storyHash } && rows.isNotEmpty()) {
                pages[Kind.MINE to side] = mine.copy(rows = listOf(rows[0].copy()) + mine.rows)
            }
        }
        for (kind in listOf(Kind.HISTORY, Kind.MINE, Kind.CONTRIBUTIONS)) {
            pages[kind to side]?.let { pages[kind to side] = it.copy(ownDelta = it.ownDelta + ownChange) }
        }
        profiles[side]?.let { profiles[side] = it.copy(pressDelta = it.pressDelta + standing) }
    }

    /**
     * A page of a list arrived: page request number sequence of that list on a side. Each row a press or change made
     * here touches shows, by one rule for presses and contributions alike:
     * - while its request is out (or a newer choice waits), the reader's latest choice;
     * - once answered, what the server confirmed, while the page was asked at or before the answer (its number at or
     *   below the stamp the answer took), since that page is older than the write;
     * - otherwise the page, which is newer, and what was kept for it is forgotten. A failed request keeps the stamp of
     *   the last answer, so with none any page is the newer.
     */
    private fun applyStates(
        side: String,
        kind: Kind,
        sequence: Int,
    ) {
        if (kind == Kind.HISTORY || kind == Kind.MINE) {
            page(kind, side).rowsOf<PressRow>().forEach { row ->
                val waiting = RelevanceLists.presses.shown(storeKey(side, row.storyHash))
                val recordKey = PressRecordKey(kind, side, row.storyHash)
                val record = pressRecords[recordKey]
                when {
                    waiting != null -> row.value = waiting
                    record == null -> Unit
                    sequence <= record.stamp -> showConfirmed(row, record.confirmed)
                    else -> pressRecords.remove(recordKey)
                }
            }
        }
        if (kind == Kind.CONTRIBUTIONS) {
            val each = contributionStates.entries.iterator()
            while (each.hasNext()) {
                val (key, state) = each.next()
                if (!key.startsWith("$side:")) continue
                val row = contributionRow(side, key.removePrefix("$side:"))
                val stamp = state.stamp
                when {
                    state.sending -> row?.excluded = state.pending ?: state.confirmed
                    stamp != null && sequence <= stamp -> row?.excluded = state.confirmed
                    else -> each.remove()
                }
            }
        }
    }

    private fun showConfirmed(
        row: PressRow,
        confirmed: Confirmed,
    ) {
        row.value = confirmed.value
        if (confirmed.value == RelevancePress.NONE) return
        row.lastValue = confirmed.value
        row.userId = confirmed.userId
        row.username = confirmed.username
        row.date = confirmed.date
    }

    // ===== Contributions =====

    private fun contributionRow(
        side: String,
        rowKey: String,
    ): ContributionRow? = page(Kind.CONTRIBUTIONS, side).rowsOf<ContributionRow>().firstOrNull { it.key == rowKey }

    /**
     * Remove (restore false) or Undo (restore true) on one of the person's own contributions. The row changes at once,
     * and one request at a time goes for it: a choice made while one is out waits, and only the latest is sent once
     * the answer comes (and only if it differs from what the server then says), so the server always takes them in the
     * order they were made. Every answer that saves says whether the server now leaves it out, and the header is asked
     * again for its counts. A failure with no newer choice waiting puts the row back to what the server last confirmed,
     * and says why under it with Retry. A page that arrives later shows the row by applyStates's rule. After a Reset of
     * the side, an answer to a request sent before it is set aside.
     */
    fun changeContribution(
        rowKey: String,
        restore: Boolean,
        side: String = this.side,
    ) {
        val row = contributionRow(side, rowKey) ?: return
        if (row.excluded == !restore) return
        val key = noteKey(side, rowKey)
        val state = contributionStates.getOrPut(key) { ContributionState(row.excluded) }
        state.pending = !restore
        row.excluded = !restore
        clearNote(key)
        changed()
        if (!state.sending) sendContribution(side, rowKey, state)
    }

    private fun sendContribution(
        side: String,
        rowKey: String,
        state: ContributionState,
    ) {
        val key = noteKey(side, rowKey)
        val change = state.pending ?: return
        val row = contributionRow(side, rowKey) ?: return
        state.sending = true
        scope.launch {
            val answer = send(TeamRequests.Request("/relevance/remove_contribution", RelevanceLearned.removeRequest(row, side, !change), retry = false))
            state.sending = false
            if (contributionStates[key] !== state) return@launch
            val body = answer.body
            val saved = answer.ok && body != null
            if (saved) {
                state.confirmed = body?.get("excluded")?.takeIf { it.isJsonPrimitive }?.asBoolean ?: change
                // RelevanceLearnedModel.kt: every page of the contributions asked by now is older than this answer.
                state.stamp = page(Kind.CONTRIBUTIONS, side).sequence
                loadProfile(side)
            }
            val next = state.pending
            if (next != null && next != change && next != state.confirmed) {
                // RelevanceLearnedModel.kt: a newer choice waited for this answer, and it now goes.
                sendContribution(side, rowKey, state)
                changed()
                return@launch
            }
            state.pending = null
            contributionRow(side, rowKey)?.excluded = state.confirmed
            if (!saved && next == change) {
                val refused = answer.code != null && !answer.message.isNullOrBlank()
                showNote(
                    key,
                    Note(
                        NoteKind.FAILED,
                        if (refused) null else RelevanceText.of(R.string.relevance_not_saved),
                        if (refused) answer.message else null,
                        if (refused) null else R.string.relevance_retry,
                        if (refused) null else ({ changeContribution(rowKey, !change, side) }),
                    ),
                    RelevancePress.UNDO_MILLIS / 1000,
                )
            }
            changed()
        }
    }

    // ===== Reset =====

    fun askReset() {
        resets[side] = ResetState(asking = true)
        changed()
    }

    fun resetWord(word: String) {
        resets[side] = reset().copy(word = word)
    }

    fun cancelReset() {
        if (reset().busy) return
        resets[side] = ResetState()
        changed()
    }

    /**
     * Reset with the word as typed. A word that isn't the one, by the server's own rule, is said under the field and
     * nothing is sent. Once the server has reset the side, its header and every tab's lists are asked again.
     */
    fun confirmReset(word: String = reset().word) {
        val side = side
        val state = reset(side)
        if (state.busy) return
        if (!RelevanceLearned.resetMatches(word)) {
            resets[side] = state.copy(word = word, failure = Failure(null, R.string.relevance_reset_mistyped, retry = false))
            changed()
            return
        }
        resets[side] = state.copy(word = word, busy = true, failure = null)
        changed()
        scope.launch {
            val answer = send(TeamRequests.Request("/relevance/reset", RelevanceLearned.resetRequest(side, word), retry = false))
            if (answer.ok) {
                resets[side] = ResetState(done = RelevanceLearned.resetDone(side))
                resetDone(side)
            } else {
                resets[side] = reset(side).copy(busy = false, failure = RelevanceLearned.resetFailed(answer.code, answer.message))
            }
            changed()
        }
    }

    // RelevanceLearnedModel.kt: a reset side starts again from nothing: its lists are asked again from the top (each
    // tab's once, when it is shown) with any page on its way set aside, its header and interests are asked again, and
    // the story list's stories ranked by it show no press. What is typed in the add field stays.
    private fun resetDone(side: String) {
        for (kind in RelevanceLearned.resetKinds()) pages[kind to side] = Page(sequence = page(kind, side).sequence + 1)
        contributionStates.keys.filter { it.startsWith("$side:") }.forEach(contributionStates::remove)
        pressRecords.keys.filter { it.side == side }.forEach(pressRecords::remove)
        notes.keys.filter { it.startsWith("$side:") }.forEach(::clearNote)
        interestState(side).apply {
            editing.clear()
            opened.clear()
            evidence.clear()
            removedOpen = false
        }
        RelevanceLists.forgetVotes { hash -> RelevanceLearned.showsOnLoadedStory(side, isTeamSite(feedOf(hash))) }
        storiesChanged()
        loadProfile(side)
        loadList(Kind.INTERESTS, false, side)
        if (side == this.side) loadTab()
    }

    // ===== Notes =====

    private fun showNote(
        key: String,
        note: Note,
        seconds: Int,
    ) {
        noteTimers.remove(key)?.cancel()
        notes[key] = note
        noteTimers[key] =
            scope.launch {
                delay(seconds * 1000L)
                if (notes[key] === note) notes.remove(key)
                noteTimers.remove(key)
                changed()
            }
    }

    private fun clearNote(key: String) {
        noteTimers.remove(key)?.cancel()
        notes.remove(key)
    }

    /** Undo, Retry or Save again from the line under a row. */
    fun noteAction(key: String) {
        val note = notes[key] ?: return
        clearNote(key)
        note.retry?.invoke()
        changed()
    }

    private companion object {
        const val PRESS_PATH = "/relevance/feedback"

        // RelevanceLearnedModel.kt: how long the line saying what became of a typed interest stays, as on the web.
        const val NOTE_SECONDS = 12
    }
}
