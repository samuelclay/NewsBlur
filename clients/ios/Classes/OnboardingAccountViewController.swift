// OnboardingAccountViewController.swift owns native Apple and browser-based Google authentication.
import AuthenticationServices
import CryptoKit
import SwiftUI

@objc final class OnboardingAccountViewController: LoginViewController {
    private var account = OnboardingAccountModel()
    private var pendingAppleRevocationNotice = false

    override func loadView() {
        let host = UIHostingController(rootView: OnboardingAccountView(model: account))
        view = UIView()
        setupLoginBackground()
        host.view.backgroundColor = .clear
        addChild(host)
        view.addSubview(host.view)
        host.view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            host.view.topAnchor.constraint(equalTo: view.topAnchor), host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor), host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor)
        ])
        host.didMove(toParent: self)
        account.controller = self
    }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {
        setLoginBackgroundActive(true)
        account.lastUsed = UserDefaults.standard.string(forKey: "last_auth_method")
        account.refreshCustomServer()
        // OnboardingAccountViewController.swift: the screen opens on Sign in, on a first launch too. Creating an
        // account is one tap away on the link under the form. NewsBlurAppDelegate keeps one login controller and
        // presents it for each signed-out session, so the mode goes back to Sign in only when the screen is
        // presented, not when something shown over it closes and the same form comes back.
        if isBeingPresented && !account.needsUsername && !account.needsLink { account.signup = false }
    }
    @objc func customServerDidChange() { account.refreshCustomServer() }
    override func viewDidAppear(_ animated: Bool) {
        if pendingAppleRevocationNotice { showAppleRevocationNoticeWhenVisible() }
    }
    override func viewDidLayoutSubviews() { super.viewDidLayoutSubviews() }
    override func viewDidDisappear(_ animated: Bool) { setLoginBackgroundActive(false) }

    func showAppleRevocationNoticeWhenVisible() {
        guard viewIfLoaded?.window != nil else {
            pendingAppleRevocationNotice = true
            return
        }
        pendingAppleRevocationNotice = false
        let alert = UIAlertController(title: NBLocalization.text("Finish disconnecting Apple"),
                                      message: NBLocalization.text("Your NewsBlur account has been deleted. Remove NewsBlur from Sign in with Apple in your Apple Account settings to finish disconnecting it."),
                                      preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("View instructions"), style: .default) { _ in
            UIApplication.shared.open(URL(string: "https://support.apple.com/en-us/102571")!)
        })
        alert.addAction(UIAlertAction(title: NBLocalization.text("Done"), style: .cancel))
        present(alert, animated: true)
    }
}

@MainActor final class OnboardingAccountModel: NSObject, ObservableObject, ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding, ASWebAuthenticationPresentationContextProviding {
    @Published var signup = false
    @Published var email = ""
    @Published var username = ""
    @Published var password = ""
    @Published var lastUsed = UserDefaults.standard.string(forKey: "last_auth_method")
    @Published var busy = false
    @Published var message: String?
    @Published var needsUsername = false
    @Published var needsLink = false
    @Published private(set) var canChooseUsername = false
    @Published private(set) var customServer = OnboardingAccountModel.savedCustomServer()
    /// The work email step of "Sign in with single sign-on" is showing (SingleSignOn.swift).
    @Published private(set) var singleSignOn = false
    @Published var workEmail = ""
    /// An account a team's single sign-on closed, told so at sign in, with "Email me my sites".
    @Published private(set) var closedAccount: OnboardingClosedAccount?
    weak var controller: UIViewController?
    private var provider = ""
    private var verifier = ""
    private var state = ""
    private var ticket = ""
    private var webSession: ASWebAuthenticationSession?
    private var appleController: ASAuthorizationController?
    private var automaticAppleUsername: String?
    private let authenticationFinished: (String, Bool) -> Void
    /// Made when single sign-on is first used, so an account that never presses it costs nothing.
    private var singleSignOnSignIn: SingleSignOnSignIn?
    var deletionSession: AccountDeletionSession?
    var onReauthenticated: ((String) -> Void)?

    init(authenticationFinished: @escaping (String, Bool) -> Void = { method, _ in
        UserDefaults.standard.set(method, forKey: "last_auth_method")
        NewsBlurAppDelegate.shared()?.finishAuthentication()
    }, singleSignOn: SingleSignOnSignIn? = nil) {
        self.authenticationFinished = authenticationFinished
        super.init()
        if let singleSignOn { adopt(singleSignOn) }
    }

    func emailSignIn() {
        guard !busy else { return }
        busy = true
        message = nil
        closedAccount = nil
        Task {
            defer { busy = false }
            do {
                if needsUsername || needsLink { try await complete() }
                else {
                    guard !username.isEmpty, !password.isEmpty, !signup || !email.isEmpty else {
                        throw OnboardingAPI.error("Fill in the fields to continue.")
                    }
                    _ = try await OnboardingAPI.request(signup ? "/api/signup" : "/api/login", body: [
                        "username": username, "password": password, "email": email, "api": "1"
                    ])
                    finish(method: "email", created: signup)
                }
            } catch {
                // OnboardingAccountViewController.swift: a closed account's right password reads the server's sentence
                // with "Email me my sites"; every other refusal reads as before.
                if let key = OnboardingAPI.closedSitesKey(error) {
                    closedAccount = OnboardingClosedAccount(message: error.localizedDescription, sitesKey: key)
                } else {
                    message = error.localizedDescription
                }
            }
        }
    }

