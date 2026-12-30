//
//  TeamAlertsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamAlertsView.swift: SwiftUI views for Step 19 Alerts and delivery (I1–I3): team & personal quiet hours,
/// duplicate collapsing & broken feed alert settings, keyword & spike alerts with editor sheet, new channel
/// provider connection sheet (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list), and persisted
/// channel delivery log with manual Replay. Styled with TeamSheetLook/TeamGroup/TeamRow/TeamButton/TeamNotice
/// across Light, Sepia, Medium, Dark themes and Mac Catalyst.

// MARK: - Shared Modal Shell

private struct TeamAlertModalShell<Content: View, Trailing: View>: View {
    let title: String
    let cancelTitle: String
    @Environment(\.dismiss) private var dismiss
    @ViewBuilder let trailing: () -> Trailing
    @ViewBuilder let content: () -> Content

    init(title: String, cancelTitle: String = NBLocalization.text("Cancel"),
         @ViewBuilder trailing: @escaping () -> Trailing,
         @ViewBuilder content: @escaping () -> Content) {
        self.title = title
        self.cancelTitle = cancelTitle
        self.trailing = trailing
        self.content = content
    }

    var body: some View {
        NavigationStack {
            ZStack {
                TeamSheetLook.background.ignoresSafeArea()
                content()
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(cancelTitle) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    trailing()
                }
            }
        }
    }
}

private struct TeamAlertBadge: View {
    let text: String
    let color: Color
    var symbol: String? = nil

    var body: some View {
        HStack(spacing: 4) {
            if let symbol {
                Image(systemName: symbol)
                    .font(.system(size: 10, weight: .semibold))
                    .accessibilityHidden(true)
            }
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
        }
        .foregroundColor(color)
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(Capsule().fill(color.opacity(0.13)))
    }
}

// MARK: - Quiet Hours Section (Notifications Tab)

struct TeamQuietHoursSectionView: View {
    @ObservedObject var alerts: TeamAlertsModel
    let team: TeamDialogTeam

    private var canEditTeam: Bool {
        team.isActive && (alerts.quietHours?.canEditTeam ?? true)
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Quiet hours")) {
            TeamNotice(
                kind: .info,
                title: nil,
                text: NBLocalization.text("Stories arriving during quiet hours are held and delivered as a summary when the window opens. Only unread-story escalations, PagerDuty, and Opsgenie bypass quiet hours.")
            )
            .padding(14)

            TeamRowDivider()

            if alerts.quietHoursLoading && alerts.quietHours == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else {
                TeamQuietHoursWindowEditor(
                    title: NBLocalization.text("Team quiet hours"),
                    subtitle: NBLocalization.text("Applies to everyone on the team and non-critical channels. Anyone on the team can change it."),
                    saved: alerts.quietHours?.team,
                    disabled: !canEditTeam || alerts.quietHoursSavingTeam,
                    saving: alerts.quietHoursSavingTeam,
                    accessibilityPrefix: "team-quiet-hours"
                ) { window, done in
                    alerts.saveTeamQuietHours(window, completion: done)
                }

                TeamRowDivider()

                TeamQuietHoursWindowEditor(
                    title: NBLocalization.text("Your quiet hours"),
                    subtitle: NBLocalization.text("Personal quiet hours for your own notifications from this team."),
                    saved: alerts.quietHours?.personal,
                    disabled: !team.isActive || alerts.quietHoursSavingPersonal,
                    saving: alerts.quietHoursSavingPersonal,
                    accessibilityPrefix: "personal-quiet-hours"
                ) { window, done in
                    alerts.savePersonalQuietHours(window, completion: done)
                }
            }

            if let error = alerts.quietHoursError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }
        }
        .accessibilityIdentifier("team-quiet-hours-section")
    }
}

/// Reusable editor row for one quiet-hours window (team-wide or personal).
struct TeamQuietHoursWindowEditor: View {
    let title: String
    let subtitle: String
    let saved: TeamQuietHoursWindow?
    let disabled: Bool
    let saving: Bool
    let accessibilityPrefix: String
    let onSave: (TeamQuietHoursWindow?, @escaping (String?) -> Void) -> Void

    @State private var enabled = false
    @State private var startMinute = 22 * 60
    @State private var endMinute = 7 * 60
    @State private var timezone = TimeZone.current.identifier
    @State private var localError: String?
    @State private var savedFlash = false
    @State private var initialized = false

