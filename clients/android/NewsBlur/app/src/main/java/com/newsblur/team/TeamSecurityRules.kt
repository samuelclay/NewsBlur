package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import java.io.IOException
import java.io.InputStream
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamSecurityRules.kt: the rules of the team dialog's Security tab (TeamSecuritySource.kt, TeamSecurityViews.kt), kept
 * apart from its drawing so Test_TeamSecurity.kt can check them: GET /team/sso as the server sends it (apps/team/sso_views.py,
 * the single sign-on client contract), what the tab is for each role and plan, what each domain's row says and offers,
 * the exact strings Copy puts on the clipboard, what the identity provider and the test sign in say, what each change
 * sends, and the short setup help for each SAML provider. The rules and the words are iOS's (clients/ios/Classes/
 * TeamSecurity.swift) and the web's (media/js/newsblur/common/team_security.js). Only the owner and managers of a team get
 * the tab, so an account on no team, and a member, run none of this.
 */
object TeamSecurityRules {
    /** The largest metadata file the server reads (apps/team/sso_saml.py MAX_DOCUMENT); a larger one is never read whole or sent. */
    const val MAX_METADATA_BYTES = 1024 * 1024

    /** After "Try it", the tab reads again every 5 seconds while it shows, for at most 10 minutes, until a newer test. */
    const val TEST_POLL_MILLIS = 5_000L
    const val TEST_WATCH_MILLIS = 10 * 60_000L

    val HELP_PROVIDERS = listOf("okta", "entra", "google", "onelogin")

    private val DETAIL_KEYS =
        mapOf(
            "saml" to listOf("entity_id", "acs_url", "sign_on_url", "metadata_url", "acs_url_pattern"),
            "oidc" to listOf("redirect_uri"),
        )

    private val DOMAIN_STATES = setOf("waiting", "verified", "failing", "lost")

    // ===== The read =====

    /** One of the team's email domains (contract, GET /team/sso <domain>). */
    data class Domain(
        val id: Long,
        /** As a person reads it ("bücher.de"), else its encoded form, else nothing: never "null". */
        val name: String,
        /** waiting, verified, failing or lost; a state the app doesn't know reads as waiting. */
        val state: String,
        val recordName: String?,
        val recordValue: String?,
        val verifiedDate: Long?,
        val failingSince: Long?,
        val unverifyDate: Long?,
    )

    /** The provider's last test sign in (contract, provider.test). */
    data class Test(
        val state: String,
        val date: Long?,
        /** The date as the server wrote it, which the watch after "Try it" compares. */
        val dateText: String?,
        val email: String?,
        val message: String?,
        /** Why a working test's email wouldn't let a teammate join, in the server's words. */
        val emailNote: String?,
    )

    /** The team's identity provider (contract, "The identity provider" and "SAML"). */
    data class Provider(
        val kind: String,
        /** newsblur_details: each value exactly as sent, by its key. */
        val details: Map<String, String>,
        val saved: Boolean,
        val issuer: String?,
        val issuerHost: String?,
        val clientId: String?,
        val clientSecretSaved: Boolean,
        /** The saved secret's last four, the owner's alone; never the secret. */
        val clientSecretHint: String?,
        val discoveryRefreshed: Long?,
        val failing: Boolean,
        val failingSince: Long?,
        val checkMessage: String?,
        val test: Test,
        /** The test sign in's address, the owner's alone and only once saved. */
        val testUrl: String?,
        val signInUrl: String?,
        val providerMetadataUrl: String?,
        val metadataRefreshed: Long?,
        val subjectSource: String?,
        val certificateValidUntil: Long?,
        val certificateWarning: String?,
    )

    /**
     * GET /team/sso, which every change's answer is too: code 1 with a list of domains. Keys an older server lacks, or a
     * manager's null, read as nothing to draw. The second half's keys (joining, require_sso, session_length, scim) are
     * read by TeamSecurityPolicy.kt; scim_token, which one answer carries, is never read here.
     */
    data class Read(
        val plan: String,
        val refused: Boolean,
        val refusalMessage: String,
        val canChange: Boolean,
        val domains: List<Domain>,
        val domainsLimit: Int?,
        /** False only when the server says it can't keep a client secret. */
        val clientSecretsAvailable: Boolean,
        val provider: Provider?,
        /** SCIM is on, so removing the provider turns it off too. */
        val scimOn: Boolean,
        val joining: TeamSecurityPolicy.Joining? = null,
        val requireSso: TeamSecurityPolicy.Require? = null,
        val sessions: TeamSecurityPolicy.Sessions? = null,
        val scim: TeamSecurityPolicy.Scim? = null,
    ) {
        fun domain(id: Long): Domain? = domains.firstOrNull { it.id == id }
    }

