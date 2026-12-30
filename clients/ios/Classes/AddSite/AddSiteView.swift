//
//  AddSiteView.swift
//  NewsBlur
//
//  Window Light (Dual-Hero + 3x2 Grid) quick-add site sheet.
//  Shared surface, header, close button, and tint tokens live in WindowLightSheet.swift.
//

import SwiftUI

// MARK: - Main View

@available(iOS 15.0, *)
struct AddSiteView: View {
    @ObservedObject var viewModel: AddSiteViewModel
    @StateObject private var themeObserver = AskAIThemeObserver()
    var onDismiss: () -> Void
    var onEditingChanged: ((Bool) -> Void)?
    var onDiscover: ((DiscoverTab) -> Void)?
    // AddSiteView.swift hands a written description to the Describe tab of Discover Sites (DescribeTabView.swift).
    var onDescribe: ((String) -> Void)?

    private enum InputField: Hashable {
        case url, folder
    }
    @FocusState private var focusedField: InputField?

    private var describePrompt: String? {
        guard onDescribe != nil else { return nil }
        return viewModel.describePrompt
    }

    private var showsAutocompleteList: Bool {
        (!viewModel.autocompleteResults.isEmpty || describePrompt != nil) && !viewModel.isAdding
    }

    private var canSubmit: Bool {
        !viewModel.searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !viewModel.isAdding
    }

    private var folderLabel: String {
        viewModel.selectedFolder.isEmpty ? NBLocalization.text("Top Level") : viewModel.displayFolder
    }

    private var channelTabs: [DiscoverTab] {
        DiscoverTab.allCases.filter { $0 != .search && $0 != .describe && $0 != .webFeed }
    }

    // AddSiteView.swift routes a description to Describe before trying it as a site address, like save_add_url in
    // reader_add_feed.js.
    private func submitInput() {
        if let prompt = describePrompt, let onDescribe {
            onDescribe(prompt)
        } else if viewModel.searchText.contains(".") {
            viewModel.addSite()
        } else {
            viewModel.onSearchTextChanged()
        }
    }

    var body: some View {
        if let target = viewModel.loginTarget {
            FeedLoginView(viewModel: viewModel, target: target) {
                if target.feedID != nil {
                    onDismiss()
                } else {
                    viewModel.loginTarget = nil
                    viewModel.errorMessage = nil
                }
            }
        } else {
            addSiteForm
        }
    }

    private var addSiteForm: some View {
        VStack(spacing: 0) {
            WindowLightSheetHeader(
                title: NBLocalization.text("Add site"),
                closeAccessibilityId: "add-site-close-button",
                onClose: onDismiss
            )
            .accessibilityIdentifier("add-site-header")

            urlInputRow
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)

            folderRow
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .padding(.top, 8)

            if viewModel.showAddFolder {
                addFolderRow
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 9)
            }

            if let target = viewModel.proposedLogin {
                Button {
                    focusedField = nil
                    if viewModel.allowsFeedLogin {
                        viewModel.showLogin(target)
                    } else {
                        NewsBlurAppDelegate.shared()?.showPremiumDialogForArchive()
                    }
                } label: {
                    Label(NBLocalization.text("Feed login"), systemImage: "key.fill")
                        .font(.subheadline.weight(.medium))
                        .foregroundColor(WindowLightSheetPalette.primaryAction)
                        .frame(minHeight: 44)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .disabled(viewModel.isAdding)
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .accessibilityIdentifier("add-site-feed-login")
            }

            if let error = viewModel.errorMessage {
                errorView(error)
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 9)
            }

            if viewModel.isAdding {
                addingView
                    .padding(.top, 8)
            }

            if showsAutocompleteList {
                autocompleteList
            }

            if viewModel.searchText.isEmpty, let onDiscover {
                discoveryShortcuts(onDiscover: onDiscover)
            }

