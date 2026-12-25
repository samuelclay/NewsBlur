//
//  TeamFeedList.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit

/// TeamFeedList.swift keeps what the feed list answer says about the viewer's team (apps/reader/views.py
/// _team_folder_keys, the web's media/js/newsblur/common/assetmodel.js set_team_folders): each team folder by flat
/// path (team_folders), the team sites the viewer reads with the team and their mode (team_sites), who reads each
/// shared site with the team (team_site_readers), who gets each read receipts site (team_site_receivers), and every
/// team site the viewer sees in any mode (team_site_modes, which an older server leaves out). An account on no team
/// gets none of these keys, and every question here then answers as if there were no team, so FeedsObjCViewController.m
/// and the story list draw exactly what they drew before.
@objcMembers final class TeamFeedList: NSObject {
    static let shared = TeamFeedList()

    /// apps/reader/folders.py joins a folder's titles with this to name its flat path; FeedsObjCViewController.m
    /// fixFolderNames shows a nested folder with the other.
    static let flatSeparator = " - "
    static let nativeSeparator = " ▸ "

    private(set) var folders: [String: TeamFolderEntry] = [:]
    private var foldersByNativeName: [String: TeamFolderEntry] = [:]
    private(set) var teamSites: [String: String] = [:]
    private(set) var siteReaders: [String: [Int]] = [:]
    private(set) var siteReceivers: [String: [Int]] = [:]
    private(set) var siteModes: [String: String]?
    private(set) var viewerId: Int?
    /// Usernames of people who have left the team, from story lists (team_former_readers), by user id.
    private(set) var formerNames: [String: String] = [:]
    private(set) var root: TeamFolderEntry?
    /// Reading together state from the feed list (Step 17, matching assetmodel.js).
    private(set) var teamSaved: TeamSavedSummary = TeamSavedSummary()
    private(set) var teamPresence: [Int: TeamPresenceEntry] = [:]
    private(set) var teamPresenceHidden: Bool = false
    private(set) var teamAwaySince: Int?
    private(set) var teamAwayHours: Int = 8
    private(set) var teamNoticesUnread: Int = 0
    /// Coverage and schedules state from the feed list and live pubsub (Step 18).
    private(set) var teamHandoffs: [Int: TeamHandoffNote] = [:]
    private(set) var teamTimeOff: [TeamTimeOff] = []

    var isOnTeam: Bool { root != nil }
    var members: [TeamMember] { root?.members ?? [] }
    var teamName: String { root?.teamName ?? root?.title ?? "" }
    var rootNativeName: String? { root.map { Self.nativeName($0.path) } }
    /// Flat-team principle: every active teammate has full collaborative permissions.
    var isManagerOrOwner: Bool { root != nil }

    static func nativeName(_ path: [String]) -> String { path.joined(separator: nativeSeparator) }

    func reset() {
        folders = [:]
        foldersByNativeName = [:]
        teamSites = [:]
        siteReaders = [:]
        siteReceivers = [:]
        siteModes = nil
        viewerId = nil
        formerNames = [:]
        root = nil
        teamSaved = TeamSavedSummary()
        teamPresence = [:]
        teamPresenceHidden = false
        teamAwaySince = nil
        teamAwayHours = 8
        teamNoticesUnread = 0
        teamHandoffs = [:]
        teamTimeOff = []
    }

    /// Posted once the team keys of a feed list answer are kept, so a team menu's sheet or question still open can
    /// follow a change made elsewhere (TeamMenuActions.swift).
    static let didUpdateNotification = Notification.Name("TeamFeedListDidUpdate")