    func social(_ name: String) {
        guard !busy else { return }
        busy = true
        message = nil
        closedAccount = nil
        Task {
            do {
                let result = try await prepareSocial(name)
                if name == "apple" {
                    let request = ASAuthorizationAppleIDProvider().createRequest()
                    request.requestedScopes = [.email]
                    request.nonce = result["nonce"] as? String
                    let authorization = ASAuthorizationController(authorizationRequests: [request])
                    authorization.delegate = self
                    authorization.presentationContextProvider = self
                    appleController = authorization
                    authorization.performRequests()
                } else {
                    guard let address = result["url"] as? String, let url = URL(string: address) else { throw OnboardingAPI.error("Unable to start Google sign-in.") }
                    let session = ASWebAuthenticationSession(url: url, callbackURLScheme: "newsblur-auth") { [weak self] url, error in
                        Task { @MainActor in
                            guard let self else { return }
                            defer { self.busy = false; self.webSession = nil }
                            guard let url else {
                                if (error as? ASWebAuthenticationSessionError)?.code != .canceledLogin { self.message = error?.localizedDescription }
                                return
                            }
                            let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
                            guard url.scheme == "newsblur-auth", url.host == "complete",
                                  let ticket = items.first(where: { $0.name == "ticket" })?.value else {
                                self.message = items.first(where: { $0.name == "error" })?.value ?? "Google sign-in failed. Please try again."
                                return
                            }
                            self.ticket = ticket
                            do { try await self.complete() } catch { self.message = error.localizedDescription }
                        }
                    }
                    session.presentationContextProvider = self
                    session.prefersEphemeralWebBrowserSession = deletionSession != nil
                    webSession = session
                    if !session.start() { throw OnboardingAPI.error("Unable to open Google sign-in. Please try again.") }
                }
            } catch { message = error.localizedDescription; busy = false }
        }
    }

    func prepareSocial(_ name: String) async throws -> [String: Any] {
        try deletionSession?.validate()
        provider = name
        needsLink = false
        needsUsername = false
        canChooseUsername = false
        automaticAppleUsername = nil
        if name == "apple", deletionSession == nil {
            // OnboardingAccountViewController.swift never reuses a draft password signup's identity fields.
            username = ""
            password = ""
        }
        // OnboardingAccountViewController.swift binds the callback ticket to this app session.
        verifier = UUID().uuidString + UUID().uuidString
        let challenge = SHA256.hash(data: Data(verifier.utf8)).map { String(format: "%02x", $0) }.joined()
        var body = ["provider": name, "challenge": challenge]
        if deletionSession != nil { body["purpose"] = "delete_account" }
        let result = try await OnboardingAPI.request("/api/social/start", body: body)
        try deletionSession?.validate()
        guard let state = result["state"] as? String else { throw OnboardingAPI.error("Unable to start sign-in.") }
        self.state = state
        return result
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithAuthorization authorization: ASAuthorization) {
        Task {
            defer { busy = false; appleController = nil }
            do {
                guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential else {
                    throw OnboardingAPI.error("Apple did not return an identity token.")
                }
                ticket = try await exchangeAppleCredential(identityToken: credential.identityToken, authorizationCode: credential.authorizationCode)
                try await complete()
            } catch { message = error.localizedDescription }
        }
    }

    func exchangeAppleCredential(identityToken: Data?, authorizationCode: Data?) async throws -> String {
        try deletionSession?.validate()
        guard let identityToken, let token = String(data: identityToken, encoding: .utf8) else {
            throw OnboardingAPI.error("Apple did not return an identity token.")
        }
        var body = ["state": state, "id_token": token]
        // OnboardingAccountViewController.swift supplies Apple's one-time code for revocation only during account deletion.
        if deletionSession != nil, let authorizationCode,
           let code = String(data: authorizationCode, encoding: .utf8), !code.isEmpty {
            body["authorization_code"] = code
        }
        let result = try await OnboardingAPI.request("/api/social/apple", body: body)
        try deletionSession?.validate()
        guard let ticket = result["ticket"] as? String else { throw OnboardingAPI.error("Apple sign-in failed.") }
        return ticket
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        busy = false
        appleController = nil
        if (error as? ASAuthorizationError)?.code != .canceled { message = error.localizedDescription }
    }

    func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor { self.controller?.view.window ?? ASPresentationAnchor() }
    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor { controller?.view.window ?? ASPresentationAnchor() }

    func complete(ticket: String) async throws {
        self.ticket = ticket
        try await complete()
    }

    func connectExistingAccount() {
        guard needsUsername, !busy else { return }
        needsUsername = false
        needsLink = true
        canChooseUsername = true
        password = ""
        message = nil
    }

    func createNewAccountInstead() {
        guard needsLink, canChooseUsername, !busy else { return }
        needsLink = false
        needsUsername = true
        canChooseUsername = false
        username = ""
        password = ""
        message = nil
    }

