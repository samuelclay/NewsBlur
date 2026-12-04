package com.newsblur.organize.manual

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.newsblur.design.OrganizePalette
import kotlinx.coroutines.flow.StateFlow

// ManualOrganizeTab.kt: the Manually Organize tab of Organize Sites (reader_organizer.js's NB-tab-hand).
@Composable
fun ManualOrganizeTab(
    palette: OrganizePalette.Colors,
    wide: Boolean,
    folderVersion: StateFlow<Int>,
    onFoldersChanged: () -> Unit,
) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("Manually Organize", color = palette.text) }
}
