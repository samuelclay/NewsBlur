package com.newsblur.team

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamSecurityRules.Line
import com.newsblur.team.TeamSecurityRules.Mode
import com.newsblur.team.TeamSecurityRules.Read
import com.newsblur.team.TeamSecurityRules.Tone

/**
 * TeamSecurityPolicy.kt: the rules of the Security tab's second half (TeamSecurityPolicyViews.kt), kept apart from its
 * drawing so Test_TeamSecurity.kt can check them: who joins at their first sign in, whether the team requires single
 * sign-on, how long teammates stay signed in, and SCIM provisioning, each as GET /team/sso sends it (the single sign-on
 * client contract: "GET /team/sso gains joining", "require_sso", "session_length" and "scim"). The rules and the words are
 * iOS's (clients/ios/Classes/TeamSecurityPolicy.swift) and the web's (media/js/newsblur/common/team_security.js). Every
 * amount the server words is shown as it was sent; the app works out and formats none of them.
 */
object TeamSecurityPolicy {
    /** The SCIM setup help's providers (team_security.js SCIM_HELP_PROVIDERS). */
    val SCIM_HELP = listOf("scim_okta", "scim_entra")

    /** Where the field goes in the days sentence, "[30] days": a character no language writes. */
    const val DAYS_MARKER = ""

    // ===== The read =====

    /** Who joins at their first sign in. The sentences that hold amounts are the owner's alone and shown exactly as sent. */
    data class Joining(
        val on: Boolean,
        /** The team's maximum size, owner included. */
        val seatLimit: Int?,
        /** What joiners cost, in the server's words (the owner's alone). */
        val message: String?,
        /** The question before turning it on, in the server's words (the owner's alone). */
        val confirmMessage: String?,
    )

    /** Whether the team requires single sign-on. Everything but on is the owner's alone. */
    data class Require(
        val on: Boolean,
        val since: Long?,
        val by: String?,
        val covered: Int?,
        val unlinked: Int?,
        val canTurnOn: Boolean,
        /** Why it can't be turned on now, each in the server's words, in the order sent. */
        val reasons: List<String>,
        val needsTest: Boolean,
        val needsTestMessage: String?,
        val confirmMessage: String?,
        val offConfirmMessage: String?,
    )

    /** How long teammates stay signed in. */
    data class Sessions(
        /** The limit in days, or null for no limit. */
        val days: Int?,
        val minDays: Int?,
        val maxDays: Int?,
        /** The owner may set it now: the server says so and sent the range to check it against. */
        val canChange: Boolean,
        val hint: String?,
        /** Why it can't be set yet, in the server's words (no_connection, before a protocol is chosen). */
        val refusal: String?,
    )

    /** SCIM provisioning, which the server sends the owner alone; a manager reads null. The token itself is never in a read. */
    data class Scim(
        val on: Boolean,
        /** The token's last four characters. */
        val tokenHint: String?,
        val tokenDate: Long?,
        val tokenBy: String?,
        /** When the provider last sent a request. */
        val lastRequest: Long?,
        val baseUrl: String?,
        val people: Int,
        val signedIn: Int,
        val canChange: Boolean,
        /** Why no token can be made yet, in the server's words (provider_not_saved). */
        val refusal: String?,
    )

    private fun text(
        json: JsonObject,
        key: String,
    ): String? = TeamSecurityRules.text(json, key)

    /** A boolean the server sent, or null for anything else, so a missing switch is never guessed. */
    private fun flag(
        json: JsonObject,
        key: String,
    ): Boolean? = json.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean

    /** A whole number of zero or more the server sent, or null for null, a boolean, a fraction, text or anything else. */
    fun whole(
        json: JsonObject,
        key: String,
    ): Int? {
        val primitive = json.get(key)?.takeIf { it.isJsonPrimitive }?.asJsonPrimitive ?: return null
        if (!primitive.isNumber) return null
        val number =
            try {
                primitive.asBigDecimal
            } catch (_: NumberFormatException) {
                return null
            }
        if (number.signum() < 0) return null
        return try {
            number.intValueExact()
        } catch (_: ArithmeticException) {
            null
        }
    }

    private fun date(
        json: JsonObject,
        key: String,
    ): Long? = TeamDialogRules.parseDate(text(json, key))

    /** An object the server sent under key, or null. */
    private fun child(
        json: JsonObject,
        key: String,
    ): JsonObject? = json.get(key)?.takeIf { it.isJsonObject }?.asJsonObject

    private fun objectOf(element: JsonElement?): JsonObject? = element?.takeIf { it.isJsonObject }?.asJsonObject