            Spacer(minLength: 0)
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
        .id(themeObserver.themeVersion)
        .onChange(of: focusedField) { field in
            onEditingChanged?(field != nil)
        }
        .onChange(of: viewModel.searchText) { _ in
            viewModel.onSearchTextChanged()
        }
    }

    // MARK: - Discovery Shortcuts (Dual-Hero + 3x2 Channel Grid)

    private func discoveryShortcuts(onDiscover: @escaping (DiscoverTab) -> Void) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(alignment: .leading, spacing: 0) {
                WindowLightSectionLabel(NBLocalization.text("Discover more to read"))
                    .padding(.top, WindowLightSheetMetrics.sectionHeaderTop)
                    .padding(.bottom, WindowLightSheetMetrics.sectionHeaderBottom)

                // AddSiteView.swift elevates Describe and Web Feed as 2-up hero cards over the 3x2 channel grid.
                HStack(spacing: WindowLightSheetMetrics.gridSpacing) {
                    heroCard(
                        tab: .describe,
                        subtitle: NBLocalization.text("Describe topics, get matching feeds"),
                        tint: WindowLightSheetPalette.describeTint,
                        action: { onDiscover(.describe) }
                    )
                    heroCard(
                        tab: .webFeed,
                        subtitle: NBLocalization.text("Turn any webpage into a feed"),
                        tint: WindowLightSheetPalette.webFeedTint,
                        action: { onDiscover(.webFeed) }
                    )
                }
                .padding(.bottom, WindowLightSheetMetrics.gridSpacing)

                LazyVGrid(
                    columns: Array(
                        repeating: GridItem(.flexible(), spacing: WindowLightSheetMetrics.gridSpacing),
                        count: 3
                    ),
                    spacing: WindowLightSheetMetrics.gridSpacing
                ) {
                    ForEach(channelTabs) { tab in
                        channelTile(tab: tab, action: { onDiscover(tab) })
                    }
                }
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.bottom, 18)
        }
        .accessibilityIdentifier("add-site-discovery-shortcuts")
    }

    private func heroCard(
        tab: DiscoverTab,
        subtitle: String,
        tint: WindowLightTint,
        action: @escaping () -> Void
    ) -> some View {
        let shape = RoundedRectangle(cornerRadius: WindowLightSheetMetrics.heroCornerRadius, style: .continuous)
        return Button(action: action) {
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    ZStack {
                        RoundedRectangle(
                            cornerRadius: WindowLightSheetMetrics.iconChipCornerRadius,
                            style: .continuous
                        )
                        .fill(tint.background)
                        .frame(
                            width: WindowLightSheetMetrics.iconChipSize,
                            height: WindowLightSheetMetrics.iconChipSize
                        )

                        discoveryIcon(for: tab)
                            .resizable()
                            .scaledToFit()
                            .frame(width: 16, height: 16)
                            .foregroundColor(tint.foreground)
                    }

                    Spacer()

                    Image(systemName: "chevron.right")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                }

                VStack(alignment: .leading, spacing: 2) {
                    Text(tab.label)
                        .font(.system(size: 14, weight: .semibold))
                        .tracking(-0.2)
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .lineLimit(1)

                    Text(subtitle)
                        .font(.system(size: 11, weight: .regular))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                        .multilineTextAlignment(.leading)
                }

                Spacer(minLength: 0)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .frame(maxWidth: .infinity, minHeight: 80, alignment: .topLeading)
            .background(
                shape.fill(
                    LinearGradient(
                        stops: [
                            .init(color: WindowLightSheetPalette.surface, location: 0.42),
                            .init(color: tint.background, location: 1.0),
                        ],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .shadow(
                    color: WindowLightSheetPalette.shadow,
                    radius: WindowLightSheetPalette.isDark ? 3 : 2,
                    x: 0,
                    y: 1
                )
            )
            .overlay(
                shape.stroke(WindowLightSheetPalette.border, lineWidth: 0.75)
            )
            .contentShape(shape)
        }
        .buttonStyle(WindowLightPressButtonStyle())
        .accessibilityIdentifier("add-site-discover-\(tab.rawValue)")
    }

    private func channelTile(tab: DiscoverTab, action: @escaping () -> Void) -> some View {
        let tint = semanticTint(for: tab)
        return Button(action: action) {
            VStack(spacing: 5) {
                discoveryIcon(for: tab)
                    .resizable()
                    .scaledToFit()
                    .frame(width: 20, height: 20)
                    .foregroundColor(tint.foreground)

                Text(tab.label)
                    .font(.system(size: 11.5, weight: .medium))
                    .foregroundColor(WindowLightSheetPalette.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, 6)
            .frame(maxWidth: .infinity)
            .frame(height: 58)
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        }
        .buttonStyle(WindowLightPressButtonStyle())
        .accessibilityIdentifier("add-site-discover-\(tab.rawValue)")
    }

    private func semanticTint(for tab: DiscoverTab) -> WindowLightTint {
        switch tab {
        case .describe: return WindowLightSheetPalette.describeTint
        case .webFeed: return WindowLightSheetPalette.webFeedTint
        case .popular: return WindowLightSheetPalette.popularTint
        case .youtube: return WindowLightSheetPalette.youtubeTint
        case .reddit: return WindowLightSheetPalette.redditTint
        case .newsletters: return WindowLightSheetPalette.newslettersTint
        case .podcasts: return WindowLightSheetPalette.podcastsTint
        case .googleNews: return WindowLightSheetPalette.googleNewsTint
        case .search: return WindowLightSheetPalette.webFeedTint
        }
    }

    private func discoveryIcon(for tab: DiscoverTab) -> Image {
        let icon: (name: String, set: String)
        switch tab {
        case .search: icon = ("search", "lucide")
        case .describe: icon = ("sparkles", "lucide")
        case .webFeed: icon = ("globe", "lucide")
        case .popular: icon = ("fire", "heroicons-solid")
        case .youtube: icon = ("youtube", "lucide")
        case .reddit: icon = ("reddit-logo-fill", "phosphor-fill")
        case .newsletters: icon = ("mail", "lucide")
        case .podcasts: icon = ("podcast", "lucide")
        case .googleNews: icon = ("newspaper", "lucide")
        }
        // AddSiteView.swift uses the same bundled icons as reader_add_feed.js, tinted for the active theme.
        if let image = CustomIconRenderer.presetIcon(
            icon.name,
            iconSet: icon.set,
            size: CGSize(width: 24, height: 24),
            color: nil
        ) {
            return Image(uiImage: image).renderingMode(.template)
        }
        return Image(systemName: tab.sfSymbol)
    }

    // MARK: - URL Input Row

    // AddSiteView.swift translates the whole placeholder around the URL scheme, which stays an isolated
    // left-to-right run (NBLocalization.isolateLeftToRight), like Android's AddSiteSheet.kt.
    static var urlPlaceholder: String {
        String(format: NBLocalization.text("%@ or search"), NBLocalization.isolateLeftToRight("https://"))
    }

    private var urlInputRow: some View {
        let isFocused = focusedField == .url
        return HStack(spacing: 9) {
            Image(systemName: "magnifyingglass")
                .font(.system(size: 14.5, weight: .medium))
                .foregroundColor(isFocused ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.textTertiary)

            // AddSiteView.swift isolates the URL scheme so "https://" reads left to right inside Arabic and Hebrew.
            TextField(AddSiteView.urlPlaceholder, text: $viewModel.searchText)
                .disabled(viewModel.isAdding)
                .font(.system(size: 15))
                .foregroundColor(WindowLightSheetPalette.textPrimary)
                .autocapitalization(.none)
                .disableAutocorrection(true)
                .keyboardType(.URL)
                .focused($focusedField, equals: .url)
                .submitLabel(viewModel.searchText.contains(".") && describePrompt == nil ? .done : .search)
                .onSubmit(submitInput)
                .accessibilityIdentifier("add-site-url-field")

            if viewModel.isSearching {
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.textSecondary))
                    .scaleEffect(0.8)
            } else if !viewModel.searchText.isEmpty {
                Button {
                    viewModel.searchText = ""
                    viewModel.autocompleteResults = []
                    viewModel.errorMessage = nil
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 16))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                        .frame(width: 32, height: 32)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(NBLocalization.text("Clear"))
            }
        }
        .padding(.leading, 13)
        .padding(.trailing, viewModel.searchText.isEmpty ? 13 : 6)
        .frame(height: WindowLightSheetMetrics.inputHeight)
        .windowLightCard(
            cornerRadius: WindowLightSheetMetrics.cardCornerRadius,
            strokeColor: isFocused ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.border,
            strokeWidth: isFocused ? 1.5 : 0.75
        )
    }

    // MARK: - Folder Row

    private var folderRow: some View {
        HStack(spacing: 8) {
            Menu {
                Button(action: { viewModel.selectedFolder = "" }) {
                    Label(
                        NBLocalization.text("Top Level"),
                        systemImage: viewModel.selectedFolder.isEmpty ? "checkmark" : "folder"
                    )
                }

                ForEach(viewModel.folders, id: \.self) { folder in
                    Button(action: { viewModel.selectedFolder = folder }) {
                        let name = viewModel.folderDisplayName(folder)
                        Label(name, systemImage: viewModel.selectedFolder == folder ? "checkmark" : "folder")
                    }
                }
            } label: {
                HStack(spacing: 7) {
                    Image(systemName: "folder.fill")
                        .font(.system(size: 13))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)

                    Text(folderLabel)
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .lineLimit(1)

                    Spacer(minLength: 4)

                    Image(systemName: "chevron.down")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                }
                .padding(.horizontal, 12)
                .frame(maxWidth: .infinity)
                .frame(height: WindowLightSheetMetrics.controlHeight)
                .windowLightCard(cornerRadius: WindowLightSheetMetrics.controlCornerRadius)
            }
            .accessibilityIdentifier("add-site-folder-menu")
            .accessibilityValue(folderLabel)

            Button(action: {
                withAnimation(.easeInOut(duration: 0.22)) {
                    viewModel.showAddFolder.toggle()
                }
            }) {
                Image(systemName: viewModel.showAddFolder ? "folder.badge.minus" : "folder.badge.plus")
                    .font(.system(size: 14.5, weight: .medium))
                    .foregroundColor(
                        viewModel.showAddFolder
                            ? WindowLightSheetPalette.primaryAction
                            : WindowLightSheetPalette.textSecondary
                    )
                    .frame(
                        width: WindowLightSheetMetrics.controlHeight,
                        height: WindowLightSheetMetrics.controlHeight
                    )
                    .windowLightCard(
                        cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                        strokeColor: viewModel.showAddFolder
                            ? WindowLightSheetPalette.primaryAction
                            : WindowLightSheetPalette.border,
                        strokeWidth: viewModel.showAddFolder ? 1.25 : 0.75
                    )
            }
            .buttonStyle(WindowLightPressButtonStyle())
            .accessibilityLabel(NBLocalization.text("New folder"))
            .accessibilityIdentifier("add-site-folder-toggle")

            Button(action: submitInput) {
                let shape = RoundedRectangle(
                    cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                    style: .continuous
                )
                Text(NBLocalization.text("Add"))
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(canSubmit ? .white : WindowLightSheetPalette.disabledActionForeground)
                    .padding(.horizontal, 18)
                    .frame(height: WindowLightSheetMetrics.controlHeight)
                    .background(
                        shape.fill(
                            canSubmit
                                ? WindowLightSheetPalette.primaryAction
                                : WindowLightSheetPalette.disabledActionBackground
                        )
                        .shadow(
                            color: canSubmit ? WindowLightSheetPalette.primaryActionShadow : .clear,
                            radius: 5,
                            x: 0,
                            y: 2
                        )
                    )
                    .contentShape(shape)
            }
            .buttonStyle(WindowLightPressButtonStyle())
            .accessibilityIdentifier("add-site-submit-button")
            .disabled(!canSubmit)
        }
    }

    // MARK: - Add Folder Row

    private var addFolderRow: some View {
        let isFocused = focusedField == .folder
        return HStack(spacing: 8) {
            Image(systemName: "folder.badge.plus")
                .font(.system(size: 13.5, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.primaryAction)

            TextField(NBLocalization.text("New folder name"), text: $viewModel.newFolderName)
                .font(.system(size: 14))
                .foregroundColor(WindowLightSheetPalette.textPrimary)
                .focused($focusedField, equals: .folder)
        }
        .padding(.horizontal, 12)
        .frame(height: WindowLightSheetMetrics.controlHeight)
        .windowLightCard(
            cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
            strokeColor: isFocused ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.border,
            strokeWidth: isFocused ? 1.25 : 0.75
        )
        .transition(.opacity.combined(with: .move(edge: .top)))
    }

    // MARK: - Error View

    private func errorView(_ message: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 12.5))
                .foregroundColor(WindowLightSheetPalette.errorForeground)

            Text(message)
                .font(.system(size: 13, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.errorForeground)
                .lineLimit(2)

            Spacer()
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(
            RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                .fill(WindowLightSheetPalette.errorBackground)
        )
        .accessibilityIdentifier("add-site-error-message")
    }

    // MARK: - Adding View

    private var addingView: some View {
        HStack(spacing: 8) {
            ProgressView()
                .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.primaryAction))

            Text(NBLocalization.text("Adding site..."))
                .font(.system(size: 14))
                .foregroundColor(WindowLightSheetPalette.textSecondary)
        }
        .padding(.vertical, 8)
    }

    // MARK: - Autocomplete List

    private var autocompleteList: some View {
        ScrollView {
            LazyVStack(spacing: 0) {
                // AddSiteView.swift keeps the Describe row nearest the input, like the web's autocomplete menu.
                if let prompt = describePrompt {
                    describeRow(prompt, showsDivider: !viewModel.autocompleteResults.isEmpty)
                }
                ForEach(Array(viewModel.autocompleteResults.enumerated()), id: \.element.id) { index, result in
                    autocompleteRow(
                        result,
                        index: index,
                        showsDivider: index < viewModel.autocompleteResults.count - 1
                    )
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: WindowLightSheetMetrics.heroCornerRadius, style: .continuous))
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.heroCornerRadius)
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.top, 12)
            .padding(.bottom, 18)
        }
        .accessibilityIdentifier("add-site-autocomplete-list")
    }

    private func describeRow(_ prompt: String, showsDivider: Bool) -> some View {
        let tint = WindowLightSheetPalette.describeTint
        return Button(action: { onDescribe?(prompt) }) {
            HStack(spacing: 10) {
                ZStack {
                    RoundedRectangle(
                        cornerRadius: WindowLightSheetMetrics.iconChipCornerRadius,
                        style: .continuous
                    )
                    .fill(tint.background)
                    .frame(width: 30, height: 30)

                    discoveryIcon(for: .describe)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 16, height: 16)
                        .foregroundColor(tint.foreground)
                }

                VStack(alignment: .leading, spacing: 2) {
                    Text(String(format: NBLocalization.text("Find feeds about “%@”"), prompt))
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)

                    Text(NBLocalization.text("Describe what you want to read and NewsBlur finds matching feeds"))
                        .font(.system(size: 12))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                        .lineLimit(1)
                }

                Spacer(minLength: 4)

                Image(systemName: "chevron.right")
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundColor(WindowLightSheetPalette.textTertiary)
            }
            .padding(.horizontal, 13)
            .padding(.vertical, 11)
            .background(
                LinearGradient(
                    stops: [
                        .init(color: WindowLightSheetPalette.surface, location: 0.45),
                        .init(color: tint.background.opacity(0.65), location: 1.0),
                    ],
                    startPoint: .leading,
                    endPoint: .trailing
                )
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(PlainButtonStyle())
        .accessibilityIdentifier("add-site-describe-row")
        .overlay(
            Group {
                if showsDivider {
                    Rectangle()
                        .fill(WindowLightSheetPalette.separator)
                        .frame(height: 0.75)
                        .padding(.leading, 53)
                }
            },
            alignment: .bottom
        )
    }

    private func autocompleteRow(_ result: AutocompleteResult, index: Int, showsDivider: Bool) -> some View {
        Button(action: { viewModel.selectAutocompleteResult(result) }) {
            HStack(spacing: 10) {
                faviconImage(result.favicon)
                    .frame(width: 30, height: 30)

                VStack(alignment: .leading, spacing: 2) {
                    Text(result.label)
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .lineLimit(1)

                    Text(result.value)
                        .font(.system(size: 12))
                        .foregroundColor(WindowLightSheetPalette.link)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }

                Spacer(minLength: 4)

                VStack(alignment: .trailing, spacing: 2) {
                    let subs = result.numSubscribers
                    // AddSiteView.swift uses the language's plural rules instead of appending an English "s".
                    Text(verbatim: NBLocalization.plural("%@ subscribers", groupedCount: subs))
                        .font(.system(size: 11).monospacedDigit())
                        .foregroundColor(WindowLightSheetPalette.textSecondary)

                    lastUpdateView(result.lastStorySecondsAgo)
                }
                .fixedSize()
            }
            .padding(.horizontal, 13)
            .padding(.vertical, 10)
            // AddSiteView.swift includes the space between the feed label and statistics in the row's tap target.
            .contentShape(Rectangle())
        }
        .buttonStyle(PlainButtonStyle())
        .accessibilityIdentifier("add-site-autocomplete-row-\(index)")
        .background(WindowLightSheetPalette.surface)
        .overlay(
            Group {
                if showsDivider {
                    Rectangle()
                        .fill(WindowLightSheetPalette.separator)
                        .frame(height: 0.75)
                        .padding(.leading, 53)
                }
            },
            alignment: .bottom
        )
    }

    // MARK: - Last Update View

    @ViewBuilder
    private func lastUpdateView(_ secondsAgo: Int?) -> some View {
        let info = formatLastUpdate(secondsAgo)
        if !info.text.isEmpty {
            HStack(spacing: 4) {
                Circle()
                    .fill(info.isStale ? WindowLightSheetPalette.stale : WindowLightSheetPalette.fresh)
                    .frame(width: 6, height: 6)

                Text(info.text)
                    .font(.system(size: 11).monospacedDigit())
                    .foregroundColor(info.isStale ? WindowLightSheetPalette.stale : WindowLightSheetPalette.fresh)
            }
        }
    }

    private func formatLastUpdate(_ secondsAgo: Int?) -> (text: String, isStale: Bool) {
        guard let seconds = secondsAgo, seconds > 0 else {
            return ("", false)
        }

        let staleThreshold = 365 * 24 * 60 * 60
        let isStale = seconds > staleThreshold

        if isStale {
            let date = Date().addingTimeInterval(-Double(seconds))
            let formatter = DateFormatter()
            formatter.dateFormat = "MMM yyyy"
            return ("Stale \(formatter.string(from: date))", true)
        } else {
            let days = seconds / 86400
            if days < 1 {
                let hours = max(1, seconds / 3600)
                return ("\(hours)h ago", false)
            } else if days < 7 {
                return ("\(days)d ago", false)
            } else if days < 30 {
                return ("\(days / 7)w ago", false)
            } else {
                return ("\(days / 30)mo ago", false)
            }
        }
    }

    // MARK: - Helpers

    @ViewBuilder
    private func faviconImage(_ base64: String?) -> some View {
        let shape = RoundedRectangle(cornerRadius: 6, style: .continuous)
        if let base64 = base64,
           !base64.isEmpty,
           let data = Data(base64Encoded: base64),
           let uiImage = UIImage(data: data) {
            Image(uiImage: uiImage)
                .resizable()
                .aspectRatio(contentMode: .fit)
                .clipShape(shape)
                .overlay(shape.stroke(WindowLightSheetPalette.border, lineWidth: 0.5))
        } else {
            ZStack {
                shape.fill(WindowLightSheetPalette.recessed)
                Image(uiImage: Utilities.imageNamed("world", sized: 16))
                    .renderingMode(.template)
                    .resizable()
                    .frame(width: 15, height: 15)
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
            }
        }
    }
}
