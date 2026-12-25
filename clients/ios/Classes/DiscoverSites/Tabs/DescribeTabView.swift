// DescribeTabView.swift: the Describe tab of Add + Discover Sites (Variation C — Editorial Prompt Studio).
// A written description of the feeds you want is sent to /discover/describe/start, and DiscoverSitesViewModel
// polls /discover/describe/status while apps/describe/pipeline.py reads, searches, judges and hunts the web.
// Mirrors describe_feeds_view.js.
import SwiftUI

@available(iOS 15.0, *)
struct DescribeTabView: View {
    @ObservedObject var viewModel: DiscoverSitesViewModel
    var onTryFeed: ((DiscoverPopularFeed) -> Void)?
    var onAddFeed: ((DiscoverPopularFeed) -> Void)?
    @Environment(\.horizontalSizeClass) private var horizontalSizeClass
    @FocusState private var composerFocused: Bool

    private var state: DescribeTabState { viewModel.describeState }
    private var trimmedPrompt: String { state.prompt.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var isSubmitReady: Bool { state.canStartSearch && !trimmedPrompt.isEmpty }

    var body: some View {
        ScrollView {
            if horizontalSizeClass == .regular {
                // DescribeTabView.swift keeps the history rail beside the search on iPad, like the web's left rail.
                HStack(alignment: .top, spacing: 18) {
                    DescribeHistoryView(viewModel: viewModel, layout: .rail)
                        .frame(width: 264)
                    VStack(alignment: .leading, spacing: 16) {
                        mainColumn
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.horizontal, 16)
                .padding(.top, 14)
                .padding(.bottom, 24)
            } else {
                VStack(alignment: .leading, spacing: 16) {
                    mainColumn
                }
                .padding(.horizontal, 14)
                .padding(.top, 12)
                .padding(.bottom, 24)
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .background(DiscoverColors.background)
        .accessibilityIdentifier("discover-describe-tab")
        .onAppear {
            if !state.isHistoryLoaded { viewModel.loadDescribeHistory() }
        }
    }

    @ViewBuilder
    private var mainColumn: some View {
        if state.showsUpgrade {
            upgradeCard
        } else {
            editorialHeader
            composer
        }
        if horizontalSizeClass != .regular {
            DescribeHistoryView(viewModel: viewModel, layout: .strip)
        }
        if let search = state.search {
            DescribeStatusView(search: search, searchAgain: viewModel.searchDescribeAgain)
        }
        searchBody
    }

    // MARK: - Editorial Header

    private var editorialHeader: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(NBLocalization.text("Find feeds by describing them"))
                .font(.system(size: 21, weight: .bold))
                .foregroundColor(DiscoverColors.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
            Text(NBLocalization.text("Tell NewsBlur what you like to read and we’ll scout both our feed index and the open web."))
                .font(.system(size: 13))
                .foregroundColor(DiscoverColors.textSecondary)
                .lineSpacing(1.5)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 2)
        .padding(.top, 2)
    }

    // MARK: - Composer

    private var composer: some View {
        let wellShape = RoundedRectangle(cornerRadius: 12, style: .continuous)
        let isCompactResults = state.search?.isFinished == true
        return VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 8) {
                DescribePromptField(
                    text: $viewModel.describeState.prompt,
                    isFocused: $composerFocused,
                    isCompact: isCompactResults,
                    onSubmit: submit
                )
                .padding(.horizontal, 12)
                .padding(.vertical, 2)
                .background(
                    wellShape.fill(composerFocused ? DiscoverColors.cardBackground : DiscoverColors.promptWellBackground)
                )
                .overlay(
                    wellShape.stroke(
                        composerFocused ? DiscoverColors.accent : DiscoverColors.separator,
                        lineWidth: composerFocused ? 1.5 : 0.75
                    )
                )
                .animation(.easeOut(duration: 0.16), value: composerFocused)

                HStack(spacing: 8) {
                    HStack(spacing: 5) {
                        Image(systemName: "globe")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundColor(DiscoverColors.accent)
                            .accessibilityHidden(true)
                        Text(NBLocalization.text("Judged matches · ~1 min"))
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundColor(DiscoverColors.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.leading, 6)

                    Spacer(minLength: 4)

                    Button(action: submit) {
                        HStack(spacing: 5) {
                            Image(systemName: "sparkles")
                                .font(.system(size: 12, weight: .semibold))
                            Text(state.isStarting ? NBLocalization.text("Starting…") : NBLocalization.text("Find feeds"))
                                .font(.system(size: 13, weight: .semibold))
                        }
                        .padding(.horizontal, 14)
                        .frame(height: 34)
                        .background(
                            Capsule()
                                .fill(isSubmitReady ? DiscoverColors.accent : DiscoverColors.disabledActionBackground)
                                .shadow(
                                    color: isSubmitReady ? DiscoverColors.primaryActionShadow : .clear,
                                    radius: 5,
                                    x: 0,
                                    y: 2
                                )
                        )
                        .foregroundColor(isSubmitReady ? .white : DiscoverColors.disabledActionForeground)
                        .frame(minHeight: 40)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.96))
                    .disabled(!isSubmitReady)
                    .accessibilityIdentifier("discover-describe-submit")
                }
                .padding(.trailing, 2)
            }
            .padding(8)
            .windowLightCard(
                cornerRadius: 18,
                fill: DiscoverColors.cardBackground,
                strokeColor: DiscoverColors.border,
                strokeWidth: 0.75,
                showShadow: true
            )

            // DescribeTabView.swift never displays a searches-left count; usage.label is only populated on locked tiers.
            if let usageLabel = state.usage?.label {
                Text(usageLabel)
                    .font(.caption)
                    .foregroundColor(DiscoverColors.textSecondary)
                    .padding(.horizontal, 4)
                    .accessibilityIdentifier("discover-describe-usage")
            }
        }
    }

    private func submit() {
        // DescribeTabView.swift locks Return with Find feeds while a search starts or runs (DescribeTabState.canStartSearch).
        guard state.canStartSearch else { return }
        guard !trimmedPrompt.isEmpty else {
            composerFocused = true
            return
        }
        composerFocused = false
        viewModel.startDescribeSearch(prompt: trimmedPrompt)
    }

    // MARK: - Body

    @ViewBuilder
    private var searchBody: some View {
        if state.showsUpgrade {
            EmptyView()
        } else if let message = state.errorMessage {
            DiscoverResultsStatusView(isLoading: false, isEmpty: false, error: message, isSearching: true) {
                if trimmedPrompt.isEmpty {
                    viewModel.startNewDescribeSearch()
                } else {
                    viewModel.startDescribeSearch(prompt: trimmedPrompt)
                }
            }
        } else if state.isOpening {
            ProgressView(NBLocalization.text("Loading your search…"))
                .font(.subheadline)
                .foregroundColor(DiscoverColors.textSecondary)
                .frame(maxWidth: .infinity)
                .padding(24)
        } else if let search = state.search {
            resultsGrid(search)
        } else {
            emptyState
        }
    }

    private func resultsGrid(_ search: DescribeSearch) -> some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 300), spacing: 12, alignment: .top)], spacing: 12) {
            ForEach(search.results) { result in
                DiscoverFeedCardView(feed: result.feed, onTryFeed: onTryFeed, onAddFeed: onAddFeed,
                                     verdict: result, headlines: result.stories)
                    .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                    // DescribeTabView.swift opens the preview from anywhere on the card; its own buttons still win their taps.
                    .onTapGesture { onTryFeed?(result.feed) }
                    .transition(.opacity.combined(with: .scale(scale: 0.97)))
                    .accessibilityIdentifier("discover-describe-result-\(result.feedId)")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityIdentifier("discover-describe-results")
    }

    // MARK: - Starter Topic Grid (Variation C)

    private var emptyState: some View {
        let cards = DescribePhase.exampleCards
        let rowStarts = Array(stride(from: 0, to: cards.count, by: 2))
        return VStack(alignment: .leading, spacing: 9) {
            Text(NBLocalization.text("Try describing something like"))
                .font(.system(size: 13, weight: .semibold))
                .foregroundColor(DiscoverColors.textSecondary)
                .padding(.horizontal, 2)

            VStack(spacing: 9) {
                ForEach(rowStarts, id: \.self) { startIndex in
                    if startIndex + 1 < cards.count {
                        HStack(alignment: .top, spacing: 9) {
                            exampleTile(cards[startIndex], fullWidth: false)
                            exampleTile(cards[startIndex + 1], fullWidth: false)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    } else {
                        exampleTile(cards[startIndex], fullWidth: true)
                    }
                }
            }
        }
        .padding(.top, 2)
        .accessibilityIdentifier("discover-describe-empty")
    }

    private func exampleTile(_ card: DescribeExamplePrompt, fullWidth: Bool) -> some View {
        let tint = DiscoverColors.topicTint(card.tint)
        let isPicked = trimmedPrompt == card.prompt
        return Button { viewModel.useDescribeExample(card.prompt) } label: {
            Group {
                if fullWidth {
                    HStack(alignment: .center, spacing: 10) {
                        topicBadge(sfSymbol: card.sfSymbol, tint: tint, size: 28, iconSize: 13)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(card.eyebrow)
                                .font(.system(size: 12, weight: .bold))
                                .foregroundColor(DiscoverColors.textPrimary)
                            Text(card.prompt)
                                .font(.system(size: 12))
                                .foregroundColor(DiscoverColors.textSecondary)
                                .lineSpacing(1.5)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: 0)
                    }
                } else {
                    VStack(alignment: .leading, spacing: 7) {
                        HStack(spacing: 6) {
                            topicBadge(sfSymbol: card.sfSymbol, tint: tint, size: 24, iconSize: 11.5)
                            Text(card.eyebrow)
                                .font(.system(size: 11.5, weight: .bold))
                                .foregroundColor(DiscoverColors.textPrimary)
                                .lineLimit(1)
                                .minimumScaleFactor(0.85)
                        }
                        Text(card.prompt)
                            .font(.system(size: 12))
                            .foregroundColor(DiscoverColors.textSecondary)
                            .lineSpacing(1.5)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                    }
                }
            }
            .padding(11)
            .frame(maxWidth: .infinity, maxHeight: fullWidth ? nil : .infinity, alignment: .topLeading)
            .windowLightCard(
                cornerRadius: 14,
                fill: DiscoverColors.cardBackground,
                strokeColor: isPicked ? DiscoverColors.accent : DiscoverColors.border,
                strokeWidth: isPicked ? 1.5 : 0.75,
                showShadow: true
            )
        }
        .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.97))
        .disabled(!state.canStartSearch)
        .accessibilityLabel("\(card.eyebrow): \(card.prompt)")
        .accessibilityIdentifier("discover-describe-example-\(card.id)")
    }

    private func topicBadge(sfSymbol: String, tint: WindowLightTint, size: CGFloat, iconSize: CGFloat) -> some View {
        ZStack {
            RoundedRectangle(cornerRadius: 7, style: .continuous)
                .fill(tint.background)
                .frame(width: size, height: size)
            Image(systemName: sfSymbol)
                .font(.system(size: iconSize, weight: .semibold))
                .foregroundColor(tint.foreground)
        }
        .accessibilityHidden(true)
    }

    // MARK: - Upgrade Card

    private var upgradeCard: some View {
        VStack(spacing: 12) {
            ZStack {
                Circle()
                    .fill(DiscoverColors.accentSoftBackground)
                    .frame(width: 52, height: 52)
                Image(systemName: "sparkles")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundColor(DiscoverColors.accent)
            }
            Text(NBLocalization.text("Find feeds by describing them"))
                .font(.system(size: 18, weight: .bold))
                .foregroundColor(DiscoverColors.textPrimary)
                .multilineTextAlignment(.center)
            Text(state.upgradeMessage
                 ?? NBLocalization.text("Describing the feeds you want is a Premium Archive feature. Upgrade to search by description."))
                .font(.subheadline)
                .foregroundColor(DiscoverColors.textSecondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            Button {
                // DescribeTabView.swift opens the premium sheet at Premium Archive, like the other Archive prompts
                // (AskAIView.swift, ListenPresenter.swift) do through NewsBlurAppDelegate.m.
                NewsBlurAppDelegate.shared()?.showPremiumDialogForArchive()
            } label: {
                Text(NBLocalization.text("Upgrade to Premium Archive"))
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.white)
                    .padding(.horizontal, 20)
                    .frame(height: 42)
                    .background(
                        Capsule()
                            .fill(DiscoverColors.accent)
                            .shadow(color: DiscoverColors.primaryActionShadow, radius: 5, x: 0, y: 2)
                    )
            }
            .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.96))
            .padding(.top, 2)
            .accessibilityIdentifier("discover-describe-upgrade")
        }
        .frame(maxWidth: .infinity)
        .padding(24)
        .windowLightCard(cornerRadius: 18)
        .accessibilityIdentifier("discover-describe-upgrade-card")
    }
}