    fun read(body: JsonObject?): Read? {
        if (body == null || long(body, "code") != 1L) return null
        val domains = body.get("domains")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        val refusal = body.get("enterprise_refusal")?.takeIf { it.isJsonObject }?.asJsonObject
        return Read(
            plan = text(body, "plan") ?: "team",
            refused = refusal != null,
            refusalMessage = refusal?.let { text(it, "message") }.orEmpty(),
            canChange = flag(body, "can_change") == true,
            domains = domains.mapNotNull { domain(it) },
            domainsLimit = long(body, "domains_limit")?.toInt(),
            clientSecretsAvailable = flag(body, "client_secrets_available") != false,
            provider = provider(body.get("provider")),
            scimOn = body.get("scim")?.takeIf { it.isJsonObject }?.let { flag(it.asJsonObject, "on") } == true,
            joining = TeamSecurityPolicy.joining(body.get("joining")),
            requireSso = TeamSecurityPolicy.requireSso(body.get("require_sso")),
            sessions = TeamSecurityPolicy.sessions(body.get("session_length")),
            scim = TeamSecurityPolicy.scim(body.get("scim")),
        )
    }

    private fun domain(element: JsonElement): Domain? {
        val json = element.takeIf { it.isJsonObject }?.asJsonObject ?: return null
        val id = long(json, "domain_id") ?: return null
        val state = text(json, "state")
        return Domain(
            id = id,
            name = text(json, "name") ?: text(json, "domain").orEmpty(),
            state = if (state in DOMAIN_STATES) state.orEmpty() else "waiting",
            recordName = text(json, "record_name"),
            recordValue = text(json, "record_value"),
            verifiedDate = date(json, "verified_date"),
            failingSince = date(json, "failing_since"),
            unverifyDate = date(json, "unverify_date"),
        )
    }

    private fun provider(element: JsonElement?): Provider? {
        val json = element?.takeIf { it.isJsonObject }?.asJsonObject ?: return null
        val details = json.get("newsblur_details")?.takeIf { it.isJsonObject }?.asJsonObject
        val test = json.get("test")?.takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()
        return Provider(
            kind = text(json, "protocol").orEmpty(),
            details = details?.keySet()?.mapNotNull { key -> text(details, key)?.let { key to it } }?.toMap().orEmpty(),
            saved = flag(json, "saved") == true,
            issuer = text(json, "issuer"),
            issuerHost = text(json, "issuer_host"),
            clientId = text(json, "client_id"),
            clientSecretSaved = flag(json, "client_secret_saved") == true,
            clientSecretHint = text(json, "client_secret_hint"),
            discoveryRefreshed = date(json, "discovery_refreshed_date"),
            failing = flag(json, "failing") == true,
            failingSince = date(json, "failing_since"),
            checkMessage = text(json, "check_message"),
            test =
                Test(
                    state = text(test, "state") ?: "not_tried",
                    date = date(test, "date"),
                    dateText = text(test, "date"),
                    email = text(test, "email"),
                    message = text(test, "message"),
                    emailNote = test.get("email_note")?.takeIf { it.isJsonObject }?.let { text(it.asJsonObject, "message") },
                ),
            testUrl = text(json, "test_url"),
            signInUrl = text(json, "sign_in_url"),
            providerMetadataUrl = text(json, "provider_metadata_url"),
            metadataRefreshed = date(json, "metadata_refreshed_date"),
            subjectSource = text(json, "subject_source"),
            certificateValidUntil = date(json, "certificate_valid_until"),
            certificateWarning = json.get("certificate_warning")?.takeIf { it.isJsonObject }?.let { text(it.asJsonObject, "message") },
        )
    }

    /** A string the server sent, or null for null, a missing key or anything that isn't text, so nothing reads "null". */
    fun text(
        json: JsonObject,
        key: String,
    ): String? =
        json
            .get(key)
            ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
            ?.asString
            ?.takeIf { it.isNotEmpty() }

