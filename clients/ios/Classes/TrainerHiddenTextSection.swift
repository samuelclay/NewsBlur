//
//  TrainerHiddenTextSection.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TrainerHiddenTextSection.swift is the trainer's Hide Text section (forum #13982), after Story Text like the web's
/// make_hidden_text_section in media/js/newsblur/reader/reader_classifier.js. A pattern removes repeated text from
/// story bodies without hiding the story: the reader types it, sees what it would remove from this story
/// (HiddenTextMatcher.swift), and taps the pill to save it. Saved patterns are on or off, with the scope toggles of the
/// other classifiers. Premium Archive saves patterns; a regex only applies for Premium Pro, as apps/analyzer/views.py
/// decides.
struct TrainerHiddenTextSection: View {
    let feed: Feed?
    /// The story being trained, or nil in the site trainer, which has no story to preview against.
    let story: Story?
    let isPremiumArchive: Bool
    let isPremiumPro: Bool
    let cache: StoryCache
    let fontBuilder: (String, CGFloat) -> Font
    let isFolderAvailable: Bool
    let scope: (HiddenTextPattern) -> Binding<ClassifierScope>
    let onTap: (HiddenTextPattern) -> Void
    let onScopeChanged: (HiddenTextPattern, ClassifierScope) -> Void

    @State private var pattern = ""
    @State private var isRegex = false
    /// What the typed pattern would remove from this story, once the search for it has finished.
    @State private var preview: HiddenTextMatcher.Result?
    /// The saved patterns that remove something from this story, which sit beside the live pill.
    @State private var matchingSavedIds: Set<String> = []
    /// The story with the text saved patterns removed put back, once fetched.
    @State private var revealedHTML: String?
    @FocusState private var isFieldFocused: Bool

