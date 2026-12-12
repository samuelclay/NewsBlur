package com.newsblur.team

import android.content.Context
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.newsblur.BuildConfig
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamSecurityFixtures.kt: canned single sign-on that shows, in a debug build only, the Security tab's states the local
 * demo team can't reach without changing its plan (iOS's TeamSecurityFixtures.swift): "empty", "domains" (one in each
 * state), "full" and "full-one" (at the domain limit), "saml-new", "oidc-new", "oidc-nosecrets", "saml" (saved, with a
 * certificate warning, a test that worked with a caution, and SCIM on), "saml-failing", "oidc" (saved), "ended" (an
 * Enterprise plan that ended, with saved values in every group) and "readfail". The second half's (iOS's i3 states):
 * "a3-off" (joining off, Require off and able to turn on, no session limit, SCIM off), "a3-on" (joining on, Require on
 * for 12 teammates with 4 not yet signed in through it, a 30 day limit, SCIM on and used 3 minutes ago, 14 people),
 * "a3-caution" (Require on for 1 teammate with the caution that the provider needs a test, a 1 day limit, SCIM on and
 * never used, 1 person) and "a3-blocked" (no provider and no verified domain: Require's reasons, and joining, the
 * session length and a token refused). "closing" makes leaving close the viewer's account (leaving_closes_account on
 * GET /team/, for anyone but the owner), and, for the owner and managers, removing the first member close theirs, with
 * every removal signing the person out (removal_closes_account, removal_signs_out). The personal email's states (iOS's
 * pe-* states) make the team one that requires single sign-on (personal_email on GET /team/, the member line) and answer
 * GET /team/sso/personal_email and its changes here: "pe-asked", "pe-asked-made" (an account single sign-on made),
 * "pe-waiting", "pe-confirmed", "pe-replacing" (a confirmed address and another waiting) and "pe-held" (not asked, an
 * address held); any other state answers not asked with nothing held. Addresses are on home.example; no link is mailed.
 * "activity" answers the Activity log with one entry for each single sign-on sentence (activity).
 * A SCIM token is made-up-scim-token-1031, then 1032, never a real token's form.
 * A debug build reads the state while the app's own files hold
 * team_security_fixture, written with adb run-as, which only a debug build allows; a release build never looks, since
 * state() answers null whenever BuildConfig.DEBUG is false, a constant R8 folds, leaving the rest of this file unreached.
 * GET /team/ still comes from the server, read as Premium Team Enterprise; GET /team/sso and every change under
 * /team/sso are answered here, shaped for the reader's real role as the server shapes them, and nothing else is sent.
 * Every value is plainly made up: example domains, a hint of 8f2c, and no typed secret is ever kept.
 */
object TeamSecurityFixtures {
    private const val FILE = "team_security_fixture"

    // TeamSecurityFixtures.kt: the server's sentences in English, as the contract gives them.
    private const val EXPIRING = "That certificate expires on Jan 2, 2027. Ask your provider for the new one soon."
    private const val UNVERIFIED =
        "Your provider didn't mark this email as verified, so people who sign in like this can't join your team."
    private const val PUBLIC = "gmail.com is a public email provider, so it can't belong to a team."
    private const val NOT_FOUND = "That domain wasn't found."
    private const val NOT_YET = "We didn't find the record yet. Check its name and value, then try again in a few minutes."
    private const val BAD_URL = "That isn't a metadata URL. It starts with https://."

    fun state(context: Context): String? =
        if (BuildConfig.DEBUG) {
            File(context.filesDir, FILE)
                .takeIf { it.exists() }
                ?.readText()
                ?.trim()
                ?.takeIf { it.isNotEmpty() }
        } else {
            null
        }

    /** The requests this fixture answers: the Security tab's read and its changes. */
    fun answers(request: TeamRequests.Request): Boolean = request.path == "/team/sso" || request.path.startsWith("/team/sso/")

