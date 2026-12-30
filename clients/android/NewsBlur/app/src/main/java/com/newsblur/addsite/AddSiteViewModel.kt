package com.newsblur.addsite

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.newsblur.domain.FeedLogin
import com.newsblur.domain.FeedResult
import com.newsblur.domain.Folder
import com.newsblur.domain.FolderHierarchy
import com.newsblur.network.FeedApi
import com.newsblur.network.FolderApi
import com.newsblur.network.FolderPath
import com.newsblur.util.AppConstants
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

data class AddSiteState(
    val query: String = "",
    val parent: String = AppConstants.ROOT_FOLDER,
    val newFolder: String = "",
    val creatingFolder: Boolean = false,
    val folders: List<Folder> = emptyList(),
    val results: List<FeedResult> = emptyList(),
    val searching: Boolean = false,
    val searched: Boolean = false,
    val submitting: Boolean = false,
    val error: String? = null,
    val completedFeedId: String? = null,
    val folderRevision: Int = 0,
    val editingFeedId: String? = null,
    val privateOrigin: String? = null,
    val loginOpen: Boolean = false,
    val upgradeRequired: Boolean = false,
    val savedLoginMethod: FeedLogin.Method? = null,
)

@HiltViewModel
class AddSiteViewModel
    @Inject
    constructor(
        private val feedApi: FeedApi,
        private val folderApi: FolderApi,
        private val savedState: SavedStateHandle,
    ) : ViewModel() {
        internal var workerDispatcher: CoroutineDispatcher = Dispatchers.IO
        private val mutableState =
            MutableStateFlow(
                AddSiteState(
                    query = savedState["query"] ?: savedState["feed_url"] ?: "",
                    parent = savedState["parent"] ?: AppConstants.ROOT_FOLDER,
                    newFolder = savedState["new_folder"] ?: "",
                    creatingFolder = savedState["creating_folder"] ?: false,
                    editingFeedId = savedState["login_feed_id"],
                    privateOrigin = savedState["login_origin"],
                    loginOpen = savedState.contains("login_feed_id"),
                ),
            )
        val state = mutableState.asStateFlow()
        private var searchJob: Job? = null
        private var generation = 0

        init {
            val initial = state.value
            if (initial.editingFeedId == null) {
                rememberSearch(initial.query)
                search(initial.query)
            } else if (initial.privateOrigin != null) {
                viewModelScope.launch {
                    val method = try {
                        withContext(workerDispatcher) { feedApi.feedLoginMethod(initial.editingFeedId) }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (_: Exception) {
                        // AddSiteViewModel.kt: settings only suggest a method. The editor still works offline.
                        null
                    }
                    mutableState.update { it.copy(savedLoginMethod = method) }
                }
            }
        }

        fun setFolders(folders: List<Folder>) {
            mutableState.update { it.copy(folders = FolderHierarchy(folders).ordered) }
        }

        fun queryChanged(query: String) {
            if (state.value.submitting || state.value.editingFeedId != null) return
            rememberSearch(query)
            mutableState.update { it.copy(query = query, error = null, loginOpen = false, upgradeRequired = false) }
            search(query)
        }

        fun toggleLogin() {
            val current = state.value
            if (current.submitting || current.editingFeedId != null || !FeedLogin.supports(current.query.trim())) return
            search("")
            mutableState.update { it.copy(loginOpen = !it.loginOpen, error = null) }
        }

        // AddSiteViewModel.kt: a feed can carry a private token in the path as well as the query.
        private fun isDirectAddress(query: String) =
            FeedLogin.hasUserInfo(query) || "://" in query || (' ' !in query.trim() && ('/' in query || '?' in query))

        private fun rememberSearch(query: String) {
            savedState.remove<String>("feed_url")
            savedState.remove<String>("feed_name")
            if (isDirectAddress(query)) savedState.remove<String>("query") else savedState["query"] = query
        }

        fun chooseFolder(path: String) {
            savedState["parent"] = path
            mutableState.update { it.copy(parent = path, error = null) }
        }

        fun folderNameChanged(name: String) {
            savedState["new_folder"] = name
            mutableState.update { it.copy(newFolder = name, error = null) }
        }

        fun toggleNewFolder() {
            val visible = !state.value.creatingFolder
            savedState["creating_folder"] = visible
            mutableState.update { it.copy(creatingFolder = visible, error = null) }
        }

        private fun search(query: String) {
            searchJob?.cancel()
            val requestGeneration = ++generation
            val term = query.trim().takeUnless(::isDirectAddress).orEmpty()
            mutableState.update { it.copy(results = emptyList(), searching = term.isNotEmpty(), searched = false) }
            if (term.isEmpty()) return
            searchJob =
                viewModelScope.launch {
                    delay(350)
                    try {
                        val results = withContext(workerDispatcher) { feedApi.searchForFeed(term) }
                        if (requestGeneration != generation) return@launch
                        mutableState.update {
                            it.copy(
                                results = results?.toList().orEmpty(),
                                searched = true,
                                error = if (results == null) "Couldn’t search sites. Check your connection and try again." else null,
                            )
                        }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (error: Exception) {
                        if (requestGeneration == generation) {
                            mutableState.update { it.copy(error = "Couldn’t search sites. Check your connection and try again.") }
                        }
                    } finally {
                        if (requestGeneration == generation) mutableState.update { it.copy(searching = false) }
                    }
                }
        }

        fun submit(url: String = state.value.query.trim(), login: FeedLogin? = null) {
            val snapshot = state.value
            if (snapshot.submitting || snapshot.completedFeedId != null) return
            if (FeedLogin.hasUserInfo(url) || snapshot.loginOpen != (login != null)) return
            if (login != null && (!login.complete || url != snapshot.query.trim())) return
            val folderName = snapshot.newFolder.trim()
            if (snapshot.creatingFolder && folderName.isEmpty()) {
                mutableState.update { it.copy(error = "Enter a name for the new folder.") }
                return
            }
            if (url.isBlank() && !snapshot.creatingFolder && snapshot.editingFeedId == null) return
            if (url != snapshot.query.trim()) {
                rememberSearch(url)
                mutableState.update { it.copy(query = url) }
            }
            searchJob?.cancel()
            generation++
            mutableState.update { it.copy(submitting = true, searching = false, error = null) }
            viewModelScope.launch {
                var destination = snapshot.parent
                try {
                    if (snapshot.creatingFolder) {
                        val response = withContext(workerDispatcher) { folderApi.addFolder(folderName, destination) }
                        if (response.isError) {
                            mutableState.update { it.copy(error = response.getErrorMessage("Couldn’t create the folder.")) }
                            return@launch
                        }
                        val folder =
                            Folder().apply {
                                name = folderName
                                parents = ArrayList(FolderPath.parts(destination))
                            }
                        destination = folder.flatName()
                        chooseFolder(destination)
                        folderNameChanged("")
                        savedState["creating_folder"] = false
                        // AddSiteViewModel.kt keeps a successful folder creation when a later feed request fails.
                        mutableState.update {
                            it.copy(
                                creatingFolder = false,
                                folders =
                                    FolderHierarchy(
                                        it.folders.filter { existing ->
                                            existing.flatName() != destination
                                        } + folder,
                                    ).ordered,
                                folderRevision = it.folderRevision + 1,
                            )
                        }
                        FolderPath.setFolders(state.value.folders)
                    }
                    if (url.isBlank() && snapshot.editingFeedId == null) return@launch
                    val response = withContext(workerDispatcher) {
                        feedApi.addFeed(url, destination, login, snapshot.editingFeedId)
                    }
                    val feedId = if (snapshot.editingFeedId == null) response?.feed?.feedId else response?.newFeedId
                    if (response?.requiresFeedAuth == true) {
                        val secureUrl = FeedLogin.challengedAddress(url)
                        val open = secureUrl != null && response.feedAuthAllowed
                        val upgrade = secureUrl != null && response.feedAuthUpgrade
                        if (open || upgrade) savedState.remove<String>("query")
                        mutableState.update {
                            it.copy(
                                query = if (open || upgrade) secureUrl ?: url else url,
                                loginOpen = open,
                                upgradeRequired = upgrade,
                                results = emptyList(),
                                searched = false,
                                error = response.message.takeUnless { upgrade || (open && login == null) },
                            )
                        }
                    } else if (response == null || response.code < 0 || response.isProtocolError || feedId.isNullOrBlank()) {
                        mutableState.update {
                            it.copy(
                                error =
                                    response?.getErrorMessage("Couldn’t add the site. Please try again.")
                                        ?: "Couldn’t add the site. Please try again.",
                            )
                        }
                    } else {
                        mutableState.update { it.copy(completedFeedId = feedId) }
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    mutableState.update { it.copy(error = "Couldn’t finish adding. Check your connection and try again.") }
                } finally {
                    mutableState.update { it.copy(submitting = false) }
                }
            }
        }
    }
