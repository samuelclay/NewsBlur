//
//  TeamReading.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamReading.swift puts what TeamReadStatus.swift decides onto the story list and the open story: the banner above a
/// team folder's or a team site's stories, the "Read by" pill on each row by its own site's mode, the open story's
/// "Read by" line, the viewer's own read listed at once, and a teammate's read heard over the realtime connection
/// (team:read, RealtimeUpdates.swift). Stories of an account on no team carry no team_reads, and nothing here draws
/// anything for them.
@MainActor @objcMembers final class TeamStoryList: NSObject {
    private static var appDelegate: NewsBlurAppDelegate? { NewsBlurAppDelegate.shared }

    // MARK: - The banner

    /// The team folder a site is placed in, for its banner: the open folder when the site was opened from a team
    /// folder holding it, otherwise the deepest team folder holding it.
    private static func placedIn(feedId: String, openFolder: String?) -> TeamFolderEntry? {
        let team = TeamFeedList.shared
        guard let feedsController = appDelegate?.feedsViewController else { return nil }
        let holding = feedsController.teamFolderNames(holding: feedId)
        if let openFolder, holding.contains(openFolder) { return team.entry(forNativeFolder: openFolder) }
        return holding.first.flatMap { team.entry(forNativeFolder: $0) }
    }

    /// The team folder name a site sits in (deepest holding folder, falling back to the team's name),
    /// for S10 inline comment placeholders ("Comment for City Hall…").
    static func folderName(forFeedId feedId: String?) -> String {
        let team = TeamFeedList.shared
        if let feedId, !feedId.isEmpty,
           let entry = placedIn(feedId: feedId, openFolder: appDelegate?.storiesCollection?.activeFolder),
           !entry.title.isEmpty {
            return entry.title
        }
        if !team.teamName.isEmpty {
            return team.teamName
        }
        return NBLocalization.text("the team")
    }

    /// The banner for the open story list, or nil: a team folder's river, or one team site's stories. Rivers that mix
    /// the person's own sites with team sites, such as All Site Stories, have none, since no one sentence is true of
    /// them.
    static func bannerForOpenList() -> TeamBanner? {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let root = team.root, let appDelegate, let collection = appDelegate.storiesCollection else { return nil }
        guard !collection.isSocialView, !collection.isSocialRiverView, !collection.isSavedView, !collection.isReadView,
              !collection.isWidgetView, !collection.isDailyBriefing, !collection.isDashboard, !collection.isTrending,
              !collection.inSearch else { return nil }
        let canEdit = root.canEdit || team.isManagerOrOwner
        let rankedForTeam = RelevanceList.shared.groups(collection)
        if collection.isRiverView {
            guard let entry = team.entry(forNativeFolder: collection.activeFolder) else { return nil }
            let feedIds = (appDelegate.feedIds(forFolderTitle: collection.activeFolder) ?? []).compactMap(TeamReadStatus.feedKey)
            let reading = TeamReadStatus.riverReading(entry, folders: team.allEntries, feedIds: feedIds,
                                                      teamSites: team.teamSites, siteReaders: team.siteReaders)
            var banner = TeamReadStatus.banner(isSite: false, entry: entry, mode: reading.mode, people: reading.people,
                                               shared: reading.shared, teamName: team.teamName, members: team.members,
                                               viewerId: team.viewerId, canEdit: canEdit)
            banner?.notify = notifyLine(entry, root: root)
            let presentIds = team.presenceForFolder(id: entry.id, readMode: entry.readMode)
            if !presentIds.isEmpty {
                banner?.presenceText = TeamStoryRules.presenceLineText(userIds: presentIds, members: team.members)
            }
            banner?.mustReadCount = unackedMustReadCount(in: collection)
            banner?.folderTitle = entry.title
            banner?.isRankedForTeam = rankedForTeam
            let memberName: (Int) -> String? = { uid in TeamReadStatus.member(team.members, uid)?.username }
            let now = Int(Date().timeIntervalSince1970)
            let duty = TeamScheduleRules.dutyStatus(
                onDuty: entry.onDuty, fallback: entry.scheduleFallback,
                nextChange: entry.nextChange, nextOnDuty: entry.nextOnDuty,
                isRotation: entry.scheduleKind == "rotation",
                memberName: memberName, viewerId: team.viewerId, now: now
            )
            banner?.dutyStatus = duty
            let latestHandoff = entry.id.flatMap { team.teamHandoffs[$0] }.flatMap {
                TeamScheduleRules.isHandoffVisible($0, now: now) ? $0 : nil
            }
            banner?.handoffNote = latestHandoff
            if let prompt = TeamScheduleRules.shiftEndPrompt(
                onDuty: entry.onDuty, nextChange: entry.nextChange, nextOnDuty: entry.nextOnDuty,
                viewerId: team.viewerId, now: now, latestHandoff: latestHandoff
            ) {
                banner?.shiftEndPromptText = prompt.minutesLeft == 1
                    ? NBLocalization.text("Your shift ends in 1 minute. Leave a handoff note?")
                    : String(format: NBLocalization.text("Your shift ends in %d minutes. Leave a handoff note?"), prompt.minutesLeft)
            }
            return banner
        }
        guard let feedId = collection.activeFeedIdStr, !feedId.isEmpty else { return nil }
        let placed = placedIn(feedId: feedId, openFolder: collection.activeFolder)
        // TeamReading.swift: a feed list from before team_site_modes leaves a site in personal folders out of the
        // team's keys, so there its folder says it.
        var mode = team.siteMode(feedId)
        if mode == nil, placed?.readMode == "personal" { mode = "personal" }
        guard let mode else { return nil }
        let entry = placed ?? root
        let people: Int
        switch mode {
        case "shared": people = team.siteReaders[feedId]?.count ?? 0
        case "receipts": people = team.siteReceivers[feedId]?.count ?? 0
        default: people = TeamReadStatus.audienceCount(entry, members: team.members)
        }
        var banner = TeamReadStatus.banner(isSite: true, entry: entry, mode: mode, people: people, teamName: team.teamName,
                                           members: team.members, viewerId: team.viewerId, canEdit: canEdit)
        banner?.mustReadCount = unackedMustReadCount(in: collection)
        banner?.folderTitle = entry.title
        banner?.isRankedForTeam = rankedForTeam
        return banner
    }

    private static func unackedMustReadCount(in collection: StoriesCollection) -> Int {
        let team = TeamFeedList.shared
        guard let viewerId = team.viewerId else { return 0 }
        var count = 0
        for case let story as [AnyHashable: Any] in collection.activeFeedStories ?? [] {
            guard let state = TeamStoryState(json: story["team_story"]), let mr = state.mustRead else { continue }
            if !mr.acks.contains(where: { $0.userId == viewerId }) {
                count += 1
            }
        }
        return count
    }

