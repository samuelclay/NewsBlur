package com.newsblur.onboarding

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import android.util.Base64
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.newsblur.BuildConfig
import com.newsblur.R
import com.newsblur.discover.string
import com.newsblur.listen.ListenManager
import com.newsblur.network.APIConstants
import com.newsblur.network.AuthApi
import com.newsblur.network.UserApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SubscriptionSyncService
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.security.MessageDigest
import java.security.SecureRandom
import javax.inject.Inject

data class AccountState(
    val signup: Boolean,
    val busy: Boolean = false,
    val error: String? = null,
    val activeProvider: String? = null,
    val browserUrl: String? = null,
    val continuation: String? = null,
    val canChooseUsername: Boolean = false,
    val username: String = "",
    val password: String = "",
    val authenticated: Boolean = false,
    val setup: Boolean = false,
    val lastUsed: String? = null,
    val deleting: Boolean = false,
    val providers: List<String> = emptyList(),
    val accountLoaded: Boolean = false,
    val verified: Boolean = false,
    val deleted: Boolean = false,
    val revocationRequired: Boolean = false,
    // AccountViewModel.kt: single sign-on's work email step (SingleSignOn.kt): whether it shows, what was typed, the
    // address its tab opens once, and what it says under the field.
    val sso: Boolean = false,
    val workEmail: String = "",
    val ssoTabUrl: String? = null,
    val ssoNotice: SingleSignOnNotice? = null,
    // An account a team's single sign-on closed, told by the password sign in or by single sign-on's finish.
    val closed: ClosedAccountNotice? = null,
)