    /// The most snippets the preview shows, like the web's.
    static let previewSnippetCount = 3

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(NBLocalization.text("Remove repeated text from story bodies without hiding the story. Use * to match any text within a paragraph."))
                .font(fontBuilder("WhitneySSm-Medium", 12))
                .foregroundColor(TrainerAIPalette.secondaryText)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 8)

            matchTypeToggle

            inputRow

            status

            if isRegex && !isPremiumPro && !trimmedPattern.isEmpty {
                // apps/analyzer/hidden_text.py HiddenTextFilters saves regex patterns for anyone but only applies them
                // for Premium Pro, so the preview above says what would go, not what will.
                Text(NBLocalization.text("Regex patterns only apply with Premium Pro"))
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color.themed([0xB45309, 0xA0522D, 0xF2B45A, 0xF2B45A]))
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("trainer-hidden-text-pro-note")
            }

            if let result = preview, !result.matches.isEmpty {
                VStack(alignment: .leading, spacing: 3) {
                    ForEach(Array(result.matches.prefix(Self.previewSnippetCount).enumerated()), id: \.offset) { _, match in
                        snippet(match)
                    }
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                livePill
                ForEach(storyPatterns) { savedPill($0) }
            }

            if !otherPatterns.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(otherPatterns) { savedPill($0) }
                }
                .padding(.top, 4)
            }

            Spacer().frame(height: 4)
        }
        .onAppear {
            pattern = cache.hiddenTextPattern
            isRegex = cache.hiddenTextIsRegex
        }
        .task(id: story?.hash) { await loadRevealedStory() }
        .onChange(of: pattern) { _, newValue in cache.hiddenTextPattern = newValue }
        .onChange(of: isRegex) { _, newValue in cache.hiddenTextIsRegex = newValue }
        .task(id: previewRequest) { await updatePreview(previewRequest) }
        .task(id: savedMatchRequest) { await updateSavedMatches(savedMatchRequest) }
    }

    // MARK: Data

    var trimmedPattern: String {
        pattern.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var savedPatterns: [HiddenTextPattern] {
        HiddenTextPattern.saved(in: feed?.classifiers)
    }

    var storyPatterns: [HiddenTextPattern] {
        savedPatterns.filter { matchingSavedIds.contains($0.id) }
    }

    var otherPatterns: [HiddenTextPattern] {
        savedPatterns.filter { !matchingSavedIds.contains($0.id) }
    }

    /// The typed pattern is already one of the site's, whose pill is in the section.
    var isPatternSaved: Bool {
        savedPatterns.contains { $0.text == trimmedPattern && $0.isRegex == isRegex }
    }

    /// The story text the server removes from: the story, and its Text view article once fetched. The server already
    /// took saved patterns' text out of story_content, so a story that lost some is matched against the copy with it
    /// put back, as the web's hidden_text_lines does with story_content_with_hidden_text.
    var storyHTML: String? {
        guard let story else { return nil }
        if story.hasHiddenText && revealedHTML == nil { return nil }
        let content = story.hasHiddenText ? revealedHTML ?? "" : story.contentHTML
        // An <hr> keeps the story's last line and the article's first line apart.
        return [content, story.dictionary["original_text"] as? String ?? ""].joined(separator: "<hr>")
    }

    /// Fetches the trained story with its hidden text marked, once per story.
    private func loadRevealedStory() async {
        guard let story, story.hasHiddenText else {
            revealedHTML = nil
            return
        }
        if let revealed = cache.hiddenTextRevealedStory, revealed.hash == story.hash {
            revealedHTML = revealed.html
            return
        }
        revealedHTML = nil
        let html = await HiddenTextTraining.fetchRevealedStory(hash: story.hash)
        guard !Task.isCancelled else { return }
        guard let html else {
            // Offline, the preview still has the story's remaining text.
            revealedHTML = story.contentHTML
            return
        }
        cache.hiddenTextRevealedStory = (story.hash, html)
        revealedHTML = html
    }

    // MARK: Input

    var inputRow: some View {
        HStack(spacing: 8) {
            TextField(placeholder, text: $pattern)
                .font(isRegex ? .system(size: 14, design: .monospaced) : fontBuilder("WhitneySSm-Medium", 14))
                .textFieldStyle(PlainTextFieldStyle())
                .padding(8)
                .background(TrainerAIPalette.fieldBackground)
                .cornerRadius(6)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(TrainerAIPalette.fieldBorder, lineWidth: 1))
                .autocapitalization(.none)
                .disableAutocorrection(true)
                .submitLabel(.done)
                .focused($isFieldFocused)
                .onSubmit(save)
                .disabled(!isPremiumArchive)
                .opacity(isPremiumArchive ? 1 : 0.5)
                .accessibilityIdentifier("trainer-hidden-text-input")

            if !pattern.isEmpty {
                Button {
                    pattern = ""
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .imageScale(.large)
                        .foregroundColor(.gray)
                }
                .buttonStyle(BorderlessButtonStyle())
            }
        }
    }

    var placeholder: String {
        isRegex ? String(format: NBLocalization.text("e.g. %@"), "^Sponsored by .*")
                : NBLocalization.text("e.g., The post * appeared first on *")
    }

    /// Text or Regex, above the input like the other sections' toggles in TrainerRegexInput.swift.
    var matchTypeToggle: some View {
        HStack(spacing: 0) {
            matchTypeButton(NBLocalization.text("Text"), selected: !isRegex) { isRegex = false }
            matchTypeButton(NBLocalization.text("Regex"), selected: isRegex) { isRegex = true }
        }
        .padding(2)
        .background(Color.themed([0xE8E8E8, 0xE0D8C8, 0x2C2C2E, 0x2C2C2E]))
        .cornerRadius(6)
        .fixedSize()
    }

    func matchTypeButton(_ title: String, selected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(fontBuilder("WhitneySSm-Medium", 11))
                .padding(.horizontal, 12)
                .padding(.vertical, 5)
                .background(selected ? Color.themed([0xFFFFFF, 0xFAF5ED, 0x3A3A3C, 0x3A3A3C]) : Color.clear)
                .foregroundColor(selected ? Color.themed([0x333333, 0x3C3226, 0xE0E0E0, 0xE0E0E0])
                                          : Color.themed([0x666666, 0x8B7B6B, 0x999999, 0x999999]))
                .cornerRadius(4)
        }
        .buttonStyle(BorderlessButtonStyle())
    }

    // MARK: Status

    /// Why the typed pattern can't be saved, as apps/analyzer/hidden_text.py compile_hidden_text_pattern refuses it.
    /// NSRegularExpression only says a regex is invalid, not where, so the badge says just that.
    var patternError: String? {
        guard !trimmedPattern.isEmpty, HiddenTextMatcher.compile(trimmedPattern, isRegex: isRegex) == nil else {
            return nil
        }
        return isRegex ? NBLocalization.text("Invalid regex") : NBLocalization.text("Add some text besides *")
    }

    @ViewBuilder
    var status: some View {
        if let patternError {
            statusBadge(patternError, style: .error)
        } else if story != nil, !trimmedPattern.isEmpty, let preview {
            if !preview.matches.isEmpty {
                statusBadge("\u{2713} " + NBLocalization.plural("Hides %@ passages in this story",
                                                                groupedCount: preview.matches.count), style: .match)
            } else if preview.timedOut {
                statusBadge(NBLocalization.text("Couldn't check story"), style: .neutral)
            } else {
                statusBadge(NBLocalization.text("Not found in story"), style: .neutral)
            }
        }
    }

    enum BadgeStyle {
        case match, neutral, error
    }

    func statusBadge(_ text: String, style: BadgeStyle) -> some View {
        Text(text)
            .font(.system(size: 11, weight: .medium))
            .foregroundColor(style == .error ? TrainerAIPalette.errorText
                             : style == .match ? TrainerAIPalette.matchText : TrainerAIPalette.secondaryText)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(style == .error ? TrainerAIPalette.errorBackground
                                       : style == .match ? TrainerAIPalette.matchBackground
                                       : TrainerAIPalette.costBackground))
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("trainer-hidden-text-status")
    }

    /// Text the pattern removes, pink like the story view's revealed text (storyDetailView.css del.NB-hidden-text).
    func snippet(_ text: String) -> some View {
        Text(text.trimmingCharacters(in: .whitespacesAndNewlines))
            .font(.system(size: 12))
            .foregroundColor(Color.themed([0x333333, 0x3C3226, 0xE0E0E0, 0xE0E0E0]))
            .lineLimit(2)
            .truncationMode(.tail)
            .padding(.horizontal, 6)
            .padding(.vertical, 3)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 3).fill(Self.revealedTextBackground))
    }

    /// The revealed text colors of storyDetailView.css's del.NB-hidden-text in the Light, Sepia, Medium and Dark
    /// themes: pink, and a muted red in the dark themes.
    static var revealedTextBackground: Color {
        Color.themed([0xF5C3C3, 0xF5C3C3, 0x5C2B2B, 0x5C2B2B])
    }

    // MARK: Pills

    /// The pill for the typed pattern: tap it to save the pattern for this site.
    @ViewBuilder
    var livePill: some View {
        if trimmedPattern.isEmpty || !isPremiumArchive {
            TrainerHiddenTextCapsule(text: NBLocalization.text("Enter text above"), isRegex: false, isOn: false,
                                     isPlaceholder: true)
        } else if !isPatternSaved {
            Button(action: save) {
                TrainerHiddenTextCapsule(text: trimmedPattern, isRegex: isRegex, isOn: false, isDraft: true)
            }
            .buttonStyle(BorderlessButtonStyle())
            .disabled(patternError != nil)
            .opacity(patternError == nil ? 1 : 0.5)
            .accessibilityIdentifier("trainer-hidden-text-draft")
        }
    }

    func savedPill(_ saved: HiddenTextPattern) -> some View {
        Button {
            onTap(saved)
        } label: {
            TrainerHiddenTextCapsule(text: saved.text, isRegex: saved.isRegex, isOn: saved.isOn, showsScope: true,
                                     scope: scope(saved), isPremiumArchive: isPremiumArchive,
                                     isFolderAvailable: isFolderAvailable,
                                     onScopeChanged: { onScopeChanged(saved, $0) })
        }
        .buttonStyle(BorderlessButtonStyle())
    }

    func save() {
        let text = trimmedPattern
        guard isPremiumArchive, !text.isEmpty, patternError == nil, !isPatternSaved, let feedId = feed?.id else { return }
        isFieldFocused = false
        HiddenTextTraining.save(text, isRegex: isRegex, on: true, feedId: feedId, scope: .feed, folderName: "")
        pattern = ""
    }

    // MARK: Matching

    /// What the preview searches for, so a new pattern cancels the search for the last one.
    struct PreviewRequest: Hashable {
        let html: String
        let pattern: String
        let isRegex: Bool
    }

    var previewRequest: PreviewRequest? {
        guard let storyHTML, !trimmedPattern.isEmpty, isPremiumArchive else { return nil }
        return PreviewRequest(html: storyHTML, pattern: trimmedPattern, isRegex: isRegex)
    }

    /// Waits for typing to pause, then searches off the main thread. A result for an older pattern never shows.
    private func updatePreview(_ request: PreviewRequest?) async {
        preview = nil
        guard let request else { return }
        try? await Task.sleep(nanoseconds: UInt64(TrainerRegexMatcher.typingDebounce * 1_000_000_000))
        guard !Task.isCancelled else { return }
        let result = await Self.search(request.html, patterns: [(request.pattern, request.isRegex)]).first ?? nil
        guard !Task.isCancelled else { return }
        preview = result
    }

    struct SavedMatchRequest: Hashable {
        let html: String
        let patterns: [HiddenTextPattern]
    }

    var savedMatchRequest: SavedMatchRequest? {
        guard let storyHTML else { return nil }
        return SavedMatchRequest(html: storyHTML, patterns: savedPatterns)
    }

    private func updateSavedMatches(_ request: SavedMatchRequest?) async {
        guard let request else {
            matchingSavedIds = []
            return
        }
        let results = await Self.search(request.html, patterns: request.patterns.map { ($0.text, $0.isRegex) })
        guard !Task.isCancelled else { return }
        matchingSavedIds = Set(zip(request.patterns, results).compactMap { saved, result in
            (result?.matches.isEmpty ?? true) ? nil : saved.id
        })
    }

    /// Each pattern's result against the story, or nil for a pattern that doesn't compile, searched off the main
    /// thread since a reader's regex can run long.
    static func search(_ html: String, patterns: [(String, Bool)]) async -> [HiddenTextMatcher.Result?] {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let lines = HiddenTextMatcher.lines(inHTML: html)
                let results = patterns.map { text, isRegex in
                    HiddenTextMatcher.compile(text, isRegex: isRegex).map { HiddenTextMatcher.matches(of: $0, in: lines) }
                }
                continuation.resume(returning: results)
            }
        }
    }
}

