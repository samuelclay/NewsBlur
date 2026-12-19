package com.newsblur.team

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import com.newsblur.NbApplication
import com.newsblur.activity.InitActivity

/**
 * TeamInviteLinkActivity.kt: where the system hands the app an invite link (https://www.newsblur.com/team/join/<token>
 * or newsblur://team/join/<token>, AndroidManifest.xml). It draws nothing. Signed in, it opens the join screen
 * (TeamJoinActivity.kt) with the link and the server it names. Signed out, it keeps the invite for the next sign in and
 * starts the app's own way in once (InitActivity.kt, which shows the sign in screen). It isn't an NbActivity, since
 * those treat an activity reached without an account as a broken session and sign out, which would clear the app's
 * settings, its custom server among them, before the invite could be kept.
 */
class TeamInviteLinkActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefsRepo = (applicationContext as NbApplication).prefsRepo.get()
        val link = TeamDialogRules.inviteLink(intent?.dataString)
        when (TeamDialogRules.arrival(prefsRepo.getUserId() != null && prefsRepo.hasCookie(), link)) {
            TeamDialogRules.Arrival.OPEN -> link?.let { TeamJoinActivity.open(this, it) }
            TeamDialogRules.Arrival.WAIT_FOR_SIGN_IN -> {
                link?.let { TeamJoinActivity.rememberLink(prefsRepo, it, System.currentTimeMillis()) }
                startActivity(Intent(this, InitActivity::class.java))
            }
            TeamDialogRules.Arrival.IGNORE -> startActivity(Intent(this, InitActivity::class.java))
        }
        finish()
    }
}
