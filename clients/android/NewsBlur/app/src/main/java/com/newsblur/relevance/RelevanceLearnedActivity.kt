package com.newsblur.relevance

import android.content.Context
import android.content.Intent
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.text.InputFilter
import android.text.InputType
import android.text.format.DateUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ProgressBar
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.databinding.ActivityTeamDialogBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.fragment.FeedIntelTrainerFragment
import com.newsblur.relevance.RelevanceLearned.ContributionRow
import com.newsblur.relevance.RelevanceLearned.EditorDraft
import com.newsblur.relevance.RelevanceLearned.InterestRow
import com.newsblur.relevance.RelevanceLearned.Kind
import com.newsblur.relevance.RelevanceLearned.Page
import com.newsblur.relevance.RelevanceLearned.PressRow
import com.newsblur.relevance.RelevanceLearned.Tab
import com.newsblur.relevance.RelevanceText.Phrase
import com.newsblur.service.NbSyncManager
import com.newsblur.team.TeamSheetViews
import com.newsblur.team.TeamStateStore
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedSet
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.ZoneId

/**
 * RelevanceLearnedActivity.kt: "What relevance has learned", the web's reader_relevance.js on Android. A Yours and team
 * switch for an account on a team, each side saying whose relevance it is and who teaches it; the header that says what
 * the side learned from; four tabs in the web's order, Interests first; and Reset at the foot. The rules and words are
 * RelevanceLearned.kt's and the state and requests RelevanceLearnedModel.kt's; this screen draws them, every change of
 * state drawn anew, in the theme's colors (design/AiClassifierPalette.kt, as the team dialog draws its tabs). Only an
 * account with the plan opens it.
 */
@AndroidEntryPoint
class RelevanceLearnedActivity : NbActivity() {
    private lateinit var binding: ActivityTeamDialogBinding
    private lateinit var views: TeamSheetViews
    private lateinit var model: RelevanceLearnedModel
    private lateinit var holder: RelevanceLearnedHolder
    private lateinit var siteTitles: SiteTitles
    private var tabsScrolled = 0

    // RelevanceLearnedActivity.kt: this screen's drawing, attached to the holder while the screen is shown.
    private val redraw: () -> Unit = { render() }

    private val viewerId: Long? get() = prefsRepo.getUserId()?.toLongOrNull()