    var body: some View {
        TeamRow(title: title, text: subtitle) {
            HStack(spacing: 8) {
                Toggle(isOn: Binding(
                    get: { enabled },
                    set: { next in
                        localError = nil
                        savedFlash = false
                        enabled = next
                        if !next {
                            if saved != nil {
                                save(nil)
                            }
                        } else if saved == nil {
                            startMinute = 22 * 60
                            endMinute = 7 * 60
                            timezone = TimeZone.current.identifier
                        }
                    }
                )) {
                    Text(verbatim: TeamAlertRules.quietHoursSummary(saved))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(saved != nil ? TeamSheetLook.accent : TeamSheetLook.detail)
                }
                .tint(TeamSheetLook.accent)
                .disabled(disabled)
                .accessibilityIdentifier("\(accessibilityPrefix)-toggle")
            }

            if enabled {
                VStack(alignment: .leading, spacing: 10) {
                    HStack(spacing: 14) {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Start"))
                            DatePicker(
                                NBLocalization.text("Start"),
                                selection: Binding(
                                    get: { TeamAlertRules.minuteToDate(startMinute) },
                                    set: { localError = nil; startMinute = TeamAlertRules.dateToMinute($0) }
                                ),
                                displayedComponents: .hourAndMinute
                            )
                            .labelsHidden()
                            .disabled(disabled)
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("End"))
                            DatePicker(
                                NBLocalization.text("End"),
                                selection: Binding(
                                    get: { TeamAlertRules.minuteToDate(endMinute) },
                                    set: { localError = nil; endMinute = TeamAlertRules.dateToMinute($0) }
                                ),
                                displayedComponents: .hourAndMinute
                            )
                            .labelsHidden()
                            .disabled(disabled)
                        }
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Time zone"))
                        Picker(NBLocalization.text("Time zone"), selection: $timezone) {
                            ForEach(TeamAlertRules.commonTimezones(including: timezone), id: \.self) { tz in
                                Text(verbatim: tz).tag(tz)
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .disabled(disabled)
                    }

                    TeamErrorText(text: localError)

                    HStack(spacing: 10) {
                        TeamButton(
                            title: saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save"),
                            style: .primary,
                            disabled: disabled
                        ) {
                            let window = TeamQuietHoursWindow(startMinute: startMinute, endMinute: endMinute, timezone: timezone)
                            if let err = TeamAlertRules.validateWindow(startMinute: window.startMinute,
                                                                       endMinute: window.endMinute,
                                                                       timezone: window.timezone) {
                                localError = err
                                return
                            }
                            save(window)
                        }
                        .accessibilityIdentifier("\(accessibilityPrefix)-save")

                        if saved != nil {
                            TeamButton(title: NBLocalization.text("Clear"), style: .plain, disabled: disabled) {
                                enabled = false
                                save(nil)
                            }
                            .accessibilityIdentifier("\(accessibilityPrefix)-clear")
                        }

                        if savedFlash {
                            Text(NBLocalization.text("Saved"))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                .foregroundColor(TeamSheetLook.accent)
                        }
                    }
                }
                .padding(.top, 4)
            }
        }
        .onAppear { sync(force: !initialized) }
        .onChange(of: saved) { _, _ in sync(force: true) }
    }

    private func sync(force: Bool) {
        guard force else { return }
        initialized = true
        if let saved {
            enabled = true
            startMinute = saved.startMinute
            endMinute = saved.endMinute
            timezone = saved.timezone
        } else {
            enabled = false
        }
    }

    private func save(_ window: TeamQuietHoursWindow?) {
        localError = nil
        savedFlash = false
        onSave(window) { err in
            if let err {
                localError = err
            } else {
                savedFlash = true
            }
        }
    }
}

// MARK: - Personal Quiet Hours Block ("From your team" in Notifications screen)