    /// The notifications line of a team folder's banner (design 2, question 12), from what TeamNotifySummary keeps of
    /// the team's rules and checkup. The first banner of a team asks for them, and draws without the line until they
    /// are in; nil also for a folder with no id, and for a listing the server refused.
    static func notifyLine(_ entry: TeamFolderEntry, root: TeamFolderEntry) -> TeamNotifyBannerLine? {
        let team = TeamFeedList.shared
        guard let teamId = root.teamId, entry.id != nil,
              let kept = TeamNotifySummary.shared.summary(teamId: teamId, account: appDelegate?.activeUsername),
              let listing = kept.listing else { return nil }
        // TeamReading.swift: the folder and the folders holding it, nearest first.
        let chain = team.allEntries
            .filter { $0.path.count <= entry.path.count && Array(entry.path.prefix($0.path.count)) == $0.path }
            .sorted { $0.path.count > $1.path.count }
            .compactMap(\.id)
        let names: ([Int]) -> String = { ids in
            TeamReadStatus.listNames(ids.compactMap { TeamReadStatus.member(team.members, $0)?.username })
        }
        return TeamNotifyRules.bannerLine(listing, checkup: kept.checkup, folderIds: chain, title: entry.title, top: team.teamName,
                                          names: names, fmt: TeamNotifyFormats())
    }

    /// A team rule saved or removed in the team dialog answers with the viewer's whole notifications_by_feed, laid on
    /// the app's feeds in place of what the feed list gave (TeamRuleEditor.swift laidNotifications): a site it leaves
    /// out loses its notification fields. Only the team dialog calls this, so an account on no team never runs it.
    static func takeFeedNotifications(_ map: [String: Any]) {
        guard let appDelegate, let feeds = appDelegate.dictFeeds else { return }
        var changed: [(key: Any, feed: [AnyHashable: Any])] = []
        for case let (key, value as [AnyHashable: Any]) in feeds {
            if let laid = TeamNotifyRules.laidNotifications(value, entry: map[String(describing: key)] as? [String: Any]) {
                changed.append((key, laid))
            }
        }
        // TeamReading.swift: set once the walk is done, since a dictionary changed while it is walked throws.
        for (key, feed) in changed {
            feeds[key] = feed
        }
        appDelegate.checkForFeedNotifications()
    }

    /// The banner as the story table's header, sized to the table's width, or nil when the open list has none.
    @objc(bannerViewWithWidth:) static func bannerView(width: CGFloat) -> UIView? {
        guard let banner = bannerForOpenList(), width > 0 else { return nil }
        let view = TeamBannerView(banner: banner)
        view.resize(toWidth: width)
        return view
    }

    // MARK: - Story rows

    /// A story's pill by its own site's mode, or nil.
    static func pill(for story: [AnyHashable: Any]?) -> TeamReadPill? {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let story, story["team_reads"] != nil,
              let feedId = TeamReadStatus.feedKey(story["story_feed_id"]) else { return nil }
        return TeamReadStatus.pill(story["team_reads"], members: team.members, viewerId: team.viewerId,
                                   formerNames: team.formerNames, mode: team.readMode(feedId) ?? team.siteMode(feedId),
                                   receivers: team.siteReceivers[feedId])
    }

    @objc(pillTextForStory:) static func pillText(for story: [AnyHashable: Any]?) -> String? {
        pill(for: story)?.text
    }

    @objc(pillIsReceiptsForStory:) static func pillIsReceipts(for story: [AnyHashable: Any]?) -> Bool {
        pill(for: story)?.isReceipts ?? false
    }

    /// Everyone the pill stands for, for VoiceOver.
    @objc(pillAccessibilityForStory:) static func pillAccessibility(for story: [AnyHashable: Any]?) -> String? {
        pill(for: story)?.detail
    }

    /// The pill's glyph: a double read mark for a shared site, the eye for read receipts.
    static func pillSymbolName(isReceipts: Bool) -> String {
        isReceipts ? "eye.fill" : "checkmark.circle.fill"
    }

    /// The pill's text with its glyph, in the team's blue, for FeedDetailTableCell.m to draw after the date.
    @objc(pillAttributedText:isReceipts:font:) static func pillAttributedText(_ text: String, isReceipts: Bool, font: UIFont) -> NSAttributedString {
        let color = TeamFeedListLook.accentText
        let result = NSMutableAttributedString()
        if let glyph = UIImage(systemName: pillSymbolName(isReceipts: isReceipts),
                               withConfiguration: UIImage.SymbolConfiguration(pointSize: font.pointSize * 0.85, weight: .bold))?
            .withTintColor(color, renderingMode: .alwaysOriginal) {
            let attachment = NSTextAttachment(image: glyph)
            attachment.bounds = CGRect(x: 0, y: (font.capHeight - glyph.size.height) / 2, width: glyph.size.width, height: glyph.size.height)
            result.append(NSAttributedString(attachment: attachment))
            result.append(NSAttributedString(string: " ", attributes: [.font: font]))
        }
        result.append(NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: color]))
        return result
    }

    /// The pill's background, the team's tint, behind its text.
    @objc static var pillBackgroundColor: UIColor { TeamFeedListLook.bandTint }

    // MARK: - The open story

    /// The open story's "Read by" line as HTML for its header (StoryDetailObjCViewController.m getHeader), or "" when
    /// there is nobody to name. Names and times are escaped; faces are drawn the way the feed list draws them.
    @objc(readByHTMLForStory:) static func readByHTML(for story: [AnyHashable: Any]?) -> String {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let story, story["team_reads"] != nil,
              let feedId = TeamReadStatus.feedKey(story["story_feed_id"]) else { return "" }
        let mode = team.readMode(feedId) ?? team.siteMode(feedId)
        let line = TeamReadStatus.readByLine(story["team_reads"], members: team.members, viewerId: team.viewerId,
                                             now: Int(Date().timeIntervalSince1970), formerNames: team.formerNames,
                                             mode: mode, receivers: team.siteReceivers[feedId])
        guard !line.isEmpty else { return "" }
        func escape(_ text: String) -> String {
            text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
                .replacingOccurrences(of: ">", with: "&gt;").replacingOccurrences(of: "\"", with: "&quot;")
                .replacingOccurrences(of: "'", with: "&#39;")
        }
        let people = line.map { entry -> String in
            let face: String
            if let member = entry.reader.member {
                let color = TeamFeedListLook.faceColor(for: member.username)
                var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0, alpha: CGFloat = 0
                color.getRed(&red, green: &green, blue: &blue, alpha: &alpha)
                face = String(format: "<span class=\"NB-team-face\" style=\"background-color: rgb(%d, %d, %d)\" aria-hidden=\"true\">%@</span>",
                              Int(red * 255), Int(green * 255), Int(blue * 255), escape(String(member.username.prefix(1)).uppercased()))
            } else {
                face = ""
            }
            let who = String(format: NBLocalization.text("%1$@, %2$@"),
                             "<span class=\"NB-team-read-by-name\" dir=\"auto\">\(escape(entry.reader.name))</span>",
                             "<span class=\"NB-team-read-by-time\">\(escape(entry.when))</span>")
            return "<span class=\"NB-team-read-by-person\(entry.reader.isFormer ? " NB-team-read-by-former" : "")\">\(face)<span>\(who)</span></span>"
        }
        return "<div class=\"NB-team-read-by\"><span class=\"NB-team-read-by-label\">\(escape(NBLocalization.text("Read by")))</span>\(people.joined())</div>"
    }

    // MARK: - Reads

    /// When each story was last read or unread on this device, so an open list following a teammate's bulk mark
    /// leaves a story changed here a moment ago as it is (TeamReadStatus.followedReadStatus).
    private static var localReadChanges: [String: Date] = [:]

    @objc(noteLocalReadChange:) static func noteLocalReadChange(_ storyHash: String?) {
        guard let storyHash, TeamFeedList.shared.isOnTeam else { return }
        let now = Date()
        localReadChanges = localReadChanges.filter { now.timeIntervalSince($0.value) < TeamReadStatus.localChangeWindow }
        localReadChanges[storyHash] = now
    }

    static func localReadChange(_ storyHash: String) -> Date? {
        localReadChanges[storyHash]
    }

    /// A team story the viewer just read lists them among its readers at once, as the web does (models/stories.js
    /// add_own_team_read); the server keeps each person's first read. nil leaves the story as it is: no team story,
    /// or the viewer already listed.
    @objc(storyAddingOwnRead:) static func storyAddingOwnRead(_ story: NSDictionary) -> NSDictionary? {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let viewerId = team.viewerId,
              let reads = TeamReadStatus.withReader(story["team_reads"], userId: viewerId, time: Int(Date().timeIntervalSince1970)) else {
            return nil
        }
        let updated = story.mutableCopy() as! NSMutableDictionary
        updated["team_reads"] = reads
        return updated
    }

    /// A teammate read team stories, or this person did on another device (team:read). Each loaded story among them
    /// lists the reader, and the rows and open story draw it again. Stories that aren't loaded are left alone, and the
    /// read state itself is story:read's to change. team:unread changes nothing: a story keeps who has read it.
    @objc(heardReaderMessage:) static func heardReaderMessage(_ message: String) {
        guard let heard = TeamReadStatus.readerMessage(message), heard.isRead,
              let appDelegate, let collection = appDelegate.storiesCollection else { return }
        var changed = false
        for hash in heard.storyHashes {
            guard let story = collection.activeFeedStory(withHash: hash) as NSDictionary?,
                  let reads = TeamReadStatus.withReader(story["team_reads"], userId: heard.userId, time: heard.time) else { continue }
            let updated = story.mutableCopy() as! NSMutableDictionary
            updated["team_reads"] = reads
            collection.replaceStory(updated as? [AnyHashable: Any], withId: hash)
            if let active = appDelegate.activeStory, active["story_hash"] as? String == hash {
                let activeUpdated = (active as NSDictionary).mutableCopy() as! NSMutableDictionary
                activeUpdated["team_reads"] = reads
                appDelegate.activeStory = activeUpdated as? [AnyHashable: Any]
            }
            changed = true
        }
        guard changed else { return }
        appDelegate.feedDetailViewController?.reload()
        appDelegate.storyPagesViewController?.refreshHeaders()
    }
}

