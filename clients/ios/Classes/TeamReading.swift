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

    /// The banner for the open story list, or nil: a team folder's river, or one team site's stories. Rivers that mix
    /// the person's own sites with team sites, such as All Site Stories, have none, since no one sentence is true of
    /// them.
    static func bannerForOpenList() -> TeamBanner? {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let root = team.root, let appDelegate, let collection = appDelegate.storiesCollection else { return nil }
        guard !collection.isSocialView, !collection.isSocialRiverView, !collection.isSavedView, !collection.isReadView,
              !collection.isWidgetView, !collection.isDailyBriefing, !collection.isDashboard, !collection.isTrending,
              !collection.inSearch else { return nil }
        if collection.isRiverView {
            guard let entry = team.entry(forNativeFolder: collection.activeFolder) else { return nil }
            let feedIds = (appDelegate.feedIds(forFolderTitle: collection.activeFolder) ?? []).compactMap(TeamReadStatus.feedKey)
            let reading = TeamReadStatus.riverReading(entry, folders: team.allEntries, feedIds: feedIds,
                                                      teamSites: team.teamSites, siteReaders: team.siteReaders)
            var banner = TeamReadStatus.banner(isSite: false, entry: entry, mode: reading.mode, people: reading.people,
                                               shared: reading.shared, teamName: team.teamName, members: team.members,
                                               viewerId: team.viewerId, canEdit: root.canEdit)
            banner?.notify = notifyLine(entry, root: root)
            let presentIds = team.presenceForFolder(id: entry.id, readMode: entry.readMode)
            if !presentIds.isEmpty {
                banner?.presenceText = TeamStoryRules.presenceLineText(userIds: presentIds, members: team.members)
            }
            banner?.mustReadCount = unackedMustReadCount(in: collection)
            banner?.folderTitle = entry.title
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
                                           members: team.members, viewerId: team.viewerId, canEdit: root.canEdit)
        banner?.mustReadCount = unackedMustReadCount(in: collection)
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

/// TeamReading.swift: the banner above a team folder's or site's stories in the story table (FeedDetailObjCViewController.m
/// sets it as the table's header, so it scrolls away with the stories as the web's does).
final class TeamBannerView: UIView {
    private let stack = UIStackView()
    private let label = UILabel()
    private let assignedRow = UIStackView()
    private let assignedLabel = UILabel()
    private let settingsButton = UIButton(type: .system)
    private let notifyLabel = UILabel()
    private let notifyButton = UIButton(type: .system)
    private let presenceLabel = UILabel()
    private let dutyLabel = UILabel()
    private let handoffLabel = UILabel()
    private let handoffButton = UIButton(type: .system)
    private let mustReadButton = UIButton(type: .system)
    private static let settingsHeight: CGFloat = 20
    private var facesWidth: CGFloat = 0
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
        backgroundColor = TeamFeedListLook.band(over: ThemeManager.shared.storyListBackgroundColor)
        accessibilityIdentifier = "team-banner"

        let stripe = UIView()
        stripe.backgroundColor = TeamFeedListLook.accent
        stripe.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stripe)

        let icon = UIImageView(image: TeamFeedListLook.teamGlyph(pointSize: 13))
        icon.contentMode = .scaleAspectFit
        icon.setContentHuggingPriority(.required, for: .horizontal)
        icon.isAccessibilityElement = false

        label.numberOfLines = 0
        label.adjustsFontForContentSizeCategory = true
        label.attributedText = Self.text(for: banner)

        let textColumn = UIStackView(arrangedSubviews: [label])
        textColumn.axis = .vertical
        textColumn.spacing = 6
        if let assigned = banner.assigned {
            let faces = TeamFacesView(members: banner.assigneeIds.compactMap { TeamReadStatus.member(TeamFeedList.shared.members, $0) })
            facesWidth = faces.intrinsicContentSize.width
            assignedLabel.numberOfLines = 0
            assignedLabel.adjustsFontForContentSizeCategory = true
            assignedLabel.font = Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
            assignedLabel.textColor = Self.detailColor
            assignedLabel.text = assigned
            assignedRow.axis = .horizontal
            assignedRow.spacing = 6
            assignedRow.alignment = .center
            assignedRow.addArrangedSubview(faces)
            assignedRow.addArrangedSubview(assignedLabel)
            textColumn.addArrangedSubview(assignedRow)
        }
        if let line = banner.notify {
            // TeamReading.swift: what the folder's notification rule sends, how often, to whom and how many it reaches,
            // with the checkup, or the way to set them up.
            notifyLabel.numberOfLines = 0
            notifyLabel.adjustsFontForContentSizeCategory = true
            notifyLabel.attributedText = Self.notifyText(for: line)
            notifyLabel.accessibilityIdentifier = "team-banner-notify"
            textColumn.addArrangedSubview(notifyLabel)
            var configuration = UIButton.Configuration.plain()
            configuration.title = line.sends ? NBLocalization.text("Checkup") : NBLocalization.text("Set them up")
            configuration.image = UIImage(systemName: "bell.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11))
            configuration.imagePadding = 4
            configuration.contentInsets = .zero
            configuration.baseForegroundColor = TeamFeedListLook.accentText
            configuration.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
                var attributes = attributes
                attributes.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
                return attributes
            }
            notifyButton.configuration = configuration
            notifyButton.contentHorizontalAlignment = .leading
            notifyButton.accessibilityIdentifier = "team-banner-notify-button"
            notifyButton.addTarget(self, action: #selector(openNotifications), for: .touchUpInside)
            notifyButton.heightAnchor.constraint(equalToConstant: Self.settingsHeight).isActive = true
            textColumn.addArrangedSubview(notifyButton)
        }
        if let presenceText = banner.presenceText, !presenceText.isEmpty {
            presenceLabel.numberOfLines = 0
            presenceLabel.adjustsFontForContentSizeCategory = true
            presenceLabel.font = Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
            presenceLabel.textColor = ThemeManager.shared.color(fromLightRGB: 0x2E7D32, sepiaRGB: 0x2E7D32, mediumRGB: 0x81C784, darkRGB: 0x81C784)
            presenceLabel.text = "● \(presenceText)"
            textColumn.addArrangedSubview(presenceLabel)
        }
        if let duty = banner.dutyStatus {
            dutyLabel.numberOfLines = 0
            dutyLabel.adjustsFontForContentSizeCategory = true
            dutyLabel.font = Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
            dutyLabel.textColor = duty.fallback
                ? ThemeManager.shared.color(fromLightRGB: 0x9A5308, sepiaRGB: 0x9A5308, mediumRGB: 0xF3C178, darkRGB: 0xF3C178)
                : TeamFeedListLook.accentText
            dutyLabel.text = duty.nextLine.map { "\(duty.primary) · \($0)" } ?? duty.primary
            textColumn.addArrangedSubview(dutyLabel)
        }
        if let note = banner.handoffNote {
            handoffLabel.numberOfLines = 3
            handoffLabel.adjustsFontForContentSizeCategory = true
            handoffLabel.font = Self.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
            handoffLabel.textColor = Self.detailColor
            let author = note.author ?? NBLocalization.text("A teammate")
            handoffLabel.text = String(format: NBLocalization.text("Handoff from %1$@: %2$@"), author, note.text)
            textColumn.addArrangedSubview(handoffLabel)
        } else if let prompt = banner.shiftEndPromptText {
            handoffLabel.numberOfLines = 0
            handoffLabel.adjustsFontForContentSizeCategory = true
            handoffLabel.font = Self.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
            handoffLabel.textColor = ThemeManager.shared.color(fromLightRGB: 0x9A5308, sepiaRGB: 0x9A5308, mediumRGB: 0xF3C178, darkRGB: 0xF3C178)
            handoffLabel.text = prompt
            textColumn.addArrangedSubview(handoffLabel)
        }
        if banner.folderId != nil && (banner.dutyStatus != nil || banner.handoffNote != nil || banner.shiftEndPromptText != nil) {
            var configuration = UIButton.Configuration.plain()
            configuration.title = banner.handoffNote != nil ? NBLocalization.text("Handoff notes") : NBLocalization.text("Leave handoff")
            configuration.image = UIImage(systemName: "note.text", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11))
            configuration.imagePadding = 4
            configuration.contentInsets = .zero
            configuration.baseForegroundColor = TeamFeedListLook.accentText
            configuration.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
                var attributes = attributes
                attributes.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
                return attributes
            }
            handoffButton.configuration = configuration
            handoffButton.contentHorizontalAlignment = .leading
            handoffButton.addTarget(self, action: #selector(openHandoff), for: .touchUpInside)
            handoffButton.heightAnchor.constraint(equalToConstant: Self.settingsHeight).isActive = true
            textColumn.addArrangedSubview(handoffButton)
        }
        if banner.mustReadCount > 0 {
            var configuration = UIButton.Configuration.plain()
            let countWord = banner.mustReadCount == 1
                ? NBLocalization.text("1 must read · Show it")
                : String(format: NBLocalization.text("%d must reads · Show them"), banner.mustReadCount)
            configuration.title = countWord
            configuration.image = UIImage(systemName: "exclamationmark.circle.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11))
            configuration.imagePadding = 4
            configuration.contentInsets = .zero
            configuration.baseForegroundColor = ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80)
            configuration.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
                var attributes = attributes
                attributes.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
                return attributes
            }
            mustReadButton.configuration = configuration
            mustReadButton.contentHorizontalAlignment = .leading
            mustReadButton.addTarget(self, action: #selector(openMustRead), for: .touchUpInside)
            mustReadButton.heightAnchor.constraint(equalToConstant: Self.settingsHeight).isActive = true
            textColumn.addArrangedSubview(mustReadButton)
        }
        if banner.canOpenSettings {
            // TeamReading.swift: those who may change the team's folders get the folder's settings, as on the web.
            var configuration = UIButton.Configuration.plain()
            configuration.title = NBLocalization.text("Folder settings")
            configuration.image = UIImage(systemName: "gearshape.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: 11))
            configuration.imagePadding = 4
            configuration.contentInsets = .zero
            configuration.baseForegroundColor = TeamFeedListLook.accentText
            configuration.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
                var attributes = attributes
                attributes.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 12, style: .caption1)
                return attributes
            }
            settingsButton.configuration = configuration
            settingsButton.contentHorizontalAlignment = .leading
            settingsButton.accessibilityIdentifier = "team-banner-settings"
            settingsButton.addTarget(self, action: #selector(openSettings), for: .touchUpInside)
            settingsButton.heightAnchor.constraint(equalToConstant: Self.settingsHeight).isActive = true
            textColumn.addArrangedSubview(settingsButton)
        }

        stack.axis = .horizontal
        stack.alignment = .top
        stack.spacing = 10
        stack.addArrangedSubview(icon)
        stack.addArrangedSubview(textColumn)
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)

        NSLayoutConstraint.activate([
            stripe.leadingAnchor.constraint(equalTo: leadingAnchor),
            stripe.topAnchor.constraint(equalTo: topAnchor),
            stripe.bottomAnchor.constraint(equalTo: bottomAnchor),
            stripe.widthAnchor.constraint(equalToConstant: 3),
            stack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 16),
            stack.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -14),
            stack.topAnchor.constraint(equalTo: topAnchor, constant: 11),
            stack.bottomAnchor.constraint(equalTo: bottomAnchor, constant: -11),
            icon.widthAnchor.constraint(equalToConstant: 20),
        ])

        let separator = UIView()
        separator.backgroundColor = ThemeManager.shared.color(fromLightRGB: 0xE9E8E4, sepiaRGB: 0xD4C8B8, mediumRGB: 0x333333, darkRGB: 0x222222)
        separator.translatesAutoresizingMaskIntoConstraints = false
        addSubview(separator)
        NSLayoutConstraint.activate([
            separator.leadingAnchor.constraint(equalTo: leadingAnchor),
            separator.trailingAnchor.constraint(equalTo: trailingAnchor),
            separator.bottomAnchor.constraint(equalTo: bottomAnchor),
            separator.heightAnchor.constraint(equalToConstant: 0.5),
        ])
    }

    required init?(coder: NSCoder) {
        fatalError("TeamBannerView is made in code")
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
            let color = line.failing ? ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80) :
                detailColor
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
            .font: font(name: "WhitneySSm-Medium", size: 13, style: .footnote),
            .foregroundColor: TeamFeedListLook.accentText,
        ])
        text.append(NSAttributedString(string: " " + banner.sentences.joined(separator: " "), attributes: [
            .font: font(name: "WhitneySSm-Book", size: 13, style: .footnote),
            .foregroundColor: detailColor,
        ]))
        return text
    }

    /// Sizes the banner to its content at this width, as a table header needs: the sentence measured at the width its
    /// column has, every line of it, then the assigned row.
    func resize(toWidth width: CGFloat) {
        let textWidth = max(1, width - 16 - 14 - 20 - 10)
        label.preferredMaxLayoutWidth = textWidth
        let sentenceHeight = ceil(label.attributedText?.boundingRect(with: CGSize(width: textWidth, height: .greatestFiniteMagnitude),
                                                                    options: [.usesLineFragmentOrigin, .usesFontLeading],
                                                                    context: nil).height ?? 0)
        var height = 11 + sentenceHeight + 11
        if banner.assigned != nil {
            let assignedWidth = max(1, textWidth - 6 - facesWidth)
            assignedLabel.preferredMaxLayoutWidth = assignedWidth
            let assignedHeight = ceil(((assignedLabel.text ?? "") as NSString).boundingRect(
                with: CGSize(width: assignedWidth, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: assignedLabel.font as Any], context: nil).height)
            height += 6 + max(20, assignedHeight)
        }
        if banner.notify != nil {
            notifyLabel.preferredMaxLayoutWidth = textWidth
            let notifyHeight = ceil(notifyLabel.attributedText?.boundingRect(with: CGSize(width: textWidth, height: .greatestFiniteMagnitude),
                                                                             options: [.usesLineFragmentOrigin, .usesFontLeading],
                                                                             context: nil).height ?? 0)
            height += 6 + notifyHeight + 6 + Self.settingsHeight
        }
        if let presenceText = banner.presenceText, !presenceText.isEmpty {
            presenceLabel.preferredMaxLayoutWidth = textWidth
            let presenceHeight = ceil((("● \(presenceText)") as NSString).boundingRect(
                with: CGSize(width: textWidth, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: presenceLabel.font as Any], context: nil).height)
            height += 6 + presenceHeight
        }
        if banner.dutyStatus != nil, let text = dutyLabel.text {
            dutyLabel.preferredMaxLayoutWidth = textWidth
            let dutyHeight = ceil((text as NSString).boundingRect(
                with: CGSize(width: textWidth, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: dutyLabel.font as Any], context: nil).height)
            height += 6 + dutyHeight
        }
        if (banner.handoffNote != nil || banner.shiftEndPromptText != nil), let text = handoffLabel.text {
            handoffLabel.preferredMaxLayoutWidth = textWidth
            let hHeight = ceil((text as NSString).boundingRect(
                with: CGSize(width: textWidth, height: .greatestFiniteMagnitude), options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: handoffLabel.font as Any], context: nil).height)
            height += 6 + min(hHeight, 60)
        }
        if banner.folderId != nil && (banner.dutyStatus != nil || banner.handoffNote != nil || banner.shiftEndPromptText != nil) {
            height += 6 + Self.settingsHeight
        }
        if banner.mustReadCount > 0 {
            height += 6 + Self.settingsHeight
        }
        if banner.canOpenSettings {
            height += 6 + Self.settingsHeight
        }
        measuredWidth = width
        frame = CGRect(x: 0, y: 0, width: width, height: ceil(height))
        setNeedsLayout()
    }
}

