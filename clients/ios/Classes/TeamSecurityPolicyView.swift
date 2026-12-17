//
//  TeamSecurityPolicyView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamSecurityPolicyView.swift: the Security tab's second half (reader_team.js make_sso_joining_group,
/// make_sso_require_group, make_sso_sessions_group and make_sso_scim_group), under the test sign in: who joins at their
/// first sign in, requiring single sign-on, how long teammates stay signed in, and SCIM provisioning with its token's
/// sheet. Each group follows the tab's mode (TeamSecurityRules.mode): the owner changes it; a manager reads it with no
/// control that changes anything; on Premium Team it is drawn under the card turned off; an Enterprise plan that ended
/// reads what was saved. What each says and sends is TeamSecurityPolicy.swift's, and TeamSecurityModel
/// (TeamSecurityView.swift) sends it.

// MARK: - Joining

struct TeamSecurityJoiningGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamSecurityModel
    let joining: TeamSecurityJoining
    let mode: TeamSecurityMode
    let team: TeamDialogTeam

    var body: some View {
        let view = TeamSecurityRules.joiningView(joining, owner: mode.changes || mode.kind == .preview, pending: model.pendingJoining, teamName: team.name)
        let key = TeamSecurityChange.joining(true).key
        let busy = model.busy.contains(key)
        return TeamGroup(title: NBLocalization.text("Joining")) {
            TeamRow(title: NBLocalization.text("Join at first sign in"), text: view.hint) {
                if mode.controls {
                    TeamSecuritySwitch(on: view.on, onOpen: mode.changes && !busy && joining.confirmMessage != nil,
                                       offOpen: mode.changes && !busy, symbols: ("person.badge.plus", "person.badge.minus")) {
                        model.switchJoining($0)
                    }
                    .accessibilityIdentifier("team-security-joining")
                    TeamSecurityLines(lines: view.lines)
                    if view.changeSize, TeamDialogRules.tabs(team).contains(.billing) {
                        TeamButton(title: NBLocalization.text("Change the maximum size"), style: .plain, disabled: mode.disabled) {
                            dialog.select(.billing)
                        }
                    }
                    if mode.changes, model.asking == .joiningOn, let message = joining.confirmMessage {
                        TeamSecurityQuestionBox(text: message, button: NBLocalization.text("Let them join"), destructive: false, busy: busy) {
                            model.confirmJoining()
                        } cancel: {
                            model.cancelAsking()
                        }
                    }
                    TeamErrorText(text: model.errors[key])
                } else {
                    TeamValue(title: view.on ? NBLocalization.text("On") : NBLocalization.text("Off"), detail: nil)
                    TeamSecurityLines(lines: view.lines)
                }
            }
        }
        .accessibilityIdentifier("team-security-joining-group")
    }
}

// MARK: - Require single sign-on

struct TeamSecurityRequireGroup: View {
    @ObservedObject var model: TeamSecurityModel
    let require: TeamSecurityRequire
    let mode: TeamSecurityMode

