//
//  AddSiteViewModel.swift
//  NewsBlur
//
//  Created by Claude on 2026-02-23.
//  Copyright 2026 NewsBlur. All rights reserved.
//

import Foundation
import Combine

protocol AddSiteViewModelAppEnvironment: AnyObject {
    var url: String? { get }
    var dictFoldersArray: Any? { get }
    var allowsFeedLogin: Bool { get }
    var account: String? { get }
}

extension AddSiteViewModelAppEnvironment {
    var allowsFeedLogin: Bool { false }
    var account: String? { nil }
}

final class DefaultAddSiteViewModelAppEnvironment: AddSiteViewModelAppEnvironment {
    var allowsFeedLogin: Bool {
        guard let app = NewsBlurAppDelegate.shared() else { return false }
        return app.isPremiumArchive || app.isPremiumPro
    }

    var account: String? { NewsBlurAppDelegate.shared()?.activeUsername }

    var url: String? {
        NewsBlurAppDelegate.shared()?.url
    }

    var dictFoldersArray: Any? {
        NewsBlurAppDelegate.shared()?.dictFoldersArray
    }
}

struct AutocompleteResult: Identifiable {
    let id: String
    let label: String
    let value: String
    let numSubscribers: Int
    let favicon: String?
    let lastStorySecondsAgo: Int?
    let lastStoryDate: String?

    init(dict: [String: Any]) {
        self.label = dict["feed_title"] as? String ?? dict["label"] as? String ?? ""
        self.value = dict["feed_address"] as? String ?? dict["value"] as? String ?? ""
        self.numSubscribers = dict["num_subscribers"] as? Int ?? dict["subs"] as? Int ?? 0
        self.favicon = dict["favicon"] as? String
        self.lastStorySecondsAgo = dict["last_story_seconds_ago"] as? Int
        self.lastStoryDate = dict["last_story_date"] as? String
        self.id = self.value
    }
}

@available(iOS 15.0, *)
@MainActor
class AddSiteViewModel: ObservableObject {
    @Published var searchText: String = ""
    @Published var autocompleteResults: [AutocompleteResult] = []
    @Published var selectedFolder: String = ""
    @Published var newFolderName: String = ""
    @Published var showAddFolder: Bool = false
    @Published var isSearching: Bool = false
    @Published var isAdding: Bool = false
    @Published var errorMessage: String?
    @Published var addedSuccess: Bool = false
    @Published var loginTarget: FeedLoginTarget?
    private(set) var updatedFeedID: Int?

    var onResultsAppeared: (() -> Void)?
    var onResultsCleared: (() -> Void)?
    var onAdded: (() -> Void)?

    private let appEnvironment: AddSiteViewModelAppEnvironment
    private let originalAccount: String?
    private let originalServer: String?
    private let session: URLSession
    private let cookieStorage: HTTPCookieStorage
    private var searchCache: [String: [AutocompleteResult]] = [:]
    private var debounceTimer: Timer?

    init(
        appEnvironment: AddSiteViewModelAppEnvironment = DefaultAddSiteViewModelAppEnvironment(),
        session: URLSession = DevelopmentServerTrust.session,
        cookieStorage: HTTPCookieStorage = .shared
    ) {
        self.appEnvironment = appEnvironment
        originalAccount = appEnvironment.account
        originalServer = appEnvironment.url
        self.session = session
        self.cookieStorage = cookieStorage
    }

    var isCurrentAccount: Bool {
        originalAccount == appEnvironment.account && originalServer == appEnvironment.url
    }

    var allowsFeedLogin: Bool { appEnvironment.allowsFeedLogin }

