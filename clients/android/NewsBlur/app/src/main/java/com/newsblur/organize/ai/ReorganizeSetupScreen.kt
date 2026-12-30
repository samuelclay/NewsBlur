package com.newsblur.organize.ai

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import kotlin.math.roundToInt

/**
 * ReorganizeSetupScreen.kt: the setup step (make_setup_screen in reader_organizer_ai.js). On a tablet the folder
 * list with its locks sits beside the options, as on the web. On a phone the options are one scrolling form, and the
 * folder list opens from its "Locked folders" row as a screen of its own.
 */
@Composable
fun ReorganizeSetupScreen(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    wide: Boolean,
) {
    var showingLocks by rememberSaveable { mutableStateOf(false) }
    if (wide) {
        Row(Modifier.fillMaxSize()) {
            Column(Modifier.weight(1f).fillMaxHeight().padding(start = 16.dp, end = 8.dp)) {
                SideTitle(stringResource(R.string.organize_ai_lock_title), palette)
                FolderLockList(state, viewModel, palette, Modifier.weight(1f))
            }
            VerticalDivider(color = palette.divider)
            Column(Modifier.weight(1f).fillMaxHeight().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
                SetupOptions(state, viewModel, palette, onLocks = null)
            }
        }
        return
    }
    if (showingLocks) {
        BackHandler { showingLocks = false }
        Column(Modifier.fillMaxSize()) {
            Row(Modifier.fillMaxWidth().padding(end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { showingLocks = false }) {
                    Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.contact_back), tint = palette.text)
                }
                Text(
                    stringResource(R.string.organize_ai_lock_title),
                    color = palette.textStrong,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
            }
            state.setupErrorCode?.takeIf { it == "locks_failed" }?.let {
                ErrorText(state.errorText(it).text(), palette, Modifier.padding(horizontal = 12.dp))
            }
            FolderLockList(state, viewModel, palette, Modifier.weight(1f).padding(horizontal = 8.dp))
        }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
        SetupOptions(state, viewModel, palette, onLocks = { showingLocks = true })
    }
}