/// Up to three faces of teammates, overlapping, as the feed list draws them.
final class TeamFacesView: UIView {
    private let members: [TeamMember]
    private let size: CGFloat = 18

    init(members: [TeamMember]) {
        self.members = Array(members.prefix(3))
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
        _ = TeamFeedListLook.drawFaces(members, trailingX: bounds.maxX - 1, midY: bounds.midY, size: size,
                                       ring: TeamFeedListLook.band(over: ThemeManager.shared.storyListBackgroundColor),
                                       rightToLeft: nbIsRightToLeft, within: bounds)
    }
}

/// TeamReading.swift: the same banner above the story cards of the grid, list and magazine layouts
/// (FeedDetailGridView.swift).
struct TeamBannerCard: View {
    let banner: TeamBanner

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "person.3.fill")
                .font(.system(size: 13, weight: .semibold))
                .foregroundColor(Color(TeamFeedListLook.accentText))
                .frame(width: 20)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 6) {
                Text("\(Text(verbatim: banner.title).foregroundColor(Color(TeamFeedListLook.accentText))) \(Text(verbatim: banner.sentences.joined(separator: " ")).foregroundColor(Color(TeamBannerView.detailColor)))")
                    .font(.custom("WhitneySSm-Book", size: 13, relativeTo: .footnote))
                    .fixedSize(horizontal: false, vertical: true)
                if let assigned = banner.assigned {
                    HStack(spacing: 6) {
                        ForEach(banner.assigneeIds.compactMap { TeamReadStatus.member(TeamFeedList.shared.members, $0) }.prefix(3), id: \.userId) { member in
                            Text(String(member.username.prefix(1)).uppercased())
                                .font(.custom("WhitneySSm-Medium", size: 10, relativeTo: .caption2))
                                .foregroundColor(.white)
                                .frame(width: 18, height: 18)
                                .background(Circle().fill(Color(TeamFeedListLook.faceColor(for: member.username))))
                                .accessibilityHidden(true)
                        }
                        Text(assigned)
                            .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamBannerView.detailColor))
                    }
                }
                if let line = banner.notify {
                    Text((try? AttributedString(TeamBannerView.notifyText(for: line), including: \.uiKit)) ??
                         AttributedString(line.sentences.joined(separator: " ")))
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("team-banner-notify")
                    Button {
                        TeamBannerView.openNotifications(banner)
                    } label: {
                        Label(line.sends ? NBLocalization.text("Checkup") : NBLocalization.text("Set them up"), systemImage: "bell.fill")
                            .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamFeedListLook.accentText))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("team-banner-notify-button")
                }
                if let presenceText = banner.presenceText, !presenceText.isEmpty {
                    Text(verbatim: "● \(presenceText)")
                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                        .foregroundColor(Color(ThemeManager.shared.color(fromLightRGB: 0x2E7D32, sepiaRGB: 0x2E7D32, mediumRGB: 0x81C784, darkRGB: 0x81C784)))
                }
                if let duty = banner.dutyStatus {
                    Text(verbatim: duty.nextLine.map { "\(duty.primary) · \($0)" } ?? duty.primary)
                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                        .foregroundColor(duty.fallback ? TeamFolderLook.amber : Color(TeamFeedListLook.accentText))
                }
                if let note = banner.handoffNote {
                    let author = note.author ?? NBLocalization.text("A teammate")
                    Text(verbatim: String(format: NBLocalization.text("Handoff from %1$@: %2$@"), author, note.text))
                        .font(.custom("WhitneySSm-Book", size: 12, relativeTo: .caption))
                        .foregroundColor(Color(TeamBannerView.detailColor))
                        .lineLimit(3)
                } else if let prompt = banner.shiftEndPromptText {
                    Text(verbatim: prompt)
                        .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                        .foregroundColor(TeamFolderLook.amber)
                }
                if let folderId = banner.folderId, let teamId = TeamFeedList.shared.root?.teamId,
                   (banner.dutyStatus != nil || banner.handoffNote != nil || banner.shiftEndPromptText != nil) {
                    Button {
                        TeamScheduleActions.presentHandoffSheet(teamId: teamId, folderId: folderId, folderTitle: banner.folderTitle ?? banner.title)
                    } label: {
                        Label(banner.handoffNote != nil ? NBLocalization.text("Handoff notes") : NBLocalization.text("Leave handoff"), systemImage: "note.text")
                            .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamFeedListLook.accentText))
                    }
                    .buttonStyle(.plain)
                }
                if banner.mustReadCount > 0 {
                    Button {
                        TeamPlacesPresenter.presentMustRead()
                    } label: {
                        let label = banner.mustReadCount == 1
                            ? NBLocalization.text("1 must read · Show it")
                            : String(format: NBLocalization.text("%d must reads · Show them"), banner.mustReadCount)
                        Label(label, systemImage: "exclamationmark.circle.fill")
                            .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80)))
                    }
                    .buttonStyle(.plain)
                }
                if banner.canOpenSettings {
                    Button {
                        TeamDialogPresenter.present(tab: .folders, folderId: banner.folderId)
                    } label: {
                        Label(NBLocalization.text("Folder settings"), systemImage: "gearshape.fill")
                            .font(.custom("WhitneySSm-Medium", size: 12, relativeTo: .caption))
                            .foregroundColor(Color(TeamFeedListLook.accentText))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("team-banner-settings")
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.leading, 16)
        .padding(.trailing, 14)
        .padding(.vertical, 11)
        .background(Color(TeamFeedListLook.band(over: ThemeManager.shared.storyListBackgroundColor)))
        .overlay(alignment: .leading) {
            Rectangle().fill(Color(TeamFeedListLook.accent)).frame(width: 3)
        }
        .accessibilityElement(children: banner.canOpenSettings ? .contain : .combine)
        .accessibilityIdentifier("team-banner")
    }
}