    /** null, and the group left out, unless the switch's own value is a boolean. */
    fun joining(element: JsonElement?): Joining? {
        val json = objectOf(element) ?: return null
        val on = flag(json, "join_on_sign_in") ?: return null
        return Joining(on, whole(json, "seat_limit"), text(json, "message"), text(json, "confirm_message"))
    }

    fun requireSso(element: JsonElement?): Require? {
        val json = objectOf(element) ?: return null
        val on = flag(json, "on") ?: return null
        val reasons =
            json
                .get("reasons")
                ?.takeIf { it.isJsonArray }
                ?.asJsonArray
                ?.mapNotNull { reason -> objectOf(reason)?.let { text(it, "message") } }
                .orEmpty()
        return Require(
            on = on,
            since = date(json, "since"),
            by = child(json, "by")?.let { text(it, "username") },
            covered = whole(json, "covered"),
            unlinked = whole(json, "unlinked"),
            canTurnOn = flag(json, "can_turn_on") == true,
            reasons = reasons,
            needsTest = flag(json, "needs_test") == true,
            needsTestMessage = text(json, "needs_test_message"),
            confirmMessage = text(json, "confirm_message"),
            offConfirmMessage = text(json, "off_confirm_message"),
        )
    }

    /** null, and the group left out, unless days is null (no limit) or a whole number of one or more. */
    fun sessions(element: JsonElement?): Sessions? {
        val json = objectOf(element) ?: return null
        val sent = json.get("days") ?: return null
        val days =
            if (sent.isJsonNull) {
                null
            } else {
                whole(json, "days")?.takeIf { it >= 1 } ?: return null
            }
        val min = whole(json, "min_days")
        val max = whole(json, "max_days")
        return Sessions(
            days = days,
            minDays = min,
            maxDays = max,
            canChange = flag(json, "can_change") == true && min != null && max != null,
            hint = text(json, "hint"),
            refusal = child(json, "refusal")?.let { text(it, "message") },
        )
    }

    fun scim(element: JsonElement?): Scim? {
        val json = objectOf(element) ?: return null
        val on = flag(json, "on") ?: return null
        return Scim(
            on = on,
            tokenHint = text(json, "token_hint"),
            tokenDate = date(json, "token_date"),
            tokenBy = child(json, "token_by")?.let { text(it, "username") },
            lastRequest = date(json, "last_request_date"),
            baseUrl = text(json, "base_url"),
            people = whole(json, "people") ?: 0,
            signedIn = whole(json, "signed_in") ?: 0,
            canChange = flag(json, "can_change") == true,
            refusal = child(json, "refusal")?.let { text(it, "message") },
        )
    }

    // ===== Lines =====

    private fun ours(
        text: Int,
        vararg args: Arg,
        tone: Tone = Tone.NONE,
    ) = Line(ours = Sentence(text, args = args.toList()), tone = tone)

    private fun counted(
        plural: Int,
        quantity: Int,
        vararg args: Arg,
    ) = Line(ours = Sentence(plural = plural, quantity = quantity, args = args.toList()))

    private fun value(text: String) = Arg.Text(text, bold = false)

    // ===== Joining =====

    /** The Joining group (team_security.js joining_view): the switch as shown, the hint for it, and what follows it. */
    data class JoiningView(
        val on: Boolean,
        val hint: Sentence,
        val lines: List<Line>,
        /** "Change the maximum size", which goes to Billing: the owner's, with the server's sentence about cost. */
        val changeSize: Boolean,
    )

    /**
     * The owner reads the server's own sentence about cost, which holds every amount, and the way to the maximum size;
     * anyone else reads the maximum size alone. pending is a choice whose change is still out, shown meanwhile.
     */
    fun joiningView(
        joining: Joining,
        owner: Boolean,
        pending: Boolean?,
        teamName: String,
    ): JoiningView {
        val on = pending ?: joining.on
        val lines = mutableListOf<Line>()
        val message = joining.message?.takeIf { owner }
        val limit = joining.seatLimit
        if (message != null) {
            lines += Line(server = message)
        } else if (limit != null && limit > 0) {
            lines += ours(R.string.team_security_max_size, Arg.Number(limit))
        }
        val hint =
            if (on) {
                Sentence(R.string.team_security_join_hint_on, args = listOf(value(teamName)))
            } else {
                Sentence(R.string.team_security_join_hint_off)
            }
        return JoiningView(on, hint, lines, changeSize = message != null)
    }

