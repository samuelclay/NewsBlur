package com.newsblur.organize.ai

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R
import com.newsblur.design.OrganizePalette

/**
 * ReorganizeReviewScreen.kt: the review step, as the web's make_review_screen lays it out. On a tablet the list sits
 * beside the right-hand column (Your decisions, Filter, Dead sites, Suggested sites, Folders after, Ask AI to revise
 * and Apply). On a phone the list fills the screen under the By folder / All moves / Final preview switch, a bar
 * along the bottom keeps the decision counts and Apply, and Overview opens the rest of that column as a sheet.
 */
sealed interface ReviewItem {
    val key: String

    data class Card(
        val card: ReviewCard,
    ) : ReviewItem {
        override val key get() = "card:" + card.folderId
    }

    data class Unchanged(
        val folders: List<ReviewFolder>,
    ) : ReviewItem {
        override val key get() = "unchanged"
    }

    data class Dead(
        val rows: List<ReviewDead>,
    ) : ReviewItem {
        override val key get() = "dead"
    }

    data object Legend : ReviewItem {
        override val key get() = "legend"
    }

    data class Route(
        val move: ReviewMove,
    ) : ReviewItem {
        override val key get() = "route:" + move.id
    }

    data class ListAdds(
        val adds: List<ReviewAdd>,
    ) : ReviewItem {
        override val key get() = "list-adds"
    }

    data class Preview(
        val item: PreviewItem,
    ) : ReviewItem {
        override val key get() = item.key
    }

    data class Foot(
        val foot: PreviewFoot,
    ) : ReviewItem {
        override val key get() = "preview-foot"
    }

    data class Empty(
        val nothingFound: Boolean,
    ) : ReviewItem {
        override val key get() = "empty"
    }
}

/** The view the list shows: In two folders is a filter of All moves (effective_review_view). */
fun effectiveReviewView(
    view: String,
    filter: String,
): String =
    when {
        view == "preview" -> "preview"
        filter == "both" -> "list"
        else -> view
    }

