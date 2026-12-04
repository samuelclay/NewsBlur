package com.newsblur.organize.manual

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.CreateNewFolder
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import com.newsblur.organize.OrganizeSegmented
import java.text.NumberFormat

/*
 * ManualOrganizeControls.kt: the Manually Organize tab's controls, after reader_organizer.js: the Sort and Select
 * bar above the list, and the sidebar's Show Folders, Move to folder, Delete sites and Jump to Folder. Tablets show
 * the sidebar beside the list (ManualOrganizeTab.kt); phones reach Move, Delete and Jump from a bar at the bottom.
 */

@Composable
internal fun SortBar(
    sorting: OrganizerSorting,
    palette: OrganizePalette.Colors,
    onSort: (OrganizerSort) -> Unit,
    modifier: Modifier = Modifier,
) {
    val sorts =
        listOf(
            OrganizerSort.NAME to stringResource(R.string.organize_manual_sort_name),
            OrganizerSort.SUBSCRIBERS to stringResource(R.string.organize_manual_sort_subscribers),
            OrganizerSort.FREQUENCY to stringResource(R.string.organize_manual_sort_frequency),
            OrganizerSort.RECENCY to stringResource(R.string.organize_manual_sort_recency),
            OrganizerSort.OPENS to stringResource(R.string.organize_manual_sort_opens),
        )
    Row(modifier.horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
        BarTitle(stringResource(R.string.organize_manual_sort), palette)
        sorts.forEach { (sort, label) ->
            val active = sorting.sort == sort
            BarAction(
                label,
                palette,
                active = active,
                trailing = if (active) (if (sorting.inverse) Icons.Rounded.KeyboardArrowUp else Icons.Rounded.KeyboardArrowDown) else null,
            ) { onSort(sort) }
        }
    }
}

/** ManualOrganizeControls.kt: change_selection's title, "Select" until something is picked, then "N selected". */
@Composable
internal fun SelectBar(
    state: ManualOrganizeState,
    palette: OrganizePalette.Colors,
    onAll: () -> Unit,
    onNone: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val count = state.count
    val title =
        if (count > 0) {
            pluralStringResource(R.plurals.organize_manual_selected, count, formatCount(count))
        } else {
            stringResource(R.string.organize_manual_select)
        }
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        BarTitle(title, palette)
        BarAction(stringResource(R.string.organize_manual_select_all), palette, enabled = !state.busy, onClick = onAll)
        BarAction(stringResource(R.string.organize_manual_select_none), palette, enabled = !state.busy, onClick = onNone)
    }
}

@Composable
private fun BarTitle(
    text: String,
    palette: OrganizePalette.Colors,
) {
    Text(
        text,
        Modifier.padding(end = 4.dp),
        color = palette.textStrong,
        style = MaterialTheme.typography.labelLarge,
        fontWeight = FontWeight.Bold,
        maxLines = 1,
    )
}

// ManualOrganizeControls.kt: a link-colored word, as the web's NB-organizer-action; the active sort is dark with its arrow.
@Composable
private fun BarAction(
    label: String,
    palette: OrganizePalette.Colors,
    active: Boolean = false,
    enabled: Boolean = true,
    trailing: ImageVector? = null,
    onClick: () -> Unit,
) {
    Row(
        Modifier
            .clip(RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { if (trailing != null) selected = active }
            .heightIn(min = 40.dp)
            .padding(horizontal = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            label,
            color = if (active) palette.textStrong else palette.link,
            style = MaterialTheme.typography.labelLarge,
            fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
            maxLines = 1,
        )
        if (trailing != null) Icon(trailing, contentDescription = null, modifier = Modifier.size(16.dp), tint = palette.textStrong)
    }
}

@Composable
internal fun HierarchySwitch(
    hierarchy: OrganizerHierarchy,
    palette: OrganizePalette.Colors,
    onHierarchy: (OrganizerHierarchy) -> Unit,
    modifier: Modifier = Modifier,
) {
    OrganizeSegmented(
        listOf(
            OrganizerHierarchy.NESTED to stringResource(R.string.organize_manual_nested),
            OrganizerHierarchy.FLAT to stringResource(R.string.organize_manual_flat),
        ),
        hierarchy,
        onHierarchy,
        palette,
        modifier,
    )
}

/** ManualOrganizeControls.kt: a sidebar section, the web's NB-organizer-sidebar-title over its container. */
@Composable
internal fun SidebarSection(
    title: String,
    palette: OrganizePalette.Colors,
    content: @Composable () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, color = palette.textStrong, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
        Column(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(8.dp))
                .background(palette.wash)
                .border(1.dp, palette.border, RoundedCornerShape(8.dp))
                .padding(10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) { content() }
    }
}