    private fun flag(
        json: JsonObject,
        key: String,
    ): Boolean? = json.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean

    fun long(
        json: JsonObject,
        key: String,
    ): Long? = json.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

    private fun date(
        json: JsonObject,
        key: String,
    ): Long? = TeamDialogRules.parseDate(text(json, key))

    // ===== Days =====

    /**
     * Days in the tab, in the reader's zone and language: "Dec 3", with the year when it isn't this year's, and a
     * certificate's last day always with its year. The patterns are the device's best for "MMMd" and "yMMMd".
     */
    class Formats(
        private val zone: TimeZone,
        private val locale: Locale,
        private val nowMillis: Long,
        private val dayPattern: String,
        private val dayYearPattern: String,
    ) {
        private fun calendar(millis: Long): Calendar = Calendar.getInstance(zone, locale).apply { timeInMillis = millis }

        private fun format(
            pattern: String,
            millis: Long,
        ): String = SimpleDateFormat(pattern, locale).apply { timeZone = zone }.format(Date(millis))

        fun day(millis: Long): String {
            val thisYear = calendar(millis).get(Calendar.YEAR) == calendar(nowMillis).get(Calendar.YEAR)
            return format(if (thisYear) dayPattern else dayYearPattern, millis)
        }

        fun fullDay(millis: Long): String = format(dayYearPattern, millis)

        fun isToday(millis: Long): Boolean {
            val day = calendar(millis)
            val now = calendar(nowMillis)
            return day.get(Calendar.YEAR) == now.get(Calendar.YEAR) && day.get(Calendar.DAY_OF_YEAR) == now.get(Calendar.DAY_OF_YEAR)
        }
    }

    // ===== What the tab draws =====

    enum class Kind { OWNER, MANAGER, PREVIEW, ENDED }

    /**
     * What the tab is for the reader (team_security.js tab_mode). changes: the reader may change things; controls: the
     * change controls are drawn at all; disabled: they are drawn as a preview nothing can press (Premium Team).
     */
    data class Mode(
        val kind: Kind,
        val changes: Boolean = false,
        val controls: Boolean = false,
        val disabled: Boolean = false,
        /** The card that says what Premium Team Enterprise adds, with the switch for the owner alone. */
        val card: Boolean = false,
        val switchPlan: Boolean = false,
        /** An Enterprise plan that ended: the server's sentence. */
        val notice: String? = null,
        /** "Only the team's owner can change these settings." */
        val readOnlyLine: Boolean = false,
    )

    /** How a line reads: working, waiting on something, not working, or plain. */
    enum class Tone { GOOD, WAIT, BAD, NONE }

    /** A line of the tab: a sentence of the app's with its values laid in, or one the server wrote, shown exactly as sent. */
    data class Line(
        val ours: Sentence? = null,
        val server: String? = null,
        val tone: Tone = Tone.NONE,
    )

    private fun ours(
        @StringRes text: Int,
        vararg args: Arg,
        tone: Tone = Tone.NONE,
    ) = Line(ours = Sentence(text, args = args.toList()), tone = tone)

    private fun value(text: String) = Arg.Text(text, bold = false)

    /** Only the owner and managers get the tab, so a member's dialog and an account on no team never ask GET /team/sso. */
    fun visible(role: String?): Boolean = role == TeamDialogRules.ROLE_OWNER || role == TeamDialogRules.ROLE_MANAGER

    fun mode(
        read: Read?,
        role: String?,
    ): Mode {
        if (read != null && read.refused && read.plan == "team_enterprise") return Mode(Kind.ENDED, notice = read.refusalMessage)
        if (read != null && read.refused) {
            return Mode(Kind.PREVIEW, controls = true, disabled = true, card = true, switchPlan = role == TeamDialogRules.ROLE_OWNER)
        }
        if (read != null && read.canChange && role == TeamDialogRules.ROLE_OWNER) return Mode(Kind.OWNER, changes = true, controls = true)
        return Mode(Kind.MANAGER, readOnlyLine = true)
    }

    // ===== Domains =====

    /** What a domain's row says and offers (team_security.js domain_row). */
    data class DomainRow(
        val name: String,
        val tone: Tone,
        val lines: List<Line>,
        val verify: Boolean,
        val remove: Boolean,
        val record: Boolean,
    )

