//
//  FindFriendsView.swift
//  NewsBlur
//
//  Window Light (Variation C) SwiftUI implementation of the Find Friends sheet,
//  hosted inside FriendsListViewController.m.
//  Shared surface, header, close button, and border tokens live in WindowLightSheet.swift.
//

import SwiftUI
import UIKit

// MARK: - Profile Model

struct FindFriendProfile: Identifiable {
    let id: String
    let userId: String
    let rawUserId: Any
    let username: String
    let location: String?
    let bio: String?
    let photoURL: URL?
    let isFollowedByYou: Bool
    let isYourself: Bool
    let followerCount: Int
    let rawDictionary: [String: Any]

    init(dictionary: [String: Any], rowId: String? = nil, currentUserId: String? = nil) {
        let rawId: Any = dictionary["user_id"] ?? ""
        let resolvedUserId = Self.stringId(from: dictionary["user_id"])
        self.userId = resolvedUserId
        self.rawUserId = rawId
        self.id = rowId ?? (resolvedUserId.isEmpty ? UUID().uuidString : resolvedUserId)
        self.username = Self.nonEmptyString(dictionary["username"]) ?? ""
        self.location = Self.nonEmptyString(dictionary["location"])
        self.bio = Self.nonEmptyString(dictionary["bio"])
        self.photoURL = Self.upgradedPhotoURL(from: dictionary["photo_url"])
        self.isFollowedByYou = Self.boolValue(dictionary["followed_by_you"])
        let matchesCurrentUser = !(currentUserId ?? "").isEmpty && !resolvedUserId.isEmpty && currentUserId == resolvedUserId
        self.isYourself = Self.boolValue(dictionary["yourself"]) || matchesCurrentUser
        self.followerCount = Self.intValue(dictionary["follower_count"])
        self.rawDictionary = dictionary
    }

    func updatingFollowState(followed: Bool, updatedFollowerCount: Int? = nil) -> FindFriendProfile {
        var updated = rawDictionary
        let nextCount = updatedFollowerCount ?? max(0, followerCount + (followed ? 1 : -1))
        updated["followed_by_you"] = NSNumber(value: followed ? 1 : 0)
        updated["follower_count"] = NSNumber(value: nextCount)
        return FindFriendProfile(
            dictionary: updated,
            rowId: id,
            currentUserId: isYourself ? userId : nil
        )
    }

    static func mapProfiles(_ dictionaries: [[String: Any]], currentUserId: String?) -> [FindFriendProfile] {
        var seenIds = Set<String>()
        return dictionaries.enumerated().map { index, dictionary in
            let userId = stringId(from: dictionary["user_id"])
            let rowId: String
            if !userId.isEmpty && seenIds.insert(userId).inserted {
                rowId = userId
            } else {
                rowId = "\(userId)-\(index)"
            }
            return FindFriendProfile(dictionary: dictionary, rowId: rowId, currentUserId: currentUserId)
        }
    }