struct TeamPersonalQuietHoursBlock: View {
    @State private var saved: TeamQuietHoursWindow?
    @State private var enabled = false
    @State private var startMinute = 22 * 60
    @State private var endMinute = 7 * 60
    @State private var timezone = TimeZone.current.identifier
    @State private var saving = false
    @State private var savedFlash = false
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(NBLocalization.text("Personal quiet hours"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                if saving {
                    Text(NBLocalization.text("Saving..."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                } else if savedFlash {
                    Text(NBLocalization.text("Saved"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.accent)
                }
                Toggle(isOn: Binding(
                    get: { enabled },
                    set: { next in
                        error = nil
                        savedFlash = false
                        enabled = next
                        if !next {
                            if saved != nil { persist(nil) }
                        } else if saved == nil {
                            startMinute = 22 * 60
                            endMinute = 7 * 60
                            timezone = TimeZone.current.identifier
                        }
                    }
                )) { EmptyView() }
                .labelsHidden()
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }

            Text(NBLocalization.text("Hold team alerts overnight and get a summary when quiet hours end. Escalations still come through."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)

            if let saved {
                Text(verbatim: TeamAlertRules.quietHoursSummary(saved))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(TeamSheetLook.accent)
            }

            if enabled {
                HStack(spacing: 14) {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Start"))
                        DatePicker(
                            NBLocalization.text("Start"),
                            selection: Binding(
                                get: { TeamAlertRules.minuteToDate(startMinute) },
                                set: { error = nil; startMinute = TeamAlertRules.dateToMinute($0) }
                            ),
                            displayedComponents: .hourAndMinute
                        )
                        .labelsHidden()
                        .disabled(saving)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("End"))
                        DatePicker(
                            NBLocalization.text("End"),
                            selection: Binding(
                                get: { TeamAlertRules.minuteToDate(endMinute) },
                                set: { error = nil; endMinute = TeamAlertRules.dateToMinute($0) }
                            ),
                            displayedComponents: .hourAndMinute
                        )
                        .labelsHidden()
                        .disabled(saving)
                    }
                }

                Picker(NBLocalization.text("Time zone"), selection: $timezone) {
                    ForEach(TeamAlertRules.commonTimezones(including: timezone), id: \.self) { tz in
                        Text(verbatim: tz).tag(tz)
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)

                HStack(spacing: 8) {
                    TeamButton(title: NBLocalization.text("Save"), style: .primary, disabled: saving) {
                        let window = TeamQuietHoursWindow(startMinute: startMinute, endMinute: endMinute, timezone: timezone)
                        if let err = TeamAlertRules.validateWindow(startMinute: window.startMinute,
                                                                   endMinute: window.endMinute,
                                                                   timezone: window.timezone) {
                            error = err
                            return
                        }
                        persist(window)
                    }
                    if saved != nil {
                        TeamButton(title: NBLocalization.text("Clear"), style: .plain, disabled: saving) {
                            enabled = false
                            persist(nil)
                        }
                    }
                }
            }

            TeamErrorText(text: error)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .task { load() }
    }

    private func load() {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        TeamStoryActions.request(path: "/team/quiet_hours", parameters: ["team_id": teamId], post: false) { dict, _ in
            guard let payload = TeamQuietHoursPayload(json: dict) else { return }
            saved = payload.personal
            if let personal = payload.personal {
                enabled = true
                startMinute = personal.startMinute
                endMinute = personal.endMinute
                timezone = personal.timezone
            } else {
                enabled = false
            }
        }
    }

    private func persist(_ window: TeamQuietHoursWindow?) {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        saving = true
        savedFlash = false
        error = nil
        var params: [String: Any] = ["team_id": teamId]
        if let window {
            params["start_minute"] = window.startMinute
            params["end_minute"] = window.endMinute
            params["timezone"] = window.timezone
        } else {
            params["start_minute"] = ""
            params["end_minute"] = ""
            params["timezone"] = ""
        }
        TeamStoryActions.request(path: "/team/quiet_hours/personal", parameters: params, post: true) { dict, err in
            saving = false
            if let err {
                error = err
                return
            }
            if let payload = TeamQuietHoursPayload(json: dict) {
                saved = payload.personal
                enabled = payload.personal != nil
            } else {
                saved = window
            }
            savedFlash = true
        }
    }
}

// MARK: - Alert Settings Section (Duplicate Collapsing + Broken Feed Alerts)

struct TeamAlertSettingsSectionView: View {
    @ObservedObject var alerts: TeamAlertsModel
    let channels: [TeamChannel]
    let team: TeamDialogTeam

    private var canEdit: Bool {
        team.isActive && (alerts.alertSettings?.canEdit ?? true)
    }

    var body: some View {
        let settings = alerts.alertSettings ?? TeamAlertSettings()
        TeamGroup(title: NBLocalization.text("Alert settings")) {
            if alerts.alertSettingsLoading && alerts.alertSettings == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else {
                TeamRow(
                    title: NBLocalization.text("Collapse duplicate stories"),
                    text: NBLocalization.text("Suppress duplicate alerts when the same story URL or title appears across multiple team feeds.")
                ) {
                    Toggle(isOn: Binding(
                        get: { settings.dedupAlerts },
                        set: { alerts.saveAlertSettings(dedupAlerts: $0) }
                    )) {
                        Text(NBLocalization.text("Deduplicate matching alerts"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || alerts.alertSettingsSaving)
                    .accessibilityIdentifier("team-alerts-dedup-toggle")
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("Broken feed alerts"),
                    text: NBLocalization.text("Alert teammates when a team feed fails to fetch for 24 hours or goes unexpectedly quiet.")
                ) {
                    Toggle(isOn: Binding(
                        get: { settings.brokenFeedAlerts },
                        set: { alerts.saveAlertSettings(brokenFeedAlerts: $0) }
                    )) {
                        Text(NBLocalization.text("Monitor team feeds for outages"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || alerts.alertSettingsSaving)
                    .accessibilityIdentifier("team-alerts-broken-feeds-toggle")

                    if settings.brokenFeedAlerts && !channels.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            TeamFieldLabel(text: NBLocalization.text("Also post broken feed alerts to"))
                            TeamFlowLayout(spacing: 6) {
                                ForEach(channels) { channel in
                                    let selected = settings.brokenFeedChannelIds.contains(channel.channelId)
                                    Button {
                                        var updated = settings.brokenFeedChannelIds
                                        if selected {
                                            updated.removeAll { $0 == channel.channelId }
                                        } else {
                                            updated.append(channel.channelId)
                                        }
                                        alerts.saveAlertSettings(brokenFeedChannelIds: updated.sorted())
                                    } label: {
                                        HStack(spacing: 6) {
                                            Image(systemName: TeamAlertRules.channelKindSymbol(channel.kind))
                                                .font(.system(size: 12, weight: .semibold))
                                                .foregroundColor(selected ? TeamSheetLook.accent : TeamSheetLook.detail)
                                            Text(verbatim: channel.name)
                                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                                .foregroundColor(TeamSheetLook.text)
                                            Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                                                .font(.system(size: 12))
                                                .foregroundColor(selected ? TeamSheetLook.accent : TeamSheetLook.separator)
                                        }
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 6)
                                        .background(Capsule().fill(selected ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: selected ? 1.5 : 1))
                                    }
                                    .buttonStyle(.plain)
                                    .disabled(!canEdit || alerts.alertSettingsSaving)
                                }
                            }
                        }
                        .padding(.top, 4)
                    }
                }

                if !settings.brokenFeeds.isEmpty {
                    TeamRowDivider()
                    VStack(alignment: .leading, spacing: 10) {
                        TeamNotice(
                            kind: .warning,
                            title: String(format: NBLocalization.text("Active feed outages (%d)"), settings.brokenFeeds.count),
                            text: nil
                        ) {
                            VStack(alignment: .leading, spacing: 8) {
                                ForEach(settings.brokenFeeds) { item in
                                    VStack(alignment: .leading, spacing: 3) {
                                        HStack(spacing: 6) {
                                            Text(verbatim: item.feedTitle)
                                                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                                .foregroundColor(TeamSheetLook.text)
                                            TeamAlertBadge(
                                                text: item.reason == "silent"
                                                    ? NBLocalization.text("Quiet")
                                                    : NBLocalization.text("Failing"),
                                                color: item.reason == "silent" ? TeamFolderLook.amber : TeamSheetLook.refusal
                                            )
                                        }
                                        TeamDetailLine(text: TeamAlertRules.brokenFeedSummary(item), color: TeamSheetLook.text)
                                        if !item.folders.isEmpty {
                                            TeamDetailLine(text: String(format: NBLocalization.text("In %@"), TeamReadStatus.listNames(item.folders)))
                                        }
                                    }
                                }
                            }
                        }
                    }
                    .padding(14)
                }

                if let error = alerts.alertSettingsError {
                    TeamRowDivider()
                    TeamErrorText(text: error)
                        .padding(14)
                }
            }
        }
        .accessibilityIdentifier("team-alert-settings-section")
    }
}

// MARK: - Keyword & Spike Alerts Section + Editor Sheet

struct TeamKeywordAlertsSectionView: View {
    @ObservedObject var alerts: TeamAlertsModel
    @ObservedObject var folders: TeamFoldersModel
    let channels: [TeamChannel]
    let team: TeamDialogTeam

    @State private var editingDraft: TeamKeywordAlertDraft?
    @State private var showingEditor = false
    @State private var deletingAlert: TeamKeywordAlert?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Keyword and spike alerts")) {
            if alerts.keywordAlertsLoading && alerts.keywordAlerts.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if alerts.keywordAlerts.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Watch team folders for matching keywords, regular expressions, or sudden story spikes."))
                    .padding(14)
            } else {
                ForEach(Array(alerts.keywordAlerts.enumerated()), id: \.element.id) { index, alert in
                    if index > 0 { TeamRowDivider() }
                    alertRow(alert)
                }
            }

            if let error = alerts.keywordAlertsError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }

            if team.isActive {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Add keyword alert"), style: .secondary) {
                        if folders.listing == nil { folders.loadListing() }
                        editingDraft = TeamKeywordAlertDraft()
                        showingEditor = true
                    }
                    .accessibilityIdentifier("team-keyword-alert-add")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-keyword-alerts-section")
        .sheet(isPresented: $showingEditor) {
            if let draft = editingDraft {
                TeamKeywordAlertEditorSheet(
                    initialDraft: draft,
                    alerts: alerts,
                    folders: folders,
                    channels: channels,
                    team: team
                )
            }
        }
        .alert(
            Text(verbatim: deletingAlert.map { String(format: NBLocalization.text("Remove %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingAlert != nil }, set: { if !$0 { deletingAlert = nil } }),
            presenting: deletingAlert
        ) { alert in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingAlert = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                alerts.deleteKeywordAlert(alertId: alert.id)
                deletingAlert = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Teammates and channels will stop receiving notifications from this alert."))
        }
    }

    private func alertRow(_ alert: TeamKeywordAlert) -> some View {
        let busy = alerts.keywordAlertBusyIds.contains(alert.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 8) {
                Text(verbatim: alert.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(alert.enabled ? TeamSheetLook.text : TeamSheetLook.detail)
                Spacer(minLength: 4)
                if team.isActive {
                    Toggle(isOn: Binding(
                        get: { alert.enabled },
                        set: { _ in alerts.toggleKeywordAlert(alert) }
                    )) { EmptyView() }
                    .labelsHidden()
                    .tint(TeamSheetLook.accent)
                    .disabled(busy)
                    .accessibilityLabel(Text(verbatim: alert.name))
                }
            }

            Text(verbatim: alert.isRegex ? "/\(alert.query)/" : "“\(alert.query)”")
                .font(.system(.footnote, design: .monospaced))
                .foregroundColor(TeamSheetLook.text)
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.background))

            TeamFlowLayout(spacing: 6) {
                TeamAlertBadge(
                    text: alert.enabled ? NBLocalization.text("Enabled") : NBLocalization.text("Paused"),
                    color: alert.enabled ? TeamNotifyMark.color(.good) : TeamSheetLook.detail
                )
                if alert.isSpike, let count = alert.spikeCount {
                    TeamAlertBadge(
                        text: String(format: NBLocalization.text("Spike %1$d / %2$dm"), count, alert.spikeWindowMinutes ?? 60),
                        color: TeamFolderLook.amber,
                        symbol: "chart.line.uptrend.xyaxis"
                    )
                }
                TeamAlertBadge(
                    text: alert.folderTitle ?? NBLocalization.text("All team folders"),
                    color: TeamSheetLook.detail,
                    symbol: "folder.fill"
                )
                if alert.activeSchedule != nil {
                    TeamAlertBadge(
                        text: NBLocalization.text("Scheduled"),
                        color: TeamSheetLook.accent,
                        symbol: "clock.fill"
                    )
                }
                if !alert.channelIds.isEmpty {
                    TeamAlertBadge(
                        text: String(format: NBLocalization.text("%d channels"), alert.channelIds.count),
                        color: TeamSheetLook.accent,
                        symbol: "paperplane.fill"
                    )
                }
            }

            TeamDetailLine(text: TeamAlertRules.keywordAlertSummary(alert))

            if team.isActive {
                HStack(spacing: 12) {
                    TeamButton(title: NBLocalization.text("Edit"), style: .plain, disabled: busy) {
                        if folders.listing == nil { folders.loadListing() }
                        editingDraft = TeamKeywordAlertDraft(alert: alert)
                        showingEditor = true
                    }
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingAlert = alert
                    }
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-keyword-alert-\(alert.id)")
    }
}

struct TeamKeywordAlertEditorSheet: View {
    @ObservedObject var alerts: TeamAlertsModel
    @ObservedObject var folders: TeamFoldersModel
    let channels: [TeamChannel]
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamKeywordAlertDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamKeywordAlertDraft, alerts: TeamAlertsModel, folders: TeamFoldersModel,
         channels: [TeamChannel], team: TeamDialogTeam) {
        self._draft = State(initialValue: initialDraft)
        self.alerts = alerts
        self.folders = folders
        self.channels = channels
        self.team = team
    }

    var body: some View {
        TeamAlertModalShell(
            title: draft.alertId == nil ? NBLocalization.text("New keyword alert") : NBLocalization.text("Edit keyword alert")
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    basicsGroup
                    spikeGroup
                    deliveryGroup
                    scheduleGroup

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }

                    if let alertId = draft.alertId {
                        TeamButton(title: NBLocalization.text("Delete alert"), style: .destructive, disabled: saving) {
                            saving = true
                            alerts.deleteKeywordAlert(alertId: alertId) { err in
                                saving = false
                                if let err {
                                    error = err
                                } else {
                                    dismiss()
                                }
                            }
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private var basicsGroup: some View {
        TeamGroup(title: NBLocalization.text("Match")) {
            TeamRow(title: NBLocalization.text("Name")) {
                TextField(NBLocalization.text("e.g. Breaking outage"), text: $draft.name)
                    .teamField()
                    .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Keyword or phrase")) {
                TextField(NBLocalization.text("Word, phrase, or regex"), text: $draft.query)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .disabled(saving)
                Toggle(isOn: $draft.isRegex) {
                    Text(NBLocalization.text("Regular expression (case-insensitive)"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Match in")) {
                TeamFlowLayout(spacing: 6) {
                    ForEach(TeamAlertRules.matchFields, id: \.self) { field in
                        let on = draft.matchFields.contains(field)
                        Button {
                            if on {
                                if draft.matchFields.count > 1 {
                                    draft.matchFields.removeAll { $0 == field }
                                }
                            } else {
                                draft.matchFields.append(field)
                            }
                        } label: {
                            HStack(spacing: 5) {
                                Text(verbatim: TeamAlertRules.matchFieldLabel(field))
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                    .foregroundColor(on ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            }
                            .padding(.horizontal, 11)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                            .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                        .disabled(saving)
                    }
                }
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Folder scope")) {
                let folderChoices = (folders.listing?.folders ?? []).compactMap { folder -> (id: Int, title: String)? in
                    guard let id = folder.folderId else { return nil }
                    let label = folder.isRoot || folder.title.isEmpty ? team.name : folder.title
                    return (id, label)
                }
                Picker(NBLocalization.text("Folder scope"), selection: $draft.folderId) {
                    Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                    ForEach(folderChoices, id: \.id) { folder in
                        Text(verbatim: folder.title).tag(Optional(folder.id))
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Status")) {
                Toggle(isOn: $draft.enabled) {
                    Text(NBLocalization.text("Alert enabled"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
        }
    }

    private var spikeGroup: some View {
        TeamGroup(title: NBLocalization.text("Spike detection")) {
            TeamRow(
                title: NBLocalization.text("Only alert on a burst of matching stories"),
                text: NBLocalization.text("Fire a single spike alert when matching stories hit the threshold within the rolling window.")
            ) {
                Toggle(isOn: $draft.spikeEnabled) {
                    Text(NBLocalization.text("Enable spike mode"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)

                if draft.spikeEnabled {
                    VStack(alignment: .leading, spacing: 10) {
                        Stepper(value: $draft.spikeCount, in: 2...500) {
                            Text(verbatim: String(format: NBLocalization.text("Threshold: %d stories"), draft.spikeCount))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                        }
                        .disabled(saving)

                        Stepper(value: $draft.spikeWindowMinutes, in: 5...1440, step: 5) {
                            Text(verbatim: String(format: NBLocalization.text("Window: %d minutes"), draft.spikeWindowMinutes))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                        }
                        .disabled(saving)

                        Stepper(value: $draft.spikeCooldownMinutes, in: 5...1440, step: 5) {
                            Text(verbatim: String(format: NBLocalization.text("Cooldown: %d minutes"), draft.spikeCooldownMinutes))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                        }
                        .disabled(saving)
                    }
                    .padding(.top, 4)
                }
            }
        }
    }

    private var deliveryGroup: some View {
        TeamGroup(title: NBLocalization.text("Delivery")) {
            TeamRow(title: NBLocalization.text("Teammates")) {
                Picker(NBLocalization.text("Teammates"), selection: $draft.audience) {
                    ForEach(TeamAlertRules.audiences, id: \.self) { audience in
                        Text(verbatim: TeamAlertRules.audienceLabel(audience)).tag(audience)
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)

                if draft.audience == "chosen" {
                    TeamFlowLayout(spacing: 6) {
                        ForEach(team.members) { member in
                            let on = draft.userIds.contains(member.userId)
                            TeamPersonChip(name: member.username, on: on, note: nil, disabled: saving) {
                                if on {
                                    draft.userIds.removeAll { $0 == member.userId }
                                } else {
                                    draft.userIds = (draft.userIds + [member.userId]).sorted()
                                }
                            }
                        }
                    }
                }

                if draft.audience != "none" {
                    TeamFlowLayout(spacing: 6) {
                        TeamRuleChannelChip(channel: "phone", on: draft.phone, disabled: saving) { draft.phone.toggle() }
                        TeamRuleChannelChip(channel: "browser", on: draft.browser, disabled: saving) { draft.browser.toggle() }
                        TeamRuleChannelChip(channel: "email", on: draft.email, disabled: saving) { draft.email.toggle() }
                    }
                    .padding(.top, 4)
                }
            }

            if !channels.isEmpty {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Also post to channels")) {
                    TeamFlowLayout(spacing: 6) {
                        ForEach(channels) { channel in
                            let on = draft.channelIds.contains(channel.channelId)
                            Button {
                                if on {
                                    draft.channelIds.removeAll { $0 == channel.channelId }
                                } else {
                                    draft.channelIds = (draft.channelIds + [channel.channelId]).sorted()
                                }
                            } label: {
                                HStack(spacing: 6) {
                                    Image(systemName: TeamAlertRules.channelKindSymbol(channel.kind))
                                        .font(.system(size: 12, weight: .semibold))
                                        .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.detail)
                                    Text(verbatim: channel.name)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamSheetLook.text)
                                    if channel.isCritical {
                                        Image(systemName: "bolt.fill")
                                            .font(.system(size: 10))
                                            .foregroundColor(TeamFolderLook.amber)
                                    }
                                    Image(systemName: on ? "checkmark.circle.fill" : "circle")
                                        .font(.system(size: 12))
                                        .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.separator)
                                }
                                .padding(.horizontal, 10)
                                .padding(.vertical, 6)
                                .background(Capsule().fill(on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
                                .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: on ? 1.5 : 1))
                            }
                            .buttonStyle(.plain)
                            .disabled(saving)
                        }
                    }
                }
            }
        }
    }

    private var scheduleGroup: some View {
        TeamGroup(title: NBLocalization.text("Active hours")) {
            TeamRow(
                title: NBLocalization.text("Schedule"),
                text: NBLocalization.text("Only deliver non-critical alerts during these hours.")
            ) {
                Toggle(isOn: $draft.activeScheduleEnabled) {
                    Text(NBLocalization.text("Restrict to active hours"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)

                if draft.activeScheduleEnabled {
                    VStack(alignment: .leading, spacing: 10) {
                        TeamFlowLayout(spacing: 6) {
                            ForEach(TeamAlertRules.dayEntries, id: \.bit) { day in
                                let on = (draft.activeDays & day.bit) != 0
                                Button {
                                    draft.activeDays ^= day.bit
                                } label: {
                                    Text(verbatim: day.short)
                                        .font(TeamSheetLook.font(on ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                                        .foregroundColor(on ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 5)
                                        .background(Capsule().fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .disabled(saving)
                                .accessibilityLabel(Text(verbatim: day.full))
                            }
                        }

                        HStack(spacing: 14) {
                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Start"))
                                DatePicker(
                                    NBLocalization.text("Start"),
                                    selection: Binding(
                                        get: { TeamAlertRules.minuteToDate(draft.activeStartMinute) },
                                        set: { draft.activeStartMinute = TeamAlertRules.dateToMinute($0) }
                                    ),
                                    displayedComponents: .hourAndMinute
                                )
                                .labelsHidden()
                                .disabled(saving)
                            }
                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("End"))
                                DatePicker(
                                    NBLocalization.text("End"),
                                    selection: Binding(
                                        get: { TeamAlertRules.minuteToDate(draft.activeEndMinute) },
                                        set: { draft.activeEndMinute = TeamAlertRules.dateToMinute($0) }
                                    ),
                                    displayedComponents: .hourAndMinute
                                )
                                .labelsHidden()
                                .disabled(saving)
                            }
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Time zone"))
                            Picker(NBLocalization.text("Time zone"), selection: $draft.activeTimezone) {
                                ForEach(TeamAlertRules.commonTimezones(including: draft.activeTimezone), id: \.self) { tz in
                                    Text(verbatim: tz).tag(tz)
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                    }
                    .padding(.top, 4)
                }
            }
        }
    }

    private func save() {
        if let validationError = TeamAlertRules.validateKeywordAlert(draft: draft) {
            error = validationError
            return
        }
        saving = true
        error = nil
        alerts.saveKeywordAlert(draft) { err in
            saving = false
            if let err {
                error = err
            } else {
                dismiss()
            }
        }
    }
}

// MARK: - Connect Provider Channel Sheet

struct TeamProviderChannelSheet: View {
    let kind: TeamAlertProviderKind
    @ObservedObject var model: TeamChannelsModel

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamAlertProviderDraft
    @State private var connecting = false
    @State private var error: String?

    init(kind: TeamAlertProviderKind, model: TeamChannelsModel) {
        self.kind = kind
        self.model = model
        self._draft = State(initialValue: TeamAlertProviderDraft(kind: kind))
    }

    var body: some View {
        let meta = TeamAlertRules.providerMetadata(kind)
        TeamAlertModalShell(title: String(format: NBLocalization.text("Connect %@"), meta.label)) {
            Button(connecting ? NBLocalization.text("Connecting...") : NBLocalization.text("Connect")) {
                connect()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(connecting)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    HStack(alignment: .top, spacing: 10) {
                        TeamChannelGlyph(kind: kind.rawValue)
                        VStack(alignment: .leading, spacing: 4) {
                            Text(verbatim: meta.label)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                                .foregroundColor(TeamSheetLook.text)
                            TeamDetailLine(text: meta.description)
                            if meta.isCritical {
                                TeamAlertBadge(
                                    text: NBLocalization.text("Bypasses quiet hours"),
                                    color: TeamFolderLook.amber,
                                    symbol: "bolt.fill"
                                )
                                .padding(.top, 2)
                            }
                        }
                    }

                    if let note = meta.verificationNote {
                        TeamNotice(kind: .info, title: nil, text: note)
                    }

                    TeamGroup(title: NBLocalization.text("Connection")) {
                        TeamRow(title: NBLocalization.text("Channel name")) {
                            TextField(meta.label, text: $draft.name)
                                .teamField()
                                .disabled(connecting)
                        }
                        TeamRowDivider()
                        providerFields
                    }

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 600, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    @ViewBuilder private var providerFields: some View {
        switch kind {
        case .discord:
            TeamRow(
                title: NBLocalization.text("Discord webhook URL"),
                text: NBLocalization.text("Create a webhook in Discord Channel Settings → Integrations → Webhooks.")
            ) {
                TextField("https://discord.com/api/webhooks/...", text: $draft.address)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.URL)
                    .disabled(connecting)
            }
        case .googleChat:
            TeamRow(
                title: NBLocalization.text("Google Chat webhook URL"),
                text: NBLocalization.text("Create an incoming webhook in your Google Chat space's Apps & integrations.")
            ) {
                TextField("https://chat.googleapis.com/v1/spaces/...", text: $draft.address)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.URL)
                    .disabled(connecting)
            }
        case .telegram:
            TeamRow(title: NBLocalization.text("Bot token")) {
                SecureField(NBLocalization.text("Token from @BotFather"), text: $draft.botToken)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .disabled(connecting)
            }
            TeamRowDivider()
            TeamRow(
                title: NBLocalization.text("Chat ID"),
                text: NBLocalization.text("Numeric group/channel ID (e.g. -100123456789) or public @channel_name.")
            ) {
                TextField(NBLocalization.text("-100123456789 or @channel"), text: $draft.chatId)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .disabled(connecting)
            }
        case .pagerduty:
            TeamRow(
                title: NBLocalization.text("Routing key"),
                text: NBLocalization.text("Events API v2 integration key from your PagerDuty service.")
            ) {
                SecureField(NBLocalization.text("Events v2 routing key"), text: $draft.routingKey)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .disabled(connecting)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Incident severity")) {
                Picker(NBLocalization.text("Incident severity"), selection: $draft.severity) {
                    ForEach(TeamAlertRules.pagerdutySeverities, id: \.self) { severity in
                        Text(verbatim: TeamAlertRules.severityLabel(severity)).tag(severity)
                    }
                }
                .pickerStyle(.segmented)
                .disabled(connecting)
            }
        case .opsgenie:
            TeamRow(
                title: NBLocalization.text("API key"),
                text: NBLocalization.text("GenieKey from an Opsgenie API integration.")
            ) {
                SecureField(NBLocalization.text("Opsgenie API key"), text: $draft.apiKey)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .disabled(connecting)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Region")) {
                Picker(NBLocalization.text("Region"), selection: $draft.region) {
                    ForEach(TeamAlertRules.opsgenieRegions, id: \.self) { region in
                        Text(verbatim: TeamAlertRules.regionLabel(region)).tag(region)
                    }
                }
                .pickerStyle(.segmented)
                .disabled(connecting)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Priority")) {
                Picker(NBLocalization.text("Priority"), selection: $draft.priority) {
                    ForEach(TeamAlertRules.opsgeniePriorities, id: \.self) { priority in
                        Text(verbatim: priority).tag(priority)
                    }
                }
                .pickerStyle(.segmented)
                .disabled(connecting)
            }
        case .emailList:
            TeamRow(title: NBLocalization.text("Email address")) {
                TextField(NBLocalization.text("alerts@example.com"), text: $draft.email)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.emailAddress)
                    .disabled(connecting)
            }
        }
    }

    private func connect() {
        if let err = TeamAlertRules.validateProvider(draft: draft) {
            error = err
            return
        }
        connecting = true
        error = nil
        model.connectProvider(draft) { err in
            connecting = false
            if let err {
                error = err
            } else {
                dismiss()
            }
        }
    }
}

// MARK: - Channel Delivery Log & Replay Sheet

struct TeamChannelDeliveriesSheet: View {
    let teamId: Int
    let channel: TeamChannel
    let canReplay: Bool
    @StateObject private var model: TeamChannelDeliveriesModel

    init(teamId: Int, channel: TeamChannel, requests: TeamRequesting, canReplay: Bool) {
        self.teamId = teamId
        self.channel = channel
        self.canReplay = canReplay
        self._model = StateObject(wrappedValue: TeamChannelDeliveriesModel(requests: requests))
    }

    var body: some View {
        TeamAlertModalShell(
            title: String(format: NBLocalization.text("Deliveries: %@"), channel.name),
            cancelTitle: NBLocalization.text("Done")
        ) {
            Button {
                model.load(teamId: teamId, channelId: channel.channelId)
            } label: {
                Image(systemName: "arrow.clockwise")
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(model.loading)
            .accessibilityLabel(Text(NBLocalization.text("Refresh delivery log")))
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if let status = model.replayStatus {
                        TeamNotice(kind: .info, title: nil, text: status)
                    }
                    if let error = model.error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }

                    if model.loading && model.deliveries.isEmpty {
                        ProgressView()
                            .frame(maxWidth: .infinity)
                            .padding(.top, 36)
                    } else if model.deliveries.isEmpty {
                        TeamDetailLine(text: NBLocalization.text("No deliveries logged yet. The last 50 deliveries from the past 14 days appear here."))
                            .padding(.top, 20)
                    } else {
                        TeamGroup(title: NBLocalization.text("Recent deliveries")) {
                            ForEach(Array(model.deliveries.enumerated()), id: \.element.id) { index, delivery in
                                if index > 0 { TeamRowDivider() }
                                deliveryRow(delivery)
                            }
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .task {
            model.load(teamId: teamId, channelId: channel.channelId)
        }
    }

    private func deliveryRow(_ delivery: TeamChannelDelivery) -> some View {
        let status = TeamAlertRules.deliveryStatus(delivery)
        let replaying = model.replayingIds.contains(delivery.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 6) {
                TeamNotifyMark(tone: status.tone, size: 15)
                Text(verbatim: status.label)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(status.tone == .bad ? TeamSheetLook.refusal : TeamSheetLook.text)
                TeamAlertBadge(text: TeamAlertRules.deliveryEventLabel(delivery.event), color: TeamSheetLook.detail)
                if let code = delivery.httpStatus {
                    TeamAlertBadge(text: String(format: NBLocalization.text("HTTP %d"), code), color: TeamSheetLook.detail)
                }
                if let ms = delivery.durationMs {
                    TeamAlertBadge(text: String(format: NBLocalization.text("%d ms"), ms), color: TeamSheetLook.detail)
                }
                Spacer(minLength: 4)
            }

            if !delivery.summary.isEmpty {
                Text(verbatim: delivery.summary)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack(spacing: 10) {
                if let at = delivery.at {
                    Text(verbatim: TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(at))))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                }
                if delivery.attempt > 1 {
                    Text(verbatim: String(format: NBLocalization.text("Attempt %d"), delivery.attempt))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                }
                Spacer()
                if delivery.canReplay && canReplay {
                    TeamButton(
                        title: replaying ? NBLocalization.text("Replaying...") : NBLocalization.text("Replay"),
                        style: .secondary,
                        disabled: replaying
                    ) {
                        model.replay(teamId: teamId, channelId: channel.channelId, deliveryId: delivery.id)
                    }
                    .accessibilityIdentifier("team-channel-delivery-replay-\(delivery.id)")
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-channel-delivery-\(delivery.id)")
    }
}