    /// Keeps the team keys of a feed list answer, network or cached. An answer without them clears everything.
    func update(fromFeedList results: [AnyHashable: Any]?) {
        reset()
        defer { NotificationCenter.default.post(name: Self.didUpdateNotification, object: self) }
        guard let results else { return }
        viewerId = TeamReadStatus.intValue(results["user_id"])
        guard let teamFolders = results["team_folders"] as? [String: Any] else { return }
        for (flatPath, value) in teamFolders {
            guard let entry = TeamFolderEntry(json: value) else { continue }
            folders[flatPath] = entry
            foldersByNativeName[Self.nativeName(entry.path)] = entry
            if entry.isRoot { root = entry }
        }
        teamSites = Self.stringMap(results["team_sites"])
        siteReaders = Self.idListMap(results["team_site_readers"])
        siteReceivers = Self.idListMap(results["team_site_receivers"])
        siteModes = results["team_site_modes"] is [String: Any] ? Self.stringMap(results["team_site_modes"]) : nil
        if let saved = TeamSavedSummary(json: results["team_saved"]) {
            teamSaved = saved
        }
        teamPresence = Self.presenceMap(results["team_presence"])
        teamPresenceHidden = (results["team_presence_hidden"] as? NSNumber)?.boolValue == true
        teamAwaySince = TeamReadStatus.intValue(results["team_away_since"])
        if let hours = TeamReadStatus.intValue(results["team_away_hours"]), hours > 0 {
            teamAwayHours = hours
        }
        teamNoticesUnread = TeamReadStatus.intValue(results["team_notices_unread"]) ?? 0
        if let rawHandoffs = results["team_handoffs"] as? [String: Any] {
            var map: [Int: TeamHandoffNote] = [:]
            for (k, v) in rawHandoffs {
                if let fid = Int(k), let note = TeamHandoffNote(json: v) {
                    map[fid] = note
                }
            }
            teamHandoffs = map
        }
        if let rawOff = results["team_time_off"] as? [Any] {
            teamTimeOff = rawOff.compactMap(TeamTimeOff.init(json:))
        }
    }

    private static func presenceMap(_ value: Any?) -> [Int: TeamPresenceEntry] {
        guard let raw = value as? [String: Any] else { return [:] }
        var map: [Int: TeamPresenceEntry] = [:]
        for (key, item) in raw {
            guard let uid = Int(key), let dict = item as? [String: Any],
                  let place = dict["place"] as? String, !place.isEmpty,
                  let since = TeamReadStatus.intValue(dict["since"]) else { continue }
            map[uid] = TeamPresenceEntry(place: place, since: since)
        }
        return map
    }

    // MARK: - Reading together live state (Step 17)

