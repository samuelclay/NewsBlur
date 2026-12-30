//
//  TeamPersonalEmailView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamPersonalEmailView.swift: the personal email line (TeamPersonalEmail.swift), one view with its own model, drawn in
/// two places: at the top of the team dialog's Members tab, for the viewer alone, where the web's card is
/// (TeamDialogView.swift TeamMembersTab), in a group of its own; and in Preferences' Account section, as the web's
/// Account row (PreferencesView.swift PersonalEmailPreferenceItemView), unframed under the row's own title. It draws
/// nothing until the read says the account is asked or holds an address.
struct TeamPersonalEmailLine: View {
    @ObservedObject var model: TeamPersonalEmailModel
    /// In a group titled "Personal email" of its own; false where the place gives it a title.
    var framed = true

    var body: some View {
        if let shown = model.shown {
            if framed {
                TeamGroup(title: NBLocalization.text("Personal email")) {
                    content(shown)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(14)
                }
            } else {
                content(shown)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private var busy: Bool { model.sending != nil }

    @ViewBuilder private func content(_ shown: TeamPersonalEmailShown) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if let hint = shown.hint {
                Text(verbatim: hint)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let address = shown.address {
                Text(verbatim: address)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .textSelection(.enabled)
                    .accessibilityIdentifier("team-personal-email-address")
            }
            if !shown.lines.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(Array(shown.lines.enumerated()), id: \.offset) { _, line in
                        Text(line.sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 15, .callout),
                                                      bold: TeamSheetLook.font("WhitneySSm-Medium", 15, .callout)))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.updatesFrequently)
            }
            if shown.field {
                field(cancel: shown.cancel)
            }
            if shown.sendAgain != nil || shown.change || shown.remove || shown.otherAddress {
                TeamFlowLayout(spacing: 8) {
                    if shown.sendAgain != nil {
                        TeamButton(title: model.sending == .again ? NBLocalization.text("Sending...") : NBLocalization.text("Send again"),
                                   style: .secondary, disabled: busy) { model.sendAgain() }
                            .accessibilityIdentifier("team-personal-email-again")
                    }
                    if shown.change {
                        TeamButton(title: NBLocalization.text("Change"), style: .secondary, disabled: busy) { model.edit(true) }
                            .accessibilityIdentifier("team-personal-email-change")
                    }
                    if shown.remove {
                        TeamButton(title: model.sending == .remove ? NBLocalization.text("Removing...") : NBLocalization.text("Remove"),
                                   style: .destructive, disabled: busy || model.askingRemove) { model.askRemove() }
                            .accessibilityIdentifier("team-personal-email-remove")
                    }
                    if shown.otherAddress {
                        TeamButton(title: NBLocalization.text("Use a different address"), style: .plain, disabled: busy) { model.edit(true) }
                            .accessibilityIdentifier("team-personal-email-other")
                    }
                }
            }
            if model.askingRemove {
                TeamSecurityQuestionBox(text: NBLocalization.text("Remove your personal email?"), button: NBLocalization.text("Remove"),
                                        destructive: true, busy: busy, confirm: model.confirmRemove, cancel: model.cancelRemove)
            }
            TeamErrorText(text: model.error)
        }
    }

    /// The email field: an email keyboard, no capitals or corrections, and the address sent as typed, trimmed; the
    /// server checks it.
    private func field(cancel: Bool) -> some View {
        let typed = TeamPersonalEmailRules.addParameters(model.draft) != nil
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                TextField(text: $model.draft, prompt: Text(verbatim: NBLocalization.text("Personal email"))) {
                    Text(verbatim: NBLocalization.text("Personal email"))
                }
                .keyboardType(.emailAddress)
                .textContentType(.emailAddress)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.send)
                .onSubmit { model.add() }
                .disabled(busy)
                .teamField()
                .accessibilityIdentifier("team-personal-email-field")
                TeamButton(title: model.sending == .add ? NBLocalization.text("Sending...") : NBLocalization.text("Add"), style: .primary,
                           disabled: busy || !typed) { model.add() }
                    .accessibilityIdentifier("team-personal-email-add")
            }
            if cancel {
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy) { model.edit(false) }
                    .accessibilityIdentifier("team-personal-email-cancel")
            }
        }
    }
}