/// TeamReading.swift: palette for the F4 Quiet Status Bar + Conditional Alert Line across all 4 NewsBlur themes.
enum TeamBannerLook {
    static var statusBarBackground: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xF7F8F6, sepiaRGB: 0xF3E6D3, mediumRGB: 0x2F3032, darkRGB: 0x18191B)
    }

    static var infoPanelBackground: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xF2F5FA, sepiaRGB: 0xEFE1CB, mediumRGB: 0x2B3038, darkRGB: 0x151A20)
    }

    static var alertUrgentBackground: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xFDF6E7, sepiaRGB: 0xEFE0C6, mediumRGB: 0x3D3628, darkRGB: 0x241E12)
    }

    static var alertCalmBackground: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xF2F5FA, sepiaRGB: 0xEFE3CE, mediumRGB: 0x2B3038, darkRGB: 0x151A20)
    }

    static var hairline: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xE2E4DF, sepiaRGB: 0xD4C8B8, mediumRGB: 0x424244, darkRGB: 0x2A2A2C)
    }

    static var primaryText: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x222321, sepiaRGB: 0x3C2E22, mediumRGB: 0xEFEFEF, darkRGB: 0xEBEBEB)
    }

    static var mutedText: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x6E706B, sepiaRGB: 0x7A6856, mediumRGB: 0xAEAEB2, darkRGB: 0x9E9EA3)
    }

    static var mustReadTint: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80)
    }

    static var amberTint: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x9A5308, sepiaRGB: 0x8F4B08, mediumRGB: 0xF3C178, darkRGB: 0xF3C178)
    }

    static var presenceTint: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x2E7D32, sepiaRGB: 0x2E7D32, mediumRGB: 0x81C784, darkRGB: 0x81C784)
    }

    static var infoChipBorder: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0xC8CBC4, sepiaRGB: 0xC2B29C, mediumRGB: 0x5A5A5E, darkRGB: 0x444448)
    }
}

/// TeamReading.swift: F4 Quiet Status Bar + Conditional Alert Line above a team folder's or site's stories in the
/// legacy story table (FeedDetailObjCViewController.m sets it as the table's header, so it scrolls away with the
/// stories as the web's does). Zero left accent stripe, zero stacked rounded cards.
final class TeamBannerView: UIView {
    private let rootStack = UIStackView()
    private let statusBarView = UIView()
    private let infoButton = UIButton(type: .system)
    private let notifyButton = UIButton(type: .system)
    private let settingsButton = UIButton(type: .system)
    private let infoPanelView = UIView()
    private let infoSentenceLabel = UILabel()
    private let infoAssignedLabel = UILabel()
    private let infoNotifyLabel = UILabel()
    private let infoNotifyButton = UIButton(type: .system)
    private var alertStripView: UIView?
    private var multilineLabels: [UILabel] = []
    private var widthConstraint: NSLayoutConstraint?
    private var handOnButton: UIButton?
    /// Whether the inline "?" explainer panel is currently visible.
    private(set) var isInfoExpanded: Bool = false
    /// Whether the inline "?" explainer panel view is hidden (false once toggled open).
    var isInfoPanelHidden: Bool { infoPanelView.isHidden }
    /// Whether the conditional F4 alert strip was built for this banner.
    var isAlertStripVisible: Bool { alertStripView != nil }
    /// The width it was measured at. A table stretches its header to its own width without measuring it again, so a
    /// width of its own that differs from the table's means it needs measuring.
    private(set) var measuredWidth: CGFloat = 0
    let banner: TeamBanner
    /// The theme it was drawn in, so a theme change draws it again.
    let theme: String

    init(banner: TeamBanner) {
        self.banner = banner
        self.theme = ThemeManager.shared.effectiveTheme
        super.init(frame: .zero)
        backgroundColor = TeamBannerLook.statusBarBackground
        accessibilityIdentifier = "team-banner"

        rootStack.axis = .vertical
        rootStack.spacing = 0
        rootStack.alignment = .fill
        rootStack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(rootStack)
        NSLayoutConstraint.activate([
            rootStack.leadingAnchor.constraint(equalTo: leadingAnchor),
            rootStack.trailingAnchor.constraint(equalTo: trailingAnchor),
            rootStack.topAnchor.constraint(equalTo: topAnchor),
            rootStack.bottomAnchor.constraint(equalTo: bottomAnchor),
        ])

        buildStatusBar()
        buildInfoPanel()
        if banner.hasConditionalAlerts {
            buildAlertStrip()
        }
    }

    required init?(coder: NSCoder) {
        fatalError("TeamBannerView is made in code")
    }

    /// Toggles the inline "?" explainer panel and resizes the header cleanly inside its table view.
    @objc func toggleInfo() {
        isInfoExpanded.toggle()
        infoPanelView.isHidden = !isInfoExpanded
        updateInfoButtonStyle()
        let width = measuredWidth > 0 ? measuredWidth : bounds.width
        if width > 0 {
            resize(toWidth: width)
            if let table = findParentTableView() {
                UIView.performWithoutAnimation {
                    table.tableHeaderView = self
                }
            }
        }
    }

