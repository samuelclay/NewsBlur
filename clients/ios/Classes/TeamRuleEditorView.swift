//
//  TeamRuleEditorView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamRuleEditorView.swift: the Notifications group of a team folder's settings and of one of its sites (reader_team.js
/// make_folder_notify_group), the same for everyone who gets the place, since anyone who gets it makes, changes and
/// removes its rule: who made and changed it, Notify with its estimate, and once it sends something who gets it, how,
/// whether teammates can turn it off, how often and who it reaches, then the way to remove it. Each change saves as it is
/// made (TeamRuleEditorModel). Also the site's own level inside a folder's settings, the bell on each site row, and the
/// Folders list's line. Rows stack one under another at every width, so an iPad's and the Mac's wider sheet only gives
/// the cards and chips more room on each line.

private enum TeamRuleLook {
    static let regular = TeamSheetLook.font("WhitneySSm-Book", 14, .callout)
    static let bold = TeamSheetLook.font("WhitneySSm-Medium", 14, .callout)

    /// Text joined onto a sentence's runs, in the same font, so it is not drawn at the larger body size.
    static func plain(_ text: String) -> AttributedString {
        var plain = AttributedString(text)
        plain.font = regular
        return plain
    }

    static func quiet(_ text: String, symbol: String? = nil) -> some View {
        HStack(alignment: .top, spacing: 6) {
            if let symbol {
                Image(systemName: symbol).font(.system(size: 12)).foregroundColor(TeamSheetLook.detail).padding(.top, 2)
                    .accessibilityHidden(true)
            }
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct TeamRuleGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var rules: TeamRuleEditorModel
    @ObservedObject var notify: TeamNotifyModel
    let team: TeamDialogTeam
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let place: TeamRulePlace

    static let anchor = "team-rule-group"

    private var fmt: TeamNotifyFormats { TeamNotifyFormats(now: notify.clock()) }
    private var busy: Bool { rules.busy.contains(place.key) }

    var body: some View {
        TeamGroup(title: place.isSite ? NBLocalization.text("Notifications for this site") : NBLocalization.text("Notifications")) {
            if notify.listing != nil {
                content
            } else if let error = notify.error {
                VStack(alignment: .leading, spacing: 10) {
                    TeamErrorText(text: error)
                    TeamButton(title: NBLocalization.text("Try again"), style: .primary) { rules.readRules(always: true) }
                }
                .padding(14)
            } else {
                ProgressView().frame(maxWidth: .infinity).padding(20)
            }
        }
        .id(Self.anchor)
        .accessibilityIdentifier("team-rule-group")
    }

    @ViewBuilder private var content: some View {
        let saved = rules.removing.contains(place.key) ? nil : rules.savedRule(place)
        let shown = rules.shown(place)
        let above = rules.ruleAbove(place)
        if let saved {
            provenance(saved)
            TeamRowDivider()
        }
        notifyRow(saved: saved, shown: shown, above: above)
        if let shown, shown.sends {
            TeamRowDivider()
            audienceRow(shown)
            TeamRowDivider()
            howRow(shown)
            // TeamRuleEditorView.swift: "Also post to" shows while the team's channel list was read, or while the rule
            // names channels, so they can be taken off on a server that can't list them now.
            let chips = rules.postChips(place)
            if notify.channels != nil || !chips.isEmpty {
                TeamRowDivider()
                postRow(chips)
            }
            TeamRowDivider()
            requiredRow(shown)
            TeamRowDivider()
            frequencyRow(shown)
            TeamRowDivider()
            escalateRow(shown)
            TeamRowDivider()
            TeamRuleActiveScheduleRow(rules: rules, place: place, shown: shown, disabled: busy || !team.isActive)
            if let saved, let reach = TeamNotifyRules.ruleReach(notify.checkup, rule: saved, fmt: fmt) {
                TeamRowDivider()
                reachRow(saved, reach)
            }
        }
        if let saved {
            TeamRowDivider()
            foot(saved, above: above)
        }
    }

    private var aboveName: (TeamNotifyRule?) -> String? {
        { above in above.map { TeamNotifyRules.placeName($0.place, top: team.name) } }
    }

    private func names(_ ids: [Int]) -> String {
        TeamReadStatus.listNames(listing.names(ids))
    }

    // MARK: Rows

    private func provenance(_ rule: TeamNotifyRule) -> some View {
        let lines = TeamNotifyRules.provenance(rule, fmt: fmt, note: rules.notes[rule.ruleId]) +
            [TeamSentence(format: NBLocalization.text("Anyone on the team can change it."), arguments: [])]
        let text = lines.dropFirst().reduce(lines[0].attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold)) { text, line in
            text + TeamRuleLook.plain(" ") + line.attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold)
        }
        return VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top, spacing: 8) {
                TeamNotifyFace(team: team, userId: rule.setBy?.userId, username: rule.setBy?.username ?? "?", size: 24)
                Text(text)
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            TeamButton(title: NBLocalization.text("See the Activity log"), style: .plain) { dialog.select(.activity) }
                .padding(.leading, 28)
        }
        .padding(14)
        .accessibilityIdentifier("team-rule-provenance")
    }

    private func notifyRow(saved: TeamNotifyRule?, shown: TeamRuleShown?, above: TeamNotifyRule?) -> some View {
        let site = place.isSite
        let aboveTitle = aboveName(above) ?? ""
        let names: ([Int]) -> String = { self.names($0) }
        // The web gives "Same as" the covering rule's sentences as a hover tip. Drawn here, they would repeat the note
        // under the cards while "Same as" is chosen, and the card's second line says "No team notifications" when
        // nothing covers the place, so the sentences show on the card only while the place has its own rule.
        let sameTip = shown == nil ? "" : above.map { TeamNotifyRules.ruleSentences($0, names: names).joined(separator: " ") } ?? ""
        let cards: [String: TeamOptionCard] = [
            "same": TeamOptionCard(value: "same", title: site ? NBLocalization.text("Same as the folder") :
                                    String(format: NBLocalization.text("Same as %@"), aboveTitle),
                                   tip: sameTip,
                                   symbol: "arrow.turn.left.up",
                                   detail: above.map { TeamNotifyRules.triggerWord($0.trigger) } ?? NBLocalization.text("No team notifications")),
            "off": TeamOptionCard(value: "off", title: site ? NBLocalization.text("Off for this site") :
                                    above != nil ? NBLocalization.text("Off in this folder") : NBLocalization.text("Off"),
                                  tip: above == nil ? (site ? NBLocalization.text("No team notifications for this site") :
                                    NBLocalization.text("No team notifications for this folder")) :
                                    String(format: site ? NBLocalization.text("Quiets the rule of %@ for this site only") :
                                        NBLocalization.text("Quiets the rule of %@ for this folder"), aboveTitle),
                                  symbol: "bell.slash"),
            "every": TeamOptionCard(value: "every", title: TeamNotifyRules.triggerWord("every"),
                                    tip: NBLocalization.text("Every story the team's training doesn't hide"), symbol: "bell"),
            "focus": TeamOptionCard(value: "focus", title: TeamNotifyRules.triggerWord("focus"),
                                    tip: NBLocalization.text("Stories the team's training puts in Focus, every story of a site the team likes included"),
                                    symbol: "scope"),
        ]
        let options = TeamNotifyRules.triggerValues(site: site, above: above != nil).compactMap { cards[$0] }
        let note: String? = {
            if shown?.trigger == "off" {
                return site ? NBLocalization.text("Off for this site, which quiets the rules of its folders here.") :
                    NBLocalization.text("Off for this folder and the folders inside it, which quiets the rules of the folders above it here.")
            }
            guard shown == nil, let above else { return nil }
            let covers = String(format: site ? NBLocalization.text("The rule of %@ covers this site.") :
                NBLocalization.text("The rule of %@ covers this folder."), aboveTitle)
            return ([covers] + TeamNotifyRules.ruleSentences(above, names: names)).joined(separator: " ")
        }()
        return TeamRow(title: NBLocalization.text("Notify"),
                       text: site ? String(format: NBLocalization.text("When %@ has a new story."), place.title) :
                        String(format: NBLocalization.text("When a new story arrives in %@ or the folders inside it."), place.title)) {
            TeamOptionCards(options: options,
                            selected: TeamNotifyRules.shownTrigger(shown, site: site, above: above != nil),
                            working: nil, disabled: busy) { rules.pickTrigger(place, $0) }
                .accessibilityIdentifier("team-rule-trigger")
            if let shown, shown.sends {
                estimate(shown)
            }
            if let note { TeamRuleLook.quiet(note) }
            if shown == nil && above == nil && !site {
                Text(TeamSentence(format: NBLocalization.text("No team notifications for %@ yet. Pick which stories send them, and who gets them comes next. Anyone on the team can set them."),
                                  arguments: [.name(place.title)]).attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 13, .caption),
                                                                              bold: TeamSheetLook.font("WhitneySSm-Medium", 13, .caption)))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if site, let note = siteFoldersNote { TeamRuleLook.quiet(note, symbol: "folder") }
            if let saved, rules.confirming == TeamRuleEditorModel.Confirming(key: place.key, fromFoot: false) { confirm(saved, above: above) }
            TeamErrorText(text: rules.refusal(place, row: "trigger"))
        }
    }

    private var siteFoldersNote: String? {
        guard let feedId = place.feedId, let site = folder.sites.first(where: { $0.feedId == feedId }) else { return nil }
        let titles = [folder.title] + site.alsoIn.compactMap { listing.folder($0)?.title }
        return TeamNotifyRules.siteFoldersNote(site: site.title, folders: titles)
    }

    /// The estimate under the cards. It keeps its height while it counts again: the last answer, dimmed.
    private func estimate(_ shown: TeamRuleShown) -> some View {
        let line = rules.estimateLine(place)
        return Group {
            if let line {
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: "clock").font(.system(size: 13)).foregroundColor(TeamSheetLook.accent).padding(.top, 1)
                        .accessibilityHidden(true)
                    Text(verbatim: line.text)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .opacity(line.current ? 1 : 0.55)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.updatesFrequently)
                .accessibilityIdentifier("team-rule-estimate")
            }
            // TeamRuleEditorView.swift: a site's "Only Focus stories" offers its trainer (TeamTraining.swift trainingLink).
            if let feedId = TeamTraining.trainingLink(place: place, shownTrigger: shown.trigger, estimate: rules.estimates[place.key]) {
                TeamButton(title: NBLocalization.text("Change the team's training"), style: .plain) {
                    TeamTrainingLink.openSiteTrainer(feedId)
                }
                .padding(.leading, 19)
                .accessibilityIdentifier("team-rule-training-link")
            }
        }
        .task(id: place.key + shown.estimateKey) { rules.wantEstimate(place) }
    }

    /// The people who get the place: for a site, everyone who gets any team folder holding it.
    private var placeFolders: [TeamListedFolder] {
        guard let feedId = place.feedId, let site = folder.sites.first(where: { $0.feedId == feedId }) else { return [folder] }
        return [folder] + site.alsoIn.compactMap { listing.folder($0) }
    }

    private func audienceRow(_ shown: TeamRuleShown) -> some View {
        let site = place.isSite
        let folders = placeFolders
        let people = listing.members.filter { member in folders.contains { TeamFolderRules.sees($0.effectiveAudience, member.userId) } }
        var assignees: [Int] = []
        for folder in folders { assignees += folder.assignees.filter { !assignees.contains($0) } }
        let assignedNames = names(assignees)
        let onDutyNames = names(folder.onDuty ?? [])
        return TeamRow(title: NBLocalization.text("Who gets them"),
                       text: String(format: site ? NBLocalization.text("Only teammates who get %@ can get its notifications.") :
                        NBLocalization.text("Only teammates who get %@ can get its notifications."), place.title)) {
            TeamOptionCards(options: [
                TeamOptionCard(value: "everyone", title: site ? NBLocalization.text("Everyone who gets this site") :
                                NBLocalization.text("Everyone who gets this folder"),
                               tip: site ? NBLocalization.text("Everyone who gets this site, and anyone who gets it later") :
                                NBLocalization.text("Everyone who gets this folder, and anyone who gets it later"),
                               symbol: "person.3.fill",
                               detail: TeamReadStatus.plural(NBLocalization.text("%@ teammates"), [NSNumber(value: people.count)])),
                TeamOptionCard(value: "assigned", title: NBLocalization.text("Assigned teammates"),
                               tip: NBLocalization.text("Whoever is assigned, as the assignments change"), symbol: "person.crop.circle.badge.checkmark",
                               detail: assignedNames.isEmpty ? NBLocalization.text("No one is assigned yet") : assignedNames),
                TeamOptionCard(value: "on_duty", title: NBLocalization.text("Whoever is on duty"),
                               tip: NBLocalization.text("Whoever is on shift or on rotation right now, falling back to assigned teammates during gaps"),
                               symbol: "clock.fill",
                               detail: onDutyNames.isEmpty ? NBLocalization.text("Falls back to assigned") : onDutyNames),
                TeamOptionCard(value: "chosen", title: NBLocalization.text("Chosen teammates"),
                               tip: NBLocalization.text("Only the teammates picked here"), symbol: "person.2.circle"),
            ], selected: shown.audience, working: nil, disabled: busy) { rules.pickAudience(place, $0) }
                .accessibilityIdentifier("team-rule-audience")
            if shown.audience == "chosen" {
                TeamFlowLayout {
                    ForEach(people) { member in
                        TeamPersonChip(name: member.username, on: shown.userIds.contains(member.userId), note: nil, disabled: busy) {
                            rules.togglePerson(place, member.userId)
                        }
                    }
                }
                .accessibilityIdentifier("team-rule-people")
                if shown.userIds.isEmpty {
                    TeamRuleLook.quiet(NBLocalization.text("Nothing changes until you choose someone."))
                }
            }
            TeamErrorText(text: rules.refusal(place, row: "audience"))
        }
    }

    private func howRow(_ shown: TeamRuleShown) -> some View {
        TeamRow(title: NBLocalization.text("How"),
                text: NBLocalization.text("Each teammate gets them on their own phone, browser and email. On optional rules each teammate can turn off the ones they don't want.")) {
            TeamFlowLayout {
                ForEach(TeamNotifyRules.channels, id: \.self) { channel in
                    TeamRuleChannelChip(channel: channel, on: shown.sends(channel), disabled: busy) { rules.toggleChannel(place, channel) }
                }
            }
            .accessibilityIdentifier("team-rule-channels")
            if !shown.phone && !shown.browser && !shown.email {
                TeamRuleLook.quiet(shown.channelIds.isEmpty ? NBLocalization.text("Nothing is sent until a way to send them is chosen.") :
                    NBLocalization.text("No teammate gets them. They only post to the channels chosen below."))
            }
            if shown.email {
                TeamRuleLook.quiet(NBLocalization.text("Email counts toward each teammate's 20 notification emails a day."), symbol: "envelope")
            }
            TeamErrorText(text: rules.refusal(place, row: "channels"))
        }
    }

    /// "Also post to" (reader_team.js make_rule_post_row): a chip for each of the team's channels, on when the rule
    /// posts there, each change saving the rule's whole list; with no channel connected, one line saying where they
    /// are added. Channels are connected on the web, so the app offers no way to add one here.
    private func postRow(_ chips: [TeamChannelChip]) -> some View {
        TeamRow(title: NBLocalization.text("Also post to"),
                text: chips.isEmpty ? nil : NBLocalization.text("A story is posted once to each channel, however many teammates get it. Posts follow How often.")) {
            if chips.isEmpty {
                TeamRuleLook.quiet(NBLocalization.text("No channel is connected yet."))
                    .accessibilityIdentifier("team-rule-post-none")
            } else {
                TeamFlowLayout {
                    ForEach(chips) { chip in
                        TeamRulePostChip(chip: chip, disabled: busy) { rules.toggleChannelPost(place, chip.channelId) }
                    }
                }
                .accessibilityIdentifier("team-rule-post")
            }
            TeamErrorText(text: rules.refusal(place, row: "post"))
            // TeamRuleEditorView.swift: "Add a channel" opens the Channels group's own, in the Notifications tab, while
            // the team's channel list says channels can be added.
            if notify.channels?.canChange == true {
                TeamButton(title: NBLocalization.text("Add a channel"), style: .plain) { dialog.openAddChannel() }
                    .accessibilityIdentifier("team-rule-post-add")
            }
        }
    }

    private func requiredRow(_ shown: TeamRuleShown) -> some View {
        TeamRow(title: NBLocalization.text("Can teammates turn them off?")) {
            TeamOptionCards(options: [
                TeamOptionCard(value: "optional", title: NBLocalization.text("Yes, it's up to each of them"),
                               tip: NBLocalization.text("Each teammate can turn it off, or turn off Phone, Browser or Email"), symbol: "switch.2"),
                TeamOptionCard(value: "required", title: NBLocalization.text("No, everyone gets them"),
                               tip: NBLocalization.text("On for everyone it reaches"), symbol: "lock.fill"),
            ], selected: shown.required ? "required" : "optional", working: nil, disabled: busy) { value in
                rules.pickRequired(place, value == "required")
            }
            .accessibilityIdentifier("team-rule-required")
            if shown.required {
                TeamRuleLook.quiet([NBLocalization.text("Anyone on the team can make it optional again. Everyone sees who did."),
                                    NBLocalization.text("A teammate can still block NewsBlur in their phone's settings, and the checkup shows it if they do.")]
                    .joined(separator: " "), symbol: "lock.fill")
            }
            TeamErrorText(text: rules.refusal(place, row: "required"))
        }
    }

    private func frequencyRow(_ shown: TeamRuleShown) -> some View {
        let chosen = NotificationFrequency(rawValue: shown.frequency) ?? .immediately
        return TeamRow(title: NBLocalization.text("How often"), text: NBLocalization.text("For each teammate.")) {
            TeamFlowLayout {
                ForEach(NotificationFrequency.allCases, id: \.rawValue) { option in
                    let on = option == chosen
                    Button { if !on { rules.pickFrequency(place, option.rawValue) } } label: {
                        Text(verbatim: option.title)
                            .font(TeamSheetLook.font(on ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(on ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                            .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .disabled(busy)
                    .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
                }
            }
            .opacity(busy ? 0.6 : 1)
            .accessibilityIdentifier("team-rule-frequency")
            if let sentence = chosen.sentence { TeamRuleLook.quiet(sentence) }
            TeamErrorText(text: rules.refusal(place, row: "frequency"))
        }
    }

    private func escalateRow(_ shown: TeamRuleShown) -> some View {
        let isPersonal = folder.readMode == "personal"
        let current = shown.escalateMinutes
        let choices: [(value: Int?, label: String)] = [
            (nil, NBLocalization.text("Off")),
            (5, NBLocalization.text("5 min")),
            (15, NBLocalization.text("15 min")),
            (30, NBLocalization.text("30 min")),
            (60, NBLocalization.text("60 min")),
        ]
        return TeamRow(title: NBLocalization.text("If nobody reads it"),
                       text: isPersonal
                        ? NBLocalization.text("Escalation isn't available on personal folders because reading is private.")
                        : NBLocalization.text("Notify teammates who see this folder if nobody on the team reads an immediate story in time.")) {
            TeamFlowLayout {
                ForEach(Array(choices.enumerated()), id: \.offset) { _, option in
                    let on = option.value == current
                    Button { if !on { rules.pickEscalate(place, option.value) } } label: {
                        Text(verbatim: option.label)
                            .font(TeamSheetLook.font(on ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(on ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                            .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .disabled(busy || isPersonal)
                    .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
                }
            }
            .opacity(busy || isPersonal ? 0.55 : 1)
            .accessibilityIdentifier("team-rule-escalate")
            if current != nil && shown.frequency != "immediately" {
                TeamRuleLook.quiet(NBLocalization.text("Escalation runs only on stories sent as they come."))
            }
            TeamErrorText(text: rules.refusal(place, row: "escalate"))
        }
    }

    private func reachRow(_ rule: TeamNotifyRule, _ reach: TeamNotifyReach) -> some View {
        let short = !reach.failing.isEmpty
        return TeamRow(title: NBLocalization.text("Reach")) {
            HStack(alignment: .top, spacing: 8) {
                TeamNotifyMark(tone: short ? .bad : .good, size: 16).padding(.top, 1)
                Text(verbatim: TeamNotifyRules.reachSentence(reach))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            TeamButton(title: NBLocalization.text("Open the checkup"), style: .plain) { dialog.openCheckup(ruleId: rule.ruleId) }
                .accessibilityIdentifier("team-rule-open-checkup")
            ForEach(reach.failing, id: \.person.userId) { missed in
                let own = missed.person.userId == dialog.viewer.userId
                HStack(alignment: .top, spacing: 8) {
                    TeamNotifyFace(team: team, userId: missed.person.userId, username: missed.person.username, size: 22)
                    Text(TeamNotifyRules.missedSentence(missed, own: own).attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold) +
                         TeamRuleLook.plain(" " + missed.reasons.joined(separator: " ")))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
            }
            if !reach.choices.isEmpty {
                let sentences = reach.choices.map { TeamNotifyRules.choiceSentence($0) }
                Text(sentences.dropFirst().reduce(sentences[0].attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold)) { text, line in
                    text + TeamRuleLook.plain(" ") + line.attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold)
                })
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityIdentifier("team-rule-reach")
    }

    private func foot(_ rule: TeamNotifyRule, above: TeamNotifyRule?) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            if rules.confirming == TeamRuleEditorModel.Confirming(key: place.key, fromFoot: true) {
                confirm(rule, above: above)
            } else {
                Button { rules.askRemove(place) } label: {
                    Label(NBLocalization.text("Remove these team notifications"), systemImage: "xmark.circle.fill")
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail)
                }
                .buttonStyle(.plain)
                .disabled(busy)
                .accessibilityIdentifier("team-rule-remove")
                TeamErrorText(text: rules.refusal(place, row: "remove"))
            }
        }
        .padding(14)
    }

    /// The question before removing, in place: what happens, then Remove or Cancel.
    private func confirm(_ rule: TeamNotifyRule, above: TeamNotifyRule?) -> some View {
        let question = TeamSentence(format: place.isSite ? NBLocalization.text("Remove the team notifications for %@ for everyone?") :
            NBLocalization.text("Remove the team notifications for %@ for everyone?"), arguments: [.name(place.title)])
        let reach = TeamNotifyRules.ruleReach(notify.checkup, rule: rule, fmt: fmt)
        return VStack(alignment: .leading, spacing: 8) {
            Text(question.attributed(regular: TeamRuleLook.regular, bold: TeamRuleLook.bold))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            TeamDetailLine(text: TeamNotifyRules.removeSentences(rule, reach: reach, aboveName: aboveName(above)).joined(separator: " "))
            HStack(spacing: 8) {
                TeamButton(title: NBLocalization.text("Remove"), style: .destructive, disabled: busy) { rules.confirmRemove(place) }
                    .accessibilityIdentifier("team-rule-remove-confirm")
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy) { rules.cancelRemove() }
            }
            TeamErrorText(text: rules.refusal(place, row: "remove"))
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.refusal.opacity(0.5), lineWidth: 1))
    }
}

/// Phone, Browser or Email in a rule's How, on or off.
struct TeamRuleChannelChip: View {
    let channel: String
    let on: Bool
    let disabled: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: TeamNotifyChannelSymbol.of(channel))
                    .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: TeamNotifyRules.channelName(channel))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                    .foregroundColor(TeamSheetLook.text)
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 13))
                    .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.separator)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Capsule().fill(on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
            .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: on ? 1.5 : 1))
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .opacity(disabled ? 0.6 : 1)
        .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
    }
}

