package com.newsblur.team

import android.app.Activity
import android.os.Bundle

/**
 * TeamSlackReturnActivity.kt: where Slack's browser tab comes back to, <socialCallbackScheme>://team-slack?handoff=...
 * or ?reason=... (contract section 10, "Add to Slack from an app (C5)"; the manifest's entry beside the ones for
 * complete and usage-billing). singleTask puts it in the app's own task, over the Custom Tab; it hands the address to
 * the team dialog open there (TeamDialogActivity.slackReturned), which closes the tab, and goes. Only that dialog's
 * TeamChannelsSource.kt knows whether the return belongs to the install it opened last; this activity reads nothing.
 */
class TeamSlackReturnActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        TeamDialogActivity.slackReturned(this, intent?.data)
        finish()
    }
}
