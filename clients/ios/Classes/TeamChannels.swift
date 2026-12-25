//
//  TeamChannels.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamChannels.swift: a team's channels (a webhook, or a Slack channel of a Slack workspace the team connected) as the
/// team dialog's Notifications tab shows them, and what a rule's "Also post to" sends, the web's rules
/// (media/js/newsblur/common/team_channels.js) without any drawing. The list is GET /team/channels (contract section
/// 10), read with the tab (TeamNotifyModel.load); a server with no channel key answers channels_unavailable, and then,
/// as for a 404 or no answer, the tab draws no Channels group. Connecting, testing, renaming and removing a channel are
/// TeamChannelActions.swift's. Nothing here ever holds a webhook's address, its hint, a signing secret or a Slack token.
/// The group is TeamChannelsView.swift.

// MARK: - What the server sends

/// A team channel as a rule of the listing names it (contract section 8, a rule's channels).
struct TeamRuleChannel: Equatable {
    let channelId: Int
    let name: String
    let kind: String
    let status: String

    var paused: Bool { status == "paused" }

    init(channelId: Int, name: String, kind: String, status: String) {
        self.channelId = channelId
        self.name = name
        self.kind = kind
        self.status = status
    }

    init?(json: Any?) {
        guard let channel = json as? [String: Any], let channelId = TeamReadStatus.intValue(channel["channel_id"]) else { return nil }
        self.channelId = channelId
        name = channel["name"] as? String ?? ""
        kind = channel["kind"] as? String ?? "webhook"
        status = channel["status"] as? String ?? "active"
    }
}

/// The last post of any kind to a channel: a story, a test, or the line a Slack channel is posted once it is picked.
struct TeamChannelPost: Equatable {
    let event: String?
    let outcome: String?
    let date: Date?
    /// The date as the server wrote it, which tells one test post from the next whatever this device's clock says.
    let dateText: String?

    init?(json: Any?) {
        guard let post = json as? [String: Any] else { return nil }
        event = post["event"] as? String
        outcome = post["outcome"] as? String
        date = TeamDialogDates.parse(post["date"])
        dateText = post["date"] as? String
    }
}

/// A rule posting to a channel: its place, or nil for a place the reader doesn't get, and whether removing the channel
/// deletes the rule (it sends to no teammate and posts to no other channel).
struct TeamChannelRuleLink: Equatable {
    let ruleId: Int?
    let place: TeamNotifyPlace?
    let goesWithChannel: Bool

    init?(json: Any?) {
        guard let link = json as? [String: Any] else { return nil }
        ruleId = TeamReadStatus.intValue(link["rule_id"])
        place = TeamNotifyPlace(json: link["place"])
        goesWithChannel = (link["goes_with_channel"] as? NSNumber)?.boolValue == true
    }
}

/// One of the team's channels in GET /team/channels.
struct TeamChannel: Equatable, Identifiable {
    let channelId: Int
    let kind: String
    let name: String
    let status: String
    let pausedReason: String?
    let pausedDate: Date?
    let failures: Int
    let failingSince: Date?
    let lastPost: TeamChannelPost?
    let lastAcceptedDate: Date?
    let connectedBy: TeamNotifyWho?
    let connectedDate: Date?
    let workspaceId: Int?
    let isPrivate: Bool
    let isCritical: Bool
    let verified: Bool
    let extraConfig: [String: String]
    let rules: [TeamChannelRuleLink]

    var id: Int { channelId }
    var isSlack: Bool { kind == "slack" }
    var isWebhook: Bool { kind == "webhook" }
    var isEmailList: Bool { kind == "email_list" }
    var isUnverifiedEmailList: Bool { kind == "email_list" && !verified }
    var providerKind: TeamAlertProviderKind? { TeamAlertProviderKind(rawValue: kind) }
    var providerChatId: String? { extraConfig["chat_id"] }
    var providerSeverity: String? { extraConfig["severity"] }
    var providerRegion: String? { extraConfig["region"] }
    var providerPriority: String? { extraConfig["priority"] }
    var paused: Bool { status == "paused" }

