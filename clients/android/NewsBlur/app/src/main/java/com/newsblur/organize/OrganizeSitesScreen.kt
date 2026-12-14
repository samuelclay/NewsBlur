package com.newsblur.organize

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import com.newsblur.organize.ai.ReorganizeTab
import com.newsblur.organize.manual.ManualOrganizeTab
import com.newsblur.util.PrefConstants.ThemeValue
import kotlinx.coroutines.flow.StateFlow

enum class OrganizeTab { AI, MANUAL }

// OrganizeSitesScreen.kt: phones stack the tab switch under the title; wider screens put it beside the title, as
// the web dialog's title row does (reader_organizer.js make_modal).
fun isWideOrganizeLayout(screenWidthDp: Int): Boolean = screenWidthDp >= 600

@Composable
fun OrganizeSitesScreen(
    theme: ThemeValue,
    tab: OrganizeTab,
    onTab: (OrganizeTab) -> Unit,
    folderVersion: StateFlow<Int>,
    onBack: () -> Unit,
    onFoldersChanged: () -> Unit,
    onUpgrade: () -> Unit,
) {
    val palette = OrganizePalette.colors(theme)
    val wide = isWideOrganizeLayout(LocalConfiguration.current.screenWidthDp)
    val tabs =
        listOf(
            OrganizeTab.AI to stringResource(R.string.organize_tab_ai),
            OrganizeTab.MANUAL to stringResource(R.string.organize_tab_manual),
        )
    CompositionLocalProvider(LocalContentColor provides palette.text) {
        Column(
            Modifier
                .fillMaxSize()
                .background(palette.background)
                .safeDrawingPadding()
                .imePadding(),
        ) {
            Row(Modifier.fillMaxWidth().padding(end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.contact_back)) }
                Icon(
                    painterResource(R.drawable.nb_menu_organize),
                    contentDescription = null,
                    modifier = Modifier.size(22.dp),
                    tint = Color.Unspecified,
                )
                Text(
                    stringResource(R.string.organize_sites_title),
                    Modifier.weight(1f).padding(start = 10.dp),
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (wide) {
                    OrganizeSegmented(tabs, tab, onTab, palette, Modifier.widthIn(max = 420.dp))
                }
            }
            if (!wide) {
                OrganizeSegmented(tabs, tab, onTab, palette, Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp))
            }
            HorizontalDivider(Modifier.padding(top = 6.dp), color = palette.divider)
            Box(Modifier.weight(1f).fillMaxWidth()) {
                when (tab) {
                    OrganizeTab.AI -> ReorganizeTab(palette, wide, folderVersion, onFoldersChanged, onUpgrade, onDone = onBack)
                    OrganizeTab.MANUAL -> ManualOrganizeTab(palette, wide, folderVersion, onFoldersChanged)
                }
            }
        }
    }
}