    static func stringId(from value: Any?) -> String {
        guard let value, !(value is NSNull) else { return "" }
        if let number = value as? NSNumber {
            return number.stringValue
        }
        if let string = value as? String {
            return string.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return "\(value)"
    }

    static func intValue(_ value: Any?) -> Int {
        guard let value, !(value is NSNull) else { return 0 }
        if let int = value as? Int {
            return int
        }
        if let number = value as? NSNumber {
            return number.intValue
        }
        if let string = value as? String {
            return (string as NSString).integerValue
        }
        return 0
    }

    static func boolValue(_ value: Any?) -> Bool {
        guard let value, !(value is NSNull) else { return false }
        if let bool = value as? Bool {
            return bool
        }
        if let number = value as? NSNumber {
            return number.intValue != 0
        }
        if let string = value as? String {
            return (string as NSString).integerValue != 0
        }
        return false
    }

    private static func nonEmptyString(_ value: Any?) -> String? {
        guard let string = value as? String else { return nil }
        let trimmed = string.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    // FindFriendsView.swift mirrors ProfileBadge.m avatar URL upgrades for Facebook and Twitter photos.
    private static func upgradedPhotoURL(from rawValue: Any?) -> URL? {
        guard var photoURLString = nonEmptyString(rawValue) else { return nil }
        if photoURLString.contains("graph.facebook.com"), !photoURLString.contains("type=large") {
            let separator = photoURLString.contains("?") ? "&" : "?"
            photoURLString += "\(separator)type=large"
        }
        if photoURLString.contains("twimg") {
            photoURLString = photoURLString.replacingOccurrences(of: "_normal", with: "")
        }
        return URL(string: photoURLString)
    }
}

// MARK: - View Model

@available(iOS 15.0, *)
@MainActor
final class FindFriendsViewModel: ObservableObject {
    @Published var searchText: String = ""
    @Published private(set) var suggestedProfiles: [FindFriendProfile] = []
    @Published private(set) var searchProfiles: [FindFriendProfile] = []
    @Published private(set) var inSearch: Bool = false
    @Published private(set) var isLoadingSuggestions: Bool = false
    @Published private(set) var hasLoadedSuggestions: Bool = false
    @Published private(set) var isSearching: Bool = false
    @Published private(set) var hasCompletedCurrentSearch: Bool = false
    @Published private(set) var inFlightFollowUserIds: Set<String> = []
    @Published private(set) var themeGeneration: Int = 0

    var appDelegateProvider: (() -> NewsBlurAppDelegate?)?
    var onProfilesChanged: (([[String: Any]]?, [[String: Any]]?, Bool) -> Void)?
    var onError: ((Any) -> Void)?

    private var rawSuggestedProfiles: [[String: Any]]?
    private var rawSearchProfiles: [[String: Any]]?
    private var suggestionsRequestId: Int = 0
    private var searchRequestId: Int = 0
    private var searchDebounceTask: Task<Void, Never>?

    private static let searchDebounceNanoseconds: UInt64 = 250_000_000

    private var resolvedAppDelegate: NewsBlurAppDelegate? {
        if let appDelegateProvider {
            return appDelegateProvider()
        }
        return NewsBlurAppDelegate.shared
    }

    private var currentUserId: String? {
        let userId = FindFriendProfile.stringId(from: resolvedAppDelegate?.dictSocialProfile?["user_id"])
        return userId.isEmpty ? nil : userId
    }

    var defaultAvatarImage: UIImage? {
        resolvedAppDelegate?.defaultUserAvatar() ?? UIImage(named: "default_profile_avatar")
    }

    var activeProfiles: [FindFriendProfile] {
        inSearch ? searchProfiles : suggestedProfiles
    }

    func refreshTheme() {
        themeGeneration &+= 1
    }

    func cancelPendingTasks() {
        searchDebounceTask?.cancel()
        searchDebounceTask = nil
    }

    // MARK: - External State Sync (FriendsListViewController.m)

    func applyExternalSuggestedProfiles(_ profiles: [[String: Any]]?) {
        rawSuggestedProfiles = profiles
        if let profiles {
            suggestedProfiles = FindFriendProfile.mapProfiles(profiles, currentUserId: currentUserId)
            hasLoadedSuggestions = true
        } else {
            suggestedProfiles = []
            hasLoadedSuggestions = false
        }
        isLoadingSuggestions = false
    }

    func applyExternalSearchProfiles(_ profiles: [[String: Any]]?) {
        rawSearchProfiles = profiles
        if let profiles {
            searchProfiles = FindFriendProfile.mapProfiles(profiles, currentUserId: currentUserId)
            hasCompletedCurrentSearch = true
        } else {
            searchProfiles = []
            hasCompletedCurrentSearch = false
        }
        isSearching = false
    }

    func applyExternalInSearch(_ searching: Bool) {
        inSearch = searching
        if !searching {
            cancelPendingTasks()
            isSearching = false
        }
    }

    // MARK: - Search Input

    func handleSearchTextInput(_ newValue: String) {
        searchText = newValue
        searchDebounceTask?.cancel()
        searchDebounceTask = nil

        let trimmed = newValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            resetSearchState(notifyOwner: true)
            return
        }

        inSearch = true
        isSearching = true
        hasCompletedCurrentSearch = false
        notifyProfilesChanged()

        // FindFriendsView.swift debounces typing to avoid firing a request on every keystroke.
        searchDebounceTask = Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: Self.searchDebounceNanoseconds)
            guard !Task.isCancelled, let self else { return }
            self.performSearch(query: trimmed)
        }
    }

    func clearSearch() {
        searchText = ""
        resetSearchState(notifyOwner: true)
    }

    func submitSearchImmediately() {
        searchDebounceTask?.cancel()
        searchDebounceTask = nil
        let trimmed = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            resetSearchState(notifyOwner: true)
            return
        }
        performSearch(query: trimmed)
    }

    func loadFriends(query: String) {
        searchDebounceTask?.cancel()
        searchDebounceTask = nil
        searchText = query
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            resetSearchState(notifyOwner: true)
            return
        }
        performSearch(query: trimmed)
    }

    // MARK: - API Calls

    func loadSuggestedFriends() {
        guard let appDelegate = resolvedAppDelegate,
              let baseURL = appDelegate.url,
              !baseURL.isEmpty else {
            return
        }

        suggestionsRequestId &+= 1
        let requestId = suggestionsRequestId
        isLoadingSuggestions = true

        let urlString = "\(baseURL)/social/load_user_friends"
        appDelegate.get(urlString, parameters: nil as Any?, success: { [weak self] _, responseObject in
            Task { @MainActor [weak self] in
                self?.handleSuggestionsResponse(responseObject, requestId: requestId)
            }
        }, failure: { [weak self] _, error in
            Task { @MainActor [weak self] in
                self?.handleSuggestionsFailure(error, requestId: requestId)
            }
        })
    }

    private func performSearch(query: String) {
        guard let appDelegate = resolvedAppDelegate,
              let baseURL = appDelegate.url,
              !baseURL.isEmpty,
              let urlString = Self.findFriendsURLString(baseURL: baseURL, query: query) else {
            isSearching = false
            return
        }

        searchRequestId &+= 1
        let requestId = searchRequestId
        inSearch = true
        isSearching = true
        hasCompletedCurrentSearch = false
        notifyProfilesChanged()

        appDelegate.get(urlString, parameters: nil as Any?, success: { [weak self] _, responseObject in
            Task { @MainActor [weak self] in
                self?.handleSearchResponse(responseObject, requestId: requestId)
            }
        }, failure: { [weak self] _, error in
            Task { @MainActor [weak self] in
                self?.handleSearchFailure(error, requestId: requestId)
            }
        })
    }

    func toggleFollow(for profile: FindFriendProfile) {
        guard !profile.isYourself,
              !profile.userId.isEmpty,
              !inFlightFollowUserIds.contains(profile.userId),
              let appDelegate = resolvedAppDelegate,
              let baseURL = appDelegate.url,
              !baseURL.isEmpty else {
            return
        }

        let shouldFollow = !profile.isFollowedByYou
        let endpoint = shouldFollow ? "/social/follow" : "/social/unfollow"
        let urlString = "\(baseURL)\(endpoint)"
        let params: [String: Any] = ["user_id": profile.rawUserId]

        inFlightFollowUserIds.insert(profile.userId)

        // FindFriendsView.swift matches ProfileBadge.m's /social/follow and /social/unfollow POST contract.
        appDelegate.post(urlString, parameters: params, success: { [weak self] _, responseObject in
            Task { @MainActor [weak self] in
                self?.handleFollowResponse(
                    responseObject,
                    userId: profile.userId,
                    followed: shouldFollow,
                    appDelegate: appDelegate
                )
            }
        }, failure: { [weak self] _, error in
            Task { @MainActor [weak self] in
                self?.handleFollowFailure(error, userId: profile.userId)
            }
        })
    }

    // MARK: - Response Handlers

    private func handleSuggestionsResponse(_ responseObject: Any?, requestId: Int) {
        guard requestId == suggestionsRequestId else { return }
        isLoadingSuggestions = false
        hasLoadedSuggestions = true

        guard let results = responseObject as? [String: Any] else { return }
        if FindFriendProfile.intValue(results["code"]) == -1 {
            return
        }

        let recommended = results["recommended_users"] as? [[String: Any]] ?? []
        rawSuggestedProfiles = recommended
        suggestedProfiles = FindFriendProfile.mapProfiles(recommended, currentUserId: currentUserId)
        notifyProfilesChanged()
    }

    private func handleSuggestionsFailure(_ error: Error?, requestId: Int) {
        guard requestId == suggestionsRequestId else { return }
        isLoadingSuggestions = false
        hasLoadedSuggestions = true
        reportErrorIfNotCancelled(error)
    }

    private func handleSearchResponse(_ responseObject: Any?, requestId: Int) {
        guard requestId == searchRequestId, inSearch else { return }
        isSearching = false
        hasCompletedCurrentSearch = true

        guard let results = responseObject as? [String: Any] else { return }
        if FindFriendProfile.intValue(results["code"]) == -1 {
            return
        }

        let profiles = results["profiles"] as? [[String: Any]] ?? []
        rawSearchProfiles = profiles
        searchProfiles = FindFriendProfile.mapProfiles(profiles, currentUserId: currentUserId)
        notifyProfilesChanged()
    }

    private func handleSearchFailure(_ error: Error?, requestId: Int) {
        guard requestId == searchRequestId, inSearch else { return }
        isSearching = false
        hasCompletedCurrentSearch = true
        reportErrorIfNotCancelled(error)
    }

    private func handleFollowResponse(
        _ responseObject: Any?,
        userId: String,
        followed: Bool,
        appDelegate: NewsBlurAppDelegate
    ) {
        inFlightFollowUserIds.remove(userId)

        guard let results = responseObject as? [String: Any] else { return }
        if FindFriendProfile.intValue(results["code"]) == -1 {
            return
        }

        let serverProfileKey = followed ? "follow_profile" : "unfollow_profile"
        let serverProfile = results[serverProfileKey] as? [String: Any]
        let updatedCount: Int?
        if let rawCount = serverProfile?["follower_count"], !(rawCount is NSNull) {
            updatedCount = FindFriendProfile.intValue(rawCount)
        } else {
            updatedCount = nil
        }

        suggestedProfiles = suggestedProfiles.map { item in
            item.userId == userId ? item.updatingFollowState(followed: followed, updatedFollowerCount: updatedCount) : item
        }
        if rawSuggestedProfiles != nil {
            rawSuggestedProfiles = suggestedProfiles.map(\.rawDictionary)
        }

        searchProfiles = searchProfiles.map { item in
            item.userId == userId ? item.updatingFollowState(followed: followed, updatedFollowerCount: updatedCount) : item
        }
        if rawSearchProfiles != nil {
            rawSearchProfiles = searchProfiles.map(\.rawDictionary)
        }

        notifyProfilesChanged()
        appDelegate.reloadFeedsView(false)
    }

    private func handleFollowFailure(_ error: Error?, userId: String) {
        inFlightFollowUserIds.remove(userId)
        reportErrorIfNotCancelled(error)
    }

    private func resetSearchState(notifyOwner: Bool) {
        searchDebounceTask?.cancel()
        searchDebounceTask = nil
        searchRequestId &+= 1
        inSearch = false
        isSearching = false
        hasCompletedCurrentSearch = false
        searchProfiles = []
        rawSearchProfiles = nil
        if notifyOwner {
            notifyProfilesChanged()
        }
    }

    private func notifyProfilesChanged() {
        onProfilesChanged?(rawSuggestedProfiles, rawSearchProfiles, inSearch)
    }

    private func reportErrorIfNotCancelled(_ error: Error?) {
        guard let error else { return }
        let nsError = error as NSError
        if nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled {
            return
        }
        onError?(error)
    }

    // FindFriendsView.swift percent-encodes '+' in addition to URLComponents query encoding
    // so Django does not decode '+' inside email addresses (e.g. name+tag@domain.com) as a space.
    private static func findFriendsURLString(baseURL: String, query: String) -> String? {
        guard var components = URLComponents(string: "\(baseURL)/social/find_friends") else {
            return nil
        }
        components.queryItems = [
            URLQueryItem(name: "query", value: query),
            URLQueryItem(name: "limit", value: "10"),
        ]
        if let encodedQuery = components.percentEncodedQuery {
            components.percentEncodedQuery = encodedQuery.replacingOccurrences(of: "+", with: "%2B")
        }
        return components.url?.absoluteString
    }
}

