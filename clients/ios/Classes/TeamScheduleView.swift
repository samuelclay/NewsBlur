//
//  TeamScheduleView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamScheduleView.swift: SwiftUI screens for Coverage and schedules on iOS and macOS (Step 18 I1–I3):
/// folder schedule editor (Days grid + date overrides + Rotation + "Hand it on"), Time off sheet with per-folder
/// covers, Coverage 12-week first-read trend chart, Handoff note composer & history sheet, and the
/// "Schedules and alerts" + "Weekly coverage report" blocks in Notifications.

// MARK: - Folder Schedule Section (I1)

struct TeamFolderScheduleSection: View {
    let teamId: Int
    let folder: TeamListedFolder
    let listing: TeamFolderListing
    let editable: Bool
    let viewerId: Int?
    let onChanged: () -> Void

    @Environment(\.horizontalSizeClass) private var sizeClass
    @State private var mode: String = "none"
    @State private var timezone: String = TimeZone.current.identifier
    @State private var shifts: [TeamShift] = []
    @State private var turnDays: Int = 7
    @State private var turnMinute: Int = 540
    @State private var turnAnchorDate: Date = Date()
    @State private var turnOrder: [Int] = []
    @State private var perTurn: Int = 1

    // Weekly shift composer state
    @State private var newUserId: Int = 0
    @State private var newDays: Int = 31
    @State private var newStartMinute: Int = 540
    @State private var newEndMinute: Int = 1020

    // Dated override composer state (Q2)
    @State private var overrideDate: Date = Date()
    @State private var overrideUserId: Int = 0
    @State private var overrideStartMinute: Int = 540
    @State private var overrideEndMinute: Int = 1020

    @State private var saving: Bool = false
    @State private var error: String?
    @State private var initializedFolderKey: String = ""

    private var viewers: [TeamListingMember] {
        listing.members.filter { TeamFolderRules.sees(folder.effectiveAudience, $0.userId) }
    }

    private func syncFromFolder() {
        initializedFolderKey = folder.key
        if let sched = folder.schedule {
            mode = sched.kind
            timezone = sched.timezone
            shifts = sched.shifts
            turnDays = sched.turnDays
            turnMinute = sched.turnMinute
            turnAnchorDate = sched.turnAnchor.flatMap(TeamScheduleRules.dateFromISO) ?? Date()
            turnOrder = sched.turnOrder.isEmpty ? folder.assignees : sched.turnOrder
            perTurn = sched.perTurn
        } else {
            mode = "none"
            timezone = TimeZone.current.identifier
            shifts = []
            turnDays = 7
            turnMinute = 540
            turnAnchorDate = Date()
            turnOrder = folder.assignees
            perTurn = 1
        }
        let firstViewer = viewers.first?.userId ?? 0
        newUserId = firstViewer
        overrideUserId = firstViewer
    }