/// A team channel in a rule's "Also post to", on or off, with "Paused" on a paused one.
struct TeamRulePostChip: View {
    let chip: TeamChannelChip
    let disabled: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: TeamAlertRules.channelKindSymbol(chip.kind))
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(chip.on ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: chip.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                    .foregroundColor(TeamSheetLook.text)
                if chip.paused {
                    Text(NBLocalization.text("Paused"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                        .foregroundColor(TeamSheetLook.refusal)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(TeamSheetLook.refusal.opacity(0.12)))
                }
                Image(systemName: chip.on ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 13))
                    .foregroundColor(chip.on ? TeamSheetLook.accent : TeamSheetLook.separator)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Capsule().fill(chip.on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
            .overlay(Capsule().stroke(chip.on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: chip.on ? 1.5 : 1))
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .opacity(disabled ? 0.6 : 1)
        .accessibilityAddTraits(chip.on ? [.isSelected, .isButton] : .isButton)
        .accessibilityIdentifier("team-rule-post-\(chip.channelId)")
    }
}

// MARK: - A site's own level

/// A site's own notifications inside its folder's settings: the way back one level, then the site's Notifications
/// group, which starts with "Same as the folder".
struct TeamSiteRuleView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let site: TeamListedSite
    let opened: TeamOpenFolder

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Button(action: model.backToList) {
                    HStack(spacing: 4) {
                        Image(systemName: "chevron.backward").font(.system(size: 14, weight: .semibold))
                        Text(NBLocalization.text("Folders")).font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    }
                    .foregroundColor(TeamSheetLook.accent)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(NBLocalization.text("Back to all team folders"))
                Text(verbatim: "›").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                Button(action: model.backFromSite) {
                    Text(verbatim: folder.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.accent)
                        .lineLimit(1)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(String(format: NBLocalization.text("Back to the settings of %@"), folder.title))
                .accessibilityIdentifier("team-site-rule-back")
            }
            HStack(spacing: 8) {
                Image(systemName: "dot.radiowaves.up.forward").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                Text(verbatim: site.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                    .accessibilityAddTraits(.isHeader)
            }
            if opened.fromNotifications {
                TeamButton(title: NBLocalization.text("Back to Notifications"), style: .plain, action: model.backToNotifications)
            }
        }
        .task(id: site.feedId) { dialog.rules.readRules(always: true) }
        if let folderId = folder.folderId {
            TeamRuleGroup(dialog: dialog, rules: dialog.rules, notify: dialog.notifications, team: team, listing: listing, folder: folder,
                          place: TeamRulePlace(folderId: folderId, feedId: site.feedId, title: site.title))
        }
    }
}

