//
//  AskAIView.swift
//  NewsBlur
//
//  Created by Claude on 2024-12-06.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import SwiftUI

// MARK: - Theme Observer for SwiftUI

@available(iOS 15.0, *)
class AskAIThemeObserver: ObservableObject {
    @Published var themeVersion: Int = 0

    private var observers: [NSObjectProtocol] = []
    private var effectiveTheme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight

    init() {
        // AskAIView.swift preserves editor identity when unrelated app preferences change.
        let observer = NotificationCenter.default.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            guard let self else { return }
            let effectiveTheme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
            guard effectiveTheme != self.effectiveTheme else { return }
            self.effectiveTheme = effectiveTheme
            self.themeVersion += 1
        }
        observers.append(observer)
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }
}

// MARK: - NewsBlur Design Colors (Theme-aware)
@available(iOS 15.0, *)
private struct NewsBlurColors {
    static var background: Color { WindowLightSheetPalette.background }
    static var cardBackground: Color { WindowLightSheetPalette.surface }
    static var cardHover: Color { WindowLightSheetPalette.recessed }
    static var border: Color { WindowLightSheetPalette.border }
    static var textPrimary: Color { WindowLightSheetPalette.textPrimary }
    static var textSecondary: Color { WindowLightSheetPalette.textSecondary }
    static var textTertiary: Color { WindowLightSheetPalette.textTertiary }
    static var inputBackground: Color { WindowLightSheetPalette.background }
    static var accent: Color { WindowLightSheetPalette.primaryAction }
}

@available(iOS 15.0, *)
struct AskAIView: View {
    @ObservedObject var viewModel: AskAIViewModel
    @StateObject private var themeObserver = AskAIThemeObserver()
    var onDismiss: () -> Void

    @FocusState private var isInputFocused: Bool
    @State private var shouldAutoScroll: Bool = true

    var body: some View {
        VStack(spacing: 0) {
            WindowLightSheetHeader(
                title: NBLocalization.text("Ask AI"),
                closeAccessibilityId: "ask-ai-close-button",
                onClose: onDismiss
            )
            if viewModel.hasAskedQuestion {
                responseView
            } else {
                questionSelectorView
            }
        }
        .background(NewsBlurColors.background.ignoresSafeArea())
        .id(themeObserver.themeVersion) // Force re-render when theme changes
    }

    // MARK: - Question Selector View