    /**
     * GET /team/ with the team read as Premium Team Enterprise; with "closing", the viewer's leaving closes an account
     * single sign-on made (leaving_closes_account), as the server says it to anyone but the owner.
     */
    fun enterprise(
        answer: TeamApi.Answer,
        state: String,
    ): TeamApi.Answer {
        val body = answer.body?.deepCopy() ?: return answer
        val team = body.get("team") as? JsonObject
        team?.addProperty("plan", "team_enterprise")
        val role = team?.get("role")?.takeIf { it.isJsonPrimitive }?.asString
        if (state == "closing" && role != TeamDialogRules.ROLE_OWNER) {
            val name = team?.get("name")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
            team?.addProperty(
                "leaving_closes_account",
                "This account was made by $name's single sign-on, so leaving closes it. Your sites and folders are kept.",
            )
        }
        // TeamSecurityFixtures.kt: in "closing", removing the first member closes their account, which single sign-on
        // made, and a removal signs anyone out everywhere: the owner's and managers' keys (contract "Closed accounts").
        if (state == "closing" && (role == TeamDialogRules.ROLE_OWNER || role == TeamDialogRules.ROLE_MANAGER)) {
            val first =
                (team?.get("members") as? JsonArray)
                    ?.mapNotNull { it.takeIf { member -> member.isJsonObject }?.asJsonObject }
                    ?.firstOrNull { it.get("role")?.takeIf { value -> value.isJsonPrimitive }?.asString == TeamDialogRules.ROLE_MEMBER }
            val closing =
                JsonObject().apply {
                    add("user_ids", JsonArray().apply { first?.get("user_id")?.let(::add) })
                    addProperty(
                        "message",
                        "Their account was made by your single sign-on, so removing them also closes it. Their sites and folders are kept.",
                    )
                }
            team?.add("removal_closes_account", closing)
            team?.addProperty(
                "removal_signs_out",
                "Removing them also signs them out of NewsBlur on every device they signed in on since NewsBlur added single " +
                    "sign-on, and disconnects the apps they connected to their account.",
            )
        }
        // TeamSecurityFixtures.kt: the pe-* states make the team one that requires single sign-on, which GET /team/ says
        // with the viewer's personal_email (the member line); every other state sends null, as on any other team.
        if (state.startsWith("pe-")) {
            team?.add("personal_email", personalEmailJson(personal?.takeIf { it.state == state } ?: PersonalEmail(state)))
        } else {
            team?.add("personal_email", JsonNull.INSTANCE)
        }
        return answer.copy(body = body)
    }

    // TeamSecurityFixtures.kt: the fixture's team as changes leave it, made again when the state named changes.
    private var model: Model? = null

    private class Model(
        val state: String,
    ) {
        val domains = mutableListOf<JsonObject>()
        var limit = 20
        var provider: JsonObject? = null
        var secrets = true
        var lastId = 10L
        val looks = mutableMapOf<Long, Long>()
        val tries = mutableMapOf<Long, Int>()
        var testAt: Long? = null

        // TeamSecurityFixtures.kt: the second half (TeamSecurityPolicy.kt).
        var joiningOn = true
        var requireOn = false
        var requireSince: Long? = null
        var covered = 4
        var unlinked = 4
        var needsTest = false
        var days: Int? = null
        var scimOn = false
        var scimMade: Long? = null
        var scimHint: String? = null
        var scimUsed: Long? = null
        var scimPeople = 0
        var scimSignedIn = 0
        var tokens = 1030
    }

    /** "Try it" opens no tab in the fixture: a test that worked lands 7 seconds later, for the tab's reads to find. */
    fun tryTest(): Boolean {
        model?.testAt = System.currentTimeMillis() + 7_000
        return true
    }