    init?(json: Any?) {
        guard let channel = json as? [String: Any], let channelId = TeamReadStatus.intValue(channel["channel_id"]) else { return nil }
        self.channelId = channelId
        let parsedKind = channel["kind"] as? String ?? "webhook"
        kind = parsedKind
        name = channel["name"] as? String ?? ""
        status = channel["status"] as? String ?? "active"
        pausedReason = channel["paused_reason"] as? String
        pausedDate = TeamDialogDates.parse(channel["paused_date"])
        failures = TeamReadStatus.intValue(channel["failures"]) ?? 0
        failingSince = TeamDialogDates.parse(channel["failing_since"])
        lastPost = TeamChannelPost(json: channel["last_post"])
        lastAcceptedDate = TeamDialogDates.parse(channel["last_accepted_date"])
        connectedBy = TeamNotifyWho(json: channel["connected_by"])
        connectedDate = TeamDialogDates.parse(channel["connected_date"])
        workspaceId = TeamReadStatus.intValue(channel["workspace_id"])
        isPrivate = (channel["is_private"] as? NSNumber)?.boolValue == true
        isCritical = (channel["is_critical"] as? NSNumber)?.boolValue ?? (parsedKind == "pagerduty" || parsedKind == "opsgenie")
        verified = (channel["verified"] as? NSNumber)?.boolValue ?? (parsedKind != "email_list")
        var safeExtra: [String: String] = [:]
        if let rawExtra = channel["extra_config"] as? [String: Any] {
            for (k, v) in rawExtra {
                if let s = v as? String {
                    safeExtra[k] = s
                } else if let n = v as? NSNumber {
                    if CFGetTypeID(n) == CFBooleanGetTypeID() {
                        safeExtra[k] = n.boolValue ? "true" : "false"
                    } else {
                        safeExtra[k] = n.stringValue
                    }
                }
            }
        }
        extraConfig = safeExtra
        rules = (channel["rules"] as? [Any] ?? []).compactMap(TeamChannelRuleLink.init(json:))
    }
}

/// A Slack workspace the team connected.
struct TeamChannelWorkspace: Equatable, Identifiable {
    let workspaceId: Int
    let name: String
    let status: String
    let connectedBy: TeamNotifyWho?
    let connectedDate: Date?
    let revokedDate: Date?

    var id: Int { workspaceId }
    var revoked: Bool { status == "revoked" }

    init?(json: Any?) {
        guard let workspace = json as? [String: Any], let workspaceId = TeamReadStatus.intValue(workspace["workspace_id"]) else { return nil }
        self.workspaceId = workspaceId
        name = workspace["name"] as? String ?? ""
        status = workspace["status"] as? String ?? "working"
        connectedBy = TeamNotifyWho(json: workspace["connected_by"])
        connectedDate = TeamDialogDates.parse(workspace["connected_date"])
        revokedDate = TeamDialogDates.parse(workspace["revoked_date"])
    }
}

/// GET /team/channels. nil for any answer that isn't the list: channels_unavailable, not_found, a 404 or no answer.
struct TeamChannelList: Equatable {
    let channels: [TeamChannel]
    let canChange: Bool
    /// Whether the server has the NewsBlur Slack app's values: without them no Slack control shows.
    let slackAvailable: Bool
    let workspaces: [TeamChannelWorkspace]

    /// Every answer of a channel change is this list too, with what that change adds (a webhook's signing secret, a
    /// channel's id), which the list never keeps.
    init?(json: Any?) {
        guard let answer = json as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1,
              let channels = answer["channels"] as? [Any] else { return nil }
        self.channels = channels.compactMap(TeamChannel.init(json:))
        canChange = (answer["can_change"] as? NSNumber)?.boolValue ?? true
        slackAvailable = (answer["slack_available"] as? NSNumber)?.boolValue == true
        workspaces = (answer["workspaces"] as? [Any] ?? []).compactMap(TeamChannelWorkspace.init(json:))
    }

    func channel(_ channelId: Int) -> TeamChannel? {
        channels.first { $0.channelId == channelId }
    }

    func workspace(of channel: TeamChannel) -> TeamChannelWorkspace? {
        guard channel.isSlack else { return nil }
        return workspaces.first { $0.workspaceId == channel.workspaceId }
    }
}

/// A channel's state in words and colour.
struct TeamChannelState: Equatable {
    let tone: TeamNotifyTone
    let lines: [String]
}

/// A chip of a rule's "Also post to".
struct TeamChannelChip: Equatable, Identifiable {
    let channelId: Int
    let name: String
    let kind: String
    let paused: Bool
    let on: Bool

    var id: Int { channelId }
}

// MARK: - The rules

enum TeamChannelRules {
    // MARK: One channel