    fun domainRow(
        domain: Domain,
        changes: Boolean,
        formats: Formats,
    ): DomainRow {
        val lines = mutableListOf<Line>()
        val tone: Tone
        when (domain.state) {
            "verified" -> {
                tone = Tone.GOOD
                lines += domain.verifiedDate?.let { ours(R.string.team_security_verified_on, value(formats.day(it))) }
                    ?: ours(R.string.team_security_verified)
            }
            "failing" -> {
                tone = Tone.WAIT
                val since = domain.failingSince
                val until = domain.unverifyDate
                lines +=
                    if (since != null && until != null) {
                        ours(R.string.team_security_failing, value(formats.day(since)), value(formats.day(until)))
                    } else {
                        ours(R.string.team_security_failing_undated)
                    }
            }
            else -> {
                tone = if (domain.state == "lost") Tone.WAIT else Tone.NONE
                lines += ours(R.string.team_security_waiting)
                if (domain.state == "lost") lines += ours(R.string.team_security_lost, tone = Tone.WAIT)
            }
        }
        val unverified = domain.state != "verified"
        val record = changes && unverified && !domain.recordName.isNullOrEmpty() && !domain.recordValue.isNullOrEmpty()
        return DomainRow(domain.name, tone, lines, verify = changes && unverified, remove = changes, record = record)
    }

    /** Whether a domain's Verify can be pressed: not while its look is out, nor before a verify_too_soon's retry date. */
    fun verifyOpen(
        busy: Boolean,
        retry: Long?,
        now: Long,
    ): Boolean = !busy && (retry == null || retry <= now)

    fun domainsFull(read: Read): Boolean {
        val limit = read.domainsLimit ?: return false
        return limit > 0 && read.domains.size >= limit
    }

    /** The line in place of "Add a domain" once the team has as many as it may. */
    fun limitLine(read: Read): Sentence {
        val limit = read.domainsLimit ?: 0
        return Sentence(plural = R.plurals.team_security_domains_limit, quantity = limit, args = listOf(Arg.Number(limit)))
    }

    fun removeDomainQuestion(domain: Domain): Sentence =
        Sentence(R.string.team_security_remove_domain, args = listOf(Arg.Text(domain.name)))

    // ===== Copy =====

    /** What a Copy button copies, by the value's place in the read. */
    sealed interface Copy {
        data class RecordName(
            val domainId: Long,
        ) : Copy

        data class RecordValue(
            val domainId: Long,
        ) : Copy

        data class Detail(
            val key: String,
        ) : Copy

        /** The SCIM base URL, the owner's alone (TeamSecurityPolicy.kt). */
        data object ScimBaseUrl : Copy
    }

    /** The exact string a Copy button copies: nothing trimmed, wrapped or added; null for a value the read lacks. */
    fun copyValue(
        read: Read?,
        copy: Copy,
    ): String? =
        when (copy) {
            is Copy.RecordName -> read?.domain(copy.domainId)?.recordName
            is Copy.RecordValue -> read?.domain(copy.domainId)?.recordValue
            is Copy.Detail -> read?.provider?.details?.get(copy.key)
            Copy.ScimBaseUrl -> read?.scim?.baseUrl
        }

    // ===== The identity provider =====

    /** The protocol's name, a product name shown as it is. */
    fun protocolName(kind: String): String =
        when (kind) {
            "oidc" -> "OpenID Connect"
            "saml" -> "SAML"
            else -> ""
        }

    /** Not the protocol already chosen, which would change nothing, and not the other while a provider is saved (provider_saved). */
    fun protocolChoosable(
        provider: Provider?,
        kind: String,
    ): Boolean {
        if (provider == null) return true
        if (provider.kind == kind) return false
        return !provider.saved
    }

    /** NewsBlur's details for the chosen protocol, in the web's order, for each one the read carries. */
    fun detailRows(provider: Provider?): List<Pair<String, Int>> {
        if (provider == null) return emptyList()
        return DETAIL_KEYS[provider.kind].orEmpty().filter { !provider.details[it].isNullOrEmpty() }.map { it to detailLabel(it) }
    }

    @StringRes
    fun detailLabel(key: String): Int =
        when (key) {
            "entity_id" -> R.string.team_security_entity_id
            "acs_url" -> R.string.team_security_acs_url
            "sign_on_url" -> R.string.team_security_sign_on_url
            "metadata_url" -> R.string.team_security_metadata_url
            "acs_url_pattern" -> R.string.team_security_acs_pattern
            else -> R.string.team_security_redirect_uri
        }