    private func complete() async throws {
        try deletionSession?.validate()
        let automaticAppleSignup = provider == "apple" && deletionSession == nil && !needsLink
        var result: [String: Any] = [:]
        for attempt in 0..<3 {
            if automaticAppleSignup && automaticAppleUsername == nil {
                // OnboardingAccountViewController.swift supplies an opaque username; social_auth.py uses Apple's verified email.
                let suffix = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(22)
                automaticAppleUsername = "reader_" + String(suffix)
            }
            var body = ["ticket": ticket, "verifier": verifier,
                        "username": automaticAppleSignup ? (automaticAppleUsername ?? "") : (needsUsername || needsLink ? username : ""),
                        "password": needsLink ? password : ""]
            if needsLink { body["action"] = "link" }
            result = try await OnboardingAPI.request("/api/social/complete", body: body)
            if automaticAppleSignup && result["link_required"] as? Bool == true
                && result["can_choose_username"] as? Bool == true {
                // OnboardingAccountViewController.swift retries only random-name collisions, never same-email account linking.
                guard attempt < 2, let replacementTicket = result["ticket"] as? String, !replacementTicket.isEmpty else {
                    throw OnboardingAPI.error(NBLocalization.text("The request failed. Please try again."))
                }
                ticket = replacementTicket
                automaticAppleUsername = nil
                continue
            }
            if automaticAppleSignup && result["username_required"] as? Bool == true {
                throw OnboardingAPI.error(NBLocalization.text("The request failed. Please try again."))
            }
            break
        }
        if let deletionSession {
            try deletionSession.validate()
            guard let token = result["delete_token"] as? String, !token.isEmpty else {
                throw OnboardingAPI.error("Unable to verify your account. Please try again.")
            }
            self.ticket = ""
            onReauthenticated?(token)
            return
        }
        if result["link_required"] as? Bool == true || result["username_required"] as? Bool == true {
            ticket = result["ticket"] as? String ?? ""
            needsLink = result["link_required"] as? Bool == true
            needsUsername = result["username_required"] as? Bool == true
            canChooseUsername = needsLink && (result["can_choose_username"] as? Bool == true)
            message = result["message"] as? String
            password = ""
            return
        }
        finish(method: provider, created: result["created"] as? Bool == true)
    }

    func cancelAuthentication() {
        deletionSession?.cancelled = true
        webSession?.cancel()
        webSession = nil
        appleController = nil
        singleSignOnSignIn?.cancel()
        busy = false
        cancelContinuation()
    }

    func cancelContinuation() {
        needsLink = false
        needsUsername = false
        canChooseUsername = false
        ticket = ""
        automaticAppleUsername = nil
        password = ""
        message = nil
        closedAccount = nil
    }

    /// "New to NewsBlur? Create an account" and its way back.
    func toggleSignup() {
        signup.toggle()
        message = nil
        closedAccount = nil
    }

    // MARK: Single sign-on (SingleSignOn.swift)

    /// "Sign in with single sign-on": the work email step, asking nothing of the server yet.
    func openSingleSignOn() {
        guard !busy else { return }
        singleSignOn = true
        message = nil
        closedAccount = nil
    }

    /// The way back from the work email step, which drops a sign in still waiting.
    func leaveSingleSignOn() {
        singleSignOnSignIn?.cancel()
        singleSignOn = false
        busy = false
        message = nil
        closedAccount = nil
    }

    /// Continue: does nothing with an empty field; otherwise starts a sign in with a new verifier.
    func continueSingleSignOn() {
        guard singleSignOn, !busy, !SingleSignOnRules.workEmail(workEmail).isEmpty else { return }
        message = nil
        closedAccount = nil
        busy = true
        if !singleSignOnSession().start(email: workEmail) { busy = false }
    }

    /// "Email me my sites": the key goes once, and the answer's sentence takes the button's place.
    func emailMySites() {
        guard var closed = closedAccount, let key = closed.sitesKey, !closed.sending else { return }
        closed.sitesKey = nil
        closed.sending = true
        closedAccount = closed
        singleSignOnSession().askForSites(key: key) { [weak self] answer in
            guard let self, var current = self.closedAccount, current.id == closed.id else { return }
            current.sending = false
            current.answer = answer
            self.closedAccount = current
        }
    }

    private func singleSignOnSession() -> SingleSignOnSignIn {
        if let singleSignOnSignIn { return singleSignOnSignIn }
        let made = SingleSignOnSignIn(requests: SingleSignOnFixtures.requests(),
                                      browser: SingleSignOnFixtures.browser { [weak self] in self?.controller?.view.window })
        adopt(made)
        return made
    }

    private func adopt(_ signIn: SingleSignOnSignIn) {
        singleSignOnSignIn = signIn
        signIn.finished = { [weak self] outcome in self?.singleSignOnFinished(outcome) }
    }

    /// The sign in's answer: signed in finishes as Apple and Google do; anything else keeps the step and the email
    /// typed, with what the answer says under the field.
    private func singleSignOnFinished(_ outcome: SingleSignOnOutcome) {
        busy = false
        switch outcome {
        case .nothing:
            break
        case let .message(text):
            message = text
        case let .closed(text, key):
            closedAccount = OnboardingClosedAccount(message: text, sitesKey: key)
        case let .signedIn(created):
            singleSignOn = false
            workEmail = ""
            finish(method: "sso", created: created)
        }
    }