    private func findParentTableView() -> UITableView? {
        var view = superview
        while let current = view {
            if let table = current as? UITableView { return table }
            view = current.superview
        }
        return nil
    }

    private func addBottomHairline(to container: UIView) {
        let separator = UIView()
        separator.backgroundColor = TeamBannerLook.hairline
        separator.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(separator)
        NSLayoutConstraint.activate([
            separator.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            separator.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            separator.bottomAnchor.constraint(equalTo: container.bottomAnchor),
            separator.heightAnchor.constraint(equalToConstant: 0.5),
        ])
    }

    private func buildStatusBar() {
        statusBarView.backgroundColor = TeamBannerLook.statusBarBackground
        statusBarView.accessibilityIdentifier = "team-banner-status-bar"

        let leftStack = UIStackView()
        leftStack.axis = .horizontal
        leftStack.alignment = .center
        leftStack.spacing = 6

        let assignees = banner.assigneeIds.compactMap { TeamReadStatus.member(TeamFeedList.shared.members, $0) }
        if !assignees.isEmpty {
            let faces = TeamFacesView(members: assignees, size: 16, ringColor: TeamBannerLook.statusBarBackground)
            leftStack.addArrangedSubview(faces)
        }

        let teamLabel = UILabel()
        teamLabel.font = Self.font(name: "WhitneySSm-Medium", size: 12.5, style: .footnote)
        teamLabel.textColor = TeamBannerLook.primaryText
        teamLabel.text = banner.teamName.isEmpty ? banner.title : banner.teamName
        teamLabel.numberOfLines = 1
        teamLabel.lineBreakMode = .byTruncatingTail
        teamLabel.adjustsFontForContentSizeCategory = true
        teamLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        teamLabel.setContentHuggingPriority(.defaultHigh, for: .horizontal)
        leftStack.addArrangedSubview(teamLabel)

        let middot = UILabel()
        middot.font = Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
        middot.textColor = TeamBannerLook.mutedText
        middot.text = "·"
        middot.isAccessibilityElement = false
        middot.setContentHuggingPriority(.required, for: .horizontal)
        middot.setContentCompressionResistancePriority(.required, for: .horizontal)
        leftStack.addArrangedSubview(middot)

        let modeLabel = UILabel()
        modeLabel.font = Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
        modeLabel.textColor = TeamBannerLook.mutedText
        modeLabel.text = banner.compactModeLabel
        modeLabel.numberOfLines = 1
        modeLabel.adjustsFontForContentSizeCategory = true
        modeLabel.setContentHuggingPriority(.required, for: .horizontal)
        modeLabel.setContentCompressionResistancePriority(.required, for: .horizontal)
        leftStack.addArrangedSubview(modeLabel)

        infoButton.setTitle("?", for: .normal)
        infoButton.titleLabel?.font = Self.font(name: "WhitneySSm-Medium", size: 10.5, style: .caption2)
        infoButton.layer.cornerRadius = 9
        infoButton.layer.borderWidth = 1
        infoButton.accessibilityIdentifier = "team-banner-info-toggle"
        infoButton.accessibilityLabel = NBLocalization.text("About this team folder")
        infoButton.addTarget(self, action: #selector(toggleInfo), for: .touchUpInside)
        infoButton.setContentHuggingPriority(.required, for: .horizontal)
        infoButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        infoButton.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            infoButton.widthAnchor.constraint(equalToConstant: 18),
            infoButton.heightAnchor.constraint(equalToConstant: 18),
        ])
        updateInfoButtonStyle()
        leftStack.addArrangedSubview(infoButton)

        let rightStack = UIStackView()
        rightStack.axis = .horizontal
        rightStack.alignment = .center
        rightStack.spacing = 10
        rightStack.setContentHuggingPriority(.required, for: .horizontal)
        rightStack.setContentCompressionResistancePriority(.required, for: .horizontal)

        if let line = banner.notify {
            var config = UIButton.Configuration.plain()
            config.contentInsets = NSDirectionalEdgeInsets(top: 4, leading: 4, bottom: 4, trailing: 4)
            config.imagePadding = 3
            if line.sends {
                config.image = UIImage(systemName: "bell.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11, weight: .medium))
                config.title = line.compactBadgeText
                config.baseForegroundColor = line.failing ? TeamBannerLook.mustReadTint : TeamFeedListLook.accentText
            } else {
                config.image = UIImage(systemName: "bell.slash", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11, weight: .regular))
                config.baseForegroundColor = TeamBannerLook.mutedText
            }
            config.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attrs in
                var attrs = attrs
                attrs.font = UIFont.monospacedDigitSystemFont(ofSize: 11.5, weight: .medium)
                return attrs
            }
            notifyButton.configuration = config
            notifyButton.accessibilityIdentifier = "team-banner-notify-button"
            let summaryParts = [line.sentences.joined(separator: " "), line.reach].compactMap { $0 }.filter { !$0.isEmpty }
            notifyButton.accessibilityLabel = summaryParts.isEmpty ? NBLocalization.text("Checkup") : summaryParts.joined(separator: " ")
            notifyButton.addTarget(self, action: #selector(openNotifications), for: .touchUpInside)
            notifyButton.setContentHuggingPriority(.required, for: .horizontal)
            notifyButton.setContentCompressionResistancePriority(.required, for: .horizontal)
            rightStack.addArrangedSubview(notifyButton)
        }

        if banner.canOpenSettings {
            var config = UIButton.Configuration.plain()
            config.image = UIImage(systemName: "gearshape", withConfiguration: UIImage.SymbolConfiguration(pointSize: 12.5, weight: .regular))
            config.contentInsets = NSDirectionalEdgeInsets(top: 4, leading: 4, bottom: 4, trailing: 4)
            config.baseForegroundColor = TeamBannerLook.mutedText
            settingsButton.configuration = config
            settingsButton.accessibilityIdentifier = "team-banner-settings"
            settingsButton.accessibilityLabel = NBLocalization.text("Folder settings")
            settingsButton.addTarget(self, action: #selector(openSettings), for: .touchUpInside)
            settingsButton.setContentHuggingPriority(.required, for: .horizontal)
            settingsButton.setContentCompressionResistancePriority(.required, for: .horizontal)
            rightStack.addArrangedSubview(settingsButton)
        }

        let barRow = UIStackView(arrangedSubviews: [leftStack, UIView(), rightStack])
        barRow.axis = .horizontal
        barRow.alignment = .center
        barRow.spacing = 8
        barRow.translatesAutoresizingMaskIntoConstraints = false
        statusBarView.addSubview(barRow)
        NSLayoutConstraint.activate([
            barRow.leadingAnchor.constraint(equalTo: statusBarView.leadingAnchor, constant: 14),
            barRow.trailingAnchor.constraint(equalTo: statusBarView.trailingAnchor, constant: -12),
            barRow.topAnchor.constraint(equalTo: statusBarView.topAnchor, constant: 7),
            barRow.bottomAnchor.constraint(equalTo: statusBarView.bottomAnchor, constant: -7),
            barRow.heightAnchor.constraint(greaterThanOrEqualToConstant: 24),
        ])
        addBottomHairline(to: statusBarView)
        rootStack.addArrangedSubview(statusBarView)
    }

