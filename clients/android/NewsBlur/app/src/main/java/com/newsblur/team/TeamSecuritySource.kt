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
 * Its jobs run in the dialog's own scope, so nothing runs once the dialog goes.
 */
class TeamSecuritySource(
    private val scope: CoroutineScope,
    private val host: Host,
    private val secret: TeamSecretField,
    private val kept: TeamSecurityMemory,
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

    private var teamId: Long? = null
    private var role: String? = null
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
        question = null
        noBrowser = false
    }

    /** Back closes a question asked in place, then a setup help; false when there was neither. */
    fun stepBack(): Boolean {
        if (question != null) {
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
                if (!crossed) take(fresh)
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
     * A read to draw. One that leaves the reader unable to change things (a manager, or the plan ended while the tab was
     * open) lets go of the forms, the secret, the drafts, the open records, the question and the test's watch.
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
            if (watch != null) {
                watch = null
                pollJob?.cancel()
            }
        }
        if (help != null && !TeamSecurityRules.helpOpen(fresh, mode)) help = null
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

    fun confirmQuestion() {
        val asked = question ?: return
        question = null
        when (asked) {
            is Question.RemoveDomain ->
                send(Change.RemoveDomain(asked.domainId), saved = R.string.team_security_domain_removed, done = { _, _ ->
                    openRecords = openRecords - asked.domainId
                    retry = retry - asked.domainId
                })
            Question.RemoveProvider ->
                send(Change.RemoveProvider, saved = R.string.team_security_provider_removed, done = { _, _ ->
                    resetForm()
                    help = null
                })
        }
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
        help = provider?.takeIf { TeamSecurityRules.helpOpen(read, mode) }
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

    /** What was typed in the tab's fields, for the dialog's saved state. Never the client secret, never a file. */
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
    }

    companion object {
        const val SAVED_TEAM = "team"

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
