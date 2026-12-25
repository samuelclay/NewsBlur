//
//  TeamNotifyYoursView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Combine
import SwiftUI
import UIKit

/// TeamNotifyYoursView.swift: the team's part of the person's own Notifications screen (NotificationsViewController.m),
/// drawn from TeamNotifyYours.swift: on a team site, a block for each rule reaching them ("Set by your team") above
/// their own controls ("Also notify me") and the line saying what reaches them from every source; at the top of All
/// Notifications, "From your team"; and after it, "Your checkup" with this device's line. TeamNotifyYoursRows tells the
/// screen's table which rows to draw, so a site that is no team's and an account on no team get the rows they always
/// had.

// MARK: - Rows for the screen's table

@MainActor @objc(TeamNotifyYoursRows) final class TeamNotifyYoursRows: NSObject {
    enum Row: Equatable {
        /// A team site's "Set by your team" blocks, then the "Also notify me" heading.
        case blocks
        /// A site's own controls (NotificationFeedCell.m), on a team site the person's own setting alone.
        case own(String)
        /// What reaches the person on the team site from every source.
        case result
        /// "No notifications yet."
        case empty
        case fromTeam
        case checkup
    }

    struct Section: Equatable {
        let header: String
        let rows: [Row]
    }

    /// Redraws the table when the rows change, or when an answer was laid on the app's feeds.
    @objc var reload: (() -> Void)?

    private let feedId: String?
    private let feedIds: [String]
    private let model: TeamNotifyYoursModel
    private var sections: [Section] = []
    private var version: Int
    private var watching: AnyCancellable?

    @objc init(feedId: String?, feedIds: [Any]?) {
        self.feedId = feedId
        self.feedIds = (feedIds ?? []).map { String(describing: $0) }
        model = TeamNotifyYoursModel.shared
        version = model.version
        super.init()
        sections = layout()
        watching = model.objectWillChange.sink { [weak self] _ in
            DispatchQueue.main.async { MainActor.assumeIsolated { self?.changed() } }
        }
    }

    /// The screen's sections: the site's, then All Notifications with "From your team" first, then "Your checkup".
    /// The site's own setting is listed among the person's sites only for a setting of their own. An account on no
    /// team gets the rows it always had.
    static func layout(feedId: String?, feedIds: [String], feeds: [String: [AnyHashable: Any]], onTeam: Bool,
                       checkup: TeamNotifyOwnCheckup) -> [Section] {
        var sections: [Section] = []
        if let feedId {
            let feed = feeds[feedId]
            let team = TeamNotifyYours.isTeamSite(feed) && !TeamNotifyYours.entries(feed).isEmpty
            sections.append(Section(header: NBLocalization.text("SITE NOTIFICATIONS"),
                                    rows: team ? [.blocks, .own(feedId), .result] : [.own(feedId)]))
        }
        var all: [Row] = onTeam ? [.fromTeam] : []
        all += feedIds.filter { TeamNotifyYours.listedAmongOwn(feeds[$0]) }.map { Row.own($0) }
        sections.append(Section(header: NBLocalization.text("ALL NOTIFICATIONS"), rows: all.isEmpty ? [.empty] : all))
        if onTeam, checkup != .hidden {
            sections.append(Section(header: NBLocalization.text("Your checkup").uppercased(), rows: [.checkup]))
        }
        return sections
    }

    private func layout() -> [Section] {
        Self.layout(feedId: feedId, feedIds: feedIds, feeds: model.feeds(), onTeam: model.teamId() != nil, checkup: model.checkup)
    }

    private func changed() {
        let fresh = layout()
        guard fresh != sections || model.version != version else { return }
        sections = fresh
        version = model.version
        reload?()
    }

    private func row(_ indexPath: IndexPath) -> Row? {
        guard sections.indices.contains(indexPath.section), sections[indexPath.section].rows.indices.contains(indexPath.row) else { return nil }
        return sections[indexPath.section].rows[indexPath.row]
    }

    @objc var sectionCount: Int { sections.count }

    @objc(rowCountInSection:) func rowCount(inSection section: Int) -> Int {
        sections.indices.contains(section) ? sections[section].rows.count : 0
    }

    @objc(headerForSection:) func header(forSection section: Int) -> String {
        sections.indices.contains(section) ? sections[section].header : ""
    }

    /// The site whose own controls the row draws, or nil for a row drawn here.
    @objc(feedIdAtIndexPath:) func feedId(at indexPath: IndexPath) -> String? {
        if case let .own(feedId)? = row(indexPath) { return feedId }
        return nil
    }