/// The bell on a site row of a folder's settings, with a few words when the site has a rule of its own, opening the
/// site's own level.
struct TeamSiteBell: View {
    @ObservedObject var rules: TeamRuleEditorModel
    @ObservedObject var notify: TeamNotifyModel
    @ObservedObject var model: TeamFoldersModel
    let place: TeamRulePlace

    var body: some View {
        let mark = TeamNotifyRules.siteMark(rules.savedRule(place))
        Button { model.openSite(place.feedId ?? 0) } label: {
            HStack(spacing: 4) {
                Image(systemName: mark == nil ? "bell" : "bell.fill")
                if let mark {
                    Text(verbatim: mark).font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                }
            }
            .foregroundColor(TeamSheetLook.accent)
            .frame(minWidth: 32, minHeight: 32)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(String(format: NBLocalization.text("Notifications for %@"), place.title))
        .accessibilityValue(mark ?? "")
        .accessibilityIdentifier("team-site-bell-\(place.feedId ?? 0)")
    }
}

/// The Folders list's line for a folder's notifications: what its rule sends, or "Same as" the folder whose rule covers
/// it, opening its settings at the Notifications group. Nothing for a folder no rule covers.
struct TeamFolderNotifyLine: View {
    @ObservedObject var notify: TeamNotifyModel
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let top: String