// MARK: - Main Sheet View

@available(iOS 15.0, *)
struct FindFriendsView: View {
    @ObservedObject var viewModel: FindFriendsViewModel
    @StateObject private var themeObserver = AskAIThemeObserver()
    var onClose: () -> Void
    var onSelectProfile: ([String: Any]) -> Void

    @FocusState private var isSearchFocused: Bool

    private var searchBinding: Binding<String> {
        Binding(
            get: { viewModel.searchText },
            set: { viewModel.handleSearchTextInput($0) }
        )
    }

    var body: some View {
        // FindFriendsView.swift reads both counters so theme changes redraw in place without
        // dropping TextField focus or resetting AsyncImage avatar caches.
        let _ = themeObserver.themeVersion
        let _ = viewModel.themeGeneration

        VStack(spacing: 0) {
            WindowLightSheetHeader(
                title: NBLocalization.text("Find Friends"),
                closeAccessibilityId: "find-friends-close-button",
                onClose: onClose
            )
            .accessibilityIdentifier("find-friends-header")

            searchInputRow
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .padding(.bottom, 10)

            contentScrollView
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
        .tint(WindowLightSheetPalette.primaryAction)
        .preferredColorScheme(WindowLightSheetPalette.isDark ? .dark : .light)
        .environment(\.layoutDirection, NBLocalization.isRightToLeft ? .rightToLeft : .leftToRight)
        .onDisappear {
            viewModel.cancelPendingTasks()
        }
    }

    // MARK: - Search Input

    private var searchInputRow: some View {
        let placeholder = NBLocalization.text("Search by email or username")
        return HStack(spacing: 9) {
            Image(systemName: "magnifyingglass")
                .font(.system(size: 14.5, weight: .medium))
                .foregroundColor(
                    isSearchFocused
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.textTertiary
                )

            TextField(
                placeholder,
                text: searchBinding,
                prompt: Text(placeholder).foregroundColor(WindowLightSheetPalette.textTertiary)
            )
            .font(.system(size: 15))
            .foregroundColor(WindowLightSheetPalette.textPrimary)
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled(true)
            .keyboardType(.emailAddress)
            .focused($isSearchFocused)
            .submitLabel(.search)
            .onSubmit {
                isSearchFocused = false
                viewModel.submitSearchImmediately()
            }
            .accessibilityIdentifier("find-friends-search-field")

            if viewModel.isSearching {
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.textSecondary))
                    .scaleEffect(0.8)
            }

            if !viewModel.searchText.isEmpty {
                Button {
                    viewModel.clearSearch()
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 16))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                        .frame(width: 32, height: 32)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(NBLocalization.text("Clear search"))
                .accessibilityIdentifier("find-friends-clear-search-button")
            }
        }
        .padding(.leading, 13)
        .padding(.trailing, viewModel.searchText.isEmpty ? 13 : 6)
        .frame(height: WindowLightSheetMetrics.inputHeight)
        .windowLightCard(
            cornerRadius: WindowLightSheetMetrics.cardCornerRadius,
            fill: WindowLightSheetPalette.surface,
            strokeColor: isSearchFocused
                ? WindowLightSheetPalette.primaryAction
                : WindowLightSheetPalette.border,
            strokeWidth: isSearchFocused ? 1.5 : 0.75
        )
    }

    // MARK: - Scrollable Content

    private var contentScrollView: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                if shouldShowInitialSuggestionsLoader {
                    loadingStateCard(message: NBLocalization.text("Loading…"))
                        .padding(.top, 8)
                } else if shouldShowInitialSearchLoader {
                    loadingStateCard(message: NBLocalization.text("Searching…"))
                        .padding(.top, 8)
                } else if !viewModel.activeProfiles.isEmpty {
                    sectionHeader
                        .padding(.top, 6)
                        .padding(.bottom, WindowLightSheetMetrics.sectionHeaderBottom)

                    LazyVStack(spacing: 9) {
                        ForEach(viewModel.activeProfiles) { profile in
                            FindFriendProfileCard(
                                profile: profile,
                                defaultAvatar: viewModel.defaultAvatarImage,
                                isUpdatingFollow: viewModel.inFlightFollowUserIds.contains(profile.userId),
                                onSelect: {
                                    isSearchFocused = false
                                    onSelectProfile(profile.rawDictionary)
                                },
                                onToggleFollow: {
                                    viewModel.toggleFollow(for: profile)
                                }
                            )
                        }
                    }
                    .accessibilityIdentifier("find-friends-list")
                } else if shouldShowEmptyState {
                    emptyStateCard
                        .padding(.top, 8)
                }
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.bottom, 24)
        }
        .modifier(InteractiveKeyboardDismissModifier())
    }

    private var shouldShowInitialSuggestionsLoader: Bool {
        !viewModel.inSearch && viewModel.isLoadingSuggestions && viewModel.suggestedProfiles.isEmpty
    }

    private var shouldShowInitialSearchLoader: Bool {
        viewModel.inSearch && viewModel.isSearching && viewModel.searchProfiles.isEmpty && !viewModel.hasCompletedCurrentSearch
    }

    private var shouldShowEmptyState: Bool {
        if viewModel.inSearch {
            return !viewModel.isSearching && viewModel.hasCompletedCurrentSearch && viewModel.searchProfiles.isEmpty
        }
        return !viewModel.isLoadingSuggestions && viewModel.hasLoadedSuggestions && viewModel.suggestedProfiles.isEmpty
    }

    private var sectionHeader: some View {
        let title = viewModel.inSearch
            ? NBLocalization.text("Search results").localizedUppercase
            : NBLocalization.text("RECOMMENDED PEOPLE TO FOLLOW")
        return Text(title)
            .font(.system(size: 11.5, weight: .semibold))
            .tracking(0.35)
            .foregroundColor(WindowLightSheetPalette.textSecondary)
            .padding(.leading, WindowLightSheetMetrics.headerTitleInset)
            .accessibilityIdentifier("find-friends-section-header")
    }

    private func loadingStateCard(message: String) -> some View {
        VStack(spacing: 12) {
            ProgressView()
                .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.textSecondary))
            Text(message)
                .font(.system(size: 14, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.textSecondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 40)
        .padding(.horizontal, 20)
        .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        .accessibilityIdentifier("find-friends-loading-state")
    }

    private var emptyStateCard: some View {
        let symbol = viewModel.inSearch ? "magnifyingglass" : "person.2"
        let message = viewModel.inSearch
            ? NBLocalization.text("No results.")
            : NBLocalization.text("No friends to suggest.")
        return VStack(spacing: 12) {
            ZStack {
                Circle()
                    .fill(WindowLightSheetPalette.recessed)
                    .frame(width: 48, height: 48)
                    .overlay(
                        Circle()
                            .stroke(WindowLightSheetPalette.border, lineWidth: 0.75)
                    )
                Image(systemName: symbol)
                    .font(.system(size: 20, weight: .medium))
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
            }

            Text(message)
                .font(.system(size: 15, weight: .semibold))
                .foregroundColor(WindowLightSheetPalette.textPrimary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 38)
        .padding(.horizontal, 24)
        .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        .accessibilityIdentifier("find-friends-empty-state")
    }
}