    /** The provider's form is drawn for the owner until a provider is saved, and while Change is open. */
    fun formShown(
        provider: Provider?,
        mode: Mode,
        editing: Boolean,
    ): Boolean {
        if (provider == null || !mode.changes) return false
        return !provider.saved || editing
    }

    /** The setup help goes with a SAML provider, and not with the Premium Team preview. */
    fun helpOpen(
        read: Read?,
        mode: Mode,
    ): Boolean = read?.provider?.kind == "saml" && !mode.disabled

    /**
     * A saved provider in a line or two (team_security.js provider_lines): its host and protocol (a SAML provider with its
     * certificate's last day), when its settings were last read, the server's caution about a certificate that ends
     * soon, and the daily check failing.
     */
    fun providerLines(
        provider: Provider?,
        formats: Formats,
    ): List<Line> {
        val name = protocolName(provider?.kind.orEmpty())
        if (provider == null || !provider.saved || name.isEmpty()) return emptyList()
        val host = provider.issuerHost ?: provider.issuer.orEmpty()
        val lines = mutableListOf<Line>()
        val until = provider.certificateValidUntil
        lines +=
            if (provider.kind == "saml" && until != null) {
                ours(R.string.team_security_saved_saml, Arg.Text(host), value(name), value(formats.fullDay(until)))
            } else {
                ours(R.string.team_security_saved_line, Arg.Text(host), value(name))
            }
        val checked = if (provider.kind == "saml") provider.metadataRefreshed else provider.discoveryRefreshed
        if (checked != null) {
            lines +=
                if (formats.isToday(checked)) {
                    ours(R.string.team_security_checked_today)
                } else {
                    ours(R.string.team_security_checked_on, value(formats.day(checked)))
                }
        }
        provider.certificateWarning?.let { lines += Line(server = it, tone = Tone.WAIT) }
        val message = provider.checkMessage
        if (provider.failing && message != null) {
            lines += Line(server = message, tone = Tone.BAD)
            provider.failingSince?.let { lines += ours(R.string.team_security_failing_since, value(formats.day(it)), tone = Tone.BAD) }
        }
        return lines
    }

    /** What "Remove this provider" asks, and with SCIM on, that it turns off too. */
    fun removeProviderQuestion(read: Read?): List<Int> =
        listOfNotNull(R.string.team_security_remove_provider_question, R.string.team_security_scim_off_too.takeIf { read?.scimOn == true })

    /** The saved secret's place: "Saved, ends in 8f2c", or "Saved" without a hint. */
    fun secretSaved(provider: Provider): Sentence =
        provider.clientSecretHint?.let { Sentence(R.string.team_security_secret_saved_hint, args = listOf(value(it))) }
            ?: Sentence(R.string.team_saved)

    /**
     * What an OpenID Connect save sends: the issuer and client id, and the client secret only when one was typed, since
     * leaving it out keeps the one saved.
     */
    fun oidcParams(
        issuer: String,
        clientId: String,
        secret: String,
    ): List<Pair<String, String>> {
        val params = mutableListOf("issuer" to issuer.trim(), "client_id" to clientId.trim())
        if (secret.isNotBlank()) params += "client_secret" to secret
        return params
    }

    /** A metadata file chosen with the system's file picker, read only once it is known to be 1 MB or less. */
    class MetadataFile(
        val name: String,
        val bytes: ByteArray,
    )

    /** The SAML form as typed: the way chosen (url, file or hand), each way's fields, and who each person is. */
    data class SamlForm(
        val way: String = "url",
        val url: String = "",
        val xml: String = "",
        val entityId: String = "",
        val signInUrl: String = "",
        val certificate: String = "",
        val subject: String = "nameid",
        val attribute: String = "",
    )

    /** What a SAML save sends, or why the app refuses it without sending. */
    sealed interface SamlSave {
        data class Send(
            val params: List<Pair<String, String>>,
            val upload: TeamRequests.Upload?,
        ) : SamlSave

        data class Refused(
            @StringRes val message: Int,
        ) : SamlSave
    }

