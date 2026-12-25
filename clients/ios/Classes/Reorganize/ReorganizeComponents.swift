//
//  ReorganizeComponents.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeComponents.swift holds the small controls every Reorganize with AI screen shares: the
/// segmented switches, the ✗ buttons, pills, the lock toggle, buttons and notes.

/// A row of options with one pressed, as the web dialog's .NB-organizer-ai-switch.
struct ReorganizeSwitch: View {
    struct Option: Identifiable {
        var value: String
        var label: String
        var disabled = false
        /// A dot under the label, as the web marks a dead site's suggested choice.
        var marked = false
        var id: String { value }
    }

    let options: [Option]
    let selected: String?
    var compact = false
    let onSelect: (String) -> Void

    var body: some View {
        HStack(spacing: 2) {
            ForEach(options) { option in
                let isSelected = option.value == selected
                Button {
                    onSelect(option.value)
                } label: {
                    Text(option.label)
                        .font(.system(size: compact ? 12 : 13, weight: isSelected ? .semibold : .regular))
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .foregroundColor(option.disabled ? ReorganizeColors.textQuiet : (isSelected ? ReorganizeColors.textStrong : ReorganizeColors.textMuted))
                        .frame(maxWidth: .infinity)
                        .overlay(alignment: .bottom) {
                            if option.marked {
                                Circle().fill(ReorganizeColors.amber).frame(width: 4, height: 4).offset(y: compact ? 4 : 5)
                            }
                        }
                        .padding(.vertical, compact ? 5 : 7)
                        .padding(.horizontal, 6)
                        .background(
                            RoundedRectangle(cornerRadius: 6)
                                .fill(isSelected ? ReorganizeColors.controlSelected : Color.clear)
                                .shadow(color: isSelected ? Color.black.opacity(0.12) : .clear, radius: 1, y: 1)
                        )
                }
                .buttonStyle(.plain)
                .disabled(option.disabled)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
            }
        }
        .padding(2)
        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.control))
    }
}

/// The square ✗ that turns a change down. Pressed, it is filled red.
struct ReorganizeRejectButton: View {
    let pressed: Bool
    let label: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: "xmark")
                .font(.system(size: 11, weight: .bold))
                .foregroundColor(pressed ? .white : ReorganizeColors.textQuiet)
                .frame(width: 28, height: 28)
                .background(
                    RoundedRectangle(cornerRadius: 6)
                        .fill(pressed ? ReorganizeColors.redSolid : ReorganizeColors.wash)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 6)
                        .stroke(pressed ? Color.clear : ReorganizeColors.border, lineWidth: 1)
                )
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
        .accessibilityAddTraits(pressed ? .isSelected : [])
    }
}

/// A short colored label: a pill on a move row, a mark in the Final preview, an op's tag.
struct ReorganizeTag: View {
    enum Tone {
        case green, amber, red, purple, neutral, lock, link
    }

    let text: String
    var tone: Tone = .neutral
    var systemImage: String?

    var body: some View {
        HStack(spacing: 3) {
            if let systemImage {
                Image(systemName: systemImage).font(.system(size: 9, weight: .semibold))
            }
            Text(text)
                .font(.system(size: 11, weight: .medium))
                .lineLimit(1)
        }
        .foregroundColor(foreground)
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(Capsule().fill(background))
    }

    private var foreground: Color {
        switch tone {
        case .green: return ReorganizeColors.green
        case .amber: return ReorganizeColors.amber
        case .red: return ReorganizeColors.red
        case .purple: return ReorganizeColors.purple
        case .neutral: return ReorganizeColors.textMuted
        case .lock: return ReorganizeColors.lockText
        case .link: return ReorganizeColors.link
        }
    }

    private var background: Color {
        switch tone {
        case .green: return ReorganizeColors.greenWash
        case .amber: return ReorganizeColors.amberWash
        case .red: return ReorganizeColors.redWash
        case .purple: return ReorganizeColors.purpleWash
        case .neutral: return ReorganizeColors.line
        case .lock, .link: return ReorganizeColors.lockFill
        }
    }
}

/// A folder's lock: one button that switches it between unlocked and locked (make_lock_toggle).
struct ReorganizeLockToggle: View {
    let locked: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                Image(systemName: locked ? "lock.fill" : "lock.open")
                    .font(.system(size: 11, weight: .semibold))
                if locked {
                    Text(ReorganizeWords.lockedLabel())
                        .font(.system(size: 12, weight: .medium))
                        .lineLimit(1)
                }
            }
            .foregroundColor(locked ? ReorganizeColors.lockText : ReorganizeColors.textQuiet)
            .padding(.horizontal, locked ? 8 : 6)
            .frame(minWidth: 28, minHeight: 26)
            .background(RoundedRectangle(cornerRadius: 6).fill(locked ? ReorganizeColors.lockFill : Color.clear))
            .overlay(RoundedRectangle(cornerRadius: 6).stroke(locked ? Color.clear : ReorganizeColors.border, lineWidth: 1))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(locked ? NBLocalization.text("The AI leaves this folder and its sites alone.") : NBLocalization.text("Lock this folder"))
        .accessibilityAddTraits(locked ? .isSelected : [])
    }
}