/** What the list shows, in order, from the review and the reader's view and filter (render_review). */
fun buildReviewItems(
    review: Review,
    view: String,
    filter: String,
    collapsed: Map<String, Boolean>,
): List<ReviewItem> {
    val shows = { filters: List<String> -> filters.contains(filter) }
    val items = mutableListOf<ReviewItem>()
    if (view == "preview") {
        flattenPreview(review.previewFolders, collapsed).forEach { items += ReviewItem.Preview(it) }
        items += ReviewItem.Foot(review.previewFoot)
        return items
    }
    val dead = review.dead.filter { shows(it.filters) && (it.group == "failing" || it.group == "quiet") }
    var anyShown = false
    if (view == "list") {
        if (filter == "both") items += ReviewItem.Legend
        review.moves.filter { shows(it.filters) }.forEach {
            items += ReviewItem.Route(it)
            anyShown = true
        }
        val adds = review.adds.filter { shows(it.filters) }
        if (adds.isNotEmpty()) {
            items += ReviewItem.ListAdds(adds)
            anyShown = true
        }
    } else {
        review.cards.filter { shows(it.filters) && review.folders.containsKey(it.folderId) }.forEach {
            items += ReviewItem.Card(it)
            anyShown = true
        }
        if (filter == "all") {
            val unchanged = review.unchanged.mapNotNull { review.folders[it] }
            if (unchanged.isNotEmpty()) items += ReviewItem.Unchanged(unchanged)
        }
    }
    if (dead.isNotEmpty()) items += ReviewItem.Dead(dead)
    if (!anyShown && dead.isEmpty()) items += ReviewItem.Empty(nothingFound = !review.hasItems)
    return items
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReorganizeReviewScreen(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    wide: Boolean,
    onUpgrade: () -> Unit,
) {
    val review = state.review ?: return
    val proposalId = state.proposal?.id
    val view = effectiveReviewView(state.view, state.filter)
    var collapsed by remember(proposalId) { mutableStateOf(mapOf<String, Boolean>()) }
    var focusRow by remember { mutableStateOf<String?>(null) }
    var pendingScroll by remember { mutableStateOf<String?>(null) }
    var chooserMove by remember { mutableStateOf<String?>(null) }
    var showOverview by rememberSaveable { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val items = remember(review, view, state.filter, collapsed) { buildReviewItems(review, view, state.filter, collapsed) }
    val team = if (state.teamProposal) state.teamName else null
    val ctx = ReviewContext(review, state.overlay, state.filter, palette, focusRow, busy = false, team = team)
    val openLink = openLinkAction()

    // ReorganizeReviewScreen.kt: a new view or filter starts the list at its top, unless it opened to go somewhere.
    LaunchedEffect(view, state.filter) {
        if (pendingScroll == null) listState.scrollToItem(0)
    }
    LaunchedEffect(pendingScroll, items) {
        val target = pendingScroll ?: return@LaunchedEffect
        val index = items.indexOfFirst { it.key == target }.takeIf { it >= 0 } ?: items.indexOfFirst { it.key == "unchanged" }
        if (index >= 0) listState.animateScrollToItem(index)
        pendingScroll = null
    }

    val showFoldersAll = {
        if (view != "folders" || state.filter != "all") {
            viewModel.setView("folders")
            viewModel.setFilter("all")
        }
    }
    val goToFolder = { folderId: String ->
        if (view == "preview") {
            val ancestors = previewAncestors(review.previewFolders, folderId).orEmpty()
            collapsed = collapsed + ancestors.associateWith { false }
            pendingScroll = "preview-folder:$folderId"
        } else {
            showFoldersAll()
            pendingScroll = "card:$folderId"
        }
    }
    val actions =
        ReviewActions(
            toggleMove = viewModel::toggleMove,
            route = viewModel::route,
            openChooser = { chooserMove = it.id },
            jump = { move, side ->
                val card = review.cards.firstOrNull { if (side == "in") it.arriving.contains(move.id) else it.leaving.contains(move.id) }
                if (card != null) {
                    showFoldersAll()
                    pendingScroll = "card:" + card.folderId
                    focusRow = side + ":" + move.id
                }
            },
            toggleOp = viewModel::toggleOp,
            dead = viewModel::dead,
            toggleAdd = viewModel::toggleAdd,
            toggleIcon = viewModel::toggleIcon,
            bulk = viewModel::bulk,
            toggleCardLock = viewModel::toggleCardLock,
            previewChange = viewModel::previewChange,
            openLink = openLink,
        )

    val list: @Composable (Modifier) -> Unit = { modifier ->
        Column(modifier) {
            // ReorganizeReviewScreen.kt: who made the team's proposal and when, and who revised it, above the review on
            // every width, since a phone keeps the sidebar in its Overview sheet (made_by_sentence).
            state.proposal?.let { ReorganizeTeamText.madeBy(it) }?.let {
                NoteText(it.text(), palette, Modifier.padding(start = 12.dp, end = 12.dp, top = 8.dp))
            }
            val views =
                listOf(
                    "folders" to stringResource(R.string.organize_ai_view_folders),
                    "list" to stringResource(R.string.organize_ai_view_list),
                    "preview" to stringResource(R.string.organize_ai_view_preview),
                )
            com.newsblur.organize.OrganizeSegmented(
                views,
                view,
                viewModel::setView,
                palette,
                Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            )
            if (!wide && state.filter != "all" && view != "preview") {
                FilterChip(state.filter, palette, onOpen = { showOverview = true }, onClear = { viewModel.setFilter("all") })
            }
            val reviewError = state.reviewError ?: if (state.errorCode == "locks_failed") "locks_failed" else null
            reviewError?.let { ErrorText(state.errorText(it).text(), palette, Modifier.padding(horizontal = 12.dp, vertical = 4.dp)) }
            LazyColumn(
                Modifier.weight(1f).fillMaxWidth(),
                state = listState,
                contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(if (view == "preview") 0.dp else 10.dp),
            ) {
                items(items, key = { it.key }) { item ->
                    when (item) {
                        is ReviewItem.Card -> ReviewCardView(item.card, ctx, actions)
                        is ReviewItem.Unchanged -> UnchangedList(item.folders, palette)
                        is ReviewItem.Dead -> DeadCard(item.rows, ctx, actions)
                        ReviewItem.Legend -> NoteText(stringResource(R.string.organize_ai_moves_legend), palette, Modifier.padding(4.dp))
                        is ReviewItem.Route -> ListBox(palette) { RouteRow(item.move, ctx, actions) }
                        is ReviewItem.ListAdds -> ListAddsBlock(item.adds, ctx, actions)
                        is ReviewItem.Preview ->
                            when (val row = item.item) {
                                is PreviewItem.Folder ->
                                    PreviewFolderRow(row, ctx, onToggle = {
                                        collapsed = collapsed + (row.node.id to !row.collapsed)
                                    }, actions)
                                is PreviewItem.Site -> PreviewSiteRow(row, ctx, actions)
                            }
                        is ReviewItem.Foot -> PreviewFootLine(item.foot, ctx)
                        is ReviewItem.Empty ->
                            Text(
                                stringResource(if (item.nothingFound) R.string.organize_ai_nothing_found else R.string.organize_ai_nothing_matches),
                                Modifier.fillMaxWidth().padding(vertical = 40.dp),
                                color = palette.textMuted,
                                textAlign = TextAlign.Center,
                                style = MaterialTheme.typography.bodyMedium,
                            )
                    }
                }
            }
        }
    }

    if (wide) {
        Row(Modifier.fillMaxSize()) {
            list(Modifier.weight(1f).fillMaxHeight())
            VerticalDivider(color = palette.divider)
            // ReorganizeReviewScreen.kt: the apply area stays at the foot of the sidebar while the rest scrolls, as the
            // web's .NB-organizer-ai-apply is sticky.
            Column(Modifier.width(340.dp).fillMaxHeight()) {
                Column(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 16.dp)
                        .padding(bottom = 16.dp),
                ) {
                    ReviewSidebar(state, review, view, palette, viewModel, goToFolder, onUpgrade, includeTally = true, applyNotes = false)
                }
                HorizontalDivider(color = palette.divider)
                SidebarApply(state, review, palette, onApply = viewModel::confirmApply, onUpgrade = onUpgrade)
            }
        }
    } else {
        Column(Modifier.fillMaxSize()) {
            list(Modifier.weight(1f).fillMaxWidth())
            ReviewBottomBar(state, review, palette, onOverview = { showOverview = true }, onApply = viewModel::confirmApply, onUpgrade = onUpgrade)
        }
        if (showOverview) {
            ModalBottomSheet(
                onDismissRequest = { showOverview = false },
                sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
                containerColor = palette.background,
            ) {
                Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 32.dp)) {
                    Text(
                        stringResource(R.string.organize_ai_overview),
                        color = palette.textStrong,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                    ReviewSidebar(
                        state,
                        review,
                        view,
                        palette,
                        viewModel,
                        onGoToFolder = {
                            showOverview = false
                            goToFolder(it)
                        },
                        onUpgrade = onUpgrade,
                        includeTally = true,
                        applyNotes = true,
                    )
                }
            }
        }
    }

    chooserMove?.let { id ->
        val move = review.movesById[id]
        if (move == null) {
            chooserMove = null
        } else {
            FolderChooserSheet(move, review, state.overlay, palette, onDismiss = { chooserMove = null }) { option ->
                chooserMove = null
                viewModel.chooseFolder(move, option)
            }
        }
    }
}

