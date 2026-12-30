//
//  TeamCoverageView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamCoverageView.swift: the team dialog's Coverage tab (reader_team.js make_coverage_tab), open to every teammate for
/// the folders they see: who is assigned to each folder, how much is still to read and who last read it, the folders
/// that need someone called out over it, and how long a folder can go unread before it is. Where the sheet is wide (an
/// iPad, the Mac) it opens on the grid of teammates against folders, with the two lists a tap away; on a phone, where
/// the grid's columns would scroll out of reach, it offers the list by folder and the list by person. A personal
/// folder shows who is assigned and nothing of anyone's reading. The owner and managers, and members while the team
/// lets them, assign and change the days; tapping a folder opens its settings, with the way back to Coverage. The rules
/// are TeamCoverage.swift's; TeamFoldersModel (TeamFoldersView.swift) reads it and sends each change.

struct TeamCoverageTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam
    @Environment(\.horizontalSizeClass) private var sizeClass

    private var wide: Bool { sizeClass == .regular }

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if let coverage = model.coverage {
                content(coverage)
            } else if let error = model.coverageError {
                TeamNotice(kind: .error, title: nil, text: error)
                TeamButton(title: NBLocalization.text("Try again"), style: .primary, action: model.loadCoverage)
            } else {
                ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
            }
        }
        .teamFolderQuestion(model)
    }

    @ViewBuilder private func content(_ coverage: TeamCoverage) -> some View {
        let columns = TeamCoverageRules.columns(coverage)
        let arrangement = TeamCoverageRules.arrangement(picked: model.arrangement, wide: wide)
        let unreadView = TeamUnreadView.of(selectedIntelligence: NewsBlurAppDelegate.shared?.selectedIntelligence ?? 0)
        top(coverage, hasFolders: !columns.isEmpty, arrangement: arrangement)
        if let error = model.coverageError {
            TeamNotice(kind: .error, title: nil, text: error)
        }
        if columns.isEmpty {
            empty
        } else {
            TeamCoverageNeeds(dialog: dialog, coverage: coverage)
            switch arrangement {
            case .grid:
                TeamCoverageGrid(dialog: dialog, model: model, coverage: coverage, columns: columns, unreadView: unreadView)
            case .folder:
                TeamCoverageByFolder(dialog: dialog, model: model, coverage: coverage, columns: columns, unreadView: unreadView)
            case .person:
                TeamCoverageByPerson(dialog: dialog, model: model, coverage: coverage, columns: columns, unreadView: unreadView)
            }
            TeamCoverageLegend(columns: columns)
        }
        TeamCoverageDays(model: model, coverage: coverage)
    }

    private func top(_ coverage: TeamCoverage, hasFolders: Bool, arrangement: TeamCoverageArrangement) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if hasFolders {
                TeamChoice(options: TeamCoverageRules.arrangements(wide: wide).map { ($0.rawValue, TeamCoverageRules.arrangementTitle($0)) },
                           selected: arrangement.rawValue, disabled: false) { value in
                    model.arrangement = TeamCoverageArrangement(rawValue: value)
                }
                .accessibilityIdentifier("team-coverage-arrangement")
            }
            TeamDetailLine(text: [TeamCoverageRules.onlyEditorsText(coverage), TeamCoverageRules.asOfText(coverage)]
                .compactMap { $0 }.joined(separator: " "))
        }
    }

    private var empty: some View {
        TeamGroup(title: NBLocalization.text("Coverage")) {
            VStack(alignment: .leading, spacing: 10) {
                Text(NBLocalization.text("No team folders yet"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.text)
                TeamDetailLine(text: NBLocalization.text("Coverage shows who keeps up with each team folder, how much is still to read and who read it last, once the team has some."))
                TeamButton(title: NBLocalization.text("Go to Folders"), style: .secondary) { dialog.select(.folders) }
            }
            .padding(14)
        }
    }
}

