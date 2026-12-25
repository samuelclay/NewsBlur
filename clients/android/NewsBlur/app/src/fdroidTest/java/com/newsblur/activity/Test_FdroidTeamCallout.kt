package com.newsblur.activity

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.team.TeamPlanViewer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

// Test_FdroidTeamCallout.kt: on F-Droid the premium screen is the web's upgrade dialog (SubscriptionActivity.kt,
// fdroid), so a callout to the team plans (TeamCallouts.kt) opens its "For teams" row, at the address the server gives
// (team_plans_url), and any other way in opens the dialog as before.
//
// The ways it can fail, listed before its code: a callout that opens the plain upgrade dialog, which leaves the reader
// looking for the team plans; or the plain way in opening the team plans.
class Test_FdroidTeamCallout {
    private val teams = "https://newsblur.example/?next=premium&plan=teams"
    private val viewer =
        TeamPlanViewer.from(JsonParser.parseString("""{"team_plan": null, "team_plans_url": "$teams"}""") as JsonObject)

    @Test fun test_a_callout_opens_the_web_upgrade_dialog_at_its_for_teams_row() {
        assertEquals(teams, SubscriptionActivity.page(showTeamPlans = true, viewer = viewer))
        assertNotEquals(teams, SubscriptionActivity.page(showTeamPlans = false, viewer = viewer))
    }
}