/// TrainerHiddenTextSection.swift's section header, with the web's upgrade notices: a reader without Premium Archive
/// can't save patterns, and a regex only applies for Premium Pro.
struct TrainerHiddenTextHeader: View {
    let font: Font
    let color: Color
    let isPremiumArchive: Bool
    let isPremiumPro: Bool

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 8) {
                title
                Spacer(minLength: 0)
                notices
            }
            VStack(alignment: .leading, spacing: 4) {
                title
                notices
            }
        }
    }

    var title: some View {
        Text(NBLocalization.text("Hide Text"))
            .font(font)
            .foregroundColor(color)
    }

    var notices: some View {
        HStack(spacing: 6) {
            if !isPremiumArchive {
                notice(String(format: NBLocalization.text("Requires %@"), NBLocalization.text("Premium Archive"))) {
                    NewsBlurAppDelegate.shared?.showPremiumDialogForArchive()
                }
            }
            if !isPremiumPro {
                notice(String(format: NBLocalization.text("Regex requires %@"), NBLocalization.text("Premium Pro"))) {
                    NewsBlurAppDelegate.shared?.showPremiumDialogForPro()
                }
            }
        }
    }

    func notice(_ text: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(text)
                .font(.system(size: 10, weight: .semibold))
                .foregroundColor(Color.themed([0xB45309, 0xA0522D, 0xF2B45A, 0xF2B45A]))
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Capsule().fill(Color(red: 0.851, green: 0.467, blue: 0.024).opacity(0.12))) // #D97706
                .fixedSize()
        }
        .buttonStyle(BorderlessButtonStyle())
        .textCase(nil)
    }
}