// DescribeTabView.swift: a multi-line prompt whose Return key starts the search, like Enter in the web textarea.
@available(iOS 15.0, *)
struct DescribePromptField: View {
    @Binding var text: String
    var isFocused: FocusState<Bool>.Binding
    var isCompact: Bool = false
    var onSubmit: () -> Void

    static var placeholder: String {
        NBLocalization.text("Describe the feeds you’re looking for, like “reviews of new iOS apps with screenshots”")
    }

    var body: some View {
        Group {
            if #available(iOS 16.0, *) {
                // DescribeTabView.swift draws the placeholder itself so it wraps onto the lines it needs: a vertical
                // TextField cuts its own off after one line. The field keeps the text as its accessibility label, and a
                // tap on the placeholder's lower lines, below the one-line field, still focuses it.
                ZStack(alignment: .topLeading) {
                    if text.isEmpty {
                        Text(Self.placeholder)
                            .foregroundColor(DiscoverColors.textTertiary)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                            .onTapGesture { isFocused.wrappedValue = true }
                            .accessibilityHidden(true)
                    }
                    TextField(Self.placeholder, text: $text, prompt: Text(verbatim: ""), axis: .vertical)
                        .lineLimit(isCompact ? 2...5 : 3...6)
                        .submitLabel(.search)
                        .onSubmit(onSubmit)
                }
            } else {
                ZStack(alignment: .topLeading) {
                    if text.isEmpty {
                        Text(Self.placeholder)
                            .foregroundColor(DiscoverColors.textTertiary)
                            .padding(.top, 8)
                            .padding(.leading, 4)
                            .allowsHitTesting(false)
                    }
                    TextEditor(text: $text)
                        .frame(minHeight: isCompact ? 48 : 66, maxHeight: 120)
                }
            }
        }
        .font(.system(size: 14.5))
        .foregroundColor(DiscoverColors.textPrimary)
        .focused(isFocused)
        .padding(.vertical, 9)
        .frame(minHeight: isCompact ? 48 : 66, alignment: .topLeading)
        .accessibilityIdentifier("discover-describe-prompt")
        .onChange(of: text) { value in
            // DescribeTabView.swift treats a typed newline as submit on every iOS version.
            guard value.contains("\n") else { return }
            text = value.replacingOccurrences(of: "\n", with: " ")
            onSubmit()
        }
    }
}