/// The calm callout over Coverage naming each folder that needs someone and why, with a way into its settings for
/// whoever may assign; or the line saying none does.
struct TeamCoverageNeeds: View {
    @ObservedObject var dialog: TeamDialogModel
    let coverage: TeamCoverage

    var body: some View {
        let needs = TeamCoverageRules.needs(coverage)
        if needs.isEmpty {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "checkmark.circle.fill").foregroundColor(TeamSheetLook.accent).accessibilityHidden(true)
                TeamDetailLine(text: TeamCoverageRules.allClear(coverage), color: TeamSheetLook.text)
            }
            .accessibilityElement(children: .combine)
        } else {
            TeamNotice(kind: .warning, title: TeamCoverageRules.calloutTitle(needs.count), text: nil) {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(needs.enumerated()), id: \.offset) { _, need in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(alignment: .top, spacing: 8) {
                                Image(systemName: need.unassigned ? "person.crop.circle.badge.questionmark" : "clock")
                                    .foregroundColor(TeamFolderLook.amber)
                                    .accessibilityHidden(true)
                                Text(verbatim: TeamCoverageRules.needSentences(coverage, need).joined(separator: " "))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            if TeamCoverageRules.canAssign(coverage) {
                                TeamButton(title: need.unassigned ? NBLocalization.text("Assign someone") : NBLocalization.text("Change who is assigned"),
                                           style: .plain) {
                                    dialog.openFolder(need.folder.folderId, fromCoverage: true)
                                }
                                .padding(.leading, 22)
                            }
                        }
                    }
                }
            }
        }
    }
}

// MARK: - By folder

struct TeamCoverageByFolder: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let coverage: TeamCoverage
    let columns: [TeamCoverageFolder]
    let unreadView: TeamUnreadView

    var body: some View {
        let most = max(1, columns.compactMap { TeamCoverageRules.stillToRead($0, unreadView) }.max() ?? 1)
        TeamGroup(title: NBLocalization.text("By folder")) {
            ForEach(Array(columns.enumerated()), id: \.element.id) { index, folder in
                if index > 0 { TeamRowDivider() }
                TeamCoverageFolderRow(dialog: dialog, model: model, coverage: coverage, folder: folder, unreadView: unreadView, most: most)
            }
        }
    }
}