struct ReorganizeLockedWithParent: View {
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: "lock.fill").font(.system(size: 10))
            Text(NBLocalization.text("Locked with parent"))
                .font(.system(size: 12))
                .lineLimit(1)
        }
        .foregroundColor(ReorganizeColors.textQuiet)
    }
}

/// In a lock's place, a row's reason it takes no lock: the team's folder on a teammate's own Set up, or a team
/// folder no run covers (ReorganizeTeam.swift).
struct ReorganizeLockNote: View {
    let text: String

    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: "lock.fill").font(.system(size: 10))
            Text(text)
                .font(.system(size: 12))
                .lineLimit(2)
                .multilineTextAlignment(.trailing)
        }
        .foregroundColor(ReorganizeColors.textQuiet)
    }
}

/// "My folders" and "Team folders" above every screen, for an owner or manager of an active team (make_scope_switch),
/// with the team's name under Team folders. The option not pressed holds while an apply, undo, start or revision is
/// answering.
struct ReorganizeScopeSwitch: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let teamName: String

    var body: some View {
        HStack(spacing: 2) {
            option(.personal, ReorganizeTeamWords.myFolders(), detail: nil)
            option(.team, ReorganizeTeamWords.teamFolders(), detail: teamName.isEmpty ? nil : teamName)
        }
        .padding(2)
        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.control))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(ReorganizeTeamWords.switchLabel())
    }

    private func option(_ scope: ReorganizeScope, _ label: String, detail: String?) -> some View {
        let pressed = viewModel.scope == scope
        let held = viewModel.scopeLocked && !pressed
        return Button {
            viewModel.switchScope(scope)
        } label: {
            VStack(spacing: 0) {
                Text(label)
                    .font(.system(size: 13, weight: pressed ? .semibold : .regular))
                    .foregroundColor(held ? ReorganizeColors.textQuiet : (pressed ? ReorganizeColors.textStrong : ReorganizeColors.textMuted))
                if let detail {
                    Text(detail)
                        .font(.system(size: 11))
                        .foregroundColor(ReorganizeColors.textQuiet)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 6)
            .padding(.horizontal, 6)
            .background(
                RoundedRectangle(cornerRadius: 6)
                    .fill(pressed ? ReorganizeColors.controlSelected : Color.clear)
                    .shadow(color: pressed ? Color.black.opacity(0.12) : .clear, radius: 1, y: 1)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(held)
        .accessibilityAddTraits(pressed ? .isSelected : [])
    }
}

/// A full-width button in the dialog's green, grey or red.
struct ReorganizeButton: View {
    enum Kind {
        case green, grey, red
    }

    let title: String
    var kind: Kind = .green
    var disabled = false
    var busy = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if busy {
                    ProgressView().tint(kind == .grey ? ReorganizeColors.text : .white)
                }
                Text(title)
                    .font(.system(size: 15, weight: .semibold))
                    .lineLimit(2)
                    .multilineTextAlignment(.center)
            }
            .foregroundColor(kind == .grey ? ReorganizeColors.text : .white)
            .frame(maxWidth: .infinity, minHeight: 44)
            .padding(.horizontal, 12)
            .background(RoundedRectangle(cornerRadius: 10).fill(background))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(kind == .grey ? ReorganizeColors.border : Color.clear, lineWidth: 1))
            .opacity(disabled ? 0.45 : 1)
        }
        .buttonStyle(.plain)
        .disabled(disabled || busy)
    }

    private var background: Color {
        switch kind {
        case .green: return ReorganizeColors.greenSolid
        case .grey: return ReorganizeColors.wash
        case .red: return ReorganizeColors.redSolid
        }
    }
}

/// A plain text link, like the bulk choices over a card's section.
struct ReorganizeLink: View {
    let title: String
    var disabled = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 12, weight: .medium))
                .foregroundColor(disabled ? ReorganizeColors.textQuiet : ReorganizeColors.link)
                .lineLimit(1)
        }
        .buttonStyle(.plain)
        .disabled(disabled)
    }
}

struct ReorganizeNote: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.system(size: 13))
            .foregroundColor(ReorganizeColors.textMuted)
            .fixedSize(horizontal: false, vertical: true)
    }
}

struct ReorganizeErrorBox: View {
    let text: String

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 13))
            Text(text)
                .font(.system(size: 13, weight: .medium))
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .foregroundColor(ReorganizeColors.error)
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.errorWash))
        .accessibilityElement(children: .combine)
    }
}