/**
 * ManualOrganizeControls.kt: a folder picker, reader_utils.js's make_folders: Top Level, then every folder indented
 * under its parent. [label] names the picker for TalkBack.
 */
@Composable
internal fun FolderPicker(
    tree: OrganizerFolder,
    chosen: List<String>?,
    label: String,
    palette: OrganizePalette.Colors,
    onChoose: (List<String>) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    showChoice: Boolean = true,
) {
    var expanded by remember { mutableStateOf(false) }
    val topLevel = stringResource(R.string.organize_manual_top_level)
    val shown = if (!showChoice || chosen == null) label else chosen.lastOrNull() ?: topLevel
    Box(modifier) {
        Row(
            Modifier
                .fillMaxWidth()
                .heightIn(min = 44.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(palette.surface)
                .border(1.dp, palette.border, RoundedCornerShape(8.dp))
                .clickable(enabled = enabled, role = Role.Button) { expanded = true }
                .semantics {
                    contentDescription = label
                    if (showChoice) stateDescription = shown
                }.padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(shown, Modifier.weight(1f), color = palette.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Icon(Icons.Rounded.ExpandMore, null, Modifier.size(18.dp), palette.textMuted)
        }
        FolderMenu(tree, chosen, expanded, palette, onDismiss = { expanded = false }) {
            expanded = false
            onChoose(it)
        }
    }
}

@Composable
internal fun FolderMenu(
    tree: OrganizerFolder,
    chosen: List<String>?,
    expanded: Boolean,
    palette: OrganizePalette.Colors,
    onDismiss: () -> Unit,
    onChoose: (List<String>) -> Unit,
) {
    val topLevel = stringResource(R.string.organize_manual_top_level)
    DropdownMenu(
        expanded = expanded,
        onDismissRequest = onDismiss,
        modifier = Modifier.heightIn(max = 420.dp).widthIn(min = 200.dp, max = 360.dp),
        containerColor = palette.surface,
    ) {
        val folders = listOf(emptyList<String>() to topLevel) + tree.descendants().map { it.path to it.name }
        folders.forEach { (path, name) ->
            val isChosen = path == chosen
            DropdownMenuItem(
                text = {
                    Text(
                        name,
                        Modifier.padding(start = 16.dp * path.size),
                        color = if (isChosen) palette.textStrong else palette.text,
                        fontWeight = if (isChosen) FontWeight.Bold else FontWeight.Normal,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                modifier = Modifier.semantics { selected = isChosen },
                onClick = { onChoose(path) },
            )
        }
    }
}

/**
 * ManualOrganizeControls.kt: Move to folder. The add folder button opens a field for a new folder, made inside the
 * chosen one; the button reads "Move N sites", then "Moving…" and "Moved!".
 */
@Composable
internal fun MovePanel(
    state: ManualOrganizeState,
    palette: OrganizePalette.Colors,
    onChoose: (List<String>) -> Unit,
    onToggleAddFolder: () -> Unit,
    onNewFolder: (String) -> Unit,
    onMove: () -> Unit,
) {
    val addFolder = stringResource(R.string.organize_manual_add_folder)
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        FolderPicker(
            state.tree,
            state.moveTarget,
            stringResource(R.string.organize_manual_move_to_folder),
            palette,
            onChoose,
            Modifier.weight(1f),
            enabled = !state.busy,
        )
        Box(
            Modifier
                .size(44.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(if (state.addingFolder) palette.selected else palette.surface)
                .border(1.dp, if (state.addingFolder) palette.green else palette.border, RoundedCornerShape(8.dp))
                .clickable(enabled = !state.busy, role = Role.Switch, onClick = onToggleAddFolder)
                .semantics {
                    contentDescription = addFolder
                    selected = state.addingFolder
                },
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Rounded.CreateNewFolder, null, Modifier.size(22.dp), if (state.addingFolder) palette.green else palette.textMuted)
        }
    }
    AnimatedVisibility(state.addingFolder) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, Modifier.size(18.dp), palette.textMuted)
            val placeholder = stringResource(R.string.organize_manual_new_folder_hint)
            OutlinedTextField(
                state.newFolderName,
                onNewFolder,
                Modifier.weight(1f).semantics { contentDescription = placeholder },
                enabled = !state.busy,
                singleLine = true,
                placeholder = { Text(placeholder, color = palette.textQuiet) },
                shape = RoundedCornerShape(8.dp),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (state.count > 0) onMove() }),
                colors =
                    OutlinedTextFieldDefaults.colors(
                        focusedTextColor = palette.text,
                        unfocusedTextColor = palette.text,
                        focusedContainerColor = palette.surface,
                        unfocusedContainerColor = palette.surface,
                        disabledContainerColor = palette.surface,
                        focusedBorderColor = palette.green,
                        unfocusedBorderColor = palette.border,
                        cursorColor = palette.green,
                    ),
            )
        }
    }
    if (state.moveFailed) ErrorLine(stringResource(R.string.organize_manual_move_error), palette)
    MoveButton(state, palette, onMove)
}