    /** Whether Joining's On or Off can be pressed: On only with the server's question to ask, neither while a change is out. */
    fun joiningOpen(
        joining: Joining,
        on: Boolean,
        mode: Mode,
        busy: Boolean,
    ): Boolean = mode.changes && !busy && (!on || joining.confirmMessage != null)

    // ===== Require single sign-on =====

    /** The Require single sign-on group (team_security.js require_view). */
    data class RequireView(
        val on: Boolean,
        val canTurnOn: Boolean,
        /** The things to do first, while it is off and can't be turned on. */
        val reasons: List<Line>,
        val lines: List<Line>,
    )

    /** The owner may turn it on now: it is off and the server says it can be. */
    fun canTurnOn(
        require: Require,
        owner: Boolean,
    ): Boolean = owner && !require.on && require.canTurnOn

    /**
     * While it is off and the server says it can't turn on, the reasons it gave are the things to do first, in its order.
     * Once it is on, the owner reads since when and by whom, how many teammates it covers, how many of them haven't signed
     * in through the provider yet, and the server's caution when the provider needs a new test. Anyone else reads only
     * whether it is on.
     */
    fun requireView(
        require: Require,
        owner: Boolean,
        pending: Boolean?,
        formats: TeamSecurityRules.Formats,
    ): RequireView {
        val lines = mutableListOf<Line>()
        if (require.on && owner) {
            require.since?.let { since ->
                val day = value(formats.day(since))
                lines += require.by?.let { ours(R.string.team_security_on_since_by, day, Arg.Text(it)) }
                    ?: ours(R.string.team_security_on_since, day)
            }
            require.covered?.let { lines += counted(R.plurals.team_security_covers, it, Arg.Number(it)) }
            require.unlinked?.takeIf { it > 0 }?.let { lines += counted(R.plurals.team_security_unlinked, it, Arg.Number(it)) }
            val caution = require.needsTestMessage
            if (require.needsTest && caution != null) lines += Line(server = caution, tone = Tone.WAIT)
        }
        val canTurnOn = canTurnOn(require, owner)
        val reasons = if (owner && !require.on && !canTurnOn) require.reasons.map { Line(server = it, tone = Tone.WAIT) } else emptyList()
        return RequireView(pending ?: require.on, canTurnOn, reasons, lines)
    }

    /** Whether Require's On or Off can be pressed: each only with the server's question to ask, On only once it can turn on. */
    fun requireOpen(
        require: Require,
        view: RequireView,
        on: Boolean,
        mode: Mode,
        busy: Boolean,
    ): Boolean {
        if (!mode.changes || busy) return false
        return if (on) (view.on || view.canTurnOn) && require.confirmMessage != null else require.offConfirmMessage != null
    }

    // ===== Sessions =====

    /** Digits typed on an Arabic or Persian keyboard, as the digits they are. */
    fun westernDigits(text: String): String =
        text
            .map { char ->
                when (char) {
                    in '٠'..'٩' -> '0' + (char - '٠')
                    in '۰'..'۹' -> '0' + (char - '۰')
                    else -> char
                }
            }.joinToString("")

    /** A whole number of ASCII digits, or null. */
    private fun typedDays(text: String): Int? {
        val typed = westernDigits(text).trim()
        if (typed.isEmpty() || typed.any { it !in '0'..'9' }) return null
        return typed.toIntOrNull()
    }

    /** What the days field sends, or the sentence it is refused with in the app, never sent. */
    sealed interface DaysChoice {
        data class Send(
            val days: String,
        ) : DaysChoice

        data class Refused(
            val sentence: Sentence,
        ) : DaysChoice
    }

    /**
     * What the field sends (contract, POST /team/sso/session_days): an empty days for no limit, never left out, since the
     * server refuses a missing one; a whole number from min to max; anything else is refused here in the server's own
     * words and never sent.
     */
    fun sessionDays(
        text: String,
        min: Int,
        max: Int,
    ): DaysChoice {
        if (westernDigits(text).isBlank()) return DaysChoice.Send("")
        val days = typedDays(text)
        if (days != null && days in min..max) return DaysChoice.Send(days.toString())
        return DaysChoice.Refused(Sentence(R.string.team_security_days_range, args = listOf(Arg.Number(min), Arg.Number(max))))
    }

    /** The saved limit as the field shows it: its number, or empty for no limit. */
    fun daysText(sessions: Sessions): String = sessions.days?.toString().orEmpty()