    /// Who added a channel, or connected a workspace, and when (design 2, 6.0): "Added by priya on November 28.", with
    /// "who has left the team" for someone no longer on it and "a former teammate" for an account deleted since. A
    /// Slack workspace says "Connected by". nil without a date.
    static func addedSentence(_ person: TeamNotifyWho?, _ date: Date?, memberIds: [Int], fmt: TeamNotifyFormats,
                              connected: Bool = false) -> TeamSentence? {
        guard let date else { return nil }
        let today = fmt.isToday(date)
        let when = TeamSentence.Argument.text(today ? fmt.time(date) : fmt.day(date))
        guard let username = person?.username else {
            let format: String
            switch (connected, today) {
            case (true, true): format = NBLocalization.text("Connected by a former teammate today at %@.")
            case (true, false): format = NBLocalization.text("Connected by a former teammate on %@.")
            case (false, true): format = NBLocalization.text("Added by a former teammate today at %@.")
            case (false, false): format = NBLocalization.text("Added by a former teammate on %@.")
            }
            return TeamSentence(format: format, arguments: [when])
        }
        let here = person?.userId.map { memberIds.contains($0) } ?? false
        let format: String
        switch (connected, here, today) {
        case (true, false, true): format = NBLocalization.text("Connected by %1$@, who has left the team, today at %2$@.")
        case (true, false, false): format = NBLocalization.text("Connected by %1$@, who has left the team, on %2$@.")
        case (false, false, true): format = NBLocalization.text("Added by %1$@, who has left the team, today at %2$@.")
        case (false, false, false): format = NBLocalization.text("Added by %1$@, who has left the team, on %2$@.")
        case (true, true, true): format = NBLocalization.text("Connected by %1$@ today at %2$@.")
        case (true, true, false): format = NBLocalization.text("Connected by %1$@ on %2$@.")
        case (false, true, true): format = NBLocalization.text("Added by %1$@ today at %2$@.")
        case (false, true, false): format = NBLocalization.text("Added by %1$@ on %2$@.")
        }
        return TeamSentence(format: format, arguments: [.name(username), when])
    }

    /// A Slack workspace's line under its name: who connected it and when, or that Slack removed NewsBlur from it and
    /// what mends that (contract section 10, workspaces).
    static func workspaceSentences(_ workspace: TeamChannelWorkspace, memberIds: [Int], fmt: TeamNotifyFormats) -> [TeamSentence] {
        if workspace.revoked {
            let removed: String
            if let date = workspace.revokedDate {
                removed = fmt.isToday(date) ? String(format: NBLocalization.text("NewsBlur was removed from this Slack today at %@."), fmt.time(date)) :
                    String(format: NBLocalization.text("NewsBlur was removed from this Slack on %@."), fmt.day(date))
            } else {
                removed = NBLocalization.text("NewsBlur was removed from this Slack.")
            }
            return [TeamSentence(format: "%@", arguments: [.text(removed)]),
                    TeamSentence(format: "%@", arguments: [.text(NBLocalization.text("Reconnect Slack to post to its channels again."))])]
        }
        return addedSentence(workspace.connectedBy, workspace.connectedDate, memberIds: memberIds, fmt: fmt, connected: true).map { [$0] } ?? []
    }

    /// "Posts from Courts and Transit." under a channel, with how many places posting there the reader doesn't get
    /// (contract section 10, rules: a place is null where the asker doesn't get it). top names the team's top level
    /// folder.
    static func placesSentence(_ channel: TeamChannel, top: String?) -> String {
        var names: [String] = []
        var hidden = 0
        for rule in channel.rules {
            guard let place = rule.place else {
                hidden += 1
                continue
            }
            let name = TeamNotifyRules.placeName(place, top: top)
            if !names.contains(name) { names.append(name) }
        }
        if hidden > 0 {
            names.append(TeamReadStatus.plural(NBLocalization.text("%@ places you don't get"), [NSNumber(value: hidden)]))
        }
        if names.isEmpty { return NBLocalization.text("No folder posts here yet.") }
        return String(format: NBLocalization.text("Posts from %@."), TeamReadStatus.listNames(names))
    }

