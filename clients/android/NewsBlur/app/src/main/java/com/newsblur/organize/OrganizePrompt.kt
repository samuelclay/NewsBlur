package com.newsblur.organize

import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.DialogFragment
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ProcessLifecycleOwner
import androidx.lifecycle.lifecycleScope
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.activity.OrganizeSitesActivity
import com.newsblur.organize.ai.ReorganizeApi
import com.newsblur.organize.ai.ReorganizeText
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.PrefConstants
import kotlinx.coroutines.launch

/**
 * OrganizePrompt.kt: the organize growth prompt of reader_growth_prompts.js on Android. The server decides when it is
 * due (`organize_prompt_due` on the feed list, kept by SyncService.kt); Main.java reports each feed list load and the
 * prompt shows at most once a launch, when no feed list sync is running and nothing else is over it. "See a proposal" opens
 * Organize Sites on Reorganize with AI. Each outcome is posted to /reorganize/prompt, and "shown" is what tells the
 * server not to ask again.
 */
object OrganizePromptGate {
    // OrganizePrompt.kt: lets the feed list and any prompt ahead of this one (LanguageChooserDialog.kt,
    // DeviceNotifications.kt) come up first, so this one finds them in the way and waits for a later load.
    private const val SHOW_DELAY_MS = 1500L

    // Decided at most once per app session.
    private var decided = false

    /**
     * SyncService.kt calls this with each feed list it syncs. The answer is kept, since a launch within
     * AppConstants.AUTO_SYNC_TIME_MILLIS of the last sync draws the feed list without fetching it again.
     */
    @JvmStatic
    fun feedsSynced(
        prefsRepo: PrefsRepo,
        due: Boolean,
        sites: Int,
    ) {
        prefsRepo.putBoolean(PrefConstants.ORGANIZE_PROMPT_DUE, due)
        prefsRepo.putLong(PrefConstants.ORGANIZE_PROMPT_SITES, sites.toLong())
    }

    /**
     * ReorganizeViewModel.kt calls this when the reader opens Reorganize with AI, which makes the prompt moot. The server
     * saves that too, and the next sync says so.
     */
    fun moot(prefsRepo: PrefsRepo) {
        prefsRepo.putBoolean(PrefConstants.ORGANIZE_PROMPT_DUE, false)
    }

    /** Main.java calls this whenever the feed list renders; [setupPending] is an onboarding import still running. */
    @JvmStatic
    fun feedListLoaded(
        activity: NbActivity,
        api: ReorganizeApi,
        setupPending: Boolean,
    ) {
        if (decided || setupPending || !ready(activity)) return
        if (!activity.prefsRepo.getBoolean(PrefConstants.ORGANIZE_PROMPT_DUE, false)) return
        decided = true
        activity.window.decorView.postDelayed({
            // OrganizePrompt.kt: another dialog went up meanwhile, or the screen went away: a later feed list load tries again.
            if (ready(activity) && activity.hasWindowFocus()) show(activity, api) else decided = false
        }, SHOW_DELAY_MS)
    }

    /** Nothing else is over the feed list, and no feed list sync is about to change its answer. */
    private fun ready(activity: NbActivity): Boolean =
        activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED) &&
            !activity.isFinishing &&
            !activity.supportFragmentManager.isStateSaved &&
            activity.supportFragmentManager.fragments.none { it is DialogFragment } &&
            !activity.syncServiceState.isFeedFolderSyncRunning()

    private fun show(
        activity: NbActivity,
        api: ReorganizeApi,
    ) {
        // OrganizePrompt.kt: the server saves the prompt as seen with "shown"; until the next sync says so, this
        // device remembers it too.
        moot(activity.prefsRepo)
        val sites = activity.prefsRepo.getLong(PrefConstants.ORGANIZE_PROMPT_SITES, 0L).toInt()
        val body = activity.resources.getQuantityString(R.plurals.organize_prompt_body, sites, ReorganizeText.count(sites))
        var answered = false
        AlertDialog
            .Builder(activity)
            .setIcon(R.drawable.nb_menu_organize)
            .setTitle(R.string.organize_prompt_title)
            .setMessage(body)
            .setPositiveButton(R.string.organize_prompt_cta) { _, _ ->
                answered = true
                post(api, "clicked")
                activity.startActivity(OrganizeSitesActivity.intent(activity, OrganizeTab.AI))
            }.setNegativeButton(R.string.organize_prompt_later) { _, _ ->
                answered = true
                post(api, "dismissed")
            }.setOnDismissListener {
                // A tap outside or the back button closes it as the web's ✗ does.
                if (!answered) post(api, "dismissed")
            }.show()
        post(api, "shown")
    }

    // OrganizePrompt.kt: an event outlives the screen that sent it, since "clicked" goes out as Organize Sites opens.
    private fun post(
        api: ReorganizeApi,
        event: String,
    ) {
        ProcessLifecycleOwner.get().lifecycleScope.launch { api.promptEvent(event) }
    }
}
