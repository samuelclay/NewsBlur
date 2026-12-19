package com.newsblur.onboarding

import android.net.Uri
import androidx.annotation.StringRes
import com.google.gson.JsonObject
import com.newsblur.BuildConfig
import com.newsblur.R
import com.newsblur.discover.number
import com.newsblur.discover.string
import com.newsblur.network.domain.LoginResponse
import com.newsblur.util.UsageBilling
import java.lang.ref.WeakReference
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/**
 * SingleSignOn.kt: "Sign in with single sign-on" on the login screen (AccountScreen.kt, AccountViewModel.kt), for a
 * Premium Team Enterprise team whose teammates sign in through the team's identity provider, following the app's Apple
 * and Google sign in (the single sign-on client contract, "The apps"; iOS's clients/ios/Classes/SingleSignOn.swift has
 * the same rules). The person types their work email in the app; each Continue makes a new verifier from the system's
 * secure random, kept in memory alone, and sends only its SHA-256 (the challenge) with the email and the build's
 * platform to POST /api/sso/start (apps/api/sso.py). The answer's address opens in a Custom Tab, and everything the
 * person is asked happens on the server's pages there. The tab lands on <socialCallbackScheme>://sso
 * (SingleSignOnReturnActivity.kt) with a handoff, which the app finishes with the verifier at POST /api/sso/complete,
 * signing in as Apple and Google do; or with the reason a page there already gave for ending it. Nothing here is
 * written to preferences, a file, a saved state bundle, the database or a log.
 */

/** Where a sign in came back to: a handoff to finish with, or the reason a page in the tab ended it. */
sealed interface SingleSignOnLanding {
    data class Handoff(
        val handoff: String,
    ) : SingleSignOnLanding

    data class Reason(
        val reason: String,
    ) : SingleSignOnLanding
}

/** What the work email step shows once a sign in has its answer. */
sealed interface SingleSignOnOutcome {
    /** Nothing more: the person closed the tab, or a page in it already said why the sign in ended. */
    data object Quiet : SingleSignOnOutcome

    /** A sentence the server sent, shown as sent; null when no readable answer came. */
    data class Message(
        val text: String?,
    ) : SingleSignOnOutcome

    /** The sign in ran out of its ten minutes, or the tab landed on expired. */
    data object Expired : SingleSignOnOutcome

    /** No browser could open the tab. */
    data object NoBrowser : SingleSignOnOutcome

    /** An account a team's single sign-on closed: the server's sentence, and the one time key for "Email me my sites". */
    data class Closed(
        val message: String,
        val sitesKey: String,
    ) : SingleSignOnOutcome

    /** Signed in, as a finished Apple or Google sign in is; created is true when this sign in made the account. */
    data class SignedIn(
        val username: String,
        val created: Boolean,
    ) : SingleSignOnOutcome
}

/** A sentence under the work email field or in place of "Email me my sites": the server's as sent, or the app's own. */
sealed interface SingleSignOnNotice {
    data class Sent(
        val text: String,
    ) : SingleSignOnNotice

    data class Own(
        @StringRes val text: Int,
    ) : SingleSignOnNotice
}

/**
 * A closed account's sentence as the server sent it, with "Email me my sites" while its one time key is held. The key
 * is cleared before it is sent (asked), and the answer's sentence then takes the button's place.
 */
data class ClosedAccountNotice(
    val message: String,
    val sitesKey: String?,
    val asked: Boolean = false,
    val answer: SingleSignOnNotice? = null,
)

object SingleSignOnRules {
    /** The host every single sign-on landing comes back to on the build's callback scheme (UsageBilling.callbackScheme). */
    const val CALLBACK_HOST = "sso"
    const val START_PATH = "/api/sso/start"
    const val COMPLETE_PATH = "/api/sso/complete"
    const val CLOSED_SITES_PATH = "/team/sso/closed_sites"

    /** The word "Last used" remembers for a single sign-on sign in (PrefsRepo.saveLastAuthProvider). */
    const val METHOD = "sso"

    /** How long a verifier is held: the server keeps the start's token and the landing's handoff ten minutes. */
    const val LIFETIME_MILLIS = 10L * 60 * 1000