@Composable
private fun SetupOptions(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    onLocks: (() -> Unit)?,
) {
    val form = state.form
    SideTitle(stringResource(R.string.organize_ai_how_much), palette)
    Panel(palette) {
        listOf("tidy", "reorganize", "fresh").forEach { level ->
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(6.dp))
                    .selectable(selected = form.level == level, role = Role.RadioButton) { viewModel.setForm(form.copy(level = level)) }
                    .padding(vertical = 2.dp),
                verticalAlignment = Alignment.Top,
            ) {
                RadioButton(
                    selected = form.level == level,
                    onClick = null,
                    modifier = Modifier.padding(top = 2.dp, end = 8.dp),
                    colors = RadioButtonDefaults.colors(selectedColor = palette.link, unselectedColor = palette.textQuiet),
                )
                Column(Modifier.weight(1f)) {
                    Text(ReorganizeText.levelTitle(level).text(), color = palette.textStrong, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
                    val text = if (state.onTeam) ReorganizeTeamText.levelText(level) else ReorganizeText.levelText(level)
                    Text(text.text(), color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
        if (form.level != "tidy") {
            HorizontalDivider(color = palette.divider)
            FolderSize(state, viewModel, palette)
        }
    }

    SideTitle(stringResource(R.string.organize_ai_also_look_for), palette)
    Panel(palette) {
        CheckRow(stringResource(R.string.organize_ai_find_dead), form.findDead, palette) { viewModel.setForm(form.copy(findDead = it)) }
        CheckRow(stringResource(R.string.organize_ai_find_sites), form.findSites, palette, suggest = true) { viewModel.setForm(form.copy(findSites = it)) }
        if (form.findSites) {
            Column(Modifier.padding(start = 40.dp)) {
                com.newsblur.organize.OrganizeSegmented(
                    ProposeForm.SITE_AMOUNTS.map { it to ReorganizeText.amountLabel(it).text() },
                    form.siteAmount,
                    { viewModel.setForm(form.copy(siteAmount = it)) },
                    palette,
                    Modifier.fillMaxWidth(),
                )
                ReorganizeText.amountTitle(form.siteAmount)?.let { NoteText(it.text(), palette, Modifier.padding(top = 4.dp)) }
            }
        }
    }

    if (onLocks != null) {
        val folders = state.setupFolders
        val locked = folders.count { it.lock != null }
        Panel(palette) {
            Row(
                Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onLocks).padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Rounded.Lock, null, Modifier.size(18.dp), tint = palette.textMuted)
                Column(Modifier.weight(1f).padding(start = 10.dp)) {
                    Text(
                        stringResource(R.string.organize_ai_locked_folders, ReorganizeText.count(locked)),
                        color = palette.textStrong,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(stringResource(R.string.organize_ai_lock_title), color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
                }
                Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, tint = palette.textQuiet)
            }
        }
    }

    SideTitle(stringResource(R.string.organize_ai_instructions_title), palette)
    OutlinedTextField(
        value = form.instructions,
        onValueChange = { viewModel.setForm(form.copy(instructions = it)) },
        modifier = Modifier.fillMaxWidth(),
        placeholder = { Text(stringResource(R.string.organize_ai_instructions_hint), color = palette.textFaint) },
        minLines = 3,
        colors = organizeFieldColors(palette),
        textStyle = MaterialTheme.typography.bodyMedium,
    )

    val limits = state.limits
    val sitesSent = state.setup?.sitesSent ?: 0
    val refusal = state.proposeRefusal(ReorganizeText.formatDate(limits?.nextDate, withTime = limits?.period == "day"))
    val asking = if (state.onTeam) state.setAsideOffer else null
    OrganizeButton(
        stringResource(if (state.proposing) R.string.organize_ai_proposing else R.string.organize_ai_propose),
        ButtonKind.GREEN,
        palette,
        Modifier.fillMaxWidth().padding(top = 16.dp),
        enabled = refusal == null && !state.proposing && asking == null,
        onClick = { viewModel.propose() },
    )
    Column(Modifier.padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        state.setupErrorText?.let { ErrorText(it.text(), palette) }
        asking?.let { SetAsideQuestion(it, state, viewModel, palette) }
        if (refusal != null) {
            NoteText(refusal.text(), palette, color = palette.amber)
        } else {
            // ReorganizeSetupScreen.kt: on the team's run any owner or manager may apply it.
            NoteText((if (state.onTeam) ReorganizeTeamText.sendsNote(sitesSent) else ReorganizeText.sendsNote(sitesSent)).text(), palette)
        }
        if (limits != null && !limits.canApply && refusal == null) NoteText(ReorganizeText.monthlyLimit(limits.limit).text(), palette)
        // ReorganizeSetupScreen.kt: on the team's run a new start asks before the ready proposal is set aside, and an
        // applied one keeps its undo in the team's Activity.
        if (!state.onTeam && state.proposal?.status == "ready") NoteText(stringResource(R.string.organize_ai_propose_replaces), palette)
        if (!state.onTeam && state.proposal?.status == "applied" && state.proposal.canUndo) {
            NoteText(stringResource(R.string.organize_ai_propose_ends_undo), palette)
        }
    }
}

/**
 * "Start a new proposal?" on the team's Set up, naming the team's ready proposal and who made it (set_aside_question).
 * Only "Start a new proposal" sends its id to set it aside.
 */
@Composable
private fun SetAsideQuestion(
    proposal: ReorganizeProposal,
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
) {
    val shape = RoundedCornerShape(8.dp)
    Column(
        Modifier.fillMaxWidth().clip(shape).background(palette.questionWash).border(1.dp, palette.questionEdge, shape).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        val question = ReorganizeTeamText.setAsideQuestion(proposal, state.userId)
        Text(question.text(), color = palette.text, style = MaterialTheme.typography.bodyMedium)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OrganizeButton(
                stringResource(R.string.organize_ai_team_review_it),
                ButtonKind.GREY,
                palette,
                Modifier.weight(1f),
                enabled = !state.proposing,
                onClick = viewModel::reviewWaiting,
            )
            OrganizeButton(
                stringResource(R.string.organize_ai_team_start_new),
                ButtonKind.GREEN,
                palette,
                Modifier.weight(1f),
                enabled = !state.proposing,
                onClick = viewModel::confirmSetAside,
            )
        }
    }
}

@Composable
private fun CheckRow(
    label: String,
    checked: Boolean,
    palette: OrganizePalette.Colors,
    suggest: Boolean = false,
    onChange: (Boolean) -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().toggleable(checked, role = Role.Checkbox, onValueChange = onChange),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(
            checked = checked,
            onCheckedChange = null,
            modifier = Modifier.padding(end = 12.dp, top = 4.dp, bottom = 4.dp),
            colors = CheckboxDefaults.colors(checkedColor = palette.link, uncheckedColor = palette.textQuiet, checkmarkColor = palette.onSolid),
        )
        if (suggest) SuggestIcon(palette, Modifier.padding(end = 4.dp))
        Text(label, Modifier.weight(1f), color = palette.text, style = MaterialTheme.typography.bodyMedium)
    }
}