    /// Points login and signup at a self-hosted server right away; blank restores NewsBlur.
    /// Returns false, changing nothing, when the entry names no host.
    func setCustomServer(_ entry: String) -> Bool {
        let entry = entry.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let server = entry.isEmpty ? "" : NewsBlurAppDelegate.normalizedServerURLString(entry) else { return false }
        NewsBlurAppDelegate.shared()?.setCustomDomainPreference(server)
        customServer = server
        // OnboardingAccountViewController.swift drops a social sign-in ticket issued by the previous server, and a
        // single sign-on still waiting on it.
        singleSignOnSignIn?.cancel()
        cancelContinuation()
        return true
    }

    func refreshCustomServer() { customServer = Self.savedCustomServer() }

    private static func savedCustomServer() -> String {
        NewsBlurAppDelegate.normalizedServerURLString(UserDefaults.standard.string(forKey: "custom_domain")) ?? ""
    }

    private func finish(method: String, created: Bool) {
        lastUsed = method
        password = ""
        cancelContinuation()
        authenticationFinished(method, created)
        controller?.dismiss(animated: true)
    }
}

/// OnboardingAccountViewController.swift: an account a team's single sign-on closed, as the password sign in or the
/// single sign-on finish said (contract, "Email me my sites"). The key is held only until it is used, once.
struct OnboardingClosedAccount: Equatable {
    let id = UUID()
    let message: String
    var sitesKey: String?
    var sending = false
    /// The answer to "Email me my sites", shown in place of the button.
    var answer: String?
}

// OnboardingAccountViewController.swift binds deletion to the existing authenticated browsing session.
@MainActor final class AccountDeletionSession {
    let username = NewsBlurAppDelegate.shared()?.activeUsername
    let server = NewsBlurAppDelegate.shared()?.url
    private let generation = NewsBlurAppDelegate.shared()?.feedsViewController.feedListAccountGeneration
    var cancelled = false

    func validate() throws {
        let app = NewsBlurAppDelegate.shared()
        guard !cancelled, let username, !username.isEmpty, username == app?.activeUsername,
              server == app?.url, generation == app?.feedsViewController.feedListAccountGeneration else {
            throw OnboardingAPI.error("Your account session changed. Close this dialog and try again.")
        }
    }
}

@MainActor final class AccountDeletionModel: ObservableObject {
    @Published var providers: [String] = []
    @Published var loading = true
    @Published var deleting = false
    @Published var confirmation = ""
    @Published var message: String?
    @Published private(set) var isVerified = false
    @Published private(set) var useLegacyDeletion = false
    let authentication = OnboardingAccountModel()
    let session = AccountDeletionSession()
    private var deleteToken: String?
    private let onDeleted: (Bool) -> Void
    var onLegacy: (() -> Void)?

    init(onDeleted: @escaping (Bool) -> Void) {
        self.onDeleted = onDeleted
        authentication.deletionSession = session
        authentication.onReauthenticated = { [weak self] token in
            self?.deleteToken = token
            self?.isVerified = true
            self?.message = nil
        }
    }

    func load() async {
        loading = true
        message = nil
        defer { loading = false }
        do {
            try session.validate()
            guard let server = session.server, let url = URL(string: server + "/api/social/account") else {
                throw OnboardingAPI.error("Invalid server address.")
            }
            let (data, response) = try await OnboardingAPI.session.data(for: URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData))
            try session.validate()
            guard let http = response as? HTTPURLResponse else { throw OnboardingAPI.error("Unable to load your account. Please try again.") }
            if http.statusCode == 404 || ((200...299).contains(http.statusCode) && http.mimeType == "text/html") {
                useLegacyDeletion = true
            } else {
                guard (200...299).contains(http.statusCode),
                      let json = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                      json["code"] as? Int == 1, let linked = json["providers"] as? [String] else {
                    throw OnboardingAPI.error("Unable to load your account. Please try again.")
                }
                providers = linked.contains("apple") ? ["apple"] : linked.filter { $0 == "google" }
                useLegacyDeletion = providers.isEmpty
            }
            if useLegacyDeletion { onLegacy?() }
        } catch { message = error.localizedDescription }
    }

    func deleteAccount() async {
        guard !deleting, isVerified, let deleteToken, confirmation == "Delete" else { return }
        deleting = true
        message = nil
        defer { deleting = false }
        do {
            try session.validate()
            let result = try await OnboardingAPI.request("/api/social/delete_account", body: ["delete_token": deleteToken, "confirm": "Delete"])
            try session.validate()
            self.deleteToken = nil
            isVerified = false
            onDeleted(result["apple_revocation_required"] as? Bool == true)
        } catch {
            self.deleteToken = nil
            isVerified = false
            confirmation = ""
            message = error.localizedDescription
        }
    }

    func cancel() {
        session.cancelled = true
        deleteToken = nil
        isVerified = false
        authentication.cancelAuthentication()
    }
}

@objc final class AccountDeletionController: UIViewController {
    private(set) var model: AccountDeletionModel!

    static func configurePresentation(for deletion: AccountDeletionController) {
        deletion.modalPresentationStyle = UIDevice.current.userInterfaceIdiom == .phone ? .pageSheet : .formSheet
        deletion.preferredContentSize = CGSize(width: 520, height: 520)
        deletion.isModalInPresentation = true
        if UIDevice.current.userInterfaceIdiom == .phone {
            WindowLightSheetHelper.configureMediumSheet(deletion.sheetPresentationController)
        }
    }

