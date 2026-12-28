package com.newsblur.organize.ai

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import kotlinx.coroutines.flow.StateFlow

/**
 * ReorganizeTab.kt: the Reorganize with AI tab of Organize Sites (reader_organizer_ai.js). The steps along the top,
 * then the screen the proposal is on: setup, the run's progress, the review, the question before applying, or what
 * applying did with its undo. A first load has a screen of its own until the status answers.
 */
@Composable
fun ReorganizeTab(
    palette: OrganizePalette.Colors,
    wide: Boolean,
    folderVersion: StateFlow<Int>,
    onFoldersChanged: () -> Unit,
    onUpgrade: () -> Unit,
    onDone: () -> Unit,
) {
    val viewModel: ReorganizeViewModel = hiltViewModel()
    val state by viewModel.state.collectAsStateWithLifecycle()
    val version by folderVersion.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { viewModel.start() }
    LaunchedEffect(Unit) {
        viewModel.eventFlow.collect { event -> if (event == ReorganizeEvent.FoldersChanged) onFoldersChanged() }
    }
    // ReorganizeTab.kt: a feed list sync brings new favicons and sites, which the rows draw from.
    LaunchedEffect(version) { if (version > 0) viewModel.loadFavicons() }
    // ReorganizeTab.kt: back steps out of a question or a revisited step before it closes the screen.
    BackHandler(enabled = state.confirming && !state.applying) { viewModel.backToReview() }
    BackHandler(enabled = state.askingUndo && !state.undoing) { viewModel.cancelUndo() }
    val returnStep = listOf(ReorganizeStep.REVIEW, ReorganizeStep.APPLY).firstOrNull { state.revisitingSetup && state.canVisit(it) }
    BackHandler(enabled = returnStep != null) { returnStep?.let(viewModel::visitStep) }

    val icons =
        remember(state.favicons, state.proposal?.suggestedFeeds) {
            ReorganizeIconSource(viewModel.iconLoader, state.favicons, state.proposal?.suggestedFeeds.orEmpty())
        }
    CompositionLocalProvider(LocalReorganizeIcons provides icons) {
        Column(Modifier.fillMaxSize()) {
            when {
                state.loadFailed -> LoadFailed(palette, onRetry = { viewModel.load() })
                !state.loaded -> FirstLoad(palette)
                else -> {
                    Steps(state, palette, onStep = viewModel::visitStep)
                    if (state.loading) {
                        LinearProgressIndicator(Modifier.fillMaxWidth().height(2.dp), color = palette.link, trackColor = Color.Transparent)
                    }
                    state.notice?.let { notice ->
                        val text = if (notice.done) stringResource(R.string.organize_ai_restored) else ReorganizeText.errorMessage(notice.code).text()
                        if (notice.done) {
                            Text(
                                text,
                                Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 12.dp, vertical = 4.dp)
                                    .clip(RoundedCornerShape(6.dp))
                                    .background(palette.greenWash)
                                    .padding(10.dp),
                                color = palette.green,
                                style = MaterialTheme.typography.bodySmall,
                                fontWeight = FontWeight.SemiBold,
                            )
                        } else {
                            ErrorText(text, palette, Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
                        }
                    }
                    Box(Modifier.weight(1f).fillMaxWidth()) {
                        when (state.screen) {
                            ReorganizeScreen.SETUP -> ReorganizeSetupScreen(state, viewModel, palette, wide)
                            ReorganizeScreen.PROGRESS -> ProgressScreen(state, palette)
                            ReorganizeScreen.REVIEW -> ReorganizeReviewScreen(state, viewModel, palette, wide, onUpgrade)
                            ReorganizeScreen.CONFIRM -> ConfirmScreen(state, viewModel, palette, onUpgrade)
                            ReorganizeScreen.APPLIED -> AppliedScreen(state, viewModel, palette, onDone)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FirstLoad(palette: OrganizePalette.Colors) {
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        CircularProgressIndicator(color = palette.link, strokeWidth = 3.dp, modifier = Modifier.size(36.dp))
        Text(
            stringResource(R.string.organize_ai_checking),
            Modifier.padding(24.dp),
            color = palette.textMuted,
            textAlign = TextAlign.Center,
            style = MaterialTheme.typography.bodyMedium,
        )
    }
}

@Composable
private fun LoadFailed(
    palette: OrganizePalette.Colors,
    onRetry: () -> Unit,
) {
    Column(
        Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
    ) {
        ErrorText(stringResource(R.string.organize_ai_load_failed), palette)
        OrganizeButton(stringResource(R.string.organize_ai_try_again), ButtonKind.GREY, palette, onClick = onRetry)
    }
}

/** Set up, Review, Apply: the current step bold, the others tappable only when they can be visited. */
@Composable
private fun Steps(
    state: ReorganizeState,
    palette: OrganizePalette.Colors,
    onStep: (ReorganizeStep) -> Unit,
) {
    val steps =
        listOf(
            ReorganizeStep.SETUP to stringResource(R.string.organize_ai_step_setup),
            ReorganizeStep.REVIEW to stringResource(R.string.organize_ai_step_review),
            ReorganizeStep.APPLY to stringResource(R.string.organize_ai_step_apply),
        )
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        steps.forEachIndexed { index, (step, label) ->
            if (index > 0) HorizontalDivider(Modifier.widthIn(min = 12.dp, max = 28.dp).padding(horizontal = 4.dp), color = palette.border)
            val current = state.currentStep == step
            val enabled = !current && state.canVisit(step)
            Row(
                Modifier
                    .clip(RoundedCornerShape(16.dp))
                    .clickable(enabled = enabled, role = Role.Tab) { onStep(step) }
                    .padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    Modifier
                        .size(22.dp)
                        .clip(CircleShape)
                        .background(if (current) palette.link else Color.Transparent)
                        .border(1.dp, if (current) palette.link else if (enabled) palette.textMuted else palette.border, CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        (index + 1).toString(),
                        // ReorganizeTab.kt: the current step's number sits on the link color, so it takes the page's own
                        // background, dark on light themes and light on dark ones.
                        color = if (current) palette.background else if (enabled) palette.text else palette.textFaint,
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Bold,
                    )
                }
                Text(
                    label,
                    Modifier.padding(start = 6.dp),
                    color = if (current) palette.textStrong else if (enabled) palette.link else palette.textFaint,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = if (current) FontWeight.Bold else FontWeight.Normal,
                    maxLines = 1,
                )
            }
        }
    }
    HorizontalDivider(color = palette.divider)
}

// ============
// = Progress =
// ============

@Composable
private fun ProgressScreen(
    state: ReorganizeState,
    palette: OrganizePalette.Colors,
) {
    val proposal = state.proposal ?: return
    val progress = state.progress
    val done = progress?.done ?: 0
    val total = progress?.total ?: 0
    val fraction = if (total > 0) (done.toFloat() / total).coerceIn(0f, 1f) else 0f
    val progressLabel = stringResource(R.string.organize_ai_progress)
    CenterColumn {
        Text(
            stringResource(if (proposal.revises != null) R.string.organize_ai_revising_title else R.string.organize_ai_working_title),
            color = palette.textStrong,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        LinearProgressIndicator(
            progress = { fraction.coerceAtLeast(0.02f) },
            modifier = Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp)).semantics { contentDescription = progressLabel },
            color = palette.greenSolid,
            trackColor = palette.fill,
            drawStopIndicator = {},
        )
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            proposal.progressSteps.forEach { step ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(20.dp), contentAlignment = Alignment.Center) {
                        when (step.state) {
                            "done" -> Icon(Icons.Rounded.Check, null, Modifier.size(18.dp), tint = palette.green)
                            "current" -> CircularProgressIndicator(Modifier.size(15.dp), color = palette.link, strokeWidth = 2.dp)
                            else -> Box(Modifier.size(10.dp).clip(CircleShape).border(1.5.dp, palette.border, CircleShape))
                        }
                    }
                    Text(
                        ReorganizeText.progressStep(step).text(),
                        Modifier.padding(start = 10.dp),
                        color =
                            when (step.state) {
                                "current" -> palette.textStrong
                                "done" -> palette.text
                                else -> palette.textQuiet
                            },
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = if (step.state == "current") FontWeight.SemiBold else FontWeight.Normal,
                    )
                }
            }
        }
    }
}