// DescribeTabView.swift: the last 20 searches, as a horizontal strip on iPhone or a rail beside the search on iPad.
@available(iOS 15.0, *)
struct DescribeHistoryView: View {
    enum Layout {
        case strip
        case rail
    }

    @ObservedObject var viewModel: DiscoverSitesViewModel
    let layout: Layout

    private var state: DescribeTabState { viewModel.describeState }

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack(alignment: .center) {
                Text(NBLocalization.text("Your searches"))
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(DiscoverColors.textSecondary)
                Spacer()
                if state.search != nil || !state.prompt.isEmpty {
                    Button(action: viewModel.startNewDescribeSearch) {
                        HStack(spacing: 3) {
                            Image(systemName: "plus")
                                .font(.system(size: 11.5, weight: .bold))
                            Text(NBLocalization.text("New"))
                                .font(.system(size: 12.5, weight: .semibold))
                        }
                        .padding(.horizontal, 8)
                        .frame(minHeight: 32)
                        .contentShape(Rectangle())
                    }
                    .foregroundColor(DiscoverColors.accent)
                    .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.95))
                    .accessibilityIdentifier("discover-describe-new")
                }
            }
            .padding(.horizontal, 2)

            if let message = state.historyErrorMessage {
                Text(message)
                    .font(.caption)
                    .foregroundColor(DiscoverColors.errorText)
                    .padding(.horizontal, 2)
            }
            if state.history.isEmpty {
                Text(state.isHistoryLoaded
                     ? NBLocalization.text("Searches you run will be kept here.") : NBLocalization.text("Loading…"))
                    .font(.caption)
                    .foregroundColor(DiscoverColors.textTertiary)
                    .padding(.horizontal, 2)
                    .accessibilityIdentifier("discover-describe-history-empty")
            } else if layout == .strip {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 9) {
                        ForEach(state.history) { entry in
                            item(entry).frame(width: 212)
                        }
                    }
                    .padding(.horizontal, 2)
                    .padding(.vertical, 3)
                }
                .padding(.horizontal, -2)
                .accessibilityIdentifier("discover-describe-history")
            } else {
                VStack(spacing: 8) {
                    ForEach(state.history) { entry in
                        item(entry)
                    }
                }
                .accessibilityIdentifier("discover-describe-history")
            }
        }
    }

    private func item(_ entry: DescribeSearchSummary) -> some View {
        DescribeHistoryItemView(
            entry: entry,
            isActive: state.search?.id == entry.id,
            isDeleting: state.deletingSearchIDs.contains(entry.id),
            onOpen: { viewModel.openDescribeSearch(id: entry.id) },
            onDelete: { viewModel.deleteDescribeSearch(id: entry.id) }
        )
    }
}

