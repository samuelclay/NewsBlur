package com.newsblur.team

import android.content.ActivityNotFoundException
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.text.InputType
import android.text.method.LinkMovementMethod
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.net.toUri
import androidx.core.text.HtmlCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * TeamSearchAIViews.kt: Step 22 (Search and AI, Section 16) Android UI tab inside TeamDialogActivity.kt.
 * Renders seven themed cards (Light, Sepia/Sapia, Dark, Black via AiClassifierPalette.Colors,
 * TeamSheetViews, and TeamAlertsViews.themedSwitch — zero raw hex colors):
 *  1. Team Archive Search & Saved Searches (search bar, folder/days/transcripts filters, Save search
 *     dialog, pinned/shared saved search chips, results list with one-tap Translate)
 *  2. Ask AI Across a Team Folder (folder picker, 7d/14d/30d chips, question input, Ask AI button,
 *     answer card with BYOK badge & citations, shared Q&A history)
 *  3. Company, Person & Topic Trackers (kind chips, tracker cards with alias chips & 7-day counts,
 *     Matches dialog, Add/Edit dialog, Delete)
 *  4. Shared AI Prompt Filters (folder selector, Focus/Hide chips, prompt input, include-images
 *     switch, list & delete)
 *  5. Team Story Translation (story hash input / prefilled from search hit, language picker, cached
 *     badge, translated title & body)
 *  6. Pooled AI & Listen Usage (7d/30d/90d chips, AI & Listen KPI summaries + progress bars +
 *     per-teammate breakdown rows)
 *  7. Bring Your Own AI Keys (write-only privacy note, Anthropic/OpenAI/Google Gemini/xAI cards with
 *     masked hint, Test key status, Add/Update dialog, Remove confirmation)
 */
class TeamSearchAIViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private var loadJob: Job? = null
    private var searchJob: Job? = null
    private var askJob: Job? = null
    private var translateJob: Job? = null
    private var translateListJob: Job? = null
    private var usageJob: Job? = null
    private var loading = false

    // Loaded server state.
    var savedSearches: List<TeamSavedSearch>? = null
        private set
    var searchPayload: TeamArchiveSearchPayload? = null
        private set
    var askHistory: List<TeamFolderAskEntry>? = null
        private set
    var trackers: List<TeamEntityTracker>? = null
        private set
    var promptFilters: List<TeamPromptFilter>? = null
        private set
    var canEditPromptFilters: Boolean = true
        private set
    var supportedLanguages: List<TeamTranslationLanguage> = TeamSearchAIRules.DEFAULT_LANGUAGES
        private set
    var cachedTranslations: List<TeamStoryTranslation> = emptyList()
        private set
    var translationResult: TeamStoryTranslationRunResult? = null
        private set
    var usageBreakdown: TeamUsageBreakdown? = null
        private set
    var aiKeysData: TeamAIKeysPayload? = null
        private set

    // Card 1: Archive Search & Saved Searches state.
    private var searchQueryDraft = ""
    private var searchFolderId: Long? = null
    private var searchDays: Int? = null
    private var searchIncludeTranscripts = true
    private var searchBusy = false
    private var searchHasSearched = false
    private var searchError: String? = null
    private var savedSearchBusy = false

    // Card 2: Ask AI Across a Team Folder state.
    private var askFolderId: Long? = null
    private var askDays: Int = 7
    private var askQuestionDraft = ""
    private var askBusy = false
    private var selectedAskId: Long? = null
    private var askError: String? = null

    // Card 3: Entity Trackers state.
    private var trackerKindFilter = TeamSearchAIRules.ENTITY_ALL
    private var trackersBusy = false
    private var trackersError: String? = null

    // Card 4: Shared AI Prompt Filters state.
    private var promptFolderId: Long? = null
    private var promptClassifierType = TeamSearchAIRules.CLASSIFIER_FOCUS
    private var promptTextDraft = ""
    private var promptIncludeImages = false
    private var promptBusy = false
    private var promptError: String? = null

    // Card 5: Team Story Translation state.
    private var translateStoryHashDraft = ""
    private var translateFeedId: Long? = null
    private var translateStoryTitle: String? = null
    private var translateTargetLanguage = "es"
    private var translateBusy = false
    private var translateError: String? = null
    private var scrollToTranslationOnRender = false

    // Card 6: Pooled AI & Listen Usage state.
    private var usageDays: Int = 30
    private var usageLoading = false
    private var usageError: String? = null

    // Card 7: BYOK state.
    private var byokBusyProvider: String? = null
    private var byokTestingProvider: String? = null
    private var byokError: String? = null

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

    private fun concreteFolders(): List<TeamListedFolder> = teamFolders().filter { !it.root && it.id != null }

    private fun folderDisplayName(
        folderId: Long?,
        allLabelRes: Int = R.string.team_search_ai_all_folders,
    ): String {
        if (folderId == null) return string(allLabelRes)
        val folder = teamFolders().firstOrNull { it.id == folderId }
        if (folder != null) {
            return if (folder.root) {
                string(allLabelRes)
            } else {
                folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
            }
        }
        return activity.folderTitle(folderId) ?: string(allLabelRes)
    }

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        searchJob?.cancel()
        searchJob = null
        askJob?.cancel()
        askJob = null
        translateJob?.cancel()
        translateJob = null
        translateListJob?.cancel()
        translateListJob = null
        usageJob?.cancel()
        usageJob = null
        loading = false
        savedSearches = null
        searchPayload = null
        askHistory = null
        trackers = null
        promptFilters = null
        canEditPromptFilters = true
        supportedLanguages = TeamSearchAIRules.DEFAULT_LANGUAGES
        cachedTranslations = emptyList()
        translationResult = null
        usageBreakdown = null
        aiKeysData = null
        searchQueryDraft = ""
        searchFolderId = null
        searchDays = null
        searchIncludeTranscripts = true
        searchBusy = false
        searchHasSearched = false
        searchError = null
        savedSearchBusy = false
        askFolderId = null
        askDays = 7
        askQuestionDraft = ""
        askBusy = false
        selectedAskId = null
        askError = null
        trackerKindFilter = TeamSearchAIRules.ENTITY_ALL
        trackersBusy = false
        trackersError = null
        promptFolderId = null
        promptClassifierType = TeamSearchAIRules.CLASSIFIER_FOCUS
        promptTextDraft = ""
        promptIncludeImages = false
        promptBusy = false
        promptError = null
        translateStoryHashDraft = ""
        translateFeedId = null
        translateStoryTitle = null
        translateTargetLanguage = "es"
        translateBusy = false
        translateError = null
        scrollToTranslationOnRender = false
        usageDays = 30
        usageLoading = false
        usageError = null
        byokBusyProvider = null
        byokTestingProvider = null
        byokError = null
    }

    /** Loads all Step 22 Search & AI card payloads in parallel when the tab is shown. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadJob =
            activity.lifecycleScope.launch {
                val savedDeferred = async { activity.send(TeamSearchAIRequests.listSavedSearches(teamId)) }
                val askDeferred = async { activity.send(TeamSearchAIRequests.listFolderAskHistory(teamId)) }
                val trackersDeferred = async { activity.send(TeamSearchAIRequests.listEntityTrackers(teamId)) }
                val promptsDeferred = async { activity.send(TeamSearchAIRequests.listPromptFilters(teamId)) }
                val translateDeferred =
                    async { activity.send(TeamSearchAIRequests.listTranslations(teamId, translateStoryHashDraft)) }
                val usageDeferred = async { activity.send(TeamSearchAIRequests.getUsageBreakdown(teamId, usageDays)) }
                val keysDeferred = async { activity.send(TeamSearchAIRequests.listAIKeys(teamId)) }

                val savedAns = savedDeferred.await()
                val askAns = askDeferred.await()
                val trackersAns = trackersDeferred.await()
                val promptsAns = promptsDeferred.await()
                val translateAns = translateDeferred.await()
                val usageAns = usageDeferred.await()
                val keysAns = keysDeferred.await()
                loading = false
                if (activity.team?.id != teamId) return@launch

                if (savedAns.ok) {
                    savedSearches = TeamSavedSearch.listFrom(savedAns.body)
                }
                if (askAns.ok) {
                    val loaded = TeamFolderAskEntry.listFrom(askAns.body)
                    askHistory = loaded
                    if (selectedAskId == null || loaded.none { it.id == selectedAskId }) {
                        selectedAskId = loaded.firstOrNull()?.id
                    }
                    askError = null
                }
                if (trackersAns.ok) {
                    trackers = TeamEntityTracker.listFrom(trackersAns.body)
                    trackersError = null
                }
                if (promptsAns.ok) {
                    TeamPromptFiltersPayload.from(promptsAns.body)?.let { payload ->
                        promptFilters = payload.filters
                        canEditPromptFilters = payload.canEdit
                        promptError = null
                    }
                }
                if (translateAns.ok) {
                    TeamStoryTranslationListPayload.from(translateAns.body)?.let { payload ->
                        supportedLanguages = payload.languages
                        cachedTranslations = payload.translations
                    }
                }
                if (usageAns.ok) {
                    usageBreakdown = TeamUsageBreakdown.fromBody(usageAns.body)
                    usageError = null
                }
                if (keysAns.ok) {
                    aiKeysData = TeamAIKeysPayload.fromBody(keysAns.body)
                    byokError = null
                }
                ensureDefaultPromptFolder()
                activity.render()
            }
    }

    private fun ensureDefaultPromptFolder() {
        val available = concreteFolders()
        if (available.isEmpty()) return
        if (promptFolderId == null || available.none { it.id == promptFolderId }) {
            promptFolderId = available.first().id
        }
    }

    fun render(content: LinearLayout) {
        ensureDefaultPromptFolder()
        renderArchiveSearchCard(content)
        renderFolderAskCard(content)
        renderTrackersCard(content)
        renderPromptFiltersCard(content)
        val translateCard = renderTranslationCard(content)
        renderUsageCard(content)
        renderByokCard(content)

        if (scrollToTranslationOnRender) {
            scrollToTranslationOnRender = false
            translateCard.post { activity.scrollContentTo(translateCard.top) }
        }
    }

    // ===== 1. Team Archive Search & Shared Saved Searches =====

    private fun renderArchiveSearchCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_archive_group))
        views.notice(
            group,
            string(R.string.team_search_ai_archive_privacy_title),
            string(R.string.team_search_ai_archive_privacy_body),
            warning = false,
        )

        val editable = isTeamActive()
        val searchRow = views.row(group, null)
        val queryInput =
            views.input(searchQueryDraft, R.string.team_search_ai_archive_query_hint) { typed ->
                searchQueryDraft = typed
            }.apply {
                tag = "search_ai_archive_query"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = !searchBusy
            }
        searchRow.addView(queryInput)

        // Folder scope picker.
        val folderPicker =
            views.picker(folderDisplayName(searchFolderId), enabled = !searchBusy) {
                pickTeamFolderDialog(includeAll = true, currentFolderId = searchFolderId) { picked ->
                    searchFolderId = picked
                    activity.render()
                }
            }
        searchRow.addView(
            folderPicker,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(6)
            },
        )

        // Date window chips: All time, 7d, 30d, 90d.
        views.chips(
            searchRow,
            TeamSearchAIRules.SEARCH_DAY_OPTIONS.map { option ->
                val label =
                    if (option == null) {
                        string(R.string.team_search_ai_days_all)
                    } else {
                        string(R.string.team_search_ai_days_short, option)
                    }
                TeamSheetViews.ChipItem(label, searchDays == option, !searchBusy) { checked ->
                    if (checked && searchDays != option) {
                        searchDays = option
                        if (searchHasSearched && searchQueryDraft.isNotBlank()) {
                            runArchiveSearch()
                        } else {
                            activity.render()
                        }
                    }
                }
            },
            activity.dark,
            single = true,
        )

        // Include transcripts toggle.
        searchRow.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_search_ai_archive_include_transcripts),
                searchIncludeTranscripts,
                !searchBusy,
            ) { checked ->
                searchIncludeTranscripts = checked
                if (searchHasSearched && searchQueryDraft.isNotBlank()) {
                    runArchiveSearch()
                }
            },
        )

        val actionButtons = mutableListOf<View>()
        actionButtons +=
            views.button(
                if (searchBusy) string(R.string.team_search_ai_archive_searching) else string(R.string.team_search_ai_archive_search_button),
                TeamSheetViews.Kind.MAIN,
                enabled = !searchBusy,
            ) { runArchiveSearch() }
        if (editable) {
            actionButtons +=
                views.button(string(R.string.team_search_ai_archive_save_button), enabled = !savedSearchBusy) {
                    showSavedSearchDialog(
                        existing = null,
                        prefillQuery = searchQueryDraft,
                        prefillFolderId = searchFolderId,
                        prefillIncludeTranscripts = searchIncludeTranscripts,
                    )
                }
        }
        if (searchQueryDraft.isNotBlank() || searchHasSearched) {
            actionButtons +=
                views.button(string(R.string.team_search_ai_clear), enabled = !searchBusy) {
                    searchQueryDraft = ""
                    searchPayload = null
                    searchHasSearched = false
                    searchError = null
                    activity.render()
                }
        }
        views.buttons(searchRow, *actionButtons.toTypedArray())
        searchError?.let { searchRow.addView(views.error(it)) }

        // Shared saved searches sub-section.
        val savedRow = views.row(group, string(R.string.team_search_ai_saved_heading))
        val saved = savedSearches
        when {
            saved == null && loading -> savedRow.addView(views.secondary(string(R.string.team_loading)))
            saved.isNullOrEmpty() -> savedRow.addView(views.secondary(string(R.string.team_search_ai_saved_empty)))
            else -> {
                // One-tap chips for all saved searches (pinned first as returned by server).
                views.chips(
                    savedRow,
                    saved.map { item ->
                        val note = if (item.pinned) string(R.string.team_search_ai_saved_pinned_badge) else null
                        val isActive =
                            searchHasSearched &&
                                searchQueryDraft.equals(item.query, ignoreCase = true) &&
                                searchFolderId == item.folderId
                        TeamSheetViews.ChipItem(item.name, isActive, !searchBusy, note = note) { _ ->
                            applyAndRunSavedSearch(item)
                        }
                    },
                    activity.dark,
                    single = false,
                )
                saved.forEach { item ->
                    val box = surfaceBox()
                    val headPieces = mutableListOf<View>(views.fill(item.name, 14f, bold = true))
                    if (item.pinned) {
                        headPieces += badge(string(R.string.team_search_ai_saved_pinned_badge), colors.focusBackground, colors.accent, colors.focusText)
                    }
                    box.addView(views.line(*headPieces.toTypedArray()))
                    val metaParts = mutableListOf(item.query)
                    item.folderTitle?.takeIf { it.isNotBlank() }?.let { metaParts += it }
                    item.createdBy?.takeIf { it.isNotBlank() }?.let { metaParts += it }
                    box.addView(views.secondary(metaParts.joinToString(" · ")).apply { setPadding(0, dp(2), 0, 0) })
                    val rowButtons = mutableListOf<View>()
                    rowButtons +=
                        views.action(string(R.string.team_search_ai_run), item.name, !searchBusy) {
                            applyAndRunSavedSearch(item)
                        }
                    if (editable) {
                        rowButtons +=
                            views.action(string(R.string.team_search_ai_edit), item.name, !savedSearchBusy) {
                                showSavedSearchDialog(existing = item)
                            }
                        rowButtons +=
                            views.action(string(R.string.team_search_ai_delete), item.name, !savedSearchBusy) {
                                confirmDeleteSavedSearch(item)
                            }
                    }
                    box.addView(views.line(*rowButtons.toTypedArray()))
                    savedRow.addView(box, surfaceBoxParams())
                }
            }
        }

        // Archive search results sub-section.
        val resultsRow = views.row(group, null)
        val payload = searchPayload
        when {
            searchBusy -> resultsRow.addView(views.secondary(string(R.string.team_search_ai_archive_searching)))
            !searchHasSearched -> resultsRow.addView(views.secondary(string(R.string.team_search_ai_archive_prompt)))
            payload == null || payload.totalHits == 0 ->
                resultsRow.addView(views.secondary(string(R.string.team_search_ai_archive_empty)))
            else -> {
                resultsRow.addView(
                    views.text(
                        string(R.string.team_search_ai_archive_summary, payload.totalStories, payload.totalTranscripts),
                        13f,
                        colors.textSecondary,
                        bold = true,
                    ),
                )
                if (payload.stories.isNotEmpty()) {
                    resultsRow.addView(fieldLabel(R.string.team_search_ai_archive_stories_heading))
                    payload.stories.forEach { hit ->
                        val box = surfaceBox()
                        box.addView(views.text(hit.title, 14f, bold = true))
                        val meta =
                            listOfNotNull(
                                hit.feedTitle.takeIf { it.isNotBlank() },
                                hit.author.takeIf { it.isNotBlank() },
                                hit.publishedAt?.let { views.moment(it * 1000L) }?.takeIf { it.isNotBlank() },
                            ).joinToString(" · ")
                        if (meta.isNotBlank()) {
                            box.addView(views.secondary(meta).apply { setPadding(0, dp(2), 0, 0) })
                        }
                        if (hit.snippet.isNotBlank()) {
                            box.addView(views.text(hit.snippet, 13f, colors.textPrimary).apply { setPadding(0, dp(4), 0, 0) })
                        }
                        val actions = mutableListOf<View>()
                        if (editable) {
                            actions +=
                                views.action(string(R.string.team_search_ai_translate_story), hit.title, !translateBusy) {
                                    prefillAndTranslateStory(hit.storyHash, hit.feedId, hit.title)
                                }
                        }
                        if (isHttpUrl(hit.permalink)) {
                            actions +=
                                views.action(string(R.string.team_search_ai_open_story), hit.title, true) {
                                    openPermalink(hit.permalink)
                                }
                        }
                        if (actions.isNotEmpty()) {
                            box.addView(views.line(*actions.toTypedArray()))
                        }
                        resultsRow.addView(box, surfaceBoxParams())
                    }
                }
                if (payload.transcripts.isNotEmpty()) {
                    resultsRow.addView(fieldLabel(R.string.team_search_ai_archive_transcripts_heading))
                    payload.transcripts.forEach { tr ->
                        val box = surfaceBox()
                        val titlePieces =
                            mutableListOf<View>(
                                views.fill(tr.storyTitle.ifBlank { tr.storyHash }, 14f, bold = true),
                                badge(
                                    string(TeamSourceRules.sourceKindLabelRes(tr.mediaKind)),
                                    colors.billingBackground,
                                    colors.billingBorder,
                                    colors.textPrimary,
                                ),
                            )
                        tr.matchedTimestamp?.takeIf { it.isNotBlank() }?.let { ts ->
                            titlePieces +=
                                badge(
                                    string(R.string.team_sources_transcripts_timestamp_at, ts),
                                    colors.focusBackground,
                                    colors.accent,
                                    colors.focusText,
                                )
                        }
                        box.addView(views.line(*titlePieces.toTypedArray()))
                        if (tr.snippet.isNotBlank()) {
                            box.addView(views.text(tr.snippet, 13f, colors.textPrimary).apply { setPadding(0, dp(4), 0, 0) })
                        }
                        if (isHttpUrl(tr.storyPermalink)) {
                            box.addView(
                                views.line(
                                    views.action(string(R.string.team_search_ai_open_story), tr.storyTitle, true) {
                                        openPermalink(tr.storyPermalink)
                                    },
                                ),
                            )
                        }
                        resultsRow.addView(box, surfaceBoxParams())
                    }
                }
            }
        }
    }

    private fun applyAndRunSavedSearch(item: TeamSavedSearch) {
        searchQueryDraft = item.query
        searchFolderId = item.folderId
        searchIncludeTranscripts = item.includeTranscripts
        runArchiveSearch()
    }

    private fun runArchiveSearch() {
        val teamId = activity.team?.id ?: return
        val q = TeamSearchAIRules.collapseWhitespace(searchQueryDraft)
        if (q.isEmpty()) {
            searchError = string(R.string.team_search_ai_error_saved_search_query)
            activity.render()
            return
        }
        searchJob?.cancel()
        searchBusy = true
        searchHasSearched = true
        searchError = null
        activity.render()
        searchJob =
            activity.lifecycleScope.launch {
                val ans =
                    activity.send(
                        TeamSearchAIRequests.searchArchive(
                            teamId = teamId,
                            query = q,
                            folderId = searchFolderId,
                            days = searchDays,
                            includeTranscripts = searchIncludeTranscripts,
                        ),
                    )
                searchBusy = false
                if (activity.team?.id != teamId) return@launch
                if (ans.ok) {
                    searchPayload = TeamArchiveSearchPayload.from(ans.body)
                    searchError = null
                } else {
                    searchError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun showSavedSearchDialog(
        existing: TeamSavedSearch?,
        prefillQuery: String = "",
        prefillFolderId: Long? = null,
        prefillIncludeTranscripts: Boolean = true,
    ) {
        val teamId = activity.team?.id ?: return
        var draft =
            existing?.toDraft()
                ?: TeamSavedSearchDraft(
                    name = "",
                    query = prefillQuery,
                    folderId = prefillFolderId,
                    includeTranscripts = prefillIncludeTranscripts,
                    pinned = false,
                )
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_search_ai_saved_field_name))
            body.addView(
                views.input(draft.name, R.string.team_search_ai_saved_field_name_hint) { draft = draft.copy(name = it) }.apply {
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_search_ai_saved_field_query))
            body.addView(
                views.input(draft.query, R.string.team_search_ai_saved_field_query_hint) { draft = draft.copy(query = it) }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_search_ai_saved_field_folder))
            body.addView(
                views.picker(folderDisplayName(draft.folderId), enabled = !saving) {
                    pickTeamFolderDialog(includeAll = true, currentFolderId = draft.folderId) { picked ->
                        draft = draft.copy(folderId = picked)
                        rebuild()
                    }
                },
            )
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_archive_include_transcripts),
                    draft.includeTranscripts,
                    !saving,
                ) { draft = draft.copy(includeTranscripts = it) },
            )
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_saved_field_pinned),
                    draft.pinned,
                    !saving,
                ) { draft = draft.copy(pinned = it) },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(
                    if (existing == null) R.string.team_search_ai_saved_dialog_add_title else R.string.team_search_ai_saved_dialog_edit_title,
                ).setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamSearchAIRules.validateSavedSearch(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                savedSearchBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.saveSavedSearch(teamId, draft))
                    saving = false
                    savedSearchBusy = false
                    if (ans.ok) {
                        savedSearches = TeamSavedSearch.listFrom(ans.body)
                        activity.showPill(string(R.string.team_search_ai_saved_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteSavedSearch(item: TeamSavedSearch) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_saved_delete_title)
            .setMessage(string(R.string.team_search_ai_saved_delete_confirm, item.name))
            .setPositiveButton(R.string.team_search_ai_delete) { _, _ ->
                savedSearchBusy = true
                activity.render()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.deleteSavedSearch(teamId, item.id))
                    savedSearchBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (ans.ok) {
                        savedSearches = TeamSavedSearch.listFrom(ans.body)
                        activity.showPill(string(R.string.team_search_ai_saved_deleted))
                        activity.markActivityStale()
                    } else {
                        searchError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 2. Ask AI Across a Team Folder =====

    private fun renderFolderAskCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_ask_group))
        val editable = isTeamActive()
        val formRow = views.row(group, null, string(R.string.team_search_ai_ask_hint))

        // Folder scope picker.
        formRow.addView(
            views.picker(folderDisplayName(askFolderId), enabled = !askBusy) {
                pickTeamFolderDialog(includeAll = true, currentFolderId = askFolderId) { picked ->
                    askFolderId = picked
                    activity.render()
                }
            },
        )

        // 7d / 14d / 30d window chips.
        views.chips(
            formRow,
            TeamSearchAIRules.ASK_DAY_OPTIONS.map { d ->
                TeamSheetViews.ChipItem(string(R.string.team_search_ai_days_short, d), askDays == d, !askBusy) { checked ->
                    if (checked && askDays != d) {
                        askDays = d
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        // Question input.
        val questionInput =
            views.input(askQuestionDraft, R.string.team_search_ai_ask_question_hint, lines = 2) { typed ->
                askQuestionDraft = typed
            }.apply {
                tag = "search_ai_ask_question"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                isEnabled = editable && !askBusy
            }
        formRow.addView(questionInput)

        views.buttons(
            formRow,
            views.button(
                if (askBusy) string(R.string.team_search_ai_ask_asking) else string(R.string.team_search_ai_ask_button),
                TeamSheetViews.Kind.MAIN,
                enabled = editable && !askBusy,
            ) { runFolderAsk() },
        )
        askError?.let { formRow.addView(views.error(it)) }

        // Selected / latest Answer card + Shared Q&A history.
        val history = askHistory
        val answerRow = views.row(group, null)
        when {
            history == null && loading -> answerRow.addView(views.secondary(string(R.string.team_loading)))
            history.isNullOrEmpty() -> answerRow.addView(views.secondary(string(R.string.team_search_ai_ask_empty)))
            else -> {
                val selected = history.firstOrNull { it.id == selectedAskId } ?: history.first()
                val answerBox = surfaceBox()
                val headerPieces = mutableListOf<View>(views.fill(selected.question, 15f, bold = true))
                if (selected.usedByok) {
                    headerPieces += badge(string(R.string.team_search_ai_byok_badge), colors.focusBackground, colors.accent, colors.focusText)
                }
                if (selected.model.isNotBlank()) {
                    headerPieces += badge(selected.model, colors.neutralBackground, colors.cardBorder, colors.neutralText)
                }
                answerBox.addView(views.line(*headerPieces.toTypedArray()))

                val scopeMeta =
                    listOfNotNull(
                        selected.folderTitle.takeIf { it.isNotBlank() },
                        string(R.string.team_search_ai_days_short, selected.days),
                        selected.askedBy?.let { string(R.string.team_search_ai_ask_asked_by, it) },
                    ).joinToString(" · ")
                answerBox.addView(
                    views.secondary(string(R.string.team_search_ai_ask_meta, selected.storyCount, scopeMeta)).apply {
                        setPadding(0, dp(3), 0, dp(6))
                    },
                )

                val renderedBody: CharSequence =
                    if (selected.answerHtml.isNotBlank()) {
                        HtmlCompat.fromHtml(selected.answerHtml, HtmlCompat.FROM_HTML_MODE_COMPACT)
                    } else {
                        selected.answerText
                    }
                answerBox.addView(
                    views.text(renderedBody, 14f, colors.textPrimary).apply {
                        setLinkTextColor(colors.accent)
                        movementMethod = LinkMovementMethod.getInstance()
                        setTextIsSelectable(true)
                    },
                )

                if (selected.citations.isNotEmpty()) {
                    answerBox.addView(fieldLabel(R.string.team_search_ai_ask_citations_heading))
                    selected.citations.forEachIndexed { idx, cite ->
                        val citeBox =
                            LinearLayout(activity).apply {
                                orientation = LinearLayout.VERTICAL
                                background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
                                setPadding(dp(8), dp(6), dp(8), dp(6))
                            }
                        citeBox.addView(views.text(string(R.string.team_search_ai_ask_citation_item, idx + 1, cite.title), 13f, bold = true))
                        if (cite.feedTitle.isNotBlank()) {
                            citeBox.addView(views.secondary(cite.feedTitle))
                        }
                        val citeActions = mutableListOf<View>()
                        if (editable && cite.storyHash.isNotBlank()) {
                            citeActions +=
                                views.action(string(R.string.team_search_ai_translate_story), cite.title, !translateBusy) {
                                    prefillAndTranslateStory(cite.storyHash, null, cite.title)
                                }
                        }
                        if (isHttpUrl(cite.permalink)) {
                            citeActions +=
                                views.action(string(R.string.team_search_ai_open_story), cite.title, true) {
                                    openPermalink(cite.permalink)
                                }
                        }
                        if (citeActions.isNotEmpty()) {
                            citeBox.addView(views.line(*citeActions.toTypedArray()))
                        }
                        answerBox.addView(citeBox, surfaceBoxParams())
                    }
                }
                answerRow.addView(answerBox, surfaceBoxParams())

                // Shared Q&A history rows.
                val historyRow = views.row(group, string(R.string.team_search_ai_ask_history_heading))
                history.forEach { entry ->
                    val isSelected = entry.id == selected.id
                    val itemBox =
                        LinearLayout(activity).apply {
                            orientation = LinearLayout.VERTICAL
                            background =
                                if (isSelected) {
                                    views.rounded(colors.focusBackground, colors.accent, 8)
                                } else {
                                    views.rounded(colors.inputBackground, colors.cardBorder, 8)
                                }
                            setPadding(dp(10), dp(8), dp(10), dp(8))
                            isClickable = true
                            isFocusable = true
                            setOnClickListener {
                                selectedAskId = entry.id
                                activity.render()
                            }
                        }
                    val topPieces = mutableListOf<View>(views.fill(entry.question, 14f, bold = true))
                    if (entry.usedByok) {
                        topPieces += badge(string(R.string.team_search_ai_byok_badge), colors.focusBackground, colors.accent, colors.focusText)
                    }
                    itemBox.addView(views.line(*topPieces.toTypedArray()))
                    val metaLine =
                        listOfNotNull(
                            entry.folderTitle.takeIf { it.isNotBlank() },
                            string(R.string.team_search_ai_days_short, entry.days),
                            entry.askedBy,
                            entry.createdAt?.let { views.moment(it * 1000L) }?.takeIf { it.isNotBlank() },
                        ).joinToString(" · ")
                    itemBox.addView(views.secondary(metaLine).apply { setPadding(0, dp(2), 0, 0) })
                    if (editable) {
                        itemBox.addView(
                            views.line(
                                views.action(string(R.string.team_search_ai_delete), entry.question, !askBusy) {
                                    confirmDeleteAsk(entry)
                                },
                            ),
                        )
                    }
                    historyRow.addView(itemBox, surfaceBoxParams())
                }
            }
        }
    }

    private fun runFolderAsk() {
        val teamId = activity.team?.id ?: return
        val check = TeamSearchAIRules.validateAskQuestion(askQuestionDraft)
        if (!check.ok && check.error != null) {
            askError = string(check.error.messageRes)
            activity.render()
            return
        }
        askJob?.cancel()
        askBusy = true
        askError = null
        activity.render()
        askJob =
            activity.lifecycleScope.launch {
                val ans =
                    activity.send(
                        TeamSearchAIRequests.runFolderAsk(
                            teamId = teamId,
                            question = askQuestionDraft,
                            folderId = askFolderId,
                            days = askDays,
                        ),
                    )
                askBusy = false
                if (activity.team?.id != teamId) return@launch
                if (ans.ok) {
                    val created = TeamFolderAskEntry.fromBody(ans.body)
                    val updatedHistory = TeamFolderAskEntry.listFrom(ans.body)
                    askHistory =
                        if (updatedHistory.isNotEmpty()) {
                            updatedHistory
                        } else {
                            listOfNotNull(created) + askHistory.orEmpty()
                        }
                    selectedAskId = created?.id ?: askHistory?.firstOrNull()?.id
                    askQuestionDraft = ""
                    askError = null
                    activity.markActivityStale()
                } else {
                    askError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun confirmDeleteAsk(entry: TeamFolderAskEntry) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_ask_delete_title)
            .setMessage(R.string.team_search_ai_ask_delete_confirm)
            .setPositiveButton(R.string.team_search_ai_delete) { _, _ ->
                askBusy = true
                activity.render()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.deleteFolderAsk(teamId, entry.id))
                    askBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (ans.ok) {
                        val updated = TeamFolderAskEntry.listFrom(ans.body)
                        askHistory = updated
                        if (selectedAskId == entry.id) {
                            selectedAskId = updated.firstOrNull()?.id
                        }
                        activity.showPill(string(R.string.team_search_ai_ask_deleted))
                    } else {
                        askError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 3. Company, Person & Topic Entity Trackers =====

    private fun renderTrackersCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_trackers_group))
        val editable = isTeamActive()
        val headRow = views.row(group, null, string(R.string.team_search_ai_trackers_hint))

        val filterOptions =
            listOf(
                TeamSearchAIRules.ENTITY_ALL to R.string.team_search_ai_trackers_filter_all,
                TeamSearchAIRules.ENTITY_COMPANY to R.string.team_search_ai_trackers_kind_company,
                TeamSearchAIRules.ENTITY_PERSON to R.string.team_search_ai_trackers_kind_person,
                TeamSearchAIRules.ENTITY_TOPIC to R.string.team_search_ai_trackers_kind_topic,
            )
        views.chips(
            headRow,
            filterOptions.map { (kind, labelRes) ->
                TeamSheetViews.ChipItem(string(labelRes), trackerKindFilter == kind, !trackersBusy) { checked ->
                    if (checked && trackerKindFilter != kind) {
                        trackerKindFilter = kind
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        if (editable) {
            views.buttons(
                headRow,
                views.button(string(R.string.team_search_ai_trackers_add_button), TeamSheetViews.Kind.MAIN, enabled = !trackersBusy) {
                    showTrackerDialog(existing = null)
                },
            )
        }
        trackersError?.let { headRow.addView(views.error(it)) }

        val allTrackers = trackers
        val filtered =
            allTrackers?.filter { trackerKindFilter.isEmpty() || it.kind == trackerKindFilter }
        when {
            allTrackers == null && loading ->
                views.row(group, null).addView(views.secondary(string(R.string.team_loading)))
            allTrackers.isNullOrEmpty() ->
                views.row(group, null).addView(views.secondary(string(R.string.team_search_ai_trackers_empty)))
            filtered.isNullOrEmpty() ->
                views.row(group, null).addView(views.secondary(string(R.string.team_search_ai_trackers_empty_filter)))
            else -> {
                val listRow = views.row(group, null)
                filtered.forEach { tracker ->
                    val box = surfaceBox()
                    val titlePieces = mutableListOf<View>(views.fill(tracker.name, 15f, bold = true))
                    titlePieces += entityKindBadge(tracker.kind)
                    if (!tracker.enabled) {
                        titlePieces +=
                            badge(
                                string(R.string.team_search_ai_paused_badge),
                                colors.warningBackground,
                                colors.warningBorder,
                                colors.warningText,
                            )
                    }
                    titlePieces +=
                        badge(
                            plural(R.plurals.team_search_ai_trackers_recent_matches, tracker.recentMatches, tracker.recentMatches),
                            if (tracker.recentMatches > 0) colors.focusBackground else colors.neutralBackground,
                            if (tracker.recentMatches > 0) colors.accent else colors.cardBorder,
                            if (tracker.recentMatches > 0) colors.focusText else colors.neutralText,
                        )
                    box.addView(views.line(*titlePieces.toTypedArray()))

                    val meta =
                        listOfNotNull(
                            tracker.folderTitle?.takeIf { it.isNotBlank() },
                            tracker.notes.takeIf { it.isNotBlank() },
                        ).joinToString(" · ")
                    if (meta.isNotBlank()) {
                        box.addView(views.secondary(meta).apply { setPadding(0, dp(3), 0, 0) })
                    }

                    if (tracker.aliases.isNotEmpty()) {
                        renderReadOnlyChips(box, tracker.aliases)
                    }

                    val actions = mutableListOf<View>()
                    actions +=
                        views.action(string(R.string.team_search_ai_trackers_matches_button), tracker.name, true) {
                            showTrackerMatchesDialog(tracker)
                        }
                    if (editable) {
                        actions +=
                            views.action(string(R.string.team_search_ai_edit), tracker.name, !trackersBusy) {
                                showTrackerDialog(existing = tracker)
                            }
                        actions +=
                            views.action(string(R.string.team_search_ai_delete), tracker.name, !trackersBusy) {
                                confirmDeleteTracker(tracker)
                            }
                    }
                    box.addView(views.line(*actions.toTypedArray()))
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showTrackerDialog(existing: TeamEntityTracker?) {
        val teamId = activity.team?.id ?: return
        var draft = existing?.toDraft() ?: TeamEntityTrackerDraft()
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_search_ai_trackers_field_name))
            body.addView(
                views.input(draft.name, R.string.team_search_ai_trackers_field_name_hint) { draft = draft.copy(name = it) }.apply {
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_search_ai_trackers_field_kind))
            views.chips(
                body,
                TeamSearchAIRules.ENTITY_KINDS.map { kind ->
                    TeamSheetViews.ChipItem(string(TeamSearchAIRules.entityKindLabelRes(kind)), draft.kind == kind, !saving) { checked ->
                        if (checked) {
                            draft = draft.copy(kind = kind)
                        }
                    }
                },
                activity.dark,
                single = true,
            )
            body.addView(fieldLabel(R.string.team_search_ai_trackers_field_aliases))
            val aliasCountView = views.secondary("").apply { setPadding(0, dp(2), 0, 0) }
            val updateAliasCount = { raw: String ->
                val count = TeamSearchAIRules.parseAliases(raw).size
                aliasCountView.visibility = if (count > 0) View.VISIBLE else View.GONE
                if (count > 0) {
                    aliasCountView.text = plural(R.plurals.team_search_ai_trackers_alias_count, count, count)
                }
            }
            body.addView(
                views.input(draft.aliasesText, R.string.team_search_ai_trackers_field_aliases_hint, lines = 2) { typed ->
                    draft = draft.copy(aliasesText = typed)
                    updateAliasCount(typed)
                }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            updateAliasCount(draft.aliasesText)
            body.addView(aliasCountView)

            body.addView(fieldLabel(R.string.team_search_ai_saved_field_folder))
            body.addView(
                views.picker(folderDisplayName(draft.folderId), enabled = !saving) {
                    pickTeamFolderDialog(includeAll = true, currentFolderId = draft.folderId) { picked ->
                        draft = draft.copy(folderId = picked)
                        rebuild()
                    }
                },
            )
            body.addView(fieldLabel(R.string.team_search_ai_trackers_field_notes))
            body.addView(
                views.input(draft.notes, R.string.team_search_ai_trackers_field_notes_hint, lines = 2) { draft = draft.copy(notes = it) }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = !saving
                },
            )
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_trackers_field_enabled),
                    draft.enabled,
                    !saving,
                ) { draft = draft.copy(enabled = it) },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(
                    if (existing == null) R.string.team_search_ai_trackers_dialog_add_title else R.string.team_search_ai_trackers_dialog_edit_title,
                ).setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamSearchAIRules.validateEntityTracker(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                trackersBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.saveEntityTracker(teamId, draft))
                    saving = false
                    trackersBusy = false
                    if (ans.ok) {
                        trackers = TeamEntityTracker.listFrom(ans.body)
                        activity.showPill(string(R.string.team_search_ai_trackers_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteTracker(tracker: TeamEntityTracker) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_trackers_delete_title)
            .setMessage(string(R.string.team_search_ai_trackers_delete_confirm, tracker.name))
            .setPositiveButton(R.string.team_search_ai_delete) { _, _ ->
                trackersBusy = true
                activity.render()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.deleteEntityTracker(teamId, tracker.id))
                    trackersBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (ans.ok) {
                        trackers = TeamEntityTracker.listFrom(ans.body)
                        activity.showPill(string(R.string.team_search_ai_trackers_deleted))
                        activity.markActivityStale()
                    } else {
                        trackersError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun showTrackerMatchesDialog(tracker: TeamEntityTracker) {
        val teamId = activity.team?.id ?: return
        var days = 30
        var matchesLoading = true
        var payload: TeamEntityMatchesPayload? = null
        var loadError: String? = null
        var fetchJob: Job? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        var dialogRef: AlertDialog? = null

        lateinit var rebuild: () -> Unit
        lateinit var fetchMatches: () -> Unit

        fetchMatches = {
            fetchJob?.cancel()
            matchesLoading = true
            loadError = null
            rebuild()
            fetchJob =
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.getEntityTrackerMatches(teamId, tracker.id, days))
                    matchesLoading = false
                    if (ans.ok) {
                        payload = TeamEntityMatchesPayload.from(ans.body)
                        loadError = null
                    } else {
                        loadError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    rebuild()
                }
        }

        rebuild = {
            body.removeAllViews()
            views.chips(
                body,
                TeamSearchAIRules.TRACKER_MATCH_DAY_OPTIONS.map { d ->
                    TeamSheetViews.ChipItem(string(R.string.team_search_ai_days_short, d), days == d, !matchesLoading) { checked ->
                        if (checked && days != d) {
                            days = d
                            fetchMatches()
                        }
                    }
                },
                activity.dark,
                single = true,
            )
            when {
                matchesLoading -> body.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(8), 0, 0) })
                loadError != null -> body.addView(views.error(loadError!!))
                payload == null || payload!!.matches.isEmpty() ->
                    body.addView(
                        views.secondary(string(R.string.team_search_ai_trackers_matches_empty, tracker.name, days)).apply {
                            setPadding(0, dp(8), 0, 0)
                        },
                    )
                else -> {
                    val editable = isTeamActive()
                    payload!!.matches.forEach { hit ->
                        val box = surfaceBox()
                        val headPieces = mutableListOf<View>(views.fill(hit.title, 14f, bold = true))
                        if (hit.matchedTerm.isNotBlank()) {
                            headPieces +=
                                badge(
                                    string(R.string.team_search_ai_trackers_matched_term, hit.matchedTerm),
                                    colors.matchBackground,
                                    colors.matchBorder,
                                    colors.matchText,
                                )
                        }
                        box.addView(views.line(*headPieces.toTypedArray()))
                        val meta =
                            listOfNotNull(
                                hit.feedTitle.takeIf { it.isNotBlank() },
                                hit.publishedAt?.let { views.moment(it * 1000L) }?.takeIf { it.isNotBlank() },
                            ).joinToString(" · ")
                        if (meta.isNotBlank()) {
                            box.addView(views.secondary(meta).apply { setPadding(0, dp(2), 0, 0) })
                        }
                        if (hit.snippet.isNotBlank()) {
                            box.addView(views.text(hit.snippet, 13f, colors.textPrimary).apply { setPadding(0, dp(4), 0, 0) })
                        }
                        val actions = mutableListOf<View>()
                        if (editable) {
                            actions +=
                                views.action(string(R.string.team_search_ai_translate_story), hit.title, !translateBusy) {
                                    dialogRef?.dismiss()
                                    prefillAndTranslateStory(hit.storyHash, hit.feedId, hit.title)
                                }
                        }
                        if (isHttpUrl(hit.permalink)) {
                            actions +=
                                views.action(string(R.string.team_search_ai_open_story), hit.title, true) {
                                    openPermalink(hit.permalink)
                                }
                        }
                        if (actions.isNotEmpty()) {
                            box.addView(views.line(*actions.toTypedArray()))
                        }
                        body.addView(box, surfaceBoxParams())
                    }
                }
            }
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_search_ai_trackers_matches_title, tracker.name))
                .setView(scroll)
                .setPositiveButton(R.string.team_join_close, null)
                .create()
        dialog.setOnDismissListener { fetchJob?.cancel() }
        dialogRef = dialog
        fetchMatches()
        dialog.show()
    }

    // ===== 4. Shared AI Prompt Filters =====

    private fun renderPromptFiltersCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_prompts_group))
        val editable = isTeamActive() && canEditPromptFilters
        val formRow = views.row(group, null, string(R.string.team_search_ai_prompts_hint))

        val availableFolders = concreteFolders()
        if (availableFolders.isEmpty()) {
            formRow.addView(views.secondary(string(R.string.team_search_ai_prompts_no_folders)))
        } else {
            formRow.addView(fieldLabel(R.string.team_search_ai_prompts_folder_label))
            formRow.addView(
                views.picker(folderDisplayName(promptFolderId, R.string.team_search_ai_choose_folder), enabled = editable && !promptBusy) {
                    pickConcreteFolderDialog(availableFolders, promptFolderId) { picked ->
                        promptFolderId = picked
                        activity.render()
                    }
                },
            )
            views.chips(
                formRow,
                listOf(
                    TeamSheetViews.ChipItem(
                        string(R.string.team_search_ai_prompts_type_focus),
                        promptClassifierType == TeamSearchAIRules.CLASSIFIER_FOCUS,
                        editable && !promptBusy,
                    ) { checked ->
                        if (checked && promptClassifierType != TeamSearchAIRules.CLASSIFIER_FOCUS) {
                            promptClassifierType = TeamSearchAIRules.CLASSIFIER_FOCUS
                            activity.render()
                        }
                    },
                    TeamSheetViews.ChipItem(
                        string(R.string.team_search_ai_prompts_type_hide),
                        promptClassifierType == TeamSearchAIRules.CLASSIFIER_HIDDEN,
                        editable && !promptBusy,
                    ) { checked ->
                        if (checked && promptClassifierType != TeamSearchAIRules.CLASSIFIER_HIDDEN) {
                            promptClassifierType = TeamSearchAIRules.CLASSIFIER_HIDDEN
                            activity.render()
                        }
                    },
                ),
                activity.dark,
                single = true,
            )

            val promptInput =
                views.input(promptTextDraft, R.string.team_search_ai_prompts_input_hint, lines = 2) { typed ->
                    promptTextDraft = typed
                }.apply {
                    tag = "search_ai_prompt_input"
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = editable && !promptBusy
                }
            formRow.addView(promptInput)

            formRow.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_prompts_include_images),
                    promptIncludeImages,
                    editable && !promptBusy,
                ) { promptIncludeImages = it },
            )

            views.buttons(
                formRow,
                views.button(
                    if (promptBusy) string(R.string.team_search_ai_prompts_saving) else string(R.string.team_search_ai_prompts_add_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = editable && !promptBusy,
                ) { savePromptFilter() },
            )
        }
        promptError?.let { formRow.addView(views.error(it)) }

        val filters = promptFilters
        val listRow = views.row(group, null)
        when {
            filters == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            filters.isNullOrEmpty() -> listRow.addView(views.secondary(string(R.string.team_search_ai_prompts_empty)))
            else -> {
                filters.forEach { filter ->
                    val box = surfaceBox()
                    val badgePieces = mutableListOf<View>()
                    badgePieces +=
                        if (filter.isHidden) {
                            badge(
                                string(R.string.team_search_ai_prompts_type_hide),
                                colors.hiddenBackground,
                                colors.pausedBorder,
                                colors.hiddenText,
                            )
                        } else {
                            badge(
                                string(R.string.team_search_ai_prompts_type_focus),
                                colors.focusBackground,
                                colors.accent,
                                colors.focusText,
                            )
                        }
                    if (filter.folderTitle.isNotBlank()) {
                        badgePieces += badge(filter.folderTitle, colors.neutralBackground, colors.cardBorder, colors.neutralText)
                    }
                    if (filter.includeImages) {
                        badgePieces +=
                            badge(
                                string(R.string.team_search_ai_prompts_images_badge),
                                colors.billingBackground,
                                colors.billingBorder,
                                colors.textPrimary,
                            )
                    }
                    box.addView(views.line(*badgePieces.toTypedArray()))
                    box.addView(views.text(filter.prompt, 14f, colors.textPrimary).apply { setPadding(0, dp(4), 0, 0) })
                    if (editable) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_search_ai_delete), filter.prompt, !promptBusy) {
                                    confirmDeletePromptFilter(filter)
                                },
                            ),
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun savePromptFilter() {
        val teamId = activity.team?.id ?: return
        val check = TeamSearchAIRules.validatePromptFilter(promptFolderId, promptTextDraft, promptClassifierType)
        if (!check.ok && check.error != null) {
            promptError = string(check.error.messageRes)
            activity.render()
            return
        }
        val fid = promptFolderId ?: return
        promptBusy = true
        promptError = null
        activity.render()
        activity.lifecycleScope.launch {
            val ans =
                activity.send(
                    TeamSearchAIRequests.savePromptFilter(
                        teamId = teamId,
                        folderId = fid,
                        prompt = promptTextDraft,
                        classifierType = promptClassifierType,
                        includeImages = promptIncludeImages,
                    ),
                )
            promptBusy = false
            if (activity.team?.id != teamId) return@launch
            if (ans.ok) {
                promptFilters = TeamPromptFilter.listFrom(ans.body)
                promptTextDraft = ""
                promptIncludeImages = false
                promptError = null
                activity.showPill(string(R.string.team_search_ai_prompts_saved))
                activity.markActivityStale()
            } else {
                promptError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeletePromptFilter(filter: TeamPromptFilter) {
        val teamId = activity.team?.id ?: return
        val folderName = filter.folderTitle.ifBlank { string(R.string.team_activity_a_team_folder) }
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_prompts_delete_title)
            .setMessage(string(R.string.team_search_ai_prompts_delete_confirm, folderName))
            .setPositiveButton(R.string.team_search_ai_delete) { _, _ ->
                promptBusy = true
                activity.render()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.deletePromptFilter(teamId, filter.id))
                    promptBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (ans.ok) {
                        promptFilters = TeamPromptFilter.listFrom(ans.body)
                        activity.showPill(string(R.string.team_search_ai_prompts_deleted))
                        activity.markActivityStale()
                    } else {
                        promptError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 5. Team Story Translation =====

    private fun renderTranslationCard(content: LinearLayout): View {
        val group = views.group(content, string(R.string.team_search_ai_translate_group))
        val editable = isTeamActive()
        val formRow = views.row(group, null, string(R.string.team_search_ai_translate_hint))

        translateStoryTitle?.takeIf { it.isNotBlank() }?.let { storyTitle ->
            formRow.addView(
                views.text(string(R.string.team_search_ai_translate_source_story, storyTitle), 13f, colors.accent, bold = true).apply {
                    setPadding(0, dp(2), 0, dp(4))
                },
            )
        }

        val hashInput =
            views.input(translateStoryHashDraft, R.string.team_search_ai_translate_hash_hint) { typed ->
                if (typed != translateStoryHashDraft) {
                    translateStoryHashDraft = typed
                    translateFeedId = null
                    translateStoryTitle = null
                }
            }.apply {
                tag = "search_ai_translate_hash"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = !translateBusy
            }
        formRow.addView(hashInput)

        formRow.addView(fieldLabel(R.string.team_search_ai_translate_language_label))
        val langLabel = TeamSearchAIRules.languageDisplayName(translateTargetLanguage, supportedLanguages)
        formRow.addView(
            views.picker("$langLabel ($translateTargetLanguage)", enabled = !translateBusy) {
                pickLanguageDialog()
            },
        )

        val buttons = mutableListOf<View>()
        buttons +=
            views.button(
                if (translateBusy) string(R.string.team_search_ai_translate_translating) else string(R.string.team_search_ai_translate_button),
                TeamSheetViews.Kind.MAIN,
                enabled = editable && !translateBusy,
            ) { runStoryTranslation(force = false) }
        if (translationResult != null && editable) {
            buttons +=
                views.button(string(R.string.team_search_ai_translate_retranslate), enabled = !translateBusy) {
                    runStoryTranslation(force = true)
                }
        }
        views.buttons(formRow, *buttons.toTypedArray())
        translateError?.let { formRow.addView(views.error(it)) }

        // Cached language chips for this story hash (instant display).
        if (cachedTranslations.isNotEmpty()) {
            formRow.addView(fieldLabel(R.string.team_search_ai_translate_cached_heading))
            views.chips(
                formRow,
                cachedTranslations.map { tr ->
                    val selected =
                        translationResult?.translation?.storyHash == tr.storyHash &&
                            translationResult?.translation?.targetLanguage == tr.targetLanguage
                    TeamSheetViews.ChipItem(tr.targetLanguageName, selected, !translateBusy) { checked ->
                        if (checked) {
                            translateTargetLanguage = tr.targetLanguage
                            translationResult = TeamStoryTranslationRunResult(tr, cached = true)
                            translateError = null
                            activity.render()
                        }
                    }
                },
                activity.dark,
                single = false,
            )
        }

        // Translated result panel.
        val resultRow = views.row(group, null)
        val result = translationResult
        if (result == null) {
            resultRow.addView(views.secondary(string(R.string.team_search_ai_translate_empty)))
        } else {
            val tr = result.translation
            val box = surfaceBox()
            val badgePieces =
                mutableListOf<View>(
                    badge(tr.targetLanguageName, colors.billingBackground, colors.billingBorder, colors.textPrimary),
                    if (result.cached) {
                        badge(
                            string(R.string.team_search_ai_translate_cached_badge),
                            colors.focusBackground,
                            colors.accent,
                            colors.focusText,
                        )
                    } else {
                        badge(
                            string(R.string.team_search_ai_translate_fresh_badge),
                            colors.neutralBackground,
                            colors.cardBorder,
                            colors.neutralText,
                        )
                    },
                )
            if (tr.usedByok) {
                badgePieces += badge(string(R.string.team_search_ai_byok_badge), colors.focusBackground, colors.accent, colors.focusText)
            }
            if (tr.model.isNotBlank()) {
                badgePieces += badge(tr.model, colors.neutralBackground, colors.cardBorder, colors.neutralText)
            }
            box.addView(views.line(*badgePieces.toTypedArray()))

            val metaParts =
                listOfNotNull(
                    tr.sourceLanguage.takeIf { it.isNotBlank() }?.let { string(R.string.team_search_ai_translate_meta_source, it) },
                    tr.translatedBy?.let { string(R.string.team_search_ai_translate_meta_by, it) },
                ).joinToString(" · ")
            if (metaParts.isNotBlank()) {
                box.addView(views.secondary(metaParts).apply { setPadding(0, dp(3), 0, 0) })
            }
            if (tr.translatedTitle.isNotBlank()) {
                box.addView(
                    views.text(tr.translatedTitle, 16f, colors.textPrimary, bold = true).apply {
                        setPadding(0, dp(6), 0, dp(4))
                        setTextIsSelectable(true)
                    },
                )
            }
            if (tr.translatedHtml.isNotBlank()) {
                box.addView(
                    views.text(
                        HtmlCompat.fromHtml(tr.translatedHtml, HtmlCompat.FROM_HTML_MODE_COMPACT),
                        14f,
                        colors.textPrimary,
                    ).apply {
                        setLinkTextColor(colors.accent)
                        movementMethod = LinkMovementMethod.getInstance()
                        setTextIsSelectable(true)
                    },
                )
            }
            resultRow.addView(box, surfaceBoxParams())
        }
        return group
    }

    private fun prefillAndTranslateStory(
        storyHash: String,
        feedId: Long?,
        title: String?,
    ) {
        translateStoryHashDraft = storyHash.trim()
        translateFeedId = feedId
        translateStoryTitle = title?.takeIf { it.isNotBlank() }
        translateError = null
        scrollToTranslationOnRender = true
        loadCachedTranslationsForHash(translateStoryHashDraft)
        runStoryTranslation(force = false)
    }

    private fun loadCachedTranslationsForHash(storyHash: String) {
        val teamId = activity.team?.id ?: return
        val clean = storyHash.trim()
        if (clean.isEmpty()) return
        translateListJob?.cancel()
        translateListJob =
            activity.lifecycleScope.launch {
                val ans = activity.send(TeamSearchAIRequests.listTranslations(teamId, clean))
                if (activity.team?.id != teamId) return@launch
                if (ans.ok) {
                    TeamStoryTranslationListPayload.from(ans.body)?.let { payload ->
                        supportedLanguages = payload.languages
                        cachedTranslations = payload.translations
                    }
                    activity.render()
                }
            }
    }

    private fun runStoryTranslation(force: Boolean) {
        val teamId = activity.team?.id ?: return
        val codes = supportedLanguages.map { it.code }.toSet().ifEmpty { TeamSearchAIRules.DEFAULT_LANGUAGE_CODES }
        val check = TeamSearchAIRules.validateTranslationRequest(translateStoryHashDraft, translateTargetLanguage, codes)
        if (!check.ok && check.error != null) {
            translateError = string(check.error.messageRes)
            activity.render()
            return
        }
        translateJob?.cancel()
        translateBusy = true
        translateError = null
        activity.render()
        translateJob =
            activity.lifecycleScope.launch {
                val ans =
                    activity.send(
                        TeamSearchAIRequests.runTranslation(
                            teamId = teamId,
                            storyHash = translateStoryHashDraft,
                            targetLanguage = translateTargetLanguage,
                            feedId = translateFeedId,
                            force = force,
                        ),
                    )
                translateBusy = false
                if (activity.team?.id != teamId) return@launch
                if (ans.ok) {
                    val result = TeamStoryTranslationRunResult.from(ans.body)
                    translationResult = result
                    translateError = null
                    if (result != null) {
                        val existing = cachedTranslations.filterNot {
                            it.storyHash == result.translation.storyHash &&
                                it.targetLanguage == result.translation.targetLanguage
                        }
                        cachedTranslations = (existing + result.translation).sortedBy { it.targetLanguage }
                        if (!result.cached) activity.markActivityStale()
                    }
                } else {
                    translateError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun pickLanguageDialog() {
        val langs = supportedLanguages.ifEmpty { TeamSearchAIRules.DEFAULT_LANGUAGES }
        val labels = langs.map { "${it.name} (${it.code})" }.toTypedArray()
        val checkedIdx = langs.indexOfFirst { it.code == translateTargetLanguage }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_translate_choose_language)
            .setSingleChoiceItems(labels, checkedIdx) { dialog, which ->
                dialog.dismiss()
                translateTargetLanguage = langs[which].code
                activity.render()
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 6. Pooled AI & Listen Usage Breakdown =====

    private fun renderUsageCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_usage_group))
        val headRow = views.row(group, null, string(R.string.team_search_ai_usage_hint))

        // 7d / 30d / 90d window chips.
        views.chips(
            headRow,
            TeamSearchAIRules.USAGE_DAY_OPTIONS.map { d ->
                TeamSheetViews.ChipItem(string(R.string.team_search_ai_days_short, d), usageDays == d, !usageLoading) { checked ->
                    if (checked && usageDays != d) {
                        usageDays = d
                        reloadUsage()
                    }
                }
            },
            activity.dark,
            single = true,
        )
        usageError?.let { headRow.addView(views.error(it)) }

        val usage = usageBreakdown
        if (usage == null && (loading || usageLoading)) {
            views.row(group, null).addView(views.secondary(string(R.string.team_loading)))
            return
        }
        if (usage == null) {
            views.row(group, null).addView(views.secondary(string(R.string.team_search_ai_usage_empty)))
            return
        }

        if (usage.byokActive && usage.byokProviders.isNotEmpty()) {
            val providerNames =
                usage.byokProviders.joinToString(", ") { TeamSearchAIRules.providerFallbackName(it) }
            views.notice(
                group,
                null,
                string(R.string.team_search_ai_usage_byok_notice, providerNames),
                warning = false,
            )
        }

        // Pooled AI section.
        val aiRow = views.row(group, string(R.string.team_search_ai_usage_ai_heading))
        val ai = usage.ai

        aiRow.addView(
            kpiPair(
                kpiTile(
                    string(R.string.team_search_ai_usage_kpi_today),
                    string(R.string.team_search_ai_usage_kpi_today_value, ai.todayUsed, ai.dailyLimit),
                ),
                kpiTile(
                    string(R.string.team_search_ai_usage_kpi_window, usage.days),
                    string(R.string.team_search_ai_usage_kpi_window_value, ai.windowRequests, ai.windowTranscriptions),
                ),
            ),
            surfaceBoxParams(),
        )
        aiRow.addView(
            kpiPair(
                kpiTile(
                    string(R.string.team_search_ai_usage_kpi_spend),
                    string(
                        R.string.team_search_ai_usage_kpi_spend_value,
                        TeamSearchAIRules.formatTokens(ai.windowTokens),
                        TeamSearchAIRules.formatUsd(ai.windowCostUsd),
                    ),
                ),
                kpiTile(
                    string(R.string.team_search_ai_usage_kpi_credits),
                    string(R.string.team_search_ai_usage_kpi_credits_value, ai.credits.remaining, ai.credits.included),
                    warning = ai.credits.isPaused,
                ),
            ),
            surfaceBoxParams(),
        )

        // Daily Ask AI / credits progress bar.
        val aiMeterPct =
            if (ai.credits.included > 0) {
                (100.0 * ai.credits.used.coerceAtMost(ai.credits.included) / ai.credits.included)
            } else {
                ai.dailyPct
            }
        renderProgressBar(aiRow, aiMeterPct, heightDp = 8)

        if (ai.byFeature.isNotEmpty()) {
            aiRow.addView(fieldLabel(R.string.team_search_ai_usage_features_heading))
            renderReadOnlyChips(
                aiRow,
                ai.byFeature.map { feat ->
                    "${string(TeamSearchAIRules.featureLabelRes(feat.feature))} · ${feat.calls} (${TeamSearchAIRules.formatUsd(feat.costUsd)})"
                },
            )
        }

        if (ai.teammates.isNotEmpty()) {
            aiRow.addView(fieldLabel(R.string.team_search_ai_usage_teammates_ai_heading))
            ai.teammates.forEach { tm ->
                val box = surfaceBox()
                box.addView(
                    views.line(
                        views.fill(tm.username, 14f, bold = true),
                        badge(
                            TeamSearchAIRules.formatSharePct(tm.sharePct),
                            colors.neutralBackground,
                            colors.cardBorder,
                            colors.neutralText,
                        ),
                    ),
                )
                box.addView(
                    views.secondary(
                        string(
                            R.string.team_search_ai_usage_teammate_ai_meta,
                            tm.askAiRequests,
                            tm.transcriptions,
                            TeamSearchAIRules.formatTokens(tm.tokens),
                            TeamSearchAIRules.formatUsd(tm.costUsd),
                        ),
                    ).apply { setPadding(0, dp(2), 0, dp(4)) },
                )
                renderProgressBar(box, tm.sharePct, heightDp = 5, useAccent = true)
                aiRow.addView(box, surfaceBoxParams())
            }
        }

        // Pooled Listen hours section.
        val listenRow = views.row(group, string(R.string.team_search_ai_usage_listen_heading))
        val listen = usage.listen
        listenRow.addView(
            views.text(
                string(
                    R.string.team_search_ai_usage_listen_weekly,
                    listen.weeklyUsedLabel,
                    listen.weeklyAllowanceLabel,
                    listen.weeklyRemainingLabel,
                ),
                14f,
                colors.textPrimary,
                bold = true,
            ),
        )
        listenRow.addView(
            views.secondary(
                string(R.string.team_search_ai_usage_listen_window, usage.days, listen.windowTotalLabel),
            ).apply { setPadding(0, dp(2), 0, dp(4)) },
        )
        renderProgressBar(listenRow, listen.weeklyPct, heightDp = 8)

        if (listen.teammates.isNotEmpty()) {
            listenRow.addView(fieldLabel(R.string.team_search_ai_usage_teammates_listen_heading))
            listen.teammates.forEach { tm ->
                val box = surfaceBox()
                box.addView(
                    views.line(
                        views.fill(tm.username, 14f, bold = true),
                        badge(
                            TeamSearchAIRules.formatSharePct(tm.sharePct),
                            colors.neutralBackground,
                            colors.cardBorder,
                            colors.neutralText,
                        ),
                    ),
                )
                box.addView(
                    views.secondary(
                        string(
                            R.string.team_search_ai_usage_teammate_listen_meta,
                            tm.totalLabel,
                            tm.freshLabel,
                            tm.stories,
                        ),
                    ).apply { setPadding(0, dp(2), 0, dp(4)) },
                )
                renderProgressBar(box, tm.sharePct, heightDp = 5, useAccent = true)
                listenRow.addView(box, surfaceBoxParams())
            }
        }
    }

    private fun reloadUsage() {
        val teamId = activity.team?.id ?: return
        usageJob?.cancel()
        usageLoading = true
        usageError = null
        activity.render()
        usageJob =
            activity.lifecycleScope.launch {
                val ans = activity.send(TeamSearchAIRequests.getUsageBreakdown(teamId, usageDays))
                usageLoading = false
                if (activity.team?.id != teamId) return@launch
                if (ans.ok) {
                    usageBreakdown = TeamUsageBreakdown.fromBody(ans.body)
                    usageError = null
                } else {
                    usageError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    // ===== 7. Bring Your Own AI Keys (BYOK) =====

    private fun renderByokCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_search_ai_byok_group))
        views.notice(
            group,
            string(R.string.team_search_ai_byok_privacy_title),
            string(R.string.team_search_ai_byok_privacy_body),
            warning = false,
        )

        val keysPayload = aiKeysData
        if (keysPayload != null && !keysPayload.available) {
            views.notice(
                group,
                string(R.string.team_search_ai_byok_unavailable_title),
                string(R.string.team_search_ai_byok_unavailable_body),
                warning = true,
            )
        }
        byokError?.let { views.row(group, null).addView(views.error(it)) }

        val editable = isTeamActive() && (keysPayload?.available != false) && (keysPayload?.canEdit != false)
        val providers = keysPayload?.providers?.takeIf { it.isNotEmpty() } ?: TeamSearchAIRules.DEFAULT_BYOK_PROVIDERS
        val listRow = views.row(group, null)

        if (keysPayload == null && loading) {
            listRow.addView(views.secondary(string(R.string.team_loading)))
            return
        }

        providers.forEach { provider ->
            val existing = keysPayload?.keyFor(provider.provider)
            val isBusy = byokBusyProvider == provider.provider
            val isTesting = byokTestingProvider == provider.provider
            val box = surfaceBox()

            val headerPieces = mutableListOf<View>(views.fill(provider.displayName, 15f, bold = true))
            if (existing != null) {
                if (existing.isDefault) {
                    headerPieces +=
                        badge(
                            string(R.string.team_search_ai_byok_default_badge),
                            colors.focusBackground,
                            colors.accent,
                            colors.focusText,
                        )
                }
                headerPieces +=
                    if (existing.enabled) {
                        badge(
                            string(R.string.team_search_ai_active_badge),
                            colors.billingBackground,
                            colors.billingBorder,
                            colors.textPrimary,
                        )
                    } else {
                        badge(
                            string(R.string.team_search_ai_paused_badge),
                            colors.warningBackground,
                            colors.warningBorder,
                            colors.warningText,
                        )
                    }
                headerPieces +=
                    when (existing.lastTestOk) {
                        true ->
                            badge(
                                string(R.string.team_search_ai_byok_verified_badge),
                                colors.matchBackground,
                                colors.matchBorder,
                                colors.matchText,
                            )
                        false ->
                            badge(
                                string(R.string.team_search_ai_byok_failed_badge),
                                colors.pausedBackground,
                                colors.pausedBorder,
                                colors.pausedText,
                            )
                        null ->
                            badge(
                                string(R.string.team_search_ai_byok_untested_badge),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    }
            } else {
                headerPieces +=
                    badge(
                        string(R.string.team_search_ai_byok_not_set_badge),
                        colors.neutralBackground,
                        colors.cardBorder,
                        colors.neutralText,
                    )
            }
            box.addView(views.line(*headerPieces.toTypedArray()))

            if (provider.defaultModel.isNotBlank()) {
                box.addView(views.secondary(provider.defaultModel).apply { setPadding(0, dp(2), 0, 0) })
            }

            if (existing != null) {
                if (existing.keyHint.isNotBlank()) {
                    box.addView(selectableMonoValue(existing.keyHint))
                }
                val metaParts =
                    listOfNotNull(
                        existing.label.takeIf { it.isNotBlank() && !it.equals(provider.displayName, ignoreCase = true) },
                        existing.updatedBy?.let { string(R.string.team_search_ai_byok_updated_by, it) },
                    ).joinToString(" · ")
                if (metaParts.isNotBlank()) {
                    box.addView(views.secondary(metaParts).apply { setPadding(0, dp(3), 0, 0) })
                }
                if (existing.lastTestOk == false && existing.lastTestError.isNotBlank()) {
                    box.addView(views.error(existing.lastTestError))
                }
                if (editable) {
                    val actions = mutableListOf<View>()
                    actions +=
                        views.button(
                            if (isTesting) string(R.string.team_search_ai_byok_testing) else string(R.string.team_search_ai_byok_test_button),
                            enabled = !isBusy && !isTesting,
                        ) { testByokKey(provider) }
                    actions +=
                        views.button(string(R.string.team_search_ai_byok_update_button), enabled = !isBusy && !isTesting) {
                            showByokDialog(provider, existing)
                        }
                    actions +=
                        views.button(
                            string(R.string.team_search_ai_remove),
                            TeamSheetViews.Kind.DESTRUCTIVE,
                            enabled = !isBusy && !isTesting,
                        ) { confirmDeleteByokKey(provider) }
                    views.buttons(box, *actions.toTypedArray())
                }
            } else if (editable) {
                views.buttons(
                    box,
                    views.button(string(R.string.team_search_ai_byok_add_button), TeamSheetViews.Kind.MAIN, enabled = !isBusy) {
                        showByokDialog(provider, existing = null)
                    },
                )
            }
            listRow.addView(box, surfaceBoxParams())
        }
    }

    private fun showByokDialog(
        provider: TeamAIKeyProvider,
        existing: TeamAIKey?,
    ) {
        val teamId = activity.team?.id ?: return
        var apiKeyInput = ""
        var labelInput = existing?.label.orEmpty()
        var enabled = existing?.enabled ?: true
        var isDefault = existing?.isDefault ?: (aiKeysData?.keys.isNullOrEmpty())
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(views.secondary(string(R.string.team_search_ai_byok_privacy_body)))
            body.addView(fieldLabel(R.string.team_search_ai_byok_field_key))
            body.addView(
                views.input(
                    apiKeyInput,
                    if (existing == null) R.string.team_search_ai_byok_field_key_hint else R.string.team_search_ai_byok_field_key_keep_hint,
                ) { apiKeyInput = it }.apply {
                    inputType =
                        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_search_ai_byok_field_label))
            body.addView(
                views.input(labelInput, R.string.team_search_ai_byok_field_label_hint) { labelInput = it }.apply {
                    isEnabled = !saving
                },
            )
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_byok_field_enabled),
                    enabled,
                    !saving,
                ) { enabled = it },
            )
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_search_ai_byok_field_default),
                    isDefault,
                    !saving,
                ) { isDefault = it },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialogTitle =
            if (existing == null) {
                string(R.string.team_search_ai_byok_dialog_add_title, provider.displayName)
            } else {
                string(R.string.team_search_ai_byok_dialog_update_title, provider.displayName)
            }
        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(dialogTitle)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamSearchAIRules.validateByokKey(provider.provider, apiKeyInput, isExisting = existing != null)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                byokBusyProvider = provider.provider
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val ans =
                        activity.send(
                            TeamSearchAIRequests.saveAIKey(
                                teamId = teamId,
                                provider = provider.provider,
                                apiKey = apiKeyInput,
                                label = labelInput,
                                enabled = enabled,
                                isDefault = isDefault,
                            ),
                        )
                    saving = false
                    byokBusyProvider = null
                    if (ans.ok) {
                        apiKeyInput = ""
                        TeamAIKeysPayload.fromBody(ans.body)?.let { aiKeysData = it }
                        activity.showPill(string(R.string.team_search_ai_byok_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        reloadUsage()
                        activity.render()
                    } else {
                        dialogError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun testByokKey(provider: TeamAIKeyProvider) {
        val teamId = activity.team?.id ?: return
        byokTestingProvider = provider.provider
        byokError = null
        activity.render()
        activity.lifecycleScope.launch {
            val ans = activity.send(TeamSearchAIRequests.testAIKey(teamId, provider.provider))
            byokTestingProvider = null
            if (activity.team?.id != teamId) return@launch
            if (ans.ok) {
                TeamAIKeysPayload.fromBody(ans.body)?.let { aiKeysData = it }
                val tested = TeamAIKey.fromBody(ans.body)
                if (tested?.lastTestOk == true) {
                    activity.showPill(string(R.string.team_search_ai_byok_test_passed, provider.displayName))
                } else {
                    activity.showPill(string(R.string.team_search_ai_byok_test_failed, provider.displayName))
                }
            } else {
                byokError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteByokKey(provider: TeamAIKeyProvider) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(string(R.string.team_search_ai_byok_delete_title, provider.displayName))
            .setMessage(string(R.string.team_search_ai_byok_delete_confirm, provider.displayName))
            .setPositiveButton(R.string.team_search_ai_remove) { _, _ ->
                byokBusyProvider = provider.provider
                byokError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val ans = activity.send(TeamSearchAIRequests.deleteAIKey(teamId, provider.provider))
                    byokBusyProvider = null
                    if (activity.team?.id != teamId) return@launch
                    if (ans.ok) {
                        TeamAIKeysPayload.fromBody(ans.body)?.let { aiKeysData = it }
                        activity.showPill(string(R.string.team_search_ai_byok_deleted))
                        activity.markActivityStale()
                        reloadUsage()
                    } else {
                        byokError = ans.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== Shared Dialog, Picker & Themed Styling Helpers =====

    private fun pickTeamFolderDialog(
        includeAll: Boolean,
        currentFolderId: Long?,
        onPicked: (Long?) -> Unit,
    ) {
        val options = mutableListOf<Pair<Long?, String>>()
        if (includeAll) {
            options += null to string(R.string.team_search_ai_all_folders)
        }
        concreteFolders().forEach { folder ->
            val label = folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
            options += folder.id to label
        }
        val labels = options.map { it.second }.toTypedArray()
        val checkedIndex = options.indexOfFirst { it.first == currentFolderId }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_choose_folder)
            .setSingleChoiceItems(labels, checkedIndex) { dialog, which ->
                dialog.dismiss()
                onPicked(options[which].first)
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun pickConcreteFolderDialog(
        folders: List<TeamListedFolder>,
        currentFolderId: Long?,
        onPicked: (Long) -> Unit,
    ) {
        val options =
            folders.mapNotNull { folder ->
                val id = folder.id ?: return@mapNotNull null
                val label = folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
                id to label
            }
        if (options.isEmpty()) return
        val labels = options.map { it.second }.toTypedArray()
        val checkedIndex = options.indexOfFirst { it.first == currentFolderId }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_search_ai_choose_folder)
            .setSingleChoiceItems(labels, checkedIndex) { dialog, which ->
                dialog.dismiss()
                onPicked(options[which].first)
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun entityKindBadge(kind: String): TextView {
        val label = string(TeamSearchAIRules.entityKindLabelRes(kind))
        return when (kind.trim().lowercase(Locale.US)) {
            TeamSearchAIRules.ENTITY_PERSON ->
                badge(label, colors.upgradeBackground, colors.upgradeBorder, colors.upgradeText)
            TeamSearchAIRules.ENTITY_TOPIC ->
                badge(label, colors.focusBackground, colors.accent, colors.focusText)
            else -> badge(label, colors.billingBackground, colors.billingBorder, colors.textPrimary)
        }
    }

    private fun renderReadOnlyChips(
        parent: ViewGroup,
        labels: List<String>,
    ) {
        val chipGroup =
            ChipGroup(activity).apply {
                chipSpacingVertical = dp(2)
                chipSpacingHorizontal = dp(6)
            }
        labels.forEach { text ->
            chipGroup.addView(
                Chip(activity).apply {
                    this.text = text
                    isCheckable = false
                    isClickable = false
                    setTextColor(colors.neutralText)
                    chipBackgroundColor = ColorStateList.valueOf(colors.neutralBackground)
                    chipStrokeColor = ColorStateList.valueOf(colors.cardBorder)
                    chipStrokeWidth = dp(1).toFloat()
                    textSize = 12f
                },
            )
        }
        parent.addView(
            chipGroup,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(4)
            },
        )
    }

    private fun kpiPair(
        left: View,
        right: View,
    ): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(left, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            addView(
                right,
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(8) },
            )
        }

    private fun kpiTile(
        label: String,
        value: String,
        warning: Boolean = false,
    ): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background =
                if (warning) {
                    views.rounded(colors.pausedBackground, colors.pausedBorder, 8)
                } else {
                    views.rounded(colors.inputBackground, colors.cardBorder, 8)
                }
            setPadding(dp(10), dp(8), dp(10), dp(8))
            addView(views.secondary(label))
            addView(
                views.text(value, 14f, if (warning) colors.pausedText else colors.textPrimary, bold = true).apply {
                    setPadding(0, dp(2), 0, 0)
                },
            )
        }

    private fun renderProgressBar(
        parent: ViewGroup,
        pct: Double,
        heightDp: Int = 8,
        useAccent: Boolean = false,
    ) {
        val clamped = if (pct.isNaN() || pct.isInfinite()) 0.0 else pct.coerceIn(0.0, 100.0)
        val fillColor =
            when {
                useAccent -> colors.accent
                clamped >= 95.0 -> colors.meterOut
                clamped >= 75.0 -> colors.meterWarn
                else -> colors.meterOk
            }
        val track =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                background = views.rounded(colors.meterTrack, colors.cardBorder, 4)
            }
        val fillFraction = (clamped / 100.0).toFloat()
        if (fillFraction > 0f) {
            track.addView(
                View(activity).apply { background = views.rounded(fillColor, fillColor, 4) },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, fillFraction),
            )
        }
        val remFraction = (1f - fillFraction).coerceAtLeast(0f)
        if (remFraction > 0f) {
            track.addView(
                View(activity),
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, remFraction),
            )
        }
        parent.addView(
            track,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(heightDp)).apply {
                topMargin = dp(4)
            },
        )
    }

    private fun isHttpUrl(url: String?): Boolean {
        val clean = url?.trim()?.lowercase(Locale.US).orEmpty()
        return clean.startsWith("http://") || clean.startsWith("https://")
    }

    private fun openPermalink(url: String) {
        if (!isHttpUrl(url)) return
        try {
            CustomTabsIntent.Builder().setShowTitle(true).build().launchUrl(activity, url.toUri())
        } catch (_: ActivityNotFoundException) {
            // No browser available on device; ignore gracefully.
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
            background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4)
                }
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