    private fun day(millis: Long): String =
        SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date(millis))

    private fun ago(days: Int): String = day(System.currentTimeMillis() - days * 86_400_000L)

    private fun domain(
        id: Long,
        name: String,
        state: String,
    ) = JsonObject().apply {
        addProperty("domain_id", id)
        addProperty("domain", name)
        addProperty("name", name)
        addProperty("state", state)
        addProperty("record_name", "_newsblur.$name")
        addProperty("record_value", "newsblur-verification=made-up-$id")
        addProperty("added_date", ago(9))
        addProperty("verified_date", if (state == "verified" || state == "failing") ago(8) else null)
        addProperty("failing_since", if (state == "failing" || state == "lost") ago(2) else null)
        addProperty("unverify_date", if (state == "failing") ago(-5) else null)
    }

    private fun provider(kind: String) =
        JsonObject().apply {
            addProperty("protocol", kind)
            add(
                "newsblur_details",
                JsonObject().apply {
                    if (kind == "oidc") {
                        addProperty("redirect_uri", "https://www.newsblur.com/sso/oidc/callback")
                    } else {
                        addProperty("entity_id", "https://www.newsblur.com/sso/saml/fixture0example0/metadata")
                        addProperty("acs_url", "https://www.newsblur.com/sso/saml/fixture0example0/acs")
                        addProperty("sign_on_url", "https://www.newsblur.com/sso/start/fixture0example0")
                        addProperty("metadata_url", "https://www.newsblur.com/sso/saml/fixture0example0/metadata")
                        addProperty("acs_url_pattern", "^https:\\/\\/www\\.newsblur\\.com\\/sso\\/saml\\/fixture0example0\\/acs$")
                    }
                },
            )
            addProperty("saved", false)
            add("test", test("not_tried"))
        }

    private fun test(
        state: String,
        message: String? = null,
        note: String? = null,
    ) = JsonObject().apply {
        addProperty("state", state)
        addProperty("date", if (state == "not_tried") null else ago(1))
        addProperty("email", if (state == "worked") "maya@acme.example" else null)
        addProperty("message", message)
        val emailNote =
            JsonObject().apply {
                addProperty("reason", "email_not_verified")
                addProperty("message", note)
            }
        add("email_note", if (note == null) JsonNull.INSTANCE else emailNote)
    }

    private fun save(
        provider: JsonObject,
        issuer: String,
        host: String,
    ) {
        provider.addProperty("saved", true)
        provider.addProperty("issuer", issuer)
        provider.addProperty("issuer_host", host)
        provider.addProperty("checked_date", day(System.currentTimeMillis()))
        provider.addProperty("test_url", "https://www.newsblur.com/sso/start/fixture0example0?purpose=test")
        if (provider.get("protocol").asString == "oidc") {
            provider.addProperty("discovery_refreshed_date", day(System.currentTimeMillis()))
        } else {
            provider.addProperty("metadata_refreshed_date", day(System.currentTimeMillis()))
            provider.addProperty("certificate_valid_until", ago(-700))
            provider.addProperty("sign_in_url", "https://$host/app/made-up/sso/saml")
        }
        provider.add("test", test("not_tried"))
    }

    private fun made(state: String): Model {
        val model = Model(state)
        if (state in listOf("domains", "saml", "saml-failing", "oidc", "ended", "a3-off", "a3-on", "a3-caution", "closing")) {
            model.domains += domain(1, "acme.example", "verified")
            if (state == "domains") {
                model.domains += domain(2, "bücher.example", "waiting")
                model.domains += domain(3, "dispatch.example", "failing")
                model.domains += domain(4, "harbor.example", "lost")
            }
        }
        if (state == "full" || state == "full-one") {
            model.limit = if (state == "full") 2 else 1
            model.domains += domain(1, "acme.example", "verified")
            if (state == "full") model.domains += domain(2, "harbor.example", "waiting")
        }
        model.secrets = state != "oidc-nosecrets"
        when (state) {
            "saml-new" -> model.provider = provider("saml")
            "oidc-new", "oidc-nosecrets" -> model.provider = provider("oidc")
            "saml", "saml-failing" ->
                model.provider =
                    provider("saml").apply {
                        save(this, "http://idp.acme.example/made-up", "idp.acme.example")
                        addProperty("provider_metadata_url", "https://idp.acme.example/app/made-up/sso/saml/metadata")
                        addProperty("subject_source", "nameid")
                        if (state == "saml") {
                            add(
                                "certificate_warning",
                                JsonObject().apply {
                                    addProperty("reason", "certificate_expiring")
                                    addProperty("message", EXPIRING)
                                },
                            )
                            add("test", test("worked", note = UNVERIFIED))
                        } else {
                            addProperty("failing", true)
                            addProperty("failing_since", ago(3))
                            addProperty("check_error", "unreachable")
                            addProperty("check_message", "We couldn't reach your provider's settings when we last checked.")
                            add("test", test("failed", message = "The signature didn't match the certificate we have."))
                        }
                    }
            "oidc", "ended", "a3-off", "a3-on", "a3-caution", "closing" ->
                model.provider =
                    provider("oidc").apply {
                        save(this, "https://acme.okta.example", "acme.okta.example")
                        addProperty("client_id", "made-up-client-103")
                        addProperty("client_secret_saved", true)
                        addProperty("client_secret_hint", "8f2c")
                        // TeamSecurityFixtures.kt: a test that worked two days ago, so Require can be turned on.
                        if (state.startsWith("a3-")) add("test", test("worked").apply { addProperty("date", ago(2)) })
                    }
        }
        val now = System.currentTimeMillis()
        when (state) {
            "a3-off" -> model.joiningOn = false
            "a3-on", "ended" -> {
                model.requireOn = true
                model.requireSince = now - 6 * 86_400_000L
                model.covered = 12
                model.days = 30
                model.scimOn = true
                model.scimMade = now - 3 * 86_400_000L
                model.scimHint = "1030"
                model.scimUsed = now - 3 * 60_000L
                model.scimPeople = 14
                model.scimSignedIn = 9
            }
            "a3-caution" -> {
                model.requireOn = true
                model.requireSince = now - 86_400_000L
                model.covered = 1
                model.unlinked = 1
                model.needsTest = true
                model.days = 1
                model.scimOn = true
                model.scimMade = now - 86_400_000L
                model.scimHint = "1030"
                model.scimPeople = 1
            }
            "saml" -> {
                model.scimOn = true
                model.scimMade = now - 2 * 86_400_000L
                model.scimHint = "1030"
            }
        }
        return model
    }

    /** Why Require single sign-on can't be turned on now, in the contract's order, as the server works them out. */
    private fun reasons(model: Model): List<Pair<String, String>> {
        val reasons = mutableListOf<Pair<String, String>>()
        val counting = model.domains.any { it.get("state").asString == "verified" || it.get("state").asString == "failing" }
        if (!counting) reasons += "no_verified_domain" to "Verify a domain first."
        val provider = model.provider
        if (provider == null || !provider.get("saved").asBoolean) {
            reasons += "provider_not_saved" to "Save your provider's settings first."
            return reasons
        }
        val test = provider.get("test")?.takeIf { it.isJsonObject }?.asJsonObject
        val worked = test?.get("state")?.asString == "worked"
        if (!worked) reasons += "not_tested" to "Try signing in first. A test that worked in the last 30 days is needed."
        if (worked && test?.get("email_note")?.isJsonObject == true) {
            reasons += "test_email_not_counted" to
                "Your last test's email wouldn't let a teammate join. Fix that at your provider, then try signing in again."
        }
        if (provider.get("failing")?.asBoolean == true) {
            reasons += "connection_failing" to "Your provider's settings couldn't be checked today. Fix that first."
        }
        return reasons
    }

    private fun refusal(
        reason: String,
        message: String,
    ) = JsonObject().apply {
        addProperty("reason", reason)
        addProperty("message", message)
    }

    private fun person(name: String) =
        JsonObject().apply {
            addProperty("user_id", 1)
            addProperty("username", name)
        }

    /** joining, require_sso, session_length and scim, shaped for the reader's role as the contract gives them. */
    private fun policy(
        model: Model,
        read: JsonObject,
        owner: Boolean,
        ended: Boolean,
    ) {
        val connected = model.provider != null
        val saved = model.provider?.get("saved")?.asBoolean == true
        val noConnection = "Choose your provider before setting how long teammates stay signed in."
        read.add(
            "joining",
            JsonObject().apply {
                addProperty("join_on_sign_in", model.joiningOn)
                addProperty("seat_limit", 10)
                addProperty("comped", false)
                addProperty("currency", "usd")
                addProperty("teammate_cents", if (owner) 900 else null)
                addProperty("most_a_month_cents", if (owner) 16000 else null)
                addProperty(
                    "message",
                    if (owner) {
                        "Each one who reads a story in a month adds $9 to that month, for the part of the month they were on the team. " +
                            "Your team's maximum size is 10, so a month costs at most $160."
                    } else {
                        null
                    },
                )
                addProperty(
                    "confirm_message",
                    if (owner) {
                        "Let people join at first sign in? Each new teammate who reads adds $9 a month. " +
                            "A month costs at most $160 at your maximum size of 10."
                    } else {
                        null
                    },
                )
            },
        )
        val reasons = if (model.requireOn || ended) emptyList() else reasons(model)
        val teammates = if (model.covered == 1) "1 teammate" else "${model.covered} teammates"
        read.add(
            "require_sso",
            JsonObject().apply {
                addProperty("on", model.requireOn)
                if (!owner) return@apply
                addProperty("since", model.requireSince?.takeIf { model.requireOn }?.let(::day))
                add("by", if (model.requireOn) person("maya") else JsonNull.INSTANCE)
                addProperty("covered", model.covered)
                addProperty("unlinked", model.unlinked)
                addProperty("can_turn_on", !model.requireOn && !ended && reasons.isEmpty())
                add("reasons", JsonArray().apply { reasons.forEach { (reason, message) -> add(refusal(reason, message)) } })
                addProperty("needs_test", model.requireOn && model.needsTest)
                addProperty(
                    "needs_test_message",
                    if (model.requireOn && model.needsTest) {
                        "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. " +
                            "Try signing in to check it."
                    } else {
                        null
                    },
                )
                addProperty(
                    "confirm_message",
                    "Require single sign-on for $teammates? From now on they sign in only through your provider. Sessions they " +
                        "started another way end now, on every device they signed in on since NewsBlur added single sign-on. A " +
                        "device that has stayed signed in since before then stays signed in until they sign out there.",
                )
                addProperty("off_confirm_message", "Stop requiring single sign-on? Teammates can sign in with their passwords again.")
            },
        )
        read.add(
            "session_length",
            JsonObject().apply {
                addProperty("days", model.days)
                addProperty("min_days", if (owner) 1 else null)
                addProperty("max_days", if (owner) 365 else null)
                addProperty("can_change", owner && connected && !ended)
                val hint = "Teammates sign in again after this long, on the web and in the apps. This includes you."
                addProperty("hint", if (owner) hint else null)
                add("refusal", if (owner && !connected) refusal("no_connection", noConnection) else JsonNull.INSTANCE)
            },
        )
        read.add(
            "scim",
            if (!owner) {
                JsonNull.INSTANCE
            } else {
                JsonObject().apply {
                    addProperty("on", model.scimOn)
                    addProperty("token_hint", model.scimHint?.takeIf { model.scimOn })
                    addProperty("token_date", model.scimMade?.takeIf { model.scimOn }?.let(::day))
                    add("token_by", if (model.scimOn) person("maya") else JsonNull.INSTANCE)
                    addProperty("last_request_date", model.scimUsed?.takeIf { model.scimOn }?.let(::day))
                    addProperty("base_url", "https://www.newsblur.com/scim/v2")
                    addProperty("people", model.scimPeople)
                    addProperty("signed_in", model.scimSignedIn)
                    addProperty("can_change", saved && !ended)
                    add(
                        "refusal",
                        if (!saved && !ended) refusal("provider_not_saved", "Save your provider's settings first.") else JsonNull.INSTANCE,
                    )
                }
            },
        )
    }

    /** The second half's changes, or null for a request that isn't one of them. */
    private fun policyChange(
        model: Model,
        request: TeamRequests.Request,
        role: String?,
    ): TeamApi.Answer? {
        val params = request.params.toMap()
        val connected = model.provider != null
        when (request.path) {
            "/team/sso/joining" -> {
                val on = params["join_on_sign_in"]?.toBooleanStrictOrNull()
                    ?: return refused("invalid_joining", "Choose whether people join at first sign in.")
                if (!connected) return refused("no_connection", "Choose your provider before changing who joins.")
                model.joiningOn = on
            }
            "/team/sso/require" -> {
                val on =
                    params["on"]?.toBooleanStrictOrNull() ?: return refused("invalid_require", "Choose whether to require single sign-on.")
                if (on && !model.requireOn) {
                    reasons(model).firstOrNull()?.let { (reason, message) -> return refused(reason, message) }
                    model.requireSince = System.currentTimeMillis()
                }
                model.requireOn = on
            }
            "/team/sso/session_days" -> {
                val days = params["days"]?.trim()
                val words = "Type a whole number of days from 1 to 365, or leave it empty for no limit."
                val number = days?.toIntOrNull()
                if (days == null || (days.isNotEmpty() && (number == null || number !in 1..365))) {
                    return refused("invalid_session_days", words)
                }
                if (!connected) return refused("no_connection", "Choose your provider before setting how long teammates stay signed in.")
                model.days = number
            }
            "/team/sso/scim_token" -> {
                if (model.provider?.get("saved")?.asBoolean != true) {
                    return refused("provider_not_saved", "Save your provider's settings first.")
                }
                model.tokens += 1
                // TeamSecurityFixtures.kt: plainly made up and short, never a real token's form.
                val token = "made-up-scim-token-${model.tokens}"
                model.scimOn = true
                model.scimMade = System.currentTimeMillis()
                model.scimHint = token.takeLast(4)
                model.scimUsed = null
                return ok(read(model, role).apply { addProperty("scim_token", token) })
            }
            "/team/sso/scim_off" -> model.scimOn = false
            else -> return null
        }
        return ok(read(model, role))
    }

    /** The read for the reader's role, as GET /team/sso and every change answer it. */
    private fun read(
        model: Model,
        role: String?,
    ): JsonObject {
        val owner = role == TeamDialogRules.ROLE_OWNER
        val ended = model.state == "ended"
        val landed = model.testAt?.takeIf { it <= System.currentTimeMillis() }
        if (landed != null) {
            model.testAt = null
            model.provider?.add("test", test("worked").apply { addProperty("date", day(landed)) })
        }
        return JsonObject().apply {
            addProperty("code", 1)
            addProperty("team_id", 1)
            addProperty("plan", "team_enterprise")
            add(
                "enterprise_refusal",
                if (ended) {
                    JsonObject().apply {
                        addProperty("reason", "enterprise_only")
                        addProperty("message", "This team's plan has ended, so its single sign-on can't be changed right now.")
                    }
                } else {
                    JsonNull.INSTANCE
                },
            )
            addProperty("can_change", owner && !ended)
            add(
                "domains",
                JsonArray().apply {
                    model.domains.forEach { domain -> add(domain.deepCopy().apply { if (!owner) add("record_value", JsonNull.INSTANCE) }) }
                },
            )
            addProperty("domains_limit", model.limit)
            addProperty("client_secrets_available", model.secrets)
            add(
                "provider",
                model.provider?.deepCopy()?.apply {
                    if (!owner) {
                        add("client_secret_hint", JsonNull.INSTANCE)
                        add("test_url", JsonNull.INSTANCE)
                    }
                } ?: JsonNull.INSTANCE,
            )
            policy(model, this, owner, ended)
        }
    }

    private fun refused(
        reason: String,
        message: String,
        extra: JsonObject.() -> Unit = {},
    ): TeamApi.Answer {
        val body =
            JsonObject().apply {
                addProperty("code", -1)
                addProperty("reason", reason)
                addProperty("message", message)
                extra()
            }
        return TeamApi.Answer(-1, reason, message, body)
    }

    private fun ok(body: JsonObject): TeamApi.Answer = TeamApi.Answer(1, null, null, body)

    // TeamSecurityFixtures.kt: the personal email as the A4 states start it (iOS's pe-* states), and as Add and Remove
    // leave it; any other state is not asked and holds nothing, so the line draws nothing.
    private class PersonalEmail(
        val state: String,
    ) {
        val asked = state in listOf("pe-asked", "pe-asked-made", "pe-waiting", "pe-confirmed", "pe-replacing")
        var email: String? = if (state in listOf("pe-confirmed", "pe-replacing", "pe-held")) "priya@home.example" else null
        var pending: String? =
            when (state) {
                "pe-waiting" -> "priya@home.example"
                "pe-replacing" -> "priya.new@home.example"
                else -> null
            }
    }

    private var personal: PersonalEmail? = null

    /**
     * The "activity" state's Activity log (GET /team/activity): one entry for each single sign-on sentence, as the
     * contract's tables log them, newest first, so each can be read on a device. Names are the demo team's.
     */
    fun activity(): TeamApi.Answer {
        val acme = """"domain_id": 4, "domain": "acme.example", "name": "acme.example""""
        val host = """"issuer_host": "idp.acme.example""""
        val entries =
            listOf(
                Triple("domain_added", "maya", "{$acme}"),
                Triple("domain_verified", "maya", "{$acme}"),
                Triple("domain_verified", null, """{$acme, "again": true}"""),
                Triple("domain_failing", null, """{$acme, "unverify_date": "${day(System.currentTimeMillis() + 3 * 86_400_000L)}"}"""),
                Triple("domain_unverified", null, """{$acme, "days": 7}"""),
                Triple("domain_unverified", null, """{$acme, "days": 1}"""),
                Triple("domain_removed", "maya", """{$acme, "was_verified": true}"""),
                Triple("domain_added", "maya", """{"domain_id": 5, "domain": "acme.example"}"""),
                Triple("sso_provider_saved", "maya", """{"protocol": "oidc", $host}"""),
                Triple("sso_provider_saved", "maya", """{"protocol": "saml", $host}"""),
                Triple("sso_provider_saved", "maya", """{"protocol": "oidc", "issuer_host": null}"""),
                Triple("sso_provider_removed", "maya", "{$host}"),
                Triple("sso_check_failing", null, "{$host}"),
                Triple("sso_check_recovered", null, "{$host}"),
                Triple("member_joined", "priya", """{"role": "member", "via": "sso"}"""),
                Triple("sso_linked", "noor", "{$acme}"),
                Triple("sso_join_refused", null, """{"reason": "seat_limit", $acme}"""),
                Triple("sso_join_refused", null, """{"reason": "joining_off", "domain": null, "name": null}"""),
                Triple("sso_joining_changed", "maya", """{"join_on_sign_in": true}"""),
                Triple("require_sso_on", "maya", """{"teammates": 12}"""),
                Triple("require_sso_on", "maya", """{"teammates": 1}"""),
                Triple("require_sso_off", "maya", """{"teammates": 12}"""),
                Triple("session_days_changed", "maya", """{"old_days": null, "days": 30}"""),
                Triple("session_days_changed", "maya", """{"old_days": 30, "days": null}"""),
                Triple("member_removed", "maya", """{"user_id": 0, "username": "casey", "account_closed": true}"""),
                Triple("member_left", "jordan", """{"account_closed": true}"""),
                Triple("member_removed", null, """{"user_id": 0, "username": "casey", "via": "scim", "account_closed": true}"""),
                Triple("staff_sent_closed_sites", "staff", """{"user_id": 0, "username": "casey"}"""),
                Triple("staff_opened_closed_account", "staff", """{"user_id": 0, "username": "casey"}"""),
                Triple("scim_token_made", "maya", """{"replaced": true}"""),
                Triple("scim_turned_off", "maya", """{"provider_removed": true}"""),
                Triple("scim_owner_kept", null, """{"user_id": 0, "username": "maya"}"""),
            )
        val activities =
            JsonArray().apply {
                entries.forEachIndexed { index, (action, actor, details) ->
                    add(
                        JsonObject().apply {
                            addProperty("id", 9000 - index)
                            addProperty("action", action)
                            addProperty("actor", actor)
                            add("details", com.google.gson.JsonParser.parseString(details))
                            addProperty("date", day(System.currentTimeMillis() - index * 3_600_000L).replace('T', ' ').removeSuffix("Z"))
                        },
                    )
                }
            }
        return ok(
            JsonObject().apply {
                addProperty("code", 1)
                add("activities", activities)
                addProperty("has_more", false)
            },
        )
    }

    private const val ASK = "Add a personal email so you can get back into this account if you leave Harbor Dispatch."
    private const val ASK_MADE = "Add a personal email so we can send you your sites if you leave Harbor Dispatch."

    private fun personalEmailJson(model: PersonalEmail): JsonObject =
        JsonObject().apply {
            addProperty("asked", model.asked)
            addProperty("message", if (!model.asked) null else if (model.state == "pe-asked-made") ASK_MADE else ASK)
            addProperty("email", model.email)
            addProperty("confirmed", model.email != null)
            addProperty("pending_email", model.pending)
        }

    /**
     * GET /team/sso/personal_email and its two changes, answered here and never sent, so no link is ever mailed: Add
     * refuses what isn't an address and the confirmed address in the server's words, and otherwise leaves the address
     * waiting; Remove takes both away.
     */
    private fun personalEmail(
        request: TeamRequests.Request,
        state: String,
    ): TeamApi.Answer {
        val model = personal?.takeIf { it.state == state } ?: PersonalEmail(state).also { personal = it }
        val body = JsonObject().apply { addProperty("code", 1) }
        when (request.path) {
            TeamPersonalEmail.ADD_PATH -> {
                val email = request.params.toMap()["email"].orEmpty().trim()
                if (!model.asked) return refused("not_asked", "A personal email is for teammates on a team that requires single sign-on.")
                if (!Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$").matches(email)) return refused("invalid_email", "That isn't an email address.")
                if (email.equals(model.email, ignoreCase = true)) {
                    return refused("already_confirmed", "That address is already your confirmed personal email.")
                }
                model.pending = email
                body.addProperty("message", "We sent a link to $email. Open it within 7 days to confirm the address.")
            }
            TeamPersonalEmail.REMOVE_PATH -> {
                if (model.email == null && model.pending == null) {
                    return refused("no_personal_email", "There's no personal email to remove.")
                }
                model.email = null
                model.pending = null
                body.addProperty("message", "Your personal email is removed.")
            }
        }
        body.add("personal_email", personalEmailJson(model))
        return ok(body)
    }

    /** The answer to one of the Security tab's requests. */
    fun answer(
        request: TeamRequests.Request,
        state: String,
        role: String?,
    ): TeamApi.Answer {
        if (state == "readfail") return TeamApi.Answer(null, null, null, null)
        if (request.path.startsWith(TeamPersonalEmail.READ_PATH)) return personalEmail(request, state)
        val model = model?.takeIf { it.state == state } ?: made(state).also { model = it }
        val params = request.params.toMap()
        if (!request.post) return ok(read(model, role))
        policyChange(model, request, role)?.let { return it }
        val now = System.currentTimeMillis()
        val domainId = params["domain_id"]?.toLongOrNull()
        when (request.path) {
            "/team/sso/domains/add" -> {
                val name = params["domain"].orEmpty().trim().lowercase(Locale.US)
                if ("@" in name) return refused("domain_has_at", "That's an email address. Type just its domain, acme.com.")
                if (name == "gmail.com") return refused("public_domain", PUBLIC)
                if (model.domains.any { it.get("name").asString == name }) return refused("domain_listed", "$name is already on your list.")
                if (model.domains.size >= model.limit) {
                    return refused("too_many_domains", "A team can add up to ${model.limit} domains. Remove one to add another.")
                }
                model.lastId += 1
                model.domains += domain(model.lastId, name, "waiting")
                return ok(read(model, role).apply { addProperty("domain_id", model.lastId) })
            }
            "/team/sso/domains/verify" -> {
                val domain =
                    model.domains.firstOrNull { it.get("domain_id").asLong == domainId } ?: return refused("domain_not_found", NOT_FOUND)
                val last = model.looks[domainId ?: 0]
                if (last != null && now - last < 10_000) {
                    return refused("verify_too_soon", "Wait a few seconds before checking again.") {
                        addProperty("retry_date", day(last + 10_000))
                    }
                }
                model.looks[domainId ?: 0] = now
                val tries = (model.tries[domainId ?: 0] ?: 0) + 1
                model.tries[domainId ?: 0] = tries
                if (tries == 1 && domain.get("state").asString != "verified") {
                    return refused("record_not_found", NOT_YET)
                }
                domain.addProperty("state", "verified")
                domain.addProperty("verified_date", day(now))
                domain.add("failing_since", JsonNull.INSTANCE)
                domain.add("unverify_date", JsonNull.INSTANCE)
            }
            "/team/sso/domains/remove" -> {
                val counting = model.domains.filter { it.get("state").asString == "verified" || it.get("state").asString == "failing" }
                if (model.requireOn && counting.size == 1 && counting[0].get("domain_id").asLong == domainId) {
                    return refused("require_sso_last_domain", "Turn off Require single sign-on before removing your last verified domain.")
                }
                if (!model.domains.removeAll { it.get("domain_id").asLong == domainId }) return refused("domain_not_found", NOT_FOUND)
            }
            "/team/sso/provider" -> {
                val kind = params["protocol"].orEmpty()
                val provider = model.provider
                if (provider != null && provider.get("saved").asBoolean && provider.get("protocol").asString != kind) {
                    return refused(
                        "provider_saved",
                        "Remove your provider before choosing another protocol, or save the other protocol's provider to replace it.",
                    )
                }
                if (provider?.get("protocol")?.asString != kind) model.provider = provider(kind)
            }
            "/team/sso/oidc" -> {
                val issuer = params["issuer"].orEmpty()
                val secret = !params["client_secret"].isNullOrBlank()
                val savedSecret = model.provider?.get("client_secret_saved")?.takeIf { it.isJsonPrimitive }?.asBoolean == true
                when {
                    !issuer.startsWith("https://") ->
                        return refused("invalid_issuer", "That isn't an issuer URL. It starts with https://, like https://acme.okta.com.")
                    params["client_id"].isNullOrBlank() -> return refused("client_id_missing", "Type the client ID your provider gave you.")
                    !model.secrets -> return refused("secrets_unavailable", "Client secrets can't be saved yet. Try again later.")
                    !secret && !savedSecret -> return refused("client_secret_missing", "Type the client secret your provider gave you.")
                }
                val provider = provider("oidc")
                save(provider, issuer, issuer.removePrefix("https://").substringBefore('/'))
                provider.addProperty("client_id", params["client_id"])
                provider.addProperty("client_secret_saved", true)
                provider.addProperty("client_secret_hint", "8f2c")
                model.provider = provider
            }
            "/team/sso/saml" -> {
                val url = params["metadata_url"]
                if (url != null && !url.startsWith("https://")) return refused("invalid_metadata_url", BAD_URL)
                val provider = provider("saml")
                save(provider, "http://idp.acme.example/made-up", "idp.acme.example")
                provider.addProperty("provider_metadata_url", url)
                provider.addProperty("subject_source", params["subject_source"] ?: "nameid")
                model.provider = provider
            }
            "/team/sso/remove" -> {
                val kind = model.provider?.takeIf { it.get("saved").asBoolean }?.get("protocol")?.asString
                    ?: return refused("no_provider", "There's no provider to remove.")
                if (model.requireOn) return refused("require_sso_is_on", "Turn off Require single sign-on first.")
                model.provider = provider(kind)
                model.scimOn = false
            }
            else -> return TeamApi.Answer(null, null, null, null)
        }
        return ok(read(model, role))
    }
}