/// A Hide Text pattern's pill: an eye-slash instead of a thumb, since a pattern is only on or off, and the HIDE TEXT
/// badge. On is dark gray like the web's .NB-classifier-hidden_text.NB-classifier-like; off is the trainer's
/// unselected pill. Patterns wrap instead of growing past the trainer's width.
struct TrainerHiddenTextCapsule: View {
    let text: String
    let isRegex: Bool
    let isOn: Bool
    var isDraft = false
    var isPlaceholder = false
    var showsScope = false
    @Binding var scope: ClassifierScope
    var isPremiumArchive = false
    var isFolderAvailable = true
    var onScopeChanged: ((ClassifierScope) -> Void)?

    init(text: String, isRegex: Bool, isOn: Bool, isDraft: Bool = false, isPlaceholder: Bool = false,
         showsScope: Bool = false, scope: Binding<ClassifierScope> = .constant(.feed), isPremiumArchive: Bool = false,
         isFolderAvailable: Bool = true, onScopeChanged: ((ClassifierScope) -> Void)? = nil) {
        self.text = text
        self.isRegex = isRegex
        self.isOn = isOn
        self.isDraft = isDraft
        self.isPlaceholder = isPlaceholder
        self.showsScope = showsScope
        self._scope = scope
        self.isPremiumArchive = isPremiumArchive
        self.isFolderAvailable = isFolderAvailable
        self.onScopeChanged = onScopeChanged
    }