/** ManualOrganizeControls.kt: Delete sites. The button reads "Delete N sites", then "Deleting…" and "Deleted!". */
@Composable
internal fun DeleteButton(
    state: ManualOrganizeState,
    palette: OrganizePalette.Colors,
    onDelete: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val count = state.count
    ActionButton(
        label =
            when {
                state.delete == OrganizeAction.WORKING -> stringResource(R.string.organize_manual_deleting)
                state.delete == OrganizeAction.DONE -> stringResource(R.string.organize_manual_deleted)
                count == 0 -> stringResource(R.string.organize_manual_delete)
                else -> pluralStringResource(R.plurals.organize_manual_delete_sites_button, count, formatCount(count))
            },
        solid = palette.redSolid,
        palette = palette,
        enabled = count > 0 && !state.busy,
        onClick = onDelete,
        modifier = modifier,
    )
}

@Composable
internal fun MoveButton(
    state: ManualOrganizeState,
    palette: OrganizePalette.Colors,
    onMove: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val count = state.count
    ActionButton(
        label =
            when {
                state.move == OrganizeAction.WORKING -> stringResource(R.string.organize_manual_moving)
                state.move == OrganizeAction.DONE -> stringResource(R.string.organize_manual_moved)
                count == 0 -> stringResource(R.string.organize_manual_move)
                else -> pluralStringResource(R.plurals.organize_manual_move_sites, count, formatCount(count))
            },
        solid = palette.greenSolid,
        palette = palette,
        enabled = count > 0 && !state.busy,
        onClick = onMove,
        modifier = modifier,
    )
}

@Composable
internal fun ActionButton(
    label: String,
    solid: androidx.compose.ui.graphics.Color,
    palette: OrganizePalette.Colors,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier
            .fillMaxWidth()
            .heightIn(min = 44.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(if (enabled) solid else palette.fill)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            label,
            color = if (enabled) palette.onSolid else palette.textQuiet,
            style = MaterialTheme.typography.labelLarge,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
internal fun ErrorLine(
    text: String,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Text(text, modifier, color = palette.error, style = MaterialTheme.typography.bodySmall)
}

// ManualOrganizeControls.kt: counts read with the reader's digit grouping, as the web's Inflector.commas does.
internal fun formatCount(count: Int): String = NumberFormat.getIntegerInstance().format(count)