    private val dark: Boolean
        get() = prefsRepo.getResolvedTheme(this).let { it == ThemeValue.DARK || it == ThemeValue.BLACK }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!RelevanceLearned.offersLearned(RelevanceRules.hasPlan(prefsRepo))) {
            finish()
            return
        }
        binding = ActivityTeamDialogBinding.inflate(layoutInflater)
        applyView(binding)
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.relevance_learned_title), true)
        views = TeamSheetViews(this, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this)))
        binding.container.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.isEnabled = false
        listOf(R.id.toolbar_arrow, R.id.toolbar_text, R.id.toolbar_icon).forEach { id ->
            findViewById<View>(id)?.setOnClickListener { finish() }
        }
        val team = TeamStateStore.peek()
        val (tab, side) =
            RelevanceLearned.opening(
                savedInstanceState?.getString(STATE_TAB) ?: intent.getStringExtra(EXTRA_TAB),
                savedInstanceState?.getString(STATE_SCOPE) ?: intent.getStringExtra(EXTRA_SCOPE),
                team != null,
            )
        val fixtures = RelevanceFixtures.enabled(this)
        val viewer = viewerId
        val viewerName = prefsRepo.getUserName()
        // RelevanceLearnedActivity.kt: the model outlives this screen across a turn of the device (RelevanceLearnedHolder.kt),
        // so what it calls holds nothing of the screen.
        val api = teamApi
        val db = dbHelper
        holder = ViewModelProvider(this)[RelevanceLearnedHolder::class.java]
        siteTitles = holder.siteTitles { ids -> withContext(Dispatchers.IO) { ids.associateWith { db.getFeed(it)?.title } } }
        model =
            holder.attach(redraw) { scope, changed ->
                RelevanceLearnedModel(
                    send = { request -> if (fixtures) RelevanceFixtures.send(request, viewer) else api.send(request) },
                    scope = scope,
                    viewerId = viewer,
                    viewerName = viewerName,
                    teamName = team?.teamName,
                    isTeamSite = { feedId -> TeamStateStore.peek()?.isTeamSite(feedId) == true },
                    storiesChanged = { NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY) },
                    changed = changed,
                    openingTab = tab,
                    openingScope = side,
                    pressScope = RelevanceLists.appScope,
                )
            }
        render()
    }

    override fun onDestroy() {
        if (::holder.isInitialized) holder.detach(redraw)
        super.onDestroy()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (!::model.isInitialized) return
        outState.putString(STATE_TAB, model.tab.name)
        outState.putString(STATE_SCOPE, model.side)
    }

    // ===== Drawing =====

    private fun render() {
        if (isFinishing || isDestroyed) return
        val content = binding.content
        // RelevanceLearnedActivity.kt: every render draws the screen anew; a field being typed in keeps its focus and
        // cursor, and the screen stays where the reader left it.
        val focused = currentFocus as? EditText
        val focusTag = focused?.tag as? String
        val cursor = focused?.selectionStart ?: 0
        val scrolled = binding.container.scrollY
        content.removeAllViews()
        drawScope(content)
        drawHeader(content)
        drawTabs(content)
        when (model.tab) {
            Tab.INTERESTS -> drawInterests(content)
            Tab.VOTES -> drawVotes(content)
            Tab.TAUGHT -> drawTaught(content)
            Tab.SITES -> drawSites(content)
        }
        drawFooter(content)
        focusTag?.let { tag ->
            content.findViewWithTag<EditText>(tag)?.let {
                it.requestFocus()
                it.setSelection(cursor.coerceIn(0, it.text.length))
            }
        }
        binding.container.post { binding.container.scrollTo(0, scrolled) }
        siteTitles.askMissing()
    }

    private fun text(phrase: Phrase): CharSequence = RelevanceText.text(this, phrase)

    private fun dp(value: Int) = UIUtils.dp2px(this, value)

    // RelevanceLearnedActivity.kt: the Yours and team switch, only for an account on a team, and whose relevance the
    // side shown is and who teaches it.
    private fun drawScope(content: LinearLayout) {
        if (!model.onTeam) return
        val team = model.side == RelevanceLearned.TEAM
        views
            .chips(
                content,
                listOf(
                    TeamSheetViews.ChipItem(getString(R.string.relevance_yours), !team, true) { checked ->
                        if (checked) model.switchSide(RelevanceLearned.PERSONAL)
                    },
                    TeamSheetViews.ChipItem(model.teamName.orEmpty(), team, true) { checked ->
                        if (checked) model.switchSide(RelevanceLearned.TEAM)
                    },
                ),
                dark,
                single = true,
            ).contentDescription = getString(R.string.relevance_whose)
        content.addView(
            views.secondary(getString(if (team) R.string.relevance_scope_note_team else R.string.relevance_scope_note)).apply {
                setPadding(dp(4), 0, 0, dp(4))
            },
        )
    }

    // RelevanceLearnedActivity.kt: what the side learned from, or that it has nothing to go on yet (RelevanceLearned.kt
    // header). One that learned nothing waits for its interests, since one that counts ranks stories and the header
    // then says nothing of that.
    private fun drawHeader(content: LinearLayout) {
        val profile = model.profile()
        val interests = model.page(Kind.INTERESTS)
        val ranked = model.rankedByInterests()
        val learned = profile.loaded && profile.answer?.let { RelevanceWhy.bool(it, "exists") && RelevanceWhy.bool(it, "learned") } == true
        if (!profile.loaded || (!learned && ranked == null && interests.loading)) {
            val failure = profile.failure
            if (!profile.loaded && failure != null) {
                content.addView(views.error(failure.message ?: getString(failure.text)))
                if (failure.retry) views.buttons(content, views.button(getString(R.string.relevance_try_again)) { model.loadProfile() })
            } else {
                content.addView(spinner())
            }
            return
        }
        val header = RelevanceLearned.header(profile, model.side, ranked, ::dayLabel)
        if (header.empty) return
        val card = views.group(content, null)
        val row = views.row(card, null)
        header.title?.let { row.addView(views.text(text(it), 15f, bold = true)) }
        header.text?.let { row.addView(views.secondary(getString(it))) }
        header.people?.let { row.addView(views.secondary(text(it))) }
        if (header.meta.isNotEmpty()) row.addView(views.secondary(joined(header.meta.map(::text))))
        header.status?.let { status ->
            val line =
                views.line(
                    if (status == RelevanceLearned.StatusKind.REBUILDING) {
                        ProgressBar(this).apply {
                            isIndeterminate = true
                            layoutParams = LinearLayout.LayoutParams(dp(14), dp(14))
                        }
                    } else {
                        views.glyph(R.drawable.ic_trainer_info, views.colors.warningText, 14)
                    },
                    views.fill(
                        getString(
                            if (status == RelevanceLearned.StatusKind.REBUILDING) R.string.relevance_status_rebuilding else R.string.relevance_status_failed,
                        ),
                        13f,
                        views.colors.textSecondary,
                    ),
                )
            line.setPadding(0, dp(6), 0, 0)
            row.addView(line)
        }
    }

    // RelevanceLearnedActivity.kt: the four tabs in a row that scrolls on a phone, keeping where it was scrolled to.
    private fun drawTabs(content: LinearLayout) {
        val group =
            ChipGroup(this).apply {
                isSingleSelection = true
                isSingleLine = true
            }
        Tab.entries.forEach { each ->
            group.addView(
                Chip(this).apply {
                    text = getString(each.title)
                    isCheckable = true
                    isChecked = each == model.tab
                    setOnClickListener {
                        if (model.tab == each) {
                            isChecked = true
                            return@setOnClickListener
                        }
                        model.switchTab(each)
                        binding.container.post { binding.container.scrollTo(0, 0) }
                    }
                },
            )
        }
        val scroller =
            HorizontalScrollView(this).apply {
                isHorizontalScrollBarEnabled = false
                addView(group)
                setOnScrollChangeListener { _, x, _, _, _ -> tabsScrolled = x }
                setPadding(0, dp(8), 0, 0)
            }
        content.addView(scroller)
        scroller.post { scroller.scrollTo(tabsScrolled, 0) }
    }

    // RelevanceLearnedActivity.kt: a list that hasn't come yet, or didn't come, is a spinner or why with Try again.
    // Returns false once every list the tab needs is in.
    private fun waiting(
        content: LinearLayout,
        pages: List<Page>,
    ): Boolean {
        val failed = pages.firstOrNull { !it.loaded && it.failure != null }
        if (failed != null) {
            val failure = failed.failure!!
            content.addView(views.error(failure.message ?: getString(failure.text)).apply { setPadding(0, dp(16), 0, 0) })
            if (failure.retry) views.buttons(content, views.button(getString(R.string.relevance_try_again)) { model.retryTab() })
            return true
        }
        if (pages.any { !it.loaded }) {
            content.addView(spinner())
            return true
        }
        return false
    }

    private fun spinner(): View =
        FrameLayout(this).apply {
            setPadding(0, dp(24), 0, dp(24))
            contentDescription = getString(R.string.loading)
            addView(ProgressBar(this@RelevanceLearnedActivity).apply { isIndeterminate = true }, FrameLayout.LayoutParams(dp(28), dp(28), Gravity.CENTER))
        }

    private fun readonlyNote(
        content: LinearLayout,
        text: CharSequence,
    ) {
        val line = views.line(views.glyph(R.drawable.ic_trainer_info, views.colors.textSecondary, 14), views.fill(text, 13f, views.colors.textSecondary))
        line.gravity = Gravity.TOP
        line.setPadding(dp(4), dp(12), 0, 0)
        content.addView(line)
    }

    private fun restarted(
        content: LinearLayout,
        page: Page,
    ) {
        if (page.restarted) readonlyNote(content, getString(R.string.relevance_list_restarted))
    }

    private fun empty(
        content: LinearLayout,
        text: CharSequence,
    ) {
        content.addView(views.text(text, 14f, views.colors.textSecondary).apply { setPadding(dp(4), dp(20), dp(4), dp(8)) })
    }

    // RelevanceLearnedActivity.kt: the end of a list: Show more while the server has more, and why a page didn't come.
    private fun listMore(
        parent: LinearLayout,
        page: Page,
        kind: Kind,
    ) {
        page.failure?.takeIf { page.loaded }?.let { parent.addView(views.error(it.message ?: getString(it.text))) }
        if (page.hasMore || (page.loaded && page.failure?.retry == true)) {
            views.buttons(
                parent,
                views.button(getString(if (page.loading) R.string.loading else R.string.relevance_show_more), enabled = !page.loading) {
                    model.showMore(kind)
                },
            )
        }
    }

    private fun joined(
        parts: List<CharSequence>,
        separator: String = SEPARATOR,
    ): CharSequence {
        val out = android.text.SpannableStringBuilder()
        parts.forEachIndexed { index, part ->
            if (index > 0) out.append(separator)
            out.append(part)
        }
        return out
    }

    // ===== Sites the rows name =====

    // RelevanceLearnedActivity.kt: a site's name in the reader's own feed list. The names a drawing lacks are read
    // together once it is done, and the screen is drawn once more when they are known (RelevanceLearnedHolder.kt
    // SiteTitles).
    private fun siteTitle(feedId: String?): String? = siteTitles.title(feedId)

    private fun followed(feedId: String?): Boolean = siteTitles.followed(feedId)

    // ===== Rows of stories =====

    private fun storyTitle(
        parent: LinearLayout,
        title: String,
        permalink: String,
    ) {
        val link = permalink.takeIf { LINK.containsMatchIn(it) }
        val view = views.text(title.ifEmpty { getString(R.string.relevance_untitled_story) }, 15f, bold = true)
        if (link != null) {
            view.isClickable = true
            view.isFocusable = true
            view.setOnClickListener { UIUtils.handleUri(this, prefsRepo, Uri.parse(link)) }
        }
        parent.addView(view)
    }

    // RelevanceLearnedActivity.kt: the line under a story's title: its site, when, and on the team's side who pressed,
    // and that it is no longer in the person's feeds when its site isn't one they follow or the story is gone.
    private fun rowMeta(
        parent: LinearLayout,
        feedId: String?,
        page: Page,
        date: String?,
        who: CharSequence?,
        gone: Boolean,
    ) {
        val site = siteTitle(feedId) ?: feedId?.let { page.feeds[it] }
        val parts = listOfNotNull<CharSequence>(site?.takeIf { it.isNotEmpty() }, whenLabel(date).takeIf { it.isNotEmpty() }, who).toMutableList()
        if (gone || !followed(feedId)) parts += getString(R.string.relevance_no_longer_in_feeds)
        if (parts.isNotEmpty()) parent.addView(views.secondary(joined(parts)))
    }

    private fun noteLine(
        parent: LinearLayout,
        key: String,
    ) {
        val note = model.note(key) ?: return
        val words = note.message ?: note.phrase?.let(::text) ?: return
        val color = if (note.kind == RelevanceLearnedModel.NoteKind.FAILED) views.colors.pausedText else views.colors.textSecondary
        val line = views.line(views.fill(words, 13f, color))
        note.action?.let { action -> line.addView(views.action(getString(action), null, true) { model.noteAction(key) }) }
        line.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        parent.addView(line)
    }

    // ===== Interests =====

    private fun drawInterests(content: LinearLayout) {
        val side = model.side
        val team = side == RelevanceLearned.TEAM
        val page = model.page(Kind.INTERESTS)
        if (waiting(content, listOf(page))) return
        val state = model.interestState()
        RelevanceLearned.interestsResting(page.matching, side, ::dayLabel)?.let { resting ->
            val box = views.notice(content, null, null)
            box.addView(views.line(views.glyph(R.drawable.ic_listen_pause, views.colors.textSecondary, 16), views.fill(text(resting), 14f)))
        }
        readonlyNote(content, getString(RelevanceLearned.interestsNote(side)))
        val (listed, removed) = RelevanceLearned.interestGroups(page.rowsOf<InterestRow>(), state.pending)
        val group = views.group(content, getString(if (team) R.string.relevance_interests_group_team else R.string.relevance_interests_group))
        for (note in model.orphanInterestNotes()) {
            val words = note.message ?: note.phrase?.let(::text) ?: continue
            views.row(group, null).addView(views.error(words.toString()))
        }
        if (listed.isEmpty()) {
            views.row(group, null).addView(views.secondary(joined(RelevanceLearned.interestsEmpty(page.learning, side).map(::text), " ")))
        }
        listed.forEach { interestRow(group, it, state) }
        addRow(group, page, state)
        if (removed.isNotEmpty()) removedInterests(content, removed, state)
        RelevanceLearned.interestsCredits(page.matching, model.onTeam)?.let { credits ->
            val card = views.group(content, getString(R.string.relevance_credits_title))
            for ((title, count) in listOf(R.string.relevance_credits_matching to credits.matching, R.string.relevance_credits_interests to credits.interests)) {
                views.row(card, null).addView(
                    views.line(
                        views.fill(getString(title), 14f),
                        views.word(resources.getQuantityString(R.plurals.relevance_credits_amount, count, java.text.NumberFormat.getIntegerInstance().format(count)), 14f, views.colors.textSecondary),
                    ),
                )
            }
            credits.note?.let { views.row(card, null).addView(views.secondary(getString(it))) }
        }
    }

    private fun interestRow(
        group: LinearLayout,
        row: InterestRow,
        state: RelevanceLearnedModel.InterestState,
    ) {
        val side = model.side
        val view = RelevanceLearned.interestView(row, viewerId, side)
        val key = model.interestNoteKey(side, row.id)
        val busy = state.pending != null
        val draft = state.editing[row.id]
        val open = row.id in state.evidence
        val box = views.row(group, null)
        if (!view.counts) box.alpha = 0.75f
        val tag =
            when (view.status) {
                RelevanceLearned.Status.PAUSED -> getString(R.string.relevance_paused_tag)
                RelevanceLearned.Status.NOT_COUNTING -> getString(R.string.relevance_not_counting_tag)
                else -> null
            }
        box.addView(views.line(views.fill(row.label, 15f, bold = true), *listOfNotNull(tag?.let { pill(it) }).toTypedArray()))
        if (draft != null) {
            interestEditor(box, row, draft, state)
        } else {
            box.addView(views.text(row.description, 14f))
        }
        view.note?.let { box.addView(views.secondary(getString(it))) }
        interestMeta(box, row, view, open)
        noteLine(box, key)
        if (open && view.evidence.isNotEmpty()) evidence(box, view.evidence)
        // RelevanceLearnedActivity.kt: More or Less, its strength, then Edit, Pause or Resume, and Remove.
        directionChoice(box, row.direction, !busy) { model.editInterestField(row.id, direction = it) }
        strengthChoice(box, row.strength, !busy) { model.editInterestField(row.id, strength = it) }
        val actions = mutableListOf<View>()
        if (draft == null) actions += views.action(getString(R.string.relevance_edit), null, !busy) { model.openEditor(row.id) }
        actions +=
            views.action(getString(if (row.paused) R.string.relevance_resume else R.string.relevance_pause), null, !busy) {
                model.changeInterest(row.id, if (row.paused) "resume" else "pause")
            }
        actions += views.action(getString(R.string.relevance_remove), null, !busy) { model.changeInterest(row.id, "remove") }
        box.addView(views.line(*actions.toTypedArray()))
    }

    private fun pill(label: String): View =
        views.word(label, 12f, views.colors.textSecondary).apply {
            background = views.rounded(views.colors.inputBackground, views.colors.cardBorder, 8)
            setPadding(dp(6), dp(1), dp(6), dp(1))
        }

    private fun interestMeta(
        parent: LinearLayout,
        row: InterestRow,
        view: RelevanceLearned.InterestView,
        open: Boolean,
    ) {
        val line = views.line(views.fill(joined(view.who.map(::text)), 13f, views.colors.textSecondary))
        if (view.evidence.isNotEmpty() && !row.removed) {
            line.addView(views.action(text(RelevanceLearned.evidenceToggle(view.evidence.size, open)), null, true) { model.toggleEvidence(row.id) })
        }
        parent.addView(line)
    }

    // RelevanceLearnedActivity.kt: the stories an interest was learned from, each a link to the story, with who pressed
    // what on it, and one pressed the other way marked as against the interest.
    private fun evidence(
        parent: LinearLayout,
        stories: List<RelevanceLearned.EvidenceShown>,
    ) {
        val list =
            LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPaddingRelative(dp(12), dp(4), 0, dp(4))
            }
        for (story in stories) {
            storyTitle(list, story.title, story.permalink)
            val said = mutableListOf<CharSequence>(text(story.said))
            if (story.against) said += getString(R.string.relevance_against)
            list.addView(views.secondary(joined(said)).apply { setPadding(0, 0, 0, dp(6)) })
        }
        parent.addView(list)
    }

    private fun directionChoice(
        parent: LinearLayout,
        chosen: Int,
        enabled: Boolean,
        onChoose: (Int) -> Unit,
    ) {
        views
            .chips(
                parent,
                listOf(1 to R.string.relevance_direction_more, -1 to R.string.relevance_direction_less).map { (value, title) ->
                    TeamSheetViews.ChipItem(getString(title), value == chosen, enabled) { checked -> if (checked) onChoose(value) }
                },
                dark,
                single = true,
            ).contentDescription = getString(R.string.relevance_more_or_less)
    }

    private fun strengthChoice(
        parent: LinearLayout,
        chosen: Int,
        enabled: Boolean,
        onChoose: (Int) -> Unit,
    ) {
        views
            .chips(
                parent,
                RelevanceLearned.strengthChoices.map { (value, title) ->
                    TeamSheetViews.ChipItem(getString(title), value == chosen, enabled) { checked -> if (checked) onChoose(value) }
                },
                dark,
                single = true,
            ).contentDescription = getString(R.string.relevance_strength)
    }

    private fun field(
        parent: LinearLayout,
        @androidx.annotation.StringRes title: Int,
        input: EditText,
    ) {
        parent.addView(views.text(getString(title), 13f, views.colors.textSecondary).apply { setPadding(0, dp(6), 0, 0) })
        parent.addView(input)
    }

    // RelevanceLearnedActivity.kt: an interest's label and description changed in place, as typed until Save, which
    // sends only what changed (RelevanceLearned.kt editorEdit).
    private fun interestEditor(
        parent: LinearLayout,
        row: InterestRow,
        draft: EditorDraft,
        state: RelevanceLearnedModel.InterestState,
    ) {
        val pending = state.pending
        val saving = pending != null && pending.interestId == row.id && pending.action == "edit" && (pending.label != null || pending.description != null)
        val label =
            views.input(draft.label, R.string.relevance_label) { model.editDraft(row.id, model.interestState().editing[row.id]?.copy(label = it) ?: return@input) }.apply {
                tag = "interest:${row.id}:label"
                filters = arrayOf(InputFilter.LengthFilter(RelevanceLearned.LABEL_CHARS))
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                isEnabled = !saving
            }
        val description =
            views.input(draft.description, R.string.relevance_description, lines = 2) {
                model.editDraft(row.id, model.interestState().editing[row.id]?.copy(description = it) ?: return@input)
            }.apply {
                tag = "interest:${row.id}:description"
                filters = arrayOf(InputFilter.LengthFilter(RelevanceLearned.DESCRIPTION_CHARS))
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES or InputType.TYPE_TEXT_FLAG_MULTI_LINE
                isEnabled = !saving
            }
        field(parent, R.string.relevance_label, label)
        field(parent, R.string.relevance_description, description)
        views.buttons(
            parent,
            views.button(getString(if (saving) R.string.relevance_saving else R.string.relevance_save), TeamSheetViews.Kind.MAIN, enabled = pending == null) {
                model.saveEditor(row.id)
            },
            views.button(getString(R.string.relevance_cancel), enabled = !saving) { model.closeEditor(row.id) },
        )
    }

    // RelevanceLearnedActivity.kt: "Add an interest in your own words", with More or Less and a strength, and Add.
    private fun addRow(
        group: LinearLayout,
        page: Page,
        state: RelevanceLearnedModel.InterestState,
    ) {
        val key = model.interestNoteKey(model.side, null)
        val busy = state.pending != null
        val adding = busy && state.pending?.action == "add"
        val draft = state.add
        val box = views.row(group, getString(R.string.relevance_add_title), getString(RelevanceLearned.addHint(page.learning)))
        box.addView(
            views.input(draft.text, R.string.relevance_add_placeholder) { model.addDraft(model.interestState().add.copy(text = it)) }.apply {
                tag = "interest:add:text"
                filters = arrayOf(InputFilter.LengthFilter(RelevanceLearned.DESCRIPTION_CHARS))
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                isEnabled = !adding
                contentDescription = getString(R.string.relevance_add_title)
            },
        )
        noteLine(box, key)
        directionChoice(box, draft.direction, !adding) {
            model.addDraft(model.interestState().add.copy(direction = it))
            render()
        }
        strengthChoice(box, draft.strength, !adding) {
            model.addDraft(model.interestState().add.copy(strength = it))
            render()
        }
        views.buttons(
            box,
            views.button(getString(if (adding) R.string.relevance_adding else R.string.relevance_add), TeamSheetViews.Kind.MAIN, enabled = !busy) {
                if (!model.addInterest()) binding.content.findViewWithTag<EditText>("interest:add:text")?.requestFocus()
            },
        )
    }

    // RelevanceLearnedActivity.kt: the removed interests, in a group of their own that stays closed until asked, each
    // with Restore.
    private fun removedInterests(
        content: LinearLayout,
        rows: List<InterestRow>,
        state: RelevanceLearnedModel.InterestState,
    ) {
        val group = views.group(content, getString(R.string.relevance_removed_group))
        views.row(group, null).addView(views.action(text(RelevanceLearned.removedToggle(rows.size, state.removedOpen)), null, true) { model.toggleRemoved() })
        if (!state.removedOpen) return
        for (row in rows) {
            val view = RelevanceLearned.interestView(row, viewerId, model.side)
            val box = views.row(group, null)
            box.addView(views.text(row.label, 15f, bold = true).apply { alpha = 0.75f })
            box.addView(views.text(row.description, 14f).apply { alpha = 0.75f })
            view.note?.let { box.addView(views.secondary(getString(it))) }
            interestMeta(box, row, view, false)
            noteLine(box, model.interestNoteKey(model.side, row.id))
            box.addView(views.line(views.action(getString(R.string.relevance_restore), null, state.pending == null) { model.changeInterest(row.id, "restore") }))
        }
    }

    // ===== More and less =====

    private fun drawVotes(content: LinearLayout) {
        val page = model.page(Kind.HISTORY)
        if (waiting(content, listOf(page))) return
        restarted(content, page)
        val rows = page.rowsOf<PressRow>()
        if (rows.isEmpty() && !page.hasMore) {
            empty(content, getString(RelevanceLearned.emptyText(Tab.VOTES, model.side)))
            return
        }
        val groups = RelevanceLearned.pressGroups(rows, System.currentTimeMillis())
        groups.forEachIndexed { index, (title, groupRows) ->
            val group = views.group(content, getString(title))
            groupRows.forEach { pressRow(group, it, page) }
            if (index == groups.lastIndex) listMore(group, page, Kind.HISTORY)
        }
    }

    // RelevanceLearnedActivity.kt: one press, with More like this and Less like this, the chosen one pressed, and Clear.
    // Pressing the other switches it, pressing the chosen one clears it, and a cleared press stays listed until the
    // screen opens again, so it can be pressed again.
    private fun pressRow(
        group: LinearLayout,
        row: PressRow,
        page: Page,
    ) {
        val key = model.noteKey(model.side, row.storyHash)
        val cleared = row.value == RelevancePress.NONE
        val box = views.row(group, null)
        if (cleared) box.alpha = 0.75f
        storyTitle(box, row.title, row.permalink)
        val who = if (model.side == RelevanceLearned.TEAM) text(RelevanceLearned.whoPressed(row, viewerId)) else null
        rowMeta(box, row.feedId, page, row.date, who, row.storyGone)
        noteLine(box, key)
        views.chips(
            box,
            listOf(RelevancePress.MORE to R.string.relevance_more, RelevancePress.LESS to R.string.relevance_less).map { (value, title) ->
                TeamSheetViews.ChipItem(getString(title), row.value == value, true) { _ -> model.pressFromList(row.storyHash, value) }
            },
            dark,
        )
        box.addView(
            views.line(
                views.action(getString(if (cleared) R.string.relevance_cleared else R.string.relevance_clear), null, !cleared) {
                    model.pressFromList(row.storyHash, RelevancePress.NONE)
                },
            ),
        )
    }

    // ===== What you taught =====

    private fun drawTaught(content: LinearLayout) {
        val side = model.side
        val team = side == RelevanceLearned.TEAM
        val pressKind = RelevanceLearned.tabLists(Tab.TAUGHT, side).first()
        val pressPage = model.page(pressKind)
        val page = model.page(Kind.CONTRIBUTIONS)
        readonlyNote(content, getString(RelevanceLearned.taughtNote(side)))
        if (waiting(content, listOf(pressPage, page))) return
        restarted(content, page)
        val presses = RelevanceLearned.taughtPresses(pressPage, viewerId, side)
        val (saves, opened) = RelevanceLearned.taughtGroups(page.rowsOf<ContributionRow>())
        if (presses.rows.isEmpty() && presses.complete && saves.isEmpty() && opened.isEmpty() && !page.hasMore) {
            empty(content, getString(RelevanceLearned.emptyText(Tab.TAUGHT, side)))
            return
        }
        val group = views.group(content, getString(if (team) R.string.relevance_presses_group_team else R.string.relevance_presses_group))
        presses.rows.forEach { taughtPressRow(group, it, pressPage) }
        val link = RelevanceLearned.allPressesLink(presses)
        if (link != null) {
            views.row(group, null).addView(views.action(text(link), null, true) { model.switchTab(Tab.VOTES) })
        } else if (presses.rows.isEmpty()) {
            views.row(group, null).addView(views.secondary(getString(R.string.relevance_no_presses)))
        }
        val sections =
            listOfNotNull(
                saves.takeIf { it.isNotEmpty() }?.let { (if (team) R.string.relevance_saves_group_team else R.string.relevance_saves_group) to it },
                opened.takeIf { it.isNotEmpty() }?.let { (if (team) R.string.relevance_opened_group_team else R.string.relevance_opened_group) to it },
            )
        sections.forEachIndexed { index, (title, rows) ->
            val section = views.group(content, getString(title))
            rows.forEach { contributionRow(section, it, page) }
            if (index == sections.lastIndex) listMore(section, page, Kind.CONTRIBUTIONS)
        }
        if (sections.isEmpty()) listMore(content, page, Kind.CONTRIBUTIONS)
    }

    // RelevanceLearnedActivity.kt: a removed press or contribution keeps its place, faded, saying it no longer teaches
    // relevance, with Undo; any other has what it was and Remove.
    private fun taughtRow(
        group: LinearLayout,
        key: String,
        title: String,
        permalink: String,
        feedId: String?,
        page: Page,
        date: String?,
        removed: Boolean,
        tag: CharSequence,
        onChange: (restore: Boolean) -> Unit,
    ) {
        val box = views.row(group, null)
        if (removed) box.alpha = 0.75f
        storyTitle(box, title, permalink)
        rowMeta(box, feedId, page, date, null, false)
        if (removed) box.addView(views.secondary(getString(R.string.relevance_removed_text)))
        noteLine(box, key)
        val pieces = mutableListOf<View>()
        if (!removed) pieces += pill(tag.toString())
        pieces += views.action(getString(if (removed) R.string.relevance_undo else R.string.relevance_remove), null, true) { onChange(removed) }
        box.addView(views.line(*pieces.toTypedArray()))
    }

    private fun taughtPressRow(
        group: LinearLayout,
        row: PressRow,
        page: Page,
    ) {
        val tag = getString(if (row.lastValue > 0) R.string.relevance_more else R.string.relevance_less)
        taughtRow(group, model.noteKey(model.side, row.storyHash), row.title, row.permalink, row.feedId, page, row.date, row.value == RelevancePress.NONE, tag) { restore ->
            model.removePress(row.storyHash, restore)
        }
    }

    private fun contributionRow(
        group: LinearLayout,
        row: ContributionRow,
        page: Page,
    ) {
        taughtRow(group, model.noteKey(model.side, row.key), row.title, row.permalink, row.feedId, page, row.date, row.excluded, text(RelevanceLearned.contributionLabel(row))) { restore ->
            model.changeContribution(row.key, restore)
        }
    }

    // ===== Sites =====

    private fun drawSites(content: LinearLayout) {
        val page = model.page(Kind.SITES)
        readonlyNote(content, getString(RelevanceLearned.sitesNote(model.side)))
        if (waiting(content, listOf(page))) return
        restarted(content, page)
        if (page.rows.isEmpty() && !page.hasMore) {
            empty(content, getString(RelevanceLearned.emptyText(Tab.SITES, model.side)))
            return
        }
        val (up, down) = RelevanceLearned.siteRows(page, ::siteTitle)
        val sections = listOfNotNull(up.takeIf { it.isNotEmpty() }?.let { R.string.relevance_ranked_up to it }, down.takeIf { it.isNotEmpty() }?.let { R.string.relevance_ranked_down to it })
        sections.forEachIndexed { index, (title, rows) ->
            val group = views.group(content, getString(title))
            rows.forEach { siteRow(group, it) }
            if (index == sections.lastIndex) listMore(group, page, Kind.SITES)
        }
        if (sections.isEmpty()) listMore(content, page, Kind.SITES)
    }

    // RelevanceLearnedActivity.kt: one site, its name, the habits behind its place, a bar as long as its pull in the
    // accent when its habits rank it up, and the way to the site's training while the person follows it.
    private fun siteRow(
        group: LinearLayout,
        row: RelevanceLearned.SiteShown,
    ) {
        val box = views.row(group, row.title)
        val facts = row.facts.map(::text).toMutableList<CharSequence>()
        if (!followed(row.feedId)) facts += getString(R.string.relevance_no_longer_in_feeds)
        if (facts.isNotEmpty()) box.addView(views.secondary(joined(facts)))
        val track =
            FrameLayout(this).apply {
                background = GradientDrawable().apply {
                    setColor(views.colors.meterTrack)
                    cornerRadius = dp(3).toFloat()
                }
                contentDescription = getString(if (row.up) R.string.relevance_ranks_up else R.string.relevance_ranks_down)
            }
        track.addView(
            View(this).apply {
                background = GradientDrawable().apply {
                    setColor(if (row.up) views.colors.accent else views.colors.textSecondary)
                    cornerRadius = dp(3).toFloat()
                }
            },
            FrameLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT),
        )
        box.addView(track, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(6)).apply { topMargin = dp(6) })
        track.post {
            track.getChildAt(0)?.let { fill ->
                fill.layoutParams = (fill.layoutParams as FrameLayout.LayoutParams).apply { width = track.width * row.width / 100 }
                fill.requestLayout()
            }
        }
        if (siteTitles.known(row.feedId)) {
            box.addView(views.line(views.action(getString(R.string.relevance_train_site), null, true) { trainSite(row.feedId) }))
        }
    }

    private fun trainSite(feedId: String) {
        lifecycleScope.launch {
            val feed = withContext(Dispatchers.IO) { dbHelper.getFeed(feedId) } ?: return@launch
            FeedIntelTrainerFragment.newInstance(feed, FeedSet.singleFeed(feedId)).show(supportFragmentManager, FeedIntelTrainerFragment::class.java.name)
        }
    }

    // ===== Reset =====

    // RelevanceLearnedActivity.kt: Reset at the foot of every tab for the side shown. It asks in place what will be
    // forgotten and what kept, with how many presses the header counted, and needs the word typed. A side that doesn't
    // exist yet has nothing to reset.
    private fun drawFooter(content: LinearLayout) {
        val profile = model.profile()
        if (profile.loaded && profile.exists == false) return
        val side = model.side
        val state = model.reset()
        val team = side == RelevanceLearned.TEAM
        if (!state.asking) {
            val box = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(4), dp(24), 0, 0)
            }
            box.addView(views.line(views.action(getString(if (team) R.string.relevance_reset_link_team else R.string.relevance_reset_link), null, true) { model.askReset() }))
            box.addView(views.secondary(getString(state.done ?: R.string.relevance_reset_footer_note)))
            content.addView(box)
            return
        }
        val question = RelevanceLearned.resetQuestion(side, model.headerPresses(), model.teamName ?: profile.answer?.let { RelevanceWhy.str(it, "team_name") })
        val box = views.notice(content, text(question.question), null, warning = true)
        val words = listOfNotNull<CharSequence>(text(question.forgets), getString(question.interests), getString(question.keeps), question.activity?.let(::getString))
        box.addView(views.text(joined(words, " "), 14f).apply { setPadding(0, dp(4), 0, 0) })
        box.addView(views.text(getString(R.string.relevance_reset_prompt, RelevanceLearned.RESET_WORD), 13f, views.colors.textSecondary).apply { setPadding(0, dp(8), 0, 0) })
        box.addView(
            views.input(state.word, R.string.relevance_reset) { model.resetWord(it) }.apply {
                tag = "reset:word"
                hint = null
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                textDirection = View.TEXT_DIRECTION_LTR
                isEnabled = !state.busy
            },
        )
        // RelevanceLearnedActivity.kt: a refusal says the server's words; a word that isn't the one names the word.
        state.failure?.let { box.addView(views.error(it.message ?: getString(it.text, RelevanceLearned.RESET_WORD))) }
        views.buttons(
            box,
            views.button(getString(if (state.busy) R.string.relevance_resetting else R.string.relevance_reset), TeamSheetViews.Kind.DESTRUCTIVE, enabled = !state.busy) {
                model.confirmReset()
            },
            views.button(getString(R.string.relevance_cancel), enabled = !state.busy) { model.cancelReset() },
        )
    }

    // ===== Dates =====

    // RelevanceLearnedActivity.kt: a day in the reader's own language, with its year when it isn't this one.
    private fun dayLabel(day: LocalDate): String {
        val millis = day.atTime(12, 0).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        val flags = DateUtils.FORMAT_SHOW_DATE or if (day.year == LocalDate.now().year) DateUtils.FORMAT_NO_YEAR else DateUtils.FORMAT_SHOW_YEAR
        return DateUtils.formatDateTime(this, millis, flags)
    }

    // RelevanceLearnedActivity.kt: when a press or contribution was made: today and yesterday with the time, then the day.
    private fun whenLabel(value: String?): String {
        val millis = RelevanceLearned.parseMillis(value) ?: return ""
        val zone = ZoneId.systemDefault()
        val day = java.time.Instant.ofEpochMilli(millis).atZone(zone).toLocalDate()
        val today = LocalDate.now(zone)
        val time = DateUtils.formatDateTime(this, millis, DateUtils.FORMAT_SHOW_TIME)
        return when (day) {
            today -> getString(R.string.relevance_today_at, time)
            today.minusDays(1) -> getString(R.string.relevance_yesterday_at, time)
            else -> dayLabel(day)
        }
    }

    companion object {
        private const val EXTRA_TAB = "relevance_tab"
        private const val EXTRA_SCOPE = "relevance_scope"
        private const val STATE_TAB = "relevance_tab"
        private const val STATE_SCOPE = "relevance_scope"
        private const val SEPARATOR = " · "
        private val LINK = Regex("^https?://", RegexOption.IGNORE_CASE)

        /** Opens the screen on a tab and a side: the team's only for an account on a team. */
        fun start(
            context: Context,
            tab: Tab = Tab.INTERESTS,
            scope: String = RelevanceLearned.PERSONAL,
        ) {
            context.startActivity(
                Intent(context, RelevanceLearnedActivity::class.java)
                    .putExtra(EXTRA_TAB, tab.name)
                    .putExtra(EXTRA_SCOPE, scope),
            )
        }
    }
}
