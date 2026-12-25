package com.newsblur.team

import android.app.DownloadManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Typeface
import android.os.Environment
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.core.net.toUri
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * TeamSourcesViews.kt: Step 21 (Sources, Section 15) Android UI tab inside TeamDialogActivity.kt.
 * Renders six themed cards (Light, Sepia/Sapia, Dark, Black via AiClassifierPalette.Colors,
 * TeamSheetViews, and TeamAlertsViews.themedSwitch — zero raw hex colors):
 *  1. Team Library & Flat-Team Suggestions (search, privacy notice, one-click Add to folder,
 *     Submit dialog, Suggestions queue with Suggest / Approve & add / Dismiss)
 *  2. Team Newsletter Addresses (default + per-folder addresses, Copy email, Rotate confirmation,
 *     Edit / Add / Remove folder address)
 *  3. Page Change Watchers & Shared Web Feeds (watcher list + Add/Edit dialog + Check now + Delete
 *     + Shared Web Feeds list with share-to-folder)
 *  4. Starter Folders & Folder Suggestions (5 curated starter packs with Install dialog + folder
 *     picker with tailored one-click Add suggestions)
 *  5. Google Alerts & OPML Import/Export (Google Alerts bulk import dialog, OPML XML import dialog,
 *     Download team or folder OPML action)
 *  6. Reddit/YouTube/Podcasts & Transcript Search (media source quick adder with live kind label +
 *     team transcript search bar with folder/media filter, save transcript dialog, and timestamped results)
 */
class TeamSourcesViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private var loadJob: Job? = null
    private var libraryJob: Job? = null
    private var folderSuggestionsJob: Job? = null
    private var transcriptJob: Job? = null
    private var loading = false

    // Loaded server state.
    var libraryData: TeamLibraryData? = null
        private set
    var suggestions: List<TeamSiteSuggestion>? = null
        private set
    var newsletterAddresses: List<TeamNewsletterAddress>? = null
        private set
    var watchers: List<TeamPageWatcher>? = null
        private set
    var webfeeds: List<TeamSharedWebFeed>? = null
        private set
    var starterPacks: List<TeamStarterPack>? = null
        private set
    var folderSuggestions: TeamFolderSuggestionsPayload? = null
        private set
    var transcriptResults: List<TeamStoryTranscript>? = null
        private set

    // Card 1: Library & Suggestions state.
    private var libraryQueryDraft = ""
    private var libraryCategoryFilter = ""
    private var suggestionStatusFilter = TeamSourceRules.STATUS_ALL
    private var libraryBusy = false
    private var libraryError: String? = null

    // Card 2: Newsletter addresses state.
    private var newslettersBusy = false
    private var newslettersError: String? = null

    // Card 3: Watchers & Shared Web Feeds state.
    private var watchersBusy = false
    private var checkingWatcherId: Long? = null
    private var watchersError: String? = null

    // Card 4: Starter folders & Folder suggestions state.
    private var startersBusySlug: String? = null
    private var selectedSuggestionFolderId: Long? = null
    private var folderSuggestionsLoading = false
    private var folderSuggestionsBusy = false
    private var startersError: String? = null

    // Card 5: Google Alerts & OPML state.
    private var importsBusy = false
    private var opmlExportFolderId: Long? = null
    private var lastImportSummary: String? = null
    private var importsError: String? = null

    // Card 6: Media source quick adder & Transcript search state.
    private var mediaUrlDraft = ""
    private var mediaTitleDraft = ""
    private var mediaFolderId: Long? = null
    private var mediaBusy = false
    private var mediaError: String? = null

    private var transcriptQueryDraft = ""
    private var transcriptMediaKindFilter = ""
    private var transcriptFolderId: Long? = null
    private var transcriptLoading = false
    private var transcriptHasSearched = false
    private var transcriptError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String = activity.resources.getQuantityString(id, quantity, *args)

    private fun isTeamActive(): Boolean = activity.team?.isActive == true

    private fun teamFolders(): List<TeamListedFolder> = activity.folderListing()?.folders.orEmpty()

    private fun folderDisplayName(folderId: Long?): String {
        if (folderId == null) return string(R.string.team_sources_top_folder)
        val folder = teamFolders().firstOrNull { it.id == folderId }
        if (folder != null) {
            return if (folder.root) {
                string(R.string.team_sources_top_folder)
            } else {
                folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
            }
        }
        return activity.folderTitle(folderId) ?: string(R.string.team_sources_top_folder)
    }

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        libraryJob?.cancel()
        libraryJob = null
        folderSuggestionsJob?.cancel()
        folderSuggestionsJob = null
        transcriptJob?.cancel()
        transcriptJob = null
        loading = false
        libraryData = null
        suggestions = null
        newsletterAddresses = null
        watchers = null
        webfeeds = null
        starterPacks = null
        folderSuggestions = null
        transcriptResults = null
        libraryQueryDraft = ""
        libraryCategoryFilter = ""
        suggestionStatusFilter = TeamSourceRules.STATUS_ALL
        libraryBusy = false
        libraryError = null
        newslettersBusy = false
        newslettersError = null
        watchersBusy = false
        checkingWatcherId = null
        watchersError = null
        startersBusySlug = null
        selectedSuggestionFolderId = null
        folderSuggestionsLoading = false
        folderSuggestionsBusy = false
        startersError = null
        importsBusy = false
        opmlExportFolderId = null
        lastImportSummary = null
        importsError = null
        mediaUrlDraft = ""
        mediaTitleDraft = ""
        mediaFolderId = null
        mediaBusy = false
        mediaError = null
        transcriptQueryDraft = ""
        transcriptMediaKindFilter = ""
        transcriptFolderId = null
        transcriptLoading = false
        transcriptHasSearched = false
        transcriptError = null
    }

    /** Loads library + suggestions, newsletter addresses, watchers + web feeds, and starter packs in parallel. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadJob =
            activity.lifecycleScope.launch {
                val libraryDeferred =
                    async {
                        activity.send(
                            TeamSourceRequests.getLibrary(
                                teamId = teamId,
                                query = libraryQueryDraft,
                                category = libraryCategoryFilter,
                                status = TeamSourceRules.STATUS_ALL,
                            ),
                        )
                    }
                val newslettersDeferred = async { activity.send(TeamSourceRequests.listNewsletters(teamId)) }
                val watchersDeferred = async { activity.send(TeamSourceRequests.listWatchers(teamId)) }
                val startersDeferred = async { activity.send(TeamSourceRequests.listStarterFolders(teamId)) }

                val libraryAns = libraryDeferred.await()
                val newslettersAns = newslettersDeferred.await()
                val watchersAns = watchersDeferred.await()
                val startersAns = startersDeferred.await()
                loading = false
                if (activity.team?.id != teamId) return@launch

                if (libraryAns.ok) {
                    TeamLibraryPayload.from(libraryAns.body)?.let { payload ->
                        libraryData = payload.library
                        suggestions = payload.suggestions
                        libraryError = null
                    }
                }
                if (newslettersAns.ok) {
                    newsletterAddresses = TeamNewsletterAddress.listFrom(newslettersAns.body)
                    newslettersError = null
                }
                if (watchersAns.ok) {
                    TeamWatchersPayload.from(watchersAns.body)?.let { payload ->
                        watchers = payload.watchers
                        webfeeds = payload.webfeeds
                        watchersError = null
                    }
                }
                if (startersAns.ok) {
                    starterPacks = TeamStarterPack.listFrom(startersAns.body)
                    startersError = null
                }
                maybeLoadInitialFolderSuggestions()
                activity.render()
            }
    }

    private fun maybeLoadInitialFolderSuggestions() {
        if (folderSuggestions != null || folderSuggestionsLoading) return
        val folders = teamFolders().filter { it.id != null }
        val target = selectedSuggestionFolderId ?: folders.firstOrNull { !it.root }?.id ?: folders.firstOrNull()?.id
        if (target != null) {
            selectedSuggestionFolderId = target
            loadFolderSuggestions(target)
        }
    }

    fun render(content: LinearLayout) {
        maybeLoadInitialFolderSuggestions()
        renderLibraryAndSuggestionsCard(content)
        renderNewslettersCard(content)
        renderWatchersAndWebFeedsCard(content)
        renderStarterFoldersCard(content)
        renderImportsCard(content)
        renderMediaAndTranscriptsCard(content)
    }

    // ===== 1. Team Library & Flat-Team Suggestions =====

    private fun renderLibraryAndSuggestionsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_library_group))
        views.notice(
            group,
            string(R.string.team_sources_library_privacy_title),
            string(R.string.team_sources_library_privacy_body),
            warning = false,
        )

        val editable = isTeamActive()
        val searchRow = views.row(group, null)
        val searchInput =
            views.input(libraryQueryDraft, R.string.team_sources_library_search_hint) { typed ->
                libraryQueryDraft = typed
            }.apply {
                tag = "sources_library_search"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = !libraryBusy
            }
        searchRow.addView(searchInput)

        val searchButtons = mutableListOf<View>()
        searchButtons +=
            views.button(string(R.string.team_sources_library_search_button), TeamSheetViews.Kind.MAIN, enabled = !libraryBusy) {
                reloadLibrary()
            }
        if (libraryQueryDraft.isNotBlank() || libraryCategoryFilter.isNotBlank()) {
            searchButtons +=
                views.button(string(R.string.team_sources_library_clear_button), enabled = !libraryBusy) {
                    libraryQueryDraft = ""
                    libraryCategoryFilter = ""
                    reloadLibrary()
                }
        }
        views.buttons(searchRow, *searchButtons.toTypedArray())

        val categories = libraryData?.categories.orEmpty()
        if (categories.isNotEmpty()) {
            val catChips = mutableListOf<TeamSheetViews.ChipItem>()
            catChips +=
                TeamSheetViews.ChipItem(string(R.string.team_sources_all_categories), libraryCategoryFilter.isEmpty(), !libraryBusy) { checked ->
                    if (checked && libraryCategoryFilter.isNotEmpty()) {
                        libraryCategoryFilter = ""
                        reloadLibrary()
                    }
                }
            categories.forEach { cat ->
                catChips +=
                    TeamSheetViews.ChipItem(cat, libraryCategoryFilter.equals(cat, ignoreCase = true), !libraryBusy) { checked ->
                        if (checked && !libraryCategoryFilter.equals(cat, ignoreCase = true)) {
                            libraryCategoryFilter = cat
                            reloadLibrary()
                        }
                    }
            }
            views.chips(searchRow, catChips, activity.dark, single = true)
        }

        val items = libraryData?.items
        when {
            items == null && loading -> {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            items.isNullOrEmpty() -> {
                val emptyMsg =
                    if (libraryQueryDraft.isNotBlank() || libraryCategoryFilter.isNotBlank()) {
                        string(R.string.team_sources_library_no_matches)
                    } else {
                        string(R.string.team_sources_library_empty)
                    }
                views.row(group, null).addView(views.secondary(emptyMsg))
            }
            else -> {
                for (item in items) {
                    val row = views.row(group, null)
                    val headerPieces =
                        mutableListOf<View>(
                            views.fill(item.title, 15f, bold = true),
                            sourceKindBadge(item.sourceKind),
                        )
                    if (item.category.isNotBlank()) {
                        headerPieces += badge(item.category, colors.neutralBackground, colors.cardBorder, colors.neutralText)
                    }
                    row.addView(views.line(*headerPieces.toTypedArray()))
                    if (item.description.isNotBlank()) {
                        row.addView(views.text(item.description, 13f, colors.textPrimary).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    row.addView(views.secondary(item.feedAddress).apply { setPadding(0, dp(2), 0, 0) })
                    val metaParts = mutableListOf<String>()
                    if (item.inTeamFolders.isNotEmpty()) {
                        metaParts +=
                            string(
                                R.string.team_sources_in_folders,
                                item.inTeamFolders.joinToString(", ") { it.title },
                            )
                    }
                    item.submittedBy?.let { metaParts += string(R.string.team_sources_submitted_by, it) }
                    if (metaParts.isNotEmpty()) {
                        row.addView(views.secondary(metaParts.joinToString(" · ")).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (editable) {
                        val rowButtons = mutableListOf<View>()
                        rowButtons +=
                            views.button(
                                string(R.string.team_sources_library_add_to_folder),
                                TeamSheetViews.Kind.MAIN,
                                enabled = !libraryBusy,
                            ) {
                                pickTeamFolderDialog(includeAll = false, currentFolderId = null) { chosenFolderId ->
                                    addLibraryItemToFolder(item, chosenFolderId)
                                }
                            }
                        if (item.canRemove && item.entryId != null) {
                            rowButtons +=
                                views.button(string(R.string.team_remove), enabled = !libraryBusy) {
                                    confirmRemoveLibraryItem(item)
                                }
                        }
                        views.buttons(row, *rowButtons.toTypedArray())
                    }
                }
            }
        }

        if (editable) {
            val libFoot = views.row(group, null)
            views.buttons(
                libFoot,
                views.button(string(R.string.team_sources_library_submit_button), TeamSheetViews.Kind.MAIN, enabled = !libraryBusy) {
                    showSubmitLibraryDialog()
                },
                views.button(string(R.string.team_sources_suggestions_suggest_button), enabled = !libraryBusy) {
                    showSuggestSiteDialog()
                },
            )
        }

        // Flat-team Suggestions subsection.
        val suggHeader =
            views.row(
                group,
                string(R.string.team_sources_suggestions_heading),
                string(R.string.team_sources_suggestions_hint),
            )
        val statusOptions =
            listOf(
                TeamSourceRules.STATUS_ALL to R.string.team_sources_suggestions_status_all,
                TeamSourceRules.STATUS_PENDING to R.string.team_sources_suggestions_status_pending,
                TeamSourceRules.STATUS_APPROVED to R.string.team_sources_suggestions_status_approved,
                TeamSourceRules.STATUS_DISMISSED to R.string.team_sources_suggestions_status_dismissed,
            )
        views.chips(
            suggHeader,
            statusOptions.map { (statusKey, labelRes) ->
                TeamSheetViews.ChipItem(string(labelRes), suggestionStatusFilter == statusKey, true) { checked ->
                    if (checked && suggestionStatusFilter != statusKey) {
                        suggestionStatusFilter = statusKey
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        val visibleSuggestions =
            suggestions.orEmpty().filter { s ->
                suggestionStatusFilter == TeamSourceRules.STATUS_ALL || s.status == suggestionStatusFilter
            }
        if (visibleSuggestions.isEmpty()) {
            suggHeader.addView(views.secondary(string(R.string.team_sources_suggestions_empty)).apply { setPadding(0, dp(4), 0, 0) })
        } else {
            for (sugg in visibleSuggestions) {
                val box = surfaceBox()
                val statusColors =
                    when (sugg.status) {
                        TeamSourceRules.STATUS_APPROVED -> Triple(colors.matchBackground, colors.matchBorder, colors.matchText)
                        TeamSourceRules.STATUS_DISMISSED -> Triple(colors.neutralBackground, colors.cardBorder, colors.neutralText)
                        else -> Triple(colors.warningBackground, colors.warningBorder, colors.warningText)
                    }
                box.addView(
                    views.line(
                        views.fill(sugg.title, 14f, bold = true),
                        badge(
                            string(TeamSourceRules.suggestionStatusLabelRes(sugg.status)),
                            statusColors.first,
                            statusColors.second,
                            statusColors.third,
                        ),
                        sourceKindBadge(sugg.sourceKind),
                    ),
                )
                box.addView(views.secondary(sugg.url).apply { setPadding(0, dp(2), 0, 0) })
                if (sugg.note.isNotBlank()) {
                    box.addView(views.text(sugg.note, 13f, colors.textPrimary).apply { setPadding(0, dp(3), 0, 0) })
                }
                val meta = mutableListOf<String>()
                sugg.suggestedBy?.let { meta += string(R.string.team_sources_suggestions_meta_by, it) }
                sugg.folderTitle?.let { meta += string(R.string.team_sources_suggestions_meta_folder, it) }
                sugg.resolvedBy?.let { meta += string(R.string.team_sources_suggestions_meta_resolved, it) }
                if (meta.isNotEmpty()) {
                    box.addView(views.secondary(meta.joinToString(" · ")).apply { setPadding(0, dp(2), 0, 0) })
                }
                if (sugg.isPending && editable) {
                    views.buttons(
                        box,
                        views.button(
                            string(R.string.team_sources_suggestions_approve),
                            TeamSheetViews.Kind.MAIN,
                            enabled = !libraryBusy,
                        ) {
                            pickTeamFolderDialog(includeAll = false, currentFolderId = sugg.folderId) { targetFolderId ->
                                resolveSuggestion(sugg.id, TeamSourceRules.DECISION_APPROVE, targetFolderId)
                            }
                        },
                        views.button(string(R.string.team_sources_suggestions_dismiss), enabled = !libraryBusy) {
                            resolveSuggestion(sugg.id, TeamSourceRules.DECISION_DISMISS, null)
                        },
                    )
                }
                suggHeader.addView(box, surfaceBoxParams())
            }
        }

        libraryError?.let { group.addView(views.error(it)) }
    }

    private fun reloadLibrary() {
        val teamId = activity.team?.id ?: return
        libraryJob?.cancel()
        libraryBusy = true
        libraryError = null
        activity.render()
        libraryJob =
            activity.lifecycleScope.launch {
                val answer =
                    activity.send(
                        TeamSourceRequests.getLibrary(
                            teamId = teamId,
                            query = libraryQueryDraft,
                            category = libraryCategoryFilter,
                            status = TeamSourceRules.STATUS_ALL,
                        ),
                    )
                libraryBusy = false
                if (activity.team?.id != teamId) return@launch
                if (answer.ok) {
                    TeamLibraryPayload.from(answer.body)?.let { payload ->
                        libraryData = payload.library
                        suggestions = payload.suggestions
                    }
                } else {
                    libraryError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun addLibraryItemToFolder(
        item: TeamLibraryItem,
        folderId: Long?,
    ) {
        val teamId = activity.team?.id ?: return
        libraryBusy = true
        libraryError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer =
                activity.send(
                    TeamSourceRequests.addLibrarySiteToFolder(
                        teamId = teamId,
                        folderId = folderId,
                        feedId = item.feedId,
                        feedAddress = item.feedAddress,
                        entryId = item.entryId,
                    ),
                )
            libraryBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                TeamLibraryData.fromBody(answer.body)?.let { libraryData = it }
                activity.showPill(string(R.string.team_sources_library_added_to_folder))
                activity.markActivityStale()
                activity.reloadFolders()
            } else {
                libraryError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmRemoveLibraryItem(item: TeamLibraryItem) {
        val entryId = item.entryId ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_library_remove_title)
            .setMessage(string(R.string.team_sources_library_remove_confirm, item.title))
            .setPositiveButton(R.string.team_remove) { _, _ -> removeLibraryItem(entryId) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun removeLibraryItem(entryId: Long) {
        val teamId = activity.team?.id ?: return
        libraryBusy = true
        libraryError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.removeFromLibrary(teamId, entryId))
            libraryBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                TeamLibraryData.fromBody(answer.body)?.let { libraryData = it }
                activity.showPill(string(R.string.team_sources_library_removed))
                activity.markActivityStale()
            } else {
                libraryError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun showSubmitLibraryDialog() {
        val teamId = activity.team?.id ?: return
        var url = ""
        var title = ""
        var category = ""
        var description = ""
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_field_url))
            val previewLabel = views.secondary("").apply { setPadding(0, dp(2), 0, dp(4)) }
            updateSourcePreviewText(previewLabel, url)
            body.addView(
                views.input(url, R.string.team_sources_field_url_hint) { typed ->
                    url = typed
                    updateSourcePreviewText(previewLabel, typed)
                }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(previewLabel)

            body.addView(fieldLabel(R.string.team_sources_field_title_optional))
            body.addView(views.input(title, R.string.team_sources_field_title_hint) { title = it }.apply { isEnabled = !saving })

            body.addView(fieldLabel(R.string.team_sources_field_category_optional))
            body.addView(views.input(category, R.string.team_sources_field_category_hint) { category = it }.apply { isEnabled = !saving })

            body.addView(fieldLabel(R.string.team_sources_field_description_optional))
            body.addView(
                views.input(description, R.string.team_sources_field_description_hint, lines = 2) { description = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = !saving
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_library_submit_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_sources_library_submit_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamSourceRules.validateSourceUrl(url)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamSourceRequests.submitToLibrary(teamId, url, title, description, category))
                    saving = false
                    if (answer.ok) {
                        TeamLibraryData.fromBody(answer.body)?.let { libraryData = it }
                        activity.showPill(string(R.string.team_sources_library_submit_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun showSuggestSiteDialog() {
        val teamId = activity.team?.id ?: return
        var url = ""
        var title = ""
        var note = ""
        var folderId: Long? = null
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_field_url))
            val previewLabel = views.secondary("").apply { setPadding(0, dp(2), 0, dp(4)) }
            updateSourcePreviewText(previewLabel, url)
            body.addView(
                views.input(url, R.string.team_sources_field_url_hint) { typed ->
                    url = typed
                    updateSourcePreviewText(previewLabel, typed)
                }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(previewLabel)

            body.addView(fieldLabel(R.string.team_sources_field_title_optional))
            body.addView(views.input(title, R.string.team_sources_field_title_hint) { title = it }.apply { isEnabled = !saving })

            body.addView(fieldLabel(R.string.team_sources_field_folder))
            body.addView(
                views.picker(folderDisplayName(folderId), enabled = !saving) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = folderId) { picked ->
                        folderId = picked
                        rebuild()
                    }
                },
            )

            body.addView(fieldLabel(R.string.team_sources_field_note_optional))
            body.addView(
                views.input(note, R.string.team_sources_field_note_hint, lines = 2) { note = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = !saving
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_suggestions_suggest_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_sources_suggestions_suggest_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamSourceRules.validateSourceUrl(url)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamSourceRequests.createSuggestion(teamId, url, folderId, title, note))
                    saving = false
                    if (answer.ok) {
                        suggestions = TeamSiteSuggestion.listFrom(answer.body)
                        activity.showPill(string(R.string.team_sources_suggestions_suggested))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun resolveSuggestion(
        suggestionId: Long,
        decision: String,
        folderId: Long?,
    ) {
        val teamId = activity.team?.id ?: return
        libraryBusy = true
        libraryError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.resolveSuggestion(teamId, suggestionId, decision, folderId))
            libraryBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                suggestions = TeamSiteSuggestion.listFrom(answer.body)
                TeamLibraryData.fromBody(answer.body)?.let { libraryData = it }
                val pillRes =
                    if (decision == TeamSourceRules.DECISION_APPROVE) {
                        R.string.team_sources_suggestions_approved
                    } else {
                        R.string.team_sources_suggestions_dismissed
                    }
                activity.showPill(string(pillRes))
                activity.markActivityStale()
                if (decision == TeamSourceRules.DECISION_APPROVE) activity.reloadFolders()
            } else {
                libraryError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 2. Team Newsletter Addresses =====

    private fun renderNewslettersCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_newsletters_group))
        group.addView(views.secondary(string(R.string.team_sources_newsletters_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })

        val editable = isTeamActive()
        val addresses = newsletterAddresses
        when {
            addresses == null && loading -> {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            addresses.isNullOrEmpty() -> {
                views.row(group, null).addView(views.secondary(string(R.string.team_sources_newsletters_empty)))
            }
            else -> {
                for (addr in addresses) {
                    val row = views.row(group, null)
                    val title = addr.label.ifBlank { addr.targetFolderTitle }
                    val head =
                        mutableListOf<View>(
                            views.fill(title, 15f, bold = true),
                            if (addr.isDefault) {
                                badge(
                                    string(R.string.team_sources_newsletters_default_badge),
                                    colors.focusBackground,
                                    colors.accent,
                                    colors.focusText,
                                )
                            } else {
                                badge(
                                    string(R.string.team_sources_newsletters_folder_badge),
                                    colors.billingBackground,
                                    colors.billingBorder,
                                    colors.textPrimary,
                                )
                            },
                        )
                    if (!addr.enabled) {
                        head +=
                            badge(
                                string(R.string.team_sources_newsletters_paused_badge),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    }
                    row.addView(views.line(*head.toTypedArray()))
                    row.addView(selectableMonoValue(addr.email))

                    val meta = mutableListOf<String>()
                    meta += string(R.string.team_sources_newsletters_delivers_to, addr.targetFolderTitle)
                    meta += plural(R.plurals.team_sources_newsletters_received, addr.receivedCount, addr.receivedCount)
                    addr.lastReceivedAt?.let { ts ->
                        meta += string(R.string.team_sources_newsletters_last_received, views.moment(ts * 1000L))
                    }
                    row.addView(views.secondary(meta.joinToString(" · ")).apply { setPadding(0, dp(4), 0, 0) })

                    val rowButtons = mutableListOf<View>()
                    rowButtons +=
                        views.button(string(R.string.team_sources_newsletters_copy), TeamSheetViews.Kind.MAIN) {
                            copyToClipboard(title, addr.email)
                        }
                    if (editable) {
                        rowButtons +=
                            views.button(string(R.string.team_sources_newsletters_edit), enabled = !newslettersBusy) {
                                showEditNewsletterDialog(addr)
                            }
                    }
                    views.buttons(row, *rowButtons.toTypedArray())

                    if (editable) {
                        val secondRow = mutableListOf<View>()
                        secondRow +=
                            views.button(string(R.string.team_sources_newsletters_rotate), enabled = !newslettersBusy) {
                                confirmRotateNewsletter(addr)
                            }
                        if (!addr.isDefault) {
                            secondRow +=
                                views.button(string(R.string.team_remove), enabled = !newslettersBusy) {
                                    confirmDeleteNewsletter(addr)
                                }
                        } else if (addr.enabled) {
                            secondRow +=
                                views.button(string(R.string.team_sources_newsletters_disable), enabled = !newslettersBusy) {
                                    confirmDeleteNewsletter(addr)
                                }
                        }
                        views.buttons(row, *secondRow.toTypedArray())
                    }
                }
            }
        }

        newslettersError?.let { group.addView(views.error(it)) }
        if (editable) {
            val foot = views.row(group, null)
            views.buttons(
                foot,
                views.button(string(R.string.team_sources_newsletters_add_folder), TeamSheetViews.Kind.MAIN, enabled = !newslettersBusy) {
                    showAddFolderNewsletterDialog()
                },
            )
        }
    }

    private fun showAddFolderNewsletterDialog() {
        val teamId = activity.team?.id ?: return
        val nonRootFolders = teamFolders().filter { !it.root && it.id != null }
        if (nonRootFolders.isEmpty()) {
            newslettersError = string(R.string.team_sources_newsletters_no_folders)
            activity.render()
            return
        }
        var selectedFolderId = nonRootFolders.first().id!!
        var label = ""
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_field_folder))
            body.addView(
                views.picker(folderDisplayName(selectedFolderId), enabled = !saving) {
                    pickSpecificFolderDialog(nonRootFolders, selectedFolderId) { picked ->
                        selectedFolderId = picked
                        rebuild()
                    }
                },
            )
            body.addView(fieldLabel(R.string.team_sources_newsletters_label))
            body.addView(views.input(label, R.string.team_sources_newsletters_label_hint) { label = it }.apply { isEnabled = !saving })
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_newsletters_add_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer =
                        activity.send(
                            TeamSourceRequests.saveNewsletter(
                                teamId = teamId,
                                folderId = selectedFolderId,
                                label = label.takeIf { it.isNotBlank() },
                                enabled = true,
                            ),
                        )
                    saving = false
                    if (answer.ok) {
                        newsletterAddresses = TeamNewsletterAddress.listFrom(answer.body)
                        activity.showPill(string(R.string.team_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun showEditNewsletterDialog(addr: TeamNewsletterAddress) {
        val teamId = activity.team?.id ?: return
        var label = addr.label
        var defaultFolderId = addr.defaultFolderId
        var enabled = addr.enabled
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_newsletters_label))
            body.addView(views.input(label, R.string.team_sources_newsletters_label_hint) { label = it }.apply { isEnabled = !saving })
            if (addr.isDefault) {
                body.addView(fieldLabel(R.string.team_sources_field_folder))
                body.addView(
                    views.picker(folderDisplayName(defaultFolderId), enabled = !saving) {
                        pickTeamFolderDialog(includeAll = false, currentFolderId = defaultFolderId) { picked ->
                            defaultFolderId = picked
                            rebuild()
                        }
                    },
                )
            }
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_sources_newsletters_enabled_switch),
                    checked = enabled,
                    enabled = !saving,
                ) { enabled = it }.apply { setPadding(0, dp(8), 0, 0) },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_newsletters_edit_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer =
                        activity.send(
                            TeamSourceRequests.saveNewsletter(
                                teamId = teamId,
                                folderId = addr.folderId,
                                defaultFolderId = if (addr.isDefault) defaultFolderId else null,
                                clearDefaultFolder = addr.isDefault && defaultFolderId == null,
                                label = label,
                                enabled = enabled,
                            ),
                        )
                    saving = false
                    if (answer.ok) {
                        newsletterAddresses = TeamNewsletterAddress.listFrom(answer.body)
                        activity.showPill(string(R.string.team_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmRotateNewsletter(addr: TeamNewsletterAddress) {
        val label = addr.label.ifBlank { addr.targetFolderTitle }
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_newsletters_rotate_title)
            .setMessage(string(R.string.team_sources_newsletters_rotate_confirm, label))
            .setPositiveButton(R.string.team_sources_newsletters_rotate) { _, _ -> rotateNewsletter(addr.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun rotateNewsletter(addressId: Long) {
        val teamId = activity.team?.id ?: return
        newslettersBusy = true
        newslettersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.rotateNewsletter(teamId, addressId))
            newslettersBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                newsletterAddresses = TeamNewsletterAddress.listFrom(answer.body)
                activity.showPill(string(R.string.team_sources_newsletters_rotated))
                activity.markActivityStale()
            } else {
                newslettersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteNewsletter(addr: TeamNewsletterAddress) {
        val message =
            if (addr.isDefault) {
                string(R.string.team_sources_newsletters_disable_confirm)
            } else {
                string(R.string.team_sources_newsletters_remove_confirm, addr.label.ifBlank { addr.targetFolderTitle })
            }
        val positiveRes = if (addr.isDefault) R.string.team_sources_newsletters_disable else R.string.team_remove
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_newsletters_remove_title)
            .setMessage(message)
            .setPositiveButton(positiveRes) { _, _ -> deleteNewsletter(addr.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun deleteNewsletter(addressId: Long) {
        val teamId = activity.team?.id ?: return
        newslettersBusy = true
        newslettersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.deleteNewsletter(teamId, addressId))
            newslettersBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                newsletterAddresses = TeamNewsletterAddress.listFrom(answer.body)
                activity.showPill(string(R.string.team_sources_newsletters_removed))
                activity.markActivityStale()
            } else {
                newslettersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 3. Page Change Watchers & Shared Web Feeds =====

    private fun renderWatchersAndWebFeedsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_watchers_group))
        group.addView(views.secondary(string(R.string.team_sources_watchers_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })

        val editable = isTeamActive()
        val items = watchers
        when {
            items == null && loading -> {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            items.isNullOrEmpty() -> {
                views.row(group, null).addView(views.secondary(string(R.string.team_sources_watchers_empty)))
            }
            else -> {
                for (watcher in items) {
                    val row = views.row(group, null)
                    val head =
                        mutableListOf<View>(
                            views.fill(watcher.name, 15f, bold = true),
                            badge(
                                string(TeamSourceRules.watcherIntervalLabelRes(watcher.checkIntervalMinutes)),
                                colors.focusBackground,
                                colors.accent,
                                colors.focusText,
                            ),
                        )
                    if (!watcher.enabled) {
                        head +=
                            badge(
                                string(R.string.team_sources_newsletters_paused_badge),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    } else if (!watcher.hasBaseline) {
                        head +=
                            badge(
                                string(R.string.team_sources_watchers_baseline_pending),
                                colors.warningBackground,
                                colors.warningBorder,
                                colors.warningText,
                            )
                    } else if (watcher.changeCount > 0) {
                        head +=
                            badge(
                                plural(R.plurals.team_sources_watchers_changes, watcher.changeCount, watcher.changeCount),
                                colors.matchBackground,
                                colors.matchBorder,
                                colors.matchText,
                            )
                    }
                    row.addView(views.line(*head.toTypedArray()))
                    row.addView(views.secondary(watcher.url).apply { setPadding(0, dp(2), 0, 0) })

                    val meta = mutableListOf<String>()
                    watcher.folderTitle?.let { meta += it }
                    if (watcher.cssSelector.isNotBlank()) {
                        meta += string(R.string.team_sources_watchers_selector_label, watcher.cssSelector)
                    }
                    watcher.lastCheckedAt?.let { ts ->
                        meta += string(R.string.team_sources_watchers_last_checked, views.moment(ts * 1000L))
                    }
                    if (meta.isNotEmpty()) {
                        row.addView(views.secondary(meta.joinToString(" · ")).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (watcher.lastError.isNotBlank()) {
                        row.addView(views.error(watcher.lastError))
                    }

                    if (editable) {
                        val isChecking = checkingWatcherId == watcher.id
                        views.buttons(
                            row,
                            views.button(
                                string(if (isChecking) R.string.team_sources_watchers_checking else R.string.team_sources_watchers_check_now),
                                TeamSheetViews.Kind.MAIN,
                                enabled = !watchersBusy && checkingWatcherId == null,
                            ) { checkWatcherNow(watcher.id) },
                            views.button(
                                string(R.string.team_sources_watchers_edit),
                                enabled = !watchersBusy && checkingWatcherId == null,
                            ) { showWatcherDialog(watcher) },
                            views.button(
                                string(R.string.team_sources_watchers_delete),
                                enabled = !watchersBusy && checkingWatcherId == null,
                            ) { confirmDeleteWatcher(watcher) },
                        )
                    }
                }
            }
        }

        if (editable) {
            val foot = views.row(group, null)
            views.buttons(
                foot,
                views.button(string(R.string.team_sources_watchers_add), TeamSheetViews.Kind.MAIN, enabled = !watchersBusy) {
                    showWatcherDialog(null)
                },
            )
        }

        // Shared Web Feeds subsection.
        val wfRow =
            views.row(
                group,
                string(R.string.team_sources_webfeeds_heading),
                string(R.string.team_sources_webfeeds_hint),
            )
        val sharedWebFeeds = webfeeds.orEmpty()
        if (sharedWebFeeds.isEmpty()) {
            wfRow.addView(views.secondary(string(R.string.team_sources_webfeeds_empty)).apply { setPadding(0, dp(2), 0, 0) })
        } else {
            for (wf in sharedWebFeeds) {
                val box = surfaceBox()
                box.addView(
                    views.line(
                        views.fill(wf.title, 14f, bold = true),
                        sourceKindBadge(TeamSourceRules.KIND_WEBFEED),
                    ),
                )
                box.addView(views.secondary(wf.url).apply { setPadding(0, dp(2), 0, 0) })
                val meta = mutableListOf<String>()
                if (wf.folders.isNotEmpty()) {
                    meta += string(R.string.team_sources_in_folders, wf.folders.joinToString(", ") { it.title })
                }
                meta += string(R.string.team_sources_webfeeds_stale_days, wf.stalenessDays)
                box.addView(views.secondary(meta.joinToString(" · ")).apply { setPadding(0, dp(2), 0, 0) })
                if (editable) {
                    views.buttons(
                        box,
                        views.button(string(R.string.team_sources_webfeeds_share), enabled = !watchersBusy) {
                            pickTeamFolderDialog(includeAll = false, currentFolderId = null) { chosenFolderId ->
                                shareWebFeedToFolder(wf.feedId, chosenFolderId)
                            }
                        },
                    )
                }
                wfRow.addView(box, surfaceBoxParams())
            }
        }

        watchersError?.let { group.addView(views.error(it)) }
    }

    private fun showWatcherDialog(existing: TeamPageWatcher?) {
        val teamId = activity.team?.id ?: return
        val initial = existing?.toDraft() ?: TeamPageWatcherDraft()
        var name = initial.name
        var url = initial.url
        var cssSelector = initial.cssSelector
        var folderId = initial.folderId
        var interval = initial.checkIntervalMinutes
        var minCharsText = initial.minChangeChars.toString()
        var enabled = initial.enabled
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_watchers_field_name))
            body.addView(
                views.input(name, R.string.team_sources_watchers_field_name_hint) { name = it }.apply { isEnabled = !saving },
            )

            body.addView(fieldLabel(R.string.team_sources_watchers_field_url))
            body.addView(
                views.input(url, R.string.team_sources_watchers_field_url_hint) { url = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )

            body.addView(fieldLabel(R.string.team_sources_watchers_field_selector))
            body.addView(
                views.input(cssSelector, R.string.team_sources_watchers_field_selector_hint) { cssSelector = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )

            body.addView(fieldLabel(R.string.team_sources_field_folder))
            body.addView(
                views.picker(folderDisplayName(folderId), enabled = !saving) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = folderId) { picked ->
                        folderId = picked
                        rebuild()
                    }
                },
            )

            body.addView(fieldLabel(R.string.team_sources_watchers_field_interval))
            views.chips(
                body,
                TeamSourceRules.WATCHER_INTERVALS.map { mins ->
                    TeamSheetViews.ChipItem(string(TeamSourceRules.watcherIntervalLabelRes(mins)), interval == mins, !saving) { checked ->
                        if (checked) interval = mins
                    }
                },
                activity.dark,
                single = true,
            )

            body.addView(fieldLabel(R.string.team_sources_watchers_field_min_chars))
            body.addView(
                views.input(minCharsText, R.string.team_sources_watchers_field_min_chars_hint, numeric = true) { minCharsText = it }.apply {
                    isEnabled = !saving
                },
            )

            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_sources_watchers_field_enabled),
                    checked = enabled,
                    enabled = !saving,
                ) { enabled = it }.apply { setPadding(0, dp(8), 0, 0) },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(if (existing != null) R.string.team_sources_watchers_edit_title else R.string.team_sources_watchers_add_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val draft =
                    TeamPageWatcherDraft(
                        watcherId = existing?.id,
                        name = name,
                        url = url,
                        cssSelector = cssSelector,
                        folderId = folderId,
                        checkIntervalMinutes = interval,
                        minChangeChars = minCharsText.trim().toIntOrNull() ?: -1,
                        enabled = enabled,
                    )
                val check = TeamSourceRules.validatePageWatcher(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamSourceRequests.saveWatcher(teamId, draft))
                    saving = false
                    if (answer.ok) {
                        watchers = TeamPageWatcher.listFrom(answer.body)
                        activity.showPill(string(R.string.team_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun checkWatcherNow(watcherId: Long) {
        val teamId = activity.team?.id ?: return
        checkingWatcherId = watcherId
        watchersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.checkWatcher(teamId, watcherId))
            checkingWatcherId = null
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                watchers = TeamPageWatcher.listFrom(answer.body)
                val result = TeamPageWatcherCheckResult.fromBody(answer.body)
                val pillText =
                    when {
                        result == null -> string(R.string.team_sources_watchers_check_unchanged)
                        result.error.isNotBlank() -> result.error
                        result.baselineSet -> string(R.string.team_sources_watchers_check_baseline)
                        result.changed -> string(R.string.team_sources_watchers_check_changed)
                        else -> string(R.string.team_sources_watchers_check_unchanged)
                    }
                activity.showPill(pillText)
            } else {
                watchersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteWatcher(watcher: TeamPageWatcher) {
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_watchers_delete_title)
            .setMessage(string(R.string.team_sources_watchers_delete_confirm, watcher.name))
            .setPositiveButton(R.string.team_sources_watchers_delete) { _, _ -> deleteWatcher(watcher.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun deleteWatcher(watcherId: Long) {
        val teamId = activity.team?.id ?: return
        watchersBusy = true
        watchersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.deleteWatcher(teamId, watcherId))
            watchersBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                watchers = TeamPageWatcher.listFrom(answer.body)
                activity.showPill(string(R.string.team_sources_watchers_deleted))
                activity.markActivityStale()
            } else {
                watchersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun shareWebFeedToFolder(
        feedId: Long,
        folderId: Long?,
    ) {
        val teamId = activity.team?.id ?: return
        watchersBusy = true
        watchersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.shareWebFeed(teamId, feedId, folderId))
            watchersBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                webfeeds = TeamSharedWebFeed.listFrom(answer.body)
                activity.showPill(string(R.string.team_sources_webfeeds_shared))
                activity.markActivityStale()
                activity.reloadFolders()
            } else {
                watchersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 4. Starter Folders & Folder Suggestions =====

    private fun renderStarterFoldersCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_starters_group))
        group.addView(views.secondary(string(R.string.team_sources_starters_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })

        val editable = isTeamActive()
        val packs = starterPacks
        when {
            packs == null && loading -> {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            packs.isNullOrEmpty() -> {
                views.row(group, null).addView(views.secondary(string(R.string.team_sources_starters_empty)))
            }
            else -> {
                for (pack in packs) {
                    val row = views.row(group, null)
                    val head =
                        mutableListOf<View>(
                            views.fill(pack.title, 15f, bold = true),
                            badge(
                                plural(R.plurals.team_sources_starters_site_count, pack.siteCount, pack.siteCount),
                                colors.focusBackground,
                                colors.accent,
                                colors.focusText,
                            ),
                        )
                    if (pack.category.isNotBlank()) {
                        head += badge(pack.category, colors.neutralBackground, colors.cardBorder, colors.neutralText)
                    }
                    row.addView(views.line(*head.toTypedArray()))
                    if (pack.description.isNotBlank()) {
                        row.addView(views.text(pack.description, 13f, colors.textPrimary).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (pack.sites.isNotEmpty()) {
                        val previewTitles = pack.sites.take(4).joinToString(" · ") { it.title }
                        row.addView(views.secondary(previewTitles).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (editable) {
                        val installingThis = startersBusySlug == pack.slug
                        views.buttons(
                            row,
                            views.button(
                                string(if (installingThis) R.string.team_sources_starters_installing else R.string.team_sources_starters_install),
                                TeamSheetViews.Kind.MAIN,
                                enabled = startersBusySlug == null,
                            ) { showInstallStarterPackDialog(pack) },
                        )
                    }
                }
            }
        }

        // Folder-based suggestions subsection.
        val fsRow =
            views.row(
                group,
                string(R.string.team_sources_folder_suggestions_heading),
                string(R.string.team_sources_folder_suggestions_hint),
            )
        val selectableFolders = teamFolders().filter { it.id != null }
        if (selectableFolders.isEmpty()) {
            fsRow.addView(views.secondary(string(R.string.team_sources_folder_suggestions_no_folders)))
        } else {
            val chosenId = selectedSuggestionFolderId ?: selectableFolders.first().id!!
            val pickerLabel =
                if (selectedSuggestionFolderId != null) {
                    folderDisplayName(chosenId)
                } else {
                    string(R.string.team_sources_folder_suggestions_pick)
                }
            views.buttons(
                fsRow,
                views.picker(pickerLabel, enabled = !folderSuggestionsLoading) {
                    pickSpecificFolderDialog(selectableFolders, chosenId) { picked ->
                        selectedSuggestionFolderId = picked
                        loadFolderSuggestions(picked)
                    }
                },
                views.button(string(R.string.team_sources_folder_suggestions_refresh), enabled = !folderSuggestionsLoading) {
                    selectedSuggestionFolderId = chosenId
                    loadFolderSuggestions(chosenId)
                },
            )

            val loaded = folderSuggestions
            when {
                folderSuggestionsLoading -> {
                    fsRow.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, 0) })
                }
                loaded == null || loaded.suggestions.isEmpty() -> {
                    fsRow.addView(
                        views.secondary(string(R.string.team_sources_folder_suggestions_empty)).apply {
                            setPadding(0, dp(6), 0, 0)
                        },
                    )
                }
                else -> {
                    for (site in loaded.suggestions) {
                        val box = surfaceBox()
                        val header =
                            mutableListOf<View>(
                                views.fill(site.title, 14f, bold = true),
                                sourceKindBadge(site.sourceKind),
                            )
                        if (site.category.isNotBlank()) {
                            header += badge(site.category, colors.neutralBackground, colors.cardBorder, colors.neutralText)
                        }
                        box.addView(views.line(*header.toTypedArray()))
                        if (site.reason.isNotBlank()) {
                            box.addView(views.text(site.reason, 12f, colors.focusText, bold = true).apply { setPadding(0, dp(2), 0, 0) })
                        }
                        if (site.description.isNotBlank()) {
                            box.addView(views.text(site.description, 13f, colors.textPrimary).apply { setPadding(0, dp(2), 0, 0) })
                        }
                        box.addView(views.secondary(site.url).apply { setPadding(0, dp(2), 0, 0) })
                        if (editable) {
                            views.buttons(
                                box,
                                views.button(
                                    string(R.string.team_sources_library_add_to_folder),
                                    TeamSheetViews.Kind.MAIN,
                                    enabled = !folderSuggestionsBusy,
                                ) { addFolderSuggestionSite(loaded.folderId, site) },
                            )
                        }
                        fsRow.addView(box, surfaceBoxParams())
                    }
                }
            }
        }

        startersError?.let { group.addView(views.error(it)) }
    }

    private fun showInstallStarterPackDialog(pack: TeamStarterPack) {
        val teamId = activity.team?.id ?: return
        var folderTitle = pack.title
        var parentFolderId: Long? = null
        val selectedUrls = pack.sites.map { it.url }.toMutableSet()
        var installing = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_starters_folder_title))
            body.addView(
                views.input(folderTitle, R.string.team_sources_starters_folder_title) { folderTitle = it }.apply {
                    isEnabled = !installing
                },
            )
            body.addView(fieldLabel(R.string.team_sources_starters_parent_folder))
            body.addView(
                views.picker(folderDisplayName(parentFolderId), enabled = !installing) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = parentFolderId) { picked ->
                        parentFolderId = picked
                        rebuild()
                    }
                },
            )
            if (pack.sites.isNotEmpty()) {
                body.addView(fieldLabel(R.string.team_sources_starters_sites_label))
                views.chips(
                    body,
                    pack.sites.map { site ->
                        TeamSheetViews.ChipItem(site.title, site.url in selectedUrls, !installing) { checked ->
                            if (checked) selectedUrls += site.url else selectedUrls -= site.url
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_sources_starters_install_title, pack.title))
                .setView(scroll)
                .setPositiveButton(R.string.team_sources_starters_install, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (installing) return@setOnClickListener
                installing = true
                startersBusySlug = pack.slug
                dialogError = null
                rebuild()
                val feedUrlsParam =
                    if (selectedUrls.size == pack.sites.size) emptyList() else selectedUrls.toList()
                activity.lifecycleScope.launch {
                    val answer =
                        activity.send(
                            TeamSourceRequests.installStarterFolder(
                                teamId = teamId,
                                packSlug = pack.slug,
                                parentFolderId = parentFolderId,
                                folderTitle = folderTitle,
                                feedUrls = feedUrlsParam,
                            ),
                        )
                    installing = false
                    startersBusySlug = null
                    if (answer.ok) {
                        val result = TeamStarterInstallResult.fromBody(answer.body)
                        val title = result?.folderTitle?.ifBlank { folderTitle } ?: folderTitle
                        val count = result?.addedCount ?: selectedUrls.size
                        activity.showPill(plural(R.plurals.team_sources_starters_installed, count, count, title))
                        activity.markActivityStale()
                        activity.reloadFolders()
                        reloadLibrary()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun loadFolderSuggestions(folderId: Long) {
        val teamId = activity.team?.id ?: return
        folderSuggestionsJob?.cancel()
        folderSuggestionsLoading = true
        startersError = null
        activity.render()
        folderSuggestionsJob =
            activity.lifecycleScope.launch {
                val answer = activity.send(TeamSourceRequests.getFolderSuggestions(teamId, folderId))
                folderSuggestionsLoading = false
                if (activity.team?.id != teamId) return@launch
                if (answer.ok) {
                    folderSuggestions = TeamFolderSuggestionsPayload.from(answer.body)
                } else {
                    startersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun addFolderSuggestionSite(
        folderId: Long,
        site: TeamFolderSiteSuggestion,
    ) {
        val teamId = activity.team?.id ?: return
        folderSuggestionsBusy = true
        startersError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer =
                activity.send(
                    TeamSourceRequests.addLibrarySiteToFolder(
                        teamId = teamId,
                        folderId = folderId,
                        feedAddress = site.url,
                    ),
                )
            folderSuggestionsBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                TeamLibraryData.fromBody(answer.body)?.let { libraryData = it }
                activity.showPill(string(R.string.team_sources_library_added_to_folder))
                activity.markActivityStale()
                activity.reloadFolders()
                loadFolderSuggestions(folderId)
            } else {
                startersError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                activity.render()
            }
        }
    }

    // ===== 5. Google Alerts & OPML Import/Export =====

    private fun renderImportsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_imports_group))
        group.addView(views.secondary(string(R.string.team_sources_imports_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })

        val editable = isTeamActive()

        // Google Alerts row.
        val alertsRow =
            views.row(
                group,
                string(R.string.team_sources_google_alerts_title),
                string(R.string.team_sources_google_alerts_hint),
            )
        if (editable) {
            views.buttons(
                alertsRow,
                views.button(string(R.string.team_sources_google_alerts_button), TeamSheetViews.Kind.MAIN, enabled = !importsBusy) {
                    showGoogleAlertsImportDialog()
                },
            )
        }

        // OPML import row.
        val opmlImportRow =
            views.row(
                group,
                string(R.string.team_sources_opml_import_title),
                string(R.string.team_sources_opml_import_hint),
            )
        if (editable) {
            views.buttons(
                opmlImportRow,
                views.button(string(R.string.team_sources_opml_import_button), enabled = !importsBusy) {
                    showOpmlImportDialog()
                },
            )
        }

        // OPML export row.
        val opmlExportRow =
            views.row(
                group,
                string(R.string.team_sources_opml_export_title),
                string(R.string.team_sources_opml_export_hint),
            )
        val scopeLabel =
            opmlExportFolderId?.let { folderDisplayName(it) } ?: string(R.string.team_sources_all_folders)
        opmlExportRow.addView(views.secondary(string(R.string.team_sources_opml_export_scope)).apply { setPadding(0, dp(2), 0, dp(2)) })
        views.buttons(
            opmlExportRow,
            views.picker(scopeLabel, enabled = true) {
                pickTeamFolderDialog(includeAll = true, currentFolderId = opmlExportFolderId) { chosen ->
                    opmlExportFolderId = chosen
                    activity.render()
                }
            },
            views.button(string(R.string.team_sources_opml_export_button), TeamSheetViews.Kind.MAIN) {
                downloadTeamOpml(opmlExportFolderId)
            },
        )

        lastImportSummary?.let { summary ->
            val box =
                LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    background = views.rounded(colors.matchBackground, colors.matchBorder, 8)
                    setPadding(dp(12), dp(8), dp(12), dp(8))
                }
            box.addView(views.text(summary, 13f, colors.matchText, bold = true))
            group.addView(box, surfaceBoxParams())
        }
        importsError?.let { group.addView(views.error(it)) }
    }

    private fun showGoogleAlertsImportDialog() {
        val teamId = activity.team?.id ?: return
        var folderId: Long? = null
        var rawInput = ""
        var importing = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_field_folder))
            body.addView(
                views.picker(folderDisplayName(folderId), enabled = !importing) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = folderId) { picked ->
                        folderId = picked
                        rebuild()
                    }
                },
            )
            body.addView(fieldLabel(R.string.team_sources_google_alerts_title))
            val counterView = views.secondary("").apply { setPadding(0, dp(4), 0, 0) }
            updateGoogleAlertsCounter(counterView, rawInput)
            body.addView(
                views.input(rawInput, R.string.team_sources_google_alerts_input_hint, lines = 5) { typed ->
                    rawInput = typed
                    updateGoogleAlertsCounter(counterView, typed)
                }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !importing
                },
            )
            body.addView(counterView)
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_google_alerts_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_sources_google_alerts_import_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (importing) return@setOnClickListener
                val summary = TeamSourceRules.countGoogleAlertsInput(rawInput)
                if (summary.validCount == 0) {
                    dialogError = string(R.string.team_sources_error_google_alerts)
                    rebuild()
                    return@setOnClickListener
                }
                importing = true
                importsBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamSourceRequests.importGoogleAlerts(teamId, folderId, rawInput))
                    importing = false
                    importsBusy = false
                    if (answer.ok) {
                        val res = TeamGoogleAlertsImportResult.fromBody(answer.body)
                        lastImportSummary =
                            string(
                                R.string.team_sources_google_alerts_result,
                                res?.addedCount ?: 0,
                                res?.existingCount ?: 0,
                                res?.invalidCount ?: 0,
                            )
                        importsError = null
                        activity.showPill(lastImportSummary)
                        activity.markActivityStale()
                        activity.reloadFolders()
                        reloadLibrary()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun updateGoogleAlertsCounter(
        label: TextView,
        rawInput: String,
    ) {
        val summary = TeamSourceRules.countGoogleAlertsInput(rawInput)
        when {
            summary.totalCount == 0 -> {
                label.visibility = View.GONE
            }
            summary.invalidCount == 0 -> {
                label.visibility = View.VISIBLE
                label.setTextColor(colors.focusText)
                label.text = plural(R.plurals.team_sources_google_alerts_count_valid, summary.validCount, summary.validCount)
            }
            else -> {
                label.visibility = View.VISIBLE
                label.setTextColor(colors.warningText)
                label.text = string(R.string.team_sources_google_alerts_count_mixed, summary.validCount, summary.invalidCount)
            }
        }
    }

    private fun showOpmlImportDialog() {
        val teamId = activity.team?.id ?: return
        var folderId: Long? = null
        var opmlXml = ""
        var importing = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_field_folder))
            body.addView(
                views.picker(folderDisplayName(folderId), enabled = !importing) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = folderId) { picked ->
                        folderId = picked
                        rebuild()
                    }
                },
            )
            body.addView(fieldLabel(R.string.team_sources_opml_import_title))
            body.addView(
                views.input(opmlXml, R.string.team_sources_opml_import_input_hint, lines = 6) { opmlXml = it }.apply {
                    typeface = Typeface.MONOSPACE
                    textSize = 12f
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !importing
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_opml_import_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_sources_opml_import_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (importing) return@setOnClickListener
                val check = TeamSourceRules.validateOpmlInput(opmlXml)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                importing = true
                importsBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamSourceRequests.importOpml(teamId, folderId, opmlXml))
                    importing = false
                    importsBusy = false
                    if (answer.ok) {
                        val res = TeamOpmlImportResult.fromBody(answer.body)
                        lastImportSummary =
                            string(
                                R.string.team_sources_opml_import_result,
                                res?.feedsAdded ?: 0,
                                res?.foldersCreated ?: 0,
                                res?.feedsExisting ?: 0,
                                res?.errors ?: 0,
                            )
                        importsError = null
                        activity.showPill(lastImportSummary)
                        activity.markActivityStale()
                        activity.reloadFolders()
                        reloadLibrary()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun downloadTeamOpml(folderId: Long?) {
        val team = activity.team ?: return
        val path = TeamSourceRules.opmlExportPath(team.id, folderId)
        val url = APIConstants.buildUrl(path)
        val cookie = activity.prefsRepo.getCookie()
        val manager = activity.getSystemService(DownloadManager::class.java)
        val folderTitle = folderId?.let { activity.folderTitle(it) }
        val filename = TeamSourceRules.opmlExportFilename(team.name, folderTitle)
        if (manager != null && !cookie.isNullOrBlank()) {
            try {
                val request =
                    DownloadManager
                        .Request(url.toUri())
                        .setMimeType("application/xml")
                        .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                        .addRequestHeader("Cookie", cookie)
                        .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                        .setTitle(filename)
                manager.enqueue(request)
                activity.showPill(string(R.string.team_sources_opml_downloading))
                activity.render()
                return
            } catch (_: Exception) {
                // Fall back to opening the authenticated server URL in the browser.
            }
        }
        TeamBillingTab.openOnServer(activity, activity.prefsRepo, path)
    }

    // ===== 6. Reddit/YouTube/Podcasts & Transcript Search =====

    private fun renderMediaAndTranscriptsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_sources_media_group))
        val editable = isTeamActive()

        // Subsection A: Media Source Quick Adder.
        val mediaRow =
            views.row(
                group,
                string(R.string.team_sources_media_add_title),
                string(R.string.team_sources_media_add_hint),
            )
        val previewLabel = views.secondary("").apply { setPadding(0, dp(3), 0, dp(3)) }
        updateSourcePreviewText(previewLabel, mediaUrlDraft)
        mediaRow.addView(
            views.input(mediaUrlDraft, R.string.team_sources_media_url_hint) { typed ->
                mediaUrlDraft = typed
                updateSourcePreviewText(previewLabel, typed)
            }.apply {
                tag = "sources_media_url"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = editable && !mediaBusy
            },
        )
        mediaRow.addView(previewLabel)
        mediaRow.addView(
            views.input(mediaTitleDraft, R.string.team_sources_field_title_hint) { mediaTitleDraft = it }.apply {
                tag = "sources_media_title"
                isEnabled = editable && !mediaBusy
            },
        )
        if (editable) {
            views.buttons(
                mediaRow,
                views.picker(folderDisplayName(mediaFolderId), enabled = !mediaBusy) {
                    pickTeamFolderDialog(includeAll = false, currentFolderId = mediaFolderId) { picked ->
                        mediaFolderId = picked
                        activity.render()
                    }
                },
                views.button(string(R.string.team_sources_media_add_button), TeamSheetViews.Kind.MAIN, enabled = !mediaBusy) {
                    submitMediaSource()
                },
            )
        }
        mediaError?.let { mediaRow.addView(views.error(it)) }

        // Subsection B: Team Transcript Search.
        val trRow =
            views.row(
                group,
                string(R.string.team_sources_transcripts_title),
                string(R.string.team_sources_transcripts_hint),
            )
        trRow.addView(
            views.input(transcriptQueryDraft, R.string.team_sources_transcripts_query_hint) { transcriptQueryDraft = it }.apply {
                tag = "sources_transcript_query"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = !transcriptLoading
            },
        )

        val mediaFilterOptions =
            listOf(
                "" to R.string.team_sources_transcripts_filter_all,
                TeamSourceRules.MEDIA_PODCAST to R.string.team_sources_transcripts_filter_podcast,
                TeamSourceRules.MEDIA_VIDEO to R.string.team_sources_transcripts_filter_video,
            )
        views.chips(
            trRow,
            mediaFilterOptions.map { (kindKey, labelRes) ->
                TeamSheetViews.ChipItem(string(labelRes), transcriptMediaKindFilter == kindKey, !transcriptLoading) { checked ->
                    if (checked && transcriptMediaKindFilter != kindKey) {
                        transcriptMediaKindFilter = kindKey
                        if (transcriptHasSearched) runTranscriptSearch() else activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        val folderFilterLabel =
            transcriptFolderId?.let { folderDisplayName(it) } ?: string(R.string.team_sources_all_folders)
        val trButtons = mutableListOf<View>()
        trButtons +=
            views.picker(folderFilterLabel, enabled = !transcriptLoading) {
                pickTeamFolderDialog(includeAll = true, currentFolderId = transcriptFolderId) { picked ->
                    transcriptFolderId = picked
                    if (transcriptHasSearched) runTranscriptSearch() else activity.render()
                }
            }
        trButtons +=
            views.button(
                string(R.string.team_sources_transcripts_search_button),
                TeamSheetViews.Kind.MAIN,
                enabled = !transcriptLoading,
            ) { runTranscriptSearch() }
        views.buttons(trRow, *trButtons.toTypedArray())

        if (editable) {
            views.buttons(
                trRow,
                views.button(string(R.string.team_sources_transcripts_save_button), enabled = !transcriptLoading) {
                    showSaveTranscriptDialog()
                },
            )
        }

        transcriptError?.let { trRow.addView(views.error(it)) }

        when {
            transcriptLoading -> {
                trRow.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, 0) })
            }
            !transcriptHasSearched -> {
                trRow.addView(views.secondary(string(R.string.team_sources_transcripts_prompt)).apply { setPadding(0, dp(6), 0, 0) })
            }
            transcriptResults.isNullOrEmpty() -> {
                trRow.addView(views.secondary(string(R.string.team_sources_transcripts_empty)).apply { setPadding(0, dp(6), 0, 0) })
            }
            else -> {
                for (tr in transcriptResults.orEmpty()) {
                    val box = surfaceBox()
                    val head =
                        mutableListOf<View>(
                            views.fill(tr.storyTitle.ifBlank { tr.storyHash }, 14f, bold = true),
                            sourceKindBadge(tr.mediaKind),
                        )
                    if (tr.durationSeconds > 0) {
                        head +=
                            badge(
                                tr.durationLabel.ifBlank { TeamSourceRules.formatTimestamp(tr.durationSeconds) },
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    }
                    box.addView(views.line(*head.toTypedArray()))
                    if (tr.feedTitle.isNotBlank()) {
                        box.addView(views.secondary(tr.feedTitle).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    val snippetLine = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
                    tr.matchedTimestamp?.takeIf { it.isNotBlank() }?.let { ts ->
                        snippetLine.addView(
                            badge(
                                string(R.string.team_sources_transcripts_timestamp_at, ts),
                                colors.focusBackground,
                                colors.accent,
                                colors.focusText,
                            ),
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                marginEnd = dp(6)
                            },
                        )
                    }
                    if (tr.snippet.isNotBlank()) {
                        snippetLine.addView(views.fill(tr.snippet, 13f, colors.textPrimary))
                    }
                    if (snippetLine.childCount > 0) {
                        box.addView(
                            snippetLine,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                topMargin = dp(4)
                            },
                        )
                    }
                    trRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun submitMediaSource() {
        val teamId = activity.team?.id ?: return
        val check = TeamSourceRules.validateSourceUrl(mediaUrlDraft)
        if (!check.ok && check.error != null) {
            mediaError = string(check.error.messageRes)
            activity.render()
            return
        }
        mediaBusy = true
        mediaError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamSourceRequests.addMediaSource(teamId, mediaFolderId, mediaUrlDraft, mediaTitleDraft))
            mediaBusy = false
            if (activity.team?.id != teamId) return@launch
            if (answer.ok) {
                val added = TeamMediaSourceResult.fromBody(answer.body)
                val label = added?.title?.ifBlank { mediaUrlDraft } ?: mediaUrlDraft
                mediaUrlDraft = ""
                mediaTitleDraft = ""
                activity.showPill(string(R.string.team_sources_media_added, label))
                activity.markActivityStale()
                activity.reloadFolders()
                reloadLibrary()
            } else {
                mediaError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun runTranscriptSearch() {
        val teamId = activity.team?.id ?: return
        transcriptJob?.cancel()
        transcriptLoading = true
        transcriptHasSearched = true
        transcriptError = null
        activity.render()
        transcriptJob =
            activity.lifecycleScope.launch {
                val answer =
                    activity.send(
                        TeamSourceRequests.searchTranscripts(
                            teamId = teamId,
                            query = transcriptQueryDraft,
                            folderId = transcriptFolderId,
                            mediaKind = transcriptMediaKindFilter,
                        ),
                    )
                transcriptLoading = false
                if (activity.team?.id != teamId) return@launch
                if (answer.ok) {
                    transcriptResults = TeamTranscriptSearchPayload.from(answer.body)?.results.orEmpty()
                } else {
                    transcriptError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun showSaveTranscriptDialog() {
        val teamId = activity.team?.id ?: return
        var storyHash = ""
        var storyTitle = ""
        var mediaKind = TeamSourceRules.MEDIA_PODCAST
        var mediaUrl = ""
        var transcriptText = ""
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_sources_transcripts_field_story_hash))
            body.addView(
                views.input(storyHash, R.string.team_sources_transcripts_field_story_hash_hint) { storyHash = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_sources_transcripts_field_story_title))
            body.addView(
                views.input(storyTitle, R.string.team_sources_field_title_hint) { storyTitle = it }.apply { isEnabled = !saving },
            )
            views.chips(
                body,
                listOf(
                    TeamSheetViews.ChipItem(
                        string(R.string.team_sources_kind_podcast),
                        mediaKind == TeamSourceRules.MEDIA_PODCAST,
                        !saving,
                    ) { checked -> if (checked) mediaKind = TeamSourceRules.MEDIA_PODCAST },
                    TeamSheetViews.ChipItem(
                        string(R.string.team_sources_kind_video),
                        mediaKind == TeamSourceRules.MEDIA_VIDEO,
                        !saving,
                    ) { checked -> if (checked) mediaKind = TeamSourceRules.MEDIA_VIDEO },
                ),
                activity.dark,
                single = true,
            )
            body.addView(fieldLabel(R.string.team_sources_transcripts_field_media_url))
            body.addView(
                views.input(mediaUrl, R.string.team_sources_field_url_hint) { mediaUrl = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_sources_transcripts_field_text))
            body.addView(
                views.input(transcriptText, R.string.team_sources_transcripts_field_text_hint, lines = 4) { transcriptText = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = !saving
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_sources_transcripts_save_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                if (storyHash.trim().isEmpty() || (transcriptText.trim().isEmpty() && mediaUrl.trim().isEmpty())) {
                    dialogError = string(R.string.team_sources_error_transcript)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer =
                        activity.send(
                            TeamSourceRequests.transcribeStory(
                                teamId = teamId,
                                storyHash = storyHash,
                                storyTitle = storyTitle,
                                mediaKind = mediaKind,
                                mediaUrl = mediaUrl,
                                transcriptText = transcriptText,
                            ),
                        )
                    saving = false
                    if (answer.ok) {
                        activity.showPill(string(R.string.team_sources_transcripts_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        if (transcriptHasSearched) runTranscriptSearch() else activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    // ===== Shared Dialog, Picker & Styling Helpers =====

    private fun pickTeamFolderDialog(
        includeAll: Boolean,
        currentFolderId: Long?,
        onPicked: (Long?) -> Unit,
    ) {
        val options = mutableListOf<Pair<Long?, String>>()
        if (includeAll) {
            options += null to string(R.string.team_sources_all_folders)
        } else {
            options += null to string(R.string.team_sources_top_folder)
        }
        teamFolders().filter { !it.root && it.id != null }.forEach { folder ->
            val label = folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
            options += folder.id to label
        }
        val labels = options.map { it.second }.toTypedArray()
        val checkedIndex = options.indexOfFirst { it.first == currentFolderId }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_choose_folder_title)
            .setSingleChoiceItems(labels, checkedIndex) { dialog, which ->
                dialog.dismiss()
                onPicked(options[which].first)
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun pickSpecificFolderDialog(
        folders: List<TeamListedFolder>,
        currentFolderId: Long?,
        onPicked: (Long) -> Unit,
    ) {
        val options =
            folders.mapNotNull { folder ->
                val id = folder.id ?: return@mapNotNull null
                val label =
                    if (folder.root) {
                        string(R.string.team_sources_top_folder)
                    } else {
                        folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
                    }
                id to label
            }
        if (options.isEmpty()) return
        val labels = options.map { it.second }.toTypedArray()
        val checkedIndex = options.indexOfFirst { it.first == currentFolderId }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_sources_choose_folder_title)
            .setSingleChoiceItems(labels, checkedIndex) { dialog, which ->
                dialog.dismiss()
                onPicked(options[which].first)
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun updateSourcePreviewText(
        target: TextView,
        rawUrl: String,
    ) {
        val preview = TeamSourceRules.classifyAndNormalizePreview(rawUrl)
        if (preview == null) {
            target.visibility = View.GONE
            target.text = ""
        } else {
            target.visibility = View.VISIBLE
            target.setTextColor(colors.focusText)
            target.text =
                string(
                    R.string.team_sources_detected_preview,
                    string(TeamSourceRules.sourceKindLabelRes(preview.sourceKind)),
                    preview.normalizedUrl,
                )
        }
    }

    private fun sourceKindBadge(kind: String): TextView {
        val label = string(TeamSourceRules.sourceKindLabelRes(kind))
        return when (kind.trim().lowercase(Locale.US)) {
            TeamSourceRules.KIND_REDDIT,
            TeamSourceRules.KIND_YOUTUBE,
            TeamSourceRules.KIND_PODCAST,
            TeamSourceRules.MEDIA_VIDEO,
            -> badge(label, colors.focusBackground, colors.accent, colors.focusText)
            TeamSourceRules.KIND_NEWSLETTER,
            TeamSourceRules.KIND_WEBFEED,
            TeamSourceRules.KIND_PAGE_WATCHER,
            -> badge(label, colors.billingBackground, colors.billingBorder, colors.textPrimary)
            else -> badge(label, colors.neutralBackground, colors.cardBorder, colors.neutralText)
        }
    }

    private fun dialogBody(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(colors.cardBackground)
            setPadding(dp(18), dp(12), dp(18), dp(12))
        }

    private fun dialogScroll(body: LinearLayout): ScrollView =
        ScrollView(activity).apply {
            setBackgroundColor(colors.cardBackground)
            addView(body)
        }

    private fun fieldLabel(
        @StringRes resId: Int,
    ): TextView =
        views.text(string(resId), 13f, colors.textSecondary, bold = true).apply {
            setPadding(0, dp(8), 0, dp(2))
        }

    private fun surfaceBox(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
            setPadding(dp(10), dp(8), dp(10), dp(8))
        }

    private fun surfaceBoxParams(): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(8)
        }

    private fun selectableMonoValue(value: String): TextView =
        views.text(value, 12f, colors.accent).apply {
            typeface = Typeface.MONOSPACE
            setTextIsSelectable(true)
            textDirection = View.TEXT_DIRECTION_LTR
            background = views.rounded(colors.inputBackground, colors.cardBorder, 6)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4)
                }
        }

    private fun copyToClipboard(
        label: String,
        value: String,
    ) {
        val clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        clipboard?.setPrimaryClip(ClipData.newPlainText(label, value))
        activity.showPill(string(R.string.team_sources_copied))
        activity.render()
    }

    private fun badge(
        label: String,
        bgColor: Int,
        borderColor: Int,
        textColor: Int,
    ): TextView =
        views.word(label, 11f, textColor, bold = true).apply {
            background = views.rounded(bgColor, borderColor, 6)
            setPadding(dp(8), dp(2), dp(8), dp(2))
            gravity = Gravity.CENTER_VERTICAL
        }
}