    /**
     * The words around the field, "[30] days": one sentence in every language, split where the field goes and worded for
     * the number in it. Empty, or not a whole number, reads as no number. words gives the plural with DAYS_MARKER in it.
     */
    fun daysWords(
        text: String,
        words: (Int) -> String,
    ): Pair<String, String> {
        val message = words(typedDays(text) ?: 0)
        val at = message.indexOf(DAYS_MARKER)
        if (at < 0) return "" to message
        return message.substring(0, at) to message.substring(at + DAYS_MARKER.length)
    }

    /** How long teammates stay signed in, as a sentence: a manager's whole row, and an ended plan's. */
    fun sessionLine(days: Int?): Line {
        if (days == null) return ours(R.string.team_security_no_session_limit)
        return counted(R.plurals.team_security_signed_out_after, days, Arg.Number(days))
    }

    /** Whether the days can be typed in and saved: the owner, while the server takes them and no change of them is out. */
    fun daysOpen(
        sessions: Sessions,
        mode: Mode,
        busy: Boolean,
    ): Boolean = mode.changes && sessions.canChange && sessions.refusal == null && !busy

    // ===== SCIM =====

    /** SCIM is the owner's alone: a manager's read has none, and a manager's tab has no such group. */
    fun scimShown(
        read: Read?,
        role: String?,
    ): Boolean = read?.scim != null && role == TeamDialogRules.ROLE_OWNER

    /** How long ago, as the dialog says it ("just now", "3 minutes ago"). */
    private fun ago(seconds: Long): Arg =
        when (val ago = TeamReadStatus.ago(seconds)) {
            TeamReadStatus.Ago.JustNow -> Arg.Res(R.string.team_read_just_now, bold = false)
            is TeamReadStatus.Ago.Minutes -> Arg.Plural(R.plurals.team_read_minutes_ago, ago.count.toInt())
            is TeamReadStatus.Ago.Hours -> Arg.Plural(R.plurals.team_read_hours_ago, ago.count.toInt())
            is TeamReadStatus.Ago.Days -> Arg.Plural(R.plurals.team_read_days_ago, ago.count.toInt())
        }

    /**
     * Off, or on with when and by whom its token was made and the token's last four characters, then when the provider
     * last sent a request, as the dialog says how long ago. Without the token's date or its hint the line says only "On.",
     * never a sentence with a gap where a value should be.
     */
    fun scimLines(
        scim: Scim,
        now: Long,
        formats: TeamSecurityRules.Formats,
    ): List<Line> {
        if (!scim.on) return listOf(ours(R.string.team_security_scim_off))
        val date = scim.tokenDate
        val hint = scim.tokenHint
        val made =
            if (date != null && hint != null) {
                val day = value(formats.day(date))
                scim.tokenBy?.let { ours(R.string.team_security_token_made_by, day, Arg.Text(it), value(hint)) }
                    ?: ours(R.string.team_security_token_made, day, value(hint))
            } else {
                ours(R.string.team_security_scim_on)
            }
        val used =
            scim.lastRequest?.let { ours(R.string.team_security_last_used, ago((now - it) / 1000)) }
                ?: ours(R.string.team_security_not_used)
        return listOf(made, used)
    }

    /** How many people the directory sent and how many of them have signed in, or null while it has sent nobody. */
    fun scimPeople(scim: Scim): Line? {
        if (scim.people <= 0) return null
        return counted(R.plurals.team_security_scim_people, scim.people, Arg.Number(scim.people), Arg.Number(scim.signedIn))
    }

    /** Whether "Make a token" or "Make a new token" can be pressed. */
    fun scimTokenOpen(
        scim: Scim,
        mode: Mode,
        busy: Set<String>,
    ): Boolean =
        mode.changes && scim.canChange && scim.refusal == null &&
            TeamSecurityRules.Change.ScimToken.key !in busy && TeamSecurityRules.Change.ScimOff.key !in busy

    /**
     * Whether an open token's sheet stays once the tab keeps this read (team_security.js token_stays). A read holds no
     * token, so one that comes while the sheet is open, in any order with other answers, leaves it open while it says SCIM
     * is on and the reader can still change things, the one mode the sheet is drawn in. One that says SCIM is off, carries
     * no scim, or leaves the reader unable to change things (the plan ended, the Premium Team preview, a manager) closes
     * it, so the token is never held without its sheet.
     */
    fun tokenStays(
        read: Read,
        mode: Mode,
    ): Boolean = read.scim?.on == true && mode.changes

