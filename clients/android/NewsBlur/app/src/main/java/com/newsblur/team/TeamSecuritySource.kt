package com.newsblur.team

import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.team.TeamSecurityRules.Change
import com.newsblur.team.TeamSecurityRules.FileRead
import com.newsblur.team.TeamSecurityRules.MetadataFile
import com.newsblur.team.TeamSecurityRules.Read
import com.newsblur.team.TeamSecurityRules.SamlForm
import com.newsblur.team.TeamSecurityRules.SamlSave
import com.newsblur.team.TeamSecurityRules.Watch
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** TeamSecuritySource.kt: the text of the client secret's field, which the field alone holds (TeamSecurityViews.kt). */
interface TeamSecretText {
    var text: String
}

/** TeamSecuritySource.kt: what the source may do with the client secret's field: take what is typed, emptying it, or empty it. */
interface TeamSecretField {
    fun take(): String

    fun clear()
}

/**
 * TeamSecuritySource.kt: the one place a typed client secret lives, the field on screen. The source reaches it only to take
 * what is typed as a save goes out, emptying it, or to empty it; nothing is copied anywhere else.
 */
class TeamSecretInput : TeamSecretField {
    var field: TeamSecretText? = null

    override fun take(): String {
        val typed = field?.text.orEmpty()
        field?.text = ""
        return typed
    }

    override fun clear() {
        field?.text = ""
    }
}

/**
 * TeamSecuritySource.kt: the one place the SCIM token is kept while its sheet is open, the text of the view that shows it
 * (TeamSecurityPolicyViews.kt TeamScimTokenView). The source hands it the token from its one answer, reads it back only
 * for Copy, and empties it on each event that closes the sheet; the source itself keeps only whether it is shown.
 */
interface TeamTokenField {
    fun show(token: String)

    fun value(): String?

    fun clear()
}

/**
 * TeamSecuritySource.kt: the team dialog's Security tab as it was last read, and every change it sends (iOS's
 * TeamSecurityModel in clients/ios/Classes/TeamSecurityView.swift).
 * - The tab reads GET /team/sso each time it is shown. Every change's answer is the whole read, and only the newest
 *   change's answer is drawn. A read is drawn only if no change was out when it was sent, none was sent since, and none is
 *   out when it comes back; one that isn't is asked again once no change is out (at once, or when the last change's answer
 *   is in). A failed read keeps what is drawn under a notice with Try again.
 * - The client secret lives in its field alone (TeamSecretInput); Save takes it out of the field, emptying it, into that
 *   one request. Cancel, Change, Replace, a refusal, a protocol chosen, the provider removed, a read that ends the owner's
 *   changes and leaving the tab each empty the field. saved() never carries it.
 * - What was typed in the other fields (drafts) stays while its change is out and after a refusal; it goes with a good
 *   answer, Cancel, a protocol chosen, the provider removed and a read that ends the owner's changes. saved() carries it
 *   through a rotation or a process death; a chosen metadata file is kept in memory only (TeamSecurityKept).
 * - After "Try it", the tab reads every 5 seconds while it shows, for at most 10 minutes, until a read carries a newer
 *   test. Leaving the tab stops it; coming back reads and picks the watch up if it still has time.
 * - The SCIM token (POST /team/sso/scim_token's one answer) lives in its sheet's view alone (TeamTokenField) and goes on
 *   Done, Back, leaving the tab, the dialog going, a new token, and a kept read that says SCIM is off or ends the owner's
 *   changes (TeamSecurityPolicy.tokenStays). While it shows, the dialog's window is kept out of screenshots and the recents
 *   screen (Host.secure). saved() never carries it, so a dialog made again never shows it.
 * - A token that comes when its sheet can't be drawn (the tab was left, or the reader can no longer change things) is
 *   dropped, and tokenMissed, never the token, keeps that one was made: the token's row says so until a token is shown,
 *   SCIM is turned off, or a kept read says SCIM is off or ends the owner's changes. Leaving the tab keeps it. A token
 *   request that got no answer at all, or that a dialog made again can't hear, may have made a token: tokenCheckHint
 *   keeps the token hint the tab showed as it went out, and the first read kept after it sets tokenMissed when its hint
 *   is another (checkTokenHint). A refusal is the server's own answer: nothing is remembered. saved() carries one hint,
 *   never the token: the one from before the token the notice is about, or else the one still waiting or out, so a
 *   dialog made again, once or many times, comes to the same notice.
 * Its jobs run in the dialog's own scope, so nothing runs once the dialog goes.
 */
