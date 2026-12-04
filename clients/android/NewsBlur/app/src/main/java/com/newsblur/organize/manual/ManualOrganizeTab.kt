package com.newsblur.organize.manual

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/**
 * ManualOrganizeTab.kt: the Manually Organize tab of Organize Sites (reader_organizer.js's NB-tab-hand). Tablets lay
 * it out as the web dialog does, the list with its Select and Sort bar on the left and the sidebar on the right.
 * Phones give the list the screen, with Sort, Select and Nested / Flat above it and Move, Delete and Jump to Folder
 * in a bar at the bottom, where a thumb reaches them.
 */
@Composable
fun ManualOrganizeTab(
    palette: OrganizePalette.Colors,
    wide: Boolean,
    folderVersion: StateFlow<Int>,
    onFoldersChanged: () -> Unit,
) {
    val model: ManualOrganizeViewModel = hiltViewModel()
    val state by model.state.collectAsState()
    val version by folderVersion.collectAsState()
    LaunchedEffect(version) { model.reload() }

    val rows = remember(state.tree, state.sites, state.hierarchy, state.sorting) { organizerRows(state.tree, state.sites, state.hierarchy, state.sorting) }
    val listState = rememberLazyListState()
    var confirmingDelete by remember { mutableStateOf(false) }

    // ManualOrganizeTab.kt: reader_organizer.js's jump_to_folder switches to Nested first, then scrolls once the folder
    // rows are back. The top level scrolls to the top.
    var jumpTo by remember { mutableStateOf<List<String>?>(null) }
    LaunchedEffect(jumpTo, rows) {
        val target = jumpTo ?: return@LaunchedEffect
        if (state.hierarchy != OrganizerHierarchy.NESTED) return@LaunchedEffect
        val index = if (target.isEmpty()) 0 else rows.indexOfFirst { it is OrganizerRow.FolderRow && it.folder.path == target }
        if (index >= 0) listState.animateScrollToItem(index)
        // ManualOrganizeTab.kt: cleared only after the scroll, since clearing restarts this effect and would cancel it.
        jumpTo = null
    }
    val jump = { path: List<String> ->
        model.setHierarchy(OrganizerHierarchy.NESTED)
        jumpTo = path
    }
    // ManualOrganizeTab.kt: Nested and Flat each start at the top, as the web draws a new list for each.
    val scope = rememberCoroutineScope()
    val showHierarchy = { hierarchy: OrganizerHierarchy ->
        if (hierarchy != state.hierarchy) {
            model.setHierarchy(hierarchy)
            scope.launch { listState.scrollToItem(0) }
        }
    }

    if (!state.loaded) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = palette.accent) }
        return
    }
    if (wide) {
        WideLayout(state, rows, palette, model, listState, jump, showHierarchy, onDelete = { confirmingDelete = true }, onFoldersChanged)
    } else {
        PhoneLayout(state, rows, palette, model, listState, jump, showHierarchy, onDelete = { confirmingDelete = true }, onFoldersChanged)
    }
    if (confirmingDelete) {
        DeleteConfirm(state.count, palette, onDismiss = { confirmingDelete = false }) {
            confirmingDelete = false
            model.delete(onFoldersChanged)
        }
    }
}

// ManualOrganizeTab.kt: wide enough for "999 selected  All  None" and the five sorts on one line.
private val HEADER_ONE_LINE_WIDTH = 640.dp

