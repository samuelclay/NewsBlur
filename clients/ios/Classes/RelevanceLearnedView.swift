//
//  RelevanceLearnedView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// RelevanceLearnedView.swift: the colors relevance's screens (this file and RelevanceWhy.swift) take beside
/// AICreditsPalette's (AICreditsView.swift), in all four themes: secondary text, the amber of a warning, the red of a
/// dislike or a destructive action, and the paused notice's text and fill.
enum RelevancePalette {
    static var secondaryText: Color { Color.themed([0x6E6E73, 0x8B7B6B, 0xAEAEB2, 0x98989D]) }
    static var amber: Color { Color.themed([0xE59A2F, 0xD98C24, 0xD9973A, 0xD9973A]) }
    static var red: Color { Color.themed([0xD9534F, 0xC9483F, 0xD8605C, 0xD8605C]) }
    static var pausedText: Color { Color.themed([0x8A1F1F, 0x8A1F1F, 0xFFC2C2, 0xFFC2C2]) }
    static var pausedBackground: Color { Color.themed([0xFDE7E7, 0xF6DCD3, 0x4F2A2A, 0x3D2020]) }
}

/// RelevanceLearnedView.swift: "What relevance has learned", the screen where a person reviews what relevance learned
/// from them (RelevanceLearnedModel.swift holds its state, RelevanceLearned.swift its rules). For someone on a team, a
/// Yours | team switch at the top says whose relevance each side is and who teaches it. Under it the header card, then
/// four tabs in the web's order: Interests (the one it opens on), More and less, What you taught, Sites; and Reset at
/// the foot for the side shown. It opens from the list's options beside the Relevance choice
/// (FeedDetailObjCViewController.m), from the settings menu (FeedsObjCViewController.m), from "Why it's here"
/// (RelevanceWhy.swift) and from the first run card of a list in relevance order (RelevanceViews.swift).
struct RelevanceLearnedView: View {
    typealias Rules = RelevanceLearnedRules

    /// RelevanceLearnedView.swift: a label on a pill filled with the link color, which is light in Medium and Dark.
    static var onLink: Color { Color.themed([0xFFFFFF, 0xFFFFFF, 0x1C1C1E, 0x111111]) }

    @ObservedObject var model: RelevanceLearnedModel
    var close: () -> Void
    var openLink: (URL) -> Void
    var trainSite: (String) -> Void

