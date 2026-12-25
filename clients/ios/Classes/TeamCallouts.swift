//
//  TeamCallouts.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit

/// TeamCallouts.swift: the callouts that lead an account on no team to the premium screen's "For teams" row, the web's
/// common/team_plans.js shows_callouts: the line under the Premium Pro card (PremiumView.swift) and "Share this folder
/// with a team" in the menu of a person's own folder, in the feed list (RowActionMenus.swift) and in the story list's
/// Manage this folder (FeedDetailObjCViewController.m manageSite).
///
/// They show for an account the last feed list described as on no team by both of the facts the app keeps from it: no
/// team plan in its profile (team_plan, which the owner, the managers and the members of an active team all carry;
/// TeamPlanViewer in TeamBilling.swift), and no team in its team keys (TeamFeedList.swift, where an editor's Move to
/// team comes from, so Move to team and a callout never show together). The owner of a team whose plan has ended has
/// no team plan and sees them, as on the web, where the row brings that team back. Until a feed list from a server with
/// team plans has said so, nothing shows: the profile and the team keys are cleared at every change of account
/// (FeedsObjCViewController.m resetForAccountChange), and a server without team plans sends no team_plans_url, which it
/// sends every account otherwise (apps/team/models.py team_plan_fields).
@MainActor @objcMembers final class TeamCallouts: NSObject {
    /// The team icon of the folder menus' Move to team (TeamMenus.swift).
    static let symbol = "person.3"

    static var folderTitle: String { NBLocalization.text("Share this folder with a team") }
    static var folderSubtitle: String { NBLocalization.text("See Premium Team") }

    /// Whether this account sees the callouts. teamInFeedList: the last feed list described a team (TeamFeedList.swift).
    static func shown(viewer: TeamPlanViewer, teamInFeedList: Bool) -> Bool {
        viewer.plansURL != nil && viewer.teamPlan == nil && !teamInFeedList
    }

    /// Whether a feed list row's menu gets "Share this folder with a team": the row is a folder (no site) of the
    /// person's own, never a row that is no folder (RowActionMenus.isUserFolder), for an account the rule allows.
    static func inFolderMenu(feedID: String?, folder: String, viewer: TeamPlanViewer, teamInFeedList: Bool) -> Bool {
        feedID == nil && RowActionMenus.isUserFolder(folder) && shown(viewer: viewer, teamInFeedList: teamInFeedList)
    }

    /// Whether the folder open in the story list gets the item in its Manage this folder menu, for the app's own
    /// account as its last feed list described it.
    @objc(showsInManageMenuForFolder:app:)
    static func showsInManageMenu(folder: String?, app: NewsBlurAppDelegate) -> Bool {
        guard let folder else { return false }
        return inFolderMenu(feedID: nil, folder: folder, viewer: TeamPlanViewer(profile: app.dictUserProfile),
                            teamInFeedList: TeamFeedList.shared.isOnTeam)
    }

    /// The feed list menu's item, with its second line, as RowActionMenus.swift draws it.
    static func folderAction(app: NewsBlurAppDelegate) -> RowMenuAction {
        RowMenuAction(id: "team-callout", title: folderTitle, symbol: symbol, subtitle: folderSubtitle) {
            openTeamPlans(app)
        }
    }

    /// The item's glyph for MenuViewController.m, which tints it as it tints its own icons.
    static var menuImage: UIImage {
        UIImage(systemName: symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: 15)) ?? UIImage()
    }

    /// Opens the premium screen with its "For teams" row in view.
    @objc(openTeamPlans:) static func openTeamPlans(_ app: NewsBlurAppDelegate) {
        app.showPremiumDialogForTeams()
    }
}