    @objc(presentFromController:) static func present(from controller: UIViewController) {
        let deletion = AccountDeletionController()
        configurePresentation(for: deletion)
        controller.present(deletion, animated: true)
    }

    override func loadView() {
        model = AccountDeletionModel { [weak self] needsAppleRevocation in
            guard let self else { return }
            self.dismiss(animated: true) {
                guard (try? self.model.session.validate()) != nil, let app = NewsBlurAppDelegate.shared() else { return }
                // OnboardingAccountViewController.swift invalidates queued account work before returning to login after deletion.
                app.cancelOfflineQueue()
                app.feedsViewController.resetForAccountChange()
                app.feedDetailViewController.resetForAccountChange()
                app.activeUsername = nil
                app.activeStory = nil
                UserDefaults.standard.removeObject(forKey: "active_username")
                app.showLogin()
                if needsAppleRevocation {
                    (app.loginViewController as? OnboardingAccountViewController)?.showAppleRevocationNoticeWhenVisible()
                }
            }
        }
        model.onLegacy = { [weak self] in
            guard let self, let server = self.model.session.server else { return }
            self.dismiss(animated: true) {
                guard (try? self.model.session.validate()) != nil, let url = URL(string: server + "/profile/delete_account") else { return }
                NewsBlurAppDelegate.shared()?.show(inAppBrowser: url, withCustomTitle: "Delete Account", fromSender: nil)
            }
        }
        model.authentication.controller = self
        let host = UIHostingController(rootView: AccountDeletionView(model: model, cancel: { [weak self] in
            self?.model.cancel()
            self?.dismiss(animated: true)
        }))
        view = UIView()
        addChild(host)
        view.addSubview(host.view)
        host.view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            host.view.topAnchor.constraint(equalTo: view.topAnchor), host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor), host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor)
        ])
        host.didMove(toParent: self)
    }
}

private struct AccountDeletionView: View {
    @ObservedObject var model: AccountDeletionModel
    @ObservedObject var authentication: OnboardingAccountModel
    let cancel: () -> Void

    init(model: AccountDeletionModel, cancel: @escaping () -> Void) {
        self.model = model
        self.authentication = model.authentication
        self.cancel = cancel
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            WindowLightSheetHeader(
                title: NBLocalization.text("Delete account"),
                closeAccessibilityId: "account-deletion-close-button",
                onClose: model.deleting ? nil : cancel
            )
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Image(systemName: model.isVerified ? "person.crop.circle.badge.checkmark" : "person.crop.circle.badge.minus")
                        .font(.system(size: 42, weight: .light)).foregroundStyle(DiscoverColors.textSecondary).accessibilityHidden(true)
                    Text(model.isVerified ? NBLocalization.text("Your identity is verified") : NBLocalization.text("Verify your identity first"))
                        .font(.title3.weight(.semibold))
                    Text(NBLocalization.text("Deleting your account permanently removes your feeds, saved stories, and account data. This cannot be undone."))
                        .foregroundStyle(DiscoverColors.textSecondary)
                    if model.loading { ProgressView("Loading account…").frame(maxWidth: .infinity).padding() }
                    else if model.isVerified {
                        Text(String(format: NBLocalization.text("Type %1$@ to permanently delete %2$@."),
                                    "Delete", model.session.username ?? NBLocalization.text("your account"))).font(.subheadline)
                        TextField(text: $model.confirmation) { Text(verbatim: "Delete") }
                            .textInputAutocapitalization(.never).autocorrectionDisabled()
                            .padding(14).background(DiscoverColors.cardBackground, in: RoundedRectangle(cornerRadius: 12))
                            .accessibilityIdentifier("account-deletion.confirmation")
                        Button(role: .destructive) { Task { await model.deleteAccount() } } label: {
                            Text(NBLocalization.text("Permanently delete account")).fontWeight(.semibold).frame(maxWidth: .infinity).padding(.vertical, 8)
                        }.buttonStyle(.borderedProminent).tint(.red)
                            .disabled(model.confirmation != "Delete" || model.deleting)
                            .accessibilityIdentifier("account-deletion.submit")
                        if model.deleting { ProgressView("Deleting account…") }
                    } else {
                        ForEach(model.providers, id: \.self) { provider in
                            Button { authentication.social(provider) } label: {
                                HStack(spacing: 12) {
                                    if provider == "apple" { Image(systemName: "apple.logo").font(.title2) }
                                    else { Image("google-signin").resizable().frame(width: 22, height: 22) }
                                    Text(provider == "apple" ? NBLocalization.text("Verify with Apple") : NBLocalization.text("Verify with Google")).fontWeight(.semibold)
                                    Spacer()
                                }.padding(16).windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
                            }.buttonStyle(.plain).disabled(authentication.busy)
                        }
                        if authentication.busy { ProgressView("Verifying your identity…") }
                        if model.providers.isEmpty && model.message != nil {
                            Button(NBLocalization.text("Try again")) { Task { await model.load() } }
                        }
                    }
                    if let message = model.message ?? authentication.message {
                        Text(message).font(.subheadline).foregroundStyle(.red).accessibilityIdentifier("account-deletion.error")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 20)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
        }
        .foregroundStyle(WindowLightSheetPalette.textPrimary)
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
        .task { await model.load() }
    }
}