    var proposedLogin: FeedLoginTarget? {
        FeedLoginTarget(address: searchText.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    func showLogin(_ target: FeedLoginTarget) {
        debounceTimer?.invalidate()
        autocompleteResults = []
        errorMessage = nil
        loginTarget = target
        onResultsAppeared?()
    }

    func savedLoginMethod() async -> FeedLogin.Method? {
        guard let target = loginTarget, target.isPrivate, let id = target.feedID,
              let server = originalServer, FeedLoginTarget.isSecure(server),
              let url = URL(string: "\(server)/rss_feeds/feed_settings/\(id)"),
              let (data, _) = try? await session.data(from: url), isCurrentAccount,
              let settings = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = settings["feed_auth_type"] as? String else { return nil }
        return FeedLogin.Method(rawValue: type)
    }

    var displayFolder: String {
        selectedFolder.isEmpty ? "— Top Level —" : extractFolderName(selectedFolder)
    }

    var folders: [String] {
        guard let allFolders = appEnvironment.dictFoldersArray as? [String] else { return [] }
        let excluded: Set<String> = [
            "saved_searches", "saved_stories", "read_stories", "widget_stories",
            "river_blurblogs", "river_global", "trending:well_read", "trending:long_reads", "trending:good_reads", "trending:timeless_reads",
            "dashboard", "daily_briefing", "discover_sites", "infrequent", "everything"
        ]
        return allFolders.filter { !excluded.contains($0) }
    }

    func folderDisplayName(_ folder: String) -> String {
        let components = folder.components(separatedBy: " \u{25B8} ")
        let name = components.last ?? folder
        let indent = String(repeating: "    ", count: components.count - 1)
        return indent + name
    }

    private func extractFolderName(_ folder: String) -> String {
        if let range = folder.range(of: " \u{25B8} ", options: .backwards) {
            return String(folder[range.upperBound...])
        }
        return folder
    }

    func onSearchTextChanged() {
        debounceTimer?.invalidate()
        errorMessage = nil

        if searchText.isEmpty || FeedLoginTarget.hasUserInfo(searchText) || proposedLogin != nil {
            let hadResults = !autocompleteResults.isEmpty
            isSearching = false
            autocompleteResults = []
            if hadResults {
                onResultsCleared?()
            }
            return
        }

        if let cached = searchCache[searchText] {
            autocompleteResults = cached
            return
        }

        debounceTimer = Timer.scheduledTimer(withTimeInterval: 0.3, repeats: false) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.checkSiteAddress()
            }
        }
    }

    func selectAutocompleteResult(_ result: AutocompleteResult) {
        searchText = result.value
        autocompleteResults = []
        onResultsCleared?()
    }

    // AddSiteViewModel.swift offers the Describe search for words with spaces that are not an address, matching
    // is_describable in reader_add_feed.js: at least three characters, some whitespace, and no URL scheme.
    nonisolated static func describePrompt(for text: String) -> String? {
        let prompt = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard prompt.count >= 3, prompt.rangeOfCharacter(from: .whitespacesAndNewlines) != nil else { return nil }
        guard !prompt.contains("://"),
              prompt.range(of: "^https?:", options: [.regularExpression, .caseInsensitive]) == nil else { return nil }
        return prompt
    }

    var describePrompt: String? {
        FeedLoginTarget.hasUserInfo(searchText) ? nil : Self.describePrompt(for: searchText)
    }

    func reset() {
        loginTarget = nil
        updatedFeedID = nil
        searchText = ""
        autocompleteResults = []
        selectedFolder = ""
        newFolderName = ""
        showAddFolder = false
        isSearching = false
        isAdding = false
        errorMessage = nil
        addedSuccess = false
        searchCache = [:]
    }

