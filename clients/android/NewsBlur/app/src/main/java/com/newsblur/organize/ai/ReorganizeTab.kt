package com.newsblur.organize.ai

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.newsblur.design.OrganizePalette
import kotlinx.coroutines.flow.StateFlow

// ReorganizeTab.kt: the Reorganize with AI tab of Organize Sites (reader_organizer_ai.js).
@Composable
fun ReorganizeTab(
    palette: OrganizePalette.Colors,
    wide: Boolean,
    folderVersion: StateFlow<Int>,
    onFoldersChanged: () -> Unit,
    onUpgrade: () -> Unit,
) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("Reorganize with AI", color = palette.text) }
}