    private func updateInfoButtonStyle() {
        if isInfoExpanded {
            infoButton.backgroundColor = TeamFeedListLook.accentText.withAlphaComponent(0.14)
            infoButton.layer.borderColor = TeamFeedListLook.accentText.cgColor
            infoButton.setTitleColor(TeamFeedListLook.accentText, for: .normal)
        } else {
            infoButton.backgroundColor = .clear
            infoButton.layer.borderColor = TeamBannerLook.infoChipBorder.cgColor
            infoButton.setTitleColor(TeamBannerLook.mutedText, for: .normal)
        }
        infoButton.accessibilityValue = isInfoExpanded ? NBLocalization.text("Expanded") : NBLocalization.text("Collapsed")
    }

    private func buildInfoPanel() {
        infoPanelView.backgroundColor = TeamBannerLook.infoPanelBackground
        infoPanelView.accessibilityIdentifier = "team-banner-info-panel"
        infoPanelView.isHidden = !isInfoExpanded

        let column = UIStackView()
        column.axis = .vertical
        column.spacing = 6
        column.alignment = .leading
        column.translatesAutoresizingMaskIntoConstraints = false

        infoSentenceLabel.numberOfLines = 0
        infoSentenceLabel.adjustsFontForContentSizeCategory = true
        infoSentenceLabel.attributedText = Self.text(for: banner)
        column.addArrangedSubview(infoSentenceLabel)
        multilineLabels.append(infoSentenceLabel)

        if let assigned = banner.assigned {
            infoAssignedLabel.numberOfLines = 0
            infoAssignedLabel.adjustsFontForContentSizeCategory = true
            infoAssignedLabel.font = Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
            infoAssignedLabel.textColor = Self.detailColor
            infoAssignedLabel.text = assigned
            column.addArrangedSubview(infoAssignedLabel)
            multilineLabels.append(infoAssignedLabel)
        }

        if let line = banner.notify {
            infoNotifyLabel.numberOfLines = 0
            infoNotifyLabel.adjustsFontForContentSizeCategory = true
            infoNotifyLabel.attributedText = Self.notifyText(for: line)
            infoNotifyLabel.accessibilityIdentifier = "team-banner-notify"
            column.addArrangedSubview(infoNotifyLabel)
            multilineLabels.append(infoNotifyLabel)

            infoNotifyButton.configuration = Self.inlineLinkConfig(
                title: line.sends ? NBLocalization.text("Checkup") : NBLocalization.text("Set them up"),
                color: TeamFeedListLook.accentText
            )
            infoNotifyButton.addTarget(self, action: #selector(openNotifications), for: .touchUpInside)
            column.addArrangedSubview(infoNotifyButton)
        }

        infoPanelView.addSubview(column)
        NSLayoutConstraint.activate([
            column.leadingAnchor.constraint(equalTo: infoPanelView.leadingAnchor, constant: 14),
            column.trailingAnchor.constraint(equalTo: infoPanelView.trailingAnchor, constant: -14),
            column.topAnchor.constraint(equalTo: infoPanelView.topAnchor, constant: 9),
            column.bottomAnchor.constraint(equalTo: infoPanelView.bottomAnchor, constant: -9),
        ])
        addBottomHairline(to: infoPanelView)
        rootStack.addArrangedSubview(infoPanelView)
    }

    private func buildAlertStrip() {
        let strip = UIView()
        strip.backgroundColor = banner.hasUrgentAlert ? TeamBannerLook.alertUrgentBackground : TeamBannerLook.alertCalmBackground
        strip.accessibilityIdentifier = "team-banner-alerts"

        let column = UIStackView()
        column.axis = .vertical
        column.spacing = 6
        column.alignment = .fill
        column.translatesAutoresizingMaskIntoConstraints = false

        // 1. Unacknowledged must-reads waiting
        if banner.mustReadCount > 0 {
            let countLabel = banner.mustReadCount == 1
                ? NBLocalization.text("1 must read")
                : String(format: NBLocalization.text("%d must reads"), banner.mustReadCount)
            let actionTitle = banner.mustReadCount == 1
                ? NBLocalization.text("Show it")
                : NBLocalization.text("Show them")
            let btn = UIButton(type: .system)
            btn.configuration = Self.inlineLinkConfig(title: actionTitle, color: TeamBannerLook.mustReadTint)
            btn.accessibilityIdentifier = "team-banner-must-read"
            btn.addTarget(self, action: #selector(openMustRead), for: .touchUpInside)
            column.addArrangedSubview(makeAlertRow(
                symbol: "flag.fill",
                symbolColor: TeamBannerLook.mustReadTint,
                text: NSAttributedString(string: countLabel, attributes: [
                    .font: Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1),
                    .foregroundColor: TeamBannerLook.mustReadTint,
                ]),
                actions: [btn]
            ))
        }

        // 2. Schedule / On-duty / Gap line
        let hasDuty = banner.dutyStatus != nil
        if let duty = banner.dutyStatus {
            let isGap = duty.fallback || duty.onDuty.isEmpty
            let tint = isGap ? TeamBannerLook.amberTint : TeamFeedListLook.accentText
            let text = NSMutableAttributedString(string: duty.primary, attributes: [
                .font: Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1),
                .foregroundColor: tint,
            ])
            if let nextLine = duty.nextLine {
                text.append(NSAttributedString(string: " · \(nextLine)", attributes: [
                    .font: Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1),
                    .foregroundColor: Self.detailColor,
                ]))
            }
            var actions: [UIButton] = []
            if banner.canHandOnRotation {
                let turnBtn = UIButton(type: .system)
                turnBtn.configuration = Self.inlineLinkConfig(title: NBLocalization.text("Hand it on"), color: TeamFeedListLook.accentText)
                turnBtn.accessibilityIdentifier = "team-banner-hand-on"
                turnBtn.addTarget(self, action: #selector(handOnRotation), for: .touchUpInside)
                handOnButton = turnBtn
                actions.append(turnBtn)
            }
            if banner.folderId != nil {
                let hoBtn = UIButton(type: .system)
                hoBtn.configuration = Self.inlineLinkConfig(
                    title: banner.handoffNote != nil ? NBLocalization.text("Handoff notes") : NBLocalization.text("Leave handoff"),
                    color: TeamFeedListLook.accentText
                )
                hoBtn.accessibilityIdentifier = "team-banner-handoff"
                hoBtn.addTarget(self, action: #selector(openHandoff), for: .touchUpInside)
                actions.append(hoBtn)
            }
            column.addArrangedSubview(makeAlertRow(symbol: "clock", symbolColor: tint, text: text, actions: actions))
        }

        // 3. Handoff note or shift-end prompt
        if let note = banner.handoffNote {
            let author = note.author ?? NBLocalization.text("A teammate")
            let text = NSAttributedString(
                string: String(format: NBLocalization.text("Handoff from %1$@: %2$@"), author, note.text),
                attributes: [
                    .font: Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1),
                    .foregroundColor: Self.detailColor,
                ]
            )
            var actions: [UIButton] = []
            if !hasDuty, banner.folderId != nil {
                let hoBtn = UIButton(type: .system)
                hoBtn.configuration = Self.inlineLinkConfig(title: NBLocalization.text("Handoff notes"), color: TeamFeedListLook.accentText)
                hoBtn.accessibilityIdentifier = "team-banner-handoff"
                hoBtn.addTarget(self, action: #selector(openHandoff), for: .touchUpInside)
                actions.append(hoBtn)
            }
            column.addArrangedSubview(makeAlertRow(symbol: "note.text", symbolColor: TeamFeedListLook.accentText, text: text, actions: actions, maxLines: 2))
        } else if let prompt = banner.shiftEndPromptText, !prompt.isEmpty {
            let text = NSAttributedString(string: prompt, attributes: [
                .font: Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1),
                .foregroundColor: TeamBannerLook.amberTint,
            ])
            var actions: [UIButton] = []
            if !hasDuty, banner.folderId != nil {
                let hoBtn = UIButton(type: .system)
                hoBtn.configuration = Self.inlineLinkConfig(title: NBLocalization.text("Leave handoff"), color: TeamFeedListLook.accentText)
                hoBtn.accessibilityIdentifier = "team-banner-handoff"
                hoBtn.addTarget(self, action: #selector(openHandoff), for: .touchUpInside)
                actions.append(hoBtn)
            }
            column.addArrangedSubview(makeAlertRow(symbol: "clock", symbolColor: TeamBannerLook.amberTint, text: text, actions: actions))
        }

        // 4. Live presence
        if let presenceText = banner.presenceText, !presenceText.isEmpty {
            let text = NSAttributedString(string: "● \(presenceText)", attributes: [
                .font: Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1),
                .foregroundColor: TeamBannerLook.presenceTint,
            ])
            column.addArrangedSubview(makeAlertRow(symbol: nil, symbolColor: TeamBannerLook.presenceTint, text: text, actions: []))
        }

        // 5. Ranked for team (Relevance order)
        if banner.isRankedForTeam {
            let text = NSAttributedString(string: NBLocalization.text("Ranked for the team."), attributes: [
                .font: Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1),
                .foregroundColor: TeamBannerLook.primaryText,
            ])
            let btn = UIButton(type: .system)
            btn.configuration = Self.inlineLinkConfig(title: NBLocalization.text("What it has learned"), color: TeamFeedListLook.accentText)
            btn.accessibilityIdentifier = "team-banner-ranked-learned"
            btn.addTarget(self, action: #selector(openRelevanceLearned), for: .touchUpInside)
            column.addArrangedSubview(makeAlertRow(symbol: "arrow.up.arrow.down", symbolColor: TeamBannerLook.mutedText, text: text, actions: [btn]))
        }

        strip.addSubview(column)
        NSLayoutConstraint.activate([
            column.leadingAnchor.constraint(equalTo: strip.leadingAnchor, constant: 14),
            column.trailingAnchor.constraint(equalTo: strip.trailingAnchor, constant: -14),
            column.topAnchor.constraint(equalTo: strip.topAnchor, constant: 7),
            column.bottomAnchor.constraint(equalTo: strip.bottomAnchor, constant: -7),
        ])
        addBottomHairline(to: strip)
        alertStripView = strip
        rootStack.addArrangedSubview(strip)
    }