    /**
     * What a SAML save sends, from the way chosen alone, so a URL typed earlier never rides along with a file. A file goes
     * as metadata_file (an upload, apps/team/sso_views.py saml_save), pasted text as metadata_xml.
     */
    fun samlSave(
        form: SamlForm,
        file: MetadataFile?,
    ): SamlSave {
        var subject = "nameid"
        if (form.subject == "attribute") {
            val name = form.attribute.trim()
            if (name.isEmpty()) return SamlSave.Refused(R.string.team_security_attribute_missing)
            subject = "attribute:$name"
        }
        val source = "subject_source" to subject
        return when (form.way) {
            "file" -> {
                if (file == null) return SamlSave.Send(listOf("metadata_xml" to form.xml, source), null)
                if (file.bytes.size > MAX_METADATA_BYTES) return SamlSave.Refused(R.string.team_security_file_too_large)
                SamlSave.Send(listOf(source), TeamRequests.Upload("metadata_file", file.name, "application/xml", file.bytes))
            }
            "hand" ->
                SamlSave.Send(
                    listOf(
                        "entity_id" to form.entityId.trim(),
                        "sign_in_url" to form.signInUrl.trim(),
                        "certificate" to form.certificate,
                        source,
                    ),
                    null,
                )
            else -> SamlSave.Send(listOf("metadata_url" to form.url.trim(), source), null)
        }
    }

    /** A metadata file as the picker gave it: read, too large to send, or not readable. */
    sealed interface FileRead {
        class File(
            val file: MetadataFile,
        ) : FileRead

        data object TooLarge : FileRead

        data object Unreadable : FileRead
    }

    /**
     * Reads a metadata file the picker gave through the content resolver, never more than one byte past the limit: a file
     * whose size is known to be larger is refused before it is opened, and one whose size isn't known is read up to the
     * limit and one byte more, then refused. Its bytes are then never held.
     */
    fun readMetadataFile(
        name: String,
        size: Long?,
        open: () -> InputStream?,
    ): FileRead {
        if (size != null && size > MAX_METADATA_BYTES) return FileRead.TooLarge
        return try {
            val stream = open() ?: return FileRead.Unreadable
            stream.use {
                val buffer = ByteArray(MAX_METADATA_BYTES + 1)
                var count = 0
                while (count < buffer.size) {
                    val read = it.read(buffer, count, buffer.size - count)
                    if (read < 0) break
                    count += read
                }
                if (count > MAX_METADATA_BYTES) FileRead.TooLarge else FileRead.File(MetadataFile(name, buffer.copyOf(count)))
            }
        } catch (_: IOException) {
            FileRead.Unreadable
        } catch (_: SecurityException) {
            FileRead.Unreadable
        }
    }

    /** The SAML form as Change opens it: what was saved, its metadata address's way when it has one, else the file's. */
    fun samlForm(provider: Provider): SamlForm {
        val attribute = subjectAttribute(provider.subjectSource)
        return SamlForm(
            way = if (provider.providerMetadataUrl != null) "url" else "file",
            url = provider.providerMetadataUrl.orEmpty(),
            entityId = provider.issuer.orEmpty(),
            signInUrl = provider.signInUrl.orEmpty(),
            subject = if (attribute.isEmpty()) "nameid" else "attribute",
            attribute = attribute,
        )
    }

    /** The attribute a saved subject_source names, or "" for the NameID. */
    fun subjectAttribute(source: String?): String = source?.takeIf { it.startsWith("attribute:") }?.removePrefix("attribute:").orEmpty()

    // ===== The test sign in =====

    /**
     * The test row: not tried, worked (with the email the provider gave, and why that email wouldn't let a teammate join),
     * or didn't work in the server's words. Without a saved provider it says to save one first.
     */
    fun testLines(
        provider: Provider?,
        formats: Formats,
    ): List<Line> {
        if (provider == null || !provider.saved) return listOf(ours(R.string.team_security_save_first))
        val test = provider.test
        val date = test.date
        if (test.state == "worked" && date != null) {
            val day = value(formats.day(date))
            val email = test.email
            val worked =
                if (email != null) {
                    ours(R.string.team_security_worked_for, day, Arg.Text(email), tone = Tone.GOOD)
                } else {
                    ours(R.string.team_security_worked, day, tone = Tone.GOOD)
                }
            return listOfNotNull(worked, test.emailNote?.let { Line(server = it, tone = Tone.WAIT) })
        }
        if (test.state == "failed" && date != null) {
            val day = value(formats.day(date))
            val message = test.message
            return listOf(
                if (message != null) {
                    ours(R.string.team_security_failed_because, day, value(message), tone = Tone.BAD)
                } else {
                    ours(R.string.team_security_failed, day, tone = Tone.BAD)
                },
            )
        }
        return listOf(ours(R.string.team_security_not_tried))
    }