@Composable
private fun FilterChip(
    filter: String,
    palette: OrganizePalette.Colors,
    onOpen: () -> Unit,
    onClear: () -> Unit,
) {
    Row(Modifier.padding(horizontal = 12.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        val shape = RoundedCornerShape(14.dp)
        Row(
            Modifier.clip(shape).background(palette.selected).border(1.dp, palette.border, shape),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                stringResource(R.string.organize_ai_filter) + ": " + filterName(filter),
                Modifier.clickable(role = Role.Button, onClick = onOpen).padding(start = 12.dp, top = 6.dp, bottom = 6.dp),
                color = palette.textStrong,
                style = MaterialTheme.typography.labelMedium,
            )
            Box(Modifier.size(32.dp).clickable(role = Role.Button, onClick = onClear), contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.Close, stringResource(R.string.organize_ai_filter_all), Modifier.size(14.dp), tint = palette.textMuted)
            }
        }
    }
}

@Composable
private fun filterName(filter: String): String =
    stringResource(
        when (filter) {
            "open" -> R.string.organize_ai_filter_open
            "no" -> R.string.organize_ai_filter_no
            "both" -> R.string.organize_ai_filter_both
            "suggested" -> R.string.organize_ai_filter_suggested
            else -> R.string.organize_ai_filter_all
        },
    )

