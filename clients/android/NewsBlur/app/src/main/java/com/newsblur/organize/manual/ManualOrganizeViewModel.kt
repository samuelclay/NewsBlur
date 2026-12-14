package com.newsblur.organize.manual

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.newsblur.di.IconLoader
import com.newsblur.util.ImageLoader
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

/** ManualOrganizeViewModel.kt: where a move or a delete stands, for its button's label. */
enum class OrganizeAction { IDLE, WORKING, DONE }

data class ManualOrganizeState(
    val loaded: Boolean = false,
    val tree: OrganizerFolder = OrganizerFolder.EMPTY,
    val sites: Map<String, OrganizerSite> = emptyMap(),
    val hierarchy: OrganizerHierarchy = OrganizerHierarchy.NESTED,
    val sorting: OrganizerSorting = OrganizerSorting(),
    val selection: OrganizerSelection = OrganizerSelection(),
    // ManualOrganizeViewModel.kt: the Move to folder picker's folder, the top level until one is chosen.
    val moveTarget: List<String> = emptyList(),
    val addingFolder: Boolean = false,
    val newFolderName: String = "",
    val move: OrganizeAction = OrganizeAction.IDLE,
    val delete: OrganizeAction = OrganizeAction.IDLE,
    val moveFailed: Boolean = false,
    val deleteFailed: Boolean = false,
) {
    val count: Int get() = selection.count(hierarchy)
    val busy: Boolean get() = move == OrganizeAction.WORKING || delete == OrganizeAction.WORKING
}

/**
 * ManualOrganizeViewModel.kt: the Manually Organize tab (ManualOrganizeTab.kt), after reader_organizer.js. It lists
 * the folders from the app's database, and after a move or a delete the folders the server answers with, until the
 * sync that follows writes them to the database too.
 */
@HiltViewModel
class ManualOrganizeViewModel
    @Inject
    constructor(
        private val source: ManualOrganizeSource,
        private val api: ManualOrganizeApi,
        @param:IconLoader val iconLoader: ImageLoader,
    ) : ViewModel() {
        private val _state = MutableStateFlow(ManualOrganizeState())
        val state: StateFlow<ManualOrganizeState> = _state.asStateFlow()

        // ManualOrganizeViewModel.kt: Test_ManualOrganizeViewModel.kt runs the database and network work on its own dispatcher.
        internal var workerDispatcher: CoroutineDispatcher = Dispatchers.IO

        /** ManualOrganizeViewModel.kt: reads the folders again, on opening and whenever SyncService publishes new ones. */
        fun reload() {
            viewModelScope.launch {
                val data = withContext(workerDispatcher) { runCatching { source.load() }.getOrNull() } ?: return@launch
                _state.update { state -> showFolders(state, data.tree, data.sites).copy(loaded = true) }
            }
        }

        fun setHierarchy(hierarchy: OrganizerHierarchy) = _state.update { it.copy(hierarchy = hierarchy) }

        fun tapSort(sort: OrganizerSort) = _state.update { it.copy(sorting = it.sorting.tap(sort)) }

        fun toggleSite(row: OrganizerRow.SiteRow) = select { state -> state.selection.toggleSite(row, state.tree) }

        fun toggleFolder(folder: OrganizerFolder) = select { state -> state.selection.toggleFolder(folder, state.sites) }

        fun selectAll() = select { state -> OrganizerSelection.all(state.tree, state.sites) }

        fun selectNone() = select { OrganizerSelection() }

        fun chooseMoveTarget(path: List<String>) = _state.update { it.copy(moveTarget = path) }

        fun toggleAddFolder() = _state.update { it.copy(addingFolder = !it.addingFolder) }

        fun editNewFolder(name: String) = _state.update { it.copy(newFolderName = name) }

        /**
         * ManualOrganizeViewModel.kt: reader_organizer.js's move_feeds. The new folder, when its field is open, is
         * made inside the chosen one and takes the sites. [onMoved] runs after the server has the change.
         */
        fun move(onMoved: () -> Unit) {
            val start = _state.value
            val feedsByFolder = start.selection.feedsByFolder(start.tree, start.hierarchy)
            if (feedsByFolder.isEmpty() || start.busy) return
            val newFolder = if (start.addingFolder) start.newFolderName.trim().ifEmpty { null } else null
            _state.update { it.copy(move = OrganizeAction.WORKING, moveFailed = false) }
            viewModelScope.launch {
                val tree = withContext(workerDispatcher) { runCatching { api.move(feedsByFolder, start.moveTarget, newFolder) }.getOrNull() }
                if (tree == null) {
                    _state.update { it.copy(move = OrganizeAction.IDLE, moveFailed = true) }
                    return@launch
                }
                // ManualOrganizeViewModel.kt: as the web does after a move, the add folder field closes and empties, and
                // both folder pickers start again from the top level.
                _state.update { state ->
                    showFolders(state, tree, state.sites).copy(
                        selection = OrganizerSelection(),
                        move = OrganizeAction.DONE,
                        delete = OrganizeAction.IDLE,
                        deleteFailed = false,
                        addingFolder = false,
                        newFolderName = "",
                        moveTarget = emptyList(),
                    )
                }
                onMoved()
            }
        }

        /** ManualOrganizeViewModel.kt: reader_organizer.js's delete_feeds. [onDeleted] runs after the server has the change. */
        fun delete(onDeleted: () -> Unit) {
            val start = _state.value
            val feedsByFolder = start.selection.feedsByFolder(start.tree, start.hierarchy)
            if (feedsByFolder.isEmpty() || start.busy) return
            _state.update { it.copy(delete = OrganizeAction.WORKING, deleteFailed = false) }
            viewModelScope.launch {
                val tree = withContext(workerDispatcher) { runCatching { api.delete(feedsByFolder) }.getOrNull() }
                if (tree == null) {
                    _state.update { it.copy(delete = OrganizeAction.IDLE, deleteFailed = true) }
                    return@launch
                }
                _state.update { state ->
                    showFolders(state, tree, state.sites).copy(
                        selection = OrganizerSelection(),
                        delete = OrganizeAction.DONE,
                        move = OrganizeAction.IDLE,
                        moveFailed = false,
                        addingFolder = false,
                    )
                }
                onDeleted()
            }
        }

        // ManualOrganizeViewModel.kt: reader_organizer.js's change_selection. Any change to the picks puts the buttons
        // back to "Move N sites" and "Delete N sites" and clears their errors.
        private fun select(change: (ManualOrganizeState) -> OrganizerSelection) =
            _state.update { state ->
                if (state.busy) {
                    state
                } else {
                    state.copy(
                        selection = change(state),
                        move = OrganizeAction.IDLE,
                        delete = OrganizeAction.IDLE,
                        moveFailed = false,
                        deleteFailed = false,
                    )
                }
            }

        private fun showFolders(
            state: ManualOrganizeState,
            tree: OrganizerFolder,
            sites: Map<String, OrganizerSite>,
        ): ManualOrganizeState =
            state.copy(
                tree = tree,
                sites = sites,
                selection = state.selection.within(tree, sites),
                moveTarget = if (tree.find(state.moveTarget) != null) state.moveTarget else emptyList(),
            )
    }