struct TeamCoverageFolderRow: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let coverage: TeamCoverage
    let folder: TeamCoverageFolder
    let unreadView: TeamUnreadView
    let most: Int

    private var key: String { "assignees:" + folder.id }
    private var viewerId: Int? { model.viewerId }
    @State private var showTrend = false

    var body: some View {
        let assignees = model.shownAssignees(key: folder.id, saved: folder.assignees)
        let flagged = TeamCoverageRules.flagged(folder)
        VStack(alignment: .leading, spacing: 8) {
            Button { dialog.openFolder(folder.folderId, fromCoverage: true) } label: {
                HStack(alignment: .top, spacing: 10) {
                    TeamFolderIconView(icon: model.listing?.folder(folder.folderId)?.icon, isRoot: folder.isRoot)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 6) {
                            if flagged {
                                Rectangle()
                                    .fill(TeamFolderLook.amber)
                                    .frame(width: 6, height: 6)
                                    .accessibilityHidden(true)
                            }
                            Text(verbatim: TeamCoverageRules.titleWithParent(coverage, folder))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                                .foregroundColor(TeamSheetLook.text)
                                .multilineTextAlignment(.leading)
                        }
                        TeamDetailLine(text: TeamFolderRules.modeName(folder.readMode))
                        if let duty = TeamScheduleRules.dutyStatus(
                            onDuty: folder.onDuty, fallback: folder.scheduleFallback,
                            nextChange: folder.nextChange, nextOnDuty: folder.nextOnDuty,
                            isRotation: false, memberName: { coverage.person($0)?.username },
                            viewerId: viewerId, now: coverage.asOf
                        ) {
                            Text(verbatim: duty.primary)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(duty.fallback ? TeamFolderLook.amber : TeamSheetLook.accent)
                        }
                        if let gaps = folder.gapsHours, gaps > 0 {
                            Text(verbatim: String(format: NBLocalization.text("%.1fh uncovered/wk"), gaps))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 11, .caption2))
                                .foregroundColor(TeamFolderLook.amber)
                        }
                        if let line = TeamCoverageRules.caughtUpLine(folder) {
                            TeamDetailLine(text: TeamCoverageRules.caughtUpText(line))
                        }
                    }
                    Spacer(minLength: 4)
                    Image(systemName: "chevron.forward")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(TeamSheetLook.detail)
                        .accessibilityHidden(true)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint(TeamCoverageRules.canAssign(coverage) ? NBLocalization.text("Folder settings") : NBLocalization.text("About this folder"))
            if folder.backlogs != nil && !assignees.isEmpty {
                ForEach(assignees, id: \.self) { userId in
                    backlogLine(userId)
                }
            } else {
                assignedLine(assignees)
                if folder.readMode == "personal" {
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "person.fill").font(.system(size: 11)).foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                        TeamDetailLine(text: NBLocalization.text("Reading here is each teammate's own and isn't shown."))
                    }
                } else {
                    reading
                }
            }
            if folder.showsReading, let fr = folder.firstRead, let fid = folder.folderId {
                HStack(spacing: 10) {
                    if let med = TeamScheduleRules.formatDuration(fr.medianSeconds) {
                        Text(verbatim: String(format: NBLocalization.text("First read: %@"), med))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(folder.slow ? TeamFolderLook.amber : TeamSheetLook.detail)
                    }
                    Button {
                        showTrend.toggle()
                    } label: {
                        Text(verbatim: showTrend ? NBLocalization.text("Hide trend") : NBLocalization.text("12-week trend"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.accent)
                    }
                    .buttonStyle(.plain)
                }
                if showTrend {
                    TeamCoverageTrendView(teamId: coverage.teamId, folderId: fid)
                }
            }
            if TeamCoverageRules.canAssign(coverage) {
                assigning(assignees)
            }
            if let message = model.errors[key] {
                TeamErrorText(text: String(format: NBLocalization.text("%1$@: %2$@"), folder.title, message))
            }
        }
        .padding(14)
    }

    private func assignedLine(_ assignees: [Int]) -> some View {
        HStack(spacing: 6) {
            Image(systemName: assignees.isEmpty ? "person.crop.circle.badge.questionmark" : "person.fill")
                .font(.system(size: 12))
                .accessibilityHidden(true)
            Text(verbatim: assignees.isEmpty ? NBLocalization.text("No one assigned") :
                TeamReadStatus.listNames(assignees.compactMap { coverage.person($0)?.username }))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
        }
        .foregroundColor(assignees.isEmpty ? TeamFolderLook.amber : TeamSheetLook.text)
    }

    @ViewBuilder private var reading: some View {
        if let count = TeamCoverageRules.stillToRead(folder, unreadView) {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: TeamCoverageRules.unreadText(count))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                    .foregroundColor(TeamSheetLook.text)
                GeometryReader { proxy in
                    ZStack(alignment: .leading) {
                        Capsule().fill(TeamSheetLook.separator)
                        Capsule().fill(TeamSheetLook.accent)
                            .frame(width: proxy.size.width * TeamCoverageRules.barFraction(count, most: most))
                    }
                }
                .frame(height: 5)
                .accessibilityHidden(true)
            }
            .accessibilityElement(children: .combine)
            .accessibilityHint(NBLocalization.text("Unread, one count for the whole team"))
        } else {
            TeamDetailLine(text: NBLocalization.text("Not shown"))
        }
        lastRead
    }

    @ViewBuilder private var lastRead: some View {
        if !folder.showsReading {
            TeamDetailLine(text: NBLocalization.text("Not shown"))
        } else if let read = folder.lastRead {
            HStack(spacing: 6) {
                if folder.stale {
                    Image(systemName: "clock").font(.system(size: 12)).accessibilityHidden(true)
                }
                Text(verbatim: String(format: NBLocalization.text("Last read by %1$@, %2$@"),
                                      TeamCoverageRules.lastReader(folder, viewerId: viewerId) ?? "",
                                      TeamReadStatus.relativeTime(coverage.asOf - read.date)))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
            }
            .foregroundColor(folder.stale ? TeamFolderLook.amber : TeamSheetLook.detail)
        } else {
            HStack(spacing: 6) {
                if folder.stale {
                    Image(systemName: "clock").font(.system(size: 12)).accessibilityHidden(true)
                }
                Text(NBLocalization.text("Not read yet")).font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
            }
            .foregroundColor(folder.stale ? TeamFolderLook.amber : TeamSheetLook.detail)
        }
    }

    /// One assignee's own backlog in a read receipts folder: what they still have to read, and when they last read it.
    private func backlogLine(_ userId: Int) -> some View {
        let person = coverage.person(userId)
        let entry = TeamCoverageRules.backlog(folder, userId)
        return HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(verbatim: person?.username ?? "")
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                .foregroundColor(TeamSheetLook.text)
            Spacer(minLength: 4)
            if let entry {
                let shown = TeamCoverageRules.backlogView(entry, unreadView)
                VStack(alignment: .trailing, spacing: 2) {
                    if shown.caughtUp {
                        Label(NBLocalization.text("Caught up"), systemImage: "checkmark")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                            .foregroundColor(TeamSheetLook.accent)
                        if shown.count > 0 {
                            TeamDetailLine(text: TeamCoverageRules.hiddenText(shown.count))
                        }
                    } else {
                        Text(verbatim: TeamCoverageRules.unreadText(shown.count))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                            .italic(shown.pending)
                            .foregroundColor(TeamSheetLook.text)
                        if shown.pending {
                            TeamDetailLine(text: NBLocalization.text("counted on their last visit"))
                        }
                    }
                    HStack(spacing: 4) {
                        if shown.stale { Image(systemName: "clock").font(.system(size: 11)).accessibilityHidden(true) }
                        Text(verbatim: shown.lastRead.map { TeamReadStatus.relativeTime(coverage.asOf - $0) } ?? NBLocalization.text("Not read yet"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    }
                    .foregroundColor(shown.stale ? TeamFolderLook.amber : TeamSheetLook.detail)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private func assigning(_ assignees: [Int]) -> some View {
        if model.assigningFolder == folder.id {
            VStack(alignment: .leading, spacing: 8) {
                TeamFieldLabel(text: String(format: NBLocalization.text("Assign to %@"), folder.title))
                TeamFlowLayout {
                    ForEach(coverage.people.filter { TeamCoverageRules.gets(coverage, folder.folderId, $0.userId) }) { person in
                        TeamPersonChip(name: person.username, on: assignees.contains(person.userId), note: nil,
                                       disabled: model.busy.contains(key)) {
                            model.coverageAssign(folder, userId: person.userId)
                        }
                    }
                }
                TeamButton(title: NBLocalization.text("Done"), style: .plain) { model.assigningFolder = nil }
            }
        } else {
            TeamAssignButton {
                model.assigningPerson = nil
                model.assigningFolder = folder.id
            }
            .accessibilityLabel(String(format: NBLocalization.text("Assign teammates to %@"), folder.title))
            .accessibilityIdentifier("team-coverage-assign-\(folder.id)")
        }
    }
}

// MARK: - By person

struct TeamCoverageByPerson: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let coverage: TeamCoverage
    let columns: [TeamCoverageFolder]
    let unreadView: TeamUnreadView

    var body: some View {
        TeamGroup(title: NBLocalization.text("By person")) {
            ForEach(Array(TeamCoverageRules.personRows(coverage, unreadView).enumerated()), id: \.element.person.id) { index, row in
                if index > 0 { TeamRowDivider() }
                personRow(row)
            }
        }
    }

    private func personRow(_ row: TeamCoveragePersonRow) -> some View {
        let person = row.person
        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .center, spacing: 10) {
                TeamAvatar(username: person.username, photoURL: person.photoURL)
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 6) {
                        Text(verbatim: person.username)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                        if person.userId == model.viewerId {
                            Text(NBLocalization.text("You"))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                .foregroundColor(TeamSheetLook.accent)
                        }
                        if let off = person.timeOff, off.active {
                            TeamTimeOffPill(entry: off)
                        }
                    }
                    let roleLine: String = {
                        let base = TeamDialogText.roleName(person.role)
                        if person.onDutyIn.isEmpty { return base }
                        let dutyWord = person.onDutyIn.count == 1
                            ? NBLocalization.text("On duty in 1 folder")
                            : String(format: NBLocalization.text("On duty in %d folders"), person.onDutyIn.count)
                        return "\(base) · \(dutyWord)"
                    }()
                    TeamDetailLine(text: roleLine)
                }
                Spacer(minLength: 4)
                VStack(alignment: .trailing, spacing: 1) {
                    if let count = row.stillToRead {
                        Text(verbatim: TeamCoverageRules.unreadText(count))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                            .italic(row.pending)
                            .foregroundColor(TeamSheetLook.text)
                    }
                    TeamDetailLine(text: row.lastRead.map { TeamReadStatus.relativeTime(coverage.asOf - $0) } ?? NBLocalization.text("Not yet"))
                }
                .accessibilityElement(children: .combine)
                .accessibilityHint(row.pending ? NBLocalization.text("Some of it was counted on their last visit") :
                    NBLocalization.text("Unread in the folders they're assigned to"))
            }
            TeamFlowLayout {
                if row.folders.isEmpty {
                    TeamDetailLine(text: NBLocalization.text("Not assigned to any folder"))
                }
                ForEach(row.folders) { folder in
                    let stale = row.stale.contains(folder.folderId)
                    Button { dialog.openFolder(folder.folderId, fromCoverage: true) } label: {
                        HStack(spacing: 4) {
                            Image(systemName: stale ? "clock" : TeamFolderLook.modeSymbol(folder.readMode)).font(.system(size: 11))
                            Text(verbatim: TeamCoverageRules.chipText(coverage, folder, person: person, stale: stale))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                        }
                        .foregroundColor(stale ? TeamFolderLook.amber : TeamSheetLook.text)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(TeamSheetLook.background))
                        .overlay(Capsule().stroke(stale ? TeamFolderLook.amber : TeamSheetLook.separator, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint(NBLocalization.text("Opens its settings"))
                }
            }
            if TeamCoverageRules.canAssign(coverage) {
                assigning(person)
            }
        }
        .padding(14)
    }

    @ViewBuilder private func assigning(_ person: TeamCoveragePerson) -> some View {
        if model.assigningPerson == person.userId {
            VStack(alignment: .leading, spacing: 8) {
                TeamFieldLabel(text: String(format: NBLocalization.text("Assign %@ to"), person.username))
                TeamFlowLayout {
                    ForEach(columns.filter { TeamCoverageRules.gets(coverage, $0.folderId, person.userId) }) { folder in
                        let key = "assignees:" + folder.id
                        TeamPersonChip(name: folder.title,
                                       on: model.shownAssignees(key: folder.id, saved: folder.assignees).contains(person.userId),
                                       note: nil, disabled: model.busy.contains(key)) {
                            model.coverageAssign(folder, userId: person.userId)
                        }
                    }
                }
                ForEach(columns) { folder in
                    if let message = model.errors["assignees:" + folder.id] {
                        TeamErrorText(text: String(format: NBLocalization.text("%1$@: %2$@"), folder.title, message))
                    }
                }
                TeamButton(title: NBLocalization.text("Done"), style: .plain) { model.assigningPerson = nil }
            }
        } else {
            TeamAssignButton {
                model.assigningFolder = nil
                model.assigningPerson = person.userId
            }
            .accessibilityLabel(String(format: NBLocalization.text("Assign %@ to folders"), person.username))
        }
    }
}

// MARK: - The grid

/// Teammates down the side and folders across the top, every folder column one width, scrolling sideways past what
/// fits. A cell is a face for an assignment, a ring for a teammate who gets the folder, and a dash for one who doesn't;
/// whoever may assign presses a ring or a face.
struct TeamCoverageGrid: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let coverage: TeamCoverage
    let columns: [TeamCoverageFolder]
    let unreadView: TeamUnreadView

    private let whoWidth: CGFloat = 150
    private let columnWidth: CGFloat = 104
    private let headerHeight: CGFloat = 54

    var body: some View {
        TeamGroup(title: NBLocalization.text("Who covers what")) {
            // TeamCoverageView.swift: the teammates' column stays put while the folder columns scroll sideways under it.
            HStack(alignment: .top, spacing: 0) {
                VStack(spacing: 0) {
                    Color.clear.frame(width: whoWidth, height: headerHeight)
                    ForEach(coverage.people) { person in
                        Divider()
                        who(person)
                    }
                    Divider()
                    footLabel(NBLocalization.text("Still to read"))
                    footLabel(NBLocalization.text("Last read"))
                }
                .frame(width: whoWidth)
                ScrollView(.horizontal, showsIndicators: true) {
                    Grid(alignment: .center, horizontalSpacing: 0, verticalSpacing: 0) {
                        GridRow {
                            ForEach(columns) { folder in header(folder) }
                        }
                        ForEach(coverage.people) { person in
                            Divider().gridCellUnsizedAxes(.horizontal)
                            GridRow {
                                ForEach(columns) { folder in cell(person, folder) }
                            }
                        }
                        Divider().gridCellUnsizedAxes(.horizontal)
                        GridRow {
                            ForEach(columns) { folder in stillToRead(folder) }
                        }
                        GridRow {
                            ForEach(columns) { folder in lastRead(folder) }
                        }
                    }
                }
            }
            .padding(.vertical, 8)
            ForEach(columns) { folder in
                if let message = model.errors["assignees:" + folder.id] {
                    TeamErrorText(text: String(format: NBLocalization.text("%1$@: %2$@"), folder.title, message))
                        .padding(.horizontal, 14)
                        .padding(.bottom, 8)
                }
            }
        }
    }

    private func flagFill(_ folder: TeamCoverageFolder) -> Color {
        TeamCoverageRules.flagged(folder) ? TeamFolderLook.amber.opacity(0.1) : Color.clear
    }

    private func header(_ folder: TeamCoverageFolder) -> some View {
        Button { dialog.openFolder(folder.folderId, fromCoverage: true) } label: {
            VStack(spacing: 4) {
                Image(systemName: folder.unassigned ? "person.crop.circle.badge.questionmark" :
                    folder.stale || !folder.staleAssignees.isEmpty ? "clock" : TeamFolderLook.modeSymbol(folder.readMode))
                    .font(.system(size: 13))
                    .foregroundColor(TeamCoverageRules.flagged(folder) ? TeamFolderLook.amber : TeamSheetLook.detail)
                Text(verbatim: folder.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                    .multilineTextAlignment(.center)
            }
            .frame(width: columnWidth - 8, height: headerHeight)
            .frame(width: columnWidth)
            .background(flagFill(folder))
        }
        .buttonStyle(.plain)
        .accessibilityHint(NBLocalization.text("Opens its settings"))
    }

    private func who(_ person: TeamCoveragePerson) -> some View {
        HStack(spacing: 8) {
            TeamAvatar(username: person.username, photoURL: person.photoURL)
            Text(verbatim: person.username)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                .foregroundColor(TeamSheetLook.text)
                .lineLimit(1)
            if person.userId == model.viewerId {
                Text(NBLocalization.text("You"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                    .foregroundColor(TeamSheetLook.accent)
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12)
        .frame(width: whoWidth, height: 52, alignment: .leading)
    }

    private func cell(_ person: TeamCoveragePerson, _ folder: TeamCoverageFolder) -> some View {
        let key = "assignees:" + folder.id
        let cell = TeamCoverageRules.cell(coverage, person: person, folder: folder,
                                          assignees: model.shownAssignees(key: folder.id, saved: folder.assignees))
        let entry = TeamCoverageRules.backlog(folder, person.userId)
        return HStack(spacing: 4) {
            if cell.pressable {
                Button { model.coverageAssign(folder, userId: person.userId) } label: { mark(cell, person) }
                    .buttonStyle(.plain)
                    .disabled(model.busy.contains(key))
                    .accessibilityLabel(String(format: cell.state == .assigned ? NBLocalization.text("Unassign %1$@ from %2$@") :
                        NBLocalization.text("Assign %1$@ to %2$@"), person.username, folder.title))
                    .accessibilityAddTraits(cell.state == .assigned ? .isSelected : [])
            } else {
                mark(cell, person)
                    .accessibilityLabel(cell.state == .none ? String(format: NBLocalization.text("%1$@ doesn't get %2$@"), person.username, folder.title) :
                        cell.state == .assigned ? String(format: NBLocalization.text("%1$@ is assigned to %2$@"), person.username, folder.title) : "")
            }
            if let entry {
                let shown = TeamCoverageRules.backlogView(entry, unreadView)
                VStack(spacing: 0) {
                    if shown.caughtUp {
                        Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundColor(TeamSheetLook.accent)
                    } else {
                        Text(verbatim: TeamReadStatus.countText(shown.count))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .italic(shown.pending)
                            .foregroundColor(TeamSheetLook.text)
                    }
                    Text(verbatim: shown.lastRead.map { TeamCoverageRules.shortAgo(coverage.asOf - $0) } ?? NBLocalization.text("Not yet"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 10, .caption2))
                        .foregroundColor(shown.stale ? TeamFolderLook.amber : TeamSheetLook.detail)
                }
                .accessibilityElement(children: .combine)
            }
        }
        .frame(width: columnWidth, height: 52)
        .background(flagFill(folder))
    }

    @ViewBuilder private func mark(_ cell: TeamCoverageCell, _ person: TeamCoveragePerson) -> some View {
        switch cell.state {
        case .assigned:
            TeamAvatar(username: person.username, photoURL: person.photoURL).scaleEffect(0.8).frame(width: 30, height: 30)
        case .open:
            Circle().stroke(TeamSheetLook.separator, lineWidth: 1.5).frame(width: 24, height: 24).frame(width: 30, height: 30)
                .contentShape(Rectangle())
        case .none:
            Text(verbatim: "–").foregroundColor(TeamSheetLook.detail).frame(width: 30, height: 30)
        }
    }

    private func footLabel(_ text: String) -> some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
            .foregroundColor(TeamSheetLook.detail)
            .padding(.horizontal, 12)
            .frame(width: whoWidth, height: 40, alignment: .leading)
    }

    private func stillToRead(_ folder: TeamCoverageFolder) -> some View {
        Group {
            if let line = TeamCoverageRules.caughtUpLine(folder) {
                Text(verbatim: TeamCoverageRules.caughtUpText(line))
                    .foregroundColor(TeamSheetLook.text)
            } else if let count = TeamCoverageRules.stillToRead(folder, unreadView) {
                Text(verbatim: TeamCoverageRules.unreadText(count))
                    .foregroundColor(TeamSheetLook.text)
            } else {
                Text(NBLocalization.text("Not shown")).foregroundColor(TeamSheetLook.detail)
            }
        }
        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
        .multilineTextAlignment(.center)
        .frame(width: columnWidth, height: 40)
        .background(flagFill(folder))
    }

    private func lastRead(_ folder: TeamCoverageFolder) -> some View {
        let text: String
        if TeamCoverageRules.caughtUpLine(folder) != nil {
            text = NBLocalization.text("By assignee")
        } else if !folder.showsReading {
            text = NBLocalization.text("Not shown")
        } else if let read = folder.lastRead {
            text = TeamCoverageRules.shortAgo(coverage.asOf - read.date)
        } else {
            text = NBLocalization.text("Not yet")
        }
        return Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
            .foregroundColor(folder.stale && folder.showsReading ? TeamFolderLook.amber : TeamSheetLook.detail)
            .frame(width: columnWidth, height: 40)
            .background(flagFill(folder))
            .accessibilityHint(TeamCoverageRules.lastReader(folder, viewerId: model.viewerId).map {
                String(format: NBLocalization.text("Last read by %@"), $0)
            } ?? "")
    }
}

/// The plus that opens Coverage's assignment chips in its lists.
struct TeamAssignButton: View {
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Label(NBLocalization.text("Assign"), systemImage: "plus.circle")
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                .foregroundColor(TeamSheetLook.accent)
        }
        .buttonStyle(.plain)
    }
}

// MARK: - The key and the days

struct TeamCoverageLegend: View {
    let columns: [TeamCoverageFolder]

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(TeamCoverageRules.legend(columns).enumerated()), id: \.offset) { _, line in
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: TeamFolderLook.modeSymbol(line.mode))
                        .font(.system(size: 11))
                        .foregroundColor(TeamSheetLook.detail)
                        .padding(.top, 2)
                        .accessibilityHidden(true)
                    TeamDetailLine(text: TeamCoverageRules.modeLabel(line.mode) + " " + TeamCoverageRules.legendText(line))
                }
            }
            if TeamCoverageRules.hasPending(columns) {
                TeamDetailLine(text: NBLocalization.text("A count in italics is from that teammate's last visit, so newer stories may not be in it yet."))
                    .italic()
            }
        }
    }
}