struct OnboardingAccountView: View {
    @State private var language = NBLocalization.language
    @State private var showsCustomServer = false
    @FocusState private var workEmailFocused: Bool
    @ObservedObject var model: OnboardingAccountModel
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    private let gold = Color(red: 251 / 255, green: 219 / 255, blue: 155 / 255)
    private var continuation: Bool { model.needsUsername || model.needsLink }
    var body: some View {
        GeometryReader { geometry in
            ScrollView {
                VStack(spacing: 22) {
                    Picker(NBLocalization.text("Language"), selection: $language) {
                        Text(NBLocalization.automaticLabel).tag("auto")
                        ForEach(NBLocalization.languages, id: \.0) { code, name in
                            Text(name).tag(code)
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(gold)
                    .onChange(of: language) { _, value in NBLocalization.apply(value, pending: true) }
                    .disabled(model.busy)
                    VStack(spacing: 12) {
                        // OnboardingAccountViewController.swift: the mark and the lettering share one line,
                        // so the form sits higher on the screen.
                        HStack(spacing: 12) {
                            Image(uiImage: UIImage(named: "BrandMark") ?? UIImage(systemName: "sun.max.fill")!)
                                .resizable().scaledToFit().frame(width: 64, height: 64)
                                .shadow(color: gold.opacity(0.4), radius: 20)
                                .accessibilityHidden(true)
                            // OnboardingAccountViewController.swift: the name is the brand's own lettering (BrandType).
                            Image("BrandType")
                                .resizable().scaledToFit().frame(height: 36)
                                .shadow(color: .black.opacity(0.5), radius: 2, y: 1)
                                .accessibilityLabel(Text(verbatim: "NewsBlur"))
                                .accessibilityAddTraits(.isHeader)
                        }
                        Text(NBLocalization.text("A personal news reader bringing\npeople together to talk about the world."))
                            .font(.custom("ChronicleSSm-BookItalic", size: 16, relativeTo: .subheadline))
                            .multilineTextAlignment(.center).foregroundColor(gold)
                            .shadow(color: .black.opacity(0.3), radius: 0, y: 1)
                    }.padding(.top, 16)
                    VStack(alignment: .leading, spacing: 16) {
                        if model.singleSignOn { singleSignOnStep } else { accountForm }
                    }.padding(22)
                        .background {
                            if reduceTransparency { Color(red: 0.12, green: 0.16, blue: 0.16) }
                            else { OnboardingAccountGlass() }
                        }
                        .clipShape(RoundedRectangle(cornerRadius: 20))
                        .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(.white.opacity(0.15), lineWidth: 0.5))
                        .disabled(model.busy)
                    if !continuation && !model.singleSignOn {
                        Button(model.signup ? NBLocalization.text("Already have an account? Sign in") : NBLocalization.text("New to NewsBlur? Create an account")) {
                            model.toggleSignup()
                        }.disabled(model.busy)
                    }
                    Button(model.customServer.isEmpty ? NBLocalization.text("Use a custom server") : model.customServer) {
                        showsCustomServer = true
                    }
                    .font(.custom("WhitneySSm-Book", size: 13, relativeTo: .footnote)).foregroundColor(.white.opacity(0.7))
                    .lineLimit(1).truncationMode(.middle)
                    .disabled(model.busy)
                    .accessibilityIdentifier("onboarding.custom-server")
                }.padding(24).frame(maxWidth: 520).frame(maxWidth: .infinity, minHeight: geometry.size.height)
            }
        }.font(.custom("WhitneySSm-Book", size: 16, relativeTo: .body)).foregroundColor(.white).tint(gold).preferredColorScheme(.dark)
            .sheet(isPresented: $showsCustomServer) { OnboardingCustomServerView(model: model).tint(gold) }
    }

    /// Sign in, Create an account, and the continuations of an Apple or Google sign in.
    @ViewBuilder private var accountForm: some View {
        Text(continuation ? (model.needsLink ? NBLocalization.text("Connect your account") : NBLocalization.text("Choose your username")) : (model.signup ? NBLocalization.text("Create an account") : NBLocalization.text("Welcome back")))
            .font(.custom("GothamNarrow-Medium", size: 24, relativeTo: .title2))
        if !continuation {
            // OnboardingAccountViewController.swift offers Apple and Google only for NewsBlur's own server.
            if model.customServer.isEmpty {
                VStack(alignment: .trailing, spacing: 6) {
                    SignInWithAppleButton(.signIn, onRequest: { _ in }, onCompletion: { _ in })
                        .signInWithAppleButtonStyle(.white).frame(height: 50)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                        .overlay { Button { model.social("apple") } label: { Color.clear.contentShape(Rectangle()) }.accessibilityLabel(NBLocalization.text("Sign in with Apple")) }
                    if model.lastUsed == "apple" { badge }
                }
                VStack(alignment: .trailing, spacing: 6) {
                    Button { model.social("google") } label: {
                        HStack(spacing: 12) { Image("google-signin").resizable().frame(width: 20, height: 20); Text(NBLocalization.text("Sign in with Google")).font(.system(size: 17, weight: .medium)) }.frame(maxWidth: .infinity).frame(height: 50)
                            .foregroundColor(.black).background(.white).clipShape(RoundedRectangle(cornerRadius: 7))
                    }
                    if model.lastUsed == "google" { badge }
                }
            }
            // OnboardingAccountViewController.swift: single sign-on goes through whichever server the app uses, so it
            // shows on a custom server too, under Apple and Google and quieter than they are (SingleSignOn.swift).
            VStack(alignment: .trailing, spacing: 6) {
                Button { model.openSingleSignOn() } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "building.2.fill").font(.system(size: 17)).accessibilityHidden(true)
                        Text(NBLocalization.text("Sign in with single sign-on")).font(.system(size: 17, weight: .medium))
                            .multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
                    }.padding(.horizontal, 12).frame(maxWidth: .infinity).frame(minHeight: 50)
                        .foregroundColor(.white).background(.white.opacity(0.12)).clipShape(RoundedRectangle(cornerRadius: 7))
                        .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(.white.opacity(0.25), lineWidth: 0.5))
                }
                .accessibilityIdentifier("onboarding.single-sign-on")
                if model.lastUsed == "sso" { badge }
            }
            HStack { Rectangle().frame(height: 1); Text(NBLocalization.text("or")).font(.caption); Rectangle().frame(height: 1) }.foregroundColor(.white.opacity(0.35))
        }
        if model.signup && !continuation {
            field("Email", text: $model.email).keyboardType(.emailAddress).textContentType(.emailAddress)
        }
        if model.needsLink {
            Text(NBLocalization.text("Enter your existing NewsBlur username or email and NewsBlur password."))
                .font(.subheadline)
        }
        field(model.needsUsername || (model.signup && !continuation) ? "Username" : "Username or email", text: $model.username).textContentType(.username)
        if !model.needsUsername {
            SecureField(model.needsLink ? "NewsBlur password" : "Password", text: $model.password,
                        prompt: Text(model.needsLink ? NBLocalization.text("NewsBlur password") : NBLocalization.text("Password")).foregroundColor(.white.opacity(0.65))).textContentType(model.signup && !continuation ? .newPassword : .password)
                .padding(15).background(.white.opacity(0.12)).clipShape(RoundedRectangle(cornerRadius: 12))
        }
        if !continuation && model.lastUsed == "email" { HStack { Spacer(); badge } }
        if let message = model.message { problem(message) }
        closedAccountNotice
        Button(continuation ? NBLocalization.text("Continue") : model.signup ? NBLocalization.text("Create account") : NBLocalization.text("Sign in")) { model.emailSignIn() }
            .buttonStyle(OnboardingAccountButtonStyle())
        if model.busy { ProgressView("Signing in…").tint(.white).frame(maxWidth: .infinity) }
        if model.needsUsername {
            Button(NBLocalization.text("Connect an existing account")) { model.connectExistingAccount() }
                .accessibilityIdentifier("onboarding.connect-existing-account")
        }
        if model.needsLink && model.canChooseUsername {
            Button(NBLocalization.text("Create a new account instead")) { model.createNewAccountInstead() }
                .accessibilityIdentifier("onboarding.create-new-account")
        }
        if continuation { Button(NBLocalization.text("Use another sign-in method")) { model.cancelContinuation() } }
        if model.needsLink || (!continuation && !model.signup) {
            Link(NBLocalization.text("Forgot your password?"), destination: URL(string: (NewsBlurAppDelegate.shared()?.url ?? "https://www.newsblur.com") + "/profile/forgot_password")!)
        }
    }

    /// "Sign in with single sign-on": the work email, asked in the app on its own step (SingleSignOn.swift).
    @ViewBuilder private var singleSignOnStep: some View {
        Text(NBLocalization.text("Sign in with single sign-on"))
            .font(.custom("GothamNarrow-Medium", size: 24, relativeTo: .title2))
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
        Text(NBLocalization.text("Type your work email to sign in through your team's provider."))
            .font(.subheadline).foregroundColor(.white.opacity(0.8)).fixedSize(horizontal: false, vertical: true)
        field(NBLocalization.text("Work email"), text: $model.workEmail)
            .keyboardType(.emailAddress).textContentType(.emailAddress)
            .submitLabel(.continue).onSubmit { model.continueSingleSignOn() }
            .focused($workEmailFocused)
            .onAppear { workEmailFocused = true }
            .accessibilityIdentifier("onboarding.single-sign-on.email")
        if let message = model.message { problem(message) }
        closedAccountNotice
        Button(NBLocalization.text("Continue")) { model.continueSingleSignOn() }
            .buttonStyle(OnboardingAccountButtonStyle())
            .disabled(SingleSignOnRules.workEmail(model.workEmail).isEmpty)
            .accessibilityIdentifier("onboarding.single-sign-on.continue")
        if model.busy { ProgressView("Signing in…").tint(.white).frame(maxWidth: .infinity) }
        Button(NBLocalization.text("Use another sign-in method")) { model.leaveSingleSignOn() }
            .accessibilityIdentifier("onboarding.single-sign-on.back")
    }

    /// A closed account's sentence as the server sent it, with "Email me my sites" until it is pressed, then the
    /// answer in its place.
    @ViewBuilder private var closedAccountNotice: some View {
        if let closed = model.closedAccount {
            problem(closed.message)
            if let answer = closed.answer {
                Text(verbatim: answer).font(.subheadline).foregroundColor(.white.opacity(0.9)).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("onboarding.closed-account.answer")
            } else if closed.sending {
                ProgressView().tint(.white).frame(maxWidth: .infinity)
            } else if closed.sitesKey != nil {
                Button { model.emailMySites() } label: {
                    Text(NBLocalization.text("Email me my sites")).font(.callout.weight(.medium))
                        .multilineTextAlignment(.center).padding(.vertical, 10).padding(.horizontal, 12)
                        .frame(maxWidth: .infinity).frame(minHeight: 44)
                        .foregroundColor(.white).background(.white.opacity(0.12)).clipShape(RoundedRectangle(cornerRadius: 12))
                        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(.white.opacity(0.25), lineWidth: 0.5))
                }
                .accessibilityIdentifier("onboarding.closed-account.email-sites")
            }
        }
    }

    private func problem(_ text: String) -> some View {
        Text(text).font(.subheadline).foregroundColor(Color(red: 1, green: 0.84, blue: 0.60)).fixedSize(horizontal: false, vertical: true)
    }

    private var badge: some View { Text(NBLocalization.text("Last used")).font(.caption.weight(.semibold)).padding(.horizontal, 8).padding(.vertical, 3).background(.white.opacity(0.15)).clipShape(Capsule()) }
    private func field(_ title: String, text: Binding<String>) -> some View {
        TextField(title, text: text, prompt: Text(title).foregroundColor(.white.opacity(0.65))).textInputAutocapitalization(.never).autocorrectionDisabled()
            .padding(15).background(.white.opacity(0.12)).clipShape(RoundedRectangle(cornerRadius: 12))
    }
}