    /// What a post's outcome means, as a sentence (contract section 10, last_post). An outcome the server adds later
    /// reads as the plain sentence at the end rather than its word.
    static func outcomeSentence(_ outcome: String?, channel: TeamChannel, workspace: TeamChannelWorkspace?) -> String {
        let slack = channel.isSlack
        if let outcome, outcome.hasPrefix("http_"), outcome.count == 8, outcome.dropFirst(5).allSatisfy({ $0.isASCII && $0.isNumber }) {
            return String(format: NBLocalization.text("The address refused it with status %@."), String(outcome.dropFirst(5)))
        }
        switch outcome {
        case "accepted":
            if slack { return NBLocalization.text("Slack took it.") }
            if channel.isEmailList { return NBLocalization.text("Email sent.") }
            return NBLocalization.text("The address took it.")
        case "unverified":
            return NBLocalization.text("This email address hasn't been verified yet. Confirm the verification email before alerts can be delivered.")
        case "gone": return NBLocalization.text("The address answered that it is gone.")
        case "unreachable":
            return slack ? NBLocalization.text("Slack didn't answer. NewsBlur tries again.") :
                NBLocalization.text("The address couldn't be reached, or answered with an error. NewsBlur tries again.")
        case "redirect": return NBLocalization.text("The address answered with a redirect, which NewsBlur never follows.")
        case "error": return NBLocalization.text("Sending it failed.")
        case "too_large": return NBLocalization.text("The post was too large to send, even cut down. That story was skipped.")
        case "unreadable":
            return slack ? NBLocalization.text("NewsBlur can no longer read its Slack connection. Reconnect Slack.") :
                NBLocalization.text("NewsBlur can no longer read this webhook's address. Give it its address again with Reconnect.")
        case "rejected": return NBLocalization.text("Slack refused that story's post, so the story was skipped. The channel keeps working.")
        case "rate_limited": return NBLocalization.text("Slack asked NewsBlur to wait, so posts to it wait a moment.")
        case "slack_error": return NBLocalization.text("Slack answered with an error. NewsBlur tries again.")
        case "not_in_channel", "missing", "archived", "restricted", "missing_scope", "revoked":
            return pausedSentence(outcome, channel: channel, workspace: workspace)
        default: return NBLocalization.text("It didn't go through.")
        }
    }

    /// Why a channel is paused and what mends it (contract section 10, paused_reason), with the channel's and the
    /// workspace's names. A reason the server adds later reads as the plain sentence at the end.
    static func pausedSentence(_ reason: String?, channel: TeamChannel, workspace: TeamChannelWorkspace?) -> String {
        switch reason {
        case "gone": return NBLocalization.text("Its address answered that it is gone. Give it a new address with Reconnect.")
        case "failing": return NBLocalization.text("Every post to it failed for 3 days. Press Try again once it works.")
        case "not_in_channel":
            return String(format: NBLocalization.text("NewsBlur was removed from the private channel %@. Invite @NewsBlur back in Slack, then press Try again."),
                          channel.name)
        case "missing":
            return String(format: NBLocalization.text("Slack can't find %@ any more. If it's private, invite @NewsBlur back, then press Try again."),
                          channel.name)
        case "archived":
            return String(format: NBLocalization.text("Slack says %@ was archived. Unarchive it in Slack, then press Try again."), channel.name)
        case "restricted":
            if let workspace {
                return String(format: NBLocalization.text("The %1$@ Slack doesn't let apps post in %2$@. Pick another channel, or ask your Slack admin."),
                              workspace.name, channel.name)
            }
            return String(format: NBLocalization.text("Slack doesn't let apps post in %@. Pick another channel, or ask your Slack admin."), channel.name)
        case "missing_scope": return NBLocalization.text("Slack didn't give NewsBlur the permissions it needs. Reconnect Slack, or ask your Slack admin.")
        case "revoked":
            if let workspace {
                return String(format: NBLocalization.text("NewsBlur was removed from the %@ Slack. Reconnect Slack to post here again."), workspace.name)
            }
            return NBLocalization.text("NewsBlur was removed from this Slack. Reconnect Slack to post here again.")
        case "unsubscribed":
            return NBLocalization.text("This email list unsubscribed from team alerts. Remove and reconnect it to resume.")
        default: return NBLocalization.text("Press Try again to post here again.")
        }
    }

