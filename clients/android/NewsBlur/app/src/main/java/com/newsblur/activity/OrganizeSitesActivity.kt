package com.newsblur.activity

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.toVariant
import com.newsblur.organize.OrganizeSitesScreen
import com.newsblur.organize.OrganizeTab
import com.newsblur.service.NbSyncManager.UPDATE_METADATA
import com.newsblur.service.NbSyncManager.UPDATE_REBUILD
import com.newsblur.util.FeedUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * OrganizeSitesActivity.kt: Organize Sites, opened from the main menu (MainFeedListMenuPopup.kt) and from the
 * organize growth prompt. Like the web's dialog (media/js/newsblur/reader/reader_organizer.js) it has two tabs,
 * Reorganize with AI (organize/ai) and Manually Organize (organize/manual), and opens on the first.
 */
@AndroidEntryPoint
class OrganizeSitesActivity : NbActivity() {
    companion object {
        private const val EXTRA_TAB = "organize_tab"

        fun intent(
            context: Context,
            tab: OrganizeTab = OrganizeTab.AI,
        ): Intent = Intent(context, OrganizeSitesActivity::class.java).putExtra(EXTRA_TAB, tab.name)
    }

    // OrganizeSitesActivity.kt: bumped whenever SyncService publishes new folders or feeds, so the tabs reread
    // the local folder list they draw from.
    private val folderVersion = MutableStateFlow(0)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val opening = intent.getStringExtra(EXTRA_TAB)?.let { name -> OrganizeTab.entries.firstOrNull { it.name == name } } ?: OrganizeTab.AI
        setContent {
            NewsBlurTheme(variant = prefsRepo.getSelectedTheme().toVariant(), dynamic = false) {
                var tab by rememberSaveable { mutableStateOf(opening) }
                OrganizeSitesScreen(
                    theme = prefsRepo.getResolvedTheme(this),
                    tab = tab,
                    onTab = { tab = it },
                    folderVersion = folderVersion,
                    onBack = { finish() },
                    onFoldersChanged = ::refreshFolders,
                    onUpgrade = { startActivity(Intent(this, SubscriptionActivity::class.java)) },
                )
            }
        }
    }

    override fun handleUpdate(updateType: Int) {
        if (updateType and (UPDATE_METADATA or UPDATE_REBUILD) != 0) folderVersion.value += 1
    }

    // OrganizeSitesActivity.kt: after an apply, an undo or a manual move or delete, the feed list syncs its
    // folders again, so the new arrangement shows behind this screen and in every list after it.
    private fun refreshFolders() {
        syncServiceState.forceFeedsFolders()
        FeedUtils.triggerSync(this)
    }
}