@Composable
private fun ListBox(
    palette: OrganizePalette.Colors,
    content: @Composable () -> Unit,
) {
    val shape = RoundedCornerShape(10.dp)
    Box(Modifier.fillMaxWidth().clip(shape).background(palette.surface).border(1.dp, palette.border, shape)) { content() }
}

@Composable
private fun ListAddsBlock(
    adds: List<ReviewAdd>,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    ListBox(ctx.palette) {
        Column(Modifier.padding(vertical = 6.dp)) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                SuggestIcon(ctx.palette, Modifier.padding(end = 4.dp))
                Text(
                    ReorganizeText.sectionTitle("suggested", adds.size).text().uppercase(),
                    color = ctx.palette.link,
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                )
            }
            adds.forEach { AddRow(it, ctx, actions, inList = true) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun UnchangedList(
    folders: List<ReviewFolder>,
    palette: OrganizePalette.Colors,
) {
    Column(Modifier.fillMaxWidth().padding(4.dp)) {
        Text(
            stringResource(R.string.organize_ai_no_changes).uppercase(),
            color = palette.textMuted,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.Bold,
        )
        FlowRow(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            folders.forEach { folder ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(folderLabel(folder), color = palette.text, style = MaterialTheme.typography.bodySmall)
                    Text(ReorganizeText.count(folder.after), Modifier.padding(start = 4.dp), color = palette.textQuiet, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

// ==============
// = Bottom bar =
// ==============

@Composable
private fun ReviewBottomBar(
    state: ReorganizeState,
    review: Review,
    palette: OrganizePalette.Colors,
    onOverview: () -> Unit,
    onApply: () -> Unit,
    onUpgrade: () -> Unit,
) {
    val tally = review.tally
    val canApply = state.limits?.canApply ?: review.canApply
    Column(Modifier.fillMaxWidth().background(palette.surface).navigationBarsPadding()) {
        HorizontalDivider(color = palette.divider)
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp), horizontalArrangement = Arrangement.SpaceEvenly) {
            TallyCount(tally.approved, stringResource(R.string.organize_ai_tally_approved), palette.green, palette)
            TallyCount(tally.rejected, stringResource(R.string.organize_ai_tally_rejected), palette.red, palette)
            TallyCount(tally.open, stringResource(R.string.organize_ai_tally_open), palette.amber, palette)
        }
        Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OrganizeButton(stringResource(R.string.organize_ai_overview), ButtonKind.GREY, palette, Modifier.weight(1f), onClick = onOverview)
            if (canApply) {
                OrganizeButton(
                    pluralStringResource(R.plurals.organize_ai_apply_count, tally.approved, ReorganizeText.count(tally.approved)),
                    ButtonKind.GREEN,
                    palette,
                    Modifier.weight(1.6f),
                    enabled = tally.approved > 0 && !state.applying,
                    onClick = onApply,
                )
            } else {
                OrganizeButton(stringResource(R.string.organize_ai_upgrade), ButtonKind.GREEN, palette, Modifier.weight(1.6f), onClick = onUpgrade)
            }
        }
    }
}

@Composable
private fun TallyCount(
    count: Int,
    label: String,
    color: Color,
    palette: OrganizePalette.Colors,
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(ReorganizeText.count(count), color = color, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        Text(label, Modifier.padding(start = 4.dp), color = palette.textMuted, style = MaterialTheme.typography.labelMedium)
    }
}

// ===========
// = Sidebar =
// ===========

@Composable
fun ReviewSidebar(
    state: ReorganizeState,
    review: Review,
    view: String,
    palette: OrganizePalette.Colors,
    viewModel: ReorganizeViewModel,
    onGoToFolder: (String) -> Unit,
    onUpgrade: () -> Unit,
    includeTally: Boolean,
    applyNotes: Boolean,
) {
    val tally = review.tally
    val overlay = state.overlay
    if (includeTally) {
        val decisions = if (state.teamProposal) R.string.organize_ai_team_decisions else R.string.organize_ai_your_decisions
        SideTitle(stringResource(decisions), palette)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TallyCell(tally.approved, stringResource(R.string.organize_ai_tally_approved), palette.green, palette, Modifier.weight(1f))
            TallyCell(tally.rejected, stringResource(R.string.organize_ai_tally_rejected), palette.red, palette, Modifier.weight(1f))
            TallyCell(tally.open, stringResource(R.string.organize_ai_tally_open), palette.amber, palette, Modifier.weight(1f))
        }
    }

    // The filters don't apply to the Final preview, so there they stay, dimmed and disabled.
    SideTitle(stringResource(R.string.organize_ai_filter), palette)
    val inert = view == "preview"
    val filters = listOf("all", "open", "no", "both") + if (review.adds.isNotEmpty()) listOf("suggested") else emptyList()
    val counts = mapOf("open" to tally.open, "no" to tally.rejected, "both" to tally.twoFolders, "suggested" to tally.suggested)
    Panel(palette) {
        filters.forEach { filter ->
            val pressed = state.filter == filter
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 36.dp)
                    .clip(RoundedCornerShape(6.dp))
                    .background(if (pressed && !inert) palette.selected else Color.Transparent)
                    .clickable(enabled = !inert, role = Role.RadioButton) { viewModel.setFilter(filter) }
                    .semantics { selected = pressed }
                    .padding(horizontal = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (filter == "suggested") SuggestIcon(palette, Modifier.padding(end = 4.dp))
                Text(
                    filterName(filter),
                    Modifier.weight(1f),
                    color = if (inert) palette.textFaint else palette.text,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = if (pressed) FontWeight.Bold else FontWeight.Normal,
                )
                counts[filter]?.let {
                    Text(ReorganizeText.count(it), color = if (inert) palette.textFaint else palette.textMuted, style = MaterialTheme.typography.labelMedium)
                }
            }
        }
    }

    if (review.deadGroups.any { it.total > 0 }) {
        SideTitle(stringResource(R.string.organize_ai_dead_sites), palette)
        Panel(palette) {
            review.deadGroups.filter { it.total > 0 }.forEach { group ->
                val pressed = overlay.deadGroupPressed(group)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    DeadGroupIcon(group.group, palette)
                    Text(
                        ReorganizeText.deadGroupLabel(group.group).text(),
                        Modifier.weight(1f).padding(start = 6.dp),
                        color = palette.text,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        pluralStringResource(R.plurals.organize_ai_sites, group.total, ReorganizeText.count(group.total)),
                        color = palette.textMuted,
                        style = MaterialTheme.typography.labelMedium,
                    )
                }
                com.newsblur.organize.OrganizeSegmented(
                    DEAD_ACTIONS.map { it to ReorganizeText.deadAction(it).text() },
                    pressed,
                    { viewModel.deadGroup(group, it) },
                    palette,
                    Modifier.fillMaxWidth(),
                    pressedColor = { deadColors(it, palette).first },
                )
                if (pressed == null) {
                    val split = DEAD_ACTIONS.filter { (group.counts[it] ?: 0) > 0 }
                    if (split.isNotEmpty()) {
                        NoteText(split.map { ReorganizeText.split(it, group.counts[it] ?: 0) }.joinedText("  "), palette)
                    }
                }
            }
        }
    }

    val suggest = review.suggest
    if (suggest.shown) {
        SideTitle(stringResource(R.string.organize_ai_suggested_sites), palette)
        Panel(palette) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                SuggestIcon(palette, Modifier.padding(end = 6.dp))
                Text(
                    pluralStringResource(R.plurals.organize_ai_sites, suggest.total, ReorganizeText.count(suggest.total)),
                    color = palette.text,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            com.newsblur.organize.OrganizeSegmented(
                listOf("none", "few", "some", "many").map { it to ReorganizeText.amountLabel(it).text() },
                overlay.level(review),
                viewModel::level,
                palette,
                Modifier.fillMaxWidth(),
            )
            if (suggest.skip > 0) {
                NoteText(
                    listOf(ReorganizeText.split("add", suggest.add), ReorganizeText.split("skip", suggest.skip)).joinedText("  "),
                    palette,
                )
            }
            // ReorganizeReviewScreen.kt: on the team's proposal the room is the team's sites left plus what this apply
            // frees, and the line says what may happen, never what will (team_room).
            if (state.teamProposal) {
                val room = ReorganizeTeamText.room(suggest, state.limits)
                ReorganizeTeamText.roomSentence(room, suggest.adding, state.teamName)?.let { NoteText(it.text(), palette) }
            } else {
                ReorganizeText.suggestRoom(suggest.room, suggest.adding)?.let { lines ->
                    NoteText(lines.joinedText(), palette)
                }
            }
        }
    }

    SideTitle(stringResource(R.string.organize_ai_folders_after), palette)
    Panel(palette) {
        review.outline.forEach { row ->
            val folder = review.folders[row.folderId]
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 32.dp)
                    .clip(RoundedCornerShape(4.dp))
                    .clickable(role = Role.Button) { onGoToFolder(row.folderId) }
                    .padding(start = (4 + row.depth * 12).dp, end = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (row.locked) LockIcon(palette, Modifier.padding(end = 4.dp))
                Text(
                    folderLabel(folder),
                    Modifier.weight(1f),
                    color = if (row.gone) palette.textQuiet else palette.text,
                    style = MaterialTheme.typography.bodySmall,
                    textDecoration = if (row.gone) TextDecoration.LineThrough else null,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (row.arrivals > 0) {
                    Text(
                        stringResource(R.string.organize_ai_outline_in, ReorganizeText.count(row.arrivals)),
                        Modifier.padding(start = 4.dp),
                        color = palette.green,
                        style = MaterialTheme.typography.labelSmall,
                    )
                }
                if (row.departures > 0) {
                    Text(
                        stringResource(R.string.organize_ai_outline_out, ReorganizeText.count(row.departures)),
                        Modifier.padding(start = 4.dp),
                        color = palette.red,
                        style = MaterialTheme.typography.labelSmall,
                    )
                }
                Text(
                    ReorganizeText.count(row.after),
                    Modifier.padding(start = 6.dp),
                    color = palette.textMuted,
                    style = MaterialTheme.typography.labelSmall,
                )
            }
        }
    }

    SideTitle(stringResource(R.string.organize_ai_ask_revise), palette)
    Panel(palette) {
        OutlinedTextField(
            value = state.reviseText,
            onValueChange = viewModel::setReviseText,
            modifier = Modifier.fillMaxWidth(),
            placeholder = { Text(stringResource(R.string.organize_ai_revise_hint), color = palette.textFaint) },
            minLines = 2,
            colors = organizeFieldColors(palette),
            textStyle = MaterialTheme.typography.bodyMedium,
        )
        OrganizeButton(
            stringResource(if (state.revising) R.string.organize_ai_revising else R.string.organize_ai_revise),
            ButtonKind.GREY,
            palette,
            Modifier.fillMaxWidth(),
            enabled = !state.revising,
            onClick = viewModel::revise,
        )
        state.reviseError?.let { error ->
            ErrorText(state.reviseErrorText(error, ReorganizeText.formatDate(error.nextDate, withTime = true)).text(), palette)
        }
        // ReorganizeReviewScreen.kt: on the team's proposal a teammate may have asked for it.
        val proposal = state.proposal
        proposal?.revisionRequest?.takeIf { it.isNotBlank() }?.let {
            NoteText(ReorganizeTeamText.revisedAs(proposal, it, state.userId).text(), palette)
        }
    }

    // ReorganizeReviewScreen.kt: on a phone the Apply button is in ReviewBottomBar, and the Overview sheet keeps the
    // notes that go with it. A tablet's SidebarApply has both.
    if (applyNotes) {
        val canApply = state.limits?.canApply ?: review.canApply
        Column(Modifier.padding(top = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!canApply) ArchiveCallout(stringResource(R.string.organize_ai_needs_archive), palette, onUpgrade)
            openNote(tally)?.let { NoteText(it, palette) }
        }
    }
}

/** The tablet sidebar's foot: Apply, or the Archive upgrade when the reader's plan can't apply, and what's still open. */
@Composable
private fun SidebarApply(
    state: ReorganizeState,
    review: Review,
    palette: OrganizePalette.Colors,
    onApply: () -> Unit,
    onUpgrade: () -> Unit,
) {
    val tally = review.tally
    val canApply = state.limits?.canApply ?: review.canApply
    Column(
        Modifier.fillMaxWidth().background(palette.background).navigationBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (canApply) {
            OrganizeButton(
                pluralStringResource(R.plurals.organize_ai_apply_count, tally.approved, ReorganizeText.count(tally.approved)),
                ButtonKind.GREEN,
                palette,
                Modifier.fillMaxWidth(),
                enabled = tally.approved > 0 && !state.applying,
                onClick = onApply,
            )
        } else {
            ArchiveCallout(stringResource(R.string.organize_ai_needs_archive), palette, onUpgrade)
        }
        openNote(tally)?.let { NoteText(it, palette) }
    }
}

@Composable
private fun openNote(tally: ReviewTally): String? =
    if (tally.open > 0) pluralStringResource(R.plurals.organize_ai_still_open, tally.open, ReorganizeText.count(tally.open)) else null

@Composable
private fun TallyCell(
    count: Int,
    label: String,
    color: Color,
    palette: OrganizePalette.Colors,
    modifier: Modifier,
) {
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier.clip(shape).background(palette.surface).border(1.dp, palette.border, shape).padding(vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(ReorganizeText.count(count), color = color, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        Text(label, color = palette.textMuted, style = MaterialTheme.typography.labelSmall, maxLines = 1)
    }
}

@Composable
fun organizeFieldColors(palette: OrganizePalette.Colors) =
    OutlinedTextFieldDefaults.colors(
        focusedTextColor = palette.textStrong,
        unfocusedTextColor = palette.text,
        focusedContainerColor = palette.surface,
        unfocusedContainerColor = palette.surface,
        focusedBorderColor = palette.link,
        unfocusedBorderColor = palette.border,
        cursorColor = palette.link,
    )


// ===================
// = Folder chooser =
// ===================

/** A leaving row's folders (folder_chooser_options), as a sheet: the one it goes to checked. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FolderChooserSheet(
    move: ReviewMove,
    review: Review,
    overlay: ReviewOverlay,
    palette: OrganizePalette.Colors,
    onDismiss: () -> Unit,
    onChoose: (ChooserOption) -> Unit,
) {
    val options = review.chooser.filter { it.choosable || it.folderId == move.sourceId }.filter { review.folders.containsKey(it.folderId) }
    val chosen = overlay.chosenFolder(move)
    val current = chosen ?: if (overlay.moveTurnedDown(move)) move.sourceId else move.destinationId
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = palette.background) {
        Text(
            stringResource(R.string.organize_ai_choose_folder_for, review.titles[move.feedId].orEmpty()),
            Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            color = palette.textStrong,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Bold,
        )
        LazyColumn(Modifier.fillMaxWidth(), contentPadding = PaddingValues(bottom = 24.dp)) {
            items(options, key = { it.key }) { option ->
                val folder = review.folders[option.folderId]
                val selected = option.folderId == current
                Row(
                    Modifier
                        .fillMaxWidth()
                        .heightIn(min = 44.dp)
                        .background(if (selected) palette.selected else Color.Transparent)
                        .clickable(role = Role.RadioButton) { onChoose(option) }
                        .semantics { this.selected = selected }
                        .padding(start = 12.dp, end = 16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(Modifier.size(22.dp), contentAlignment = Alignment.Center) {
                        if (selected) Icon(Icons.Rounded.Check, null, Modifier.size(18.dp), tint = palette.green)
                    }
                    Row(Modifier.weight(1f).padding(start = (4 + option.depth * 16).dp), verticalAlignment = Alignment.CenterVertically) {
                        FolderIcon(folder, palette, 16.dp)
                        Text(
                            ReorganizeText.placeName(option.name).text(),
                            Modifier.padding(start = 8.dp),
                            color = palette.text,
                            style = MaterialTheme.typography.bodyMedium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                        if (option.isNew) Tag(stringResource(R.string.organize_ai_new_folder), palette.greenWash, palette.green)
                        if (option.folderId == move.proposedId) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                SuggestIcon(palette, Modifier.padding(end = 2.dp))
                                Text(stringResource(R.string.organize_ai_proposed), color = palette.link, style = MaterialTheme.typography.labelSmall)
                            }
                        }
                        if (option.folderId == move.sourceId) {
                            Text(stringResource(R.string.organize_ai_keep_here), color = palette.textMuted, style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
            }
        }
    }
}