    /// A channel's state in words and colour (team_channels.js channel_state): paused with when and why, red; failing
    /// while NewsBlur keeps trying, amber; working with when it last posted, green; nothing posted yet, grey. A last
    /// post that didn't go through says why under the state, unless it is why the channel is paused.
    static func state(_ channel: TeamChannel, workspace: TeamChannelWorkspace?, fmt: TeamNotifyFormats) -> TeamChannelState {
        // TeamChannels.swift: a sentence with a day in it, the time alone when it is today, where the reader is.
        func dated(_ date: Date?, today: String, day: String, none: String) -> String {
            guard let date else { return none }
            return fmt.isToday(date) ? String(format: today, fmt.time(date)) : String(format: day, fmt.day(date))
        }
        if channel.paused {
            return TeamChannelState(tone: .bad, lines: [
                dated(channel.pausedDate, today: NBLocalization.text("Paused today at %@."), day: NBLocalization.text("Paused on %@."),
                      none: NBLocalization.text("Paused.")),
                pausedSentence(channel.pausedReason, channel: channel, workspace: workspace),
            ])
        }
        let tone: TeamNotifyTone
        var lines: [String] = []
        if channel.failures > 0 {
            tone = .wait
            lines.append(dated(channel.failingSince, today: NBLocalization.text("Failing since %@. NewsBlur keeps trying."),
                               day: NBLocalization.text("Failing since %@. NewsBlur keeps trying."),
                               none: NBLocalization.text("Failing. NewsBlur keeps trying.")))
        } else if channel.lastPost == nil {
            return TeamChannelState(tone: .none, lines: [NBLocalization.text("Nothing posted yet.")])
        } else {
            tone = .good
            lines.append(dated(channel.lastAcceptedDate, today: NBLocalization.text("Working. Last post went through today at %@."),
                               day: NBLocalization.text("Working. Last post went through on %@."), none: NBLocalization.text("Working.")))
        }
        if let last = channel.lastPost, last.outcome != "accepted" {
            lines.append(lastPostSentence(last))
            lines.append(outcomeSentence(last.outcome, channel: channel, workspace: workspace))
        }
        return TeamChannelState(tone: tone, lines: lines)
    }

    /// What the last post was, ahead of why it didn't go through.
    static func lastPostSentence(_ last: TeamChannelPost) -> String {
        switch last.event {
        case "test": return NBLocalization.text("The last test post didn't go through.")
        case "connected": return NBLocalization.text("The first post after it was picked didn't go through.")
        default: return NBLocalization.text("The last story post didn't go through.")
        }
    }

    /// The notice over the channels while any is paused (decision 36), naming them.
    static func pausedNotice(_ list: TeamChannelList) -> String? {
        let names = list.channels.filter(\.paused).map(\.name)
        guard !names.isEmpty else { return nil }
        return TeamReadStatus.plural(NBLocalization.text("%2$@ are paused and get no posts until someone mends them. Their rows say how."),
                                     [NSNumber(value: names.count), TeamReadStatus.listNames(names)])
    }

    /// The line where the list has no channel: the web's own, or for a team whose plan has ended, a plain one.
    static func emptyLine(_ list: TeamChannelList) -> String {
        list.canChange ?
            NBLocalization.text("No channels yet. Connect a webhook or a Slack channel, and a folder's team notifications can post their stories there.") :
            NBLocalization.text("No channels.")
    }

    // MARK: Rules and channels

    /// The chips of a rule's "Also post to" (team_channels.js post_chips): every channel the team has, in the list's
    /// order, on when the rule posts there, and after them any channel the rule names that the list doesn't (read
    /// from the rule's own channels), so it can still be taken off. With no list, the rule's own channels alone.
    static func postChips(channelIds: [Int], ruleChannels: [TeamRuleChannel], list: TeamChannelList?) -> [TeamChannelChip] {
        var chips = (list?.channels ?? []).map { channel in
            TeamChannelChip(channelId: channel.channelId, name: channel.name, kind: channel.kind, paused: channel.paused,
                            on: channelIds.contains(channel.channelId))
        }
        for channel in ruleChannels where !chips.contains(where: { $0.channelId == channel.channelId }) {
            chips.append(TeamChannelChip(channelId: channel.channelId, name: channel.name, kind: channel.kind, paused: channel.paused,
                                         on: channelIds.contains(channel.channelId)))
        }
        return chips
    }

    /// The rule's whole channel list after one chip changes (contract section 8: channel_ids is sent as a whole
    /// list), in the order the chips show them.
    static func toggledChannelIds(_ rule: TeamNotifyRule, list: TeamChannelList?, channelId: Int) -> [Int] {
        var ids = rule.channelIds
        if ids.contains(channelId) {
            ids.removeAll { $0 == channelId }
        } else {
            ids.append(channelId)
        }
        let order = postChips(channelIds: ids, ruleChannels: rule.channels, list: list).map(\.channelId)
        return order.filter { ids.contains($0) } + ids.filter { !order.contains($0) }
    }

    static func listRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/channels", parameters: ["team_id": String(teamId)])
    }
}