// MARK: - Profile Card

@available(iOS 15.0, *)
private struct FindFriendProfileCard: View {
    let profile: FindFriendProfile
    let defaultAvatar: UIImage?
    let isUpdatingFollow: Bool
    let onSelect: () -> Void
    let onToggleFollow: () -> Void

    private let avatarSize: CGFloat = 48

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            avatarView
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .center, spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(profile.username)
                            .font(.system(size: 15.5, weight: .semibold))
                            .tracking(-0.15)
                            .foregroundColor(WindowLightSheetPalette.textPrimary)
                            .lineLimit(1)
                            .truncationMode(.tail)

                        if let location = profile.location {
                            HStack(spacing: 3.5) {
                                Image(systemName: "mappin")
                                    .font(.system(size: 10, weight: .semibold))
                                    .foregroundColor(WindowLightSheetPalette.textTertiary)
                                Text(location)
                                    .font(.system(size: 12.5, weight: .regular))
                                    .foregroundColor(WindowLightSheetPalette.textSecondary)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                    .accessibilityElement(children: .combine)
                    .accessibilityAddTraits(.isButton)
                    .accessibilityAction {
                        onSelect()
                    }

                    followControl

                    Image(systemName: "chevron.right")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                        .flipsForRightToLeftLayoutDirection(true)
                        .accessibilityHidden(true)
                }

                if let bio = profile.bio {
                    Text(bio)
                        .font(.system(size: 13.5, weight: .regular))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                        .lineSpacing(2)
                        .lineLimit(3)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        .onTapGesture(perform: onSelect)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("find-friends-card-\(profile.userId)")
    }

    private var avatarView: some View {
        Group {
            if let photoURL = profile.photoURL {
                AsyncImage(
                    url: photoURL,
                    transaction: Transaction(animation: .easeOut(duration: 0.16))
                ) { phase in
                    switch phase {
                    case .success(let image):
                        image
                            .resizable()
                            .scaledToFill()
                    case .empty, .failure:
                        placeholderAvatar
                    @unknown default:
                        placeholderAvatar
                    }
                }
            } else {
                placeholderAvatar
            }
        }
        .frame(width: avatarSize, height: avatarSize)
        .background(WindowLightSheetPalette.recessed)
        .clipShape(Circle())
        .overlay(
            Circle()
                .stroke(WindowLightSheetPalette.border, lineWidth: 0.75)
        )
    }

    @ViewBuilder
    private var placeholderAvatar: some View {
        if let defaultAvatar {
            Image(uiImage: defaultAvatar)
                .resizable()
                .scaledToFill()
        } else {
            Image(systemName: "person.fill")
                .font(.system(size: 20, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.textTertiary)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private var followControl: some View {
        let title: String
        if profile.isYourself {
            title = NBLocalization.text("You")
        } else if profile.isFollowedByYou {
            title = NBLocalization.text("Following", context: "button state")
        } else {
            title = NBLocalization.text("Follow")
        }

        let fillColor: Color
        let foregroundColor: Color
        let borderColor: Color
        let shadowColor: Color

        if profile.isYourself {
            fillColor = WindowLightSheetPalette.disabledActionBackground
            foregroundColor = WindowLightSheetPalette.disabledActionForeground
            borderColor = WindowLightSheetPalette.border
            shadowColor = .clear
        } else if profile.isFollowedByYou {
            fillColor = WindowLightSheetPalette.recessed
            foregroundColor = WindowLightSheetPalette.textPrimary
            borderColor = WindowLightSheetPalette.borderStrong
            shadowColor = .clear
        } else {
            fillColor = WindowLightSheetPalette.primaryAction
            foregroundColor = .white
            borderColor = .clear
            shadowColor = WindowLightSheetPalette.primaryActionShadow
        }

        return Button(action: onToggleFollow) {
            ZStack {
                Text(title)
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundColor(foregroundColor)
                    .opacity(isUpdatingFollow ? 0 : 1)

                if isUpdatingFollow {
                    ProgressView()
                        .progressViewStyle(CircularProgressViewStyle(tint: foregroundColor))
                        .scaleEffect(0.72)
                }
            }
            .padding(.horizontal, 13)
            .frame(minWidth: 74, minHeight: 32)
            .fixedSize(horizontal: true, vertical: false)
            .background(
                Capsule()
                    .fill(fillColor)
                    .shadow(color: shadowColor, radius: 2, x: 0, y: 1)
            )
            .overlay(
                Capsule()
                    .stroke(borderColor, lineWidth: borderColor == .clear ? 0 : 0.75)
            )
            .contentShape(Capsule())
        }
        .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.94))
        .disabled(profile.isYourself || isUpdatingFollow)
        .animation(.easeInOut(duration: 0.18), value: profile.isFollowedByYou)
        .animation(.easeInOut(duration: 0.15), value: isUpdatingFollow)
        .accessibilityLabel(title)
        .accessibilityIdentifier("find-friends-follow-\(profile.userId)")
    }
}

// MARK: - Keyboard Dismissal Helper

@available(iOS 15.0, *)
private struct InteractiveKeyboardDismissModifier: ViewModifier {
    @ViewBuilder
    func body(content: Content) -> some View {
        if #available(iOS 16.0, *) {
            content.scrollDismissesKeyboard(.interactively)
        } else {
            content
        }
    }
}

// MARK: - Objective-C Hosting Controller

/// FindFriendsView.swift: embedded by FriendsListViewController.m to render the Window Light
/// Find Friends sheet in SwiftUI while preserving the Objective-C controller contract.
@available(iOS 15.0, *)
@objcMembers
final class FindFriendsHostingController: UIViewController {
    private let viewModel = FindFriendsViewModel()
    private var hostingController: UIHostingController<FindFriendsView>?