// OnboardingAccountViewController.swift matches Android's CustomServerDialog in LoginScreen.kt.
private struct OnboardingCustomServerView: View {
    @ObservedObject var model: OnboardingAccountModel
    @Environment(\.dismiss) private var dismiss
    @State private var server: String
    @State private var invalid = false
    @State private var height: CGFloat = 320
    @FocusState private var focused: Bool

    init(model: OnboardingAccountModel) {
        self.model = model
        _server = State(initialValue: model.customServer)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(NBLocalization.text("Custom server"))
                .font(.custom("GothamNarrow-Medium", size: 24, relativeTo: .title2))
            Text(NBLocalization.text("Leave this blank to use NewsBlur, or enter the URL of your self-hosted installation. It takes effect immediately for login and signup."))
                .font(.custom("WhitneySSm-Book", size: 14, relativeTo: .subheadline)).foregroundColor(.white.opacity(0.7))
                .fixedSize(horizontal: false, vertical: true)
            TextField(NBLocalization.text("Custom server"), text: $server,
                      prompt: Text(verbatim: "https://www.newsblur.com").foregroundColor(.white.opacity(0.65)))
                .keyboardType(.URL).textContentType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                .submitLabel(.done).focused($focused).onSubmit(save)
                .onChange(of: server) { invalid = false }
                .padding(15).background(.white.opacity(0.12)).clipShape(RoundedRectangle(cornerRadius: 12))
                .accessibilityIdentifier("onboarding.custom-server.field")
            if invalid {
                Text(NBLocalization.text("Enter a valid custom server URL."))
                    .font(.subheadline).foregroundColor(Color(red: 1, green: 0.84, blue: 0.60))
            }
            if !model.customServer.isEmpty {
                Button(NBLocalization.text("Reset")) {
                    _ = model.setCustomServer("")
                    dismiss()
                }.frame(maxWidth: .infinity, alignment: .trailing)
            }
            HStack(spacing: 20) {
                Button(NBLocalization.text("Cancel")) { dismiss() }
                    .keyboardShortcut(.cancelAction).foregroundColor(.white.opacity(0.7))
                Button(NBLocalization.text("Done"), action: save).buttonStyle(OnboardingAccountButtonStyle())
            }.padding(.top, 4)
        }
        .padding(24)
        .font(.custom("WhitneySSm-Book", size: 16, relativeTo: .body)).foregroundColor(.white)
        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { height = $0 }
        .presentationDetents([.height(height)])
        .presentationSizing(.form.fitted(horizontal: false, vertical: true))
        .presentationBackground { OnboardingAccountGlass() }
        .preferredColorScheme(.dark)
        .onAppear { focused = true }
    }

    private func save() {
        if model.setCustomServer(server) { dismiss() } else { invalid = true }
    }
}

// OnboardingAccountViewController.swift preserves the original UIKit glass treatment.
private struct OnboardingAccountGlass: UIViewRepresentable {
    func makeUIView(context: Context) -> UIVisualEffectView {
        UIVisualEffectView(effect: UIBlurEffect(style: .dark))
    }
    func updateUIView(_ view: UIVisualEffectView, context: Context) {}
}

private struct OnboardingAccountButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.custom("GothamNarrow-Medium", size: 17, relativeTo: .headline))
            .foregroundColor(.white)
            .frame(maxWidth: .infinity).padding(.vertical, 16)
            .background(LinearGradient(colors: [Color(red: 217 / 255, green: 166 / 255, blue: 33 / 255),
                                                Color(red: 184 / 255, green: 137 / 255, blue: 11 / 255)],
                                       startPoint: .top, endPoint: .bottom))
            .clipShape(RoundedRectangle(cornerRadius: 12))
            .opacity(isEnabled ? (configuration.isPressed ? 0.8 : 1) : 0.5)
    }
}
