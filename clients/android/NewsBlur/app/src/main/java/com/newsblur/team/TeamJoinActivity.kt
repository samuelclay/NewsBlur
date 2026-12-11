package com.newsblur.team

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.LinearLayout
import androidx.core.view.isVisible
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.databinding.ActivityTeamDialogBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.network.APIConstants
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamDialogRules.JoinState
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedUtils
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch

/**
 * TeamJoinActivity.kt: what a person sees when they open an invite to a team, the web's reader_team_join.js: the
 * team's name, who invited them, what joining means and what stays theirs, the plan they pay for, Join, and each
 * refusal the server can give in its own words (TeamDialogRules.kt previewState and acceptState). It opens, signed in,
 * from an invite link the system hands the app (TeamInviteLinkActivity.kt), from "Have an invite link?" in the main
 * menu, which takes a pasted link, and from an invite opened while signed out, once the feed list shows after the next
 * sign in (rememberLink). The link's server is judged against the app's when the screen opens (TeamDialogRules.kt
 * opening): an invite made on another server sends nothing and says so.
 */
@AndroidEntryPoint
class TeamJoinActivity : NbActivity() {
    private lateinit var binding: ActivityTeamDialogBinding
    private lateinit var views: TeamSheetViews
    private var token: String? = null
    private var state: JoinState = JoinState.Loading
    private var joining = false
    private var error: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityTeamDialogBinding.inflate(layoutInflater)
        applyView(binding)
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.team_join_title), true)
        views = TeamSheetViews(this, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this)))
        binding.container.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.isEnabled = false
        val link = linkFrom(intent)
        when (val opening = TeamDialogRules.opening(link, APIConstants.buildUrl(""))) {
            is TeamDialogRules.InviteOpening.Invite -> token = opening.token
            is TeamDialogRules.InviteOpening.OtherServer -> state = JoinState.OtherServer(opening.linkServer, opening.appServer)
            TeamDialogRules.InviteOpening.NotInvite -> state = JoinState.Refused("invite_not_found", null)
        }
        render()
        if (token != null) load()
    }

    private fun load() {
        val token = token ?: return
        state = JoinState.Loading
        render()
        lifecycleScope.launch {
            state = TeamDialogRules.previewState(teamApi.send(TeamDialogRequests.invitePreview(token)))
            render()
        }
    }

    private fun join() {
        val token = token ?: return
        if (joining) return
        joining = true
        error = null
        render()
        lifecycleScope.launch {
            val answer = teamApi.send(TeamDialogRequests.acceptInvite(token))
            joining = false
            if (answer.code == null) {
                error = getString(R.string.team_join_accept_failed)
                render()
                return@launch
            }
            state = TeamDialogRules.acceptState(answer, state)
            if (state is JoinState.Joined) {
                syncServiceState.forceFeedsFolders()
                FeedUtils.triggerSync(applicationContext)
            }
            render()
        }
    }

    private fun render() {
        val content = binding.content
        content.removeAllViews()
        when (val state = state) {
            JoinState.Loading -> content.addView(views.secondary(getString(R.string.team_loading)))
            is JoinState.OtherServer -> {
                views.notice(
                    content,
                    getString(R.string.team_join_other_server_title),
                    getString(R.string.team_join_other_server_text, state.linkServer, state.appServer),
                    warning = true,
                )
                views.buttons(content, views.button(getString(R.string.team_join_close)) { finish() })
            }
            is JoinState.Ready -> renderInvite(content, state)
            is JoinState.Joined -> {
                // TeamJoinActivity.kt: a team that requires single sign-on says so first, as sent, where the person
                // reads that they joined; the folders sentence follows it.
                val notice =
                    views.notice(
                        content,
                        views.bolded(
                            R.string.team_join_joined,
                            (state.teamName ?: getString(R.string.team_join_the_team)) to true,
                        ),
                        state.ssoMessage ?: getString(R.string.team_join_joined_text),
                    )
                if (state.ssoMessage != null) {
                    val folders = views.text(getString(R.string.team_join_joined_text))
                    folders.setPadding(0, UIUtils.dp2px(this, 4), 0, 0)
                    notice.addView(folders)
                }
                views.buttons(content, views.button(getString(R.string.team_join_close), TeamSheetViews.Kind.MAIN) { finish() })
            }
            is JoinState.AlreadyMember, is JoinState.OnOtherTeam -> {
                val standing = TeamDialogRules.standing(state) ?: return
                val teamName =
                    when (state) {
                        is JoinState.AlreadyMember -> state.teamName
                        is JoinState.OnOtherTeam -> state.teamName
                        else -> null
                    } ?: getString(R.string.team_join_the_team)
                val message = (state as? JoinState.OnOtherTeam)?.message
                views.notice(
                    content,
                    views.bolded(standing.title, teamName to true),
                    message ?: getString(standing.text, teamName),
                    warning = state is JoinState.OnOtherTeam,
                )
                views.buttons(
                    content,
                    views.button(getString(R.string.team_join_open_team), TeamSheetViews.Kind.MAIN) {
                        TeamDialogActivity.open(this)
                        finish()
                    },
                    views.button(getString(R.string.team_join_close)) { finish() },
                )
            }
            is JoinState.Refused -> {
                views.notice(
                    content,
                    getString(TeamDialogRules.refusalTitle(state.reason)),
                    TeamDialogRules.refusalWords(state) { getString(it) },
                    warning = true,
                )
                val close = views.button(getString(R.string.team_join_close)) { finish() }
                if (state.reason == "failed") {
                    views.buttons(content, views.button(getString(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { load() }, close)
                } else {
                    views.buttons(content, close)
                }
            }
        }
    }

    private fun renderInvite(
        content: LinearLayout,
        state: JoinState.Ready,
    ) {
        val invite = state.invite
        val title =
            invite.inviter?.let { views.bolded(R.string.team_join_invited_by, it to true, invite.teamName to true) }
                ?: views.bolded(R.string.team_join_invited, invite.teamName to true)
        val people = resources.getQuantityString(R.plurals.team_join_people, invite.memberCount, invite.memberCount)
        val role =
            getString(
                if (invite.role ==
                    TeamDialogRules.ROLE_MANAGER
                ) {
                    R.string.team_join_as_manager
                } else {
                    R.string.team_join_as_member
                },
            )
        views.notice(content, title, "$people $role")
        if (state.otherEmail) {
            views.notice(
                content,
                getString(R.string.team_join_other_email_title),
                getString(R.string.team_join_other_email_text),
                warning = true,
            )
        }

        val means = views.group(content, getString(R.string.team_join_means))
        views.row(means, getString(R.string.team_join_pro_title), getString(R.string.team_join_pro_text))
        views.row(means, getString(R.string.team_join_folders_title), getString(R.string.team_join_folders_text))
        views.row(means, getString(R.string.team_join_reading_title), getString(R.string.team_join_reading_text))
        val yours = views.group(content, getString(R.string.team_join_yours))
        views.row(yours, getString(R.string.team_join_own_sites_title), getString(R.string.team_join_own_sites_text))
        views.row(yours, getString(R.string.team_join_leaving_title), getString(R.string.team_join_leaving_text))
        invite.ownPlan?.message?.let { message ->
            val plan = views.group(content, getString(R.string.team_join_plan))
            val row = views.row(plan, getString(R.string.team_join_your_plan), message)
            invite.ownPlan.manageUrl?.takeIf { it.startsWith("https://") }?.let { url ->
                val label = if (invite.ownPlan.subscription == "play") R.string.team_join_open_play else R.string.team_join_open_app_store
                views.buttons(row, views.button(getString(label)) { UIUtils.handleUri(this, prefsRepo, Uri.parse(url)) })
            }
        }
        views.buttons(
            content,
            views.button(
                if (joining) getString(R.string.team_join_joining) else getString(R.string.team_join_button, invite.teamName),
                TeamSheetViews.Kind.MAIN,
                enabled = !joining,
            ) { join() },
            views.button(getString(R.string.team_join_not_now), enabled = !joining) { finish() },
        )
        error?.let { content.addView(views.error(it)) }
    }

    companion object {
        private const val EXTRA_TOKEN = "team_invite_token"
        private const val EXTRA_HOST = "team_invite_host"
        private const val EXTRA_PORT = "team_invite_port"
        private const val PREF_TOKEN = "team_pending_invite"
        private const val PREF_HOST = "team_pending_invite_host"
        private const val PREF_PORT = "team_pending_invite_port"
        private const val PREF_SAVED = "team_pending_invite_saved"

        // TeamJoinActivity.kt: how long an invite opened while signed out waits for a sign in, as the web keeps it
        // (common/team_join.js KEEP_MS).
        private const val KEEP_MILLIS = 24L * 60 * 60 * 1000

        /** Opens the join screen for an invite, with the server its link names, which the screen judges. */
        @JvmStatic
        fun open(
            context: Context,
            link: TeamDialogRules.InviteLink,
        ) {
            val intent = Intent(context, TeamJoinActivity::class.java).putExtra(EXTRA_TOKEN, link.token)
            link.origin?.let { intent.putExtra(EXTRA_HOST, it.host).putExtra(EXTRA_PORT, it.port) }
            context.startActivity(intent)
        }

        private fun linkFrom(intent: Intent): TeamDialogRules.InviteLink? {
            val token = intent.getStringExtra(EXTRA_TOKEN) ?: return null
            val origin = intent.getStringExtra(EXTRA_HOST)?.let { TeamDialogRules.InviteOrigin(it, intent.getIntExtra(EXTRA_PORT, 443)) }
            return TeamDialogRules.InviteLink(token, origin)
        }

        /** Keeps an invite opened while signed out, with the server its link names, for the next sign in. */
        fun rememberLink(
            prefsRepo: PrefsRepo,
            link: TeamDialogRules.InviteLink,
            now: Long,
        ) {
            prefsRepo.putString(PREF_TOKEN, link.token)
            prefsRepo.putString(PREF_HOST, link.origin?.host.orEmpty())
            prefsRepo.putLong(PREF_PORT, (link.origin?.port ?: 0).toLong())
            prefsRepo.putLong(PREF_SAVED, now)
        }

        /** The invite opened while signed out, once, with its server, or null when there is none or it waited a day. */
        fun takeLink(
            prefsRepo: PrefsRepo,
            now: Long,
        ): TeamDialogRules.InviteLink? {
            val token = prefsRepo.getString(PREF_TOKEN, "").takeIf { it.isNotEmpty() } ?: return null
            val saved = prefsRepo.getLong(PREF_SAVED, 0)
            val host = prefsRepo.getString(PREF_HOST, "")
            val port = prefsRepo.getLong(PREF_PORT, 0).toInt()
            prefsRepo.putString(PREF_TOKEN, "")
            if (now - saved !in 0 until KEEP_MILLIS) return null
            return TeamDialogRules.InviteLink(token, host.takeIf { it.isNotEmpty() }?.let { TeamDialogRules.InviteOrigin(it, port) })
        }

        /** Opens the join screen for an invite opened while signed out, now that the feed list shows (Main.kt). */
        @JvmStatic
        fun openWaiting(
            context: Context,
            prefsRepo: PrefsRepo,
        ) {
            if (!prefsRepo.hasCookie()) return
            takeLink(prefsRepo, System.currentTimeMillis())?.let { open(context, it) }
        }

        /**
         * "Have an invite link?": takes a pasted invite link, or the token alone, and opens the join screen for it.
         * The system's clipboard fills the field when it holds a link, as a convenience.
         */
        @JvmStatic
        fun askForLink(
            activity: FragmentActivity,
            prefsRepo: PrefsRepo,
        ) {
            val views = TeamSheetViews(activity, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(activity)))
            var typed = ""
            val form = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
            val padding = UIUtils.dp2px(activity, 20)
            form.setPadding(padding, UIUtils.dp2px(activity, 8), padding, 0)
            val field = views.input("", R.string.team_invite_link_hint) { typed = it }
            field.inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
            form.addView(field)
            val error = views.error(activity.getString(R.string.team_invite_link_not_invite)).apply { isVisible = false }
            form.addView(error)
            views.buttons(
                form,
                views.button(activity.getString(R.string.team_invite_link_paste)) {
                    val clip = activity.getSystemService(ClipboardManager::class.java)?.primaryClip
                    clip
                        ?.takeIf { it.itemCount > 0 }
                        ?.getItemAt(0)
                        ?.coerceToText(activity)
                        ?.toString()
                        ?.let { field.setText(it) }
                },
            )
            val dialog =
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_invite_link_entry)
                    .setView(form)
                    .setPositiveButton(R.string.team_invite_link_open, null)
                    .setNegativeButton(R.string.team_cancel, null)
                    .create()
            dialog.setOnShowListener {
                val openButton = dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE)
                openButton.setOnClickListener {
                    // TeamJoinActivity.kt: a pasted link of another server is answered here, and nothing is sent.
                    val link = TeamDialogRules.inviteLink(typed)
                    when (val opening = TeamDialogRules.opening(link, APIConstants.buildUrl(""))) {
                        TeamDialogRules.InviteOpening.NotInvite -> {
                            error.text = activity.getString(R.string.team_invite_link_not_invite)
                            error.isVisible = true
                        }
                        is TeamDialogRules.InviteOpening.OtherServer -> {
                            error.text = activity.getString(R.string.team_join_other_server_text, opening.linkServer, opening.appServer)
                            error.isVisible = true
                        }
                        is TeamDialogRules.InviteOpening.Invite -> {
                            // TeamJoinActivity.kt: a second press while the dialog closes opens nothing more.
                            openButton.isEnabled = false
                            dialog.dismiss()
                            link?.let { open(activity, it) }
                        }
                    }
                }
            }
            dialog.show()
        }
    }
}