@available(iOS 15.0, *)
struct DescribeHistoryItemView: View {
    let entry: DescribeSearchSummary
    let isActive: Bool
    let isDeleting: Bool
    let onOpen: () -> Void
    let onDelete: () -> Void

    private var metaLine: String {
        let date = entry.relativeDateLabel()
        return date.isEmpty ? entry.metaLabel : "\(entry.metaLabel) · \(date)"
    }

    var body: some View {
        HStack(alignment: .top, spacing: 6) {
            Button(action: onOpen) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(entry.prompt)
                        .font(.system(size: 12.5, weight: .semibold))
                        .foregroundColor(DiscoverColors.textPrimary)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, minHeight: 31, alignment: .topLeading)
                    HStack(spacing: 5) {
                        if entry.isRunning {
                            ProgressView().scaleEffect(0.6).frame(width: 12, height: 12)
                        }
                        Text(metaLine)
                            .font(.system(size: 11).monospacedDigit())
                            .foregroundColor(DiscoverColors.textSecondary)
                            .lineLimit(1)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(entry.prompt)
            .accessibilityValue(entry.metaLabel)
            .accessibilityAddTraits(isActive ? .isSelected : [])
            .accessibilityIdentifier("discover-describe-history-\(entry.id)")

            Button(action: onDelete) {
                ZStack {
                    Circle()
                        .fill(DiscoverColors.recessed)
                        .frame(width: 21, height: 21)
                    Image(systemName: "xmark")
                        .font(.system(size: 9.5, weight: .bold))
                        .foregroundColor(DiscoverColors.textSecondary)
                }
                .frame(width: 30, height: 30)
                .contentShape(Rectangle())
            }
            .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.92))
            .disabled(isDeleting)
            .padding(.top, -3)
            .padding(.trailing, -3)
            .accessibilityLabel(NBLocalization.text("Remove from history"))
            .accessibilityIdentifier("discover-describe-history-delete-\(entry.id)")
        }
        .padding(.leading, 12)
        .padding(.trailing, 8)
        .padding(.vertical, 9)
        .windowLightCard(
            cornerRadius: 14,
            fill: isActive ? DiscoverColors.activeHistoryBackground : DiscoverColors.cardBackground,
            strokeColor: isActive ? DiscoverColors.accent : DiscoverColors.border,
            strokeWidth: isActive ? 1.5 : 0.75,
            showShadow: true
        )
        .opacity(isDeleting ? 0.4 : 1)
        .contextMenu {
            Button(role: .destructive, action: onDelete) {
                Label(NBLocalization.text("Remove from history"), systemImage: "trash")
            }
        }
    }
}