    /** The address "Try it" opens: the owner's, once saved, and only https with a host. */
    fun testAddress(
        provider: Provider?,
        mode: Mode,
    ): String? {
        if (!mode.changes || provider == null || !provider.saved) return null
        val address = provider.testUrl ?: return null
        val uri =
            try {
                java.net.URI(address)
            } catch (_: java.net.URISyntaxException) {
                return null
            }
        if (!uri.scheme.equals("https", ignoreCase = true) || uri.host.isNullOrEmpty()) return null
        return address
    }

    /** The test sign in started by "Try it": when, and the date of the test the read carried then. */
    data class Watch(
        val started: Long,
        val before: String?,
    )

    /** Whether the tab still waits on a test it started: at most 10 minutes, until the read carries a newer test. */
    fun testWaiting(
        watch: Watch?,
        read: Read?,
        now: Long,
    ): Boolean {
        if (watch == null) return false
        if (now - watch.started > TEST_WATCH_MILLIS) return false
        val date = read?.provider?.test?.dateText ?: return true
        return date == watch.before
    }

    // ===== What each change sends =====

    /** One change the tab sends, each to its endpoint under /team/sso (apps/team/sso_views.py); each answer is the whole read. */
    sealed interface Change {
        /** The control it belongs to: its refusal shows there, and it stays off while the change is out. */
        val key: String

        data class AddDomain(
            val domain: String,
        ) : Change {
            override val key get() = "add"
        }

        data class Verify(
            val domainId: Long,
        ) : Change {
            override val key get() = "verify:$domainId"
        }

        data class RemoveDomain(
            val domainId: Long,
        ) : Change {
            override val key get() = "remove_domain:$domainId"
        }

        data class ChooseProtocol(
            val kind: String,
        ) : Change {
            override val key get() = "protocol"
        }

        class SaveOidc(
            val params: List<Pair<String, String>>,
        ) : Change {
            override val key get() = "oidc"
        }

        class SaveSaml(
            val params: List<Pair<String, String>>,
            val upload: TeamRequests.Upload?,
        ) : Change {
            override val key get() = "saml"
        }

        data object RemoveProvider : Change {
            override val key get() = "remove_provider"
        }

        /** Who joins at their first sign in (TeamSecurityPolicy.kt); turning on what is on changes nothing. */
        data class Joining(
            val on: Boolean,
        ) : Change {
            override val key get() = "joining"
        }

        data class RequireSso(
            val on: Boolean,
        ) : Change {
            override val key get() = "require"
        }

        /** The session length: a whole number of days, or empty for no limit. */
        data class SessionDays(
            val days: String,
        ) : Change {
            override val key get() = "session_days"
        }

        /** A SCIM token, whose one answer carries it beside the read. */
        data object ScimToken : Change {
            override val key get() = "scim_token"
        }

        data object ScimOff : Change {
            override val key get() = "scim_off"
        }
    }

    fun readRequest(teamId: Long) = TeamRequests.Request("/team/sso", listOf("team_id" to teamId.toString()), post = false)

    /**
     * Each change's request. A change the server would refuse if it came twice (an add is already listed, a verify too
     * soon, a removal finds nothing) goes out once, so the network client's retry after a lost answer can't send it again.
     */
    fun request(
        change: Change,
        teamId: Long,
    ): TeamRequests.Request {
        val team = listOf("team_id" to teamId.toString())
        return when (change) {
            is Change.AddDomain -> TeamRequests.Request("/team/sso/domains/add", team + ("domain" to change.domain), retry = false)
            is Change.Verify ->
                TeamRequests.Request("/team/sso/domains/verify", team + ("domain_id" to change.domainId.toString()), retry = false)
            is Change.RemoveDomain ->
                TeamRequests.Request("/team/sso/domains/remove", team + ("domain_id" to change.domainId.toString()), retry = false)
            is Change.ChooseProtocol -> TeamRequests.Request("/team/sso/provider", team + ("protocol" to change.kind))
            is Change.SaveOidc -> TeamRequests.Request("/team/sso/oidc", team + change.params)
            is Change.SaveSaml -> TeamRequests.Request("/team/sso/saml", team + change.params, upload = change.upload)
            Change.RemoveProvider -> TeamRequests.Request("/team/sso/remove", team, retry = false)
            // TeamSecurityRules.kt: each of these sent again after a lost answer leaves things as the first one did (a
            // second token stops the first, which nobody saw), so they keep the network client's retry. days is always
            // sent, empty for no limit, since the server refuses a missing one.
            is Change.Joining -> TeamRequests.Request("/team/sso/joining", team + ("join_on_sign_in" to change.on.toString()))
            is Change.RequireSso -> TeamRequests.Request("/team/sso/require", team + ("on" to change.on.toString()))
            is Change.SessionDays -> TeamRequests.Request("/team/sso/session_days", team + ("days" to change.days))
            Change.ScimToken -> TeamRequests.Request("/team/sso/scim_token", team)
            Change.ScimOff -> TeamRequests.Request("/team/sso/scim_off", team)
        }
    }

