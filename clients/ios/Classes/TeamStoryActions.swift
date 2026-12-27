//
//  TeamStoryActions.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamStoryActions.swift renders and routes Reading together (Step 17 I1–I3) on the open story, story rows, live
/// realtime updates, and the iOS/macOS Share sheet ("Send to a teammate"). Mirrors web's views/team_story_view.js and
/// common/team_story_state.js.
@MainActor @objcMembers final class TeamStoryActions: NSObject {
    private static var appDelegate: NewsBlurAppDelegate? { NewsBlurAppDelegate.shared }

    // MARK: - Networking helper

    static func request(path: String, parameters: [String: Any]? = nil, post: Bool = false,
                        completion: @escaping ([String: Any]?, String?) -> Void) {
        guard let app = appDelegate, let host = app.url else {
            completion(nil, NBLocalization.text("Could not reach the server."))
            return
        }
        let account = app.activeUsername
        let url = "\(host)\(path)"
        let success: (URLSessionDataTask?, Any?) -> Void = { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                if let dict = response as? [String: Any] {
                    if let code = TeamReadStatus.intValue(dict["code"]), code < 0 {
                        let msg = (dict["message"] as? String) ?? NBLocalization.text("That didn't go through.")
                        completion(dict, msg)
                    } else {
                        completion(dict, nil)
                    }
                } else {
                    completion([:], nil)
                }
            }
        }
        let failure: (URLSessionDataTask?, Error?) -> Void = { _, error in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                completion(nil, error?.localizedDescription ?? NBLocalization.text("Could not reach the server."))
            }
        }
        if post {
            app.post(url, parameters: parameters, success: success, failure: failure)
        } else {
            app.get(url, parameters: parameters, success: success, failure: failure)
        }
    }

    // MARK: - Story dictionary mutation

    static func applyTeamStory(_ teamStoryDict: [String: Any]?, toStoryHash hash: String) {
        guard let app = appDelegate, let collection = app.storiesCollection else { return }
        func applyTo(_ story: [AnyHashable: Any]) -> NSMutableDictionary {
            let updated = (story as NSDictionary).mutableCopy() as! NSMutableDictionary
            let current = story["team_story"] as? [String: Any]
            if let merged = TeamStoryRules.mergedTeamStory(teamStoryDict, into: current) {
                updated["team_story"] = merged
            } else {
                updated.removeObject(forKey: "team_story")
            }
            return updated
        }
        if let existing = collection.activeFeedStory(withHash: hash) {
            collection.replaceStory(applyTo(existing) as? [AnyHashable: Any], withId: hash)
        }
        if let active = app.activeStory, active["story_hash"] as? String == hash {
            app.activeStory = applyTo(active) as? [AnyHashable: Any]
        }
        app.feedDetailViewController?.reload()
        app.storyPagesViewController?.refreshHeaders()
    }

    static func applyCommentResponse(_ response: [String: Any]?, toStoryHash hash: String) {
        guard let app = appDelegate, let collection = app.storiesCollection else { return }
        func applyTo(_ story: [AnyHashable: Any]) -> NSMutableDictionary {
            let updated = (story as NSDictionary).mutableCopy() as! NSMutableDictionary
            let current = story["team_story"] as? [String: Any]
            if let merged = TeamStoryRules.applyingCommentResponse(response, to: current) {
                updated["team_story"] = merged
            } else {
                updated.removeObject(forKey: "team_story")
            }
            return updated
        }
        var changed = false
        if let existing = collection.activeFeedStory(withHash: hash) {
            collection.replaceStory(applyTo(existing) as? [AnyHashable: Any], withId: hash)
            changed = true
        }
        if let active = app.activeStory, active["story_hash"] as? String == hash {
            app.activeStory = applyTo(active) as? [AnyHashable: Any]
            changed = true
        }
        if changed {
            app.feedDetailViewController?.reload()
            app.storyPagesViewController?.refreshHeaders()
        }
    }

    static func applyComment(_ comment: TeamStoryComment, toStoryHash hash: String, totalCount: Int? = nil) {
        guard let app = appDelegate, let collection = app.storiesCollection else { return }
        func mergeInto(_ story: [AnyHashable: Any]) -> NSMutableDictionary {
            let updated = (story as NSDictionary).mutableCopy() as! NSMutableDictionary
            var ts = (story["team_story"] as? [String: Any]) ?? [:]
            let existingThread = (ts["comment_thread"] as? [Any] ?? []).compactMap { TeamStoryComment(json: $0) }
            let hadIt = existingThread.contains { $0.id == comment.id }
            let merged = TeamStoryRules.mergeComment(comment, into: existingThread)
            ts["comment_thread"] = merged.map(\.dictionary)
            if let totalCount {
                ts["comments"] = totalCount
            } else if !hadIt && !comment.removed {
                let prev = TeamReadStatus.intValue(ts["comments"]) ?? existingThread.filter { !$0.removed }.count
                ts["comments"] = prev + 1
            } else if comment.removed {
                let prev = TeamReadStatus.intValue(ts["comments"]) ?? merged.filter { !$0.removed }.count
                ts["comments"] = max(0, hadIt ? prev - 1 : prev)
            }
            updated["team_story"] = ts
            return updated
        }
        var changed = false
        if let existing = collection.activeFeedStory(withHash: hash) {
            collection.replaceStory(mergeInto(existing) as? [AnyHashable: Any], withId: hash)
            changed = true
        }
        if let active = app.activeStory, active["story_hash"] as? String == hash {
            app.activeStory = mergeInto(active) as? [AnyHashable: Any]
            changed = true
        }
        if changed {
            app.feedDetailViewController?.reload()
            app.storyPagesViewController?.refreshHeaders()
        }
    }

    static func prependCommentThread(_ comments: [TeamStoryComment], hasMore: Bool, forStoryHash hash: String) {
        guard let app = appDelegate, let collection = app.storiesCollection else { return }
        func applyTo(_ story: [AnyHashable: Any]) -> NSMutableDictionary {
            let updated = (story as NSDictionary).mutableCopy() as! NSMutableDictionary
            let current = story["team_story"] as? [String: Any]
            updated["team_story"] = TeamStoryRules.applyingEarlierComments(comments, hasMore: hasMore, to: current)
            return updated
        }
        if let existing = collection.activeFeedStory(withHash: hash) {
            collection.replaceStory(applyTo(existing) as? [AnyHashable: Any], withId: hash)
        }
        if let active = app.activeStory, active["story_hash"] as? String == hash {
            app.activeStory = applyTo(active) as? [AnyHashable: Any]
        }
        app.storyPagesViewController?.refreshHeaders()
    }

    static func applySharedNote(_ note: String, by username: String?, toStoryHash hash: String) {
        guard let app = appDelegate, let collection = app.storiesCollection else { return }
        func applyTo(_ story: [AnyHashable: Any]) -> NSMutableDictionary {
            let updated = (story as NSDictionary).mutableCopy() as! NSMutableDictionary
            updated["user_notes"] = note
            if let username, !username.isEmpty {
                updated["team_notes_by"] = username
            }
            updated["starred"] = true
            return updated
        }
        if let existing = collection.activeFeedStory(withHash: hash) {
            collection.replaceStory(applyTo(existing) as? [AnyHashable: Any], withId: hash)
        }
        if let active = app.activeStory, active["story_hash"] as? String == hash {
            app.activeStory = applyTo(active) as? [AnyHashable: Any]
        }
        app.storyPagesViewController?.refreshHeaders()
    }

    // MARK: - Story Row Summary (quiet one-line summary under the date line)

    @objc(storyHasSummary:) static func storyHasSummary(_ story: [AnyHashable: Any]?) -> Bool {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let story, let state = TeamStoryState(json: story["team_story"]) else { return false }
        return TeamStoryRules.rowSummary(for: state, members: team.members, viewerId: team.viewerId,
                                         formerNames: team.formerNames) != nil
    }

    @objc(storyIsIgnored:) static func storyIsIgnored(_ story: [AnyHashable: Any]?) -> Bool {
        guard TeamFeedList.shared.isOnTeam, let story,
              let state = TeamStoryState(json: story["team_story"]) else { return false }
        return state.status == "ignored"
    }

    /// TeamStoryActions.swift builds one quiet line of words under the story row's date line with reaction & comment
    /// counts at its end, matching media/js/newsblur/views/story_title_view.js render_team_story_line.
    @objc(storySummaryAttributedTextForStory:font:)
    static func storySummaryAttributedText(for story: [AnyHashable: Any]?, font: UIFont) -> NSAttributedString? {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let story, let state = TeamStoryState(json: story["team_story"]),
              let summary = TeamStoryRules.rowSummary(for: state, members: team.members, viewerId: team.viewerId,
                                                      formerNames: team.formerNames) else { return nil }
        let mediumFont = UIFont(name: "WhitneySSm-Medium", size: font.pointSize) ?? font
        let result = NSMutableAttributedString()

        func color(for tone: TeamWordTone) -> UIColor {
            switch tone {
            case .must, .overdue:
                return ThemeManager.shared.color(fromLightRGB: 0xB3261E, sepiaRGB: 0xA0321E, mediumRGB: 0xFF8A80, darkRGB: 0xFF8A80)
            case .forYou, .accent:
                return TeamFeedListLook.accentText
            case .done:
                return ThemeManager.shared.color(fromLightRGB: 0x2E7D32, sepiaRGB: 0x2E7D32, mediumRGB: 0x81C784, darkRGB: 0x81C784)
            case .quiet:
                return TeamBannerView.detailColor
            }
        }

        let sep = NSAttributedString(string: " · ", attributes: [.font: font, .foregroundColor: TeamBannerView.detailColor])
        for (idx, word) in summary.words.enumerated() {
            if idx > 0 { result.append(sep) }
            let wordFont = (word.tone == .must || word.tone == .overdue || word.tone == .forYou) ? mediumFont : font
            result.append(NSAttributedString(string: word.text, attributes: [.font: wordFont, .foregroundColor: color(for: word.tone)]))
        }

        if !summary.counts.isEmpty {
            if result.length > 0 {
                result.append(NSAttributedString(string: "  ", attributes: [.font: font]))
            }
            for (idx, item) in summary.counts.enumerated() {
                if idx > 0 {
                    result.append(NSAttributedString(string: " ", attributes: [.font: font]))
                }
                if item.isComments {
                    let cColor = item.mentioned ? TeamFeedListLook.accentText : TeamBannerView.detailColor
                    result.append(NSAttributedString(string: "💬 \(item.count)", attributes: [
                        .font: item.mentioned ? mediumFont : font,
                        .foregroundColor: cColor,
                    ]))
                } else if let emoji = item.emoji {
                    result.append(NSAttributedString(string: "\(emoji)\(item.count)", attributes: [
                        .font: font,
                        .foregroundColor: TeamBannerView.detailColor,
                    ]))
                }
            }
        }

        return result.length > 0 ? result : nil
    }

    // MARK: - Open Story HTML (team bar + shared note + inline comment thread above story body)

    private static func escapeHTML(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
            .replacingOccurrences(of: "'", with: "&#39;")
    }

    private static func urlEncode(_ text: String) -> String {
        text.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? text
    }

    private static func faceHTML(for userId: Int, members: [TeamMember], sizeClass: String = "") -> String {
        guard let member = TeamReadStatus.member(members, userId) else { return "" }
        let color = TeamFeedListLook.faceColor(for: member.username)
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        color.getRed(&r, green: &g, blue: &b, alpha: &a)
        let letter = escapeHTML(String(member.username.prefix(1)).uppercased())
        let extra = sizeClass.isEmpty ? "" : " \(sizeClass)"
        return String(format: "<span class=\"NB-team-face%@\" style=\"background-color: rgb(%d,%d,%d)\" aria-hidden=\"true\">%@</span>",
                      extra, Int(r * 255), Int(g * 255), Int(b * 255), letter)
    }

    /// TeamStoryActions.swift builds the S10 Quiet Stream open story team area: borderless horizontal action line
    /// (with Claim, Status, Assign, Must read, Translate, Send to…, compact reactions, and quiet Read by), flat
    /// hairline-bounded Must read row (zero curved border) with outlined Got it button, assignment line, shared team
    /// note, highlight makers, and inline quiet comment stream (collapsed to one line when 0 comments).
    @objc(teamAreaHTMLForStory:)
    static func teamAreaHTML(for story: [AnyHashable: Any]?) -> String {
        let team = TeamFeedList.shared
        guard team.isOnTeam, let story, let hash = story["story_hash"] as? String, !hash.isEmpty else { return "" }
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        let isTeamSite = team.isTeamSite(feedId)
        let state = TeamStoryState(json: story["team_story"]) ?? TeamStoryState()
        let readMode = feedId.flatMap { team.readMode($0) ?? team.siteMode($0) }
        let receivers = feedId.flatMap { team.siteReceivers[$0] }
        let viewerIds = team.siteViewers(feedId: feedId, isPrivate: state.privateStory).map(\.userId)
        let folderName = TeamStoryList.folderName(forFeedId: feedId)
        return renderTeamAreaHTML(
            story: story,
            folderName: folderName,
            members: team.members,
            viewerId: team.viewerId,
            formerNames: team.formerNames,
            isTeamSite: isTeamSite,
            isManagerOrOwner: team.isManagerOrOwner,
            readMode: readMode,
            siteViewerIds: viewerIds,
            receivers: receivers,
            now: Int(Date().timeIntervalSince1970)
        )
    }

    /// Pure S10 Quiet Stream HTML builder taking plain values so NewsBlurTests/TeamStoryStateTests can verify every
    /// layout rule (0-comment collapse, >=1 inline comments, flat hairline must-read bar, quiet action line, and
    /// flat-team permissions) without live singleton state.
    static func renderTeamAreaHTML(
        story: [AnyHashable: Any],
        folderName: String,
        members: [TeamMember],
        viewerId: Int?,
        formerNames: [String: String],
        isTeamSite: Bool,
        isManagerOrOwner: Bool,
        readMode: String?,
        siteViewerIds: [Int],
        receivers: [Int]?,
        now: Int = Int(Date().timeIntervalSince1970)
    ) -> String {
        guard let hash = story["story_hash"] as? String, !hash.isEmpty else { return "" }
        let state = TeamStoryState(json: story["team_story"]) ?? TeamStoryState()
        let hasTeamState = story["team_story"] != nil

        // Private story (Q10): offer a quiet inline bar to send to a teammate or add to team board unless it already
        // carries team state.
        if !isTeamSite && !hasTeamState {
            let sendLabel = escapeHTML(NBLocalization.text("Send to a teammate"))
            let boardLabel = escapeHTML(NBLocalization.text("Add to team board"))
            return """
            <div class="NB-team-area NB-team-stream NB-team-area-private">
              <div class="NB-team-bar">
                <a class="NB-team-btn" href="http://ios.newsblur.com/team-story/send">\(sendLabel)</a>
                <a class="NB-team-btn" href="http://ios.newsblur.com/team-story/add-to-board">\(boardLabel)</a>
              </div>
            </div>
            """
        }

        var html = "<div class=\"NB-team-area NB-team-stream\">"

        // 1. S10 Quiet Stream Action Line — calm, understated horizontal row of borderless text/icon actions
        html += "<div class=\"NB-team-bar\" role=\"toolbar\">"

        // Claim / Release / Take over
        if let claimer = state.claimedBy {
            if let viewerId, claimer == viewerId {
                html += "<a class=\"NB-team-btn NB-team-btn-active\" href=\"http://ios.newsblur.com/team-story/release\">\(escapeHTML(NBLocalization.text("You have this")))</a>"
            } else {
                let claimText = TeamStoryRules.claimWords(state, members: members, viewerId: viewerId, formerNames: formerNames) ?? NBLocalization.text("Claimed")
                let face = faceHTML(for: claimer, members: members, sizeClass: "NB-team-face-xs")
                html += "<a class=\"NB-team-btn NB-team-btn-active\" href=\"http://ios.newsblur.com/team-story/takeover\">\(face)<span>\(escapeHTML(claimText))</span></a>"
            }
        } else {
            html += "<a class=\"NB-team-btn\" href=\"http://ios.newsblur.com/team-story/claim\">\(escapeHTML(NBLocalization.text("Claim")))</a>"
        }

        // Status
        let statusValue = state.status ?? "new"
        let statusLabel = state.status != nil && statusValue != "new"
            ? TeamStoryRules.statusLabel(statusValue)
            : NBLocalization.text("Status")
        let statusActive = statusValue != "new" ? " NB-team-btn-active NB-team-status-\(escapeHTML(statusValue))" : ""
        html += "<a class=\"NB-team-btn\(statusActive)\" href=\"http://ios.newsblur.com/team-story/status\">\(escapeHTML(statusLabel)) <span class=\"NB-team-caret\" aria-hidden=\"true\">&#9662;</span></a>"

        // Assign / Send
        let assignLabel: String
        let assignActive: String
        if let assign = TeamStoryRules.assignmentWords(state, members: members, viewerId: viewerId, formerNames: formerNames) {
            assignLabel = assign.short
            assignActive = assign.dueState == .overdue ? " NB-team-btn-must" : " NB-team-btn-active"
        } else {
            assignLabel = NBLocalization.text("Assign")
            assignActive = ""
        }
        html += "<a class=\"NB-team-btn\(assignActive)\" href=\"http://ios.newsblur.com/team-story/assign\">\(escapeHTML(assignLabel))</a>"

        // Must read (flat-team: every active teammate has full collaborative permissions)
        if isManagerOrOwner {
            let isMR = state.mustRead != nil
            let mrClass = isMR ? " NB-team-btn-must" : ""
            let mrPrefix = isMR ? "<span class=\"NB-team-flag-mark\" aria-hidden=\"true\">&#9873;</span> " : ""
            html += "<a class=\"NB-team-btn\(mrClass)\" href=\"http://ios.newsblur.com/team-story/must-read\">\(mrPrefix)\(escapeHTML(NBLocalization.text("Must read")))</a>"
        }

        // Translate (team-cached translation)
        html += "<a class=\"NB-team-btn\" href=\"http://ios.newsblur.com/team-story/translate\">\(escapeHTML(NBLocalization.text("Translate")))</a>"

        // Send to… (integrations: Jira, Linear, Asana, Trello, Notion, Sheets, Salesforce, HubSpot)
        html += "<a class=\"NB-team-btn\" href=\"http://ios.newsblur.com/team-story/push\">\(escapeHTML(NBLocalization.text("Send to…")))</a>"

        // Compact inline reactions + add button (Q3)
        let reactions = TeamStoryRules.sortedReactions(state)
        html += "<span class=\"NB-team-bar-reactions\">"
        for item in reactions {
            let mine = viewerId.map { item.userIds.contains($0) } ?? false
            let cls = mine ? "NB-team-react NB-team-react-mine" : "NB-team-react"
            let href = "http://ios.newsblur.com/team-story/react?emoji=\(urlEncode(item.emoji))"
            html += "<a class=\"\(cls)\" href=\"\(href)\">\(escapeHTML(item.emoji)) <span>\(item.userIds.count)</span></a>"
        }
        html += "<a class=\"NB-team-react NB-team-react-add\" href=\"http://ios.newsblur.com/team-story/react-picker\" aria-label=\"\(escapeHTML(NBLocalization.text("Add reaction")))\">+</a>"
        html += "</span>"

        // Quiet Read by / "1 of 4 read" summary (replaces the thick blue rounded Read by bar)
        if let readPill = TeamReadStatus.pill(story["team_reads"], members: members, viewerId: viewerId,
                                              formerNames: formerNames, mode: readMode, receivers: receivers) {
            html += "<a class=\"NB-team-bar-readby\" href=\"http://ios.newsblur.com/team-story/readers\" aria-label=\"\(escapeHTML(readPill.detail))\">\(escapeHTML(readPill.text))</a>"
        }

        html += "</div>"

        // 2. S10 Must-Read Line — flat hairline-bounded row (ZERO rounded card, ZERO curved left border!)
        if let mr = TeamStoryRules.mustReadInfo(state, members: members, viewerId: viewerId,
                                                formerNames: formerNames, siteViewerIds: siteViewerIds) {
            let ackedCls = mr.acked ? " NB-team-bar-line-acked" : ""
            html += "<div class=\"NB-team-bar-line NB-team-bar-line-must\(ackedCls)\">"
            let byText = String(format: NBLocalization.text("by %@"), mr.byName)
            let whenPart: String
            if let at = state.mustRead?.at, at > 0 {
                whenPart = " · \(TeamReadStatus.relativeTime(now - at))"
            } else {
                whenPart = ""
            }
            html += "<span class=\"NB-team-bar-line-text\"><span class=\"NB-team-must-flag\" aria-hidden=\"true\">&#9873;</span> <b>\(escapeHTML(NBLocalization.text("Must read")))</b> \(escapeHTML(byText))\(escapeHTML(whenPart)) · <a class=\"NB-team-inline-link NB-team-acks-link\" href=\"http://ios.newsblur.com/team-story/acks\">\(escapeHTML(mr.countWords))</a></span>"
            if !mr.acked {
                html += "<a class=\"NB-team-got-it\" href=\"http://ios.newsblur.com/team-story/ack\">\(escapeHTML(NBLocalization.text("Got it")))</a>"
            } else {
                html += "<span class=\"NB-team-acked-tag\">&#10003; \(escapeHTML(NBLocalization.text("You got it")))</span>"
            }
            html += "</div>"
        }

        // 3. Assignment / Sent line (flat hairline-bounded)
        if let assign = TeamStoryRules.assignmentWords(state, members: members, viewerId: viewerId, formerNames: formerNames) {
            let overdueCls = assign.dueState == .overdue ? " NB-team-bar-line-overdue" : ""
            html += "<div class=\"NB-team-bar-line\(overdueCls)\">"
            var detail = escapeHTML(assign.long)
            if let note = state.note, !note.isEmpty {
                detail += " — <span class=\"NB-team-bar-note\" dir=\"auto\">\(escapeHTML(note))</span>"
            }
            html += "<span class=\"NB-team-bar-line-text\">\(detail)</span>"
            if let viewerId, (state.assignee == viewerId || state.assignedBy == viewerId || isManagerOrOwner) {
                let isDone = state.assignDoneAt != nil
                let toggleLabel = isDone ? NBLocalization.text("Reopen") : NBLocalization.text("Done")
                let doneVal = isDone ? "0" : "1"
                html += "<a class=\"NB-team-action-outline\" href=\"http://ios.newsblur.com/team-story/assignment-done?done=\(doneVal)\">\(escapeHTML(toggleLabel))</a>"
            }
            html += "</div>"
        }

        // 4. Shared team note (Q8, flat hairline-bounded)
        let isStarred = (story["starred"] as? NSNumber)?.boolValue == true
        let userNotes = (story["user_notes"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let notesBy = (story["team_notes_by"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if isStarred || !userNotes.isEmpty {
            html += "<div class=\"NB-team-note\">"
            let bySuffix = !notesBy.isEmpty
                ? " · " + String(format: NBLocalization.text("edited by %@"), notesBy)
                : ""
            html += "<div class=\"NB-team-note-head\"><span>\(escapeHTML(NBLocalization.text("Team note")))\(escapeHTML(bySuffix))</span>"
            html += "<a class=\"NB-team-inline-link\" href=\"http://ios.newsblur.com/team-story/edit-note\">\(escapeHTML(userNotes.isEmpty ? NBLocalization.text("Add note") : NBLocalization.text("Edit")))</a></div>"
            if !userNotes.isEmpty {
                html += "<div class=\"NB-team-note-body\" dir=\"auto\">\(escapeHTML(userNotes))</div>"
            }
            html += "</div>"
        }

        // 5. Shared highlight makers line
        let makersHTML = highlightMakersHTML(for: story)
        if !makersHTML.isEmpty {
            html += makersHTML
        }

        // 6. S10 Team Comments — collapse to one quiet clickable line when 0 comments; inline quiet stream when >=1
        let commentPrompt = String(format: NBLocalization.text("Comment for %@…"), folderName)
        let hasComments = !state.commentThread.isEmpty || state.commentThreadMore || state.comments > 0
        if !hasComments {
            html += "<div class=\"NB-team-thread NB-team-thread-collapsed\">"
            html += "<a class=\"NB-team-thread-add-trigger\" href=\"http://ios.newsblur.com/team-story/comment\">\(escapeHTML(commentPrompt))</a>"
            html += "</div>"
        } else {
            html += "<div class=\"NB-team-thread NB-team-thread-quiet\">"
            if state.commentThreadMore {
                html += "<a class=\"NB-team-earlier\" href=\"http://ios.newsblur.com/team-story/earlier-comments\">\(escapeHTML(NBLocalization.text("Earlier comments")))</a>"
            }
            for comment in state.commentThread {
                if comment.removed {
                    html += "<div class=\"NB-team-comment NB-team-comment-removed\">\(escapeHTML(NBLocalization.text("Comment deleted")))</div>"
                    continue
                }
                let author = TeamStoryRules.personName(comment.userId, members: members, viewerId: viewerId, formerNames: formerNames, capitalize: true)
                let when = comment.createdAt > 0 ? TeamReadStatus.relativeTime(now - comment.createdAt) : ""
                let edited = comment.editedAt != nil ? " · \(NBLocalization.text("edited"))" : ""
                let canEdit = viewerId == comment.userId
                let canDelete = canEdit || isManagerOrOwner

                let segments = TeamStoryRules.parseMentions(in: comment.text, members: members, viewerId: viewerId)
                var bodyHTML = ""
                for seg in segments {
                    if seg.isMention && seg.isActive {
                        let cls = seg.isYou ? "NB-team-mention NB-team-mention-you" : "NB-team-mention"
                        bodyHTML += "<span class=\"\(cls)\">\(escapeHTML(seg.text))</span>"
                    } else {
                        bodyHTML += escapeHTML(seg.text)
                    }
                }

                var actionsHTML = ""
                if canEdit {
                    actionsHTML += "<a class=\"NB-team-comment-act\" href=\"http://ios.newsblur.com/team-story/edit-comment?id=\(urlEncode(comment.id))\">\(escapeHTML(NBLocalization.text("Edit")))</a>"
                }
                if canDelete {
                    actionsHTML += "<a class=\"NB-team-comment-act\" href=\"http://ios.newsblur.com/team-story/delete-comment?id=\(urlEncode(comment.id))\">\(escapeHTML(NBLocalization.text("Delete")))</a>"
                }

                let hasQuote = comment.highlight?.isEmpty == false
                html += "<div class=\"NB-team-comment\(hasQuote ? "" : " NB-team-comment-inline")\">"
                html += faceHTML(for: comment.userId, members: members)
                html += "<div class=\"NB-team-comment-main\">"
                if !hasQuote {
                    // Bold teammate name inline on the SAME baseline as the comment text (S10 Quiet Stream)
                    html += "<div class=\"NB-team-comment-line\">"
                    html += "<span class=\"NB-team-comment-author\" dir=\"auto\">\(escapeHTML(author))</span> "
                    html += "<span class=\"NB-team-comment-body\" dir=\"auto\">\(bodyHTML)</span>"
                    if !when.isEmpty {
                        html += " <span class=\"NB-team-comment-time\">\(escapeHTML(when + edited))</span>"
                    }
                    if !actionsHTML.isEmpty {
                        html += " <span class=\"NB-team-comment-actions\">\(actionsHTML)</span>"
                    }
                    html += "</div>"
                } else {
                    html += "<div class=\"NB-team-comment-meta\"><span class=\"NB-team-comment-author\" dir=\"auto\">\(escapeHTML(author))</span>"
                    if !when.isEmpty {
                        html += "<span class=\"NB-team-comment-time\">\(escapeHTML(when + edited))</span>"
                    }
                    if !actionsHTML.isEmpty {
                        html += "<span class=\"NB-team-comment-actions\">\(actionsHTML)</span>"
                    }
                    html += "</div>"
                    if let quote = comment.highlight, !quote.isEmpty {
                        html += "<div class=\"NB-team-comment-quote\" dir=\"auto\">“\(escapeHTML(quote))”</div>"
                    }
                    html += "<div class=\"NB-team-comment-body\" dir=\"auto\">\(bodyHTML)</div>"
                }
                html += "</div></div>"
            }

            html += "<a class=\"NB-team-comment-compose\" href=\"http://ios.newsblur.com/team-story/comment\">\(escapeHTML(commentPrompt))</a>"
            html += "</div>"
        }
        html += "</div>"
        return html
    }

    private static func highlightMakersHTML(for story: [AnyHashable: Any]) -> String {
        guard let raw = story["highlights"] as? [Any], !raw.isEmpty else { return "" }
        var seen = Set<String>()
        var makers: [String] = []
        for item in raw {
            if let dict = item as? [String: Any],
               let by = dict["highlighted_by"] as? String, !by.isEmpty,
               seen.insert(by).inserted {
                makers.append(by)
            }
        }
        guard !makers.isEmpty else { return "" }
        let names = TeamReadStatus.listNames(makers)
        let text = String(format: NBLocalization.text("Highlighted by %@"), names)
        return "<div class=\"NB-team-highlights-line\">\(escapeHTML(text))</div>"
    }

    // MARK: - Open Story Action Routing (ios.newsblur.com/team-story/...)

    @objc(handleStoryURL:story:presentingFrom:)
    static func handleStoryURL(_ url: URL, story: [AnyHashable: Any]?, presentingFrom presenter: UIViewController?) -> Bool {
        guard url.host == "ios.newsblur.com" else { return false }
        let components = url.pathComponents
        guard components.count >= 3, components[1] == "team-story" else { return false }
        guard let story, let hash = story["story_hash"] as? String, !hash.isEmpty else { return true }
        let action = components[2]
        let query = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func param(_ name: String) -> String? { query.first(where: { $0.name == name })?.value }

        let state = TeamStoryState(json: story["team_story"]) ?? TeamStoryState()
        let hostVC = presenter ?? TeamMarkRead.topPresenter()

        switch action {
        case "claim":
            claim(storyHash: hash, force: false)
        case "release":
            release(storyHash: hash)
        case "takeover":
            let who = TeamStoryRules.personName(state.claimedBy, members: TeamFeedList.shared.members,
                                                viewerId: TeamFeedList.shared.viewerId,
                                                formerNames: TeamFeedList.shared.formerNames)
            let alert = UIAlertController(
                title: NBLocalization.text("Take over this story?"),
                message: String(format: NBLocalization.text("%@ currently has this story."), who),
                preferredStyle: .alert
            )
            alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
            alert.addAction(UIAlertAction(title: NBLocalization.text("Take over"), style: .default) { _ in
                claim(storyHash: hash, force: true)
            })
            hostVC?.present(alert, animated: true)
        case "status":
            TeamPlacesPresenter.presentStatusSheet(story: story, from: hostVC)
        case "assign":
            TeamPlacesPresenter.presentStoryPicker(story: story, handed: false, from: hostVC)
        case "send":
            TeamPlacesPresenter.presentStoryPicker(story: story, handed: true, from: hostVC)
        case "assignment-done":
            let done = param("done") != "0"
            setAssignmentDone(storyHash: hash, done: done)
        case "must-read":
            toggleMustRead(storyHash: hash, currentlyOn: state.mustRead != nil)
        case "ack":
            acknowledgeMustRead(storyHash: hash)
        case "acks":
            TeamPlacesPresenter.presentAcksSheet(story: story, from: hostVC)
        case "readers":
            TeamPlacesPresenter.presentReadersSheet(story: story, from: hostVC)
        case "translate":
            TeamPlacesPresenter.presentTranslateSheet(story: story, from: hostVC)
        case "push":
            if let teamId = TeamFeedList.shared.root?.teamId {
                let title = (story["story_title"] as? String) ?? ""
                let permalink = story["story_permalink"] as? String
                TeamStoryPushPresenter.present(teamId: teamId, storyHash: hash, storyTitle: title, storyUrl: permalink, from: hostVC)
            }
        case "react":
            if let emoji = param("emoji"), !emoji.isEmpty {
                toggleReaction(storyHash: hash, emoji: emoji)
            }
        case "react-picker":
            TeamPlacesPresenter.presentEmojiPicker(story: story, from: hostVC)
        case "comment":
            TeamPlacesPresenter.presentCommentComposer(story: story, editing: nil, highlight: param("highlight"), from: hostVC)
        case "edit-comment":
            let cid = param("id")
            let target = state.commentThread.first { $0.id == cid }
            TeamPlacesPresenter.presentCommentComposer(story: story, editing: target, highlight: target?.highlight, from: hostVC)
        case "delete-comment":
            if let cid = param("id"), !cid.isEmpty {
                confirmDeleteComment(storyHash: hash, commentId: cid, from: hostVC)
            }
        case "earlier-comments":
            loadAllComments(storyHash: hash)
        case "edit-note":
            TeamPlacesPresenter.presentNoteEditor(story: story, from: hostVC)
        case "add-to-board":
            addToTeamBoard(storyHash: hash, from: hostVC)
        default:
            break
        }
        return true
    }

    // MARK: - API actions

    static func claim(storyHash: String, force: Bool) {
        var params: [String: Any] = ["story_hash": storyHash]
        if force { params["take"] = "1" }
        request(path: "/team/stories/claim", parameters: params, post: true) { resp, _ in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
        }
    }

    static func release(storyHash: String) {
        request(path: "/team/stories/release", parameters: ["story_hash": storyHash], post: true) { resp, _ in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
        }
    }

    static func setStatus(storyHash: String, status: String, completion: ((String?) -> Void)? = nil) {
        request(path: "/team/stories/status", parameters: ["story_hash": storyHash, "status": status], post: true) { resp, err in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func assign(storyHash: String, assigneeId: Int?, due: String?, note: String?, handed: Bool,
                       completion: ((String?) -> Void)? = nil) {
        guard let assigneeId else {
            request(path: "/team/stories/unassign", parameters: ["story_hash": storyHash], post: true) { resp, err in
                if let ts = resp?["team_story"] as? [String: Any] {
                    applyTeamStory(ts, toStoryHash: storyHash)
                }
                completion?(err)
            }
            return
        }
        var params: [String: Any] = [
            "story_hash": storyHash,
            "user_id": assigneeId,
        ]
        if let due, !due.isEmpty { params["due"] = due }
        if let note, !note.isEmpty { params["note"] = note }
        if handed { params["handed"] = "1" }
        request(path: "/team/stories/assign", parameters: params, post: true) { resp, err in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func setAssignmentDone(storyHash: String, done: Bool, completion: ((String?) -> Void)? = nil) {
        request(path: "/team/stories/assignment_done",
                parameters: ["story_hash": storyHash, "done": done ? "1" : "0"],
                post: true) { resp, err in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func toggleMustRead(storyHash: String, currentlyOn: Bool) {
        request(path: "/team/stories/must_read",
                parameters: ["story_hash": storyHash, "on": currentlyOn ? "0" : "1"],
                post: true) { resp, _ in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
        }
    }

    static func acknowledgeMustRead(storyHash: String, completion: ((String?) -> Void)? = nil) {
        request(path: "/team/stories/acknowledge", parameters: ["story_hash": storyHash], post: true) { resp, err in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func toggleReaction(storyHash: String, emoji: String, completion: ((String?) -> Void)? = nil) {
        let viewerId = TeamFeedList.shared.viewerId
        let activeStory = appDelegate?.storiesCollection?.activeFeedStory(withHash: storyHash) ?? appDelegate?.activeStory
        let existing = TeamStoryState(json: activeStory?["team_story"])?.reactions[emoji] ?? []
        let currentlyMine = viewerId.map { existing.contains($0) } ?? false
        request(path: "/team/stories/react",
                parameters: ["story_hash": storyHash, "reaction": emoji, "on": currentlyMine ? "0" : "1"],
                post: true) { resp, err in
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func addComment(storyHash: String, text: String, highlight: String?, mentions: [Int],
                           completion: ((String?) -> Void)? = nil) {
        var params: [String: Any] = ["story_hash": storyHash, "text": text]
        if let highlight, !highlight.isEmpty { params["highlight"] = highlight }
        if !mentions.isEmpty { params["mentions[]"] = mentions.map(String.init) }
        request(path: "/team/stories/comment", parameters: params, post: true) { resp, err in
            if err == nil {
                applyCommentResponse(resp, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func editComment(storyHash: String, commentId: String, text: String, mentions: [Int],
                            completion: ((String?) -> Void)? = nil) {
        var params: [String: Any] = ["story_hash": storyHash, "comment_id": commentId, "text": text]
        if !mentions.isEmpty { params["mentions[]"] = mentions.map(String.init) }
        request(path: "/team/stories/comment/edit", parameters: params, post: true) { resp, err in
            if err == nil {
                applyCommentResponse(resp, toStoryHash: storyHash)
            }
            completion?(err)
        }
    }

    static func confirmDeleteComment(storyHash: String, commentId: String, from presenter: UIViewController?) {
        let alert = UIAlertController(
            title: NBLocalization.text("Delete this comment?"),
            message: nil,
            preferredStyle: .alert
        )
        alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: NBLocalization.text("Delete"), style: .destructive) { _ in
            request(path: "/team/stories/comment/delete",
                    parameters: ["story_hash": storyHash, "comment_id": commentId],
                    post: true) { resp, err in
                if err == nil {
                    applyCommentResponse(resp, toStoryHash: storyHash)
                }
            }
        })
        presenter?.present(alert, animated: true)
    }

    static func loadAllComments(storyHash: String) {
        let activeMatch = (appDelegate?.activeStory?["story_hash"] as? String == storyHash) ? appDelegate?.activeStory : nil
        let listMatch = appDelegate?.storiesCollection?.activeFeedStory(withHash: storyHash)
        let oldestId = TeamStoryRules.oldestCommentId(in: activeMatch?["team_story"] as? [String: Any])
            ?? TeamStoryRules.oldestCommentId(in: listMatch?["team_story"] as? [String: Any])
        var params: [String: Any] = ["story_hash": storyHash]
        if let oldestId, !oldestId.isEmpty {
            params["before"] = oldestId
        }
        request(path: "/team/stories/comments", parameters: params, post: false) { resp, err in
            guard err == nil, let resp else { return }
            TeamFeedList.shared.takeFormerReaders(resp)
            let raw = (resp["comment_thread"] as? [Any]) ?? (resp["comments"] as? [Any]) ?? []
            let list = raw.compactMap { TeamStoryComment(json: $0) }
            let hasMore = (resp["comment_thread_more"] as? NSNumber)?.boolValue == true
            prependCommentThread(list, hasMore: hasMore, forStoryHash: storyHash)
        }
    }

    static func saveTeamNote(story: [AnyHashable: Any], note: String, completion: ((String?) -> Void)? = nil) {
        guard let hash = story["story_hash"] as? String else { return }
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"]) ?? ""
        let tags = story["user_tags"] as? [String] ?? []
        var params: [String: Any] = [
            "story_id": hash,
            "feed_id": feedId,
            "user_notes": note,
        ]
        if !tags.isEmpty { params["user_tags"] = tags }
        request(path: "/reader/mark_story_as_starred", parameters: params, post: true) { resp, err in
            if err == nil {
                if let saved = resp?["team_saved"] {
                    TeamFeedList.shared.updateTeamSaved(saved)
                }
                let by = (resp?["team_notes_by"] as? String) ?? appDelegate?.activeUsername
                applySharedNote(note, by: by, toStoryHash: hash)
            }
            completion?(err)
        }
    }

    static func addToTeamBoard(storyHash: String, tag: String? = nil, note: String? = nil, from presenter: UIViewController? = nil) {
        var params: [String: Any] = ["story_hash": storyHash]
        if let tag, !tag.isEmpty { params["tag"] = tag }
        if let note, !note.isEmpty { params["note"] = note }
        request(path: "/team/board/add", parameters: params, post: true) { resp, err in
            if let saved = resp?["team_saved"] {
                TeamFeedList.shared.updateTeamSaved(saved)
            }
            if let ts = resp?["team_story"] as? [String: Any] {
                applyTeamStory(ts, toStoryHash: storyHash)
            }
            let message = err ?? NBLocalization.text("Added to your team's saved board.")
            showToast(title: NBLocalization.text("Team board"), body: message, storyHash: nil, feedId: nil)
        }
    }

    static func openStory(feedId: String, storyHash: String, title: String? = nil) {
        guard let app = appDelegate, !feedId.isEmpty, !storyHash.isEmpty else { return }
        app.loadFeed(feedId, withStory: storyHash, storyTitle: title, animated: true)
    }

    // MARK: - Live Realtime Handlers (Step 17)

    @objc(heardStoryMessage:)
    static func heardStoryMessage(_ message: String) {
        guard let parsed = TeamStoryRules.parseStoryMessage(message) else { return }
        applyTeamStory(parsed.payload, toStoryHash: parsed.storyHash)
    }

    @objc(heardCommentMessage:)
    static func heardCommentMessage(_ message: String) {
        guard let parsed = TeamStoryRules.parseCommentMessage(message) else { return }
        applyComment(parsed.comment, toStoryHash: parsed.storyHash)
    }

    @objc(heardNoticeMessage:)
    static func heardNoticeMessage(_ message: String) {
        guard let payload = TeamStoryRules.parseNoticeMessage(message) else { return }
        TeamFeedList.shared.incrementNoticesUnread()
        let actorId = TeamReadStatus.intValue(payload["actor_id"])
        let actor = TeamStoryRules.personName(actorId, members: TeamFeedList.shared.members,
                                              viewerId: TeamFeedList.shared.viewerId,
                                              formerNames: TeamFeedList.shared.formerNames, capitalize: true)
        let kind = payload["kind"] as? String ?? ""
        let storyTitle = payload["story_title"] as? String ?? ""
        let hash = payload["story_hash"] as? String
        let feedId = TeamReadStatus.feedKey(payload["story_feed_id"])
        let extra = payload["extra"] as? [String: Any] ?? [:]
        let text = payload["text"] as? String
        if let alertCopy = TeamAlertRules.noticeCopy(kind: kind, text: text, extra: extra,
                                                     storyTitle: storyTitle, hasStory: hash?.isEmpty == false) {
            showToast(title: alertCopy.title, body: alertCopy.body, storyHash: hash, feedId: feedId)
            return
        }
        if let scheduleCopy = TeamScheduleRules.noticeCopy(kind: kind, actorName: actor, text: text,
                                                           extra: extra, hasStory: hash?.isEmpty == false) {
            let body = storyTitle.isEmpty ? scheduleCopy.body : storyTitle
            showToast(title: scheduleCopy.title, body: body, storyHash: hash, feedId: feedId)
            return
        }
        let headline: String
        switch kind {
        case "mention":
            headline = String(format: NBLocalization.text("%@ mentioned you"), actor)
        case "must_read":
            headline = String(format: NBLocalization.text("%@ flagged a must read"), actor)
        case "handed":
            headline = String(format: NBLocalization.text("%@ sent you a story"), actor)
        default:
            headline = String(format: NBLocalization.text("%@ assigned a story to you"), actor)
        }
        showToast(title: headline, body: storyTitle, storyHash: hash, feedId: feedId)
    }

    @objc(heardNoticesSeen)
    static func heardNoticesSeen() {
        TeamFeedList.shared.setNoticesUnread(0)
    }

    @objc(heardPresenceMessage:)
    static func heardPresenceMessage(_ message: String) {
        guard let parsed = TeamStoryRules.parsePresenceMessage(message) else { return }
        TeamFeedList.shared.updatePresence(userId: parsed.userId, place: parsed.place, at: parsed.at)
        appDelegate?.feedDetailViewController?.reload()
    }

    @objc(heardAwayMessage:)
    static func heardAwayMessage(_ message: String) {
        let parsed = TeamStoryRules.parseAwayMessage(message)
        guard parsed.valid else { return }
        TeamFeedList.shared.setAwaySince(parsed.since)
    }

    @objc(heardHandoffMessage:)
    static func heardHandoffMessage(_ message: String) {
        guard let event = TeamScheduleRules.parseHandoffMessage(message) else { return }
        switch event {
        case let .updated(folderId, note):
            TeamFeedList.shared.updateHandoff(folderId: folderId, note: note)
        case let .deleted(folderId, _, latest):
            TeamFeedList.shared.updateHandoff(folderId: folderId, note: latest)
        }
        appDelegate?.feedDetailViewController?.reload()
    }

    // MARK: - Live Notice Toast

    private static weak var currentToast: UIView?

    static func showToast(title: String, body: String, storyHash: String?, feedId: String?) {
        guard let window = UIApplication.shared.connectedScenes
            .compactMap({ $0 as? UIWindowScene })
            .flatMap(\.windows)
            .first(where: \.isKeyWindow) else { return }
        currentToast?.removeFromSuperview()

        let banner = UIControl()
        banner.backgroundColor = UIColor(TeamSheetLook.rowBackground)
        banner.layer.cornerRadius = 12
        banner.layer.borderWidth = 1
        banner.layer.borderColor = TeamFeedListLook.accent.withAlphaComponent(0.5).cgColor
        banner.layer.shadowColor = UIColor.black.cgColor
        banner.layer.shadowOpacity = 0.16
        banner.layer.shadowRadius = 10
        banner.layer.shadowOffset = CGSize(width: 0, height: 4)
        banner.translatesAutoresizingMaskIntoConstraints = false

        let titleLabel = UILabel()
        titleLabel.text = title
        titleLabel.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 13, style: .footnote)
        titleLabel.textColor = TeamFeedListLook.accentText
        titleLabel.numberOfLines = 1

        let bodyLabel = UILabel()
        bodyLabel.text = body
        bodyLabel.font = TeamBannerView.font(name: "WhitneySSm-Book", size: 13, style: .footnote)
        bodyLabel.textColor = UIColor(TeamSheetLook.text)
        bodyLabel.numberOfLines = 2

        let stack = UIStackView(arrangedSubviews: body.isEmpty ? [titleLabel] : [titleLabel, bodyLabel])
        stack.axis = .vertical
        stack.spacing = 2
        stack.isUserInteractionEnabled = false
        stack.translatesAutoresizingMaskIntoConstraints = false
        banner.addSubview(stack)

        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: banner.leadingAnchor, constant: 14),
            stack.trailingAnchor.constraint(equalTo: banner.trailingAnchor, constant: -14),
            stack.topAnchor.constraint(equalTo: banner.topAnchor, constant: 10),
            stack.bottomAnchor.constraint(equalTo: banner.bottomAnchor, constant: -10),
        ])

        if let storyHash, let feedId, !storyHash.isEmpty, !feedId.isEmpty {
            banner.addAction(UIAction { [weak banner] _ in
                banner?.removeFromSuperview()
                openStory(feedId: feedId, storyHash: storyHash, title: body)
            }, for: .touchUpInside)
        }

        window.addSubview(banner)
        NSLayoutConstraint.activate([
            banner.leadingAnchor.constraint(greaterThanOrEqualTo: window.safeAreaLayoutGuide.leadingAnchor, constant: 16),
            banner.trailingAnchor.constraint(lessThanOrEqualTo: window.safeAreaLayoutGuide.trailingAnchor, constant: -16),
            banner.centerXAnchor.constraint(equalTo: window.centerXAnchor),
            banner.bottomAnchor.constraint(equalTo: window.safeAreaLayoutGuide.bottomAnchor, constant: -16),
            banner.widthAnchor.constraint(lessThanOrEqualToConstant: 400),
        ])
        currentToast = banner
        banner.alpha = 0
        UIView.animate(withDuration: 0.2) { banner.alpha = 1 }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4.5) { [weak banner] in
            guard let banner, banner.superview != nil else { return }
            UIView.animate(withDuration: 0.25, animations: { banner.alpha = 0 }) { _ in
                banner.removeFromSuperview()
            }
        }
    }
}

/// TeamStoryActions.swift: Share sheet activity "Send to a teammate" for NewsBlurAppDelegate.m showSendTo: (Q1 & Q10).
/// Works on both team sites and private sites when the viewer is on a team.
@objcMembers final class TeamSendToTeammateActivity: UIActivity {
    private let story: [AnyHashable: Any]

    init(story: [AnyHashable: Any]) {
        self.story = story
        super.init()
    }

    override var activityType: UIActivity.ActivityType? {
        UIActivity.ActivityType("com.newsblur.team.sendToTeammate")
    }

    override var activityTitle: String? {
        NBLocalization.text("Send to a teammate")
    }

    override var activityImage: UIImage? {
        UIImage(systemName: "paperplane.fill")
    }

    override func canPerform(withActivityItems activityItems: [Any]) -> Bool {
        TeamFeedList.shared.isOnTeam && (story["story_hash"] as? String)?.isEmpty == false
    }

    override func perform() {
        let storyCopy = story
        activityDidFinish(true)
        DispatchQueue.main.async {
            MainActor.assumeIsolated {
                TeamPlacesPresenter.presentStoryPicker(story: storyCopy, handed: true, from: TeamMarkRead.topPresenter())
            }
        }
    }
}
