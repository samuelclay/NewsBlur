package com.newsblur.activity

import android.net.Uri
import android.os.Bundle
import com.newsblur.team.TeamCallouts
import com.newsblur.team.TeamPlanViewer
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint

/**
 * F-Droid upgrades use NewsBlur's website instead of SubscriptionActivity.kt's Play billing flow: the premium screen
 * here is the web's upgrade dialog. A callout (TeamCallouts.kt) opens it at its "For teams" row.
 */
@AndroidEntryPoint
class SubscriptionActivity : NbActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val showTeamPlans = intent.getBooleanExtra(TeamCallouts.EXTRA_SHOW_TEAM_PLANS, false)
        if (!isFinishing) UIUtils.handleUri(this, prefsRepo, Uri.parse(page(showTeamPlans, prefsRepo.getTeamPlanViewer())))
        finish()
    }

    companion object {
        private const val PREMIUM_PAGE = "https://newsblur.com/?next=premium"

        /**
         * The web page this screen is: the upgrade dialog, or for a callout its "For teams" row, at the address the
         * server gives for it (team_plans_url, apps/team/client_billing.py), which a callout never shows without.
         */
        fun page(
            showTeamPlans: Boolean,
            viewer: TeamPlanViewer,
        ): String = viewer.plansUrl?.takeIf { showTeamPlans } ?: PREMIUM_PAGE
    }
}