    @objc(isEmptyAtIndexPath:) func isEmpty(at indexPath: IndexPath) -> Bool {
        row(indexPath) == .empty
    }

    /// A row drawn here, sized to what it holds.
    @objc(isDrawnHereAtIndexPath:) func isDrawnHere(at indexPath: IndexPath) -> Bool {
        switch row(indexPath) {
        case .blocks?, .result?, .fromTeam?, .checkup?: return true
        default: return false
        }
    }

    @objc(cellForIndexPath:) func cell(for indexPath: IndexPath) -> UITableViewCell? {
        let content: AnyView
        switch row(indexPath) {
        case .blocks?:
            guard let feedId else { return nil }
            content = AnyView(TeamNotifySiteBlocks(model: model, feedId: feedId))
        case .result?:
            guard let feedId else { return nil }
            content = AnyView(TeamNotifySiteResult(model: model, feedId: feedId))
        case .fromTeam?:
            content = AnyView(TeamNotifyFromTeam(model: model))
        case .checkup?:
            content = AnyView(TeamNotifyOwnCheckupView(model: model))
        default:
            return nil
        }
        let cell = UITableViewCell(style: .default, reuseIdentifier: nil)
        cell.selectionStyle = .none
        cell.backgroundColor = .clear
        cell.contentConfiguration = UIHostingConfiguration { content }.margins(.all, 0)
        return cell
    }
}

// MARK: - Places and ways out

/// Where the blocks name places and where their buttons lead.
@MainActor enum TeamNotifyYoursLinks {
    static func placeName(_ place: TeamNotifyPlace, model: TeamNotifyYoursModel) -> String {
        let feeds = model.feeds()
        return TeamNotifyYours.placeName(place, siteTitle: { feeds[String($0)]?["feed_title"] as? String }, top: model.top())
    }

    /// Closes the Notifications screen, as the web closes its dialog, then opens what was asked.
    static func leaveThen(_ open: @escaping () -> Void) {
        // TeamNotifyYoursView.swift: the screen's class is only declared to Swift, so its property is read by name.
        var root = NewsBlurAppDelegate.shared?.value(forKey: "notificationsViewController") as? UIViewController
        while let parent = root?.parent { root = parent }
        guard let presenter = root?.presentingViewController else { return open() }
        presenter.dismiss(animated: true) { open() }
    }

    /// "Open the rule": the team dialog at the rule, in its folder's settings at the Notifications group, or, for a
    /// site's own rule, at the site in the first team folder holding it (TeamMenus.swift teamNotificationsPlace).
    static func openRule(_ place: TeamNotifyPlace) {
        if place.isSite {
            guard let feedId = place.feedId, let app = NewsBlurAppDelegate.shared else { return }
            let holding = (app.feedsViewController?.teamFolderNames(holding: String(feedId)) ?? [])
                .compactMap { TeamFeedList.shared.entry(forNativeFolder: $0)?.id }
            guard let folderId = holding.first ?? place.folderIds.first else { return }
            leaveThen { TeamDialogPresenter.present(tab: .folders, folderId: folderId, siteId: feedId, notify: true) }
        } else if let folderId = place.folderId {
            leaveThen { TeamDialogPresenter.present(tab: .folders, folderId: folderId, notify: true) }
        }
    }

    /// "Send yourself a test": the team dialog's test sheet addressed to the person alone (TeamNotificationsView.swift).
    static func openTest() {
        leaveThen { TeamDialogPresenter.presentTestToMe() }
    }
}

// MARK: - A team site

/// A team site's "Set by your team" blocks, one for each rule reaching the person there, and the heading of their own
/// controls under them.
struct TeamNotifySiteBlocks: View {
    @ObservedObject var model: TeamNotifyYoursModel
    let feedId: String