    // SingleSignOn.kt: the verifier is this many bytes of the system's secure random, 43 characters in base64url.
    private const val VERIFIER_BYTES = 32

    /** The system's secure random, count bytes of it. */
    fun secureRandom(count: Int): ByteArray? = ByteArray(count).also { SecureRandom().nextBytes(it) }

    /** A new verifier for one sign in: 32 bytes of the secure random in base64url without padding, or null without them. */
    fun makeVerifier(random: (Int) -> ByteArray?): String? {
        val bytes = random(VERIFIER_BYTES)?.takeIf { it.size == VERIFIER_BYTES } ?: return null
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
    }

    /** The challenge the start sends: the SHA-256 of the verifier's UTF-8 bytes as 64 lowercase hex characters. */
    fun challenge(verifier: String): String =
        MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }

    /** The work email as it is sent: what was typed, without spaces around it. */
    fun workEmail(typed: String): String = typed.trim()

    /** POST /api/sso/start's fields: the email, the build's platform word (as Apple and Google name it) and the challenge. */
    fun startFields(
        email: String,
        challenge: String,
        applicationId: String = BuildConfig.APPLICATION_ID,
    ): Map<String, String> = mapOf("email" to email, "platform" to UsageBilling.platform(applicationId), "challenge" to challenge)

    fun completeFields(
        handoff: String,
        verifier: String,
    ): Map<String, String> = mapOf("handoff" to handoff, "verifier" to verifier)

    /** Whether an address's host is single sign-on's landing, whatever its case. */
    fun isLandingHost(host: String?): Boolean = host.equals(CALLBACK_HOST, ignoreCase = true)

    /**
     * Where a landing came back to: exactly one of a non empty handoff and a non empty reason on the build's own
     * callback scheme with host sso, both compared without case; null for any other address.
     */
    fun landing(
        scheme: String?,
        host: String?,
        params: List<Pair<String, String>>,
        applicationId: String = BuildConfig.APPLICATION_ID,
    ): SingleSignOnLanding? {
        if (!scheme.equals(UsageBilling.callbackScheme(applicationId), ignoreCase = true) || !isLandingHost(host)) return null
        val handoffs = params.filter { it.first == "handoff" }.map { it.second }
        val reasons = params.filter { it.first == "reason" }.map { it.second }
        return when {
            handoffs.size == 1 && reasons.isEmpty() && handoffs[0].isNotEmpty() -> SingleSignOnLanding.Handoff(handoffs[0])
            reasons.size == 1 && handoffs.isEmpty() && reasons[0].isNotEmpty() -> SingleSignOnLanding.Reason(reasons[0])
            else -> null
        }
    }

    /** The address a successful start answered with, to open in the tab, or null for anything else. */
    fun tabAddress(answer: JsonObject?): String? {
        if (answer == null || answer.number("code") != 1) return null
        return answer.string("url").takeIf { it.startsWith("https://", ignoreCase = true) && it.length > "https://".length }
    }

    /** A refusal's sentence exactly as the server sent it, or null when there was none. */
    fun refusalMessage(answer: JsonObject?): String? = answer?.string("message")?.takeIf { it.isNotBlank() }

    /** The one time key for "Email me my sites" an answer carries (contract, "Email me my sites"), or null. */
    fun closedSitesKey(answer: JsonObject?): String? = answer?.string("closed_sites_key")?.takeIf { it.isNotBlank() }

    /** What complete's answer leads to: signed in, a closed account with its key, or the refusal's sentence as sent. */
    fun completeOutcome(answer: JsonObject?): SingleSignOnOutcome {
        if (answer != null && answer.number("code") == 1) {
            return SingleSignOnOutcome.SignedIn(answer.string("username"), answer.string("created") == "true")
        }
        val message = refusalMessage(answer)
        val key = closedSitesKey(answer)
        if (message != null && key != null) return SingleSignOnOutcome.Closed(message, key)
        return SingleSignOnOutcome.Message(message)
    }

    /**
     * What a landing's reason leads to. refused and cancelled end on a page that already said why, so nothing more is
     * shown; expired says so. A reason this app doesn't know ended on a page that said why too.
     */
    fun reasonOutcome(reason: String): SingleSignOnOutcome =
        if (reason == "expired") SingleSignOnOutcome.Expired else SingleSignOnOutcome.Quiet

    /**
     * A password sign in that POST /api/login refused for an account a team's single sign-on closed: its sentence
     * (errors.__all__[0]) as sent, with the key that came beside it; null for every other answer, which shows as before.
     */
    fun closedAtLogin(response: LoginResponse): ClosedAccountNotice? {
        if (!response.isError) return null
        val key = response.closedSitesKey?.takeIf { it.isNotBlank() } ?: return null
        val message = response.errorMessage?.takeIf { it.isNotBlank() } ?: return null
        return ClosedAccountNotice(message, key)
    }

    /** The app's own sentence for each outcome that has one, or the server's (AccountScreen.kt shows it). */
    fun notice(outcome: SingleSignOnOutcome): SingleSignOnNotice? =
        when (outcome) {
            is SingleSignOnOutcome.Message ->
                outcome.text?.let { SingleSignOnNotice.Sent(it) } ?: SingleSignOnNotice.Own(R.string.onboarding_sso_no_answer)
            SingleSignOnOutcome.Expired -> SingleSignOnNotice.Own(R.string.onboarding_sso_expired)
            SingleSignOnOutcome.NoBrowser -> SingleSignOnNotice.Own(R.string.onboarding_sso_no_browser)
            SingleSignOnOutcome.Quiet, is SingleSignOnOutcome.Closed, is SingleSignOnOutcome.SignedIn -> null
        }
}