@Composable
private fun WideLayout(
    state: ManualOrganizeState,
    rows: List<OrganizerRow>,
    palette: OrganizePalette.Colors,
    model: ManualOrganizeViewModel,
    listState: LazyListState,
    onJump: (List<String>) -> Unit,
    showHierarchy: (OrganizerHierarchy) -> Unit,
    onDelete: () -> Unit,
    onFoldersChanged: () -> Unit,
) {
    var jumpChoice by remember { mutableStateOf(emptyList<String>()) }
    Row(Modifier.fillMaxSize().padding(16.dp), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
        Column(Modifier.weight(0.7f).fillMaxHeight()) {
            // ManualOrganizeTab.kt: Select on the left and Sort on the right, as the web dialog's header floats them
            // (reader.css .NB-organizer-selects/.NB-organizer-sorts). Where the list is too narrow for both, Sort sits
            // above Select as in the web's phone layout (mobile.css). The choice depends on the width only, so the
            // header doesn't jump when "Select" turns into "15 selected".
            BoxWithConstraints(Modifier.fillMaxWidth()) {
                if (maxWidth >= HEADER_ONE_LINE_WIDTH) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        SelectBar(state, palette, model::selectAll, model::selectNone)
                        Box(Modifier.weight(1f).padding(start = 24.dp), contentAlignment = Alignment.CenterEnd) {
                            SortBar(state.sorting, palette, model::tapSort)
                        }
                    }
                } else {
                    Column {
                        SortBar(state.sorting, palette, model::tapSort)
                        SelectBar(state, palette, model::selectAll, model::selectNone)
                    }
                }
            }
            OrganizerList(
                rows,
                state,
                palette,
                model.iconLoader,
                listState,
                model::toggleSite,
                model::toggleFolder,
                Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(top = 6.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(palette.surface)
                    .border(1.dp, palette.border, RoundedCornerShape(8.dp)),
            )
        }
        Column(
            Modifier.weight(0.3f).fillMaxHeight().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            SidebarSection(stringResource(R.string.organize_manual_show_folders), palette) {
                HierarchySwitch(state.hierarchy, palette, showHierarchy, Modifier.fillMaxWidth())
            }
            SidebarSection(stringResource(R.string.organize_manual_move_to_folder), palette) {
                MovePanel(state, palette, model::chooseMoveTarget, model::toggleAddFolder, model::editNewFolder) { model.move(onFoldersChanged) }
            }
            SidebarSection(stringResource(R.string.organize_manual_delete_sites), palette) {
                if (state.deleteFailed) ErrorLine(stringResource(R.string.organize_manual_delete_error), palette)
                DeleteButton(state, palette, onDelete)
            }
            SidebarSection(stringResource(R.string.organize_manual_jump_to_folder), palette) {
                FolderPicker(state.tree, jumpChoice, stringResource(R.string.organize_manual_jump_to_folder), palette, onChoose = {
                    jumpChoice = it
                    onJump(it)
                })
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PhoneLayout(
    state: ManualOrganizeState,
    rows: List<OrganizerRow>,
    palette: OrganizePalette.Colors,
    model: ManualOrganizeViewModel,
    listState: LazyListState,
    onJump: (List<String>) -> Unit,
    showHierarchy: (OrganizerHierarchy) -> Unit,
    onDelete: () -> Unit,
    onFoldersChanged: () -> Unit,
) {
    var moving by rememberSaveable { mutableStateOf(false) }
    // ManualOrganizeTab.kt: the move sheet closes once the move is done; the bottom bar then reads "Moved!".
    LaunchedEffect(state.move) { if (state.move == OrganizeAction.DONE) moving = false }

    Column(Modifier.fillMaxSize()) {
        SortBar(state.sorting, palette, model::tapSort, Modifier.fillMaxWidth().padding(horizontal = 8.dp))
        Row(Modifier.fillMaxWidth().padding(start = 8.dp, end = 12.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            SelectBar(state, palette, model::selectAll, model::selectNone, Modifier.weight(1f))
            HierarchySwitch(state.hierarchy, palette, showHierarchy, Modifier.width(156.dp))
        }
        HorizontalDivider(color = palette.divider)
        OrganizerList(
            rows,
            state,
            palette,
            model.iconLoader,
            listState,
            model::toggleSite,
            model::toggleFolder,
            Modifier.weight(1f).fillMaxWidth(),
        )
        HorizontalDivider(color = palette.divider)
        Column(Modifier.fillMaxWidth().background(palette.surface).padding(horizontal = 12.dp, vertical = 10.dp)) {
            if (state.deleteFailed) ErrorLine(stringResource(R.string.organize_manual_delete_error), palette, Modifier.padding(bottom = 6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                MoveButton(state, palette, onMove = { moving = true }, Modifier.weight(1f))
                DeleteButton(state, palette, onDelete, Modifier.weight(1f))
                JumpButton(state.tree, palette, onJump)
            }
        }
    }

    if (moving) {
        ModalBottomSheet(
            onDismissRequest = { if (!state.busy) moving = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = palette.surface,
        ) {
            Column(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 16.dp).navigationBarsPadding().imePadding(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    stringResource(R.string.organize_manual_move_to_folder),
                    color = palette.textStrong,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                MovePanel(state, palette, model::chooseMoveTarget, model::toggleAddFolder, model::editNewFolder) { model.move(onFoldersChanged) }
            }
        }
    }
}

// ManualOrganizeTab.kt: the phone's Jump to Folder, a folder button whose menu lists every folder.
@Composable
private fun JumpButton(
    tree: OrganizerFolder,
    palette: OrganizePalette.Colors,
    onJump: (List<String>) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    val label = stringResource(R.string.organize_manual_jump_to_folder)
    Box {
        Row(
            Modifier
                .height(44.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(palette.fill)
                .border(1.dp, palette.border, RoundedCornerShape(8.dp))
                .clickable(role = Role.Button) { expanded = true }
                .semantics { contentDescription = label }
                .padding(start = 10.dp, end = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(painterResource(R.drawable.ic_folder_closed), null, Modifier.size(20.dp), palette.textMuted)
            Icon(Icons.Rounded.ExpandLess, null, Modifier.size(18.dp), palette.textMuted)
        }
        FolderMenu(tree, null, expanded, palette, onDismiss = { expanded = false }) {
            expanded = false
            onJump(it)
        }
    }
}

// ManualOrganizeTab.kt: a delete can't be undone from here, and a tap on a touch screen is easy to make, so the tab
// asks first. The web's sidebar button deletes straight away.
@Composable
private fun DeleteConfirm(
    count: Int,
    palette: OrganizePalette.Colors,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = palette.surface,
        titleContentColor = palette.textStrong,
        title = { Text(pluralStringResource(R.plurals.organize_manual_delete_confirm, count, formatCount(count))) },
        confirmButton = {
            TextButton(onClick = onConfirm) {
                Text(stringResource(R.string.organize_manual_delete), color = palette.red, fontWeight = FontWeight.Bold)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text(stringResource(R.string.alert_dialog_cancel), color = palette.link) }
        },
    )
}