    var body: some View {
        VStack(spacing: 0) {
            titleBar
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if model.onTeam { scopeSwitch }
                    headerCard
                    tabBar
                    tabContent
                    footer
                }
                .padding(16)
                .frame(maxWidth: 680, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .background(AICreditsPalette.background.ignoresSafeArea())
        .environment(\.layoutDirection, NBLocalization.isRightToLeft ? .rightToLeft : .leftToRight)
        .onAppear { model.show() }
    }

    var titleBar: some View {
        HStack {
            Button(NBLocalization.text("Done"), action: close)
                .foregroundColor(AICreditsPalette.link)
                .accessibilityIdentifier("relevance-learned-done")
            Spacer()
            Text(NBLocalization.text("What relevance has learned"))
                .font(.headline)
                .foregroundColor(AICreditsPalette.text)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            Spacer()
            Button(NBLocalization.text("Done"), action: {}).hidden()
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(AICreditsPalette.headerBackground)
    }

    // MARK: - The switch and the header

    var scopeSwitch: some View {
        VStack(alignment: .leading, spacing: 6) {
            Picker(NBLocalization.text("Whose relevance"), selection: Binding(get: { model.scope }, set: { model.choose(scope: $0) })) {
                Text(NBLocalization.text("Yours")).tag(Rules.personal)
                Text(model.teamName ?? "").tag(Rules.team)
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("relevance-learned-scope")
            Text(Rules.sideNote(model.scope))
                .font(.system(size: 13))
                .foregroundColor(RelevancePalette.secondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder var headerCard: some View {
        let profile = model.profile()
        if !profile.loaded {
            card {
                if let error = profile.error {
                    errorLine(error, retry: profile.retry ? { model.loadProfile(model.scope) } : nil)
                } else {
                    ProgressView().frame(maxWidth: .infinity)
                }
            }
        } else if let header = model.header(), header.title != nil || !header.meta.isEmpty || header.status != nil {
            card {
                VStack(alignment: .leading, spacing: 6) {
                    if let title = header.title {
                        Text(title).font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    ForEach([header.text, header.people].compactMap { $0 }, id: \.self) { line in
                        secondary(line)
                    }
                    if !header.meta.isEmpty { secondary(header.meta.joined(separator: " · ")) }
                    if let status = header.status {
                        HStack(alignment: .top, spacing: 6) {
                            if header.statusKind == "rebuilding" {
                                ProgressView().controlSize(.mini)
                            } else {
                                Image(systemName: "exclamationmark.triangle").foregroundColor(RelevancePalette.amber)
                            }
                            secondary(status)
                        }
                    }
                }
                .accessibilityIdentifier(header.nothing ? "relevance-learned-nothing" : "relevance-learned-header")
            }
        }
    }

    var tabBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(Rules.tabs(), id: \.name) { tab in
                    Button(tab.title) { model.choose(tab: tab.name) }
                        .font(.system(size: 14, weight: model.tab == tab.name ? .semibold : .regular))
                        .foregroundColor(model.tab == tab.name ? Self.onLink : AICreditsPalette.text)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 7)
                        .background(Capsule().fill(model.tab == tab.name ? AICreditsPalette.link : AICreditsPalette.card))
                        .accessibilityIdentifier("relevance-learned-tab-" + tab.name)
                }
            }
        }
    }

    @ViewBuilder var tabContent: some View {
        switch model.tab {
        case "votes": votesTab
        case "taught": taughtTab
        case "sites": sitesTab
        default: interestsTab
        }
    }

    // MARK: - Interests

    @ViewBuilder var interestsTab: some View {
        let list = model.list(Rules.interestsList)
        if let waiting = waiting([list], kinds: [Rules.interestsList]) {
            waiting
        } else {
            let state = model.interestState()
            let groups = Rules.interestGroups(list.interests, pending: state.pending)
            if let resting = Rules.interestsResting(list.matching, scope: model.scope, now: Date()) {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "pause.circle").foregroundColor(RelevancePalette.pausedText)
                    Text(resting).font(.system(size: 14)).foregroundColor(RelevancePalette.pausedText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(12)
                // RelevanceLearnedView.swift: as wide as the cards below it (rowCard).
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10).fill(RelevancePalette.pausedBackground))
                .accessibilityIdentifier("relevance-interests-resting")
            }
            secondary(Rules.interestsNote(model.scope))
            group(model.scope == Rules.team ? NBLocalization.text("The team's interests") : NBLocalization.text("Your interests")) {
                if groups.listed.isEmpty {
                    rowCard { secondary(Rules.interestsEmpty(list.learning, scope: model.scope)) }
                        .accessibilityIdentifier("relevance-interests-empty")
                }
                ForEach(groups.listed, id: \.id) { row in interestRow(row, state: state) }
                addRow(list, state: state)
            }
            if !groups.removed.isEmpty {
                group(NBLocalization.text("Removed")) {
                    Button(Rules.removedToggle(count: groups.removed.count, open: state.removedOpen)) { model.toggleRemoved() }
                        .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                        .accessibilityIdentifier("relevance-interests-removed-toggle")
                    if state.removedOpen {
                        ForEach(groups.removed, id: \.id) { row in removedRow(row, state: state) }
                    }
                }
            }
            if let credits = Rules.interestsCredits(list.matching, onTeam: model.onTeam) {
                group(credits.title) {
                    ForEach(credits.rows, id: \.title) { row in
                        rowCard {
                            HStack {
                                Text(row.title).font(.system(size: 14)).foregroundColor(AICreditsPalette.text)
                                Spacer()
                                Text(row.amount).font(.system(size: 14, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                            }
                        }
                    }
                    if let note = credits.note { secondary(note) }
                }
                .accessibilityIdentifier("relevance-interests-credits")
            }
        }
    }

    func interestRow(_ row: RelevanceInterestRow, state: RelevanceInterestState) -> some View {
        let view = Rules.interestView(row, viewerId: model.viewerId, scope: model.scope)
        let busy = state.pending != nil
        let draft = state.editing[row.id]
        let open = state.evidenceOpen.contains(row.id)
        return rowCard {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    Text(row.label).font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                    if view.status == "paused" { tag(NBLocalization.text("Paused")) }
                    if view.status == "not_counting" { tag(NBLocalization.text("Not counting")) }
                }
                if let draft {
                    editor(row, draft: draft, state: state)
                } else if !row.description.isEmpty {
                    Text(row.description).font(.system(size: 14)).foregroundColor(RelevancePalette.secondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let note = view.note { secondary(note) }
                HStack(spacing: 6) {
                    secondary(view.who.joined(separator: " · "))
                    if !view.evidence.isEmpty {
                        Button(Rules.evidenceToggle(count: view.evidence.count, open: open)) { model.toggleEvidence(row.id) }
                            .font(.system(size: 13)).foregroundColor(AICreditsPalette.link)
                    }
                }
                rowNote(RelevanceLearnedModel.noteKey(model.scope, interest: row.id))
                if open { evidence(view) }
                choices(direction: row.direction, strength: row.strength, busy: busy,
                        direction: { model.editInterest(row.id, direction: $0) },
                        strength: { model.editInterest(row.id, strength: $0) })
                HStack(spacing: 16) {
                    if draft == nil {
                        Button(NBLocalization.text("Edit")) { model.openEditor(row.id) }
                    }
                    Button(row.paused ? NBLocalization.text("Resume") : NBLocalization.text("Pause")) {
                        model.changeInterest(row.id, action: row.paused ? "resume" : "pause")
                    }
                    Button(NBLocalization.text("Remove")) { model.changeInterest(row.id, action: "remove") }
                }
                .font(.system(size: 14))
                .foregroundColor(AICreditsPalette.link)
                .disabled(busy)
            }
            .opacity(view.counts ? 1 : 0.7)
        }
        .accessibilityIdentifier("relevance-interest-" + row.id)
    }

    func editor(_ row: RelevanceInterestRow, draft: RelevanceInterestState.Draft, state: RelevanceInterestState) -> some View {
        let saving = state.pending?.interestId == row.id && (state.pending?.label != nil || state.pending?.description != nil)
        return VStack(alignment: .leading, spacing: 6) {
            Text(NBLocalization.text("Label")).font(.system(size: 12)).foregroundColor(RelevancePalette.secondaryText)
            TextField("", text: Binding(get: { draft.label }, set: { model.updateEditor(row.id, label: $0) }))
                .textFieldStyle(.roundedBorder)
                .disabled(saving)
            Text(NBLocalization.text("Description")).font(.system(size: 12)).foregroundColor(RelevancePalette.secondaryText)
            TextField("", text: Binding(get: { draft.description }, set: { model.updateEditor(row.id, description: $0) }),
                      axis: .vertical)
                .lineLimit(2...4)
                .textFieldStyle(.roundedBorder)
                .disabled(saving)
            HStack(spacing: 10) {
                Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) { model.saveEditor(row.id) }
                    .buttonStyle(.borderedProminent)
                    .tint(AICreditsPalette.green)
                    .disabled(state.pending != nil)
                Button(NBLocalization.text("Cancel")) { model.closeEditor(row.id) }
                    .buttonStyle(.bordered)
                    .disabled(saving)
            }
            .font(.system(size: 14))
        }
    }

    func evidence(_ view: RelevanceInterestView) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(view.evidence.enumerated()), id: \.offset) { _, story in
                VStack(alignment: .leading, spacing: 2) {
                    storyTitle(story.title, permalink: story.permalink)
                    HStack(spacing: 6) {
                        secondary(story.said)
                        if story.against { tag(NBLocalization.text("Against this interest")) }
                    }
                }
            }
        }
        .padding(.leading, 8)
    }

    func choices(direction: Int, strength: Int, busy: Bool, direction setDirection: @escaping (Int) -> Void,
                 strength setStrength: @escaping (Int) -> Void) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 8) { directionPicker(direction, setDirection); strengthPicker(strength, setStrength) }
            VStack(alignment: .leading, spacing: 8) { directionPicker(direction, setDirection); strengthPicker(strength, setStrength) }
        }
        .disabled(busy)
    }

    func directionPicker(_ value: Int, _ set: @escaping (Int) -> Void) -> some View {
        Picker(NBLocalization.text("More or Less"), selection: Binding(get: { value }, set: set)) {
            Text(NBLocalization.text("More")).tag(1)
            Text(NBLocalization.text("Less")).tag(-1)
        }
        .pickerStyle(.segmented)
        .fixedSize()
    }

    func strengthPicker(_ value: Int, _ set: @escaping (Int) -> Void) -> some View {
        Picker(NBLocalization.text("Strength"), selection: Binding(get: { value }, set: set)) {
            ForEach(Rules.strengthChoices(), id: \.value) { choice in Text(choice.title).tag(choice.value) }
        }
        .pickerStyle(.segmented)
        .fixedSize()
    }

    func addRow(_ list: RelevanceLearnedList, state: RelevanceInterestState) -> some View {
        let adding = state.pending?.action == "add"
        let title = NBLocalization.text("Add an interest in your own words")
        return rowCard {
            VStack(alignment: .leading, spacing: 8) {
                Text(title).font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                secondary(Rules.addHint(list.learning))
                TextField(NBLocalization.text("For example: city council meetings"),
                          text: Binding(get: { state.addText }, set: { model.updateAdd(text: $0) }))
                    .textFieldStyle(.roundedBorder)
                    .disabled(adding)
                    .accessibilityLabel(title)
                    .accessibilityIdentifier("relevance-interest-add-text")
                rowNote(RelevanceLearnedModel.noteKey(model.scope, interest: nil))
                choices(direction: state.addDirection, strength: state.addStrength, busy: adding,
                        direction: { model.updateAdd(direction: $0) }, strength: { model.updateAdd(strength: $0) })
                Button(adding ? NBLocalization.text("Adding...") : NBLocalization.text("Add")) { model.add() }
                    .buttonStyle(.borderedProminent)
                    .tint(AICreditsPalette.green)
                    .disabled(state.pending != nil)
                    .accessibilityIdentifier("relevance-interest-add")
            }
        }
    }

    func removedRow(_ row: RelevanceInterestRow, state: RelevanceInterestState) -> some View {
        let view = Rules.interestView(row, viewerId: model.viewerId, scope: model.scope)
        return rowCard {
            VStack(alignment: .leading, spacing: 6) {
                Text(row.label).font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                if !row.description.isEmpty { secondary(row.description) }
                if let note = view.note { secondary(note) }
                secondary(view.who.joined(separator: " · "))
                rowNote(RelevanceLearnedModel.noteKey(model.scope, interest: row.id))
                Button(NBLocalization.text("Restore")) { model.changeInterest(row.id, action: "restore") }
                    .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                    .disabled(state.pending != nil)
            }
            .opacity(0.8)
        }
    }

    // MARK: - More and less

    @ViewBuilder var votesTab: some View {
        let list = model.list(Rules.history)
        if let waiting = waiting([list], kinds: [Rules.history]) {
            waiting
        } else {
            if list.restarted { secondary(Rules.restartedNotice()) }
            if list.presses.isEmpty && !list.hasMore {
                emptyCard(Rules.emptyText("votes", scope: model.scope))
            }
            ForEach(Rules.pressGroups(list.presses, now: Date()), id: \.title) { section in
                group(section.title) {
                    ForEach(section.rows, id: \.storyHash) { row in pressRow(row) }
                }
            }
            showMore(list, kind: Rules.history)
        }
    }

    func pressRow(_ row: RelevancePressRow) -> some View {
        let cleared = row.value == 0
        let meta = [Rules.whenLabel(row.date, now: Date()),
                    model.scope == Rules.team ? Rules.whoPressed(row, viewerId: model.viewerId) : ""].filter { !$0.isEmpty }
        return rowCard {
            VStack(alignment: .leading, spacing: 8) {
                storyTitle(row.title, permalink: row.permalink)
                HStack(spacing: 6) {
                    secondary(meta.joined(separator: " · "))
                    if row.storyGone == true || model.titleOf(row.feedId) == nil { tag(NBLocalization.text("No longer in your feeds")) }
                }
                rowNote(RelevanceLearnedModel.pressNoteKey(model.scope, row.storyHash))
                HStack(spacing: 8) {
                    pressButton(more: true, pressed: row.value > 0) { model.press(row.storyHash, pressed: 1) }
                    pressButton(more: false, pressed: row.value < 0) { model.press(row.storyHash, pressed: -1) }
                    Spacer()
                    Button(cleared ? NBLocalization.text("Cleared") : NBLocalization.text("Clear")) { model.clearPress(row.storyHash) }
                        .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                        .disabled(cleared)
                }
            }
            .opacity(cleared ? 0.6 : 1)
        }
        .accessibilityIdentifier("relevance-press-" + row.storyHash)
    }

    func pressButton(more: Bool, pressed: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(more ? NBLocalization.text("More") : NBLocalization.text("Less"),
                  systemImage: more ? "arrow.up.circle" : "arrow.down.circle")
                .font(.system(size: 13, weight: pressed ? .semibold : .regular))
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .foregroundColor(pressed ? Self.onLink : AICreditsPalette.text)
                .background(Capsule().fill(pressed ? AICreditsPalette.link : AICreditsPalette.track))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(more ? NBLocalization.text("More like this") : NBLocalization.text("Less like this"))
        .accessibilityAddTraits(pressed ? .isSelected : [])
    }

    // MARK: - What you taught

    @ViewBuilder var taughtTab: some View {
        let pressKind = Rules.pressList("taught", scope: model.scope)
        let presses = model.list(pressKind)
        let list = model.list(Rules.contributions)
        secondary(Rules.taughtNote(model.scope))
        if let waiting = waiting([presses, list], kinds: [pressKind, Rules.contributions]) {
            waiting
        } else {
            if list.restarted { secondary(Rules.restartedNotice()) }
            let taught = Rules.taughtPresses(presses, viewerId: model.viewerId, scope: model.scope)
            let groups = Rules.taughtGroups(list.contributions)
            if taught.rows.isEmpty && taught.complete && list.contributions.isEmpty && !list.hasMore {
                emptyCard(Rules.emptyText("taught", scope: model.scope))
            } else {
                group(model.scope == Rules.team ? NBLocalization.text("Your presses") : NBLocalization.text("Presses")) {
                    if taught.rows.isEmpty { secondary(NBLocalization.text("No presses yet.")) }
                    ForEach(taught.rows, id: \.storyHash) { row in taughtPressRow(row) }
                    if let link = Rules.allPressesLink(count: taught.count, complete: taught.complete) {
                        Button(link) { model.choose(tab: "votes") }.font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                    }
                }
                if !groups.saves.isEmpty {
                    group(model.scope == Rules.team ? NBLocalization.text("Your saves and shares on team folders") :
                        NBLocalization.text("Saves and shares")) {
                        ForEach(groups.saves, id: \.key) { row in contributionRow(row) }
                    }
                }
                if !groups.opened.isEmpty {
                    group(model.scope == Rules.team ? NBLocalization.text("Stories you opened on team folders") :
                        NBLocalization.text("Stories you opened")) {
                        ForEach(groups.opened, id: \.key) { row in contributionRow(row) }
                    }
                }
                showMore(list, kind: Rules.contributions)
            }
        }
    }

    func taughtPressRow(_ row: RelevancePressRow) -> some View {
        rowCard {
            VStack(alignment: .leading, spacing: 6) {
                storyTitle(row.title, permalink: row.permalink)
                if row.value == 0 {
                    removedLine { model.removePress(row.storyHash, restore: true) }
                } else {
                    HStack {
                        tag(row.value > 0 ? NBLocalization.text("More like this") : NBLocalization.text("Less like this"))
                        secondary(Rules.whenLabel(row.date, now: Date()))
                        Spacer()
                        Button(NBLocalization.text("Remove")) { model.removePress(row.storyHash, restore: false) }
                            .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                    }
                }
                rowNote(RelevanceLearnedModel.pressNoteKey(model.scope, row.storyHash))
            }
        }
    }

    func contributionRow(_ row: RelevanceContributionRow) -> some View {
        rowCard {
            VStack(alignment: .leading, spacing: 6) {
                storyTitle(row.title, permalink: row.permalink)
                if row.excluded {
                    removedLine { model.removeContribution(row, restore: true) }
                } else {
                    HStack {
                        tag(Rules.contributionLabel(row))
                        secondary(Rules.whenLabel(row.date, now: Date()))
                        Spacer()
                        Button(NBLocalization.text("Remove")) { model.removeContribution(row, restore: false) }
                            .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                    }
                }
                rowNote(RelevanceLearnedModel.contributionNoteKey(model.scope, row.key))
            }
        }
        .accessibilityIdentifier("relevance-contribution-" + row.key)
    }

    func removedLine(undo: @escaping () -> Void) -> some View {
        HStack {
            secondary(NBLocalization.text("Removed. It no longer teaches relevance."))
            Spacer()
            Button(NBLocalization.text("Undo"), action: undo).font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
        }
    }

    // MARK: - Sites

    @ViewBuilder var sitesTab: some View {
        let list = model.list(Rules.sitesList)
        secondary(Rules.sitesNote(model.scope))
        if let waiting = waiting([list], kinds: [Rules.sitesList]) {
            waiting
        } else {
            if list.restarted { secondary(Rules.restartedNotice()) }
            if list.sites.isEmpty && !list.hasMore {
                emptyCard(Rules.emptyText("sites", scope: model.scope))
            }
            let groups = Rules.siteGroups(list.sites)
            if !groups.up.isEmpty {
                group(NBLocalization.text("Ranked up")) { ForEach(groups.up, id: \.feedId) { siteRow($0, list: list) } }
            }
            if !groups.down.isEmpty {
                group(NBLocalization.text("Ranked down")) { ForEach(groups.down, id: \.feedId) { siteRow($0, list: list) } }
            }
            showMore(list, kind: Rules.sitesList)
        }
    }

    func siteRow(_ row: RelevanceSiteRow, list: RelevanceLearnedList) -> some View {
        let followed = model.titleOf(row.feedId)
        let up = row.direction > 0
        let facts = RelevanceWhyRules.siteFacts(row.facts)
        return rowCard {
            VStack(alignment: .leading, spacing: 6) {
                Text(followed ?? list.feeds[row.feedId] ?? "")
                    .font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                if !facts.isEmpty { secondary(facts) }
                GeometryReader { geometry in
                    ZStack(alignment: .leading) {
                        Capsule().fill(AICreditsPalette.track)
                        Capsule().fill(up ? AICreditsPalette.link : RelevancePalette.secondaryText)
                            .frame(width: geometry.size.width * CGFloat(Rules.barWidth(row.affinity)) / 100)
                    }
                }
                .frame(height: 6)
                .accessibilityLabel(up ? NBLocalization.text("Ranks its stories up") : NBLocalization.text("Ranks its stories down"))
                if followed == nil {
                    tag(NBLocalization.text("No longer in your feeds"))
                } else {
                    Button(NBLocalization.text("Train this site")) { trainSite(row.feedId) }
                        .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
                }
            }
        }
    }

    // MARK: - Reset

    @ViewBuilder var footer: some View {
        let profile = model.profile()
        let state = model.resetState()
        let isTeam = model.scope == Rules.team
        if !(profile.loaded && (profile.answer?["exists"] as? Bool) == false) {
            Divider()
            if !state.asking {
                VStack(alignment: .leading, spacing: 4) {
                    Button {
                        model.askReset()
                    } label: {
                        Label(isTeam ? NBLocalization.text("Reset the team's relevance") : NBLocalization.text("Reset relevance"),
                              systemImage: "arrow.counterclockwise")
                    }
                    .font(.system(size: 14)).foregroundColor(RelevancePalette.red)
                    .accessibilityIdentifier("relevance-reset")
                    secondary(state.done ?? NBLocalization.text("Resetting forgets presses and what relevance learned, never training."))
                }
            } else {
                let presses = profile.loaded && (profile.answer?["exists"] as? Bool) == true ?
                    max(0, (TeamReadStatus.intValue(profile.answer?["presses"]) ?? 0) + profile.pressDelta) : nil
                let question = Rules.resetQuestion(scope: model.scope, presses: presses,
                                                   teamName: model.teamName ?? profile.answer?["team_name"] as? String)
                card {
                    VStack(alignment: .leading, spacing: 8) {
                        Label(question.question, systemImage: "exclamationmark.triangle")
                            .font(.system(size: 15, weight: .semibold)).foregroundColor(AICreditsPalette.text)
                        Text(question.text).font(.system(size: 14)).foregroundColor(AICreditsPalette.text)
                            .fixedSize(horizontal: false, vertical: true)
                        secondary(Rules.resetPrompt())
                        TextField("", text: Binding(get: { state.word }, set: { model.typeReset($0) }))
                            .textFieldStyle(.roundedBorder)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .disabled(state.busy)
                            .environment(\.layoutDirection, .leftToRight)
                            .accessibilityIdentifier("relevance-reset-word")
                        if let error = state.error { Text(error).font(.system(size: 13)).foregroundColor(AICreditsPalette.errorText) }
                        HStack(spacing: 10) {
                            Button(state.busy ? NBLocalization.text("Resetting...") : NBLocalization.text("Reset")) { model.confirmReset() }
                                .buttonStyle(.borderedProminent).tint(RelevancePalette.red).disabled(state.busy)
                                .accessibilityIdentifier("relevance-reset-confirm")
                            Button(NBLocalization.text("Cancel")) { model.cancelReset() }
                                .buttonStyle(.bordered).disabled(state.busy)
                                .accessibilityIdentifier("relevance-reset-cancel")
                        }
                    }
                }
            }
        }
    }

    // MARK: - Pieces

    /// A tab's lists while any is loading or failed: the spinner, or the first error with Try again.
    func waiting(_ lists: [RelevanceLearnedList], kinds: [String]) -> AnyView? {
        if let index = lists.firstIndex(where: { !$0.loaded && $0.error != nil }) {
            let list = lists[index]
            return AnyView(errorLine(list.error ?? "", retry: list.retry ? { model.load(kinds[index], more: false, scope: model.scope) } : nil))
        }
        if lists.contains(where: { !$0.loaded }) { return AnyView(ProgressView().frame(maxWidth: .infinity).padding(.vertical, 20)) }
        return nil
    }

    @ViewBuilder func showMore(_ list: RelevanceLearnedList, kind: String) -> some View {
        if list.hasMore || (list.loaded && list.retry) {
            if let error = list.error { secondary(error) }
            Button(list.loading ? NBLocalization.text("Loading...") : NBLocalization.text("Show more")) {
                model.load(kind, more: true, scope: model.scope)
            }
            .font(.system(size: 14)).foregroundColor(AICreditsPalette.link)
            .disabled(list.loading)
        }
    }

    @ViewBuilder func rowNote(_ key: String) -> some View {
        if let note = model.notes[key] {
            HStack(spacing: 8) {
                Text(note.text).font(.system(size: 13))
                    .foregroundColor(note.failed ? AICreditsPalette.errorText : AICreditsPalette.green)
                    .fixedSize(horizontal: false, vertical: true)
                if let title = note.actionTitle, let action = note.action {
                    Button(title, action: action).font(.system(size: 13, weight: .semibold)).foregroundColor(AICreditsPalette.link)
                }
            }
        }
    }

    func storyTitle(_ title: String, permalink: String) -> some View {
        let text = title.isEmpty ? NBLocalization.text("Untitled story") : title
        let link = permalink.lowercased().hasPrefix("http") ? URL(string: permalink) : nil
        return Group {
            if let link {
                Button {
                    openLink(link)
                } label: {
                    Text(text).foregroundColor(AICreditsPalette.text).multilineTextAlignment(.leading)
                }
            } else {
                Text(text).foregroundColor(AICreditsPalette.text)
            }
        }
        .font(.system(size: 15, weight: .medium))
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    func errorLine(_ text: String, retry: (() -> Void)?) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(text).font(.system(size: 14)).foregroundColor(AICreditsPalette.errorText)
            if let retry { Button(NBLocalization.text("Try again"), action: retry).foregroundColor(AICreditsPalette.link) }
        }
    }

    func emptyCard(_ text: String) -> some View {
        rowCard { secondary(text) }.accessibilityIdentifier("relevance-learned-empty")
    }

    func secondary(_ text: String) -> some View {
        Text(text).font(.system(size: 13)).foregroundColor(RelevancePalette.secondaryText).fixedSize(horizontal: false, vertical: true)
    }

    func tag(_ text: String) -> some View {
        Text(text).font(.system(size: 11, weight: .medium)).foregroundColor(RelevancePalette.secondaryText)
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(Capsule().fill(AICreditsPalette.track))
    }

    func group<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title.uppercased()).font(.system(size: 12, weight: .semibold)).foregroundColor(RelevancePalette.secondaryText)
            content()
        }
    }

    func card<Content: View>(@ViewBuilder content: () -> Content) -> some View {
        content()
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12).fill(AICreditsPalette.card))
    }

    func rowCard<Content: View>(@ViewBuilder content: () -> Content) -> some View {
        content()
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 10).fill(AICreditsPalette.card))
    }
}