    /**
     * What the token's row says where it shows a refusal (team_security.js token_notices): the server's reason no token
     * can be made yet, and, while missed (TeamSecuritySource.tokenMissed), that a new token was made the app never showed,
     * so the one before it has stopped working.
     */
    fun tokenNotices(
        scim: Scim,
        missed: Boolean,
    ): List<Line> =
        listOfNotNull(
            scim.refusal?.let { Line(server = it, tone = Tone.WAIT) },
            ours(R.string.team_security_token_missed, tone = Tone.WAIT).takeIf { missed },
        )

    /**
     * Whether a kept read shows a token made since a token request the app never heard back from, or one a dialog that is
     * gone had out (TeamSecuritySource.checkTokenHint, team_security.js token_made_since): SCIM on with a token hint other
     * than the one the tab showed as that request went out ("" when SCIM was off). The same hint, none, or SCIM off: no
     * token was made.
     */
    fun tokenMadeSince(
        askedHint: String,
        read: Read,
    ): Boolean {
        val hint = read.scim?.takeIf { it.on }?.tokenHint
        return !hint.isNullOrEmpty() && hint != askedHint
    }

    // ===== The setup help =====

    /**
     * Whether a setup help can stay open with this read: a SAML provider's while a SAML provider is chosen, SCIM's while the
     * owner's SCIM group is drawn, neither in the Premium Team preview.
     */
    fun helpOpen(
        name: String,
        read: Read?,
        mode: Mode,
        role: String?,
    ): Boolean {
        if (name in SCIM_HELP) return !mode.disabled && scimShown(read, role)
        return TeamSecurityRules.helpOpen(read, mode)
    }

    /**
     * SCIM at Okta and Microsoft Entra ID (contract, SCIM "Setting it up at the provider"; team_security.js scim_okta and
     * scim_entra): where the base URL goes, where the token goes, what to turn on, that the unique identifier must be the
     * person's work email, and to turn group provisioning off. Names, paths and values stay as the provider prints them,
     * as values of the sentences around them. Its one field takes the SCIM base URL (base_url).
     */
    fun scimHelp(name: String): TeamSecurityRules.Help? {
        fun openApp(
            product: String,
            place: String,
            path: String,
        ) = ours(R.string.team_security_scim_help_open, value(product), value(place), value(path))

        fun set(
            field: String,
            to: String,
        ) = ours(R.string.team_security_help_set, value(field), value(to))
        val workEmail = ours(R.string.team_security_scim_help_work_email, value("userName"))
        return when (name) {
            "scim_okta" ->
                TeamSecurityRules.Help(
                    "Okta",
                    listOf(
                        openApp("Okta", "Applications", "General › App Settings"),
                        ours(R.string.team_security_scim_help_turn_on, value("Enable SCIM provisioning")),
                        ours(R.string.team_security_scim_help_then, value("Provisioning › Integration")),
                    ),
                    listOf("SCIM connector base URL" to "base_url"),
                    listOf(
                        set("Unique identifier field for users", "userName"),
                        ours(
                            R.string.team_security_scim_help_actions,
                            value("Supported provisioning actions"),
                            value("Push New Users"),
                            value("Push Profile Updates"),
                            value("Push Groups"),
                        ),
                        set("Authentication Mode", "HTTP Header"),
                        ours(R.string.team_security_scim_help_paste, value("Authorization")),
                        ours(
                            R.string.team_security_scim_help_then_on,
                            value("Provisioning › To App"),
                            value("Create Users"),
                            value("Update User Attributes"),
                            value("Deactivate Users"),
                        ),
                    ),
                    listOf(
                        workEmail,
                        ours(R.string.team_security_scim_help_tab, value("Sign On"), value("Application username format"), value("Email")),
                    ),
                )
            "scim_entra" ->
                TeamSecurityRules.Help(
                    "Microsoft Entra ID",
                    listOf(
                        openApp("Microsoft Entra ID", "Enterprise applications", "Provisioning"),
                        set("Provisioning Mode", "Automatic"),
                    ),
                    listOf("Tenant URL" to "base_url"),
                    listOf(
                        ours(R.string.team_security_scim_help_paste_press, value("Secret Token"), value("Test Connection")),
                        ours(R.string.team_security_scim_help_turn_off, value("Mappings"), value("Provision Microsoft Entra ID Groups")),
                        set("Provisioning Status", "On"),
                    ),
                    listOf(
                        workEmail,
                        ours(R.string.team_security_scim_help_map, value("userPrincipalName"), value("userName"), value("mail")),
                    ),
                )
            else -> null
        }
    }

    /** The value a SCIM help's field takes: the SCIM base URL, exactly as sent. */
    fun scimHelpValue(
        read: Read?,
        key: String,
    ): String? = if (key == "base_url") read?.scim?.baseUrl else null
}