@Composable
private fun CenterColumn(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 520.dp).fillMaxWidth().padding(horizontal = 20.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) { content() }
    }
}

// ===========
// = Confirm =
// ===========

@Composable
private fun ConfirmScreen(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    onUpgrade: () -> Unit,
) {
    val review = state.review ?: return
    val tally = review.tally
    val canApply = state.limits?.canApply ?: true
    CenterColumn {
        Text(
            pluralStringResource(R.plurals.organize_ai_confirm_title, tally.approved, ReorganizeText.count(tally.approved)),
            color = palette.textStrong,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        if (tally.open > 0) {
            CenterText(pluralStringResource(R.plurals.organize_ai_confirm_open, tally.open, ReorganizeText.count(tally.open)), palette)
        }
        CenterText(
            pluralStringResource(R.plurals.organize_ai_confirm_undo_days, ReorganizeText.UNDO_DAYS, ReorganizeText.count(ReorganizeText.UNDO_DAYS)),
            palette,
        )
        Summary(ReorganizeText.confirmLines(tally), stringResource(R.string.organize_ai_nothing_changes), palette)
        ReorganizeText.suggestRoom(review.suggest.room, tally.added)?.let { lines -> CenterText(lines.joinedText(), palette) }
        if (tally.unsubscribed > 0) {
            Text(
                pluralStringResource(R.plurals.organize_ai_unsubscribe_warning, tally.unsubscribed, ReorganizeText.count(tally.unsubscribed)),
                color = palette.red,
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center,
            )
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OrganizeButton(
                stringResource(R.string.organize_ai_back_to_review),
                ButtonKind.GREY,
                palette,
                Modifier.weight(1f),
                enabled = !state.applying,
                onClick = viewModel::backToReview,
            )
            if (canApply) {
                OrganizeButton(
                    stringResource(if (state.applying) R.string.organize_ai_applying else R.string.organize_ai_apply_changes),
                    ButtonKind.GREEN,
                    palette,
                    Modifier.weight(1f),
                    enabled = !state.applying,
                    onClick = viewModel::apply,
                )
            }
        }
        if (!canApply) ArchiveCallout(stringResource(R.string.organize_ai_needs_archive), palette, onUpgrade)
    }
}

@Composable
private fun CenterText(
    text: String,
    palette: OrganizePalette.Colors,
) {
    Text(text, color = palette.text, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
}

/** What an apply does or did, a line for each kind with anything in it (make_summary). */
@Composable
private fun Summary(
    lines: List<UiText>,
    nothing: String,
    palette: OrganizePalette.Colors,
) {
    if (lines.isEmpty()) {
        CenterText(nothing, palette)
        return
    }
    val shape = RoundedCornerShape(8.dp)
    Column(
        Modifier.fillMaxWidth().clip(shape).background(palette.surface).border(1.dp, palette.border, shape).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        lines.forEach { line ->
            Row(verticalAlignment = Alignment.Top) {
                Box(Modifier.padding(top = 7.dp).size(6.dp).clip(CircleShape).background(palette.green))
                Text(line.text(), Modifier.padding(start = 10.dp), color = palette.text, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

// ===========
// = Applied =
// ===========

@Composable
private fun AppliedScreen(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    onDone: () -> Unit,
) {
    val proposal = state.proposal ?: return
    val finished = proposal.status == "applied"
    val date = ReorganizeText.formatDate(proposal.appliedDate, withTime = true)
    val applied = proposal.applied
    CenterColumn {
        Text(
            stringResource(if (finished) R.string.organize_ai_folders_updated else R.string.organize_ai_didnt_finish),
            color = palette.textStrong,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        if (finished) {
            date?.let { CenterText(stringResource(R.string.organize_ai_applied_on, it), palette) }
        } else {
            CenterText(if (date != null) stringResource(R.string.organize_ai_stopped_on, date) else stringResource(R.string.organize_ai_stopped), palette)
            if (proposal.canUndo) CenterText(stringResource(R.string.organize_ai_undo_puts_back), palette)
        }
        if (finished) {
            Summary(applied?.let(ReorganizeText::appliedLines).orEmpty(), stringResource(R.string.organize_ai_nothing_changed), palette)
            val skipped = applied?.skipped.orEmpty()
            if (skipped.isNotEmpty()) {
                Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            pluralStringResource(R.plurals.organize_ai_skipped_count, skipped.size, ReorganizeText.count(skipped.size)),
                            Modifier.weight(1f),
                            color = palette.text,
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        Text(
                            stringResource(if (state.showingSkipped) R.string.organize_ai_hide_them else R.string.organize_ai_show_them),
                            Modifier.clip(RoundedCornerShape(4.dp)).clickable(role = Role.Button, onClick = viewModel::toggleSkipped).padding(6.dp),
                            color = palette.link,
                            style = MaterialTheme.typography.labelLarge,
                        )
                    }
                    if (state.showingSkipped) {
                        skipped.forEach { item ->
                            Column(Modifier.fillMaxWidth().padding(start = 8.dp)) {
                                Text(ReorganizeText.skippedTitle(item).text(), color = palette.text, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                                Text(ReorganizeText.skipReason(item.reason).text(), color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
            }
        }
        if (state.askingUndo && proposal.canUndo) {
            UndoQuestion(state, viewModel, palette)
        } else {
            Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (proposal.canUndo) {
                    OrganizeButton(stringResource(R.string.organize_ai_undo_start), ButtonKind.GREY, palette, Modifier.fillMaxWidth(), onClick = viewModel::askUndo)
                }
                if (proposal.status == "applied") {
                    OrganizeButton(stringResource(R.string.organize_ai_reorganize_again), ButtonKind.GREY, palette, Modifier.fillMaxWidth(), onClick = viewModel::reorganizeAgain)
                }
                OrganizeButton(stringResource(R.string.organize_ai_done), ButtonKind.GREEN, palette, Modifier.fillMaxWidth(), onClick = onDone)
            }
            val until = if (proposal.canUndo) ReorganizeText.formatDate(proposal.undoUntil, withTime = true) else null
            val note =
                when {
                    !proposal.canUndo -> stringResource(R.string.organize_ai_cannot_undo)
                    until != null -> stringResource(R.string.organize_ai_undo_until, until)
                    else -> null
                }
            note?.let { NoteText(it, palette) }
        }
    }
}

@Composable
private fun UndoQuestion(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
) {
    val shape = RoundedCornerShape(8.dp)
    // ReorganizeTab.kt: the question opens below the summary, under the bottom of a phone's screen, so it scrolls up
    // to show its buttons.
    val visible = remember { BringIntoViewRequester() }
    LaunchedEffect(Unit) { visible.bringIntoView() }
    Column(
        Modifier
            .fillMaxWidth()
            .bringIntoViewRequester(visible)
            .clip(shape)
            .background(palette.questionWash)
            .border(1.dp, palette.questionEdge, shape)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(stringResource(R.string.organize_ai_undo_title), color = palette.textStrong, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        ReorganizeText.undoLines(state.proposal?.applied).forEach { line ->
            Row(verticalAlignment = Alignment.Top) {
                Box(Modifier.padding(top = 7.dp).size(5.dp).clip(CircleShape).background(palette.textMuted))
                Text(line.text(), Modifier.padding(start = 8.dp), color = palette.text, style = MaterialTheme.typography.bodySmall)
            }
        }
        Row(Modifier.fillMaxWidth().heightIn(min = 44.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OrganizeButton(
                stringResource(R.string.organize_ai_keep_new),
                ButtonKind.GREY,
                palette,
                Modifier.weight(1f),
                enabled = !state.undoing,
                onClick = viewModel::cancelUndo,
            )
            OrganizeButton(
                stringResource(if (state.undoing) R.string.organize_ai_undoing else R.string.organize_ai_undo),
                ButtonKind.RED,
                palette,
                Modifier.weight(1f),
                enabled = !state.undoing,
                onClick = viewModel::undo,
            )
        }
    }
}