class TeamSecuritySource(
    private val scope: CoroutineScope,
    private val host: Host,
    private val secret: TeamSecretField,
    private val kept: TeamSecurityMemory,
    private val token: TeamTokenField,
) {
    /** What the source needs from the dialog. */
    interface Host {
        suspend fun send(request: TeamRequests.Request): TeamApi.Answer

        /** The words for a refusal, the server's own when it gave some. */
        fun refusal(answer: TeamApi.Answer): String

        /** Something to draw changed. */
        fun changed()

        fun showStatus(
            @StringRes text: Int?,
        )

        /** The device's clock, in milliseconds. */
        fun now(): Long

        /** Puts a value on the clipboard exactly as given. */
        fun copy(value: String)

        /** Puts a secret on the clipboard exactly as given, marked sensitive so the system's clipboard preview hides it. */
        fun copySecret(value: String)

        /** Keeps the dialog's window out of screenshots, screen recordings and the recents screen while on. */
        fun secure(on: Boolean)

        /** Opens the test sign in in a browser tab that shares the browser's cookies; false when no browser can. */
        fun openBrowser(url: String): Boolean

        /** Opens the system's file picker for a metadata file (fileChosen gets its answer). */
        fun pickFile()

        /** The team's plan switch, for "Switch to Premium Team Enterprise". */
        fun openBilling()
    }

    sealed interface Question {
        data class RemoveDomain(
            val domainId: Long,
        ) : Question

        data object RemoveProvider : Question

        /** "Let them join", in the server's words (joining.confirm_message). */
        data object JoiningOn : Question

        /** "Require it" and "Stop requiring it", in the server's words (require_sso.confirm_message, off_confirm_message). */
        data object RequireOn : Question

        data object RequireOff : Question

        /** "Make a new token", since the old one stops at once. */
        data object ScimNew : Question

        data object ScimOff : Question
    }

    var read: Read? = null
        private set

    /** A read that failed, shown over what is drawn with Try again. */
    var readError: String? = null
        private set
    var busy: Set<String> = emptySet()
        private set

    /** Each change's refusal, by its control (Change.key). */
    var errors: Map<String, String> = emptyMap()
        private set
    var domainDraft = ""
    var openRecords: Set<Long> = emptySet()
        private set

    /** When each domain's Verify comes back on after verify_too_soon. */
    var retry: Map<Long, Long> = emptyMap()
        private set
    var question: Question? = null
        private set

    /** Change was pressed on a saved provider, so its form is open. */
    var editing = false
        private set

    /** Replace was pressed on a saved client secret, so its field is drawn. */
    var replaceSecret = false
        private set
    var issuer = ""
    var clientId = ""
    var saml = SamlForm()

    /** The setup help open, by its provider. */
    var help: String? = null
        private set
    var watch: Watch? = null
        private set

    val file: MetadataFile? get() = kept.file.takeIf { kept.fileTeam == teamId }

    /** Joining's or Require's choice while its change is out, shown meanwhile; what is saved shows once the answer is in. */
    var pendingJoining: Boolean? = null
        private set
    var pendingRequire: Boolean? = null
        private set

    /** The days field as typed, or null while it shows what is saved. */
    var daysDraft: String? = null

    /** The days field's refusal in the app's words (outside the server's range), sent nowhere. */
    var daysRefusal: TeamActivityText.Sentence? = null
        private set

    /** The SCIM token's sheet is open; the token itself is in its field alone. */
    var tokenShown = false
        private set

    /** A new SCIM token was made that the app never showed, so the one before it has stopped working (showToken). */
    var tokenMissed = false
        private set

    // TeamSecuritySource.kt: token hints as the tab showed them ("" with SCIM off), never the token. tokenOutHint is the
    // one as this dialog's token request went out, while it is out. tokenCheckHint is the one before a request that got
    // no answer, or one a dialog made again brings (restore), until a kept read is compared with it. tokenMissedFrom is
    // the one before the token the notice is about, while the notice shows.
    private var tokenOutHint: String? = null
    private var tokenCheckHint: String? = null
    private var tokenMissedFrom: String? = null

    private var teamId: Long? = null
    var role: String? = null
        private set
    private var shown = false
    private var reader = 0
    private var loading = false
    private var again = false
    private var changesSent = 0
    private var changesOut = 0
    private var overlapped = false
    private var pollJob: Job? = null
    private var retryJob: Job? = null

    val mode: TeamSecurityRules.Mode get() = TeamSecurityRules.mode(read, role)

    // ===== Shown and left =====

    /** The tab is shown for a team the reader may see it on (TeamDialogActivity.tabShown): it reads GET /team/sso. */
    fun show(
        teamId: Long,
        role: String,
    ) {
        if (this.teamId != teamId) reset(teamId)
        this.role = role
        shown = true
        load()
    }

    /** Another tab was picked, or the reader may no longer see the tab: the test's reads stop, and the secret and any question go. */
    fun tabLeft() {
        shown = false
        pollJob?.cancel()
        secret.clear()
        closeToken()
        question = null
        noBrowser = false
    }

    /** The dialog goes (TeamDialogActivity.onDestroy), to finish or to be made again: the SCIM token goes with it. */
    fun dialogGone() = closeToken()

    /** Back closes the SCIM token's sheet, then a question asked in place, then a setup help; false when there was none. */
    fun stepBack(): Boolean {
        if (tokenShown) {
            closeToken()
        } else if (question != null) {
            question = null
        } else if (help != null) {
            help = null
        } else {
            return false
        }
        host.changed()
        return true
    }

    private fun reset(teamId: Long) {
        this.teamId = teamId
        reader += 1
        read = null
        readError = null
        busy = emptySet()
        errors = emptyMap()
        domainDraft = ""
        openRecords = emptySet()
        retry = emptyMap()
        question = null
        help = null
        resetForm()
        closeToken()
        endTokenMissed()
        tokenOutHint = null
        tokenCheckHint = null
        pendingJoining = null
        pendingRequire = null
        daysDraft = null
        daysRefusal = null
        watch = null
        pollJob?.cancel()
        retryJob?.cancel()
        loading = false
        again = false
        changesOut = 0
        overlapped = false
    }

    // ===== Reading =====

    fun load() {
        val teamId = teamId ?: return
        if (loading) {
            again = true
            return
        }
        loading = true
        again = false
        val sent = changesSent
        val sentWhileChanging = changesOut > 0
        val asked = reader
        scope.launch {
            val answer = host.send(TeamSecurityRules.readRequest(teamId))
            if (asked != reader) return@launch
            loading = false
            if (again) return@launch load()
            val fresh = TeamSecurityRules.read(answer.body.takeIf { answer.ok })
            var crossed = false
            if (fresh != null) {
                crossed = sentWhileChanging || sent != changesSent || changesOut > 0
                if (!crossed) {
                    checkTokenHint(fresh)
                    take(fresh)
                }
                readError = null
            } else {
                readError = host.refusal(answer)
            }
            if (watch != null) watchTest()
            if (crossed) {
                if (changesOut > 0) overlapped = true else load()
            }
            host.changed()
        }
    }

    fun retryRead() {
        readError = null
        load()
        host.changed()
    }

    /**
     * A token request that got no answer, or one a dialog made again brought (tokenCheckHint), is decided by the first
     * read kept after it: another token hint means one was made and not shown (TeamSecurityPolicy.tokenMadeSince). Either
     * way the remembered hint is let go. take runs after, so a read that says SCIM is off or ends the owner's changes
     * leaves no notice.
     */
    private fun checkTokenHint(fresh: Read) {
        val hint = tokenCheckHint ?: return
        tokenCheckHint = null
        if (TeamSecurityPolicy.tokenMadeSince(hint, fresh)) {
            tokenMissed = true
            tokenMissedFrom = tokenMissedFrom ?: hint
        }
    }

    /**
     * A read to draw. One that leaves the reader unable to change things (a manager, or the plan ended while the tab was
     * open) lets go of the forms, the secret, the drafts, the open records, the question and the test's watch. One that
     * says SCIM is off, or carries none, or ends the owner's changes, lets go of the SCIM token.
     */
    private fun take(fresh: Read) {
        read = fresh
        val unverified = fresh.domains.filter { it.state != "verified" }.map { it.id }.toSet()
        openRecords = openRecords.intersect(unverified)
        retry = retry.filterKeys { fresh.domain(it) != null }
        if (!mode.changes) {
            resetForm()
            openRecords = emptySet()
            retry = emptyMap()
            domainDraft = ""
            question = null
            daysDraft = null
            daysRefusal = null
            if (watch != null) {
                watch = null
                pollJob?.cancel()
            }
        }
        if (tokenShown && !TeamSecurityPolicy.tokenStays(fresh, mode)) closeToken()
        // TeamSecuritySource.kt: a read that would close the token's sheet ends the notice of one made and not shown too.
        if (!TeamSecurityPolicy.tokenStays(fresh, mode)) endTokenMissed()
        help?.let { if (!TeamSecurityPolicy.helpOpen(it, fresh, mode, role)) help = null }
    }

    // ===== Changes =====

    /**
     * One change, whose answer is the whole read. Its control is off while it is out and shows its refusal. Only the
     * newest change's answer is drawn, and once changes that overlapped are all in, the tab is read again.
     */
    private fun send(
        change: Change,
        @StringRes saving: Int = R.string.team_saving,
        @StringRes saved: Int = R.string.team_saved,
        done: ((TeamApi.Answer, Read) -> Unit)? = null,
        refused: ((TeamApi.Answer) -> Unit)? = null,
    ) {
        val teamId = teamId ?: return
        val key = change.key
        if (!mode.changes || key in busy) return
        busy = busy + key
        errors = errors - key
        changesSent += 1
        changesOut += 1
        val sent = changesSent
        val asked = reader
        val request = TeamSecurityRules.request(change, teamId)
        host.showStatus(saving)
        host.changed()
        scope.launch {
            val answer = host.send(request)
            if (asked != reader) return@launch
            busy = busy - key
            changesOut -= 1
            val fresh = TeamSecurityRules.read(answer.body.takeIf { answer.ok })
            if (fresh != null) {
                if (sent == changesSent) {
                    take(fresh)
                    readError = null
                }
                host.showStatus(saved)
                done?.invoke(answer, fresh)
            } else {
                errors = errors + (key to host.refusal(answer))
                host.showStatus(null)
                refused?.invoke(answer)
            }
            if (changesOut > 0 || sent != changesSent) overlapped = true
            if (changesOut == 0 && overlapped) {
                overlapped = false
                load()
            }
            host.changed()
        }
    }

    // ===== Domains =====

    fun addDomain() {
        val domain = domainDraft.trim()
        val read = read ?: return
        if (domain.isEmpty() || TeamSecurityRules.domainsFull(read)) return
        send(Change.AddDomain(domain), saved = R.string.team_security_domain_added, done = { answer, _ ->
            // TeamSecuritySource.kt: what was typed while the add was out stays.
            if (domainDraft.trim() == domain) domainDraft = ""
            val domainId = answer.body?.let { TeamSecurityRules.long(it, "domain_id") }
            if (domainId != null && mode.changes) openRecords = openRecords + domainId
        })
    }

    fun verifyOpen(domainId: Long): Boolean = TeamSecurityRules.verifyOpen(Change.Verify(domainId).key in busy, retry[domainId], host.now())

    fun verify(domainId: Long) {
        if (!mode.changes || !verifyOpen(domainId)) return
        retry = retry - domainId
        val verified = R.string.team_security_domain_verified
        send(Change.Verify(domainId), saving = R.string.team_security_checking, saved = verified, done = { _, fresh ->
            if (fresh.domain(domainId)?.state == "verified") openRecords = openRecords - domainId
        }, refused = { answer ->
            val date = answer.body?.let { TeamDialogRules.parseDate(TeamSecurityRules.text(it, "retry_date")) }
            if (answer.reason == "verify_too_soon" && date != null) {
                retry = retry + (domainId to date)
                scheduleRetryRedraw()
            }
        })
    }

    /** Draws the tab again just after the soonest retry date passes, so its Verify comes back on. */
    private fun scheduleRetryRedraw() {
        retryJob?.cancel()
        val now = host.now()
        val next = retry.values.filter { it > now }.minOrNull() ?: return
        retryJob =
            scope.launch {
                delay(next - now + 250)
                host.changed()
                scheduleRetryRedraw()
            }
    }

    fun toggleRecord(domainId: Long) {
        if (!mode.changes) return
        openRecords = if (domainId in openRecords) openRecords - domainId else openRecords + domainId
        host.changed()
    }

    fun askRemoveDomain(domainId: Long) {
        if (!mode.changes || read?.domain(domainId) == null) return
        errors = errors - Change.RemoveDomain(domainId).key
        question = Question.RemoveDomain(domainId)
        host.changed()
    }

    fun cancelQuestion() {
        question = null
        host.changed()
    }

    /**
     * The question's action. The two Remove questions close as they send; the second half's stay open while their change
     * is out, close with a good answer, and keep a refusal under them (TeamSecurityPolicyViews.kt).
     */
    fun confirmQuestion() {
        when (val asked = question ?: return) {
            is Question.RemoveDomain -> {
                question = null
                send(Change.RemoveDomain(asked.domainId), saved = R.string.team_security_domain_removed, done = { _, _ ->
                    openRecords = openRecords - asked.domainId
                    retry = retry - asked.domainId
                })
            }
            Question.RemoveProvider -> {
                question = null
                send(Change.RemoveProvider, saved = R.string.team_security_provider_removed, done = { _, _ ->
                    resetForm()
                    help = null
                })
            }
            Question.JoiningOn -> sendJoining(true)
            Question.RequireOn -> sendRequire(true)
            Question.RequireOff -> sendRequire(false)
            Question.ScimNew -> requestToken()
            Question.ScimOff -> sendScimOff()
        }
    }

    /** A question of the second half is closed once its change is answered well. */
    private fun answered(asked: Question) {
        if (question == asked) question = null
    }

    // ===== Joining (TeamSecurityPolicy.kt) =====

    /**
     * A press on Joining's On or Off. On asks first, in the server's words; Off is sent at once, since it ends nobody's
     * seat. Pressing what it already says closes a question left open.
     */
    fun switchJoining(on: Boolean) {
        val joining = read?.joining ?: return
        if (!mode.changes || Change.Joining(on).key in busy) return
        if (on == (pendingJoining ?: joining.on)) {
            if (question == Question.JoiningOn) question = null
            host.changed()
            return
        }
        if (!on) {
            if (question == Question.JoiningOn) question = null
            sendJoining(false)
            return
        }
        if (joining.confirmMessage == null) return
        errors = errors - Change.Joining(true).key
        question = Question.JoiningOn
        host.changed()
    }

    /** The switch shows the choice while it is out, and what is saved once the answer is in, so a refusal puts it back. */
    private fun sendJoining(on: Boolean) {
        val change = Change.Joining(on)
        if (!mode.changes || change.key in busy || read?.joining == null) return
        pendingJoining = on
        send(change, done = { _, _ ->
            pendingJoining = null
            answered(Question.JoiningOn)
        }, refused = { pendingJoining = null })
    }

    // ===== Require single sign-on =====

    private val owner: Boolean get() = role == TeamDialogRules.ROLE_OWNER

    /** A press on Require's On or Off asks its question, in the server's words: On only while the server says it can turn on. */
    fun switchRequire(on: Boolean) {
        val require = read?.requireSso ?: return
        if (!mode.changes || Change.RequireSso(on).key in busy) return
        if (on == (pendingRequire ?: require.on)) {
            if (question == Question.RequireOn || question == Question.RequireOff) question = null
            host.changed()
            return
        }
        if (on && !TeamSecurityPolicy.canTurnOn(require, owner)) return
        if ((if (on) require.confirmMessage else require.offConfirmMessage) == null) return
        errors = errors - Change.RequireSso(on).key
        question = if (on) Question.RequireOn else Question.RequireOff
        host.changed()
    }

    private fun sendRequire(on: Boolean) {
        val require = read?.requireSso ?: return
        val change = Change.RequireSso(on)
        if (!mode.changes || change.key in busy) return
        if (on && !TeamSecurityPolicy.canTurnOn(require, owner)) return
        pendingRequire = on
        send(change, done = { _, _ ->
            pendingRequire = null
            answered(if (on) Question.RequireOn else Question.RequireOff)
        }, refused = { pendingRequire = null })
    }

    // ===== Sessions =====

    /** What the days field shows: what was typed, or what is saved. */
    val daysShown: String get() = daysDraft ?: read?.sessions?.let(TeamSecurityPolicy::daysText).orEmpty()

    /**
     * Saves the session length. What isn't empty or a whole number in the server's range is refused here, in the server's
     * words, and never sent; the field keeps what was typed, as it does when the server refuses it. What is saved already
     * sends nothing.
     */
    fun saveDays() {
        val key = Change.SessionDays("").key
        val sessions = read?.sessions ?: return
        if (!TeamSecurityPolicy.daysOpen(sessions, mode, key in busy)) return
        val min = sessions.minDays ?: return
        val max = sessions.maxDays ?: return
        val typed = daysShown
        errors = errors - key
        daysRefusal = null
        when (val choice = TeamSecurityPolicy.sessionDays(typed, min, max)) {
            is TeamSecurityPolicy.DaysChoice.Refused -> daysRefusal = choice.sentence
            is TeamSecurityPolicy.DaysChoice.Send -> {
                if (choice.days == TeamSecurityPolicy.daysText(sessions)) {
                    daysDraft = null
                } else {
                    // TeamSecuritySource.kt: what was typed while the save was out stays.
                    send(Change.SessionDays(choice.days), done = { _, _ -> if (daysDraft == typed) daysDraft = null })
                    return
                }
            }
        }
        host.changed()
    }

    // ===== SCIM =====

    /** "Make a token" makes the first one at once; "Make a new token" stops the old one, so it asks first. */
    fun makeToken() {
        val scim = read?.scim ?: return
        if (!TeamSecurityPolicy.scimTokenOpen(scim, mode, busy)) return
        if (scim.on) {
            errors = errors - Change.ScimToken.key
            question = Question.ScimNew
            host.changed()
            return
        }
        requestToken()
    }

    /**
     * POST /team/sso/scim_token answers the whole read with the token beside it, this once. The read never holds it
     * (TeamSecurityRules.read reads no scim_token); the token is taken out of the answer, the key removed from its body,
     * and handed to its sheet alone.
     */
    private fun requestToken() {
        val scim = read?.scim ?: return
        if (!TeamSecurityPolicy.scimTokenOpen(scim, mode, busy)) return
        val before = if (scim.on) scim.tokenHint.orEmpty() else ""
        tokenOutHint = before
        send(Change.ScimToken, done = { answer, _ ->
            tokenOutHint = null
            answered(Question.ScimNew)
            val body = answer.body
            val made = body?.let { TeamSecurityRules.text(it, "scim_token") }
            body?.remove("scim_token")
            showToken(made, before)
        }, refused = { answer ->
            tokenOutHint = null
            // TeamSecuritySource.kt: a refusal is the server's own answer (it has a code), so no token was made and
            // nothing is remembered. A request that got no answer may have made one: the first read kept after it
            // decides (checkTokenHint), against the oldest such hint still waiting.
            if (answer.code == null && tokenCheckHint == null) tokenCheckHint = before
        })
    }

    fun askScimOff() {
        if (!mode.changes || read?.scim?.on != true || Change.ScimOff.key in busy) return
        errors = errors - Change.ScimOff.key
        question = Question.ScimOff
        host.changed()
    }

    private fun sendScimOff() {
        if (!mode.changes || read?.scim == null) return
        send(Change.ScimOff, done = { _, _ ->
            answered(Question.ScimOff)
            // TeamSecuritySource.kt: with SCIM off no token works, so a token made and not shown is nothing to act on.
            endTokenMissed()
            tokenCheckHint = null
        })
    }

    // ===== The SCIM token =====

    /**
     * A new token takes the old one's place. It is held only while its sheet can be drawn: the tab shown and the reader
     * able to change things; otherwise it is dropped at once and never shown, and the token's row says a new one was made
     * (tokenMissed) until a token is shown. before is the token hint the tab showed as the request went out.
     */
    private fun showToken(
        value: String?,
        before: String,
    ) {
        token.clear()
        if (value.isNullOrEmpty()) {
            closeToken()
            return
        }
        // TeamSecuritySource.kt: either way the newest token is known now, so a request that got no answer before it
        // (tokenCheckHint) has nothing left to tell.
        tokenCheckHint = null
        if (!shown || !mode.changes) {
            closeToken()
            tokenMissed = true
            tokenMissedFrom = tokenMissedFrom ?: before
            return
        }
        endTokenMissed()
        token.show(value)
        tokenShown = true
        host.secure(true)
    }

    /** The notice of a token made and not shown goes, and saved() stops carrying the hint from before that token. */
    private fun endTokenMissed() {
        tokenMissed = false
        tokenMissedFrom = null
    }

    /** The token goes: its field emptied, its sheet closed, and the window no longer kept out of screenshots. */
    private fun closeToken() {
        token.clear()
        tokenShown = false
        host.secure(false)
    }

    /** Done. */
    fun doneToken() {
        closeToken()
        host.changed()
    }

    /** Copy puts the token exactly as it was sent on the clipboard, marked sensitive. */
    fun copyToken() {
        val value = token.value()?.takeIf { tokenShown } ?: return
        host.copySecret(value)
        host.showStatus(R.string.team_security_copied)
        host.changed()
    }

    // ===== The identity provider =====

    fun choose(kind: String) {
        if (!TeamSecurityRules.protocolChoosable(read?.provider, kind)) return
        send(Change.ChooseProtocol(kind), done = { _, _ ->
            resetForm()
            help = null
        })
    }

    /** Change opens the saved provider's form with what was saved, never the secret. */
    fun startChange() {
        val provider = read?.provider ?: return
        if (!mode.changes || !provider.saved) return
        secret.clear()
        issuer = provider.issuer.orEmpty()
        clientId = provider.clientId.orEmpty()
        saml = TeamSecurityRules.samlForm(provider)
        replaceSecret = false
        errors = errors - "oidc" - "saml"
        editing = true
        host.changed()
    }

    fun cancelChange() {
        resetForm()
        host.changed()
    }

    fun startReplacingSecret() {
        if (!mode.changes) return
        secret.clear()
        replaceSecret = true
        host.changed()
    }

    /** The form starts over: closed when the provider is saved, its drafts, way, file and secret let go, its errors gone. */
    private fun resetForm() {
        editing = false
        replaceSecret = false
        issuer = ""
        clientId = ""
        saml = SamlForm()
        kept.file = null
        kept.fileTeam = null
        samlRefusal = null
        errors = errors - "oidc" - "saml"
        secret.clear()
    }

    /** The secret goes out in this request alone: the field is emptied as it is read, and stays empty whatever the answer. */
    fun saveOidc() {
        if (!mode.changes || read?.clientSecretsAvailable != true || "oidc" in busy) return
        val params = TeamSecurityRules.oidcParams(issuer, clientId, secret.take())
        send(Change.SaveOidc(params), done = { _, _ -> resetForm() }, refused = { secret.clear() })
    }

    fun pickFile() {
        if (mode.changes) host.pickFile()
    }

    /** A file over 1 MB is refused here with the server's sentence, and its bytes are never held or sent. */
    fun fileChosen(result: FileRead) {
        if (!mode.changes) return
        kept.file = (result as? FileRead.File)?.file
        kept.fileTeam = teamId.takeIf { kept.file != null }
        errors = errors - "saml"
        samlRefusal =
            when (result) {
                is FileRead.File -> null
                FileRead.TooLarge -> R.string.team_security_file_too_large
                FileRead.Unreadable -> R.string.team_security_file_unreadable
            }
        host.changed()
    }

    fun clearFile() {
        kept.file = null
        kept.fileTeam = null
        samlRefusal = null
        host.changed()
    }

    /** The SAML form's refusal in the app's words (a file too large or unreadable, an attribute with no name), sent nowhere. */
    var samlRefusal: Int? = null
        private set

    fun saveSaml() {
        if (!mode.changes || "saml" in busy) return
        samlRefusal = null
        when (val save = TeamSecurityRules.samlSave(saml, file)) {
            is SamlSave.Refused -> {
                errors = errors - "saml"
                samlRefusal = save.message
            }
            is SamlSave.Send -> send(Change.SaveSaml(save.params, save.upload), done = { _, _ -> resetForm() })
        }
        host.changed()
    }

    fun askRemoveProvider() {
        if (!mode.changes || read?.provider?.saved != true) return
        errors = errors - Change.RemoveProvider.key
        question = Question.RemoveProvider
        host.changed()
    }

    fun openHelp(provider: String?) {
        help = provider?.takeIf { TeamSecurityPolicy.helpOpen(it, read, mode, role) }
        host.changed()
    }

    // ===== Copy =====

    /** Copy puts the value exactly as the server sent it on the clipboard. */
    fun copy(copy: TeamSecurityRules.Copy) {
        val value = TeamSecurityRules.copyValue(read, copy) ?: return
        host.copy(value)
        host.showStatus(R.string.team_security_copied)
        host.changed()
    }

    // ===== The test sign in =====

    /** No browser could open the test sign in. */
    var noBrowser = false
        private set

    /**
     * "Try it" opens the test sign in in a browser tab that shares the browser's cookies: it signs the owner in at the
     * provider and never signs the app in or out. The tab reads again when the dialog comes back (TeamDialogActivity.onResume)
     * and every 5 seconds meanwhile, until a read carries a newer test.
     */
    fun tryTest() {
        val provider = read?.provider ?: return
        val url = TeamSecurityRules.testAddress(provider, mode) ?: return
        watch = Watch(host.now(), provider.test.dateText)
        noBrowser = !host.openBrowser(url)
        if (noBrowser) {
            watch = null
            pollJob?.cancel()
        } else {
            watchTest()
        }
        host.changed()
    }

    private fun watchTest() {
        pollJob?.cancel()
        if (!TeamSecurityRules.testWaiting(watch, read, host.now())) {
            watch = null
            return
        }
        if (!shown) return
        pollJob =
            scope.launch {
                delay(TeamSecurityRules.TEST_POLL_MILLIS)
                if (shown) load()
            }
    }

    // ===== Through a rotation or a process death =====

    /**
     * What was typed in the tab's fields, for the dialog's saved state. Never the client secret, never a file, never the
     * SCIM token nor that its sheet was open. Of the token, only one token hint the tab showed (SAVED_TOKEN_BEFORE): the
     * one from before the token the notice is about while it shows, else the one a request that got no answer left, else
     * the one as a request still out went out, so the dialog made again can tell from its first kept read whether a token
     * was made and not shown.
     */
    fun saved(): Map<String, String> {
        val teamId = teamId ?: return emptyMap()
        return buildMap {
            put(SAVED_TEAM, teamId.toString())
            put("domain", domainDraft)
            put("issuer", issuer)
            put("client_id", clientId)
            put("way", saml.way)
            put("url", saml.url)
            if (saml.xml.length <= MAX_SAVED_XML) put("xml", saml.xml)
            put("entity_id", saml.entityId)
            put("sign_in_url", saml.signInUrl)
            put("certificate", saml.certificate)
            put("subject", saml.subject)
            put("attribute", saml.attribute)
            put("editing", editing.toString())
            put("replacing", replaceSecret.toString())
            put("records", openRecords.joinToString(","))
            daysDraft?.let { put(SAVED_DAYS, it) }
            (tokenMissedFrom ?: tokenCheckHint ?: tokenOutHint)?.let { put(SAVED_TOKEN_BEFORE, it) }
        }
    }

    /** The drafts saved() gave, put back once for the team they were typed for, before it is read. */
    fun restore(state: Map<String, String>) {
        val teamId = state[SAVED_TEAM]?.toLongOrNull() ?: return
        // TeamSecuritySource.kt: a source made with the dialog holds nothing yet, so only the team is set; a file kept
        // through the turn of the device (TeamSecurityKept) stays.
        this.teamId = teamId
        domainDraft = state["domain"].orEmpty()
        issuer = state["issuer"].orEmpty()
        clientId = state["client_id"].orEmpty()
        saml =
            SamlForm(
                way = state["way"] ?: "url",
                url = state["url"].orEmpty(),
                xml = state["xml"].orEmpty(),
                entityId = state["entity_id"].orEmpty(),
                signInUrl = state["sign_in_url"].orEmpty(),
                certificate = state["certificate"].orEmpty(),
                subject = state["subject"] ?: "nameid",
                attribute = state["attribute"].orEmpty(),
            )
        editing = state["editing"] == "true"
        replaceSecret = state["replacing"] == "true"
        openRecords = state["records"].orEmpty().split(",").mapNotNull { it.toLongOrNull() }.toSet()
        daysDraft = state[SAVED_DAYS]
        tokenCheckHint = state[SAVED_TOKEN_BEFORE]
    }

    companion object {
        const val SAVED_TEAM = "team"

        // TeamSecuritySource.kt: the days field's draft, kept only while it differs from what is saved (daysDraft not null).
        const val SAVED_DAYS = "days"

        // TeamSecuritySource.kt: present only while a SCIM token may have been made and not shown (saved): the token hint
        // the tab showed before it, "" when SCIM was off. Never the token.
        const val SAVED_TOKEN_BEFORE = "token_before"

        // TeamSecuritySource.kt: a pasted metadata XML larger than this isn't kept for the screen's saved state, which
        // Android caps at about 1 MB for the whole screen.
        const val MAX_SAVED_XML = 100_000
    }
}

/**
 * TeamSecuritySource.kt: a chosen metadata file and the team it was chosen for, kept through a turn of the device in
 * memory alone (TeamSecurityKept), never saved state: a process the system ends takes it, and the form says "No file
 * chosen" again.
 */
class TeamSecurityMemory {
    var file: MetadataFile? = null
    var fileTeam: Long? = null
}

/** TeamSecuritySource.kt: the dialog's holder of TeamSecurityMemory through a turn of the device, as TeamChannelsKept is. */
class TeamSecurityKept : androidx.lifecycle.ViewModel() {
    val memory = TeamSecurityMemory()

    override fun onCleared() {
        memory.file = null
        memory.fileTeam = null
    }
}