    var body: some View {
        let view = TeamSecurityRules.requireView(require, owner: mode.changes || mode.kind == .preview, pending: model.pendingRequire, formats: model.formats)
        let key = TeamSecurityChange.requireSSO(true).key
        let busy = model.busy.contains(key)
        return TeamGroup(title: NBLocalization.text("Require single sign-on")) {
            TeamRow(title: NBLocalization.text("Require single sign-on"),
                    text: NBLocalization.text("Teammates sign in only through your provider. Passwords and Apple and Google sign in stop working for them. You keep your password so you can always get back in.")) {
                if mode.controls {
                    // TeamSecurityPolicyView.swift: while the server says it can't turn on, On can't be pressed, and its
                    // reasons are the things to do first.
                    TeamSecuritySwitch(on: view.on, onOpen: mode.changes && !busy && (view.on || view.canTurnOn) && require.confirmMessage != nil,
                                       offOpen: mode.changes && !busy && require.offConfirmMessage != nil,
                                       symbols: ("lock.shield", "lock.open")) {
                        model.switchRequire($0)
                    }
                    .accessibilityIdentifier("team-security-require")
                    TeamSecurityLines(lines: view.reasons)
                    TeamSecurityLines(lines: view.lines)
                    if mode.changes, model.asking == .requireOn, let message = require.confirmMessage {
                        TeamSecurityQuestionBox(text: message, button: NBLocalization.text("Require it"), destructive: false, busy: busy) {
                            model.confirmRequire()
                        } cancel: {
                            model.cancelAsking()
                        }
                    }
                    if mode.changes, model.asking == .requireOff, let message = require.offConfirmMessage {
                        TeamSecurityQuestionBox(text: message, button: NBLocalization.text("Stop requiring it"), destructive: true, busy: busy) {
                            model.confirmRequire()
                        } cancel: {
                            model.cancelAsking()
                        }
                    }
                    TeamErrorText(text: model.errors[key])
                } else {
                    TeamValue(title: view.on ? NBLocalization.text("On") : NBLocalization.text("Off"), detail: nil)
                    TeamSecurityLines(lines: view.lines)
                }
            }
        }
        .accessibilityIdentifier("team-security-require-group")
    }
}

// MARK: - Sessions

struct TeamSecuritySessionsGroup: View {
    @ObservedObject var model: TeamSecurityModel
    let sessions: TeamSecuritySessions
    let mode: TeamSecurityMode

    var body: some View {
        TeamGroup(title: NBLocalization.text("Sessions")) {
            TeamRow(title: NBLocalization.text("Sign teammates out after")) {
                if mode.controls {
                    daysField
                    if let hint = sessions.hint { TeamSecurityQuiet(text: hint) }
                    if let refusal = sessions.refusal { TeamSecurityLineView(line: .server(refusal, tone: .wait)) }
                    TeamErrorText(text: model.errors[TeamSecurityChange.sessionDays("").key])
                } else {
                    TeamSecurityLineView(line: TeamSecurityRules.sessionLine(sessions.days))
                }
            }
        }
        .accessibilityIdentifier("team-security-sessions-group")
    }

    /// "[30] days" as one sentence in the reader's language and direction, worded again as the number changes; the
    /// number itself stays left to right. Save shows once it says something other than what is saved.
    private var daysField: some View {
        let key = TeamSecurityChange.sessionDays("").key
        let busy = model.busy.contains(key)
        let open = TeamSecurityRules.daysOpen(sessions, mode: mode, busy: busy)
        let shown = model.daysShown
        let words = TeamSecurityRules.daysWords(shown)
        let changed = shown.trimmingCharacters(in: .whitespacesAndNewlines) != TeamSecurityRules.daysText(sessions)
        return TeamFlowLayout(spacing: 8) {
            HStack(spacing: 6) {
                if !words.before.isEmpty { daysWord(words.before) }
                TextField(text: Binding(get: { model.daysShown }, set: { model.daysDraft = $0 }),
                          prompt: Text(verbatim: NBLocalization.text("No limit"))) {
                    Text(verbatim: NBLocalization.text("Sign teammates out after"))
                }
                .keyboardType(.numberPad)
                .textContentType(nil)
                .autocorrectionDisabled()
                .submitLabel(.done)
                .onSubmit { model.saveDays() }
                .multilineTextAlignment(.leading)
                .environment(\.layoutDirection, .leftToRight)
                .frame(width: 96)
                .teamField()
                .disabled(!open)
                .opacity(open || busy ? 1 : 0.5)
                .accessibilityIdentifier("team-security-days")
                if !words.after.isEmpty { daysWord(words.after) }
            }
            if mode.changes, changed || busy {
                TeamButton(title: busy ? NBLocalization.text("Saving...") : NBLocalization.text("Save"), style: .primary,
                           disabled: !open) { model.saveDays() }
                    .accessibilityIdentifier("team-security-days-save")
            }
        }
    }

    private func daysWord(_ text: String) -> some View {
        Text(verbatim: text.trimmingCharacters(in: .whitespaces))
            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
            .foregroundColor(TeamSheetLook.text)
            .fixedSize()
    }
}

