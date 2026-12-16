package com.newsblur.team

import android.content.res.ColorStateList
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.widget.ImageView
import android.widget.LinearLayout
import androidx.annotation.StringRes
import androidx.core.os.BundleCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.domain.CustomIcon
import com.newsblur.network.APIConstants
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.util.UIUtils
import kotlinx.coroutines.launch

/**
 * TeamFoldersPane.kt: the team dialog's Folders and Coverage tabs (TeamDialogActivity.kt), the web's reader_team.js
 * Folders tab and Coverage tab. The Folders tab lists the team's folders and steps into one folder's settings in place,
 * with a way back to the list, or to Coverage when the folder was opened from there; system back steps out one level
 * at a time, as the web's Esc does. Everything is drawn from GET /team/folders and GET /team/coverage and from the
 * folders every change answers with (TeamFolderModels.kt); each control shows only where the listing's can_edit says
 * the viewer may change it (TeamFolderRules.kt), and every refusal shows the server's own words under the control that
 * asked. Coverage is drawn by TeamCoverageViews.kt from the state kept here.
 *
 * A change made elsewhere reaches an open screen through the feed list load that realtime reload:feeds starts
 * (feedListReloaded). Reads and changes keep the order of TeamChangeOrder.kt: a read sent before one of this pane's
 * own changes is never drawn over that change's answer, and nothing read for another team or role stays (teamLoaded).
 */