    // ===== The setup help =====

    /** One provider's short setup help: where to go there, each of its fields with the NewsBlur detail to paste, what else. */
    data class Help(
        val name: String,
        val where: List<Line>,
        /** The provider's own name for each field, with the newsblur_details key it takes. */
        val fields: List<Pair<String, String>>,
        val settings: List<Line>,
        val metadata: List<Line>,
    )

    /** The help for one SAML provider. Product names, menu paths, field names and values stay as the provider prints them. */
    fun help(provider: String): Help? {
        fun go(
            product: String,
            path: String,
        ) = ours(R.string.team_security_help_go, value(product), value(path))

        fun set(
            field: String,
            to: String,
            other: String? = null,
        ) = if (other == null) {
            ours(R.string.team_security_help_set, value(field), value(to))
        } else {
            ours(R.string.team_security_help_set_or, value(field), value(to), value(other))
        }
        return when (provider) {
            "okta" ->
                Help(
                    "Okta",
                    listOf(go("Okta", "Applications › Create App Integration › SAML 2.0")),
                    listOf("Single sign-on URL" to "acs_url", "Audience URI (SP Entity ID)" to "entity_id"),
                    listOf(
                        set("Name ID format", "EmailAddress", "Persistent"),
                        set("Application username", "Email", "Okta username"),
                        ours(R.string.team_security_help_attribute, value("email"), value("user.email")),
                    ),
                    listOf(ours(R.string.team_security_help_okta_metadata, value("Sign On"))),
                )
            "entra" ->
                Help(
                    "Microsoft Entra ID",
                    listOf(
                        go("Microsoft Entra ID", "Enterprise applications › New application › Create your own › SAML"),
                        ours(R.string.team_security_help_fill, value("Basic SAML Configuration")),
                    ),
                    listOf("Identifier (Entity ID)" to "entity_id", "Reply URL" to "acs_url", "Sign on URL" to "sign_on_url"),
                    listOf(
                        ours(R.string.team_security_help_claim, value("Attributes and Claims")),
                        ours(R.string.team_security_help_object_id),
                    ),
                    listOf(ours(R.string.team_security_help_metadata_is, value("App Federation Metadata Url"))),
                )
            "google" ->
                Help(
                    "Google Workspace",
                    listOf(go("Google Workspace", "Admin console › Apps › Web and mobile apps › Add custom SAML app")),
                    listOf("ACS URL" to "acs_url", "Entity ID" to "entity_id", "Start URL" to "sign_on_url"),
                    listOf(set("Name ID format", "EMAIL"), set("Name ID", "Primary email")),
                    listOf(ours(R.string.team_security_help_google_file), ours(R.string.team_security_help_turn_on)),
                )
            "onelogin" ->
                Help(
                    "OneLogin",
                    listOf(go("OneLogin", "Applications › SAML Custom Connector (Advanced)")),
                    listOf(
                        "Audience (EntityID)" to "entity_id",
                        "Recipient" to "acs_url",
                        "ACS (Consumer) URL" to "acs_url",
                        "ACS URL Validator" to "acs_url_pattern",
                        "Login URL" to "sign_on_url",
                    ),
                    listOf(set("SAML signature element", "Both", "Assertion")),
                    listOf(ours(R.string.team_security_help_metadata_on_tab, value("Issuer URL"), value("SSO"))),
                )
            else -> null
        }
    }
}