// MARK: - Provisioning (SCIM)

struct TeamSecurityScimGroup: View {
    @ObservedObject var model: TeamSecurityModel
    let scim: TeamSecurityScim
    let mode: TeamSecurityMode

    var body: some View {
        TeamGroup(title: NBLocalization.text("Provisioning (SCIM)")) {
            TeamSecurityQuiet(text: NBLocalization.text("Let your provider add and remove teammates. Removing someone there takes them off the team and signs them out everywhere."))
                .padding(14)
            if let base = scim.baseURL {
                TeamRowDivider()
                VStack(alignment: .leading, spacing: 10) {
                    TeamSecurityCopyRow(label: NBLocalization.text("SCIM base URL"), value: base) { model.copy(.scimBaseURL) }
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(TeamSecurityRules.scimHelpProviders, id: \.self) { name in
                            if let sheet = TeamSecurityRules.helpSheet(name) {
                                TeamButton(title: String(format: NBLocalization.text("How to set this up in %@"), sheet.name), style: .plain) {
                                    model.help = name
                                }
                                .accessibilityIdentifier("team-security-help-\(name)")
                            }
                        }
                    }
                }
                .padding(14)
            }
            TeamRowDivider()
            tokenRow
            if let people = TeamSecurityRules.scimPeople(scim) {
                TeamRowDivider()
                TeamSecurityLineView(line: people, quiet: true).padding(14)
            }
        }
        .accessibilityIdentifier("team-security-scim-group")
    }

    private var tokenRow: some View {
        let making = model.busy.contains(TeamSecurityChange.scimToken.key)
        let stopping = model.busy.contains(TeamSecurityChange.scimOff.key)
        let tokenOpen = TeamSecurityRules.scimTokenOpen(scim, mode: mode, busy: model.busy)
        return VStack(alignment: .leading, spacing: 8) {
            TeamSecurityRowTitle(text: NBLocalization.text("Token"))
            TeamSecurityLines(lines: TeamSecurityRules.scimLines(scim, now: model.clock(), formats: model.formats))
            if mode.controls {
                ForEach(Array(TeamSecurityRules.tokenNotices(scim, missed: model.tokenMissed).enumerated()), id: \.offset) { _, line in
                    TeamSecurityLineView(line: line)
                }
                if mode.changes, model.asking == .scimNew {
                    TeamSecurityQuestionBox(text: NBLocalization.text("Make a new token? The old one stops working now, so update your provider right away."),
                                            button: NBLocalization.text("Make a new token"), destructive: false, busy: making) {
                        model.confirmNewToken()
                    } cancel: {
                        model.cancelAsking()
                    }
                } else if mode.changes, model.asking == .scimOff {
                    TeamSecurityQuestionBox(text: NBLocalization.text("Turn off SCIM? Your provider can't add or remove teammates until you make a new token. Nobody is removed."),
                                            button: NBLocalization.text("Turn off"), destructive: true, busy: stopping) {
                        model.confirmScimOff()
                    } cancel: {
                        model.cancelAsking()
                    }
                } else {
                    TeamSecurityButtons {
                        if scim.on {
                            TeamButton(title: making ? NBLocalization.text("Working...") : NBLocalization.text("Make a new token"), style: .secondary,
                                       disabled: !tokenOpen) { model.makeToken() }
                                .accessibilityIdentifier("team-security-scim-token")
                            TeamButton(title: stopping ? NBLocalization.text("Working...") : NBLocalization.text("Turn off"), style: .plain,
                                       disabled: !mode.changes || making || stopping) { model.askScimOff() }
                                .accessibilityIdentifier("team-security-scim-off")
                        } else {
                            TeamButton(title: making ? NBLocalization.text("Working...") : NBLocalization.text("Make a token"), style: .primary,
                                       disabled: !tokenOpen) { model.makeToken() }
                                .accessibilityIdentifier("team-security-scim-token")
                        }
                    }
                }
                TeamErrorText(text: model.errors[TeamSecurityChange.scimToken.key] ?? model.errors[TeamSecurityChange.scimOff.key])
            }
        }
        .padding(14)
    }
}