    private func makeAlertRow(symbol: String?, symbolColor: UIColor, text: NSAttributedString,
                              actions: [UIButton], maxLines: Int = 0) -> UIView {
        let row = UIStackView()
        row.axis = .horizontal
        row.alignment = .firstBaseline
        row.spacing = 6

        if let symbol, let img = UIImage(systemName: symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: 11, weight: .semibold)) {
            let iv = UIImageView(image: img.withTintColor(symbolColor, renderingMode: .alwaysOriginal))
            iv.contentMode = .scaleAspectFit
            iv.isAccessibilityElement = false
            iv.setContentHuggingPriority(.required, for: .horizontal)
            iv.setContentCompressionResistancePriority(.required, for: .horizontal)
            row.addArrangedSubview(iv)
        }

        let lbl = UILabel()
        lbl.attributedText = text
        lbl.numberOfLines = maxLines
        lbl.adjustsFontForContentSizeCategory = true
        lbl.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        row.addArrangedSubview(lbl)
        multilineLabels.append(lbl)

        for action in actions {
            action.setContentHuggingPriority(.required, for: .horizontal)
            action.setContentCompressionResistancePriority(.required, for: .horizontal)
            row.addArrangedSubview(action)
        }
        return row
    }

    private static func inlineLinkConfig(title: String, color: UIColor) -> UIButton.Configuration {
        var config = UIButton.Configuration.plain()
        config.title = title
        config.contentInsets = NSDirectionalEdgeInsets(top: 1, leading: 2, bottom: 1, trailing: 2)
        config.baseForegroundColor = color
        config.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attrs in
            var attrs = attrs
            attrs.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
            return attrs
        }
        return config
    }

    @objc private func openSettings() {
        TeamDialogPresenter.present(tab: .folders, folderId: banner.folderId)
    }

    @objc private func openNotifications() {
        Self.openNotifications(banner)
    }

    @objc private func openMustRead() {
        TeamPlacesPresenter.presentMustRead()
    }

    @objc private func openHandoff() {
        guard let teamId = TeamFeedList.shared.root?.teamId, let folderId = banner.folderId else { return }
        TeamScheduleActions.presentHandoffSheet(teamId: teamId, folderId: folderId, folderTitle: banner.folderTitle ?? banner.title)
    }

    @objc private func handOnRotation() {
        guard let teamId = TeamFeedList.shared.root?.teamId else { return }
        let targetFolderId = banner.scheduleFolderId ?? banner.folderId
        handOnButton?.isEnabled = false
        TeamScheduleActions.handOnRotation(teamId: teamId, folderId: targetFolderId) { [weak self] _, err in
            if err != nil {
                self?.handOnButton?.isEnabled = true
            } else {
                NewsBlurAppDelegate.shared?.feedsViewController?.fetchFeedList(false)
            }
        }
    }

    @objc private func openRelevanceLearned() {
        RelevanceLearnedPresenter.show(scope: RelevanceLearnedRules.team, tab: nil)
    }

    /// Checkup opens the Notifications tab with the rule lit; Set them up opens the folder's settings at its
    /// Notifications group.
    static func openNotifications(_ banner: TeamBanner) {
        if let line = banner.notify, line.sends, let ruleId = line.ruleId {
            TeamDialogPresenter.present(tab: .notifications, ruleId: ruleId)
        } else {
            TeamDialogPresenter.present(tab: .folders, folderId: banner.folderId, notify: true)
        }
    }

    /// The notifications line: its sentences, then who it reaches, in red when someone it is for can't get it.
    static func notifyText(for line: TeamNotifyBannerLine) -> NSAttributedString {
        let font = font(name: "WhitneySSm-Book", size: 12, style: .caption1)
        let text = NSMutableAttributedString(string: line.sentences.joined(separator: " "), attributes: [.font: font, .foregroundColor: detailColor])
        if let reach = line.reach {
            let color = line.failing ? TeamBannerLook.mustReadTint : detailColor
            text.append(NSAttributedString(string: " " + reach, attributes: [.font: font, .foregroundColor: color]))
        }
        return text
    }

    static var detailColor: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x4C4D4A, sepiaRGB: 0x5C4A3D, mediumRGB: 0xD0D0D0, darkRGB: 0xC8C8C8)
    }

    static func font(name: String, size: CGFloat, style: UIFont.TextStyle) -> UIFont {
        UIFontMetrics(forTextStyle: style).scaledFont(for: UIFont(name: name, size: size) ?? .systemFont(ofSize: size))
    }

    /// The title in the team's blue, then the sentences, as one paragraph.
    static func text(for banner: TeamBanner) -> NSAttributedString {
        let text = NSMutableAttributedString(string: banner.title, attributes: [
            .font: font(name: "WhitneySSm-Medium", size: 12.5, style: .footnote),
            .foregroundColor: TeamFeedListLook.accentText,
        ])
        text.append(NSAttributedString(string: " " + banner.sentences.joined(separator: " "), attributes: [
            .font: font(name: "WhitneySSm-Book", size: 12.5, style: .footnote),
            .foregroundColor: detailColor,
        ]))
        return text
    }

    /// Sizes the banner to its exact Auto Layout height at this width, accounting for whether the "?" explainer
    /// panel is expanded and whether conditional alerts are present.
    func resize(toWidth width: CGFloat) {
        guard width > 0 else { return }
        let contentWidth = max(1, width - 28)
        for lbl in multilineLabels {
            lbl.preferredMaxLayoutWidth = contentWidth
        }
        if let widthConstraint {
            widthConstraint.constant = width
        } else {
            let constraint = widthAnchor.constraint(equalToConstant: width)
            constraint.priority = .defaultHigh
            constraint.isActive = true
            widthConstraint = constraint
        }
        setNeedsLayout()
        layoutIfNeeded()
        let fitted = systemLayoutSizeFitting(
            CGSize(width: width, height: UIView.layoutFittingCompressedSize.height),
            withHorizontalFittingPriority: .required,
            verticalFittingPriority: .fittingSizeLevel
        )
        measuredWidth = width
        frame = CGRect(x: 0, y: 0, width: width, height: ceil(fitted.height))
        setNeedsLayout()
    }
}