    var body: some View {
        let entries = model.version >= 0 ? TeamNotifyYours.entries(model.feeds()[feedId]) : []
        VStack(alignment: .leading, spacing: 10) {
            ForEach(entries, id: \.ruleId) { entry in
                TeamNotifyYoursBlock(model: model, entry: entry, all: false)
            }
            Text(verbatim: NBLocalization.text("Also notify me").uppercased())
                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
                .accessibilityAddTraits(.isHeader)
                .padding(.top, 6)
        }
        .padding(.horizontal, 12)
        .padding(.top, 12)
        .padding(.bottom, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// What reaches the person on a team site from every source, read from notification_types.
struct TeamNotifySiteResult: View {
    @ObservedObject var model: TeamNotifyYoursModel
    let feedId: String

    var body: some View {
        let feed = model.version >= 0 ? model.feeds()[feedId] : nil
        let said = TeamNotifyYours.resultSentence(feed?["notification_types"] as? [Any], site: feed?["feed_title"] as? String ?? "")
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: said.reaches ? "bell.fill" : "bell.slash")
                .foregroundColor(said.reaches ? TeamNotifyMark.color(.good) : TeamSheetLook.detail)
                .accessibilityHidden(true)
            Text(said.sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 15, .body),
                                          bold: TeamSheetLook.font("WhitneySSm-Medium", 15, .body)))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

/// One rule reaching the person: the rule in a sentence, who set or required it, a chip for each channel it names
/// and a switch for the whole rule; on a required rule the chips locked, who required it, and the way to the rule.
/// Under "From your team" the sentence leads, since every block there is the team's.
struct TeamNotifyYoursBlock: View {
    @ObservedObject var model: TeamNotifyYoursModel
    let entry: TeamNotifyEntry
    let all: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    private var regular: Font { TeamSheetLook.font("WhitneySSm-Book", 15, .body) }
    private var bold: Font { TeamSheetLook.font("WhitneySSm-Medium", 15, .body) }
    private var small: Font { TeamSheetLook.font("WhitneySSm-Book", 13, .footnote) }

    var body: some View {
        let shown = model.shown(entry)
        let view = TeamNotifyYours.block(shown)
        let place = TeamNotifyYoursLinks.placeName(shown.place, model: model)
        let by = TeamNotifyYours.entryBy(shown, place: place)
        let sentence = TeamNotifyYours.entrySentence(shown, place: place)
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 8) {
                if all {
                    Text(sentence.attributed(regular: regular, bold: bold))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Label {
                        Text(verbatim: NBLocalization.text("Set by your team").uppercased())
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                    } icon: {
                        Image(systemName: "person.3.fill").font(.system(size: 11))
                    }
                    .foregroundColor(TeamSheetLook.detail)
                }
                Spacer(minLength: 4)
                // TeamNotifyYoursView.swift keeps "Saved" whole at any text size; the sentence beside it wraps instead.
                status.fixedSize()
                if view.required {
                    if !typeSize.isAccessibilitySize { requiredTag }
                } else {
                    Toggle(isOn: Binding(get: { view.switchOn }, set: { _ in model.press(entry, .toggle) })) { EmptyView() }
                        .labelsHidden()
                        .tint(TeamSheetLook.accent)
                        .accessibilityLabel(Text(verbatim: String(format: NBLocalization.text("Get the team's notifications for %@"), place)))
                }
            }
            // TeamNotifyYoursView.swift: at the accessibility text sizes the "Required" tag takes its own line, since
            // beside the sentence it was squeezed until its word broke.
            if view.required, typeSize.isAccessibilitySize { requiredTag }
            if !all {
                Text(sentenceWithSetBy(sentence, by: view.required ? nil : by.first))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            } else if !view.required, let setBy = by.first {
                Text(setBy.attributed(regular: small, bold: TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote)))
                    .foregroundColor(TeamSheetLook.detail)
            }
            if shown.onDuty || shown.escalateMinutes != nil {
                HStack(spacing: 6) {
                    if shown.onDuty {
                        Label(NBLocalization.text("Only while on duty"), systemImage: "clock.fill")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                            .foregroundColor(TeamSheetLook.accent)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(TeamSheetLook.accent.opacity(0.12)))
                    }
                    if let mins = shown.escalateMinutes {
                        Label(String(format: NBLocalization.text("Escalates after %d min"), mins), systemImage: "exclamationmark.triangle.fill")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                            .foregroundColor(TeamFolderLook.amber)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(TeamFolderLook.amber.opacity(0.14)))
                    }
                }
            }
            if !view.off {
                // TeamNotifyYoursView.swift: the chips side by side, or one under another when the reader's text size
                // leaves a row too narrow for their words, so a channel's name is never broken.
                let chips = ForEach(view.chips, id: \.channel) { chip in
                    TeamNotifyYoursChip(chip: chip) { model.press(entry, .chip(chip.channel)) }
                }
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 8) { chips }
                    VStack(alignment: .leading, spacing: 8) { chips }
                }
            }
            if view.required {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "lock.fill")
                        .font(.system(size: 12))
                        .foregroundColor(TeamSheetLook.detail)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 4) {
                        ForEach(Array(by.enumerated()), id: \.offset) { _, line in
                            Text(line.attributed(regular: small, bold: TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote)))
                                .foregroundColor(TeamSheetLook.detail)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Button(NBLocalization.text("Open the rule")) { TeamNotifyYoursLinks.openRule(shown.place) }
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                            .foregroundColor(TeamSheetLook.accent)
                            .buttonStyle(.plain)
                    }
                }
            }
            if view.off && !view.required {
                Text(verbatim: NBLocalization.text("Turned off for you."))
                    .font(small)
                    .foregroundColor(TeamSheetLook.detail)
            }
            TeamErrorText(text: model.errors[entry.ruleId])
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
    }

    private var requiredTag: some View {
        Label(NBLocalization.text("Required"), systemImage: "lock.fill")
            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
            .foregroundColor(TeamSheetLook.detail)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(TeamSheetLook.background))
    }

    @ViewBuilder private var status: some View {
        if model.pending[entry.ruleId] != nil {
            Text(verbatim: NBLocalization.text("Saving...")).font(small).foregroundColor(TeamSheetLook.detail)
        } else if model.saved == entry.ruleId {
            Text(verbatim: NBLocalization.text("Saved")).font(small).foregroundColor(TeamSheetLook.detail)
        }
    }

    /// The rule's sentence and, on an optional rule, who set it, as the web's block reads them.
    private func sentenceWithSetBy(_ sentence: TeamSentence, by: TeamSentence?) -> AttributedString {
        var text = sentence.attributed(regular: regular, bold: bold)
        if let by {
            var space = AttributedString(" ")
            space.font = regular
            text += space + by.attributed(regular: regular, bold: bold)
        }
        return text
    }
}

