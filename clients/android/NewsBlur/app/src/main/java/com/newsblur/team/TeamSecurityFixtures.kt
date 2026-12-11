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
 * Enterprise plan that ended) and "readfail". A debug build reads the state while the app's own files hold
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

    /** GET /team/ with the team read as Premium Team Enterprise. */
    fun enterprise(answer: TeamApi.Answer): TeamApi.Answer {
        val body = answer.body?.deepCopy() ?: return answer
        (body.get("team") as? JsonObject)?.addProperty("plan", "team_enterprise")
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
        if (state in listOf("domains", "saml", "saml-failing", "oidc", "ended")) {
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
            "oidc", "ended" ->
                model.provider =
                    provider("oidc").apply {
                        save(this, "https://acme.okta.example", "acme.okta.example")
                        addProperty("client_id", "made-up-client-103")
                        addProperty("client_secret_saved", true)
                        addProperty("client_secret_hint", "8f2c")
                    }
        }
        return model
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
            add("scim", if (owner && model.state == "saml") JsonObject().apply { addProperty("on", true) } else JsonNull.INSTANCE)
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

    /** The answer to one of the Security tab's requests. */
    fun answer(
        request: TeamRequests.Request,
        state: String,
        role: String?,
    ): TeamApi.Answer {
        if (state == "readfail") return TeamApi.Answer(null, null, null, null)
        val model = model?.takeIf { it.state == state } ?: made(state).also { model = it }
        val params = request.params.toMap()
        if (!request.post) return ok(read(model, role))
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
                model.provider = provider(kind)
            }
            else -> return TeamApi.Answer(null, null, null, null)
        }
        return ok(read(model, role))
    }
}