    var body: some View {
        if let rules = notify.listing?.rules, let line = TeamNotifyRules.folderListLine(rules, listing: listing, folder: folder, top: top) {
            Button { model.open(folder.folderId, fromCoverage: false, notify: true) } label: {
                Label(line, systemImage: "bell.fill")
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.accent)
            }
            .buttonStyle(.plain)
            .padding(.leading, 14 + CGFloat(min(TeamFolderRules.depth(folder), 4)) * 18 + 30)
            .padding(.bottom, 10)
            .accessibilityHint(String(format: NBLocalization.text("Notifications for %@"), folder.title))
            .accessibilityIdentifier("team-folder-notify-\(folder.key)")
        }
    }
}

/// Active-hours schedule editor row inside a rule's settings (Step 19: Mon..Sun bitmask, start/end time, timezone).
private struct TeamRuleActiveScheduleRow: View {
    @ObservedObject var rules: TeamRuleEditorModel
    let place: TeamRulePlace
    let shown: TeamRuleShown
    let disabled: Bool

    @State private var enabled = false
    @State private var days = TeamAlertRules.weekdaysMask
    @State private var startMinute = 9 * 60
    @State private var endMinute = 17 * 60
    @State private var timezone = TimeZone.current.identifier
    @State private var validationError: String?
    @State private var initialized = false