    private var questionSelectorView: some View {
        VStack(spacing: 0) {
            ScrollView(showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    // Summarize Section
                    summarizeSection

                    // Understand Section
                    understandSection
                }
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .padding(.bottom, 14)
            }

            // AskAIView.swift keeps the entire composer visible when a tablet keyboard shrinks the popover.
            customQuestionSection
        }
        .background(NewsBlurColors.background)
    }

    private var summarizeSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            WindowLightSectionLabel(NBLocalization.text("Summarize"))
                .padding(.top, 2)

            HStack(spacing: WindowLightSheetMetrics.gridSpacing) {
                ForEach([AskAIQuestionType.sentence, .bullets, .paragraph], id: \.self) { type in
                    summarizeButton(type)
                }
            }
        }
    }

    private func summarizeButton(_ type: AskAIQuestionType) -> some View {
        let tint = WindowLightSheetPalette.describeTint
        let shape = RoundedRectangle(cornerRadius: WindowLightSheetMetrics.cardCornerRadius, style: .continuous)
        return Button(action: {
            viewModel.selectedSummarizeType = type
            viewModel.sendQuestion(type)
        }) {
            VStack(spacing: 7) {
                ZStack {
                    RoundedRectangle(cornerRadius: WindowLightSheetMetrics.iconChipCornerRadius, style: .continuous)
                        .fill(tint.background)
                        .frame(width: 28, height: 28)
                    summarizeIconView(for: type, tint: tint.foreground)
                }

                VStack(spacing: 2) {
                    Text(type.displayTitle)
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(NewsBlurColors.textPrimary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.85)

                    Text(type.subtitle)
                        .font(.system(size: 11))
                        .foregroundColor(NewsBlurColors.textSecondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.82)
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
            .padding(.horizontal, 6)
            .background(
                shape.fill(
                    LinearGradient(
                        stops: [
                            .init(color: WindowLightSheetPalette.surface, location: 0.45),
                            .init(color: tint.background.opacity(0.65), location: 1.0),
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
            .overlay(shape.stroke(WindowLightSheetPalette.border, lineWidth: 0.75))
            .contentShape(shape)
        }
        .buttonStyle(WindowLightPressButtonStyle())
    }

    @ViewBuilder
    private func summarizeIconView(for type: AskAIQuestionType, tint: Color) -> some View {
        switch type {
        case .sentence:
            RoundedRectangle(cornerRadius: 1.5)
                .fill(tint)
                .frame(width: 14, height: 2.5)
        case .bullets:
            Image(systemName: "list.bullet")
                .font(.system(size: 13.5, weight: .semibold))
                .foregroundColor(tint)
        case .paragraph:
            Image(systemName: "text.alignleft")
                .font(.system(size: 13.5, weight: .semibold))
                .foregroundColor(tint)
        default:
            Image(systemName: "text.alignleft")
                .font(.system(size: 13.5, weight: .semibold))
                .foregroundColor(tint)
        }
    }

    private var understandSection: some View {
        let types: [AskAIQuestionType] = [.context, .people, .arguments, .factcheck]
        return VStack(alignment: .leading, spacing: 8) {
            WindowLightSectionLabel(NBLocalization.text("Understand"))
                .padding(.top, WindowLightSheetMetrics.sectionHeaderTop)

            VStack(spacing: 0) {
                ForEach(Array(types.enumerated()), id: \.element) { index, type in
                    understandButton(type, showsDivider: index < types.count - 1)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: WindowLightSheetMetrics.heroCornerRadius, style: .continuous))
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.heroCornerRadius)
        }
    }

    private func understandTint(for type: AskAIQuestionType) -> WindowLightTint {
        switch type {
        case .context: return WindowLightSheetPalette.newslettersTint
        case .people: return WindowLightSheetPalette.podcastsTint
        case .arguments: return WindowLightSheetPalette.popularTint
        case .factcheck: return WindowLightSheetPalette.webFeedTint
        default: return WindowLightSheetPalette.describeTint
        }
    }

    private func understandButton(_ type: AskAIQuestionType, showsDivider: Bool) -> some View {
        let tint = understandTint(for: type)
        return Button(action: {
            viewModel.sendQuestion(type)
        }) {
            HStack(spacing: 11) {
                ZStack {
                    RoundedRectangle(cornerRadius: WindowLightSheetMetrics.iconChipCornerRadius, style: .continuous)
                        .fill(tint.background)
                        .frame(width: 28, height: 28)
                    Image(systemName: type.iconName)
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundColor(tint.foreground)
                }

                Text(type.displayTitle)
                    .font(.system(size: 14, weight: .medium))
                    .foregroundColor(NewsBlurColors.textPrimary)
                    .lineLimit(1)

                Spacer(minLength: 6)

                Image(systemName: "chevron.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(NewsBlurColors.textTertiary)
            }
            .padding(.horizontal, 13)
            .padding(.vertical, 11)
            .background(NewsBlurColors.cardBackground)
            .contentShape(Rectangle())
        }
        .buttonStyle(PlainButtonStyle())
        .overlay(
            Group {
                if showsDivider {
                    Rectangle()
                        .fill(WindowLightSheetPalette.separator)
                        .frame(height: 0.75)
                        .padding(.leading, 52)
                }
            },
            alignment: .bottom
        )
    }

    private var customQuestionSection: some View {
        VStack(spacing: 0) {
            Rectangle()
                .fill(WindowLightSheetPalette.separator)
                .frame(height: 0.75)

            HStack(spacing: 8) {
                // Voice button
                Button(action: {
                    viewModel.toggleRecording()
                }) {
                    Image(systemName: viewModel.isRecording ? "stop.circle.fill" : "mic.fill")
                        .font(.system(size: 15, weight: .medium))
                        .foregroundColor(viewModel.isRecording ? WindowLightSheetPalette.errorForeground : NewsBlurColors.textSecondary)
                        .frame(width: 38, height: 38)
                        .windowLightCard(
                            cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                            fill: viewModel.isRecording ? WindowLightSheetPalette.errorBackground : WindowLightSheetPalette.surface,
                            strokeColor: viewModel.isRecording ? WindowLightSheetPalette.errorForeground.opacity(0.4) : WindowLightSheetPalette.border
                        )
                }
                .buttonStyle(WindowLightPressButtonStyle())
                .disabled(viewModel.isTranscribing)

                // Text input
                TextField(NBLocalization.text("Ask a question..."), text: $viewModel.customQuestion)
                    .font(.system(size: 14))
                    .foregroundColor(NewsBlurColors.textPrimary)
                    .padding(.horizontal, 12)
                    .frame(height: 38)
                    .windowLightCard(
                        cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                        strokeColor: isInputFocused ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.border,
                        strokeWidth: isInputFocused ? 1.5 : 0.75
                    )
                    .focused($isInputFocused)
                    .disabled(viewModel.isRecording || viewModel.isTranscribing)
                    .onSubmit {
                        if !viewModel.customQuestion.isEmpty {
                            viewModel.sendQuestion(.custom)
                        }
                    }

                // Ask button with model selector
                askButtonMenu
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.vertical, 10)
            .background(NewsBlurColors.background)

            if viewModel.isRecording || viewModel.isTranscribing {
                HStack {
                    ProgressView()
                        .progressViewStyle(CircularProgressViewStyle(tint: NewsBlurColors.accent))
                        .scaleEffect(0.8)
                    Text(viewModel.isRecording ? NBLocalization.text("Recording...") : NBLocalization.text("Transcribing..."))
                        .font(.system(size: 12))
                        .foregroundColor(NewsBlurColors.textSecondary)
                }
                .padding(.bottom, 8)
                .frame(maxWidth: .infinity)
                .background(NewsBlurColors.background)
            }
        }
    }

    private var askButtonMenu: some View {
        let canAsk = !viewModel.customQuestion.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return HStack(spacing: 6) {
            // Model selector (always enabled, to the left of Ask)
            Menu {
                ForEach(AskAIProvider.allCases) { model in
                    Button(action: {
                        viewModel.selectedModel = model
                    }) {
                        HStack {
                            Text(model.displayName)
                            if model == viewModel.selectedModel {
                                Image(systemName: "checkmark")
                            }
                        }
                    }
                }
            } label: {
                HStack(spacing: 4) {
                    Text(viewModel.selectedModel.shortName)
                        .font(.system(size: 11.5, weight: .semibold))
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.system(size: 9))
                }
                .foregroundColor(viewModel.selectedModel.textColor)
                .padding(.horizontal, 9)
                .frame(height: 30)
                .background(
                    Capsule()
                        .fill(viewModel.selectedModel.color)
                )
            }

            // Ask button (NewsBlur green primary CTA)
            Button(action: {
                if canAsk {
                    viewModel.sendQuestion(.custom)
                }
            }) {
                let shape = RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                Text(NBLocalization.text("Ask"))
                    .font(.system(size: 13.5, weight: .semibold))
                    .foregroundColor(canAsk ? .white : WindowLightSheetPalette.disabledActionForeground)
                    .padding(.horizontal, 14)
                    .frame(height: 38)
                    .background(
                        shape.fill(canAsk ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.disabledActionBackground)
                    )
                    .contentShape(shape)
            }
            .buttonStyle(WindowLightPressButtonStyle())
            .disabled(!canAsk)
        }
    }

    // MARK: - Response View

    private var responseView: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                        // Display all completed response blocks
                        ForEach(Array(viewModel.conversation.completedBlocks.enumerated()), id: \.element.id) { index, block in
                            completedBlockView(block, index: index)
                        }

                        // Current streaming response (if any)
                        if viewModel.conversation.isStreaming || !viewModel.conversation.responseText.isEmpty {
                            currentStreamingView
                        }

                        // Error message
                        if let error = viewModel.conversation.error {
                            errorView(error)
                        }

                        // Usage message
                        if let usage = viewModel.conversation.usageMessage {
                            usageView(usage)
                        }

                        // Bottom anchor for scrolling
                        Color.clear
                            .frame(height: 1)
                            .id("bottom")
                    }
                    .padding()
                }
                // Detect user scroll interaction to disable auto-scroll
                .simultaneousGesture(
                    DragGesture(minimumDistance: 5)
                        .onChanged { _ in
                            // User is manually scrolling, disable auto-scroll
                            if shouldAutoScroll {
                                shouldAutoScroll = false
                            }
                        }
                )
                .onChange(of: viewModel.conversation.responseText) { newValue in
                    // Only auto-scroll during streaming if user hasn't scrolled away
                    if viewModel.conversation.isStreaming && shouldAutoScroll {
                        withAnimation(.easeOut(duration: 0.1)) {
                            proxy.scrollTo("bottom", anchor: .bottom)
                        }
                    }
                }
                .onChange(of: viewModel.conversation.isStreaming) { isStreaming in
                    // Only re-enable auto-scroll and scroll to bottom when streaming STARTS (new question)
                    // Never force scroll when streaming stops - respect user's scroll position
                    if isStreaming {
                        shouldAutoScroll = true
                        withAnimation {
                            proxy.scrollTo("bottom", anchor: .bottom)
                        }
                    }
                }
            }
            .background(NewsBlurColors.background)

            // Follow-up input - show when complete, error, or not streaming (graceful timeout)
            if viewModel.conversation.isComplete || viewModel.conversation.error != nil || (!viewModel.conversation.isStreaming && !viewModel.conversation.responseText.isEmpty) {
                followUpInput
            }
        }
    }

    private func completedBlockView(_ block: AskAIResponseBlock, index: Int) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            // Question header (show story title only on first block)
            if block.isFollowUp {
                followUpQuestionHeader(block.questionText)
            } else {
                questionHeaderView(block.questionText, showStoryTitle: true)
            }

            // Model pill (right-justified) - show if first block or model changed
            let previousModel = index > 0 ? viewModel.conversation.completedBlocks[index - 1].model : nil
            if index == 0 || block.model != previousModel {
                HStack {
                    Spacer()
                    ModelPill(model: block.model, isLoading: false)
                }
            }

            // Response text
            MarkdownText(block.responseText)
                .textSelection(.enabled)
        }
    }

    private var currentStreamingView: some View {
        VStack(alignment: .leading, spacing: 12) {
            // If this is a follow-up (there are completed blocks), show the question
            if !viewModel.conversation.completedBlocks.isEmpty {
                followUpQuestionHeader(viewModel.conversation.questionText)
            } else {
                questionHeaderView(viewModel.conversation.questionText, showStoryTitle: true)
            }

            // Model pill - show if first or model changed from last completed block
            let lastModel = viewModel.conversation.completedBlocks.last?.model
            if lastModel == nil || viewModel.conversation.model != lastModel {
                HStack {
                    Spacer()
                    ModelPill(model: viewModel.conversation.model, isLoading: viewModel.conversation.isStreaming)
                }
            } else if viewModel.conversation.isStreaming {
                // Show pulsing pill while streaming even if same model
                HStack {
                    Spacer()
                    ModelPill(model: viewModel.conversation.model, isLoading: true)
                }
            }

            // Response text
            if !viewModel.conversation.responseText.isEmpty {
                MarkdownText(viewModel.conversation.responseText)
                    .textSelection(.enabled)
            }
        }
    }

    private func followUpQuestionHeader(_ text: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "arrow.turn.down.right")
                .font(.system(size: 12))
                .foregroundColor(NewsBlurColors.textSecondary)
            Text(text)
                .font(.system(size: 13, weight: .medium))
                .foregroundColor(NewsBlurColors.textPrimary)
                .lineLimit(2)
            Spacer()
        }
        .padding(10)
        .background(NewsBlurColors.cardBackground.opacity(0.7))
        .cornerRadius(6)
        .overlay(
            RoundedRectangle(cornerRadius: 6)
                .stroke(NewsBlurColors.border.opacity(0.5), lineWidth: 1)
        )
    }

    private func questionHeaderView(_ text: String, showStoryTitle: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(text)
                .font(.system(size: 14, weight: .semibold))
                .foregroundColor(NewsBlurColors.textPrimary)

            if showStoryTitle && !viewModel.conversation.storyTitle.isEmpty {
                Text(viewModel.conversation.storyTitle)
                    .font(.system(size: 12, weight: .regular, design: .serif))
                    .foregroundColor(NewsBlurColors.textSecondary)
                    .lineLimit(2)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(NewsBlurColors.cardBackground)
        .cornerRadius(6)
        .overlay(
            RoundedRectangle(cornerRadius: 6)
                .stroke(NewsBlurColors.border, lineWidth: 1)
        )
    }


    private func errorView(_ error: String) -> some View {
        let isRateLimitError = error.contains("limit") || error.contains("used all") || error.contains("reached")

        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundColor(isRateLimitError ? .orange : .red)
                Text(error)
                    .font(.system(size: 13))
                    .foregroundColor(isRateLimitError ? NewsBlurColors.textPrimary : .red)
            }

            // Show upgrade button for rate-limited non-archive users
            if isRateLimitError && !NewsBlurAppDelegate.shared()!.isPremiumArchive {
                Button(action: {
                    openPremiumDialog()
                }) {
                    HStack {
                        Image(systemName: "star.fill")
                            .font(.system(size: 12))
                        Text(NBLocalization.text("Upgrade to Premium Archive"))
                            .font(.system(size: 13, weight: .medium))
                    }
                    .foregroundColor(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .background(NewsBlurColors.accent)
                    .cornerRadius(6)
                }
                .padding(.top, 4)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(isRateLimitError ? Color.orange.opacity(0.1) : Color.red.opacity(0.1))
        .cornerRadius(6)
    }


    private func usageView(_ message: String) -> some View {
        let isRateLimitError = message.contains("limit") || message.contains("used all") || message.contains("reached")

        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: isRateLimitError ? "exclamationmark.triangle.fill" : "info.circle.fill")
                    .foregroundColor(isRateLimitError ? .orange : NewsBlurColors.accent)
                Text(message)
                    .font(.system(size: 12))
                    .foregroundColor(NewsBlurColors.textPrimary)
            }

            // Show upgrade button for rate-limited non-archive users
            if isRateLimitError && !NewsBlurAppDelegate.shared()!.isPremiumArchive {
                Button(action: {
                    openPremiumDialog()
                }) {
                    HStack {
                        Image(systemName: "star.fill")
                            .font(.system(size: 12))
                        Text(NBLocalization.text("Upgrade to Premium Archive"))
                            .font(.system(size: 13, weight: .medium))
                    }
                    .foregroundColor(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .background(NewsBlurColors.accent)
                    .cornerRadius(6)
                }
                .padding(.top, 4)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(isRateLimitError ? Color.orange.opacity(0.1) : NewsBlurColors.accent.opacity(0.1))
        .cornerRadius(6)
    }

    private func openPremiumDialog() {
        if let appDelegate = NewsBlurAppDelegate.shared() {
            appDelegate.showPremiumDialogForArchive()
        }
    }

    private var followUpInput: some View {
        VStack(spacing: 0) {
            Rectangle()
                .fill(WindowLightSheetPalette.separator)
                .frame(height: 0.75)

            HStack(spacing: 8) {
                // Voice button
                Button(action: {
                    viewModel.toggleRecording()
                }) {
                    Image(systemName: viewModel.isRecording ? "stop.circle.fill" : "mic.fill")
                        .font(.system(size: 15, weight: .medium))
                        .foregroundColor(viewModel.isRecording ? WindowLightSheetPalette.errorForeground : NewsBlurColors.textSecondary)
                        .frame(width: 38, height: 38)
                        .windowLightCard(
                            cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                            fill: viewModel.isRecording ? WindowLightSheetPalette.errorBackground : WindowLightSheetPalette.surface
                        )
                }
                .buttonStyle(WindowLightPressButtonStyle())

                // Text input
                TextField(NBLocalization.text("Follow up..."), text: $viewModel.customQuestion)
                    .font(.system(size: 14))
                    .foregroundColor(NewsBlurColors.textPrimary)
                    .padding(.horizontal, 12)
                    .frame(height: 38)
                    .windowLightCard(
                        cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                        strokeColor: isInputFocused ? WindowLightSheetPalette.primaryAction : WindowLightSheetPalette.border,
                        strokeWidth: isInputFocused ? 1.5 : 0.75
                    )
                    .focused($isInputFocused)
                    .onSubmit {
                        if !viewModel.customQuestion.isEmpty {
                            viewModel.sendFollowUp()
                        }
                    }

                // Model selector with native iOS picker style
                Menu {
                    ForEach(AskAIProvider.allCases) { model in
                        Button(action: {
                            viewModel.selectedModel = model
                        }) {
                            HStack {
                                Text(model.displayName)
                                if model == viewModel.selectedModel {
                                    Image(systemName: "checkmark")
                                }
                            }
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(viewModel.selectedModel.shortName)
                            .font(.system(size: 11.5, weight: .semibold))
                        Image(systemName: "chevron.up.chevron.down")
                            .font(.system(size: 9))
                    }
                    .foregroundColor(viewModel.selectedModel.textColor)
                    .padding(.horizontal, 9)
                    .frame(height: 30)
                    .background(
                        Capsule()
                            .fill(viewModel.selectedModel.color)
                    )
                }

                // Re-ask button (when no text) or Send button (when text)
                if viewModel.customQuestion.isEmpty {
                    Button(action: {
                        viewModel.reaskWithModel(viewModel.selectedModel)
                    }) {
                        Text(NBLocalization.text("Re-ask"))
                            .font(.system(size: 13, weight: .medium))
                            .foregroundColor(NewsBlurColors.textPrimary)
                            .padding(.horizontal, 12)
                            .frame(height: 38)
                            .windowLightCard(cornerRadius: WindowLightSheetMetrics.controlCornerRadius)
                    }
                    .buttonStyle(WindowLightPressButtonStyle())
                } else {
                    Button(action: {
                        viewModel.sendFollowUp()
                    }) {
                        let shape = RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                        Text(NBLocalization.text("Send"))
                            .font(.system(size: 13.5, weight: .semibold))
                            .foregroundColor(.white)
                            .padding(.horizontal, 14)
                            .frame(height: 38)
                            .background(shape.fill(WindowLightSheetPalette.primaryAction))
                            .contentShape(shape)
                    }
                    .buttonStyle(WindowLightPressButtonStyle())
                }
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.vertical, 10)
            .background(NewsBlurColors.background)
        }
    }
}

// MARK: - Model Pill

@available(iOS 15.0, *)
struct ModelPill: View {
    let model: AskAIProvider
    var isLoading: Bool = false
    var isError: Bool = false

    @State private var isPulsing: Bool = false

    var body: some View {
        HStack(spacing: 4) {
            Text(model.shortName)
                .font(.system(size: 12, weight: .bold, design: .rounded))
                .foregroundColor(isError ? .white : model.textColor)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .background(
            Capsule()
                .fill(isError ? Color.red : model.color)
                .opacity(isLoading ? (isPulsing ? 0.6 : 1.0) : 1.0)
        )
        .onAppear {
            if isLoading {
                withAnimation(.easeInOut(duration: 0.8).repeatForever(autoreverses: true)) {
                    isPulsing = true
                }
            }
        }
        .onChange(of: isLoading) { loading in
            if loading {
                withAnimation(.easeInOut(duration: 0.8).repeatForever(autoreverses: true)) {
                    isPulsing = true
                }
            } else {
                isPulsing = false
            }
        }
    }
}

// MARK: - Markdown Text

@available(iOS 15.0, *)
struct MarkdownText: View {
    let text: String

    private let bodyFont = Font.system(size: 15, weight: .regular, design: .default)
    private let headingFont = Font.system(size: 18, weight: .semibold, design: .default)
    private let subheadingFont = Font.system(size: 16, weight: .semibold, design: .default)
    private let bulletColor = Color(red: 0.439, green: 0.620, blue: 0.365) // NewsBlur green

    // Theme-aware text color
    private var textColor: Color {
        guard let themeManager = ThemeManager.shared else {
            return Color(red: 0.369, green: 0.384, blue: 0.404) // #5E6267 default
        }

        // Use effectiveTheme which resolves "auto" to the actual visual theme
        let effectiveTheme = themeManager.effectiveTheme

        if effectiveTheme == ThemeStyleMedium || effectiveTheme == "medium" {
            return Color(red: 0.88, green: 0.88, blue: 0.88) // #E0E0E0
        } else if effectiveTheme == ThemeStyleDark || effectiveTheme == "dark" {
            return Color(red: 0.91, green: 0.91, blue: 0.91) // #E8E8E8
        } else if effectiveTheme == ThemeStyleSepia || effectiveTheme == "sepia" {
            return Color(red: 0.36, green: 0.29, blue: 0.24) // #5C4A3D
        } else {
            return Color(red: 0.369, green: 0.384, blue: 0.404) // #5E6267
        }
    }

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(paragraphs.enumerated()), id: \.offset) { index, paragraph in
                paragraphView(paragraph, index: index)
            }
        }
    }

    @ViewBuilder
    private func paragraphView(_ paragraph: String, index: Int) -> some View {
        if paragraph.hasPrefix("# ") {
            // H1 Heading
            Text(formatInlineMarkdown(String(paragraph.dropFirst(2))))
                .font(.system(size: 20, weight: .bold, design: .default))
                .foregroundColor(textColor)
                .padding(.top, index > 0 ? 8 : 0)
        } else if paragraph.hasPrefix("## ") {
            // H2 Heading
            Text(formatInlineMarkdown(String(paragraph.dropFirst(3))))
                .font(headingFont)
                .foregroundColor(textColor)
                .padding(.top, index > 0 ? 6 : 0)
        } else if paragraph.hasPrefix("### ") {
            // H3 Heading
            Text(formatInlineMarkdown(String(paragraph.dropFirst(4))))
                .font(subheadingFont)
                .foregroundColor(textColor)
                .padding(.top, index > 0 ? 4 : 0)
        } else if paragraph.hasPrefix("- ") || paragraph.hasPrefix("* ") {
            // Bullet point with proper hanging indent
            bulletPointView(String(paragraph.dropFirst(2)))
        } else if paragraph.hasPrefix("---") {
            // Horizontal rule
            Rectangle()
                .fill(Color(red: 0.816, green: 0.824, blue: 0.800))
                .frame(height: 1)
                .padding(.vertical, 8)
        } else if let numberMatch = paragraph.range(of: #"^\d+\.\s"#, options: .regularExpression) {
            // Numbered list
            let number = String(paragraph[numberMatch].dropLast())
            let content = String(paragraph[numberMatch.upperBound...])
            numberedListView(number: number, content: content)
        } else {
            // Regular paragraph
            Text(formatInlineMarkdown(paragraph))
                .font(bodyFont)
                .foregroundColor(textColor)
                .lineSpacing(4)
        }
    }

    private func bulletPointView(_ content: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 0) {
            Text("•")
                .font(.system(size: 15, weight: .bold))
                .foregroundColor(bulletColor)
                .frame(width: 20, alignment: .leading)

            Text(formatInlineMarkdown(content))
                .font(bodyFont)
                .foregroundColor(textColor)
                .lineSpacing(4)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.leading, 4)
    }

    private func numberedListView(number: String, content: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 0) {
            Text(number)
                .font(.system(size: 14, weight: .medium, design: .monospaced))
                .foregroundColor(bulletColor)
                .frame(width: 24, alignment: .trailing)
                .padding(.trailing, 6)

            Text(formatInlineMarkdown(content))
                .font(bodyFont)
                .foregroundColor(textColor)
                .lineSpacing(4)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.leading, 4)
    }

    private var paragraphs: [String] {
        text.components(separatedBy: "\n").filter { !$0.isEmpty }
    }

    private func formatInlineMarkdown(_ text: String) -> AttributedString {
        var result = AttributedString(text)

        // Bold: **text** or __text__
        let boldPattern = #"\*\*(.+?)\*\*|__(.+?)__"#
        if let regex = try? NSRegularExpression(pattern: boldPattern) {
            let nsString = text as NSString
            let matches = regex.matches(in: text, range: NSRange(location: 0, length: nsString.length))

            for match in matches.reversed() {
                if let range = Range(match.range, in: text),
                   let attrRange = Range(range, in: result) {
                    let content = match.range(at: 1).location != NSNotFound
                        ? nsString.substring(with: match.range(at: 1))
                        : nsString.substring(with: match.range(at: 2))
                    var replacement = AttributedString(content)
                    replacement.font = .system(size: 15, weight: .semibold)
                    result.replaceSubrange(attrRange, with: replacement)
                }
            }
        }

        // Italic: *text* or _text_ (not already bold)
        let italicPattern = #"(?<!\*)\*([^*]+)\*(?!\*)|(?<!_)_([^_]+)_(?!_)"#
        if let regex = try? NSRegularExpression(pattern: italicPattern) {
            let nsString = String(result.characters) as NSString
            let matches = regex.matches(in: String(result.characters), range: NSRange(location: 0, length: nsString.length))

            for match in matches.reversed() {
                if let range = Range(match.range, in: String(result.characters)),
                   let attrRange = Range(range, in: result) {
                    let content = match.range(at: 1).location != NSNotFound
                        ? nsString.substring(with: match.range(at: 1))
                        : nsString.substring(with: match.range(at: 2))
                    var replacement = AttributedString(content)
                    replacement.font = .system(size: 15).italic()
                    result.replaceSubrange(attrRange, with: replacement)
                }
            }
        }

        return result
    }
}


// MARK: - Preview

#if DEBUG
@available(iOS 15.0, *)
struct AskAIView_Previews: PreviewProvider {
    static var previews: some View {
        AskAIView(
            viewModel: AskAIViewModel(story: ["story_hash": "test", "story_title": "Test Story"]),
            onDismiss: {}
        )
    }
}
#endif