/// RelevanceLearnedView.swift: opens the screen on a side and tab.
@MainActor @objcMembers final class RelevanceLearnedPresenter: NSObject {
    /// Whether the screen is offered at all: an account with relevance. An account without it gets no entry and nothing
    /// is asked of the server for it.
    static var offered: Bool { RelevanceList.hasPlan }

    /// Whether the list's options offer the screen: a list shown in relevance order, for an account with the plan.
    @objc(offeredForCollection:)
    static func offered(for collection: StoriesCollection?) -> Bool {
        guard offered, let collection else { return false }
        return RelevanceList.offersRelevance(collection) && collection.activeOrder == RelevanceRules.relevance
    }

    @objc static func showFromMenu() { show(scope: nil, tab: nil) }

    static func makeModel(scope: String?, tab: String?) -> RelevanceLearnedModel {
        let app = NewsBlurAppDelegate.shared
        let teams = TeamFeedList.shared
        let viewerId = teams.viewerId ?? TeamReadStatus.intValue(app?.dictSocialProfile?["user_id"])
        return RelevanceLearnedModel(
            requests: RelevanceRequests.make(viewerId: viewerId),
            viewerId: viewerId,
            teamName: teams.isOnTeam ? teams.teamName : nil, tab: tab, scope: scope,
            isTeamSite: { TeamFeedList.shared.isTeamSite($0) },
            titleOf: { feedId in (app?.getFeed(feedId)?["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 } })
    }

    static func show(scope: String?, tab: String?) {
        guard offered, let presenter = TeamMarkRead.topPresenter() else { return }
        let model = makeModel(scope: scope, tab: tab)
        #if targetEnvironment(simulator)
        // RelevanceFixtures.swift: with the fixtures on, a press here gets no answer and nothing is sent.
        if RelevanceFixtureRequests.enabled { model.sendPress = { _, answered in answered(nil, true) } }
        #endif
        let controller = UIHostingController(rootView: AnyView(EmptyView()))
        controller.rootView = AnyView(RelevanceLearnedView(
            model: model,
            close: { [weak controller] in controller?.dismiss(animated: true) },
            openLink: { UIApplication.shared.open($0) },
            trainSite: { [weak controller] feedId in
                controller?.dismiss(animated: true) {
                    // RelevanceLearnedView.swift: a site's trainer, as the feed list's Train opens it (FeedsObjCViewController.m).
                    guard let app = NewsBlurAppDelegate.shared, let feed = app.getFeed(feedId) else { return }
                    app.storiesCollection.activeFeed = feed
                    app.openTrainSite(withFeedLoaded: false, from: TeamMarkRead.topPresenter()?.view)
                }
            }))
        controller.modalPresentationStyle = .pageSheet
        if let sheet = controller.sheetPresentationController {
            sheet.detents = [.large()]
            sheet.prefersGrabberVisible = true
        }
        presenter.present(controller, animated: true)
    }
}