class TeamFoldersPane(
    private val activity: TeamDialogActivity,
) {
    /** Where a folder's settings were opened from, which stepping back returns to. */
    enum class From { LIST, READER, COVERAGE }

    // TeamFoldersPane.kt: siteId is the site whose own notifications are open inside the folder (TeamRuleEditorViews.kt);
    // notify brings the folder's Notifications group into view once drawn; fromNotifications offers the way back to
    // the Notifications tab, which opened it from a rule's row.
    private data class FolderView(
        val folderId: Long?,
        val from: From,
        var title: String?,
        var siteId: Long? = null,
        var notify: Boolean = false,
        val fromNotifications: Boolean = false,
    )

    // TeamFoldersPane.kt: said once on the list when the folder whose settings were open is gone.
    private data class Gone(
        val title: String?,
        val canEdit: Boolean,
    )

    private data class ReadModeChange(
        val folderId: Long?,
        val mode: String,
    )

    private data class AudienceAsk(
        val folderId: Long?,
        val audience: List<Long>?,
        val question: List<Sentence>,
    )

    private val views get() = activity.views

    var listing: TeamFolderListing? = null
        private set
    private var foldersError: String? = null
    private var foldersLoading = false
    private var foldersAgain = false
    private var foldersStale = true

    // TeamFoldersPane.kt: the order of every read and change on both tabs, and Coverage, which keeps it too.
    private val order = TeamChangeOrder()
    private val coverageSource =
        TeamCoverageSource(
            order,
            activity.lifecycleScope,
            object : TeamCoverageSource.Host {
                override fun teamId(): Long? = activity.team?.id

                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = activity.send(request)

                override fun refusal(answer: TeamApi.Answer): String = this@TeamFoldersPane.refusal(answer)

                override fun changed(saved: Boolean?) {
                    when (saved) {
                        true -> activity.showPill(string(R.string.team_saved))
                        false -> activity.showPill(null)
                        null -> Unit
                    }
                    activity.render()
                }

                override fun settle() = this@TeamFoldersPane.settle()
            },
        )

    val coverage: TeamCoverage? get() = coverageSource.coverage
    val coverageError: String? get() = coverageSource.error
    val coveragePendingDays: Int? get() = coverageSource.pendingDays
    val staleDaysError: String? get() = coverageSource.saveError

    val scheduleViews = TeamScheduleViews(activity, this)

    private var view: FolderView? = null
    private var gone: Gone? = null

    // TeamFoldersPane.kt: what a control shows while its change is out, its refusal, the question asked in place.
    val busy = mutableSetOf<String>()
    val errors = mutableMapOf<String, String>()
    private val pending = mutableMapOf<String, Any?>()
    var confirming: String? = null
    private var readModeChange: ReadModeChange? = null
    private var audienceAsk: AudienceAsk? = null
    private var sitePanel: String? = null
    private var siteMoveTo: Long? = null
    private var newFolderOpen = false
    private var subfolderOpen = false
    private val drafts = mutableMapOf<String, String>()
    private var membersEditPending: Boolean? = null
    private var iconChooser: TeamFolderIconChooser? = null

    // TeamFoldersPane.kt: the copies of icon choosers' photos in a folder of the app's cache, their file work on the
    // process's one ordered queue and their holds in the process's one set, which every team dialog shares
    // (TeamIconPhotoCopies.inCache); and the chooser that was open when the dialog was made again, until the folders
    // are read. Made on first use, from onCreate, once the dialog has its cache folder.
    private val iconCopies by lazy { TeamIconPhotoCopies.inCache(activity.cacheDir) }
    private val iconReturns by lazy { TeamIconChooserReturns<Uri>(iconCopies) }
    private var feedListStale = false

    private var listScroll = 0
    private var coverageScroll = 0
    private var scrollToAssigned = false

    // TeamFoldersPane.kt: Coverage's arrangement, picked while the dialog is open, and its open pickers.
    var arrangement: TeamCoverageRules.Arrangement? = null
    var picker: String? = null
    var personPicker: Long? = null
    var gridScroll = 0

    val isBusy: Boolean get() = busy.isNotEmpty()

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    fun key(folderId: Long?): String = folderId?.toString() ?: "root"

    fun key(folder: TeamListedFolder): String = key(folder.id)

    @Suppress("UNCHECKED_CAST")
    fun <T> shown(
        key: String,
        saved: T,
    ): T = if (pending.containsKey(key)) pending[key] as T else saved

    private fun refusal(answer: TeamApi.Answer): String = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)

    // ===== Opening, stepping back =====

    /** A tab shown: its data is read when it has none yet or a change made it stale; Coverage is read every time. */
    fun tabShown(tab: TeamDialogActivity.Tab) {
        when (tab) {
            TeamDialogActivity.Tab.FOLDERS -> {
                if (listing == null || foldersStale) loadFolders()
                // TeamFoldersPane.kt: the list says each folder's notifications, so the rules are read once for it.
                if (activity.notify.listing == null) activity.notify.load()
            }
            TeamDialogActivity.Tab.COVERAGE -> loadCoverage()
            else -> Unit
        }
    }

    /**
     * GET /team/ answered. When the viewer's team or role changed, everything both tabs hold was read for the role
     * before, which may show folders and sites the viewer no longer reaches: it all goes, every answer still out is
     * dropped, and the tab showing is read again. True when that happened.
     */
    fun teamLoaded(team: TeamPayload): Boolean {
        if (!coverageSource.teamRead(team.id, team.role)) return false
        listing = null
        foldersError = null
        foldersStale = true
        view = null
        gone = null
        closePanels()
        confirming = null
        newFolderOpen = false
        subfolderOpen = false
        pending.clear()
        errors.clear()
        drafts.clear()
        membersEditPending = null
        closePickers()
        closeIconChooser()
        scheduleViews.clearTeamState()
        return true
    }

    /** The feed list loaded, which a teammate's change to the team's folders starts through realtime reload:feeds. */
    fun feedListReloaded(tab: TeamDialogActivity.Tab) {
        if (order.changing) {
            order.overlapped = true
            return
        }
        foldersStale = true
        if (tab == TeamDialogActivity.Tab.FOLDERS || tab == TeamDialogActivity.Tab.COVERAGE) loadFolders()
        if (tab == TeamDialogActivity.Tab.COVERAGE) loadCoverage()
    }

    /**
     * Opens a folder's settings from the feed list's menus or a banner; null names the top level folder. notify opens
     * them at their Notifications group, and siteId at that site's own notifications inside the folder.
     */
    fun openFromReader(
        folderId: Long?,
        siteId: Long? = null,
        notify: Boolean = false,
    ) {
        open(folderId, From.READER, siteId = siteId, notify = notify)
    }

    /**
     * A rule's row in the Notifications tab opens its place: a folder's settings at the Notifications group, or a site's
     * own notifications in the first team folder holding it, with the way back to the tab.
     */
    fun openRule(rule: NotifyRule) {
        val place = rule.place ?: return
        val folderId =
            if (place.isSite) {
                place.folderIds.orEmpty().firstOrNull { id -> TeamFolderRules.listedFolder(listing, id) != null } ?: place.folderIds?.firstOrNull()
            } else {
                place.folderId
            } ?: return
        activity.selectTab(TeamDialogActivity.Tab.FOLDERS, read = false)
        open(folderId, From.LIST, siteId = place.feedId?.takeIf { place.isSite }, notify = true, fromNotifications = true)
        if (foldersStale || listing == null) loadFolders()
    }

    private fun open(
        folderId: Long?,
        from: From,
        siteId: Long? = null,
        notify: Boolean = false,
        fromNotifications: Boolean = false,
    ) {
        closePanels()
        newFolderOpen = false
        subfolderOpen = false
        gone = null
        if (from == From.LIST && !fromNotifications) listScroll = activity.contentScroll()
        view = FolderView(folderId, from, TeamFolderRules.listedFolder(listing, folderId)?.title, siteId, notify, fromNotifications)
        // TeamFoldersPane.kt: the rules are read each time a folder's settings open, for its Notifications group.
        activity.notify.load()
        activity.scrollContentTo(0)
        activity.render()
    }

    /** A site's own notifications inside the folder whose settings are open (its row's bell). */
    private fun openSite(feedId: Long) {
        val open = view ?: return
        closePanels()
        open.siteId = feedId
        activity.scrollContentTo(0)
        activity.render()
    }

    // TeamFoldersPane.kt: back one level from a site's notifications, to its folder's settings with the site's row in view.
    private fun backFromSite() {
        val open = view ?: return
        val siteId = open.siteId ?: return
        open.siteId = null
        activity.ruleEditor.cancelRemove()
        activity.render()
        activity.scrollToTag("$TAG_SITE$siteId")
    }

    private fun backToNotifications() {
        closePanels()
        view = null
        activity.selectTab(TeamDialogActivity.Tab.NOTIFICATIONS, read = true)
        activity.scrollContentTo(0)
    }

    // TeamFoldersPane.kt: what was typed in a folder's settings, and its refusals, go with them, so they open again on
    // what is saved (keys name the folder second, as "folder_title:8" or "add_site:8").
    private fun forgetDrafts(folderId: Long?) {
        val folderKey = key(folderId)
        drafts.keys.removeAll { it.split(':').getOrNull(1) == folderKey }
        errors.keys.removeAll { it.split(':').getOrNull(1) == folderKey }
    }

    private fun showList() {
        val open = view ?: return
        closePanels()
        forgetDrafts(open.folderId)
        view = null
        activity.render()
        activity.scrollContentTo(if (open.from == From.LIST) listScroll else 0)
    }

    /** A folder's settings opened from Coverage, with Back to Coverage; the callout's links land on who is assigned. */
    fun openFromCoverage(
        folderId: Long?,
        toAssigned: Boolean,
    ) {
        closePickers()
        coverageScroll = activity.contentScroll()
        scrollToAssigned = toAssigned
        activity.selectTab(TeamDialogActivity.Tab.FOLDERS, read = false)
        open(folderId, From.COVERAGE)
        if (foldersStale || listing == null) loadFolders()
    }

    private fun backToCoverage() {
        closePanels()
        view?.let { forgetDrafts(it.folderId) }
        view = null
        scrollToAssigned = false
        activity.selectTab(TeamDialogActivity.Tab.COVERAGE, read = false)
        activity.render()
        activity.scrollContentTo(coverageScroll)
        loadCoverage()
    }

    fun closePickers() {
        picker = null
        personPicker = null
    }

    /**
     * System back steps out one level, as the web's Esc: a question or a panel open in place, then a folder's settings
     * (back to the list, to Coverage, or out of the dialog when the feed list opened them), then an open Coverage
     * picker. False when there is nothing left to step out of here.
     */
    fun stepBack(tab: TeamDialogActivity.Tab): Boolean {
        if (confirming != null || readModeChange != null || audienceAsk != null) {
            confirming = null
            readModeChange = null
            audienceAsk = null
            activity.render()
            return true
        }
        if (sitePanel != null || newFolderOpen || subfolderOpen) {
            sitePanel = null
            newFolderOpen = false
            subfolderOpen = false
            activity.render()
            return true
        }
        val open = view
        if (tab == TeamDialogActivity.Tab.FOLDERS && open != null && activity.ruleEditor.confirming != null) {
            activity.ruleEditor.cancelRemove()
            return true
        }
        if (tab == TeamDialogActivity.Tab.FOLDERS && open?.siteId != null) {
            backFromSite()
            return true
        }
        if (tab == TeamDialogActivity.Tab.FOLDERS && open?.fromNotifications == true) {
            backToNotifications()
            return true
        }
        if (tab == TeamDialogActivity.Tab.FOLDERS && open != null) {
            when (open.from) {
                From.READER -> return false
                From.COVERAGE -> backToCoverage()
                From.LIST -> showList()
            }
            return true
        }
        if (tab == TeamDialogActivity.Tab.COVERAGE && (picker != null || personPicker != null)) {
            closePickers()
            activity.render()
            return true
        }
        return false
    }

    private fun closePanels() {
        if (confirming?.let { Regex("^(audience|read_mode|folder_delete|remove:site):").containsMatchIn(it) } == true) confirming = null
        audienceAsk = null
        readModeChange = null
        sitePanel = null
    }

    // ===== Reading =====

    /** Reads the team's folders. A read sent before one of the pane's own changes is dropped: that answer is newer. */
    fun loadFolders() {
        val team = activity.team ?: return
        if (foldersLoading) {
            foldersAgain = true
            return
        }
        foldersLoading = true
        foldersAgain = false
        val read = order.read()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamRequests.folders(team.id))
            foldersLoading = false
            if (foldersAgain) {
                loadFolders()
                return@launch
            }
            if (!order.foldersReadStands(read)) return@launch
            val loaded = TeamFolderListing.from(answer.body)?.takeIf { answer.ok }
            if (loaded == null) {
                if (listing == null) {
                    foldersError = refusal(answer)
                    activity.render()
                }
                return@launch
            }
            foldersError = null
            applyListing(loaded)
        }
    }

    // TeamFoldersPane.kt: the folders as they are now, drawn again only when they changed, so a field being typed in
    // keeps its place.
    private fun applyListing(loaded: TeamFolderListing) {
        val had = listing != null
        val unchanged = had && listing == loaded
        listing = loaded
        foldersStale = false
        if (had && !unchanged && activity.currentTab() == TeamDialogActivity.Tab.COVERAGE) loadCoverage()
        val hadView = view != null
        checkOpenFolder()
        reopenIconChooser(loaded)
        if (!unchanged || hadView != (view != null)) activity.render()
    }

    // TeamFoldersPane.kt: a folder whose settings are open and that is no longer listed was deleted, or, for a member,
    // no longer goes to them. The tab goes back to the list and says so.
    private fun checkOpenFolder() {
        val open = view ?: return
        val listing = listing ?: return
        val folder = TeamFolderRules.listedFolder(listing, open.folderId)
        if (folder != null) {
            open.title = folder.title
            return
        }
        closePanels()
        closeIconChooser()
        view = null
        val goneKey = key(open.folderId)
        errors.keys.removeAll { it.split(':').getOrNull(1) == goneKey }
        gone = Gone(open.title, listing.canEdit)
        activity.scrollContentTo(if (open.from == From.LIST) listScroll else 0)
    }

    /** Reads Coverage. One sent while a change was out, or before one sent since, is read again once all are in. */
    fun loadCoverage() {
        coverageSource.load()
    }

    // ===== Changing =====

    private object Unset

    /**
     * Sends one change to the team's folders and draws the tab again from the folders the server answers with. key
     * names the control, which shows its own refusal and stays disabled while its change is out; shows is what it shows
     * meanwhile, and a refusal puts it back to the saved value. Only the answer to the newest change is drawn, and the
     * folders are read again once every change is in when a teammate's change or a refusal for something gone came
     * between. The feed list reads the team's folders once the last change is in.
     */
    private fun folderAct(
        key: String,
        request: TeamRequests.Request,
        shows: Any? = Unset,
        @StringRes saved: Int = R.string.team_saved,
        onSuccess: (TeamFolderListing, JsonObject) -> Unit = { _, _ -> },
    ) {
        if (key in busy) return
        busy += key
        errors.remove(key)
        if (shows !== Unset) pending[key] = shows
        activity.showPill(string(R.string.team_saving))
        activity.render()
        val change = order.change()
        activity.lifecycleScope.launch {
            val answer = activity.send(request)
            busy -= key
            pending.remove(key)
            val drawn = order.answered(change)
            if (drawn == TeamChangeOrder.Answer.DROPPED) {
                activity.render()
                return@launch
            }
            val outcome = TeamFolderRules.folderAnswer(answer)
            if (outcome !is TeamFolderRules.FolderAnswer.Changed) {
                val refused = outcome as? TeamFolderRules.FolderAnswer.Refused
                errors[key] =
                    refused?.message ?: string(if (refused == null) R.string.team_change_unanswered else R.string.team_menu_refused)
                activity.showPill(null)
                // TeamFoldersPane.kt: a change to a folder or site the viewer no longer reaches is refused as not
                // found, so the folders and the feed list are read again, and a folder no longer theirs leaves both.
                // So is a change that got no answer, which the server may have made.
                if (refused == null || refused.reread) {
                    foldersStale = true
                    order.overlapped = true
                    feedListStale = true
                }
                activity.render()
                settle()
                return@launch
            }
            val answered = outcome.listing
            val body = outcome.body
            if (drawn == TeamChangeOrder.Answer.NEWEST) listing = answered
            foldersStale = false
            feedListStale = true
            activity.markActivityStale()
            onSuccess(answered, body)
            checkOpenFolder()
            activity.showPill(string(saved))
            activity.render()
            settle()
        }
    }

    private fun settle() {
        if (order.changing) return
        if (order.coverageDue()) loadCoverage()
        if (feedListStale) {
            feedListStale = false
            activity.reloadFeeds()
        }
        if (!order.overlapped) return
        order.overlapped = false
        loadFolders()
    }

    private fun createFolder(
        draftKey: String,
        parentId: Long?,
    ) {
        val team = activity.team ?: return
        val title = drafts[draftKey].orEmpty().trim()
        if (title.isEmpty()) {
            errors[draftKey] = string(R.string.team_folders_give_name)
            activity.render()
            return
        }
        val from = if (view == null) From.LIST else view?.from ?: From.LIST
        folderAct(draftKey, TeamRequests.createFolder(team.id, parentId, title), saved = R.string.team_folders_made) { _, body ->
            newFolderOpen = false
            subfolderOpen = false
            drafts.remove(draftKey)
            closePanels()
            if (from == From.LIST && view == null) listScroll = activity.contentScroll()
            view = FolderView(TeamFolderListing.createdFolderId(body), if (from == From.READER) From.LIST else from, title)
            activity.scrollContentTo(0)
        }
    }

    private fun renameFolder(folder: TeamListedFolder) {
        val team = activity.team ?: return
        val key = "folder_title:${key(folder)}"
        val title = drafts[key]?.trim() ?: return
        if (title == folder.title) {
            errors.remove(key)
            drafts.remove(key)
            activity.render()
            return
        }
        if (title.isEmpty()) {
            errors[key] = string(R.string.team_folders_give_name)
            activity.render()
            return
        }
        folderAct(key, TeamRequests.renameFolder(team.id, folder.id, title)) { _, _ -> drafts.remove(key) }
    }

    private fun moveFolder(
        folder: TeamListedFolder,
        parent: TeamListedFolder,
    ) {
        val team = activity.team ?: return
        if (parent.id == folder.parentId) return
        folderAct("folder_parent:${key(folder)}", TeamRequests.moveFolder(team.id, folder.id, parent.requestId), shows = parent.id)
    }

    // TeamFoldersPane.kt: a new audience is asked about first when it ends assignments, or when it leaves out the
    // member making it, who would lose the folder at once; otherwise it is sent at once.
    private fun requestAudience(
        folder: TeamListedFolder,
        audience: List<Long>?,
    ) {
        val listing = listing ?: return
        val team = activity.team ?: return
        val question = TeamFolderRules.audienceQuestion(listing, folder, audience, activity.viewerId(), team.role)
        if (question.isNotEmpty()) {
            confirming = "audience:${key(folder)}"
            audienceAsk = AudienceAsk(folder.id, audience, question)
            activity.render()
            return
        }
        saveAudience(folder, audience)
    }

    private fun saveAudience(
        folder: TeamListedFolder,
        audience: List<Long>?,
    ) {
        val team = activity.team ?: return
        confirming = null
        audienceAsk = null
        folderAct("audience:${key(folder)}", TeamRequests.folderAudience(team.id, folder.id, audience), shows = audience)
    }

    private fun chooseAudience(
        folder: TeamListedFolder,
        everyone: Boolean,
    ) {
        val listing = listing ?: return
        val key = "audience:${key(folder)}"
        if (key in busy) return
        val current = shown(key, folder.audience)
        if (everyone) {
            if (current != null) requestAudience(folder, null)
            return
        }
        if (current != null) return
        requestAudience(folder, TeamFolderRules.chosenStart(listing, folder))
    }

    private fun toggleAudiencePerson(
        folder: TeamListedFolder,
        userId: Long,
    ) {
        val key = "audience:${key(folder)}"
        if (key in busy) return
        val current = shown(key, folder.audience) ?: return
        requestAudience(folder, TeamFolderRules.toggledAudience(current, userId))
    }

    // TeamFoldersPane.kt: a read mode card picked asks first, under the cards; while a switch is out nothing offers
    // a second, and the mode already chosen asks nothing.
    private fun chooseReadMode(
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
        mode: String,
    ) {
        val key = "read_mode:${key(folder)}"
        if (!TeamFolderRules.readModePickAsks(controls, shown(key, folder.readMode), mode, key in busy)) return
        confirming = key
        readModeChange = ReadModeChange(folder.id, mode)
        errors.remove(key)
        activity.render()
    }

    private fun saveReadMode(
        folder: TeamListedFolder,
        mode: String,
    ) {
        val team = activity.team ?: return
        confirming = null
        readModeChange = null
        folderAct("read_mode:${key(folder)}", TeamRequests.folderReadMode(team.id, folder.requestId, mode), shows = mode)
    }

    private fun toggleAssignee(
        folder: TeamListedFolder,
        userId: Long,
    ) {
        val team = activity.team ?: return
        val key = "assignees:${key(folder)}"
        if (key in busy) return
        val current = shown(key, folder.assignees)
        val assignees = TeamFolderRules.assignList(current, userId, userId !in current)
        folderAct(key, TeamRequests.folderAssignees(team.id, folder.requestId, assignees), shows = assignees)
    }

    private fun addSite(folder: TeamListedFolder) {
        val team = activity.team ?: return
        val key = "add_site:${key(folder)}"
        val address = drafts[key].orEmpty().trim()
        if (address.isEmpty()) {
            errors[key] = string(R.string.team_folder_site_add_empty)
            activity.render()
            return
        }
        folderAct(key, TeamRequests.addSite(team.id, folder.requestId, address), saved = R.string.team_folder_site_added) { _, _ ->
            drafts.remove(key)
        }
    }

    private fun removeSite(
        folder: TeamListedFolder,
        site: TeamListedSite,
    ) {
        val team = activity.team ?: return
        val siteKey = "site:${key(folder)}:${site.feedId}"
        folderAct(
            siteKey,
            TeamRequests.removeSite(team.id, folder.requestId, site.feedId.toString()),
            saved = R.string.team_folder_site_removed,
        ) { _, _ ->
            confirming = null
            activity.ruleEditor.placesChanged()
        }
    }

    private fun moveSite(
        folder: TeamListedFolder,
        site: TeamListedSite,
        to: TeamListedFolder,
    ) {
        val team = activity.team ?: return
        val siteKey = "site:${key(folder)}:${site.feedId}"
        folderAct(
            siteKey,
            TeamRequests.moveSite(team.id, site.feedId.toString(), folder.requestId, to.requestId),
            saved = R.string.team_folder_site_moved,
        ) { _, _ ->
            sitePanel = null
            activity.ruleEditor.placesChanged()
        }
    }

    private fun deleteFolder(folder: TeamListedFolder) {
        val team = activity.team ?: return
        folderAct(
            "folder_delete:${key(folder)}",
            TeamRequests.deleteFolder(team.id, folder.id),
            saved = R.string.team_folder_deleted,
        ) { _, _ ->
            confirming = null
            val open = view
            view = null
            activity.ruleEditor.placesChanged()
            activity.scrollContentTo(if (open?.from == From.LIST) listScroll else 0)
        }
    }

    // TeamFoldersPane.kt: who edits the team's folders answers with the team (apps/team/views.py
    // members_edit_folders). The choice shows at once while it saves; the feed list reloads after it, so the menus
    // follow, and the folders and Coverage are read again for what this viewer may now press.
    private fun chooseMembersEdit(allowed: Boolean) {
        val team = activity.team ?: return
        val key = "members_edit_folders"
        if (key in busy) return
        membersEditPending = allowed
        busy += key
        errors.remove(key)
        activity.showPill(string(R.string.team_saving))
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamRequests.membersEditFolders(team.id, allowed))
            busy -= key
            membersEditPending = null
            val updated = TeamPayload.from(answer.body)?.takeIf { answer.ok }
            if (updated == null) {
                errors[key] = refusal(answer)
                activity.showPill(null)
            } else {
                activity.adopt(updated)
                activity.showPill(string(R.string.team_saved))
                activity.reloadFeeds()
                loadFolders()
                if (activity.currentTab() == TeamDialogActivity.Tab.COVERAGE) loadCoverage()
            }
            activity.render()
        }
    }

    /**
     * Assigns a teammate to a folder or takes them off it from Coverage, sending the folder's whole new list, and draws
     * Coverage again from the folders the answer holds (TeamCoverageRules.afterAssign). A read receipts folder shows
     * each assignee's own backlog, which only Coverage answers, so someone newly assigned there gets theirs from
     * Coverage read again.
     */
    fun coverageAssign(
        folderId: Long?,
        userId: Long,
        assign: Boolean? = null,
    ) {
        val team = activity.team ?: return
        val data = coverage ?: return
        val folder = TeamCoverageRules.folderById(data, folderId) ?: return
        if (!TeamCoverageRules.controls(data).assign) return
        val key = "assignees:${key(folderId)}"
        if (key in busy) return
        val current = shown(key, folder.assignees)
        val assigning = assign ?: (userId !in current)
        val assignees = TeamFolderRules.assignList(current, userId, assigning)
        val requestId = if (folder.parentId == null) null else folder.id
        folderAct(key, TeamRequests.folderAssignees(team.id, requestId, assignees), shows = assignees) { answered, _ ->
            coverageSource.update { TeamCoverageRules.afterAssign(it, answered, folderId) }
            if (folder.backlogs != null && assigning) loadCoverage()
        }
    }

    /** The days a folder can go unread before it is called out, answered with the whole of Coverage. */
    fun saveStaleDays(days: Int) {
        if (!coverageSource.saveStaleDays(days)) return
        activity.showPill(string(R.string.team_saving))
        activity.render()
    }

    // ===== Drawing: the Folders tab =====

    fun renderFolders(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val listing = listing
        if (listing == null) {
            val error = foldersError
            if (error != null) {
                views.notice(content, null, error, warning = true)
                views.buttons(content, views.button(string(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { loadFolders() })
            } else {
                content.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(16), 0, 0) })
            }
            return
        }
        val open = view
        val folder = open?.let { TeamFolderRules.listedFolder(listing, it.folderId) }
        if (open != null && folder != null) {
            // TeamFoldersPane.kt: a site that left the folder while its notifications were open goes back to the folder.
            val site = open.siteId?.let { id -> folder.sites.firstOrNull { it.feedId == id } }
            if (site == null) open.siteId = null
            if (site != null) renderSiteLevel(content, listing, folder, site) else renderSettings(content, team, listing, folder)
            if (open.notify && site == null) {
                open.notify = false
                activity.scrollToTag(TeamRuleEditorViews.TAG_GROUP)
            }
            if (scrollToAssigned) {
                scrollToAssigned = false
                content.post {
                    content
                        .findViewWithTag<View>(
                            TAG_ASSIGNED,
                        )?.let { activity.scrollContentTo((it.top - dp(48)).coerceAtLeast(0)) }
                }
            }
        } else {
            renderList(content, team, listing)
        }
    }

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun renderInactive(
        content: LinearLayout,
        team: TeamPayload,
        listing: TeamFolderListing,
    ): Boolean {
        if (team.isActive || !listing.canEdit) return false
        views.notice(content, null, string(R.string.team_folders_inactive), warning = true)
        return true
    }

    private fun renderList(
        content: LinearLayout,
        team: TeamPayload,
        listing: TeamFolderListing,
    ) {
        val controls = TeamFolderRules.controls(listing, null, team.status)
        gone?.let {
            val text =
                when {
                    it.canEdit && it.title != null -> views.bolded(R.string.team_folders_gone_deleted, it.title to true)
                    it.canEdit -> string(R.string.team_folders_gone_deleted_unnamed)
                    it.title != null -> views.bolded(R.string.team_folders_gone_not_yours, it.title to true)
                    else -> string(R.string.team_folders_gone_not_yours_unnamed)
                }
            views.notice(content, null, text)
        }
        renderInactive(content, team, listing)
        renderMembersEdit(content, team)
        val group = views.group(content, string(R.string.team_folders_group))
        val managers = TeamFolderRules.managerNames(listing)
        if (TeamFolderRules.isEmpty(listing)) {
            renderEmpty(group, team, controls, managers)
            return
        }
        val intro =
            if (controls.editable) {
                views.bolded(R.string.team_folders_intro_editor, team.name to true)
            } else {
                activity.resources.getQuantityString(R.plurals.team_folders_intro_reader, managers.size, views.names(managers))
            }
        group.addView(views.secondary(intro).apply { setPadding(0, dp(6), 0, dp(4)) })
        if (controls.editable) {
            if (newFolderOpen) {
                renderNewFolderForm(group, "new_folder", null)
            } else {
                views.buttons(group, views.button(string(R.string.team_folders_new), TeamSheetViews.Kind.MAIN) { openNewFolder() })
            }
        }
        listing.folders.forEach { folderRow(group, listing, it) }
    }

    private fun openNewFolder() {
        newFolderOpen = true
        errors.remove("new_folder")
        activity.render()
    }

    private fun renderEmpty(
        group: LinearLayout,
        team: TeamPayload,
        controls: TeamFolderRules.Controls,
        managers: List<String>,
    ) {
        group.addView(views.text(string(R.string.team_folders_empty_title), 16f, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        val text =
            if (controls.editable) {
                views.bolded(R.string.team_folders_empty_editor, team.name to false)
            } else {
                activity.resources.getQuantityString(R.plurals.team_folders_empty_reader, managers.size, views.names(managers))
            }
        group.addView(views.secondary(text).apply { setPadding(0, dp(4), 0, 0) })
        if (!controls.editable) return
        if (newFolderOpen) {
            renderNewFolderForm(group, "new_folder", null)
        } else {
            views.buttons(group, views.button(string(R.string.team_folders_new), TeamSheetViews.Kind.MAIN) { openNewFolder() })
        }
        group.addView(views.secondary(string(R.string.team_folders_empty_alt)).apply { setPadding(0, dp(8), 0, 0) })
    }

    // TeamFoldersPane.kt: a new folder goes in the top level folder from the list, or inside the folder whose
    // settings are open, and its settings open once it is made.
    private fun renderNewFolderForm(
        parent: LinearLayout,
        draftKey: String,
        parentId: Long?,
    ) {
        val making = draftKey in busy
        parent.addView(
            draftInput(draftKey, drafts[draftKey].orEmpty(), R.string.team_menu_folder_name).apply {
                inputType = FOLDER_NAME_INPUT
                isEnabled = !making
                imeOptions = EditorInfo.IME_ACTION_DONE
                setOnEditorActionListener { _, action, _ ->
                    if (action == EditorInfo.IME_ACTION_DONE) createFolder(draftKey, parentId)
                    action == EditorInfo.IME_ACTION_DONE
                }
            },
        )
        views.buttons(
            parent,
            views.button(
                string(if (making) R.string.team_folders_making else R.string.team_folders_make),
                TeamSheetViews.Kind.MAIN,
                enabled = !making,
            ) {
                createFolder(draftKey, parentId)
            },
            views.button(string(R.string.team_cancel), enabled = !making) {
                newFolderOpen = false
                subfolderOpen = false
                drafts.remove(draftKey)
                errors.remove(draftKey)
                activity.render()
            },
        )
        errors[draftKey]?.let { parent.addView(views.error(it)) }
    }

    // TeamFoldersPane.kt: a field whose words outlive a redraw and keep the cursor (TeamDialogActivity.kt restores
    // focus by this tag).
    private fun draftInput(
        draftKey: String,
        value: String,
        @StringRes hint: Int,
    ) = views.input(value, hint) { drafts[draftKey] = it }.apply { tag = "draft:$draftKey" }

    private fun separator(group: LinearLayout) {
        if (group.childCount == 0) return
        group.addView(
            View(activity).apply { setBackgroundColor(views.colors.cardBorder) },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply { topMargin = dp(8) },
        )
    }

    // TeamFoldersPane.kt: one folder a row, stepped in under the folder it is inside, with who gets it and its read
    // mode, who is assigned and how many sites it has. A row opens the folder's settings.
    private fun folderRow(
        group: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        separator(group)
        val gets =
            folder.effectiveAudience?.let { activity.resources.getQuantityString(R.plurals.team_member_count, it.size, it.size) }
                ?: string(R.string.team_folders_gets_everyone)
        val getsLine = "$gets  ·  ${string(TeamFolderRules.readModeName(folder.readMode))}"
        val names = TeamFolderRules.names(listing, folder.assignees)
        val sites = activity.resources.getQuantityString(R.plurals.team_folders_sites, folder.sites.size, folder.sites.size)
        val assigned = if (names.isEmpty()) string(R.string.team_folders_nobody) else views.names(names)
        val texts =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        texts.addView(views.text(folder.title, 15f, bold = true))
        if (folder.root) texts.addView(views.secondary(string(R.string.team_folders_top_level)))
        texts.addView(views.secondary(getsLine))
        val faces = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        TeamFaces.bind(faces, folder.assignees.mapNotNull { teamMember(listing, it) }, 16, activity.dark, activity.iconLoader)
        val nobody = names.isEmpty() && !folder.root
        val assignedText = views.word("$assigned  ·  $sites", 13f, if (nobody) views.colors.warningText else views.colors.textSecondary)
        val assignedLine = if (folder.assignees.isEmpty()) views.line(assignedText) else views.line(faces, assignedText)
        texts.addView(assignedLine.apply { setPadding(0, dp(2), 0, 0) })
        // TeamFoldersPane.kt: what the folder's rule sends, or whose rule covers it, opening its Notifications group.
        TeamRuleEditor.folderListLine(activity.notify.listing?.rules, listing, folder, activity.ruleViews.words)?.let { line ->
            val said = views.sentence(line)
            texts.addView(
                views.line(views.glyph(R.drawable.nb_menu_notifications, views.colors.accent, 14), views.word(said, 13f, views.colors.accent, bold = true)).apply {
                    isClickable = true
                    isFocusable = true
                    background = selectable()
                    setPadding(0, dp(4), dp(8), dp(4))
                    contentDescription = listOf(string(R.string.team_rule_bell_label, folder.title), said).joinToString(". ")
                    setOnClickListener { open(folder.id, From.LIST, notify = true) }
                },
            )
        }
        val row =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(16) * TeamFolderRules.depth(folder).coerceAtMost(4), dp(10), 0, dp(4))
                isClickable = true
                isFocusable = true
                background = selectable()
                contentDescription =
                    listOfNotNull(
                        string(R.string.team_folders_row_label, folder.title),
                        if (folder.root) string(R.string.team_folders_top_level) else null,
                        getsLine,
                        "$assigned, $sites",
                    ).joinToString(". ")
                setOnClickListener { open(folder.id, From.LIST) }
            }
        row.addView(views.folderIcon(shownIcon(folder), folder.root, 22))
        row.addView(texts, (texts.layoutParams as LinearLayout.LayoutParams).apply { marginStart = dp(10) })
        row.addView(views.glyph(R.drawable.ic_chevron_right, views.colors.textSecondary, 18))
        group.addView(row)
    }

    private fun selectable() =
        android.util.TypedValue().let { value ->
            activity.theme.resolveAttribute(android.R.attr.selectableItemBackground, value, true)
            androidx.core.content.ContextCompat
                .getDrawable(activity, value.resourceId)
        }

    private fun teamMember(
        listing: TeamFolderListing,
        userId: Long,
    ): TeamMember? = listing.member(userId)?.let { TeamMember(it.userId, it.username, it.photoUrl) }

    // TeamFoldersPane.kt: who edits the team's folders, at the top of the Folders tab, since it decides what everyone
    // can do there. The owner and managers choose with two cards; a member reads the choice.
    private fun renderMembersEdit(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val setting = TeamFolderRules.membersEdit(team, membersEditPending) ?: return
        val key = "members_edit_folders"
        val group = views.group(content, string(R.string.team_folders_group_editing))
        if (!setting.canChange) {
            val row = views.row(group, string(R.string.team_folders_who_edits))
            row.addView(
                views.text(
                    string(
                        if (setting.allowed) R.string.team_folders_members_edit_everyone else R.string.team_folders_members_edit_managers,
                    ),
                    bold = true,
                ),
            )
            row.addView(
                views.secondary(
                    string(
                        if (setting.allowed) {
                            R.string.team_folders_members_edit_everyone_member
                        } else {
                            R.string.team_folders_members_edit_managers_member
                        },
                    ),
                ),
            )
            return
        }
        val row =
            views.row(
                group,
                string(R.string.team_folders_who_edits),
                string(
                    if (setting.allowed) {
                        R.string.team_folders_members_edit_everyone_hint
                    } else {
                        R.string.team_folders_members_edit_managers_hint
                    },
                ),
            )
        val saving = key in busy
        views.optionCard(
            row,
            string(R.string.team_folders_members_edit_everyone),
            string(R.string.team_folders_members_edit_everyone_tip),
            checked = setting.allowed,
            enabled = !saving,
        ) { if (!setting.allowed) chooseMembersEdit(true) }
        views.optionCard(
            row,
            string(R.string.team_folders_members_edit_managers),
            string(R.string.team_folders_members_edit_managers_tip),
            checked = !setting.allowed,
            enabled = !saving,
        ) { if (setting.allowed) chooseMembersEdit(false) }
        errors[key]?.let { row.addView(views.error(it)) }
    }

    // ===== Drawing: a folder's settings =====

    private fun renderSettings(
        content: LinearLayout,
        team: TeamPayload,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        val controls = TeamFolderRules.controls(listing, folder, team.status)
        renderCrumbs(content, team, listing, folder)
        if (!controls.editable && !renderInactive(content, team, listing)) {
            val managers = TeamFolderRules.managerNames(listing)
            val text = activity.resources.getQuantityString(R.plurals.team_folder_managed_text, managers.size, views.names(managers))
            // TeamFoldersPane.kt: whoever gets the folder sets its notifications, so the notice says so after its own.
            val notifies = folder.id != null
            views.notice(content, string(R.string.team_folder_managed_title), if (notifies) "$text ${string(R.string.team_rule_member_also)}" else text)
        }
        // TeamFoldersPane.kt: someone who may no longer change the folders loses the icon chooser open over them.
        if (!controls.icon) closeIconChooser()
        renderIdentity(content, team, listing, folder, controls)
        renderAudience(content, listing, folder, controls)
        renderReadMode(content, listing, folder, controls)
        renderReading(content, folder)
        renderAssignees(content, listing, folder, controls)
        scheduleViews.renderFolderSchedule(content, listing, folder, controls)
        folder.id?.let { activity.ruleViews.render(content, listing, folder, TeamRuleEditor.Place(it, title = folder.title)) }
        renderSites(content, listing, folder, controls)
        if (controls.delete) renderDelete(content, listing, folder)
    }

    // TeamFoldersPane.kt: the breadcrumb over a folder's settings: back to the list, the folder's icon and name, where
    // it sits, and Back to Coverage when it was opened from there.
    private fun renderCrumbs(
        content: LinearLayout,
        team: TeamPayload,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        val back =
            views
                .line(
                    views.glyph(R.drawable.ic_chevron_left, views.colors.accent, 18),
                    views.word(string(R.string.team_tab_folders), 15f, views.colors.accent, bold = true),
                ).apply {
                    isClickable = true
                    isFocusable = true
                    background = selectable()
                    setPadding(0, dp(4), dp(8), dp(4))
                    contentDescription = string(R.string.team_folder_back_label)
                    setOnClickListener { showList() }
                }
        val bar = views.line(back)
        if (view?.from == From.COVERAGE) {
            bar.addView(View(activity), LinearLayout.LayoutParams(0, 1, 1f))
            bar.addView(views.link(string(R.string.team_folder_back_to_coverage)) { backToCoverage() })
        }
        if (view?.fromNotifications == true) {
            bar.addView(View(activity), LinearLayout.LayoutParams(0, 1, 1f))
            bar.addView(views.link(string(R.string.team_rule_back_to_notifications)) { backToNotifications() })
        }
        content.addView(bar)
        val parent = if (folder.root) null else TeamFolderRules.listedFolder(listing, folder.parentId)
        val where =
            if (folder.root) {
                string(R.string.team_folder_top_level_where)
            } else {
                string(R.string.team_folder_in, parent?.title ?: team.name)
            }
        val title = views.fill(folder.title, 20f, bold = true)
        content.addView(views.line(views.folderIcon(shownIcon(folder), folder.root, 26), title).apply { setPadding(0, dp(8), 0, 0) })
        content.addView(views.secondary(where))
    }

    private fun renderIdentity(
        content: LinearLayout,
        team: TeamPayload,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_folder))
        val folderKey = key(folder)
        when {
            controls.root -> {
                val row = views.row(group, string(R.string.team_folders_top_level))
                row.addView(views.text(views.bolded(R.string.team_folder_top_level_text, team.name to true)))
            }
            controls.rename -> {
                val key = "folder_title:$folderKey"
                val row = views.row(group, string(R.string.team_folder_name), string(R.string.team_folder_name_hint))
                val saving = key in busy
                row.addView(
                    draftInput(key, drafts[key] ?: folder.title, R.string.team_menu_folder_name).apply {
                        inputType = FOLDER_NAME_INPUT
                        isEnabled = !saving
                        imeOptions = EditorInfo.IME_ACTION_DONE
                        setOnEditorActionListener { _, action, _ ->
                            if (action == EditorInfo.IME_ACTION_DONE) renameFolder(folder)
                            action == EditorInfo.IME_ACTION_DONE
                        }
                    },
                )
                views.buttons(
                    row,
                    views.button(
                        string(if (saving) R.string.team_saving else R.string.team_menu_save),
                        TeamSheetViews.Kind.MAIN,
                        enabled = !saving,
                    ) {
                        renameFolder(folder)
                    },
                )
                errors[key]?.let { row.addView(views.error(it)) }
            }
            else -> {
                val row = views.row(group, string(R.string.team_folder_name))
                row.addView(views.text(folder.title, bold = true))
                val parent = TeamFolderRules.listedFolder(listing, folder.parentId)
                row.addView(views.secondary(string(R.string.team_folder_inside, parent?.title ?: team.name)))
            }
        }
        renderIcon(group, folder, controls)
        if (controls.move) renderParent(group, listing, folder)
        if (controls.editable && !folder.root) renderSubfolder(group, folder)
    }

    // TeamFoldersPane.kt: the folder's icon as everyone who gets it sees it, for every teammate who opens its settings.
    // Whoever may change the team's folders (TeamFolderRules.Controls.icon) changes it in the icon chooser
    // (TeamFolderIconChooser.kt) or puts back the plain one, as the web's make_folder_icon_row offers. A change shows
    // here, in the breadcrumb and in the list at once, and goes back to the saved icon with the server's words under
    // the row when it is refused.
    private fun renderIcon(
        group: LinearLayout,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val key = iconKey(folder)
        val icon = shownIcon(folder)
        val row = views.row(group, string(R.string.team_folder_icon), string(R.string.team_folder_icon_hint))
        val own = icon?.isValid == true
        val what =
            when {
                own -> R.string.team_folder_icon_own
                folder.root -> R.string.team_folder_icon_team
                else -> R.string.team_folder_icon_plain
            }
        row.addView(
            views.line(views.folderIcon(icon, folder.root, 22), views.word(string(what))).apply { setPadding(0, dp(4), 0, 0) },
        )
        if (!controls.icon) return
        val saving = key in busy
        val change =
            views.button(string(R.string.team_folder_icon_change), enabled = !saving) { openIconChooser(folder) }.apply {
                tag = "team-folder-icon-change"
            }
        if (own) {
            views.buttons(
                row,
                change,
                views.button(string(R.string.team_folder_icon_clear), enabled = !saving) {
                    saveIcon(folder.id, TeamFolderIconChoice.Icon(null))
                },
            )
        } else {
            views.buttons(row, change)
        }
        errors[key]?.let { row.addView(views.error(it)) }
    }

    private fun iconKey(folder: TeamListedFolder) = "folder_icon:${key(folder)}"

    /** A folder's icon as it shows: a change still out, or what the folders say. */
    private fun shownIcon(folder: TeamListedFolder): CustomIcon? = shown(iconKey(folder), folder.icon)

    private fun openIconChooser(
        folder: TeamListedFolder,
        picked: TeamFolderIcon? = null,
        kept: String? = null,
    ): TeamFolderIconChooser? {
        if (iconKey(folder) in busy) return null
        closeIconChooser()
        val folderId = folder.id
        val current = TeamFolderIcon.from(shownIcon(folder))
        return TeamFolderIconChooser(
            activity,
            iconCopies,
            iconReturns::release,
            folderId,
            folder.title,
            folder.root,
            current,
            picked,
            kept,
        ) { choice ->
            iconChooser = null
            saveIcon(folderId, choice)
        }.also {
            iconChooser = it
            it.show()
        }
    }

    /**
     * Closes the icon chooser, leaving the folder's icon as it was (a folder gone, the team or role changed,
     * TeamDialogActivity.onDestroy). forGood is false only when the dialog is destroyed to be made again, which keeps
     * the copy of the chooser's photo for the chooser that comes back.
     */
    fun closeIconChooser(forGood: Boolean = true) {
        iconChooser?.let { chooser ->
            if (!forGood) iconReturns.goingAway(chooser.kept)
            chooser.dismiss(forGood)
        }
        iconChooser = null
    }

    /**
     * Keeps an open icon chooser in the team dialog's saved state, so the dialog made again after a rotation, a theme
     * change or the system taking it back opens it again over the same folder's settings: the team and folder, where
     * the settings were opened from, the icon picked, the name of its photo's copy, the photo whose copy is not whole
     * yet, and photoOut when the photo picker is out for it (TeamDialogActivity.onSaveInstanceState). With none
     * showing, a dialog made again once more before its folders were read keeps the chooser still to come back. Only
     * names and a Uri: the copy was written when the photo was read, and the only file work it asks for, bringing the
     * copy's time up to now, runs off the main thread (TeamIconChooserReturns.save).
     */
    fun saveIconChooser(
        out: Bundle,
        photoOut: Boolean,
    ) {
        val chooser = iconChooser?.takeIf { it.isShowing }
        val team = activity.team
        val open =
            if (chooser != null && team != null) {
                TeamIconChooserReturn(
                    teamId = team.id,
                    folderId = chooser.folderId,
                    from = (view?.from ?: From.LIST).name,
                    icon = chooser.picked(),
                    keptPhoto = chooser.kept,
                    photo = chooser.reading,
                    photoOut = photoOut,
                )
            } else {
                null
            }
        val saved = iconReturns.save(open) ?: return
        out.putLong(STATE_ICON_TEAM, saved.teamId)
        out.putLong(STATE_ICON_FOLDER, saved.folderId ?: NO_FOLDER)
        out.putString(STATE_ICON_FROM, saved.from)
        out.putBoolean(STATE_ICON_PHOTO_OUT, saved.photoOut)
        saved.photo?.let { out.putParcelable(STATE_ICON_PHOTO, it) }
        saved.keptPhoto?.let { out.putString(STATE_ICON_KEPT_PHOTO, it) }
        saved.icon?.let { icon ->
            out.putString(STATE_ICON_TYPE, icon.type)
            out.putString(STATE_ICON_DATA, icon.data)
            out.putString(STATE_ICON_COLOR, icon.color)
            out.putString(STATE_ICON_SET, icon.set)
        }
    }

    /**
     * The icon chooser to open again once the team's folders are read, from the dialog's saved state (onCreate). Every
     * dialog made calls it, with a chooser to bring back or none, and sweeps the folder of copies off the main thread,
     * after the copy its state names is held: a copy goes only once it is abandoned (TeamIconPhotoCopies.sweep).
     */
    fun restoreIconChooser(saved: Bundle?) {
        iconReturns.restore(saved?.takeIf { it.containsKey(STATE_ICON_TEAM) }?.let { readIconChooser(it) })
        iconCopies.sweep()
    }

    private fun readIconChooser(state: Bundle): TeamIconChooserReturn<Uri> {
        val type = state.getString(STATE_ICON_TYPE)
        val data = state.getString(STATE_ICON_DATA)
        val icon =
            if (type != null && data != null) {
                TeamFolderIcon(type, data, state.getString(STATE_ICON_COLOR), state.getString(STATE_ICON_SET))
            } else {
                null
            }
        return TeamIconChooserReturn(
            teamId = state.getLong(STATE_ICON_TEAM),
            folderId = state.getLong(STATE_ICON_FOLDER).takeIf { it != NO_FOLDER },
            from = state.getString(STATE_ICON_FROM) ?: From.LIST.name,
            icon = icon,
            keptPhoto = state.getString(STATE_ICON_KEPT_PHOTO),
            photo = BundleCompat.getParcelable(state, STATE_ICON_PHOTO, Uri::class.java),
            photoOut = state.getBoolean(STATE_ICON_PHOTO_OUT),
        )
    }

    /**
     * The dialog finishes: an icon chooser still to come back will not, and the copy of its photo is forgotten, as is
     * one kept only for the dialog's saved state (TeamDialogActivity.onDestroy; an open chooser's copy goes as it
     * closes).
     */
    fun dialogFinishing() {
        iconReturns.finishing()
    }

    /**
     * The dialog is destroyed, finishing or to be made again (TeamDialogActivity.onDestroy): the copies it held are
     * left to their time, the one its saved state names brought up to now for the dialog made again
     * (TeamIconChooserReturns.destroyed).
     */
    fun dialogDestroyed() {
        iconReturns.destroyed()
    }

    /**
     * The dialog resumed (TeamDialogActivity.onResume): Android has dropped its saved state, so a copy kept only for
     * that state goes (TeamIconChooserReturns.resumed).
     */
    fun dialogResumed() {
        iconReturns.resumed()
    }

    /**
     * The photo picker answered a dialog made again since it was opened, with no chooser open to take the photo: it is
     * held for the chooser coming back (TeamIconChooserReturns), or dropped when none is.
     */
    fun photoReturned(photo: Uri?) {
        iconReturns.photoReturned(photo)
    }

    // TeamFoldersPane.kt: the folders read in the dialog made again open the chooser that was open, over its folder's
    // settings, with the icon picked in it, or the copy of its photo, which it reads back, and the photo still to be
    // read for it; a photo still to come goes to it too. A chooser that can't open while that folder's icon is still
    // being saved lets its copy go (TeamIconChooserReturns.release).
    private fun reopenIconChooser(listing: TeamFolderListing) {
        val team = activity.team ?: return
        val reopen = iconReturns.foldersRead(team.id, team.status, listing) ?: return
        val folder = reopen.folder
        closePanels()
        newFolderOpen = false
        subfolderOpen = false
        gone = null
        val from = From.entries.firstOrNull { it.name == reopen.from } ?: From.LIST
        view = FolderView(folder.id, from, folder.title)
        val chooser = openIconChooser(folder, reopen.icon, reopen.keptPhoto)
        if (chooser == null) {
            reopen.keptPhoto?.let { iconReturns.release(it) }
            return
        }
        reopen.photo?.let { chooser.photoPicked(it) }
        if (reopen.photoStillOut) activity.awaitIconPhoto(chooser)
    }

    // TeamFoldersPane.kt: the folder is found again by id, since the folders may have been read again while the
    // chooser was open; one that is gone by then is left alone.
    private fun saveIcon(
        folderId: Long?,
        choice: TeamFolderIconChoice,
    ) {
        val team = activity.team ?: return
        val folder = TeamFolderRules.listedFolder(listing, folderId) ?: return
        folderAct(
            iconKey(folder),
            TeamRequests.folderIcon(team.id, folder.requestId, choice),
            shows = TeamFolderIconRules.shown(choice)?.toCustomIcon(),
        )
    }

    // TeamFoldersPane.kt: what is one for the whole team on a site in this folder, whoever does it, for every teammate
    // who opens its settings (reader_team.js make_folder_reading_group). It follows the read mode shown, a switch
    // still out included, and changes nothing.
    private fun renderReading(
        content: LinearLayout,
        folder: TeamListedFolder,
    ) {
        val one = TeamFolderRules.oneForTheTeam(folder, shown("read_mode:${key(folder)}", folder.readMode))
        val group = views.group(content, string(R.string.team_folder_reading))
        val row = views.row(group, string(R.string.team_folder_one_for_the_team), string(R.string.team_folder_one_for_the_team_hint))
        val items =
            ChipGroup(activity).apply { chipSpacingVertical = dp(2) }
        one.items.forEach { item ->
            items.addView(
                Chip(activity).apply {
                    text = string(item)
                    isClickable = false
                    isCheckable = false
                    isFocusable = false
                    // TeamFoldersPane.kt: a word in a list, not a control, so it needs no touch target around it.
                    setEnsureMinTouchTargetSize(false)
                    chipMinHeight = dp(28).toFloat()
                    setTextColor(views.colors.textPrimary)
                    chipBackgroundColor = ColorStateList.valueOf(views.colors.inputBackground)
                    chipStrokeColor = ColorStateList.valueOf(views.colors.cardBorder)
                    chipStrokeWidth = dp(1).toFloat()
                },
            )
        }
        row.addView(items)
        val example = views.fill(views.sentence(one.example), 13f, views.colors.textSecondary)
        row.addView(
            views.line(views.glyph(R.drawable.ic_team_people, views.colors.accent, 16), example).apply { setPadding(0, dp(4), 0, 0) },
        )
    }

    // TeamFoldersPane.kt: the folder a folder sits in. It can't go into itself or a folder inside it, so those aren't
    // offered.
    private fun renderParent(
        group: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        val key = "folder_parent:${key(folder)}"
        val parentId = shown(key, folder.parentId)
        val parent = TeamFolderRules.listedFolder(listing, parentId)
        val row = views.row(group, string(R.string.team_folder_parent), string(R.string.team_folder_parent_hint))
        val moving = key in busy
        views.buttons(
            row,
            views.picker(if (moving) string(R.string.team_folder_moving) else parent?.title.orEmpty(), enabled = !moving) {
                val choices = TeamFolderRules.parentChoices(listing, folder)
                val labels = choices.map { " ".repeat(TeamFolderRules.depth(it)) + it.title }.toTypedArray()
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_folder_parent)
                    .setSingleChoiceItems(labels, choices.indexOfFirst { it.id == parentId }) { dialog, which ->
                        dialog.dismiss()
                        moveFolder(folder, choices[which])
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            },
        )
        errors[key]?.let { row.addView(views.error(it)) }
    }

    private fun renderSubfolder(
        group: LinearLayout,
        folder: TeamListedFolder,
    ) {
        val draftKey = "new_subfolder:${key(folder)}"
        val row = views.row(group, null)
        if (subfolderOpen) {
            row.addView(views.text(views.bolded(R.string.team_folder_new_inside, folder.title to true), 15f))
            renderNewFolderForm(row, draftKey, folder.requestId)
        } else {
            row.addView(
                views.link(views.bolded(R.string.team_folder_new_inside, folder.title to true)) {
                    subfolderOpen = true
                    errors.remove(draftKey)
                    activity.render()
                },
            )
        }
    }

    private fun renderAudience(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_gets))
        val key = "audience:${key(folder)}"
        if (controls.root) {
            val row = views.row(group, string(R.string.team_folder_gets_everyone_team))
            row.addView(views.secondary(string(R.string.team_folder_gets_root_hint)))
            return
        }
        if (!controls.audience) {
            val effective = folder.effectiveAudience
            if (effective == null) {
                views.row(group, string(R.string.team_folder_gets_everyone_team))
            } else {
                val row = views.row(group, null)
                val faces = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
                TeamFaces.bind(faces, effective.mapNotNull { teamMember(listing, it) }, 18, activity.dark, activity.iconLoader)
                row.addView(views.line(faces, views.fill(views.names(TeamFolderRules.names(listing, effective)), 14f, bold = true)))
            }
            return
        }
        val row = views.row(group, null, string(R.string.team_folder_gets_hint))
        val audience = shown(key, folder.audience)
        val saving = key in busy
        views.optionCard(
            row,
            string(R.string.team_folder_gets_whole),
            string(R.string.team_folder_gets_whole_tip),
            audience == null,
            !saving,
        ) {
            chooseAudience(folder, everyone = true)
        }
        views.optionCard(
            row,
            string(R.string.team_folder_gets_chosen),
            string(R.string.team_folder_gets_chosen_tip),
            audience != null,
            !saving,
        ) {
            chooseAudience(folder, everyone = false)
        }
        // TeamFoldersPane.kt: a folder inside one shared with chosen teammates goes to those of them it is given to,
        // never further.
        val parent = TeamFolderRules.listedFolder(listing, folder.parentId)
        val parentAudience = if (folder.parentId == null) null else TeamFolderRules.effectiveAudience(listing, folder.parentId)
        if (parent != null && parentAudience != null) {
            row.addView(
                views
                    .secondary(
                        views.bolded(R.string.team_folder_gets_narrowed, parent.title to true),
                    ).apply { setPadding(0, dp(6), 0, 0) },
            )
        }
        if (audience != null) {
            val items =
                listing.members.map { member ->
                    val owner = member.role == TeamDialogRules.ROLE_OWNER
                    val leftOut = !owner && !TeamFolderRules.sees(parentAudience, member.userId)
                    val note =
                        when {
                            owner -> string(R.string.team_role_owner)
                            leftOut -> string(R.string.team_folder_chip_not_in, parent?.title.orEmpty())
                            else -> null
                        }
                    TeamSheetViews.ChipItem(
                        label = member.username,
                        checked = owner || (!leftOut && member.userId in audience),
                        enabled = !owner && !leftOut && !saving,
                        face = member.username,
                        note = note,
                    ) { toggleAudiencePerson(folder, member.userId) }
                }
            views.chips(row, items, activity.dark)
        }
        val ask = audienceAsk
        if (confirming == key && ask != null && ask.folderId == folder.id) {
            val question = ask.question.map { views.sentence(it) }.reduce { a, b -> android.text.TextUtils.concat(a, " ", b) }
            views.confirm(
                row,
                question,
                string(R.string.team_folder_save_anyway),
                busy = saving,
                error = null,
                destructive = true,
                onAction = { saveAudience(folder, ask.audience) },
                onCancel = {
                    confirming = null
                    audienceAsk = null
                    activity.render()
                },
            )
        } else {
            errors[key]?.let { row.addView(views.error(it)) }
        }
    }

    // TeamFoldersPane.kt: how a folder is read: three cards for whoever may edit it, and in words for anyone else. A
    // switch changes what everyone who gets it reads, so it is asked about in place first. While the switch is out the
    // picked card says so and no card takes a second pick. Under them, the sites some of the people read in a more
    // shared mode because another folder holds them too.
    private fun renderReadMode(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_read))
        val key = "read_mode:${key(folder)}"
        val mode = shown(key, folder.readMode)
        val switching = key in busy
        if (controls.editable) {
            val row = views.row(group, null, string(TeamFolderRules.readModeMeaning(mode)))
            TeamFolderRules.READ_MODES.reversed().forEach { each ->
                views.optionCard(
                    row,
                    string(TeamFolderRules.readModeName(each)),
                    string(TeamFolderRules.readModeTip(each)),
                    checked = each == mode,
                    enabled = !switching,
                    busy = if (switching && each == mode) string(R.string.team_folder_switching) else null,
                ) { chooseReadMode(folder, controls, each) }
            }
            val change = readModeChange
            if (confirming == key && change != null && change.folderId == folder.id) {
                val question =
                    TeamFolderRules.readModeQuestion(
                        folder.readMode,
                        change.mode,
                        folder.title,
                        TeamFolderRules.folderPeople(listing, folder),
                    )
                views.confirm(
                    row,
                    views.sentence(question),
                    string(R.string.team_folder_switch),
                    busy = false,
                    error = null,
                    destructive = false,
                    onAction = { saveReadMode(folder, change.mode) },
                    onCancel = {
                        confirming = null
                        readModeChange = null
                        activity.render()
                    },
                )
            } else {
                errors[key]?.let { row.addView(views.error(it)) }
            }
            renderMoreShared(row, listing, folder)
        } else {
            val row = views.row(group, string(TeamFolderRules.readModeName(mode)))
            row.addView(views.secondary(string(TeamFolderRules.readModeMeaning(mode))))
            renderMoreShared(row, listing, folder)
        }
    }

    private fun renderMoreShared(
        row: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        for (note in TeamFolderRules.moreSharedSites(listing, folder)) {
            val text = views.fill(views.sentence(TeamFolderRules.moreSharedSentence(note)), 13f, views.colors.textSecondary)
            row.addView(
                views.line(views.glyph(R.drawable.ic_team_people, views.colors.accent, 16), text).apply { setPadding(0, dp(8), 0, 0) },
            )
        }
    }

    // TeamFoldersPane.kt: assignees come from the teammates who get the folder, and their faces show on it in the feed
    // list. Each pick sends the folder's whole list.
    private fun renderAssignees(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_assigned))
        group.tag = TAG_ASSIGNED
        val key = "assignees:${key(folder)}"
        if (!controls.assignees) {
            val row = views.row(group, string(R.string.team_folder_assigned_to))
            if (folder.assignees.isEmpty()) {
                row.addView(views.secondary(string(R.string.team_folder_assigned_nobody)))
            } else {
                val faces = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
                TeamFaces.bind(faces, folder.assignees.mapNotNull { teamMember(listing, it) }, 18, activity.dark, activity.iconLoader)
                row.addView(views.line(faces, views.fill(views.names(TeamFolderRules.names(listing, folder.assignees)), 14f, bold = true)))
            }
            return
        }
        val row = views.row(group, string(R.string.team_folder_assigned_to), string(R.string.team_folder_assigned_hint))
        val assignees = shown(key, folder.assignees)
        val saving = key in busy
        val items =
            listing.members.filter { TeamFolderRules.sees(folder.effectiveAudience, it.userId) }.map { member ->
                TeamSheetViews.ChipItem(member.username, member.userId in assignees, !saving, face = member.username) {
                    toggleAssignee(folder, member.userId)
                }
            }
        views.chips(row, items, activity.dark)
        errors[key]?.let { row.addView(views.error(it)) }
    }

    private fun renderSites(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_sites))
        val count = folder.sites.size
        val hint =
            if (controls.sites) {
                activity.resources.getQuantityString(R.plurals.team_folder_sites_hint_editor, count, count)
            } else {
                activity.resources.getQuantityString(R.plurals.team_folders_sites, count, count)
            }
        val header = views.row(group, null, hint)
        if (count == 0) {
            header.addView(
                views.secondary(string(if (controls.sites) R.string.team_folder_sites_empty_editor else R.string.team_folder_sites_empty)),
            )
        }
        folder.sites.forEach { siteRow(group, listing, folder, it, controls) }
        if (!controls.sites) return
        val key = "add_site:${key(folder)}"
        val adding = key in busy
        val add = views.row(group, string(R.string.team_folder_site_add))
        add.addView(
            draftInput(key, drafts[key].orEmpty(), R.string.team_folder_site_add_hint).apply {
                isEnabled = !adding
                inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
                imeOptions = EditorInfo.IME_ACTION_DONE
                setOnEditorActionListener { _, action, _ ->
                    if (action == EditorInfo.IME_ACTION_DONE) addSite(folder)
                    action == EditorInfo.IME_ACTION_DONE
                }
            },
        )
        views.buttons(
            add,
            views.button(
                string(if (adding) R.string.team_folder_site_adding else R.string.team_folder_site_add),
                TeamSheetViews.Kind.MAIN,
                enabled = !adding,
            ) {
                addSite(folder)
            },
        )
        errors[key]?.let { add.addView(views.error(it)) }
    }

    // TeamFoldersPane.kt: one of a folder's sites, by the team's name for it, with whether it is muted for the team
    // and by whom, the other team folders it is in, and how often it posts. Editors move it or take it out in place.
    private fun siteRow(
        group: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        site: TeamListedSite,
        controls: TeamFolderRules.Controls,
    ) {
        val siteKey = "site:${key(folder)}:${site.feedId}"
        val others = site.alsoIn.mapNotNull { TeamFolderRules.listedFolder(listing, it) }
        val row = views.row(group, null)
        val favicon =
            ImageView(activity).apply {
                layoutParams = LinearLayout.LayoutParams(dp(18), dp(18))
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }
        // TeamFoldersPane.kt: the icon's size is given, since the view isn't laid out yet and the loader would size it to 0.
        activity.iconLoader.displayImage(APIConstants.buildUrl(APIConstants.PATH_FEED_FAVICON_URL) + site.feedId, favicon, dp(18), false)
        val texts = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        texts.addView(views.text(site.title, 14f, bold = true))
        if (site.muted) {
            texts.addView(
                views.secondary(
                    site.mutedBy?.let { string(R.string.team_muted_by, it) } ?: string(R.string.team_folder_site_muted),
                ),
            )
        }
        if (others.isNotEmpty()) {
            texts.addView(
                views.secondary(string(R.string.team_folder_site_also_in, views.names(others.map { it.title }))),
            )
        }
        TeamFolderRules.siteFrequency(site)?.let { texts.addView(views.secondary(views.sentence(it))) }
        row.tag = "$TAG_SITE${site.feedId}"
        row.addView(
            views.line(
                favicon,
                texts.apply { layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f) },
                siteBell(site),
            ),
        )
        if (!controls.sites) return
        val working = siteKey in busy
        if (confirming == "remove:$siteKey") {
            val detail =
                if (others.isNotEmpty()) {
                    string(
                        R.string.team_folder_site_stays,
                        views.names(
                            others.map {
                                it.title
                            },
                        ),
                    )
                } else {
                    string(R.string.team_folder_site_leaves)
                }
            val question =
                android.text.TextUtils.concat(
                    views.bolded(
                        R.string.team_folder_site_remove_question,
                        site.title to true,
                        folder.title to true,
                    ),
                    "\n",
                    detail,
                )
            views.confirm(
                row,
                question,
                string(if (working) R.string.team_working else R.string.team_menu_remove),
                busy = working,
                error = errors[siteKey],
                onAction = { removeSite(folder, site) },
                onCancel = {
                    confirming = null
                    errors.remove(siteKey)
                    activity.render()
                },
            )
            return
        }
        if (sitePanel == siteKey) {
            renderSiteMove(row, listing, folder, site, siteKey)
            return
        }
        row.addView(
            views
                .line(
                    views.action(
                        string(R.string.team_folder_site_move),
                        string(R.string.team_folder_site_move_label, site.title),
                        !working,
                    ) {
                        sitePanel = siteKey
                        siteMoveTo = null
                        errors.remove(siteKey)
                        activity.render()
                    },
                    views.action(
                        string(R.string.team_menu_remove),
                        string(R.string.team_folder_site_remove_label, site.title, folder.title),
                        !working,
                    ) {
                        confirming = "remove:$siteKey"
                        errors.remove(siteKey)
                        activity.render()
                    },
                ).apply { setPaddingRelative(dp(26), 0, 0, 0) },
        )
        errors[siteKey]?.let { row.addView(views.error(it)) }
    }

    // TeamFoldersPane.kt: a site row's bell opens the site's own notifications, with a few words when it has a rule of
    // its own. Everyone who gets the folder has it, whatever else they may change.
    private fun siteBell(site: TeamListedSite): View {
        val mark = TeamRuleEditor.siteMark(activity.ruleEditor.savedRule(TeamRuleEditor.Place(0, site.feedId, site.title)))
        val pieces = listOfNotNull(views.glyph(R.drawable.nb_menu_notifications, views.colors.accent, 18), mark?.let { views.word(string(it), 12f, views.colors.accent, bold = true) })
        return views.line(*pieces.toTypedArray()).apply {
            isClickable = true
            isFocusable = true
            background = selectable()
            setPadding(dp(8), dp(6), dp(4), dp(6))
            contentDescription = listOfNotNull(string(R.string.team_rule_bell_label, site.title), mark?.let(::string)).joinToString(". ")
            setOnClickListener { openSite(site.feedId) }
        }
    }

    // TeamFoldersPane.kt: a site's own notifications inside a folder: the way back to the list and to the folder's
    // settings, the site, then its Notifications group. Back steps to the folder's settings.
    private fun renderSiteLevel(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        site: TeamListedSite,
    ) {
        val toList =
            views.line(
                views.glyph(R.drawable.ic_chevron_left, views.colors.accent, 18),
                views.word(string(R.string.team_tab_folders), 15f, views.colors.accent, bold = true),
            ).apply {
                isClickable = true
                isFocusable = true
                background = selectable()
                setPadding(0, dp(4), dp(4), dp(4))
                contentDescription = string(R.string.team_folder_back_label)
                setOnClickListener {
                    view?.siteId = null
                    showList()
                }
            }
        val toFolder =
            views.word("›  ${folder.title}", 15f, views.colors.accent, bold = true).apply {
                isClickable = true
                isFocusable = true
                background = selectable()
                setPadding(dp(4), dp(4), dp(8), dp(4))
                contentDescription = string(R.string.team_rule_back_to_folder, folder.title)
                setOnClickListener { backFromSite() }
            }
        val bar = views.line(toList, toFolder)
        if (view?.fromNotifications == true) {
            bar.addView(View(activity), LinearLayout.LayoutParams(0, 1, 1f))
            bar.addView(views.link(string(R.string.team_rule_back_to_notifications)) { backToNotifications() })
        }
        content.addView(bar)
        val favicon =
            ImageView(activity).apply {
                layoutParams = LinearLayout.LayoutParams(dp(22), dp(22))
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }
        activity.iconLoader.displayImage(APIConstants.buildUrl(APIConstants.PATH_FEED_FAVICON_URL) + site.feedId, favicon, dp(22), false)
        content.addView(views.line(favicon, views.fill(site.title, 20f, bold = true)).apply { setPadding(0, dp(8), 0, 0) })
        content.addView(views.secondary(string(R.string.team_folder_in, folder.title)))
        folder.id?.let { activity.ruleViews.render(content, listing, folder, TeamRuleEditor.Place(it, site.feedId, site.title)) }
    }

    // TeamFoldersPane.kt: a site moves to one other team folder, picked here, then Move.
    private fun renderSiteMove(
        row: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        site: TeamListedSite,
        siteKey: String,
    ) {
        val choices = TeamFolderRules.siteMoveChoices(listing, folder)
        val target = choices.firstOrNull { it.id == siteMoveTo } ?: choices.firstOrNull() ?: return
        val moving = siteKey in busy
        val panel =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(views.colors.inputBackground, views.colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        panel.addView(views.text(views.bolded(R.string.team_folder_site_move_to, site.title to true)))
        val radios = android.widget.RadioGroup(activity)
        choices.forEach { choice ->
            radios.addView(
                android.widget.RadioButton(activity).apply {
                    id = View.generateViewId()
                    text = " ".repeat(TeamFolderRules.depth(choice)) + choice.title
                    setTextColor(views.colors.textPrimary)
                    isChecked = choice.id == target.id
                    isEnabled = !moving
                    setOnClickListener { siteMoveTo = choice.id }
                },
            )
        }
        panel.addView(radios)
        views.buttons(
            panel,
            views.button(
                string(if (moving) R.string.team_folder_moving else R.string.team_folder_site_move),
                TeamSheetViews.Kind.MAIN,
                enabled = !moving,
            ) {
                val to = choices.firstOrNull { it.id == siteMoveTo } ?: target
                moveSite(folder, site, to)
            },
            views.button(string(R.string.team_cancel), enabled = !moving) {
                sitePanel = null
                errors.remove(siteKey)
                activity.render()
            },
        )
        errors[siteKey]?.let { panel.addView(views.error(it)) }
        row.addView(
            panel,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(6)
            },
        )
    }

    // TeamFoldersPane.kt: deleting a folder takes the folders inside it and its sites with it, apart from sites another
    // team folder also holds, which is said before it is sent.
    private fun renderDelete(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
    ) {
        val group = views.group(content, string(R.string.team_folder_group_delete))
        val key = "folder_delete:${key(folder)}"
        val row = views.row(group, string(R.string.team_folder_delete_row), string(R.string.team_folder_delete_hint))
        if (confirming == key) {
            val effects = TeamFolderRules.deleteEffects(listing, folder.id)
            val detail =
                TeamFolderRules.deleteSentences(effects).map { views.sentence(it) }.reduce {
                    a,
                    b,
                    ->
                    android.text.TextUtils.concat(a, " ", b)
                }
            val question =
                android.text.TextUtils.concat(
                    views.bolded(R.string.team_folder_delete_question, folder.title to true),
                    "\n",
                    detail,
                )
            views.confirm(
                row,
                question,
                string(if (key in busy) R.string.team_working else R.string.team_folder_delete_button),
                busy = key in busy,
                error = errors[key],
                onAction = { deleteFolder(folder) },
                onCancel = {
                    confirming = null
                    errors.remove(key)
                    activity.render()
                },
            )
            return
        }
        views.buttons(
            row,
            views.button(string(R.string.team_folder_delete_button), TeamSheetViews.Kind.DESTRUCTIVE) {
                confirming = key
                errors.remove(key)
                activity.render()
            },
        )
        errors[key]?.let { row.addView(views.error(it)) }
    }

    // ===== Drawing: Coverage =====

    fun renderCoverage(content: LinearLayout) {
        TeamCoverageViews(activity, this).render(content)
    }

    /** Assign chips' and pickers' state for TeamCoverageViews.kt: whether a folder's assignees change is out. */
    fun assigning(folderId: Long?): Boolean = "assignees:${key(folderId)}" in busy

    fun shownAssignees(folder: CoverageFolder): List<Long> = shown("assignees:${key(folder.id)}", folder.assignees)

    fun assignRefusal(folderId: Long?): String? = errors["assignees:${key(folderId)}"]

    companion object {
        private const val TAG_ASSIGNED = "team_folder_assigned"

        // TeamFoldersPane.kt: a site's row in a folder's settings, followed by its feed id, for stepping back to it.
        private const val TAG_SITE = "team_folder_site:"

        // TeamFoldersPane.kt: a folder's name starts with a capital, and the rest is typed as meant ("Zz piece 4").
        private const val FOLDER_NAME_INPUT = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES

        // TeamFoldersPane.kt: an open icon chooser in the dialog's saved state (saveIconChooser), its folder -1 for the
        // top level folder while it has no id.
        private const val STATE_ICON_TEAM = "team_icon_team"
        private const val STATE_ICON_FOLDER = "team_icon_folder"
        private const val STATE_ICON_FROM = "team_icon_from"
        private const val STATE_ICON_PHOTO_OUT = "team_icon_photo_out"
        private const val STATE_ICON_PHOTO = "team_icon_photo"
        private const val STATE_ICON_KEPT_PHOTO = "team_icon_kept_photo"
        private const val STATE_ICON_TYPE = "team_icon_type"
        private const val STATE_ICON_DATA = "team_icon_data"
        private const val STATE_ICON_COLOR = "team_icon_color"
        private const val STATE_ICON_SET = "team_icon_set"
        private const val NO_FOLDER = -1L
    }
}
