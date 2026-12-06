package com.newsblur.team

import android.content.Context
import android.content.Intent
import com.newsblur.activity.SubscriptionActivity
import com.newsblur.domain.Folder

/**
 * TeamCallouts.kt: the callouts that lead an account on no team to the premium screen's "For teams" row, the web's
 * common/team_plans.js shows_callouts: the line under the Premium Pro card (SubscriptionActivity.kt, Play build) and
 * "Share this folder with a team" in the menu of a person's own folder (TeamMenuActions.kt addCallout).
 *
 * They show for an account the last feed list described as on no team by both of the facts the app keeps from it: no
 * team plan in its profile (team_plan, which the owner, the managers and the members of an active team all carry;
 * TeamPlanViewer in PrefsRepo.kt), and no team in its team keys (TeamState.kt, where an editor's Move to team comes
 * from, so Move to team and the callout never show together). The owner of a team whose plan has ended has no team
 * plan, and sees them as on the web, where the row brings that team back. Until a feed list from a server with team
 * plans has said so, nothing shows: nothing is kept before the first feed list after a sign in (a sign out clears it),
 * and a server without team plans sends no team_plans_url, which it sends every account otherwise
 * (apps/team/models.py team_plan_fields).
 */
object TeamCallouts {
    /** SubscriptionActivity.kt, in either build, opens at the team plans when this extra is true. */
    const val EXTRA_SHOW_TEAM_PLANS = "show_team_plans"

    /** Whether this account sees the callouts. teamInFeedList: the last feed list described a team (TeamState.kt). */
    fun shown(
        viewer: TeamPlanViewer,
        teamInFeedList: Boolean,
    ): Boolean = viewer.plansUrl != null && !viewer.onTeam && !teamInFeedList

    /**
     * Whether a feed list row's menu gets "Share this folder with a team": the row is a folder (folder is null for one
     * that is no folder) of the person's own, which on no team every folder is.
     */
    fun inFolderMenu(
        viewer: TeamPlanViewer,
        team: TeamState?,
        folder: Folder?,
    ): Boolean = folder != null && shown(viewer, team != null)

    /** Opens the premium screen with its "For teams" row in view: the app's own on Play, the web's on F-Droid. */
    @JvmStatic
    fun openTeamPlans(context: Context) {
        context.startActivity(Intent(context, SubscriptionActivity::class.java).putExtra(EXTRA_SHOW_TEAM_PLANS, true))
    }
}