// MARK: - The SCIM token's sheet

/// TeamSecurityPolicyView.swift: the one place the SCIM token is kept while its sheet is open. The model owns it as a
/// plain property, never published, so no redraw reads it; the sheet draws it in one UIKit label it reaches weakly.
/// clear() empties both, and nothing else ever holds the token.
@MainActor final class TeamSecurityTokenHolder {
    private(set) var value: String?
    weak var label: UILabel?

    func hold(_ token: String) {
        value = token
        label?.text = token
    }

    func clear() {
        value = nil
        label?.text = ""
    }
}

/// "Your SCIM token": the token in a monospaced box with Copy, the sentence that it won't be shown again, and Done.
/// Done, a swipe down, or the sheet going any other way lets the token go.
struct TeamSecurityTokenSheet: View {
    @ObservedObject var model: TeamSecurityModel

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: NBLocalization.text("Your SCIM token"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 20, .title3))
                    .foregroundColor(TeamSheetLook.text)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                if model.tokenCopied {
                    Text(verbatim: NBLocalization.text("Copied"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.accent)
                }
            }
            .padding(20)
            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .center, spacing: 8) {
                        TeamSecurityTokenText(holder: model.tokenHolder)
                            .padding(8)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.rowBackground))
                            .environment(\.layoutDirection, .leftToRight)
                        TeamButton(title: NBLocalization.text("Copy"), style: .secondary) { model.copyToken() }
                            .accessibilityIdentifier("team-security-token-copy")
                    }
                    Text(verbatim: NBLocalization.text("Copy it into your provider now. You won't see it again."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeToken() }
                        .accessibilityIdentifier("team-security-token-done")
                }
                .padding(20)
                .frame(maxWidth: 700, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
        // TeamSecurityPolicyView.swift: however the sheet goes, the token goes with it.
        .onDisappear { model.closeToken() }
    }
}

/// The token, drawn by a UIKit label so SwiftUI state never carries it. The label empties itself as it leaves the
/// screen, and hides the token while the app isn't active, so the app switcher's snapshot shows an empty box.
struct TeamSecurityTokenText: UIViewRepresentable {
    let holder: TeamSecurityTokenHolder

    func makeUIView(context: Context) -> TeamSecurityTokenLabel {
        let label = TeamSecurityTokenLabel()
        label.numberOfLines = 0
        label.lineBreakMode = .byCharWrapping
        label.font = UIFontMetrics(forTextStyle: .footnote).scaledFont(for: .monospacedSystemFont(ofSize: 13, weight: .regular))
        label.adjustsFontForContentSizeCategory = true
        label.semanticContentAttribute = .forceLeftToRight
        label.textAlignment = .left
        label.accessibilityLabel = NBLocalization.text("Your SCIM token")
        label.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        label.text = holder.value
        holder.label = label
        return label
    }

    func updateUIView(_ label: TeamSecurityTokenLabel, context: Context) {
        label.textColor = UIColor(TeamSheetLook.text)
        holder.label = label
        if label.text != holder.value { label.text = holder.value ?? "" }
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: TeamSecurityTokenLabel, context: Context) -> CGSize? {
        let width = proposal.width ?? 280
        let fitted = uiView.sizeThatFits(CGSize(width: width, height: .greatestFiniteMagnitude))
        return CGSize(width: width, height: ceil(fitted.height))
    }

    static func dismantleUIView(_ label: TeamSecurityTokenLabel, coordinator: ()) {
        label.text = ""
    }
}

/// TeamSecurityPolicyView.swift: a label that hides what it shows while its window's scene isn't active (the app switcher,
/// going home, Control Center), so the snapshot iOS keeps of the scene never holds the token. On the Mac a window losing
/// focus would hide it, and there is no snapshot, so it always shows there.
final class TeamSecurityTokenLabel: UILabel {
    override init(frame: CGRect) {
        super.init(frame: frame)
        #if !targetEnvironment(macCatalyst)
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(sceneDeactivating(_:)), name: UIScene.willDeactivateNotification, object: nil)
        center.addObserver(self, selector: #selector(sceneActivated(_:)), name: UIScene.didActivateNotification, object: nil)
        #endif
    }