/** How many sites a folder may hold before the AI splits it: 20 to 200 in steps of 10, then no limit. */
@Composable
private fun FolderSize(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
) {
    val form = state.form
    val noLimit = ProposeForm.FOLDER_SIZE_MAX + ProposeForm.FOLDER_SIZE_STEP
    val position = if (form.maxFolderSites == 0) noLimit else form.maxFolderSites
    val words = ReorganizeText.folderSizeWords(form.maxFolderSites).text()
    val context = ReorganizeText.folderSizeContext(state.setupFolders, form.maxFolderSites, team = state.onTeam)?.text()
    val label = stringResource(R.string.organize_ai_folder_size)
    Column {
        Text(words, color = palette.textStrong, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
        Slider(
            value = position.toFloat(),
            onValueChange = { value ->
                val stop = (value / ProposeForm.FOLDER_SIZE_STEP).roundToInt() * ProposeForm.FOLDER_SIZE_STEP
                val sites = if (stop >= noLimit) 0 else stop.coerceIn(ProposeForm.FOLDER_SIZE_MIN, ProposeForm.FOLDER_SIZE_MAX)
                if (sites != form.maxFolderSites) viewModel.setForm(form.copy(maxFolderSites = sites))
            },
            valueRange = ProposeForm.FOLDER_SIZE_MIN.toFloat()..noLimit.toFloat(),
            steps = (noLimit - ProposeForm.FOLDER_SIZE_MIN) / ProposeForm.FOLDER_SIZE_STEP - 1,
            modifier = Modifier.semantics {
                contentDescription = label
                stateDescription = listOfNotNull(words, context).joinToString(". ")
            },
            colors =
                SliderDefaults.colors(
                    thumbColor = palette.link,
                    activeTrackColor = palette.link,
                    inactiveTrackColor = palette.fill,
                    activeTickColor = palette.link.copy(alpha = 0f),
                    inactiveTickColor = palette.fill.copy(alpha = 0f),
                ),
        )
        if (context != null) NoteText(context, palette)
    }
}

/** The reader's folders with their locks (make_folder_list): a folder under a locked one says so instead. */
@Composable
private fun FolderLockList(
    state: ReorganizeState,
    viewModel: ReorganizeViewModel,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    val folders = state.setupFolders
    val locks = folders.associate { it.path to it.lock }
    LazyColumn(modifier.fillMaxWidth(), contentPadding = PaddingValues(bottom = 24.dp)) {
        // ReorganizeSetupScreen.kt: for someone on a team, the team's folder comes first, as their feed list pins it.
        state.setup?.teamFolder?.let { band ->
            item(key = "team-folder") {
                TeamFolderBand(band, palette)
                HorizontalDivider(color = palette.divider.copy(alpha = 0.5f))
            }
        }
        items(folders, key = { folderPathId(it.path) }) { folder ->
            val parentLocked = folder.lock == "inherited" || (folder.lock == "own" && locks[folder.path.dropLast(1)] != null)
            // ReorganizeSetupScreen.kt: on the team's run a folder no run covers shows why in its lock's place, locked
            // looking and with no toggle, since it takes none (make_left_out_row); its full reason is read out with it.
            val leftOut = state.leftOutReason(folder.path)
            val why = leftOut?.let { ReorganizeTeamText.leftOutTitle(it).text() }
            Row(
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 44.dp)
                    .background(if (folder.lock != null || leftOut != null) palette.lock.copy(alpha = 0.45f) else palette.background)
                    .padding(start = (8 + folder.depth * 22).dp, end = 8.dp)
                    .then(if (why != null) Modifier.semantics(mergeDescendants = true) { stateDescription = why } else Modifier),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                LocalFolderIcon(folder.path, palette, 16.dp)
                Text(
                    folder.name,
                    Modifier.weight(1f).padding(start = 8.dp),
                    color = palette.text,
                    style = MaterialTheme.typography.bodyMedium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(ReorganizeText.count(folder.sites), Modifier.padding(horizontal = 8.dp), color = palette.textMuted, style = MaterialTheme.typography.labelMedium)
                Box(Modifier.heightIn(min = 32.dp), contentAlignment = Alignment.CenterEnd) {
                    if (leftOut != null) {
                        LockedNote(ReorganizeTeamText.leftOutNote(leftOut).text(), palette, Modifier.widthIn(max = 160.dp))
                    } else if (parentLocked) {
                        LockedWithParent(palette)
                    } else {
                        LockToggle(folder.lock == "own", palette) { viewModel.toggleSetupLock(folder) }
                    }
                }
            }
            HorizontalDivider(color = palette.divider.copy(alpha = 0.5f))
        }
    }
}

/**
 * The team's top level folder on a teammate's own Set up (make_team_folder_row): the team's icon, its name and sites,
 * locked, and why, with no toggle, since a person's own run never sees a team folder.
 */
@Composable
private fun TeamFolderBand(
    band: ReorganizeTeamFolder,
    palette: OrganizePalette.Colors,
) {
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 44.dp)
            .background(palette.lock.copy(alpha = 0.45f))
            .padding(start = 8.dp, end = 8.dp, top = 6.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painterResource(R.drawable.ic_team_people), null, Modifier.size(16.dp), tint = palette.link)
        Column(Modifier.weight(1f).padding(start = 8.dp)) {
            Text(
                band.name,
                color = palette.text,
                style = MaterialTheme.typography.bodyMedium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            LockedNote(stringResource(R.string.organize_ai_team_folder_band), palette, Modifier.padding(top = 2.dp))
        }
        Text(
            ReorganizeText.count(band.sites),
            Modifier.padding(horizontal = 8.dp),
            color = palette.textMuted,
            style = MaterialTheme.typography.labelMedium,
        )
    }
}

@Composable
fun pluralCount(
    id: Int,
    count: Int,
): String = pluralStringResource(id, count, ReorganizeText.count(count))