@HiltViewModel
class AccountViewModel
    @Inject
    constructor(
        @ApplicationContext private val context: Context,
        private val api: OnboardingApi,
        private val auth: AuthApi,
        private val user: UserApi,
        private val prefs: PrefsRepo,
        private val saved: SavedStateHandle,
    ) : ViewModel() {
        private val mutable =
            MutableStateFlow(
                AccountState(
                    // AccountViewModel.kt: the screen opens on Sign in, on a first launch too. mode() switches
                    // to creating an account.
                    signup = false,
                    lastUsed = prefs.lastAuthProvider(),
                    activeProvider = if (saved.get<String>("continuation") == null) saved["status_provider"] else null,
                    continuation = saved["continuation"],
                    canChooseUsername = saved.get<Boolean>("can_choose_username") == true,
                    username = saved.get<String>("username").orEmpty(),
                    deleting = saved.get<Boolean>("manage_account") == true,
                    // AccountViewModel.kt: the step and the work email come back after the process is gone; the
                    // verifier never does, so a landing then finds nothing waiting (SingleSignOn.kt).
                    sso = saved.get<Boolean>("sso_step") == true,
                    workEmail = saved.get<String>("work_email").orEmpty(),
                ),
            )
        val state = mutable.asStateFlow()

        private val owner = api.account()

        // AccountViewModel.kt: the clock single sign-on's ten minutes are counted on, which goes on while the device
        // sleeps, and its secure random; NewsBlurTests' unit tests set both.
        internal var clock: () -> Long = { SystemClock.elapsedRealtime() }
        internal var random: (Int) -> ByteArray? = SingleSignOnRules::secureRandom
        private val signIn = SingleSignOnSignIn(now = { clock() }, random = { random(it) })
        private var ssoExpiry: Job? = null

        init {
            if (state.value.deleting) loadAccount()
        }

        override fun onCleared() {
            signIn.cancel()
            super.onCleared()
        }

        /** "Sign in with single sign-on": the work email step, in place of the form. */
        fun openSso() {
            if (state.value.busy || state.value.continuation != null) return
            saved["sso_step"] = true
            setActiveProvider(null)
            mutable.update { it.copy(sso = true, error = null, ssoNotice = null, closed = null) }
        }

        fun updateWorkEmail(value: String) {
            saved["work_email"] = value
            mutable.update { it.copy(workEmail = value) }
        }

        /** The way back from the work email step: any sign in it began is forgotten, and the form shows again. */
        fun leaveSso() {
            if (state.value.busy) return
            cancelSso()
            saved.remove<Boolean>("sso_step")
            mutable.update { it.copy(sso = false, ssoNotice = null, closed = null) }
        }

        private fun cancelSso() {
            signIn.cancel()
            ssoExpiry?.cancel()
            mutable.update { it.copy(ssoTabUrl = null) }
        }

        /** Continue: a new verifier, and only its challenge sent with the work email. An empty field does nothing. */
        fun continueSso() {
            if (state.value.busy || !state.value.sso) return
            val begun = signIn.begin(state.value.workEmail) ?: return
            ssoExpiry?.cancel()
            ssoExpiry =
                viewModelScope.launch {
                    delay(SingleSignOnRules.LIFETIME_MILLIS)
                    showSso(signIn.expire(begun.attempt))
                }
            ssoStep {
                val answer = api.answer(SingleSignOnRules.START_PATH, begun.fields)
                when (val step = signIn.startAnswered(begun.attempt, answer?.json)) {
                    is SingleSignOnSignIn.Step.OpenTab -> mutable.update { it.copy(ssoTabUrl = step.url) }
                    else -> showSso(step)
                }
            }
        }

        /** The screen opens the tab now (AccountScreen.kt); false when its sign in is gone and nothing should open. */
        fun ssoTabOpening(): Boolean {
            mutable.update { it.copy(ssoTabUrl = null) }
            return signIn.tabOpening()
        }

        fun ssoTabUnavailable() = showSso(signIn.tabUnavailable())

        /** The login screen came to the front again (LoginActivity.kt onResume): a tab still out was closed. */
        fun resumed() = showSso(signIn.resumed())

        /** A landing on <socialCallbackScheme>://sso (SingleSignOnReturnActivity.kt, by way of LoginActivity.kt). */
        fun ssoLanded(
            scheme: String?,
            host: String?,
            params: List<Pair<String, String>>,
        ) {
            when (val step = signIn.land(SingleSignOnRules.landing(scheme, host, params))) {
                is SingleSignOnSignIn.Step.Complete -> completeSso(step)
                else -> showSso(step)
            }
        }

        // AccountViewModel.kt: complete, posted once; the verifier went with it. A success finishes exactly as an
        // Apple or Google sign in does.
        private fun completeSso(step: SingleSignOnSignIn.Step.Complete) =
            ssoStep {
                val response = api.answer(SingleSignOnRules.COMPLETE_PATH, step.fields)
                if (!signIn.completeAnswered(step.attempt)) return@ssoStep
                when (val outcome = SingleSignOnRules.completeOutcome(response?.json)) {
                    is SingleSignOnOutcome.SignedIn -> {
                        saved.remove<Boolean>("sso_step")
                        signedIn(outcome.username, response?.cookie, outcome.created, SingleSignOnRules.METHOD)
                    }
                    else -> showSso(SingleSignOnSignIn.Step.End(outcome))
                }
            }

        // AccountViewModel.kt: one step of single sign-on, busy while it goes. Anything it throws ends that sign in and
        // shows under the work email field, as the form shows Apple's and Google's.
        private fun ssoStep(block: suspend () -> Unit) {
            viewModelScope.launch {
                mutable.update { it.copy(busy = true, error = null, ssoNotice = null, closed = null) }
                try {
                    block()
                } catch (cancel: CancellationException) {
                    throw cancel
                } catch (e: Exception) {
                    signIn.cancel()
                    val notice = e.message?.let(SingleSignOnNotice::Sent) ?: SingleSignOnNotice.Own(R.string.onboarding_sso_no_answer)
                    mutable.update { it.copy(ssoNotice = notice) }
                } finally {
                    mutable.update { it.copy(busy = false) }
                }
            }
        }

        // AccountViewModel.kt: what a sign in that ended shows under the work email field; the email stays as typed.
        private fun showSso(step: SingleSignOnSignIn.Step) {
            val outcome = (step as? SingleSignOnSignIn.Step.End)?.outcome ?: return
            mutable.update {
                if (outcome is SingleSignOnOutcome.Closed) {
                    it.copy(ssoNotice = null, closed = ClosedAccountNotice(outcome.message, outcome.sitesKey))
                } else {
                    it.copy(ssoNotice = SingleSignOnRules.notice(outcome))
                }
            }
        }

        /** "Email me my sites": the key alone, posted once and cleared before it goes; the answer takes the button's place. */
        fun emailMySites() {
            val closed = state.value.closed ?: return
            val key = closed.sitesKey ?: return
            mutable.update { it.copy(closed = closed.copy(sitesKey = null, asked = true)) }
            viewModelScope.launch {
                val answer = api.answer(SingleSignOnRules.CLOSED_SITES_PATH, mapOf("key" to key))
                val notice = SingleSignOnRules.refusalMessage(answer?.json)?.let(SingleSignOnNotice::Sent)
                mutable.update { now ->
                    if (now.closed?.asked == true) {
                        now.copy(closed = now.closed.copy(answer = notice ?: SingleSignOnNotice.Own(R.string.onboarding_sso_no_answer)))
                    } else {
                        now
                    }
                }
            }
        }

        fun loadAccount() =
            run {
                val json = api.request("/api/social/account", account = owner)!!.json
                val providers = json.getAsJsonArray("providers").map { it.asString }
                mutable.update { it.copy(accountLoaded = true, providers = if ("apple" in providers) listOf("apple") else providers) }
            }

        fun deleteAccount(
            confirm: String,
            password: String,
        ) = run {
            check(confirm == "Delete") { "Type Delete to confirm." }
            val social = state.value.providers.isNotEmpty()
            val values =
                if (social) {
                    mapOf("confirm" to confirm, "delete_token" to saved.get<String>("delete_token").orEmpty())
                } else {
                    mapOf(
                        "confirm" to confirm,
                        "password" to password,
                    )
                }
            val path = if (social) "/api/social/delete_account" else "/api/social/delete_password_account"
            val json = api.request(path, values, true, owner)!!.json
            mutable.update { it.copy(deleted = true, revocationRequired = json.string("apple_revocation_required") == "true") }
            saved.remove<String>("delete_token")
        }

        fun mode() {
            if (state.value.busy) return
            if (state.value.continuation != null) resetContinuation()
            setActiveProvider(null)
            mutable.update { it.copy(signup = !it.signup, password = "", error = null, closed = null) }
        }

        // AccountViewModel.kt separates visible status ownership from the pending OAuth provider.
        private fun setActiveProvider(provider: String?) {
            val activeProvider = provider.takeIf { state.value.continuation == null }
            if (activeProvider == null) saved.remove<String>("status_provider") else saved["status_provider"] = activeProvider
            mutable.update { it.copy(activeProvider = activeProvider) }
        }

        fun updateUsername(value: String) {
            saved["username"] = value
            mutable.update { it.copy(username = value) }
        }

        // AccountViewModel.kt keeps passwords only in memory, never in SavedStateHandle.
        fun updatePassword(value: String) {
            mutable.update { it.copy(password = value) }
        }

        fun connectExistingAccount() {
            if (state.value.busy || state.value.continuation != "username") return
            saved["continuation"] = "link"
            saved["can_choose_username"] = true
            mutable.update { it.copy(continuation = "link", canChooseUsername = true, password = "", error = null) }
        }

        fun createNewAccountInstead() {
            if (state.value.busy || state.value.continuation != "link" || !state.value.canChooseUsername) return
            saved["continuation"] = "username"
            saved["username"] = ""
            mutable.update { it.copy(continuation = "username", username = "", password = "", error = null) }
        }

        private fun resetContinuation() {
            saved.remove<String>("verifier")
            saved.remove<String>("ticket")
            saved.remove<String>("continuation")
            saved.remove<Boolean>("can_choose_username")
            saved.remove<String>("status_provider")
            mutable.update { it.copy(error = null, activeProvider = null, continuation = null, canChooseUsername = false, password = "", browserUrl = null) }
        }

        fun customServer() = prefs.getCustomServer().orEmpty()

        fun theme() = prefs.getResolvedTheme(context)

        fun server(value: String) {
            // A different server is a different account, so Listen's story can't keep playing (ListenManager.kt).
            ListenManager.from(context).stopForAccountChange()
            if (value.isBlank()) {
                APIConstants.unsetCustomServer()
                prefs.clearCustomServer()
            } else {
                APIConstants.setCustomServer(value)
                prefs.saveCustomServer(value)
            }
            resetContinuation()
            cancelSso()
        }

        fun submit(
            username: String,
            password: String,
            email: String,
        ) {
            if (state.value.busy) return
            setActiveProvider(null)
            if (state.value.continuation != null) {
                complete(username, password)
                return
            }
            run {
                val signup = state.value.signup
                var closed: ClosedAccountNotice? = null
                val created =
                    withContext(Dispatchers.IO) {
                        if (signup) {
                            val response = auth.signup(username, password, email)
                            check(
                                response.authenticated,
                            ) { response.getErrorMessage() ?: "Could not create your account. Please try again." }
                        } else {
                            val response = auth.login(username, password)
                            // AccountViewModel.kt: a closed account's sentence keeps its "Email me my sites" key.
                            closed = SingleSignOnRules.closedAtLogin(response)
                            check(closed != null || !response.isError) {
                                response.getErrorMessage() ?: "Could not sign in. Please try again."
                            }
                        }
                        signup
                    }
                closed?.let { notice ->
                    mutable.update { it.copy(closed = notice) }
                    return@run
                }
                authenticated(created, "email")
            }
        }

        fun social(provider: String) =
            run {
                resetContinuation()
                setActiveProvider(provider)
                updateUsername("")
                val verifier =
                    Base64.encodeToString(
                        ByteArray(32).also { SecureRandom().nextBytes(it) },
                        Base64.NO_WRAP or Base64.URL_SAFE or Base64.NO_PADDING,
                    )
                val challenge = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray()).joinToString("") { "%02x".format(it) }
                saved["verifier"] = verifier
                saved["provider"] = provider
                saved["server"] = api.account().server
                saved["login_generation"] = api.account().generation
                val platform = if (BuildConfig.APPLICATION_ID.endsWith(".alpha")) "android-alpha" else "android"
                val json =
                    api
                        .request(
                            "/api/social/start",
                            mapOf(
                                "provider" to provider,
                                "challenge" to challenge,
                                "platform" to platform,
                                "purpose" to if (state.value.deleting) "delete_account" else "signin",
                            ),
                            true,
                        )!!
                        .json
                val url = json.string("url")
                check(url.startsWith("https://")) { "This server needs an update to support $provider sign-in on Android." }
                mutable.update { it.copy(browserUrl = url) }
            }

        fun browserOpened() {
            mutable.update { it.copy(browserUrl = null) }
        }

        fun browserUnavailable() {
            setActiveProvider(saved["provider"])
            mutable.update { it.copy(error = "Install a web browser to continue with Apple or Google.") }
        }

        fun callback(uri: Uri) {
            // AccountViewModel.kt: single sign-on's landing goes to its own sign in (SingleSignOn.kt).
            if (SingleSignOnRules.isLandingHost(uri.host)) {
                ssoLanded(uri.scheme, uri.host, uri.landingParams())
                return
            }
            val expected = if (BuildConfig.APPLICATION_ID.endsWith(".alpha")) "newsblur-auth-android-alpha" else "newsblur-auth-android"
            if (uri.scheme != expected || uri.host != "complete") return
            // AccountViewModel.kt keeps the continuation ticket when activity recreation replays the browser intent.
            if (state.value.continuation != null) return
            val verifier: String? = saved["verifier"]
            val server: String? = saved["server"]
            if (verifier.isNullOrBlank() ||
                server != api.account().server ||
                saved.get<String>("login_generation") != api.account().generation
            ) {
                setActiveProvider(saved["provider"])
                mutable.update { it.copy(error = "Sign-in expired. Please try again.") }
                return
            }
            uri.getQueryParameter("error")?.let { message ->
                setActiveProvider(saved["provider"])
                mutable.update { it.copy(error = message) }
                return
            }
            val ticket = uri.getQueryParameter("ticket") ?: return
            saved["ticket"] = ticket
            viewModelScope.launch {
                state.first { !it.busy }
                if (state.value.continuation != null) return@launch
                setActiveProvider(saved["provider"])
                complete("", "")
            }
        }

        private fun complete(
            username: String,
            password: String,
        ) = run {
            val values =
                mutableMapOf(
                    "ticket" to saved.get<String>("ticket").orEmpty(),
                    "verifier" to saved.get<String>("verifier").orEmpty(),
                    "username" to username,
                    "password" to if (state.value.continuation == "username") "" else password,
                )
            if (state.value.continuation == "link") values["action"] = "link"
            val response = api.request("/api/social/complete", values, true)!!
            val json = response.json
            if (state.value.deleting) {
                val token = json.string("delete_token")
                check(token.isNotBlank()) { "Account verification expired. Please try again." }
                saved["delete_token"] = token
                mutable.update { it.copy(verified = true) }
                return@run
            }
            val continuation =
                when {
                    json.string("link_required") == "true" -> "link"
                    json.string("username_required") == "true" -> "username"
                    else -> null
                }
            if (continuation != null) {
                val canChooseUsername = json.string("can_choose_username") == "true"
                saved["ticket"] = json.string("ticket")
                saved["continuation"] = continuation
                saved["can_choose_username"] = canChooseUsername
                saved.remove<String>("status_provider")
                mutable.update {
                    it.copy(
                        continuation = continuation,
                        activeProvider = null,
                        canChooseUsername = canChooseUsername,
                        error = json.string("message"),
                        password = if (continuation != it.continuation) "" else it.password,
                    )
                }
            } else {
                val created = json.string("created") == "true"
                signedIn(json.string("username"), response.cookie, created, saved.get<String>("provider").orEmpty())
                saved.remove<String>("verifier")
                saved.remove<String>("ticket")
                saved.remove<String>("continuation")
                saved.remove<Boolean>("can_choose_username")
                saved.remove<String>("status_provider")
                mutable.update { it.copy(canChooseUsername = false, activeProvider = null) }
            }
        }

        // AccountViewModel.kt: a finished Apple, Google or single sign-on sign in: the session its answer set, then the
        // same arrival in the app as every sign in.
        private suspend fun signedIn(
            username: String,
            cookie: String?,
            created: Boolean,
            provider: String,
        ) {
            check(!cookie.isNullOrBlank()) { "The server did not return a login session. Please try again." }
            prefs.saveLogin(username, cookie)
            authenticated(created, provider)
        }

        private suspend fun authenticated(
            created: Boolean,
            provider: String,
        ) {
            prefs.saveLastAuthProvider(provider)
            withContext(Dispatchers.IO) {
                user.updateUserProfile()
                SubscriptionSyncService.schedule(context)
            }
            // AccountViewModel.kt checks the server's complete feed map, never a filtered or still-empty local database.
            val empty =
                if (created) {
                    true
                } else if (prefs.hasCompletedOnboarding()) {
                    false
                } else {
                    try {
                        hasEmptySubscriptions(api.request("/reader/feeds", mapOf("include_favicons" to "false"))!!.json)
                    } catch (_: Exception) {
                        false
                    }
                }
            mutable.update { it.copy(authenticated = true, setup = created || empty) }
        }

        private fun run(block: suspend () -> Unit) {
            if (state.value.busy) return
            viewModelScope.launch {
                mutable.update { it.copy(busy = true, error = null) }
                try {
                    block()
                } catch (cancel: CancellationException) {
                    throw cancel
                } catch (e: Exception) {
                    mutable.update {
                        it.copy(
                            error =
                                e.message ?: "Could not connect. Please try again.",
                        )
                    }
                } finally {
                    mutable.update { it.copy(busy = false) }
                }
            }
        }
    }