    private func checkSiteAddress() {
        let term = searchText
        guard !term.isEmpty, !FeedLoginTarget.hasUserInfo(term), proposedLogin == nil, loginTarget == nil else { return }

        isSearching = true

        let baseURL = appEnvironment.url ?? "https://www.newsblur.com"
        let encoded = term.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? term
        guard let url = URL(string: "\(baseURL)/rss_feeds/feed_autocomplete?term=\(encoded)&v=2&format=full&limit=10") else {
            isSearching = false
            return
        }

        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        if let cookies = cookieStorage.cookies(for: url) {
            let cookieHeaders = HTTPCookie.requestHeaderFields(with: cookies)
            for (key, value) in cookieHeaders {
                request.setValue(value, forHTTPHeaderField: key)
            }
        }

        session.dataTask(with: request) { [weak self] data, response, error in
            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.isSearching = false

                guard let data = data, error == nil else { return }

                guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }

                let queryTerm = json["term"] as? String ?? ""
                let feeds = json["feeds"] as? [[String: Any]] ?? []
                let results = feeds.map { AutocompleteResult(dict: $0) }

                self.searchCache[queryTerm] = results

                if self.searchText == queryTerm && self.loginTarget == nil {
                    let hadNoResults = self.autocompleteResults.isEmpty
                    self.autocompleteResults = results
                    if hadNoResults && results.count > 1 {
                        self.onResultsAppeared?()
                    }
                }
            }
        }.resume()
    }

    func addSite(login: FeedLogin? = nil) {
        guard !isAdding, isCurrentAccount, (login != nil) == (loginTarget != nil) else {
            errorMessage = NBLocalization.text("Check the feed URL and login details.")
            return
        }
        let urlText = loginTarget?.address ?? searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !urlText.isEmpty || loginTarget?.isPrivate == true else { return }
        guard !FeedLoginTarget.hasUserInfo(urlText) else {
            errorMessage = NBLocalization.text("Remove the login from the URL and use Feed login instead.")
            return
        }

        let baseURL = appEnvironment.url ?? "https://www.newsblur.com"
        if let login {
            guard allowsFeedLogin, login.isComplete, FeedLoginTarget.isSecure(baseURL) else {
                errorMessage = NBLocalization.text("Check the feed URL and login details.")
                return
            }
        }

        debounceTimer?.invalidate()
        isAdding = true
        errorMessage = nil
        autocompleteResults = []

        guard let url = URL(string: "\(baseURL)/reader/add_url") else {
            isAdding = false
            errorMessage = NBLocalization.text("Failed to add site")
            return
        }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")

        let parentFolder: String
        if let range = selectedFolder.range(of: " \u{25B8} ", options: .backwards) {
            parentFolder = String(selectedFolder[range.upperBound...])
        } else if selectedFolder.contains("Top Level") || selectedFolder.isEmpty {
            parentFolder = ""
        } else {
            parentFolder = selectedFolder
        }

        let updatingID = loginTarget?.feedID
        var fields = login?.parameters ?? [:]
        fields["url"] = urlText
        if let updatingID {
            fields["feed_auth_feed_id"] = String(updatingID)
        } else {
            fields["folder"] = parentFolder
            if showAddFolder && !newFolderName.isEmpty { fields["new_folder"] = newFolderName }
        }
        // AddSiteViewModel.swift: form encoding must escape +, & and = in tokens and feed URLs.
        let body = fields.map { key, value in
            key + "=" + (value.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")
        }.joined(separator: "&")
        request.httpBody = Data(body.utf8)

        if let cookies = cookieStorage.cookies(for: url) {
            let cookieHeaders = HTTPCookie.requestHeaderFields(with: cookies)
            for (key, value) in cookieHeaders {
                request.setValue(value, forHTTPHeaderField: key)
            }
        }

        let savingLogin = login != nil
        let task = session.dataTask(with: request) { [weak self] data, response, error in
            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.isAdding = false
                guard self.isCurrentAccount else { return }

                if let error = error {
                    self.errorMessage = savingLogin ? NBLocalization.text("Check the feed URL and login details.") : error.localizedDescription
                    return
                }

                guard let data = data,
                      let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    self.errorMessage = NBLocalization.text("Failed to add site")
                    return
                }

                if !savingLogin, json["requires_feed_auth"] as? Bool == true,
                   json["feed_auth_allowed"] as? Bool == true, self.allowsFeedLogin,
                   self.searchText.trimmingCharacters(in: .whitespacesAndNewlines) == urlText {
                    let address = urlText.contains("://") ? urlText : "https://" + urlText
                    if let target = FeedLoginTarget(address: address) {
                        self.showLogin(target)
                        return
                    }
                }
                guard let code = json["code"] as? Int, code > 0 else {
                    self.errorMessage = json["message"] as? String ?? NBLocalization.text("Failed to add site")
                    return
                }
                if updatingID != nil {
                    guard let newID = json["new_feed_id"] as? Int, newID > 0 else {
                        self.errorMessage = NBLocalization.text("Check the feed URL and login details.")
                        return
                    }
                    self.updatedFeedID = newID
                }
                self.addedSuccess = true
                self.onAdded?()
            }
        }
        if savingLogin { task.delegate = FeedLoginRequestDelegate.shared }
        task.resume()
    }
}

// AddSiteViewModel.swift: a 307/308 must never forward a login body to a different endpoint.
private final class FeedLoginRequestDelegate: NSObject, URLSessionTaskDelegate {
    static let shared = FeedLoginRequestDelegate()

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