    var appDelegateProvider: (() -> NewsBlurAppDelegate?)? {
        didSet { viewModel.appDelegateProvider = appDelegateProvider }
    }
    var onClose: (() -> Void)?
    var onSelectProfile: (([String: Any]) -> Void)?
    var onProfilesChanged: (([[String: Any]]?, [[String: Any]]?, Bool) -> Void)? {
        didSet { viewModel.onProfilesChanged = onProfilesChanged }
    }
    var onError: ((Any) -> Void)? {
        didSet { viewModel.onError = onError }
    }

    override func viewDidLoad() {
        super.viewDidLoad()

        view.backgroundColor = WindowLightSheetPalette.uiBackground
        viewModel.appDelegateProvider = appDelegateProvider
        viewModel.onProfilesChanged = onProfilesChanged
        viewModel.onError = onError

        let rootView = FindFriendsView(
            viewModel: viewModel,
            onClose: { [weak self] in
                self?.onClose?()
            },
            onSelectProfile: { [weak self] profile in
                self?.onSelectProfile?(profile)
            }
        )

        let hosting = UIHostingController(rootView: rootView)
        hosting.view.backgroundColor = .clear
        hosting.view.translatesAutoresizingMaskIntoConstraints = false
        hostingController = hosting

        addChild(hosting)
        view.addSubview(hosting.view)
        hosting.didMove(toParent: self)

        NSLayoutConstraint.activate([
            hosting.view.topAnchor.constraint(equalTo: view.topAnchor),
            hosting.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            hosting.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            hosting.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])
    }

    func loadSuggestedFriends() {
        viewModel.loadSuggestedFriends()
    }

    @objc(loadFriendsWithQuery:)
    func loadFriends(query: String) {
        viewModel.loadFriends(query: query)
    }

    @objc(updateSuggestedProfiles:)
    func updateSuggestedProfiles(_ profiles: [Any]?) {
        viewModel.applyExternalSuggestedProfiles(profiles?.compactMap { $0 as? [String: Any] })
    }

    @objc(updateSearchProfiles:)
    func updateSearchProfiles(_ profiles: [Any]?) {
        viewModel.applyExternalSearchProfiles(profiles?.compactMap { $0 as? [String: Any] })
    }

    @objc(updateIsSearching:)
    func updateIsSearching(_ isSearching: Bool) {
        viewModel.applyExternalInSearch(isSearching)
    }

    func refreshTheme() {
        view.backgroundColor = WindowLightSheetPalette.uiBackground
        viewModel.refreshTheme()
    }
}
