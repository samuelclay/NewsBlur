import SwiftUI

// FeedLoginView.swift keeps the publisher fixed while the form is open. For a private
// subscription the server resolves the original URL from the owner's encrypted record.
struct FeedLoginTarget {
    let address: String
    let destination: String
    let feedID: Int?
    var isPrivate: Bool { address.isEmpty }

    init?(address: String) {
        guard Self.isSecure(address) else { return nil }
        self.address = address
        destination = address
        feedID = nil
    }

    init?(feed: [AnyHashable: Any]) {
        guard let id = Int(String(describing: feed["id"] ?? "")), id > 0,
              let address = feed["feed_address"] as? String else { return nil }
        let isPrivate = feed["is_authenticated_feed"] as? Bool == true
        guard let destination = isPrivate ? feed["feed_link"] as? String : address,
              Self.isSecure(destination) else { return nil }
        self.address = isPrivate ? "" : address
        self.destination = destination
        feedID = id
    }

    static func isSecure(_ address: String) -> Bool {
        guard !address.contains("\\"), !address.contains(where: \.isWhitespace),
              let parts = URLComponents(string: address), parts.scheme?.lowercased() == "https",
              parts.fragment == nil, let host = parts.host, !host.isEmpty else { return false }
        return parts.user == nil && parts.password == nil
    }

    static func hasUserInfo(_ text: String) -> Bool {
        let input = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard input.contains("@"), !input.hasPrefix("@") else { return false }
        let scheme = input.range(of: "^[a-zA-Z][a-zA-Z0-9+.-]*://", options: .regularExpression)
        let rest = input[(scheme?.upperBound ?? input.startIndex)...]
        return rest.drop(while: { $0 == "/" }).prefix(while: { !"/?#".contains($0) }).contains("@")
    }
}

struct FeedLogin {
    enum Method: String, CaseIterable {
        case basic, bearer, cookie, header

        var label: String {
            switch self {
            case .basic: return NBLocalization.text("HTTP Basic")
            case .bearer: return NBLocalization.text("Bearer token")
            case .cookie: return NBLocalization.text("Cookie")
            case .header: return NBLocalization.text("Custom header")
            }
        }

        var secretLabel: String {
            switch self {
            case .basic: return NBLocalization.text("Password (optional)")
            case .header: return NBLocalization.text("Header value")
            case .bearer, .cookie: return label
            }
        }
    }

    static var privacyNotice: String {
        NBLocalization.text("This feed is private. Other readers can’t find it in search or subscribe to it.")
    }

    var method: Method = .basic
    var username = ""
    var header = ""
    var secret = ""

    var isComplete: Bool {
        switch method {
        case .basic: return !username.trimmingCharacters(in: .whitespaces).isEmpty && !username.contains(":")
        case .header: return !header.isEmpty && !secret.isEmpty
        case .cookie, .bearer: return !secret.isEmpty
        }
    }

    var parameters: [String: String] {
        var fields = ["feed_auth_type": method.rawValue, "feed_auth_secret": secret]
        if method == .basic { fields["feed_auth_username"] = username }
        if method == .header { fields["feed_auth_header"] = header }
        return fields
    }
}

struct FeedLoginView: View {
    @ObservedObject var viewModel: AddSiteViewModel
    let target: FeedLoginTarget
    let onCancel: () -> Void
    // FeedLoginView.swift never puts login fields in AddSiteSheetViewController's shared view model.
    @State private var login = FeedLogin()

    private var loginNotice: String {
        let privacy = target.isPrivate
            ? FeedLogin.privacyNotice
            : NBLocalization.text("Saving a login makes this feed private. Other readers can’t find it in search or subscribe to it.")
        let storage = NBLocalization.text("NewsBlur encrypts and stores your login to fetch this feed. Use a feed-specific password if available.")
        return privacy + "\n\n" + storage
    }

    private var actionTitle: String {
        if target.isPrivate { return NBLocalization.text("Update login") }
        return target.feedID == nil ? NBLocalization.text("Add site") : NBLocalization.text("Save login")
    }

    var body: some View {
        VStack(spacing: 0) {
            WindowLightSheetHeader(title: NBLocalization.text("Feed login"), onClose: onCancel)
                .disabled(viewModel.isAdding)
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Label {
                        Text(verbatim: target.destination)
                            .environment(\.layoutDirection, .leftToRight)
                            .fixedSize(horizontal: false, vertical: true)
                    } icon: {
                        Image(systemName: "lock.fill")
                    }
                    .font(.subheadline)
                    .foregroundStyle(WindowLightSheetPalette.textSecondary)

                    VStack(alignment: .leading, spacing: 0) {
                        Picker(NBLocalization.text("Feed login"), selection: $login.method) {
                            ForEach(FeedLogin.Method.allCases, id: \.self) { method in
                                Text(method.label).tag(method)
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(WindowLightSheetPalette.primaryAction)
                        .onChange(of: login.method) { _, method in
                            login = FeedLogin(method: method)
                            viewModel.errorMessage = nil
                        }
                        .frame(minHeight: 48)
                        Divider()
                        if login.method == .basic {
                            TextField(NBLocalization.text("Username or email"), text: $login.username)
                                .frame(minHeight: 48)
                            Divider()
                        } else if login.method == .header {
                            TextField(NBLocalization.text("Header name"), text: $login.header)
                                .frame(minHeight: 48)
                            Divider()
                        }
                        SecureField(login.method.secretLabel, text: $login.secret)
                            .textContentType(.oneTimeCode)
                            .frame(minHeight: 48)
                    }
                    .privacySensitive()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .padding(.horizontal, 14)
                    .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)

                    if let message = viewModel.errorMessage {
                        Text(message).font(.subheadline).foregroundStyle(.red)
                    }

                    Label(loginNotice, systemImage: "info.circle")
                        .font(.footnote)
                        .foregroundStyle(WindowLightSheetPalette.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)

                    Button {
                        viewModel.addSite(login: login)
                    } label: {
                        Group {
                            if viewModel.isAdding {
                                ProgressView().tint(.white)
                            } else {
                                Text(actionTitle).fontWeight(.semibold)
                            }
                        }
                        .frame(maxWidth: .infinity, minHeight: 34)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(WindowLightSheetPalette.primaryAction)
                    .disabled(!login.isComplete)
                }
                .disabled(viewModel.isAdding)
                .foregroundStyle(WindowLightSheetPalette.textPrimary)
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .padding(.bottom)
            }
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
        .interactiveDismissDisabled(viewModel.isAdding)
        .task {
            // FeedLoginView.swift only prefills the method. Never replace a login the reader has started typing.
            if let method = await viewModel.savedLoginMethod(), login.method == .basic,
               login.username.isEmpty, login.secret.isEmpty, !viewModel.isAdding {
                login.method = method
            }
        }
    }
}
