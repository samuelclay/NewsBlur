package com.newsblur.onboarding

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import com.newsblur.activity.LoginActivity

/**
 * SingleSignOnReturnActivity.kt: where single sign-on's browser tab comes back to, <socialCallbackScheme>://sso?handoff=...
 * or ?reason=... (the single sign-on client contract, "The apps"; the manifest's entry beside the ones for complete and
 * team-slack). singleTask puts it in the app's own task, over the Custom Tab. While the login screen's sign in waits
 * with its tab open (SingleSignOn.kt takesLanding), it hands the address to that screen (LoginActivity.kt), which closes
 * the tab; any other time, a landing nobody waits on included, it draws nothing, sends nothing and goes.
 */
class SingleSignOnReturnActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val data = intent?.data
        if (data != null && SingleSignOnSignIn.takesLanding(data.scheme, data.host, data.landingParams())) {
            startActivity(
                Intent(this, LoginActivity::class.java)
                    .setData(data)
                    .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            )
        }
        finish()
    }
}