/// Up to three faces of teammates, overlapping, as the feed list draws them.
final class TeamFacesView: UIView {
    private let members: [TeamMember]
    private let size: CGFloat
    private let ringColor: UIColor?

    init(members: [TeamMember], size: CGFloat = 18, ringColor: UIColor? = nil) {
        self.members = Array(members.prefix(3))
        self.size = size
        self.ringColor = ringColor
        super.init(frame: .zero)
        isOpaque = false
        isAccessibilityElement = false
        setContentHuggingPriority(.required, for: .horizontal)
        setContentCompressionResistancePriority(.required, for: .horizontal)
    }

    required init?(coder: NSCoder) {
        fatalError("TeamFacesView is made in code")
    }

    override var intrinsicContentSize: CGSize {
        guard !members.isEmpty else { return .zero }
        return CGSize(width: size + CGFloat(members.count - 1) * size * 0.7 + 2, height: size + 2)
    }

    override func draw(_ rect: CGRect) {
        let ring = ringColor ?? TeamFeedListLook.band(over: ThemeManager.shared.storyListBackgroundColor)
        _ = TeamFeedListLook.drawFaces(members, trailingX: bounds.maxX - 1, midY: bounds.midY, size: size,
                                       ring: ring, rightToLeft: nbIsRightToLeft, within: bounds)
    }
}

/// TeamReading.swift: F4 Quiet Status Bar + Conditional Alert Line above the story cards of the grid, list and
/// magazine layouts (FeedDetailGridView.swift). Zero left accent stripe, zero stacked rounded cards.
struct TeamBannerCard: View {
    let banner: TeamBanner
    @State private var showInfo = false
    @State private var handingOn = false

    private var assignees: [TeamMember] {
        Array(banner.assigneeIds.compactMap { TeamReadStatus.member(TeamFeedList.shared.members, $0) }.prefix(3))
    }