    required init?(coder: NSCoder) {
        fatalError("TeamSecurityTokenLabel is made in code only")
    }

    /// The scene is this label's own, or the label isn't in a window yet.
    private func isOwnScene(_ notification: Notification) -> Bool {
        guard let scene = notification.object as? UIScene else { return window == nil }
        return window == nil || scene === window?.windowScene
    }

    @objc private func sceneDeactivating(_ notification: Notification) {
        if isOwnScene(notification) { alpha = 0 }
    }

    @objc private func sceneActivated(_ notification: Notification) {
        if isOwnScene(notification) { alpha = 1 }
    }
}

// MARK: - Pieces

/// The tab's sheets, one at a time: a setup help, or the SCIM token's.
enum TeamSecuritySheetItem: Identifiable, Equatable {
    case help(String)
    case token

    var id: String {
        switch self {
        case let .help(provider): return "help:" + provider
        case .token: return "token"
        }
    }
}

/// An on and off choice as two cards side by side, as the dialog's other choices are drawn (TeamOptionCards): the one
/// shown stays pressable (pressing it changes nothing, or closes a question left open), and the other is off when it
/// can't be chosen now.
struct TeamSecuritySwitch: View {
    let on: Bool
    let onOpen: Bool
    let offOpen: Bool
    let symbols: (on: String, off: String)
    let picked: (Bool) -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            card(true, title: NBLocalization.text("On"), symbol: symbols.on, open: onOpen)
            card(false, title: NBLocalization.text("Off"), symbol: symbols.off, open: offOpen)
        }
    }

    private func card(_ value: Bool, title: String, symbol: String, open: Bool) -> some View {
        let chosen = value == on
        return Button { picked(value) } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol)
                    .font(.system(size: 16, weight: .medium))
                    .foregroundColor(chosen ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: title)
                    .font(TeamSheetLook.font(chosen ? "WhitneySSm-Medium" : "WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                Image(systemName: chosen ? "checkmark.circle.fill" : "circle")
                    .foregroundColor(chosen ? TeamSheetLook.accent : TeamSheetLook.separator)
            }
            .padding(12)
            .frame(maxWidth: .infinity)
            .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(chosen ? TeamSheetLook.accent : TeamSheetLook.separator,
                                                                lineWidth: chosen ? 1.5 : 1))
            .opacity(open || chosen ? 1 : 0.45)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        // TeamSecurityPolicyView.swift: the chosen card stays on so it isn't drawn faded; pressing it sends nothing.
        .disabled(!open && !chosen)
        .accessibilityAddTraits(chosen ? [.isSelected, .isButton] : .isButton)
    }
}

/// A question asked in place before a change, with its button and Cancel (TeamChannelQuestionBox's look). Its button
/// says "Working..." while the change is out.
struct TeamSecurityQuestionBox: View {
    let text: String
    let button: String
    let destructive: Bool
    let busy: Bool
    let confirm: () -> Void
    let cancel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            TeamFlowLayout(spacing: 8) {
                TeamButton(title: busy ? NBLocalization.text("Working...") : button, style: destructive ? .destructive : .primary,
                           disabled: busy, action: confirm)
                    .accessibilityIdentifier("team-security-question-confirm")
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy, action: cancel)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(destructive ? TeamSheetLook.refusal.opacity(0.5) : TeamSheetLook.separator,
                                                            lineWidth: 1))
        .padding(.top, 4)
    }
}

/// Lines of a group, each in its tone's colour.
struct TeamSecurityLines: View {
    let lines: [TeamSecurityLine]

    var body: some View {
        if !lines.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
                ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                    TeamSecurityLineView(line: line)
                }
            }
        }
    }
}