// DescribeTabView.swift: shows a live 5-step progress track while running, then collapses into a slim
// expandable summary bar once results arrive so the first matched feeds fit above the fold.
@available(iOS 15.0, *)
struct DescribeStatusView: View {
    let search: DescribeSearch
    let searchAgain: () -> Void
    @State private var isExpanded = false

    private var isCollapsibleComplete: Bool {
        search.status == "complete" && !search.results.isEmpty
    }

    private var stepCounterLabel: String? {
        guard search.isRunning else { return nil }
        let total = DescribePhase.allCases.count
        let index = DescribePhase(rawValue: search.phase).flatMap { DescribePhase.allCases.firstIndex(of: $0) } ?? 0
        return String(
            format: NBLocalization.text("Step %@ of %@"),
            NBLocalization.formattedCount(index + 1),
            NBLocalization.formattedCount(total)
        )
    }

    private var summarySubtitle: String {
        if !search.subQueries.isEmpty {
            return NBLocalization.plural("%@ queries · Index + open web", groupedCount: search.subQueries.count)
        }
        return isExpanded ? NBLocalization.text("Hide search steps") : NBLocalization.text("Show search steps")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if isCollapsibleComplete {
                collapsedHeader
                if isExpanded {
                    Rectangle()
                        .fill(DiscoverColors.separator)
                        .frame(height: 0.75)
                    detailsContent
                }
            } else {
                expandedHeader
                detailsContent
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, isCollapsibleComplete ? 10 : 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .windowLightCard(cornerRadius: 14)
        .onChange(of: search.id) { _ in
            isExpanded = false
        }
        .accessibilityIdentifier("discover-describe-status")
    }

    private var collapsedHeader: some View {
        HStack(alignment: .center, spacing: 8) {
            Button {
                withAnimation(.easeInOut(duration: 0.2)) {
                    isExpanded.toggle()
                }
            } label: {
                HStack(alignment: .center, spacing: 9) {
                    ZStack {
                        Circle()
                            .fill(DiscoverColors.accentSoftBackground)
                            .frame(width: 24, height: 24)
                        Image(systemName: "checkmark")
                            .font(.system(size: 11, weight: .bold))
                            .foregroundColor(DiscoverColors.accent)
                    }
                    .accessibilityHidden(true)

                    VStack(alignment: .leading, spacing: 2) {
                        Text(search.statusMessage)
                            .font(.system(size: 13, weight: .semibold).monospacedDigit())
                            .foregroundColor(DiscoverColors.textPrimary)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                            .accessibilityIdentifier("discover-describe-status-message")
                        HStack(spacing: 4) {
                            Text(summarySubtitle)
                                .font(.system(size: 11))
                                .foregroundColor(DiscoverColors.textSecondary)
                                .lineLimit(1)
                            Image(systemName: "chevron.down")
                                .font(.system(size: 9.5, weight: .bold))
                                .foregroundColor(DiscoverColors.textTertiary)
                                .rotationEffect(.degrees(isExpanded ? 180 : 0))
                        }
                    }
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            searchAgainPill
        }
    }

    private var expandedHeader: some View {
        HStack(alignment: .top, spacing: 8) {
            if search.isRunning {
                ProgressView()
                    .scaleEffect(0.8)
                    .frame(width: 18, height: 20)
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(search.statusMessage)
                    .font(.system(size: 13.5, weight: .semibold))
                    .foregroundColor(search.status == "error" ? DiscoverColors.errorText : DiscoverColors.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("discover-describe-status-message")
                if search.isRunning && !search.results.isEmpty {
                    Text(NBLocalization.plural("%@ feeds so far", groupedCount: search.results.count))
                        .font(.caption.monospacedDigit())
                        .foregroundColor(DiscoverColors.textSecondary)
                }
            }
            Spacer(minLength: 4)
            if let stepCounterLabel {
                Text(stepCounterLabel)
                    .font(.system(size: 11, weight: .semibold).monospacedDigit())
                    .foregroundColor(DiscoverColors.textSecondary)
                    .padding(.top, 2)
            } else if search.isFinished {
                searchAgainPill
            }
        }
    }

    private var searchAgainPill: some View {
        Button(action: searchAgain) {
            HStack(spacing: 4) {
                Image(systemName: "arrow.clockwise")
                    .font(.system(size: 10.5, weight: .bold))
                Text(NBLocalization.text("Search again"))
                    .font(.system(size: 11.5, weight: .semibold))
            }
            .foregroundColor(DiscoverColors.textPrimary)
            .padding(.horizontal, 10)
            .frame(height: 30)
            .background(DiscoverColors.recessed, in: Capsule())
            .frame(minHeight: 38)
            .contentShape(Rectangle())
        }
        .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.95))
        .fixedSize(horizontal: true, vertical: false)
        .accessibilityIdentifier("discover-describe-search-again")
    }

    @ViewBuilder
    private var detailsContent: some View {
        DescribePhaseStepperView(phase: search.phase, status: search.status)
        if !search.subQueries.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    Text(NBLocalization.text("Searching for"))
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(DiscoverColors.textSecondary)
                    ForEach(search.subQueries, id: \.self) { query in
                        Text(query)
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(DiscoverColors.textSecondary)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(DiscoverColors.recessed, in: Capsule())
                    }
                }
            }
            .accessibilityIdentifier("discover-describe-queries")
        }
        if let note = search.statsNote {
            Text(note)
                .font(.caption)
                .foregroundColor(DiscoverColors.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

// DescribeTabView.swift: Reading → Searching feeds → Judging → Searching the web → Done, with connected node track.
@available(iOS 15.0, *)
struct DescribePhaseStepperView: View {
    let phase: String
    let status: String

    private var currentIndex: Int? {
        if status == "complete" { return DescribePhase.allCases.count - 1 }
        guard let phase = DescribePhase(rawValue: phase) else { return nil }
        return DescribePhase.allCases.firstIndex(of: phase)
    }

    var body: some View {
        let steps = DescribePhase.allCases
        let current = currentIndex
        let isRunning = status == "queued" || status == "running"
        HStack(alignment: .top, spacing: 0) {
            ForEach(Array(steps.enumerated()), id: \.offset) { index, step in
                let isDone = status == "complete" || (current.map { index < $0 } ?? false)
                let isCurrent = !isDone && isRunning && index == current
                VStack(spacing: 5) {
                    HStack(spacing: 0) {
                        Rectangle()
                            .fill(index == 0 ? Color.clear : lineColor(reached: isDone || isCurrent))
                            .frame(height: 2)
                        stepNode(index: index, isDone: isDone, isCurrent: isCurrent)
                        Rectangle()
                            .fill(index == steps.count - 1 ? Color.clear : lineColor(reached: isDone))
                            .frame(height: 2)
                    }
                    Text(step.label)
                        .font(.system(size: 9.5, weight: isCurrent ? .bold : .semibold))
                        .foregroundColor(labelColor(isDone: isDone, isCurrent: isCurrent))
                        .multilineTextAlignment(.center)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, 2)
                }
                .frame(maxWidth: .infinity)
                .accessibilityElement(children: .combine)
                .accessibilityValue(isDone ? NBLocalization.text("Done") : isCurrent ? NBLocalization.text("In progress") : "")
                .accessibilityIdentifier("discover-describe-step-\(step.rawValue)")
            }
        }
        .accessibilityIdentifier("discover-describe-steps")
    }

    private func stepNode(index: Int, isDone: Bool, isCurrent: Bool) -> some View {
        ZStack {
            if isCurrent {
                Circle()
                    .fill(DiscoverColors.stepCurrentHalo)
                    .frame(width: 24, height: 24)
            }
            Circle()
                .fill(isDone ? DiscoverColors.stepDone : isCurrent ? DiscoverColors.stepCurrentHalo : DiscoverColors.recessed)
                .frame(width: 18, height: 18)
                .overlay(
                    Circle()
                        .stroke(
                            isDone ? DiscoverColors.stepDone : isCurrent ? DiscoverColors.stepCurrent : DiscoverColors.stepUpcoming,
                            lineWidth: 1.5
                        )
                )
            if isDone {
                Image(systemName: "checkmark")
                    .font(.system(size: 9, weight: .bold))
                    .foregroundColor(.white)
            } else if isCurrent {
                Circle()
                    .fill(DiscoverColors.stepCurrent)
                    .frame(width: 6, height: 6)
            } else {
                Text(NBLocalization.formattedCount(index + 1))
                    .font(.system(size: 9, weight: .bold).monospacedDigit())
                    .foregroundColor(DiscoverColors.textTertiary)
            }
        }
        .frame(width: 24, height: 24)
    }

    private func lineColor(reached: Bool) -> Color {
        reached ? DiscoverColors.stepDone.opacity(0.75) : DiscoverColors.separator
    }

    private func labelColor(isDone: Bool, isCurrent: Bool) -> Color {
        if isCurrent { return DiscoverColors.stepCurrent }
        if isDone { return DiscoverColors.textSecondary }
        return DiscoverColors.textTertiary
    }
}