    var body: some View {
        VStack(spacing: 0) {
            // Tier 1: Permanent compact status bar (1 row)
            HStack(spacing: 6) {
                if !assignees.isEmpty {
                    HStack(spacing: -5) {
                        ForEach(assignees, id: \.userId) { member in
                            Text(String(member.username.prefix(1)).uppercased())
                                .font(.custom("WhitneySSm-Medium", size: 9, relativeTo: .caption2))
                                .foregroundColor(.white)
                                .frame(width: 16, height: 16)
                                .background(Circle().fill(Color(TeamFeedListLook.faceColor(for: member.username))))
                                .overlay(Circle().stroke(Color(TeamBannerLook.statusBarBackground), lineWidth: 1.5))
                                .accessibilityHidden(true)
                        }
                    }
                }

                Text(verbatim: banner.teamName.isEmpty ? banner.title : banner.teamName)
                    .font(.custom("WhitneySSm-Medium", size: 12.5, relativeTo: .footnote))
                    .foregroundColor(Color(TeamBannerLook.primaryText))
                    .lineLimit(1)

                Text(verbatim: "·")
                    .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                    .foregroundColor(Color(TeamBannerLook.mutedText))
                    .accessibilityHidden(true)

                Text(verbatim: banner.compactModeLabel)
                    .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                    .foregroundColor(Color(TeamBannerLook.mutedText))
                    .lineLimit(1)

                Button {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        showInfo.toggle()
                    }
                } label: {
                    Text(verbatim: "?")
                        .font(.custom("WhitneySSm-Medium", size: 10.5, relativeTo: .caption2))
                        .foregroundColor(showInfo ? Color(TeamFeedListLook.accentText) : Color(TeamBannerLook.mutedText))
                        .frame(width: 18, height: 18)
                        .background(Circle().fill(showInfo ? Color(TeamFeedListLook.accentText).opacity(0.14) : Color.clear))
                        .overlay(Circle().stroke(showInfo ? Color(TeamFeedListLook.accentText) : Color(TeamBannerLook.infoChipBorder), lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(verbatim: NBLocalization.text("About this team folder")))
                .accessibilityIdentifier("team-banner-info-toggle")

                Spacer(minLength: 6)

                if let line = banner.notify {
                    Button {
                        TeamBannerView.openNotifications(banner)
                    } label: {
                        HStack(spacing: 3) {
                            Image(systemName: line.sends ? "bell.fill" : "bell.slash")
                                .font(.system(size: 11, weight: line.sends ? .medium : .regular))
                            if let badge = line.compactBadgeText {
                                Text(verbatim: badge)
                                    .font(.system(size: 11.5, weight: .medium).monospacedDigit())
                            }
                        }
                        .foregroundColor(line.sends
                            ? Color(line.failing ? TeamBannerLook.mustReadTint : TeamFeedListLook.accentText)
                            : Color(TeamBannerLook.mutedText))
                        .padding(.horizontal, 4)
                        .padding(.vertical, 3)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("team-banner-notify-button")
                    .accessibilityLabel(Text(verbatim: ([line.sentences.joined(separator: " "), line.reach].compactMap { $0 }.filter { !$0.isEmpty }).joined(separator: " ")))
                }

                if banner.canOpenSettings {
                    Button {
                        TeamDialogPresenter.present(tab: .folders, folderId: banner.folderId)
                    } label: {
                        Image(systemName: "gearshape")
                            .font(.system(size: 12.5))
                            .foregroundColor(Color(TeamBannerLook.mutedText))
                            .padding(4)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(verbatim: NBLocalization.text("Folder settings")))
                    .accessibilityIdentifier("team-banner-settings")
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .background(Color(TeamBannerLook.statusBarBackground))
            .overlay(alignment: .bottom) {
                Rectangle().fill(Color(TeamBannerLook.hairline)).frame(height: 0.5)
            }

            // Lightweight inline explainer (revealed on "?" tap)
            if showInfo {
                VStack(alignment: .leading, spacing: 6) {
                    Text("\(Text(verbatim: banner.title).foregroundColor(Color(TeamFeedListLook.accentText))) \(Text(verbatim: banner.sentences.joined(separator: " ")).foregroundColor(Color(TeamBannerView.detailColor)))")
                        .font(.custom("WhitneySSm-Book", size: 12.5, relativeTo: .footnote))
                        .fixedSize(horizontal: false, vertical: true)
                    if let assigned = banner.assigned {
                        Text(verbatim: assigned)
                            .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamBannerView.detailColor))
                    }
                    if let line = banner.notify {
                        Text((try? AttributedString(TeamBannerView.notifyText(for: line), including: \.uiKit)) ??
                             AttributedString(line.sentences.joined(separator: " ")))
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("team-banner-notify")
                        Button {
                            TeamBannerView.openNotifications(banner)
                        } label: {
                            Text(verbatim: line.sends ? NBLocalization.text("Checkup") : NBLocalization.text("Set them up"))
                                .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                .foregroundColor(Color(TeamFeedListLook.accentText))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 14)
                .padding(.vertical, 9)
                .background(Color(TeamBannerLook.infoPanelBackground))
                .overlay(alignment: .bottom) {
                    Rectangle().fill(Color(TeamBannerLook.hairline)).frame(height: 0.5)
                }
                .accessibilityIdentifier("team-banner-info-panel")
            }

            // Tier 2: Conditional alert strip (flat hairline-bounded, shown ONLY when needed)
            if banner.hasConditionalAlerts {
                VStack(alignment: .leading, spacing: 6) {
                    if banner.mustReadCount > 0 {
                        HStack(spacing: 6) {
                            Image(systemName: "flag.fill")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(Color(TeamBannerLook.mustReadTint))
                                .accessibilityHidden(true)
                            let countLabel = banner.mustReadCount == 1
                                ? NBLocalization.text("1 must read")
                                : String(format: NBLocalization.text("%d must reads"), banner.mustReadCount)
                            Text(verbatim: countLabel)
                                .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                .foregroundColor(Color(TeamBannerLook.mustReadTint))
                            Spacer(minLength: 4)
                            Button {
                                TeamPlacesPresenter.presentMustRead()
                            } label: {
                                Text(verbatim: banner.mustReadCount == 1 ? NBLocalization.text("Show it") : NBLocalization.text("Show them"))
                                    .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                    .foregroundColor(Color(TeamBannerLook.mustReadTint))
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("team-banner-must-read")
                        }
                    }

                    if let duty = banner.dutyStatus {
                        let isGap = duty.fallback || duty.onDuty.isEmpty
                        let tint = Color(isGap ? TeamBannerLook.amberTint : TeamFeedListLook.accentText)
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Image(systemName: "clock")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(tint)
                                .accessibilityHidden(true)
                            Text(verbatim: duty.nextLine.map { "\(duty.primary) · \($0)" } ?? duty.primary)
                                .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                .foregroundColor(tint)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 4)
                            if banner.canHandOnRotation, let teamId = TeamFeedList.shared.root?.teamId {
                                Button {
                                    handingOn = true
                                    TeamScheduleActions.handOnRotation(teamId: teamId, folderId: banner.scheduleFolderId ?? banner.folderId) { _, err in
                                        handingOn = false
                                        if err == nil {
                                            NewsBlurAppDelegate.shared?.feedsViewController?.fetchFeedList(false)
                                        }
                                    }
                                } label: {
                                    Text(verbatim: NBLocalization.text("Hand it on"))
                                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                        .foregroundColor(Color(TeamFeedListLook.accentText))
                                }
                                .buttonStyle(.plain)
                                .disabled(handingOn)
                                .accessibilityIdentifier("team-banner-hand-on")
                            }
                            if let folderId = banner.folderId, let teamId = TeamFeedList.shared.root?.teamId {
                                Button {
                                    TeamScheduleActions.presentHandoffSheet(teamId: teamId, folderId: folderId, folderTitle: banner.folderTitle ?? banner.title)
                                } label: {
                                    Text(verbatim: banner.handoffNote != nil ? NBLocalization.text("Handoff notes") : NBLocalization.text("Leave handoff"))
                                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                        .foregroundColor(Color(TeamFeedListLook.accentText))
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("team-banner-handoff")
                            }
                        }
                    }

                    if let note = banner.handoffNote {
                        let author = note.author ?? NBLocalization.text("A teammate")
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Image(systemName: "note.text")
                                .font(.system(size: 11))
                                .foregroundColor(Color(TeamFeedListLook.accentText))
                                .accessibilityHidden(true)
                            Text(verbatim: String(format: NBLocalization.text("Handoff from %1$@: %2$@"), author, note.text))
                                .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                                .foregroundColor(Color(TeamBannerView.detailColor))
                                .lineLimit(2)
                            Spacer(minLength: 4)
                            if banner.dutyStatus == nil, let folderId = banner.folderId, let teamId = TeamFeedList.shared.root?.teamId {
                                Button {
                                    TeamScheduleActions.presentHandoffSheet(teamId: teamId, folderId: folderId, folderTitle: banner.folderTitle ?? banner.title)
                                } label: {
                                    Text(verbatim: NBLocalization.text("Handoff notes"))
                                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                        .foregroundColor(Color(TeamFeedListLook.accentText))
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    } else if let prompt = banner.shiftEndPromptText, !prompt.isEmpty {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Image(systemName: "clock")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(Color(TeamBannerLook.amberTint))
                                .accessibilityHidden(true)
                            Text(verbatim: prompt)
                                .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                .foregroundColor(Color(TeamBannerLook.amberTint))
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 4)
                            if banner.dutyStatus == nil, let folderId = banner.folderId, let teamId = TeamFeedList.shared.root?.teamId {
                                Button {
                                    TeamScheduleActions.presentHandoffSheet(teamId: teamId, folderId: folderId, folderTitle: banner.folderTitle ?? banner.title)
                                } label: {
                                    Text(verbatim: NBLocalization.text("Leave handoff"))
                                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                        .foregroundColor(Color(TeamFeedListLook.accentText))
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }

                    if let presenceText = banner.presenceText, !presenceText.isEmpty {
                        Text(verbatim: "● \(presenceText)")
                            .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamBannerLook.presenceTint))
                    }

                    if banner.isRankedForTeam {
                        HStack(spacing: 6) {
                            Image(systemName: "arrow.up.arrow.down")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(Color(TeamBannerLook.mutedText))
                                .accessibilityHidden(true)
                            Text(verbatim: NBLocalization.text("Ranked for the team."))
                                .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                .foregroundColor(Color(TeamBannerLook.primaryText))
                            Spacer(minLength: 4)
                            Button {
                                RelevanceLearnedPresenter.show(scope: RelevanceLearnedRules.team, tab: nil)
                            } label: {
                                Text(verbatim: NBLocalization.text("What it has learned"))
                                    .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                                    .foregroundColor(Color(TeamFeedListLook.accentText))
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("team-banner-ranked-learned")
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
                .background(Color(banner.hasUrgentAlert ? TeamBannerLook.alertUrgentBackground : TeamBannerLook.alertCalmBackground))
                .overlay(alignment: .bottom) {
                    Rectangle().fill(Color(TeamBannerLook.hairline)).frame(height: 0.5)
                }
                .accessibilityIdentifier("team-banner-alerts")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("team-banner")
    }
}