/** A landing's query, every value of every name, for SingleSignOnRules.landing. */
fun Uri.landingParams(): List<Pair<String, String>> =
    queryParameterNames.flatMap { name -> getQueryParameters(name).map { name to it } }

/**
 * The one sign in the login screen waits on, from Continue to its answer (AccountViewModel.kt). It holds the verifier
 * in memory, for that sign in alone, and drops it when complete is posted, when the tab ends with a reason or is
 * closed, when start refuses, when the person goes back, and after ten minutes. A landing, or an answer, for a sign in
 * it no longer waits on is ignored: no request, nothing shown. A process death takes the verifier with it, so a landing
 * after one finds nothing waiting and the person starts again.
 */
class SingleSignOnSignIn(
    private val now: () -> Long,
    private val random: (Int) -> ByteArray? = SingleSignOnRules::secureRandom,
) {
    private class Pending(
        val attempt: Int,
        val verifier: String,
        val started: Long,
    ) {
        /** The tab is open: before that no landing can be this sign in's. */
        var tabOpened = false
    }

    /** A Continue that went ahead: its attempt, and the start's fields (the verifier is never among them). */
    data class Begun(
        val attempt: Int,
        val fields: Map<String, String>,
    )

    /** What an answer, a landing or the screen coming back leads to. */
    sealed interface Step {
        data object Ignore : Step

        data class OpenTab(
            val url: String,
        ) : Step

        data class End(
            val outcome: SingleSignOnOutcome,
        ) : Step

        /** Post complete with these fields, once: the verifier was dropped as this was made. */
        data class Complete(
            val attempt: Int,
            val fields: Map<String, String>,
        ) : Step
    }

    private var pending: Pending? = null

    /** The sign in the person waits on: its start, its tab, or its finish. */
    private var attempt: Int? = null
    private var attempts = 0

    /** Whether a verifier is held now. */
    val holdsVerifier: Boolean get() = pending != null

    /** Whether a landing would be taken now: a verifier held, its tab open, and its ten minutes not up. */
    val waitsForLanding: Boolean get() = pending?.let { it.tabOpened && !expired(it) } == true

    /** Continue: a new verifier, and the start's fields with its challenge; null for an empty email or while one waits. */
    fun begin(
        typed: String,
        applicationId: String = BuildConfig.APPLICATION_ID,
    ): Begun? {
        val email = SingleSignOnRules.workEmail(typed)
        if (email.isEmpty() || attempt != null) return null
        val verifier = SingleSignOnRules.makeVerifier(random) ?: return null
        attempts += 1
        attempt = attempts
        pending = Pending(attempts, verifier, now())
        current = WeakReference(this)
        return Begun(attempts, SingleSignOnRules.startFields(email, SingleSignOnRules.challenge(verifier), applicationId))
    }

    /** start answered: a success opens the tab; a refusal, or no answer, ends the sign in with its sentence. */
    fun startAnswered(
        attempt: Int,
        answer: JsonObject?,
    ): Step {
        val held = pending?.takeIf { it.attempt == attempt && this.attempt == attempt } ?: return Step.Ignore
        if (expired(held)) return end(SingleSignOnOutcome.Expired)
        val url = SingleSignOnRules.tabAddress(answer) ?: return end(SingleSignOnOutcome.Message(SingleSignOnRules.refusalMessage(answer)))
        return Step.OpenTab(url)
    }

    /** The screen is opening the tab now; false when the sign in it was for is gone. */
    fun tabOpening(): Boolean {
        val held = pending ?: return false
        held.tabOpened = true
        return true
    }

    /** No browser could open the tab. */
    fun tabUnavailable(): Step = if (pending != null) end(SingleSignOnOutcome.NoBrowser) else Step.Ignore

    /**
     * A landing, taken only while this sign in's tab is open and its ten minutes aren't up. A handoff drops the
     * verifier before complete is posted, so a second copy of the same landing finds nothing.
     */
    fun land(landing: SingleSignOnLanding?): Step {
        val held = pending?.takeIf { it.tabOpened } ?: return Step.Ignore
        if (landing == null) return Step.Ignore
        if (expired(held)) return end(SingleSignOnOutcome.Expired)
        return when (landing) {
            is SingleSignOnLanding.Reason -> end(SingleSignOnRules.reasonOutcome(landing.reason))
            is SingleSignOnLanding.Handoff -> {
                pending = null
                Step.Complete(held.attempt, SingleSignOnRules.completeFields(landing.handoff, held.verifier))
            }
        }
    }

    /** complete answered: true when the person still waits on that sign in, which is over now either way. */
    fun completeAnswered(attempt: Int): Boolean {
        if (this.attempt != attempt) return false
        this.attempt = null
        return true
    }

    /**
     * The login screen came to the front again with this sign in's tab open and no landing: the person closed the tab.
     * A landing comes before this (onNewIntent before onResume), so it is never mistaken for one.
     */
    fun resumed(): Step {
        val held = pending?.takeIf { it.tabOpened } ?: return Step.Ignore
        return end(if (expired(held)) SingleSignOnOutcome.Expired else SingleSignOnOutcome.Quiet)
    }

    /** The ten minutes of this attempt are up: a sign in still holding its verifier ends. */
    fun expire(attempt: Int): Step {
        if (pending?.attempt != attempt) return Step.Ignore
        return end(SingleSignOnOutcome.Expired)
    }

    /** The person went back, or the login screen went away: whatever it waited on is forgotten, and nothing is said. */
    fun cancel() {
        pending = null
        attempt = null
        if (current?.get() === this) current = null
    }

    private fun end(outcome: SingleSignOnOutcome): Step {
        pending = null
        attempt = null
        return Step.End(outcome)
    }

    private fun expired(held: Pending): Boolean = now() - held.started >= SingleSignOnRules.LIFETIME_MILLIS

    companion object {
        /** The sign in a landing goes to (SingleSignOnReturnActivity.kt): the newest one begun in this process. */
        private var current: WeakReference<SingleSignOnSignIn>? = null

        /**
         * Whether SingleSignOnReturnActivity.kt hands a landing to the login screen: only a well formed one, while the
         * sign in begun in this process waits with its tab open. Anything else is finished at once, showing nothing.
         */
        fun takesLanding(
            scheme: String?,
            host: String?,
            params: List<Pair<String, String>>,
            applicationId: String = BuildConfig.APPLICATION_ID,
        ): Boolean = current?.get()?.waitsForLanding == true && SingleSignOnRules.landing(scheme, host, params, applicationId) != null
    }
}