    var body: some View {
        HStack(alignment: .center, spacing: 6) {
            Image(systemName: "eye.slash.fill")
                .font(.system(size: 12, weight: .semibold))
                .foregroundColor(isOn ? .white : Self.offIcon)

            if showsScope {
                ScopeToggleView(classifierType: NBLocalization.text("Hide Text"), activeScope: $scope,
                                score: isOn ? .like : .none, isPremiumArchive: isPremiumArchive,
                                onScopeChanged: onScopeChanged, isFolderAvailable: isFolderAvailable)
            }

            badge(NBLocalization.text("Hide Text").uppercased(),
                  background: isOn ? Color.white.opacity(0.25) : Self.offBadge)

            if isRegex {
                badge(NBLocalization.text("Regex").uppercased(), background: isOn ? Color.white.opacity(0.25)
                                                : Color(red: 0.482, green: 0.408, blue: 0.933)) // #7B68EE
            }

            Text(text)
                .font(isRegex ? .system(size: 13, design: .monospaced) : .system(size: 13))
                .italic(isPlaceholder)
                .foregroundColor(isOn ? .white : isPlaceholder ? TrainerAIPalette.secondaryText : Self.offText)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.vertical, 6)
        .padding(.horizontal, 10)
        .background(RoundedRectangle(cornerRadius: 15).fill(isOn ? Self.onBackground : Self.offBackground))
        .overlay {
            if isDraft || isPlaceholder || isRegex {
                RoundedRectangle(cornerRadius: 15)
                    .strokeBorder(style: StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    .foregroundColor(isOn ? Color.white.opacity(0.6) : Self.offIcon.opacity(0.7))
            }
        }
    }

    func badge(_ title: String, background: Color) -> some View {
        Text(title)
            .font(.system(size: 8, weight: .bold))
            .tracking(0.3)
            .foregroundColor(.white)
            .padding(.horizontal, 5)
            .padding(.vertical, 2)
            .background(background)
            .cornerRadius(3)
            .fixedSize()
    }

    /// #5F6359, reader.css's .NB-classifier-hidden_text.NB-classifier-like. The Medium and Dark themes lighten it so an
    /// on pill stands apart from their #595959 off pills.
    static var onBackground: Color { Color.themed([0x5F6359, 0x5F6359, 0x777C70, 0x777C70]) }
    static var offBackground: Color { Color.themed([0xD8D8D8, 0xD0C4B4, 0x595959, 0x595959]) }
    static var offBadge: Color { Color.themed([0x8A8F86, 0x9C8E7C, 0x7A7A7A, 0x7A7A7A]) }
    static var offIcon: Color { Color.themed([0x6E7268, 0x7A6B5B, 0xBBBBBB, 0xBBBBBB]) }
    static var offText: Color { Color.themed([0x333333, 0x3C3226, 0xE0E0E0, 0xE0E0E0]) }
}

extension TrainerView {
    /// The Hide Text section, wired to TrainerView.swift's scope overrides like the other sections' pills.
    var hiddenTextSection: some View {
        TrainerHiddenTextSection(
            feed: feed,
            story: interaction.isStoryTrainer ? cache.selected : nil,
            isPremiumArchive: isArchive,
            isPremiumPro: cache.appDelegate.isPremiumPro,
            cache: cache,
            fontBuilder: font,
            isFolderAvailable: !currentFolderName.isEmpty,
            scope: { saved in scopeBinding(for: saved.classifierType, name: saved.text, default: saved.scope) },
            onTap: { saved in
                guard let feedId = feed?.id else { return }
                let scope = currentScope(for: saved.classifierType, name: saved.text, default: saved.scope)
                HiddenTextTraining.save(saved.text, isRegex: saved.isRegex, on: !saved.isOn, feedId: feedId,
                                        scope: scope,
                                        folderName: currentFolderName(for: saved.classifierType, name: saved.text,
                                                                      default: saved.scope,
                                                                      defaultFolderName: saved.folderName))
            },
            onScopeChanged: { saved, newScope in
                let oldScope = currentScope(for: saved.classifierType, name: saved.text, default: saved.scope)
                let oldFolderName = currentFolderName(for: saved.classifierType, name: saved.text,
                                                      default: saved.scope, defaultFolderName: saved.folderName)
                scopeBinding(for: saved.classifierType, name: saved.text, default: saved.scope).wrappedValue = newScope
                // An off pill only remembers its scope, for when it's turned back on.
                guard saved.isOn, let feedId = feed?.id else { return }
                HiddenTextTraining.changeScope(saved, from: oldScope, oldFolderName: oldFolderName, to: newScope,
                                               folderName: newScope == .folder ? currentFolderName : "",
                                               feedId: feedId)
            }
        )
    }
}