    func updateTeamSaved(_ json: Any?) {
        guard let saved = TeamSavedSummary(json: json) else { return }
        teamSaved = saved
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func updatePresence(userId: Int, place: String, at: Int) {
        if place == "none" {
            teamPresence.removeValue(forKey: userId)
        } else {
            teamPresence[userId] = TeamPresenceEntry(place: place, since: at)
        }
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func setPresenceHidden(_ hidden: Bool) {
        teamPresenceHidden = hidden
        if hidden, let viewerId {
            teamPresence.removeValue(forKey: viewerId)
        }
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func setAwaySince(_ since: Int?) {
        teamAwaySince = since
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func updateHandoff(folderId: Int, note: TeamHandoffNote?) {
        if let note {
            teamHandoffs[folderId] = note
        } else {
            teamHandoffs.removeValue(forKey: folderId)
        }
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func setAwayHours(_ hours: Int) {
        teamAwayHours = max(1, hours)
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func setNoticesUnread(_ count: Int) {
        teamNoticesUnread = max(0, count)
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    func incrementNoticesUnread() {
        teamNoticesUnread += 1
        NotificationCenter.default.post(name: Self.didUpdateNotification, object: self)
    }

    /// Teammates who can see a site (or everyone on the team for a private story handed/added via Q10).
    func siteViewers(feedId: String?, isPrivate: Bool = false) -> [TeamMember] {
        guard isOnTeam else { return [] }
        if isPrivate || !isTeamSite(feedId) {
            return members
        }
        guard let feedId else { return members }
        if let ids = siteReceivers[feedId], !ids.isEmpty {
            let set = Set(ids)
            return members.filter { set.contains($0.userId) }
        }
        if let ids = siteReaders[feedId], !ids.isEmpty {
            let set = Set(ids)
            return members.filter { set.contains($0.userId) }
        }
        return members
    }

    /// Live teammates reading a team folder right now (suppressed on personal folders per Q12).
    func presenceForFolder(id: Int?, readMode: String?) -> [Int] {
        TeamStoryRules.presenceForFolder(folderId: id, presence: teamPresence, viewerId: viewerId, readMode: readMode)
    }

    /// Query parameter suffix `&team_place=...` appended on page 1 of team folder or site fetches so teammates see
    /// where each other are reading (suppressed when hidden or on personal folders).
    @objc(teamPlaceQueryParamForFeedId:nativeFolder:)
    func teamPlaceQueryParam(feedId: String?, nativeFolder: String?) -> String {
        guard isOnTeam, !teamPresenceHidden else { return "" }
        if let nativeFolder, let entry = entry(forNativeFolder: nativeFolder) {
            guard entry.readMode != "personal", let folderId = entry.id else { return "" }
            return "&team_place=folder:\(folderId)"
        }
        if let feedId, isTeamSite(feedId), siteMode(feedId) != "personal" {
            return "&team_place=feed:\(feedId)"
        }
        return ""
    }

    /// Keeps the usernames a story list gives for readers who have left the team.
    func takeFormerReaders(_ results: [AnyHashable: Any]?) {
        guard let former = results?["team_former_readers"] as? [String: Any] else { return }
        for (userId, name) in former {
            if let name = name as? String { formerNames[userId] = name }
        }
    }

    private static func stringMap(_ value: Any?) -> [String: String] {
        guard let dictionary = value as? [String: Any] else { return [:] }
        var map: [String: String] = [:]
        for (key, mode) in dictionary {
            if let mode = mode as? String { map[key] = mode }
        }
        return map
    }

    private static func idListMap(_ value: Any?) -> [String: [Int]] {
        guard let dictionary = value as? [String: Any] else { return [:] }
        var map: [String: [Int]] = [:]
        for (key, ids) in dictionary {
            map[key] = (ids as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        }
        return map
    }

    // MARK: - Folders

    func entry(forNativeFolder name: String?) -> TeamFolderEntry? {
        guard let name else { return nil }
        return foldersByNativeName[name]
    }

    var allEntries: [TeamFolderEntry] { Array(folders.values) }

    /// The team folder with this id as the latest feed list has it, or nil once it is gone or no longer the viewer's.
    func entry(withId id: Int?) -> TeamFolderEntry? {
        guard let id else { return nil }
        return folders.values.first { $0.id == id }
    }

    /// The team folder a menu acted on, found again in the latest feed list: by id, or the top level folder when it
    /// was the top level folder (which a team with no folders yet has without an id).
    func current(_ entry: TeamFolderEntry) -> TeamFolderEntry? {
        entry.isRoot ? root : self.entry(withId: entry.id)
    }

    @objc(isTeamFolder:) func isTeamFolder(_ nativeName: String?) -> Bool {
        entry(forNativeFolder: nativeName) != nil
    }

    @objc(isTeamRootFolder:) func isTeamRootFolder(_ nativeName: String?) -> Bool {
        entry(forNativeFolder: nativeName)?.isRoot == true
    }

    /// The feed list's folder order with the team's folders moved, in their own order, to sit right after All Site
    /// Stories and before the person's own folders, so the team's tree is never mistaken for theirs and never split
    /// by a folder of theirs that sorts between its rows. On no team the order is returned as it is.
    @objc(orderedFolderNames:) func orderedFolderNames(_ names: [String]) -> [String] {
        guard isOnTeam, let anchor = names.firstIndex(of: "everything") else { return names }
        let teamNames = names.filter { foldersByNativeName[$0] != nil }
        guard !teamNames.isEmpty else { return names }
        var ordered = names.filter { foldersByNativeName[$0] == nil }
        let insertAt = (ordered.firstIndex(of: "everything") ?? min(anchor, ordered.count - 1)) + 1
        ordered.insert(contentsOf: teamNames, at: insertAt)
        return ordered
    }

    // MARK: - Sites

    /// The site's mode for the viewer, personal included, or nil for a site that isn't the team's. A feed list without
    /// team_site_modes answers from team_sites, which leaves out sites in personal folders only.
    func siteMode(_ feedId: String?) -> String? {
        guard let feedId else { return nil }
        if let siteModes { return siteModes[feedId] }
        return teamSites[feedId]
    }

    @objc(isTeamSite:) func isTeamSite(_ feedId: String?) -> Bool {
        siteMode(feedId) != nil
    }

    /// The mode a site is read in with the team (shared or receipts), or nil for a site read alone.
    func readMode(_ feedId: String?) -> String? {
        guard let feedId else { return nil }
        return teamSites[feedId]
    }

    /// The team folders that hold a site, by native name, deepest first.
    func teamFolderNames(holding feedId: String, folderFeeds: [String: [String]], subfolderFeeds: [String: [String]]) -> [String] {
        foldersByNativeName.keys.filter { name in
            (folderFeeds[name] ?? []).contains(feedId) && !(subfolderFeeds[name] ?? []).contains(feedId)
        }.sorted { $0.components(separatedBy: Self.nativeSeparator).count > $1.components(separatedBy: Self.nativeSeparator).count }
    }

    // MARK: - What the feed list draws

    /// "5 teammates" on the team's top level folder.
    func memberCountText() -> String? {
        guard let root, !root.members.isEmpty else { return nil }
        return TeamReadStatus.plural(NBLocalization.text("%@ teammates"), [NSNumber(value: root.members.count)])
    }

    /// The teammates assigned to a team folder, as the feed list draws their faces.
    func assignees(forNativeFolder name: String?) -> [TeamMember] {
        guard let entry = entry(forNativeFolder: name) else { return [] }
        return entry.assignees.compactMap { TeamReadStatus.member(members, $0) }
    }

    /// "Assigned to maya and devon", for VoiceOver.
    @objc(assignedTextForNativeFolder:) func assignedText(forNativeFolder name: String?) -> String? {
        let names = assignees(forNativeFolder: name).map(\.username)
        guard !names.isEmpty else { return nil }
        return String(format: NBLocalization.text("Assigned to %@."), TeamReadStatus.listNames(names))
    }

    /// The read receipts or personal mark of a team folder, counting its own sites (those the feed list holds in it and
    /// in none of its folders) that the viewer reads in a more shared way.
    func modeMark(forNativeFolder name: String?, ownFeedIds: [String]) -> TeamModeMark? {
        guard let entry = entry(forNativeFolder: name) else { return nil }
        return TeamReadStatus.modeMark(mode: entry.readMode,
                                       moreShared: TeamReadStatus.moreSharedCount(mode: entry.readMode, feedIds: ownFeedIds, teamSites: teamSites))
    }

    /// "Muted for the team by devon" on a team site a teammate muted, from the feed list's team_muted_by.
    @objc(mutedTextForFeed:) func mutedText(forFeed feed: [AnyHashable: Any]?) -> String? {
        guard isOnTeam, let feed, let mutedBy = feed["team_muted_by"] as? [String: Any],
              let username = mutedBy["username"] as? String, !username.isEmpty else { return nil }
        return String(format: NBLocalization.text("Muted for the team by %@"), username)
    }

    /// What VoiceOver says about the team badge on a private copy of a team site, by the site's mode.
    func privateCopyDescription(feedId: String, folderTitles: [String]) -> String? {
        guard let mode = siteMode(feedId) else { return nil }
        let names = TeamReadStatus.listNames(folderTitles)
        let several = folderTitles.count > 1
        switch mode {
        case "personal":
            return String(format: several ?
                NBLocalization.text("Also in the team folders %@. Saving, training or muting it here counts for the whole team, and what you read stays your own.") :
                NBLocalization.text("Also in the team folder %@. Saving, training or muting it here counts for the whole team, and what you read stays your own."), names)
        case "receipts":
            return String(format: several ?
                NBLocalization.text("Also in the team folders %@. Saving, training or muting it here counts for the whole team, and your teammates see which stories you read.") :
                NBLocalization.text("Also in the team folder %@. Saving, training or muting it here counts for the whole team, and your teammates see which stories you read."), names)
        default:
            return String(format: several ?
                NBLocalization.text("Also in the team folders %@. Reading, saving, training or muting it here counts for the whole team.") :
                NBLocalization.text("Also in the team folder %@. Reading, saving, training or muting it here counts for the whole team."), names)
        }
    }
}

/// TeamFeedList.swift: the team's look in the feed list. The team's tree sits on a band of the team's blue over the
/// usual row color, with a stripe on its leading edge, the way the web tints its band (media/css/reader/reader.css
/// "Team feed list"). The band is drawn over whatever the row already painted, so it reads the same over the four
/// themes' rows and over the Mac's sidebar material.
@objcMembers final class TeamFeedListLook: NSObject {
    /// The team's blue: the web's --nb-team-accent, lighter on the dark themes.
    static var accent: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x5C89C9, sepiaRGB: 0x5C89C9, mediumRGB: 0x8FBDE8, darkRGB: 0x8FBDE8)
    }

    /// The blue for text and glyphs on the band: the web's --nb-team-accent-text.
    static var accentText: UIColor {
        ThemeManager.shared.color(fromLightRGB: 0x3F6AA6, sepiaRGB: 0x345C94, mediumRGB: 0xB5D4F0, darkRGB: 0xB5D4F0)
    }

    static var bandTint: UIColor {
        accent.withAlphaComponent(ThemeManager.shared.isDarkTheme ? 0.14 : 0.11)
    }

    /// A row's color with the band laid over it, opaque over an opaque row. Over a clear row, such as the Mac
    /// sidebar's, the band alone, which the material shows through.
    @objc(bandOver:) static func band(over base: UIColor) -> UIColor {
        var red: CGFloat = 0, green: CGFloat = 0, blue: CGFloat = 0, alpha: CGFloat = 0
        guard base.getRed(&red, green: &green, blue: &blue, alpha: &alpha), alpha > 0 else { return bandTint }
        var tintRed: CGFloat = 0, tintGreen: CGFloat = 0, tintBlue: CGFloat = 0, tintAlpha: CGFloat = 0
        bandTint.getRed(&tintRed, green: &tintGreen, blue: &tintBlue, alpha: &tintAlpha)
        func mix(_ under: CGFloat, _ over: CGFloat) -> CGFloat { under * (1 - tintAlpha) + over * tintAlpha }
        return UIColor(red: mix(red, tintRed), green: mix(green, tintGreen), blue: mix(blue, tintBlue), alpha: alpha)
    }

    /// Paints the band over a row or folder header the caller has already painted.
    static func drawBand(in rect: CGRect, stripe: Bool, rightToLeft: Bool) {
        bandTint.setFill()
        UIRectFillUsingBlendMode(rect, .normal)
        guard stripe else { return }
        accent.setFill()
        let stripeRect = CGRect(x: rightToLeft ? rect.maxX - 3 : rect.minX, y: rect.minY, width: 3, height: rect.height)
        UIRectFill(stripeRect)
    }

    /// A face's color: the hue the web gives a username (common/team_feed_list.js hue), as the team dialog draws it.
    static func faceColor(for username: String) -> UIColor {
        let hue = username.unicodeScalars.reduce(0) { ($0 * 31 + Int($1.value)) % 360 }
        let dark = ThemeManager.shared.isDarkTheme
        return hslColor(hue: CGFloat(hue), saturation: dark ? 0.30 : 0.34, lightness: dark ? 0.44 : 0.54)
    }

    private static func hslColor(hue: CGFloat, saturation: CGFloat, lightness: CGFloat) -> UIColor {
        let brightness = lightness + saturation * min(lightness, 1 - lightness)
        let hsbSaturation = brightness == 0 ? 0 : 2 * (1 - lightness / brightness)
        return UIColor(hue: hue / 360, saturation: hsbSaturation, brightness: brightness, alpha: 1)
    }

    /// Draws the faces of who is assigned to a team folder, ending at trailingX, and returns the width they took.
    @objc(drawFacesForNativeFolder:trailingX:midY:size:ring:rightToLeft:within:)
    static func drawFaces(forNativeFolder name: String, trailingX: CGFloat, midY: CGFloat, size: CGFloat,
                          ring: UIColor?, rightToLeft: Bool, within bounds: CGRect) -> CGFloat {
        drawFaces(TeamFeedList.shared.assignees(forNativeFolder: name), trailingX: trailingX, midY: midY, size: size,
                  ring: ring ?? .clear, rightToLeft: rightToLeft, within: bounds)
    }

    /// A team folder's name as the feed list draws it: on the top level folder followed by how many teammates there
    /// are, and on a read receipts or personal folder followed by its mode's glyph.
    @objc(folderTitle:nativeName:ownFeedIds:font:textColor:paragraphStyle:)
    static func folderTitle(_ title: String, nativeName: String, ownFeedIds: [String], font: UIFont, textColor: UIColor,
                            paragraphStyle: NSParagraphStyle) -> NSAttributedString {
        let team = TeamFeedList.shared
        let text = NSMutableAttributedString(string: title, attributes: [.font: font, .foregroundColor: textColor,
                                                                        .paragraphStyle: paragraphStyle])
        let small = UIFont(name: "WhitneySSm-Book", size: max(9, font.pointSize * 0.85)) ?? font
        if let mark = team.modeMark(forNativeFolder: nativeName, ownFeedIds: ownFeedIds),
           let glyph = modeGlyph(isReceipts: mark.isReceipts, pointSize: small.pointSize) {
            let attachment = NSTextAttachment(image: glyph)
            attachment.bounds = CGRect(x: 0, y: (small.capHeight - glyph.size.height) / 2, width: glyph.size.width, height: glyph.size.height)
            text.append(NSAttributedString(string: "  ", attributes: [.font: font, .paragraphStyle: paragraphStyle]))
            text.append(NSAttributedString(attachment: attachment))
        }
        if team.isTeamRootFolder(nativeName), let count = team.memberCountText() {
            text.append(NSAttributedString(string: "  " + count, attributes: [.font: small, .foregroundColor: accentText,
                                                                              .paragraphStyle: paragraphStyle]))
        }
        return text
    }

    /// Draws up to three faces ending at trailingX, centered on midY, and returns the width they took.
    static func drawFaces(_ members: [TeamMember], trailingX: CGFloat, midY: CGFloat, size: CGFloat,
                          ring: UIColor, rightToLeft: Bool, within bounds: CGRect) -> CGFloat {
        let shown = Array(members.prefix(3))
        guard !shown.isEmpty else { return 0 }
        let overlap = size * 0.3
        let width = size + CGFloat(shown.count - 1) * (size - overlap)
        var x = trailingX - width
        let font = UIFont(name: "WhitneySSm-Medium", size: size * 0.55) ?? UIFont.boldSystemFont(ofSize: size * 0.55)
        for member in shown {
            var faceRect = CGRect(x: x, y: midY - size / 2, width: size, height: size)
            if rightToLeft { faceRect.origin.x = bounds.maxX - (faceRect.maxX - bounds.minX) }
            ring.setFill()
            UIBezierPath(ovalIn: faceRect.insetBy(dx: -1.5, dy: -1.5)).fill()
            faceColor(for: member.username).setFill()
            UIBezierPath(ovalIn: faceRect).fill()
            let letter = String(member.username.prefix(1)).uppercased() as NSString
            let attributes: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: UIColor.white]
            let letterSize = letter.size(withAttributes: attributes)
            letter.draw(at: CGPoint(x: faceRect.midX - letterSize.width / 2, y: faceRect.midY - letterSize.height / 2),
                        withAttributes: attributes)
            x += size - overlap
        }
        return width
    }

    /// The team glyph, the web's users-three, in the team's blue.
    static func teamGlyph(pointSize: CGFloat) -> UIImage? {
        UIImage(systemName: "person.3.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: pointSize, weight: .semibold))?
            .withTintColor(accentText, renderingMode: .alwaysOriginal)
    }

    /// The read receipts (eye) or personal (person) glyph, the Coverage tab's marks on the web.
    static func modeGlyph(isReceipts: Bool, pointSize: CGFloat) -> UIImage? {
        UIImage(systemName: isReceipts ? "eye.fill" : "person.fill",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: pointSize, weight: .semibold))?
            .withTintColor(accentText, renderingMode: .alwaysOriginal)
    }

    /// The small team badge on a private copy of a team site's favicon.
    static func drawPrivateCopyBadge(onFavicon faviconRect: CGRect, ring: UIColor) {
        let size: CGFloat = 9
        let badge = CGRect(x: faviconRect.maxX - size + 3, y: faviconRect.maxY - size + 3, width: size, height: size)
        ring.setFill()
        UIBezierPath(ovalIn: badge.insetBy(dx: -1.5, dy: -1.5)).fill()
        accent.setFill()
        UIBezierPath(ovalIn: badge).fill()
        if let glyph = UIImage(systemName: "person.2.fill", withConfiguration: UIImage.SymbolConfiguration(pointSize: 5, weight: .bold))?
            .withTintColor(.white, renderingMode: .alwaysOriginal) {
            let glyphSize = glyph.size
            glyph.draw(in: CGRect(x: badge.midX - glyphSize.width / 2, y: badge.midY - glyphSize.height / 2,
                                  width: glyphSize.width, height: glyphSize.height))
        }
    }
}