/// A sidebar heading, as .NB-organizer-sidebar-title.
struct ReorganizeSectionTitle: View {
    let text: String

    var body: some View {
        Text(text.uppercased(with: NBLocalization.formattingLocale))
            .font(.system(size: 11, weight: .semibold))
            .kerning(0.4)
            .foregroundColor(ReorganizeColors.textQuiet)
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityAddTraits(.isHeader)
    }
}

/// The box behind a group of settings or a card.
struct ReorganizePanel<Content: View>: View {
    var padding: CGFloat = 12
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 10, content: content)
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
    }
}

/// The marker before suggested sites wherever the dialog names them (make_suggest_icon), the iOS
/// Discover icon in the suggestion green.
struct ReorganizeSuggestIcon: View {
    var body: some View {
        Image(systemName: "safari.fill")
            .font(.system(size: 11))
            .foregroundColor(ReorganizeColors.green)
            .accessibilityHidden(true)
    }
}

/// The steps across the top: Set up, Review, Apply. A step that can be visited is a button.
struct ReorganizeStepsBar: View {
    @ObservedObject var viewModel: ReorganizeViewModel

    var body: some View {
        HStack(spacing: 6) {
            ForEach(Array(ReorganizeStep.allCases.enumerated()), id: \.offset) { index, step in
                if index > 0 {
                    Image(systemName: "chevron.forward")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textQuiet)
                }
                let isCurrent = viewModel.currentStep == step
                let canVisit = viewModel.canVisit(step)
                Button {
                    viewModel.visit(step)
                } label: {
                    HStack(spacing: 5) {
                        Text(NBLocalization.formattedCount(index + 1))
                            .font(.system(size: 11, weight: .bold))
                            .foregroundColor(isCurrent ? .white : ReorganizeColors.textMuted)
                            .frame(width: 18, height: 18)
                            .background(Circle().fill(isCurrent ? ReorganizeColors.greenSolid : ReorganizeColors.control))
                        Text(ReorganizeWords.stepTitle(step))
                            .font(.system(size: 13, weight: isCurrent ? .semibold : .regular))
                            .foregroundColor(isCurrent ? ReorganizeColors.textStrong : (canVisit ? ReorganizeColors.link : ReorganizeColors.textQuiet))
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.plain)
                .disabled(isCurrent || !canVisit)
                .accessibilityAddTraits(isCurrent ? .isSelected : [])
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
    }
}

/// The note under an archive-only action: applying needs Premium Archive, with the upgrade button.
struct ReorganizeArchiveCallout: View {
    let onUpgrade: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "archivebox.fill")
                    .foregroundColor(ReorganizeColors.purple)
                Text(ReorganizeWords.archiveCallout())
                    .font(.system(size: 13))
                    .foregroundColor(ReorganizeColors.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Button(action: onUpgrade) {
                Text(ReorganizeWords.upgradeButton())
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity, minHeight: 40)
                    .background(RoundedRectangle(cornerRadius: 9).fill(ReorganizeColors.purpleSolid))
            }
            .buttonStyle(.plain)
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.purpleWash))
    }
}

/// A multi-line text box with a placeholder, for the setup instructions and the revise request.
struct ReorganizeTextBox: View {
    @Binding var text: String
    let placeholder: String
    var minHeight: CGFloat = 80
    var onEdit: (() -> Void)?

    var body: some View {
        ZStack(alignment: .topLeading) {
            if text.isEmpty {
                Text(placeholder)
                    .font(.system(size: 14))
                    .foregroundColor(ReorganizeColors.textQuiet)
                    .padding(.horizontal, 9)
                    .padding(.vertical, 10)
                    .allowsHitTesting(false)
            }
            TextEditor(text: Binding(get: { text }, set: { value in
                text = String(value.prefix(ReorganizeForm.instructionsLimit))
                onEdit?()
            }))
            .font(.system(size: 14))
            .foregroundColor(ReorganizeColors.text)
            .scrollContentBackground(.hidden)
            .padding(4)
            .frame(minHeight: minHeight)
            .accessibilityLabel(placeholder)
        }
        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.wash))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(ReorganizeColors.border, lineWidth: 1))
    }
}

/// The stale mark after a dead site's name: when it last had a story (make_stale_mark).
struct ReorganizeStaleMark: View {
    let since: String?

    var body: some View {
        let hasMonth = ReorganizeWords.month(since, short: true) != nil
        HStack(spacing: 4) {
            Circle()
                .fill(hasMonth ? ReorganizeColors.staleDot : ReorganizeColors.noStoriesDot)
                .frame(width: 6, height: 6)
            Text(ReorganizeWords.staleLabel(since))
                .font(.system(size: 11, weight: .medium))
                .foregroundColor(hasMonth ? ReorganizeColors.staleText : ReorganizeColors.textQuiet)
                .lineLimit(1)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(ReorganizeWords.deadCause(since))
    }
}