    var body: some View {
        let memberName: (Int) -> String? = { uid in listing.member(uid)?.username }
        let duty = TeamScheduleRules.dutyStatus(
            onDuty: folder.onDuty, fallback: folder.scheduleFallback,
            nextChange: folder.nextChange, nextOnDuty: folder.nextOnDuty,
            isRotation: folder.schedule?.kind == "rotation",
            memberName: memberName, viewerId: viewerId
        )
        let inheritedFrom: TeamListedFolder? = {
            guard folder.schedule == nil, let fid = folder.scheduleFolderId, fid != folder.folderId else { return nil }
            return listing.folder(fid)
        }()

        TeamGroup(title: NBLocalization.text("Schedule")) {
            VStack(alignment: .leading, spacing: 12) {
                if let duty {
                    HStack(spacing: 8) {
                        Image(systemName: "clock.fill")
                            .foregroundColor(duty.fallback ? TeamFolderLook.amber : TeamSheetLook.accent)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: duty.primary)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                .foregroundColor(duty.fallback ? TeamFolderLook.amber : TeamSheetLook.text)
                            if let nextLine = duty.nextLine {
                                Text(verbatim: nextLine)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                            }
                        }
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(
                        duty.fallback ? TeamFolderLook.amber.opacity(0.12) : TeamSheetLook.accent.opacity(0.10)
                    ))
                }

                if let parent = inheritedFrom {
                    Text(verbatim: String(format: NBLocalization.text("Using the schedule from %@. Set one here to override it."), parent.title))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                }

                Picker(NBLocalization.text("Schedule"), selection: $mode) {
                    Text(verbatim: NBLocalization.text("None")).tag("none")
                    Text(verbatim: NBLocalization.text("Timetable")).tag("timetable")
                    Text(verbatim: NBLocalization.text("Rotation")).tag("rotation")
                }
                .pickerStyle(.segmented)
                .disabled(!editable || saving)

                if mode == "timetable" {
                    timetableContent(memberName: memberName)
                } else if mode == "rotation" {
                    rotationContent(memberName: memberName, duty: duty)
                } else if editable, folder.schedule != nil {
                    TeamButton(title: saving ? NBLocalization.text("Removing...") : NBLocalization.text("Remove schedule"), style: .destructive) {
                        removeSchedule()
                    }
                    .disabled(saving)
                }

                TeamErrorText(text: error)
            }
            .padding(12)
        }
        .onAppear {
            if initializedFolderKey != folder.key { syncFromFolder() }
        }
        .onChange(of: folder.key) { _ in syncFromFolder() }
        .onChange(of: folder.schedule) { _ in syncFromFolder() }
    }

    @ViewBuilder
    private func timetableContent(memberName: @escaping (Int) -> String?) -> some View {
        let localTz = TimeZone.current.identifier
        let tzChoices = TeamScheduleRules.timezoneChoices(current: timezone, local: localTz)
        let grid = TeamScheduleRules.buildWeekGrid(
            shifts: shifts, memberName: memberName, scheduleTimezone: timezone, viewerTimezone: localTz
        )

        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(verbatim: NBLocalization.text("Timezone"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                Picker(NBLocalization.text("Timezone"), selection: $timezone) {
                    ForEach(tzChoices, id: \.self) { tz in
                        Text(verbatim: tz).tag(tz)
                    }
                }
                .pickerStyle(.menu)
                .disabled(!editable || saving)
            }

            if timezone != localTz {
                Text(verbatim: String(format: NBLocalization.text("This schedule uses %1$@. Your local time is %2$@."), timezone, localTz))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            }

            // Days grid (regular width = 24h horizontal bars; compact phone = clean day list)
            VStack(alignment: .leading, spacing: 6) {
                if sizeClass == .regular {
                    HStack(spacing: 8) {
                        Spacer().frame(width: 34)
                        HStack {
                            Text(verbatim: TeamScheduleRules.formatMinute(0))
                            Spacer()
                            Text(verbatim: TeamScheduleRules.formatMinute(360))
                            Spacer()
                            Text(verbatim: TeamScheduleRules.formatMinute(720))
                            Spacer()
                            Text(verbatim: TeamScheduleRules.formatMinute(1080))
                            Spacer()
                        }
                        .font(.system(size: 10, design: .monospaced))
                        .foregroundColor(TeamSheetLook.detail)
                    }
                }
                ForEach(grid.rows) { row in
                    if sizeClass == .regular {
                        HStack(alignment: .center, spacing: 8) {
                            Text(verbatim: row.dayName)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                                .frame(width: 34, alignment: .leading)
                            GeometryReader { geo in
                                ZStack(alignment: .topLeading) {
                                    RoundedRectangle(cornerRadius: 6)
                                        .fill(TeamSheetLook.separator.opacity(0.28))
                                    ForEach(row.segments) { seg in
                                        let x = geo.size.width * seg.startFraction
                                        let w = max(24, geo.size.width * seg.widthFraction)
                                        Button {
                                            if editable { removeShift(at: seg.shiftIndex) }
                                        } label: {
                                            HStack(spacing: 3) {
                                                Text(verbatim: seg.username)
                                                    .lineLimit(1)
                                                if editable {
                                                    Image(systemName: "xmark")
                                                        .font(.system(size: 9, weight: .bold))
                                                }
                                            }
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                            .foregroundColor(.white)
                                            .padding(.horizontal, 6)
                                            .frame(width: w, height: 22, alignment: .leading)
                                            .background(RoundedRectangle(cornerRadius: 5).fill(Color(TeamFeedListLook.faceColor(for: seg.username))))
                                        }
                                        .buttonStyle(.plain)
                                        .disabled(!editable || saving)
                                        .offset(x: x, y: CGFloat(seg.lane) * 24 + 2)
                                    }
                                }
                            }
                            .frame(height: CGFloat(max(28, row.lanes * 24 + 4)))
                        }
                    } else {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(verbatim: row.dayName)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                            if row.segments.isEmpty {
                                Text(verbatim: NBLocalization.text("Gap — falls back to assigned"))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                            } else {
                                ForEach(row.segments) { seg in
                                    HStack(spacing: 6) {
                                        Circle()
                                            .fill(Color(TeamFeedListLook.faceColor(for: seg.username)))
                                            .frame(width: 8, height: 8)
                                        Text(verbatim: seg.username)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                            .foregroundColor(TeamSheetLook.text)
                                        Text(verbatim: seg.label)
                                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                            .foregroundColor(TeamSheetLook.detail)
                                        if let localNote = seg.localNote {
                                            Text(verbatim: "(\(localNote))")
                                                .font(TeamSheetLook.font("WhitneySSm-Book", 11, .caption2))
                                                .foregroundColor(TeamSheetLook.detail)
                                        }
                                        Spacer()
                                        if editable {
                                            Button { removeShift(at: seg.shiftIndex) } label: {
                                                Image(systemName: "trash").font(.system(size: 12))
                                                    .foregroundColor(TeamSheetLook.detail)
                                            }
                                            .buttonStyle(.plain)
                                            .disabled(saving)
                                        }
                                    }
                                }
                            }
                        }
                        .padding(.vertical, 3)
                    }
                }
            }
            .padding(10)
            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))

            Text(verbatim: grid.gapHours > 0
                 ? String(format: NBLocalization.text("%.1f hours a week uncovered — during gaps, notifications fall back to assigned teammates."), grid.gapHours)
                 : NBLocalization.text("All 168 hours of the week are covered."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)

            if editable, !viewers.isEmpty {
                Divider()
                Text(verbatim: NBLocalization.text("Add weekly shift"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(TeamSheetLook.text)
                HStack(spacing: 8) {
                    Picker(NBLocalization.text("Teammate"), selection: $newUserId) {
                        ForEach(viewers) { m in Text(verbatim: m.username).tag(m.userId) }
                    }
                    .pickerStyle(.menu)
                    minutePicker(label: NBLocalization.text("Start"), minute: $newStartMinute)
                    Text(verbatim: "–").foregroundColor(TeamSheetLook.detail)
                    minutePicker(label: NBLocalization.text("End"), minute: $newEndMinute)
                }
                HStack(spacing: 6) {
                    ForEach(0..<7, id: \.self) { idx in
                        let bit = TeamScheduleRules.dayBits[idx]
                        let on = (newDays & bit) != 0
                        Button {
                            newDays ^= bit
                        } label: {
                            Text(verbatim: TeamScheduleRules.dayInitials[idx])
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .frame(width: 28, height: 28)
                                .foregroundColor(on ? .white : TeamSheetLook.detail)
                                .background(RoundedRectangle(cornerRadius: 6).fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                                .overlay(RoundedRectangle(cornerRadius: 6).stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(Text(verbatim: TeamScheduleRules.dayShortNames[idx]))
                    }
                    Spacer()
                    TeamButton(title: NBLocalization.text("Add"), style: .secondary) {
                        guard newUserId > 0, newDays > 0 else {
                            error = NBLocalization.text("Pick a teammate and at least one day.")
                            return
                        }
                        error = nil
                        shifts.append(TeamShift(userId: newUserId, days: newDays, date: nil,
                                                startMinute: newStartMinute, endMinute: newEndMinute))
                    }
                }

                Divider()
                Text(verbatim: NBLocalization.text("Date overrides"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(TeamSheetLook.text)
                Text(verbatim: NBLocalization.text("A dated shift replaces that day's weekly shifts (useful for holidays or one-off swaps)."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                ForEach(grid.overrides) { ov in
                    HStack(spacing: 8) {
                        Text(verbatim: TeamScheduleRules.formatISODate(ov.date))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        Text(verbatim: ov.username)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        Text(verbatim: ov.label)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        Spacer()
                        Button(NBLocalization.text("Remove")) { removeShift(at: ov.shiftIndex) }
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.refusal)
                            .buttonStyle(.plain)
                    }
                    .padding(6)
                    .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.accent.opacity(0.08)))
                }
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 8) {
                        DatePicker(NBLocalization.text("Date"), selection: $overrideDate, displayedComponents: .date)
                            .labelsHidden()
                        Picker(NBLocalization.text("Teammate"), selection: $overrideUserId) {
                            ForEach(viewers) { m in Text(verbatim: m.username).tag(m.userId) }
                        }
                        .pickerStyle(.menu)
                    }
                    HStack(spacing: 8) {
                        minutePicker(label: NBLocalization.text("Start"), minute: $overrideStartMinute)
                        Text(verbatim: "–").foregroundColor(TeamSheetLook.detail)
                        minutePicker(label: NBLocalization.text("End"), minute: $overrideEndMinute)
                        Spacer()
                        TeamButton(title: NBLocalization.text("Add override"), style: .secondary) {
                            guard overrideUserId > 0 else { return }
                            error = nil
                            let iso = TeamScheduleRules.todayISOLocal(overrideDate)
                            shifts.append(TeamShift(userId: overrideUserId, days: 0, date: iso,
                                                    startMinute: overrideStartMinute, endMinute: overrideEndMinute))
                        }
                    }
                }

                HStack(spacing: 12) {
                    TeamButton(title: saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save timetable"), style: .primary) {
                        saveCurrentSchedule()
                    }
                    .disabled(saving)
                    if folder.schedule != nil {
                        TeamButton(title: NBLocalization.text("Remove schedule"), style: .plain) {
                            removeSchedule()
                        }
                        .disabled(saving)
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func rotationContent(memberName: @escaping (Int) -> String?, duty: TeamDutyStatus?) -> some View {
        let tzChoices = TeamScheduleRules.timezoneChoices(current: timezone)
        let eligible = viewers.filter { folder.assignees.isEmpty || folder.assignees.contains($0.userId) }
        let unadded = eligible.filter { !turnOrder.contains($0.userId) }
        let canHandOn = folder.schedule?.kind == "rotation" && (editable || duty?.viewerOnDuty == true)

        VStack(alignment: .leading, spacing: 10) {
            if let sched = folder.schedule, sched.kind == "rotation",
               let ovUser = sched.turnOverrideUserId, let until = sched.turnOverrideUntil,
               until > Int(Date().timeIntervalSince1970) {
                let name = memberName(ovUser) ?? NBLocalization.text("a teammate")
                Text(verbatim: String(format: NBLocalization.text("Handed on to %@ until the next regular turn."), name))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                    .foregroundColor(TeamSheetLook.accent)
                    .padding(8)
                    .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.accent.opacity(0.10)))
            }

            Stepper(value: $turnDays, in: 1...30) {
                Text(verbatim: turnDays == 1
                     ? NBLocalization.text("Changes every 1 day")
                     : String(format: NBLocalization.text("Changes every %d days"), turnDays))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
            }
            .disabled(!editable || saving)

            HStack {
                Text(verbatim: NBLocalization.text("Changes at"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                Spacer()
                minutePicker(label: NBLocalization.text("Time"), minute: $turnMinute)
                    .disabled(!editable || saving)
            }

            HStack {
                Text(verbatim: NBLocalization.text("Starting"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                Spacer()
                DatePicker(NBLocalization.text("Starting"), selection: $turnAnchorDate, displayedComponents: .date)
                    .labelsHidden()
                    .disabled(!editable || saving)
            }

            Stepper(value: $perTurn, in: 1...4) {
                Text(verbatim: String(format: NBLocalization.text("On duty at once: %d"), perTurn))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
            }
            .disabled(!editable || saving)

            HStack {
                Text(verbatim: NBLocalization.text("Timezone"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                Spacer()
                Picker(NBLocalization.text("Timezone"), selection: $timezone) {
                    ForEach(tzChoices, id: \.self) { tz in Text(verbatim: tz).tag(tz) }
                }
                .pickerStyle(.menu)
                .disabled(!editable || saving)
            }

            Divider()
            Text(verbatim: NBLocalization.text("Rotation order"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
            if turnOrder.isEmpty {
                Text(verbatim: NBLocalization.text("Add at least one teammate to the rotation."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            } else {
                ForEach(Array(turnOrder.enumerated()), id: \.element) { idx, uid in
                    HStack(spacing: 8) {
                        Text(verbatim: "\(idx + 1).")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        Text(verbatim: memberName(uid) ?? NBLocalization.text("Former teammate"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        Spacer()
                        if editable {
                            Button {
                                if idx > 0 { turnOrder.swapAt(idx, idx - 1) }
                            } label: { Image(systemName: "arrow.up") }
                                .buttonStyle(.plain)
                                .disabled(idx == 0 || saving)
                            Button {
                                if idx < turnOrder.count - 1 { turnOrder.swapAt(idx, idx + 1) }
                            } label: { Image(systemName: "arrow.down") }
                                .buttonStyle(.plain)
                                .disabled(idx == turnOrder.count - 1 || saving)
                            Button {
                                turnOrder.remove(at: idx)
                            } label: { Image(systemName: "xmark.circle.fill").foregroundColor(TeamSheetLook.detail) }
                                .buttonStyle(.plain)
                                .disabled(saving)
                        }
                    }
                    .padding(6)
                    .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.background))
                }
            }

            if editable, !unadded.isEmpty {
                TeamFlowLayout {
                    ForEach(unadded) { m in
                        TeamButton(title: "+ \(m.username)", style: .secondary) {
                            turnOrder.append(m.userId)
                        }
                    }
                }
            }

            HStack(spacing: 12) {
                if editable {
                    TeamButton(title: saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save rotation"), style: .primary) {
                        saveCurrentSchedule()
                    }
                    .disabled(saving)
                }
                if canHandOn {
                    TeamButton(title: NBLocalization.text("Hand it on"), style: .secondary) {
                        handOnRotation()
                    }
                    .disabled(saving)
                }
                if editable, folder.schedule != nil {
                    TeamButton(title: NBLocalization.text("Remove schedule"), style: .plain) {
                        removeSchedule()
                    }
                    .disabled(saving)
                }
            }
        }
    }

    private func minutePicker(label: String, minute: Binding<Int>) -> some View {
        let slots = stride(from: 0, to: 1440, by: 30).map { $0 }
        return Picker(label, selection: minute) {
            ForEach(slots, id: \.self) { m in
                Text(verbatim: TeamScheduleRules.formatMinute(m)).tag(m)
            }
        }
        .pickerStyle(.menu)
    }

    private func removeShift(at index: Int) {
        guard shifts.indices.contains(index) else { return }
        shifts.remove(at: index)
    }

    private func saveCurrentSchedule() {
        saving = true
        error = nil
        let sched = TeamSchedule(
            kind: mode, timezone: timezone, shifts: shifts,
            turnDays: turnDays, turnMinute: turnMinute,
            turnAnchor: TeamScheduleRules.todayISOLocal(turnAnchorDate),
            turnOrder: turnOrder, perTurn: perTurn
        )
        TeamScheduleActions.saveSchedule(teamId: teamId, folderId: folder.folderId, schedule: sched) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                onChanged()
            }
        }
    }

    private func removeSchedule() {
        saving = true
        error = nil
        TeamScheduleActions.deleteSchedule(teamId: teamId, folderId: folder.folderId) { err in
            saving = false
            if let err {
                error = err
            } else {
                mode = "none"
                shifts = []
                onChanged()
            }
        }
    }

    private func handOnRotation() {
        saving = true
        error = nil
        TeamScheduleActions.handOnRotation(teamId: teamId, folderId: folder.folderId) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                onChanged()
            }
        }
    }
}

// MARK: - Time off Pill & Sheet (I2)

struct TeamTimeOffPill: View {
    let entry: TeamTimeOff

    var body: some View {
        Label {
            Text(verbatim: TeamScheduleRules.timeOffBadgeText(entry))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
        } icon: {
            Image(systemName: "clock.fill").font(.system(size: 10))
        }
        .foregroundColor(entry.active ? TeamFolderLook.amber : TeamSheetLook.detail)
        .padding(.horizontal, 7)
        .padding(.vertical, 2)
        .background(Capsule().fill(entry.active ? TeamFolderLook.amber.opacity(0.14) : TeamSheetLook.separator.opacity(0.35)))
    }
}

struct TeamTimeOffSheetView: View {
    let team: TeamDialogTeam
    let member: TeamDialogMember
    let existing: TeamTimeOff?
    @ObservedObject var folders: TeamFoldersModel
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var startDate: Date = Date()
    @State private var hasEndDate: Bool = true
    @State private var endDate: Date = Date().addingTimeInterval(3 * 86400)
    @State private var covers: [Int: Int] = [:]
    @State private var saving: Bool = false
    @State private var error: String?

    private var relevantFolders: [TeamListedFolder] {
        (folders.listing?.folders ?? []).filter { f in
            guard f.folderId != nil else { return false }
            if f.assignees.contains(member.userId) { return true }
            if let sched = f.schedule {
                if sched.shifts.contains(where: { $0.userId == member.userId }) { return true }
                if sched.turnOrder.contains(member.userId) { return true }
            }
            return false
        }
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text(verbatim: NBLocalization.text("While on Time off, all team notifications and team notices pause. Personal notifications stay on."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                    DatePicker(NBLocalization.text("Starts"), selection: $startDate, displayedComponents: .date)
                    Toggle(NBLocalization.text("Set an end date"), isOn: $hasEndDate)
                    if hasEndDate {
                        DatePicker(NBLocalization.text("Ends"), selection: $endDate, in: startDate..., displayedComponents: .date)
                    } else {
                        Text(verbatim: NBLocalization.text("Stays active until you end it."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                }

                if folders.listing == nil {
                    Section(header: Text(verbatim: NBLocalization.text("Who covers each folder?"))) {
                        if let listingError = folders.listingError {
                            TeamErrorText(text: listingError)
                            TeamButton(title: NBLocalization.text("Try again"), style: .secondary) {
                                folders.loadListing()
                            }
                        } else {
                            HStack {
                                Spacer()
                                ProgressView()
                                Spacer()
                            }
                        }
                    }
                } else if !relevantFolders.isEmpty {
                    Section(header: Text(verbatim: NBLocalization.text("Who covers each folder?"))) {
                        ForEach(relevantFolders) { f in
                            if let fid = f.folderId {
                                let eligible = team.members.filter {
                                    $0.userId != member.userId && TeamFolderRules.sees(f.effectiveAudience, $0.userId)
                                }
                                Picker(f.title, selection: Binding(
                                    get: { covers[fid] ?? 0 },
                                    set: { val in
                                        if val == 0 { covers.removeValue(forKey: fid) } else { covers[fid] = val }
                                    }
                                )) {
                                    Text(verbatim: NBLocalization.text("No cover")).tag(0)
                                    ForEach(eligible) { m in
                                        Text(verbatim: m.username).tag(m.userId)
                                    }
                                }
                            }
                        }
                    }
                }

                if let error {
                    Section {
                        TeamErrorText(text: error)
                    }
                }

                if let existing {
                    Section {
                        Button(role: .destructive) {
                            endTimeOff(existing)
                        } label: {
                            Text(verbatim: existing.active ? NBLocalization.text("End Time off now") : NBLocalization.text("Cancel Time off"))
                        }
                        .disabled(saving)
                    }
                }
            }
            .navigationTitle(Text(verbatim: String(format: NBLocalization.text("Time off — %@"), member.username)))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Cancel")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                        saveTimeOff()
                    }
                    .disabled(saving)
                }
            }
        }
        .onAppear {
            if folders.listing == nil {
                folders.loadListing()
            }
            if let existing {
                startDate = TeamScheduleRules.dateFromISO(existing.starts) ?? Date()
                if let ends = existing.ends, let d = TeamScheduleRules.dateFromISO(ends) {
                    hasEndDate = true
                    endDate = d
                } else {
                    hasEndDate = false
                }
                covers = existing.covers
            }
        }
    }

    private func saveTimeOff() {
        saving = true
        error = nil
        let starts = TeamScheduleRules.todayISOLocal(startDate)
        let ends = hasEndDate ? TeamScheduleRules.todayISOLocal(endDate) : nil
        TeamScheduleActions.saveTimeOff(
            teamId: team.id, userId: member.userId, starts: starts, ends: ends,
            covers: covers, timeOffId: existing?.id
        ) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                onSaved()
                dismiss()
            }
        }
    }

    private func endTimeOff(_ entry: TeamTimeOff) {
        saving = true
        error = nil
        TeamScheduleActions.endTimeOff(teamId: team.id, userId: member.userId, timeOffId: entry.id) { err in
            saving = false
            if let err {
                error = err
            } else {
                onSaved()
                dismiss()
            }
        }
    }
}

// MARK: - Coverage 12-week Trend (I2)

struct TeamCoverageTrendView: View {
    let teamId: Int
    let folderId: Int

    @State private var weeks: [TeamTrendWeek]?
    @State private var loading: Bool = true
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: NBLocalization.text("Time to first read (last 12 weeks)"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                .foregroundColor(TeamSheetLook.text)
            if loading {
                ProgressView()
            } else if let error {
                TeamErrorText(text: error)
            } else {
                let bars = TeamScheduleRules.trendBars(weeks ?? [])
                if bars.isEmpty {
                    Text(verbatim: NBLocalization.text("Not enough counted days yet for a trend."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                } else {
                    HStack(alignment: .bottom, spacing: 4) {
                        ForEach(bars) { bar in
                            VStack(spacing: 3) {
                                Text(verbatim: bar.medianText)
                                    .font(.system(size: 9))
                                    .foregroundColor(TeamSheetLook.detail)
                                    .lineLimit(1)
                                    .minimumScaleFactor(0.7)
                                ZStack(alignment: .bottom) {
                                    Color.clear.frame(height: 44)
                                    RoundedRectangle(cornerRadius: 3)
                                        .fill(bar.heightFraction == 0
                                              ? TeamSheetLook.separator
                                              : (bar.slow ? TeamFolderLook.amber : TeamSheetLook.accent))
                                        .frame(height: max(3, 44 * bar.heightFraction))
                                }
                                Text(verbatim: bar.label)
                                    .font(.system(size: 8))
                                    .foregroundColor(TeamSheetLook.detail)
                                    .lineLimit(1)
                            }
                            .frame(maxWidth: .infinity)
                        }
                    }
                }
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
        .task(id: folderId) {
            loading = true
            error = nil
            TeamScheduleActions.fetchCoverageTrend(teamId: teamId, folderId: folderId) { fetched, err in
                loading = false
                if let err {
                    error = err
                } else {
                    weeks = fetched
                }
            }
        }
    }
}

// MARK: - Handoff Composer & History Sheet (I3)

struct TeamHandoffSheetView: View {
    let teamId: Int
    let folderId: Int
    let folderTitle: String

    @Environment(\.dismiss) private var dismiss
    @State private var draftText: String = ""
    @State private var notes: [TeamHandoffNote] = []
    @State private var loading: Bool = true
    @State private var saving: Bool = false
    @State private var error: String?

    var body: some View {
        NavigationStack {
            List {
                Section(header: Text(verbatim: NBLocalization.text("Leave a handoff note"))) {
                    TextEditor(text: $draftText)
                        .frame(minHeight: 72)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .body))
                    TeamErrorText(text: error)
                    Button {
                        postHandoff()
                    } label: {
                        Text(verbatim: saving ? NBLocalization.text("Posting...") : NBLocalization.text("Post handoff"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    }
                    .disabled(saving || draftText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }

                Section(header: Text(verbatim: NBLocalization.text("Recent handoff notes"))) {
                    if loading {
                        ProgressView()
                    } else if notes.isEmpty {
                        Text(verbatim: NBLocalization.text("No handoff notes yet."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.detail)
                    } else {
                        ForEach(notes) { note in
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text(verbatim: note.author ?? NBLocalization.text("Former teammate"))
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                    if TeamScheduleRules.isHandoffPinned(note) {
                                        Text(verbatim: NBLocalization.text("Pinned"))
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 10, .caption2))
                                            .foregroundColor(TeamSheetLook.accent)
                                            .padding(.horizontal, 5)
                                            .padding(.vertical, 1)
                                            .background(Capsule().fill(TeamSheetLook.accent.opacity(0.12)))
                                    }
                                    Spacer()
                                    Text(verbatim: TeamReadStatus.relativeTime(max(0, Int(Date().timeIntervalSince1970) - note.createdAt)))
                                        .font(TeamSheetLook.font("WhitneySSm-Book", 11, .caption2))
                                        .foregroundColor(TeamSheetLook.detail)
                                }
                                Text(verbatim: note.text)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                if note.canDelete {
                                    Button(role: .destructive) {
                                        deleteNote(note)
                                    } label: {
                                        Text(verbatim: NBLocalization.text("Delete"))
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                            .padding(.vertical, 3)
                        }
                    }
                }
            }
            .navigationTitle(Text(verbatim: String(format: NBLocalization.text("Handoff — %@"), folderTitle)))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                }
            }
        }
        .task { loadHistory() }
    }

    private func loadHistory() {
        loading = true
        TeamScheduleActions.fetchHandoffs(teamId: teamId, folderId: folderId) { list, _, err in
            loading = false
            if let err { error = err } else { notes = list }
        }
    }

    private func postHandoff() {
        let trimmed = draftText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        saving = true
        error = nil
        TeamScheduleActions.addHandoff(teamId: teamId, folderId: folderId, text: trimmed) { note, err in
            saving = false
            if let err {
                error = err
            } else {
                draftText = ""
                if let note { notes.insert(note, at: 0) }
            }
        }
    }

    private func deleteNote(_ note: TeamHandoffNote) {
        TeamScheduleActions.deleteHandoff(teamId: teamId, noteId: note.id) { err in
            if let err {
                error = err
            } else {
                notes.removeAll { $0.id == note.id }
            }
        }
    }
}

// MARK: - Schedules & alerts + Weekly coverage report in Notifications (I3, Q11/Q12/Q14)

struct TeamScheduleNoticeChoicesBlock: View {
    @State private var choices = TeamScheduleNoticeChoices.allOn
    @State private var saving = false
    @State private var saved = false
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(verbatim: NBLocalization.text("Schedules and alerts"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                if saving {
                    Text(verbatim: NBLocalization.text("Saving...")).font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                } else if saved {
                    Text(verbatim: NBLocalization.text("Saved")).font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.accent)
                }
                Toggle(isOn: Binding(
                    get: { choices.anyOn },
                    set: { on in
                        let next = on ? TeamScheduleNoticeChoices.allOn : TeamScheduleNoticeChoices(phone: false, browser: false, email: false)
                        save(next)
                    }
                )) { EmptyView() }
                    .labelsHidden()
                    .tint(TeamSheetLook.accent)
            }
            Text(verbatim: NBLocalization.text("Covering for a teammate on Time off, your turn on a rotation, handoff notes, unread escalations, and folders that go unread."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                .foregroundColor(TeamSheetLook.detail)
            HStack(spacing: 8) {
                channelChip("phone", NBLocalization.text("Phone"), on: choices.phone)
                channelChip("browser", NBLocalization.text("Browser"), on: choices.browser)
                channelChip("email", NBLocalization.text("Email"), on: choices.email)
            }
            TeamErrorText(text: error)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .task {
            TeamStoryActions.request(path: "/team/notices/choices", post: false) { dict, _ in
                if let raw = dict?["schedule_choices"] {
                    choices = TeamScheduleNoticeChoices(json: raw)
                }
            }
        }
    }

    private func channelChip(_ channel: String, _ title: String, on: Bool) -> some View {
        Button {
            var next = choices
            if channel == "phone" { next.phone.toggle() }
            else if channel == "browser" { next.browser.toggle() }
            else { next.email.toggle() }
            save(next)
        } label: {
            Label(title, systemImage: TeamNotifyChannelSymbol.of(channel))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                .foregroundColor(on ? TeamSheetLook.text : TeamSheetLook.detail)
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(Capsule().fill(on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
                .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: on ? 1.5 : 1))
        }
        .buttonStyle(.plain)
        .disabled(saving)
    }

    private func save(_ next: TeamScheduleNoticeChoices) {
        let prev = choices
        choices = next
        saving = true
        saved = false
        error = nil
        TeamScheduleActions.saveScheduleNoticeChoices(next) { updated, err in
            saving = false
            if let err {
                choices = prev
                error = err
            } else {
                if let updated { choices = updated }
                saved = true
            }
        }
    }
}

struct TeamCoverageReportBlock: View {
    @State private var enabled: Bool = TeamFeedList.shared.isManagerOrOwner
    @State private var saving = false
    @State private var saved = false
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(verbatim: NBLocalization.text("Weekly coverage report"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                if saving {
                    Text(verbatim: NBLocalization.text("Saving...")).font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                } else if saved {
                    Text(verbatim: NBLocalization.text("Saved")).font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.accent)
                }
                Toggle(isOn: Binding(
                    get: { enabled },
                    set: { toggle($0) }
                )) { EmptyView() }
                    .labelsHidden()
                    .tint(TeamSheetLook.accent)
            }
            Text(verbatim: NBLocalization.text("A Friday afternoon email covering the past 7 days: unread folders, time to first read, escalations, and gaps."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                .foregroundColor(TeamSheetLook.detail)
            TeamErrorText(text: error)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .task {
            TeamStoryActions.request(path: "/team/notices/choices", post: false) { dict, _ in
                if let on = (dict?["coverage_report"] as? NSNumber)?.boolValue {
                    enabled = on
                }
            }
        }
    }

    private func toggle(_ next: Bool) {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        let prev = enabled
        enabled = next
        saving = true
        saved = false
        error = nil
        TeamScheduleActions.saveCoverageReport(teamId: teamId, on: next) { updated, err in
            saving = false
            if let err {
                enabled = prev
                error = err
            } else {
                enabled = updated ?? next
                saved = true
            }
        }
    }
}