    var body: some View {
        TeamRow(title: NBLocalization.text("Active hours"),
                text: NBLocalization.text("Hold stories outside these hours and deliver them as a summary when the window opens.")) {
            Toggle(isOn: Binding(
                get: { enabled },
                set: { next in
                    validationError = nil
                    enabled = next
                    if !next {
                        if shown.activeSchedule != nil {
                            rules.pickActiveSchedule(place, nil)
                        }
                    } else if shown.activeSchedule == nil {
                        days = TeamAlertRules.weekdaysMask
                        startMinute = 9 * 60
                        endMinute = 17 * 60
                        timezone = TimeZone.current.identifier
                    }
                }
            )) {
                Text(NBLocalization.text("Only send during active hours"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
            }
            .tint(TeamSheetLook.accent)
            .disabled(disabled)
            .accessibilityIdentifier("team-rule-active-hours-toggle")

            if let saved = shown.activeSchedule {
                Text(verbatim: TeamAlertRules.activeScheduleSummary(saved))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                    .foregroundColor(TeamSheetLook.accent)
            }

            if enabled {
                VStack(alignment: .leading, spacing: 10) {
                    TeamFieldLabel(text: NBLocalization.text("Days"))
                    TeamFlowLayout(spacing: 6) {
                        ForEach(TeamAlertRules.dayEntries, id: \.bit) { day in
                            let on = (days & day.bit) != 0
                            Button {
                                validationError = nil
                                days ^= day.bit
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
                            .disabled(disabled)
                            .accessibilityLabel(Text(verbatim: day.full))
                            .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
                        }
                    }
                    .accessibilityIdentifier("team-rule-active-days")

                    HStack(spacing: 14) {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Start"))
                            DatePicker(
                                NBLocalization.text("Start"),
                                selection: Binding(
                                    get: { TeamAlertRules.minuteToDate(startMinute) },
                                    set: { validationError = nil; startMinute = TeamAlertRules.dateToMinute($0) }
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
                                    set: { validationError = nil; endMinute = TeamAlertRules.dateToMinute($0) }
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

                    TeamErrorText(text: validationError)
                    HStack(spacing: 8) {
                        TeamButton(title: NBLocalization.text("Save active hours"), style: .primary, disabled: disabled) {
                            if let err = TeamAlertRules.validateActiveSchedule(days: days, startMinute: startMinute,
                                                                               endMinute: endMinute, timezone: timezone) {
                                validationError = err
                                return
                            }
                            validationError = nil
                            let schedule = TeamActiveSchedule(days: days, startMinute: startMinute,
                                                              endMinute: endMinute, timezone: timezone)
                            rules.pickActiveSchedule(place, schedule)
                        }
                        .accessibilityIdentifier("team-rule-active-save")
                        if shown.activeSchedule != nil {
                            TeamButton(title: NBLocalization.text("Clear"), style: .plain, disabled: disabled) {
                                validationError = nil
                                enabled = false
                                rules.pickActiveSchedule(place, nil)
                            }
                        }
                    }
                }
                .padding(.top, 4)
            }
            TeamErrorText(text: rules.refusal(place, row: "active_schedule"))
        }
        .onAppear { syncFromShown(force: !initialized) }
        .onChange(of: shown.activeSchedule) { _, _ in syncFromShown(force: true) }
    }

    private func syncFromShown(force: Bool) {
        guard force else { return }
        initialized = true
        if let sched = shown.activeSchedule {
            enabled = true
            days = sched.days
            startMinute = sched.startMinute
            endMinute = sched.endMinute
            timezone = sched.timezone
        } else {
            enabled = false
        }
    }
}