/// How long a folder with stories waiting can go unread before it is called out: whoever may edit chooses, and anyone
/// else reads it with who can change it.
struct TeamCoverageDays: View {
    @ObservedObject var model: TeamFoldersModel
    let coverage: TeamCoverage

    var body: some View {
        TeamGroup(title: NBLocalization.text("Calling out")) {
            TeamRow(title: NBLocalization.text("Call out a folder"),
                    text: NBLocalization.text("When it has stories waiting and nobody has read it for this long. A folder holding sites with nobody assigned is called out too.")) {
                if coverage.canEdit {
                    let days = model.shownStaleDays ?? coverage.staleDays
                    Menu {
                        ForEach(TeamCoverageRules.dayChoices(days), id: \.self) { choice in
                            Button {
                                model.setStaleDays(choice)
                            } label: {
                                Text(verbatim: TeamReadStatus.plural(NBLocalization.text("%@ days"), [NSNumber(value: choice)]))
                            }
                        }
                    } label: {
                        TeamMenuLabel(text: TeamReadStatus.plural(NBLocalization.text("%@ days"), [NSNumber(value: days)]))
                    }
                    .disabled(model.busy.contains("stale_days"))
                    .accessibilityLabel(NBLocalization.text("Call out a folder after"))
                    .accessibilityIdentifier("team-coverage-days")
                    TeamErrorText(text: model.errors["stale_days"])
                } else {
                    let text = TeamCoverageRules.staleDaysText(coverage)
                    TeamValue(title: text.value, detail: text.detail)
                }
            }
        }
    }
}