/// Phone, Browser or Email in a rule's block: on or off for the person, or on and locked on a required rule.
struct TeamNotifyYoursChip: View {
    let chip: TeamNotifyChip
    let action: () -> Void

    var body: some View {
        // TeamNotifyYoursView.swift: a locked chip is drawn as it is, on, rather than as a disabled button, which would
        // fade it as if it were off.
        if chip.locked {
            label
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isSelected)
        } else {
            Button(action: action) { label }
                .buttonStyle(.plain)
                .accessibilityAddTraits(chip.on ? [.isSelected, .isButton] : .isButton)
        }
    }

    private var label: some View {
        HStack(spacing: 6) {
            Image(systemName: TeamNotifyChannelSymbol.of(chip.channel))
                .foregroundColor(chip.on ? TeamSheetLook.accent : TeamSheetLook.detail)
            Text(verbatim: TeamNotifyRules.channelName(chip.channel))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                .foregroundColor(chip.on ? TeamSheetLook.text : TeamSheetLook.detail)
                .strikethrough(!chip.on, color: TeamSheetLook.detail)
            if chip.locked {
                Image(systemName: "lock.fill").font(.system(size: 11)).foregroundColor(TeamSheetLook.detail)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 7)
        .background(Capsule().fill(chip.on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
        .overlay(Capsule().strokeBorder(chip.on ? TeamSheetLook.accent : TeamSheetLook.separator,
                                        style: StrokeStyle(lineWidth: chip.on ? 1.5 : 1, dash: chip.on ? [] : [4, 3])))
    }
}

// MARK: - All Notifications

/// "From your team": every rule reaching the person, once, with the same chips, switch or lock as on a site.
struct TeamNotifyFromTeam: View {
    @ObservedObject var model: TeamNotifyYoursModel

    var body: some View {
        let reaching = model.version >= 0 ? TeamNotifyYours.reachingMe(model.feeds()) : []
        VStack(alignment: .leading, spacing: 10) {
            Label {
                Text(verbatim: NBLocalization.text("From your team").uppercased())
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
            } icon: {
                Image(systemName: "person.3.fill").font(.system(size: 11))
            }
            .foregroundColor(TeamSheetLook.detail)
            .accessibilityAddTraits(.isHeader)
            // TeamNotifyYoursView.swift: Mentions and stories sent to you choices (Step 17 Q7), always at the top of
            // "From your team" so teammates can control Phone/Browser/Email delivery even before any folder rule exists.
            TeamNoticeChoicesBlock()
            // TeamNotifyYoursView.swift: Schedules & alerts (Step 18 Q14), Weekly coverage report (Q11/Q12), and Personal quiet hours (Step 19).
            TeamScheduleNoticeChoicesBlock()
            TeamCoverageReportBlock()
            TeamPersonalQuietHoursBlock()
            ForEach(reaching, id: \.entry.ruleId) { item in
                TeamNotifyYoursBlock(model: model, entry: item.entry, all: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - Your checkup

/// The person's own row of the team's checkup: a cell for Phone, Browser and Email, their devices, this device's
/// line, and "Send yourself a test".
struct TeamNotifyOwnCheckupView: View {
    @ObservedObject var model: TeamNotifyYoursModel
    @Environment(\.horizontalSizeClass) private var sizeClass

    private var intro: some View {
        Text(verbatim: NBLocalization.text("How the team's notifications reach you, as your team's checkup shows it."))
            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
            .foregroundColor(TeamSheetLook.detail)
            .fixedSize(horizontal: false, vertical: true)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            switch model.checkup {
            case .hidden:
                EmptyView()
            case .loading:
                intro
                ProgressView().accessibilityLabel(Text(verbatim: NBLocalization.text("Loading...")))
            case let .quiet(sentence):
                Text(verbatim: sentence)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            case let .shown(cells, devices):
                intro
                if sizeClass == .regular {
                    HStack(alignment: .top, spacing: 10) { ForEach(cells, id: \.channel) { TeamNotifyOwnCellView(cell: $0) } }
                } else {
                    VStack(alignment: .leading, spacing: 8) { ForEach(cells, id: \.channel) { TeamNotifyOwnCellView(cell: $0) } }
                }
                TeamNotifyDeviceLineView(model: model)
                if let devices, !devices.isEmpty {
                    Text(verbatim: NBLocalization.text("Devices").uppercased())
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                    ForEach(Array(devices.enumerated()), id: \.offset) { _, device in
                        HStack(alignment: .top, spacing: 10) {
                            TeamNotifyMark(tone: device.tone)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: device.name).font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                Text(verbatim: device.platform).font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.detail)
                                Text(verbatim: device.reason).font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.detail).fixedSize(horizontal: false, vertical: true)
                                Text(verbatim: device.dates.joined(separator: " ")).font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.detail).fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
                Button { TeamNotifyYoursLinks.openTest() } label: {
                    Label(NBLocalization.text("Send yourself a test"), systemImage: "paperplane.fill")
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.accent)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One of the person's channels: its mark and word, its reason, the places they turned it off for, or that no rule
/// sends there.
struct TeamNotifyOwnCellView: View {
    let cell: TeamNotifyOwnCell

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            TeamNotifyMark(tone: cell.tone, size: 22)
            VStack(alignment: .leading, spacing: 3) {
                Label(TeamNotifyRules.channelName(cell.channel), systemImage: TeamNotifyChannelSymbol.of(cell.channel))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Text(verbatim: cell.word)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(cell.tone == .bad ? TeamSheetLook.refusal : TeamSheetLook.text)
                if let reason = cell.reason {
                    Text(verbatim: reason).font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail).fixedSize(horizontal: false, vertical: true)
                }
                if let dropped = cell.dropped {
                    Label(dropped, systemImage: "nosign")
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail).fixedSize(horizontal: false, vertical: true)
                }
                if !cell.used {
                    Text(verbatim: NBLocalization.text("No rule sends here."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(cell.tone == .bad ? TeamSheetLook.refusal.opacity(0.08) : TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .opacity(cell.used ? 1 : 0.6)
        .accessibilityElement(children: .combine)
    }
}

/// This device's line: what the system says about notifications from the app here, with a button that asks the
/// system in that tap when it never was, or opens the app's page in the system's Settings when they are turned off.
struct TeamNotifyDeviceLineView: View {
    @ObservedObject var model: TeamNotifyYoursModel

    var body: some View {
        let line = TeamNotifyYours.deviceLine(model.permission, idiom: UIDevice.current.userInterfaceIdiom,
                                              mac: ProcessInfo.processInfo.isMacCatalystApp)
        HStack(alignment: .top, spacing: 10) {
            TeamNotifyMark(tone: line.tone == .blank ? .off : line.tone, size: 22)
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: line.title).font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body)).foregroundColor(TeamSheetLook.text)
                Text(verbatim: line.sentence).font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail).fixedSize(horizontal: false, vertical: true)
                switch line.action {
                case .ask:
                    TeamButton(title: NBLocalization.text("Allow notifications"), style: .secondary) { model.ask() }
                case .settings:
                    TeamButton(title: NBLocalization.text("Open Settings"), style: .secondary) {
                        if let url = URL(string: UIApplication.openNotificationSettingsURLString) { UIApplication.shared.open(url) }
                    }
                case .none:
                    EmptyView()
                }
            }
            Spacer(minLength: 0)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}
