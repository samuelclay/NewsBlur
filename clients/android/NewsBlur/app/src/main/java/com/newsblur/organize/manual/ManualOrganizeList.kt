package com.newsblur.organize.manual

import android.widget.ImageView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.selection.triStateToggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TriStateCheckbox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.OrganizePalette
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.ImageLoader
import java.text.NumberFormat
import androidx.compose.foundation.Image as ComposeImage

/**
 * ManualOrganizeList.kt: the site list of the Manually Organize tab, the web dialog's feed list in organizer mode
 * (views/feed_title_view.js, views/folder_view.js). Each site row shows the number its sort is about, as the web's
 * NB-feed-organizer-sort does (Name shows opens). A folder row picks or drops everything in it.
 */
@Composable
internal fun OrganizerList(
    rows: List<OrganizerRow>,
    state: ManualOrganizeState,
    palette: OrganizePalette.Colors,
    loader: ImageLoader,
    listState: LazyListState,
    onToggleSite: (OrganizerRow.SiteRow) -> Unit,
    onToggleFolder: (OrganizerFolder) -> Unit,
    modifier: Modifier = Modifier,
    contentPadding: PaddingValues = PaddingValues(0.dp),
) {
    val numbers = remember { NumberFormat.getIntegerInstance() }
    // ManualOrganizeList.kt: rows have no keys, so a new sort keeps the list where it was by position, as the web keeps
    // its scrollTop (reader_organizer.js change_sort), instead of following the first row to its new place.
    LazyColumn(modifier, state = listState, contentPadding = contentPadding) {
        items(rows, contentType = { it is OrganizerRow.FolderRow }) { row ->
            when (row) {
                is OrganizerRow.FolderRow ->
                    FolderRowView(row, state.selection.folderCheck(row.folder, state.sites), palette, enabled = !state.busy) {
                        onToggleFolder(row.folder)
                    }

                is OrganizerRow.SiteRow ->
                    SiteRowView(
                        row,
                        picked = state.selection.isPicked(row),
                        stat = siteStat(row.site, state.sorting.sort, numbers),
                        palette = palette,
                        loader = loader,
                        enabled = !state.busy,
                    ) { onToggleSite(row) }
            }
        }
    }
}

// ManualOrganizeList.kt: each level of folder indents its rows, as the web's folder list does.
private fun indent(depth: Int) = 12.dp + 22.dp * depth

@Composable
private fun SiteRowView(
    row: OrganizerRow.SiteRow,
    picked: Boolean,
    stat: String,
    palette: OrganizePalette.Colors,
    loader: ImageLoader,
    enabled: Boolean,
    onToggle: () -> Unit,
) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (picked) palette.selected else Color.Transparent)
            .toggleable(value = picked, enabled = enabled, role = Role.Checkbox) { onToggle() }
            .heightIn(min = 44.dp)
            .padding(start = indent(row.depth), end = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Checkbox(checked = picked, onCheckedChange = null, enabled = enabled, colors = checkboxColors(palette))
        SiteIcon(row.site, loader)
        Text(
            row.site.title,
            Modifier.weight(1f),
            color = if (picked) palette.textStrong else palette.text,
            style = MaterialTheme.typography.bodyMedium,
            fontWeight = if (picked) FontWeight.Bold else FontWeight.Normal,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Text(stat, color = palette.textMuted, style = MaterialTheme.typography.bodySmall, maxLines = 1)
    }
}

@Composable
private fun FolderRowView(
    row: OrganizerRow.FolderRow,
    check: FolderCheck,
    palette: OrganizePalette.Colors,
    enabled: Boolean,
    onToggle: () -> Unit,
) {
    val toggleState =
        when (check) {
            FolderCheck.ALL -> ToggleableState.On
            FolderCheck.SOME -> ToggleableState.Indeterminate
            FolderCheck.NONE -> ToggleableState.Off
        }
    HorizontalDivider(color = palette.divider)
    Row(
        Modifier
            .fillMaxWidth()
            .background(palette.wash)
            .triStateToggleable(state = toggleState, enabled = enabled, role = Role.Checkbox) { onToggle() }
            .heightIn(min = 44.dp)
            .padding(start = indent(row.depth), end = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        TriStateCheckbox(state = toggleState, onClick = null, enabled = enabled, colors = checkboxColors(palette))
        FolderIcon(row.folder, palette)
        Text(
            row.folder.name,
            Modifier.weight(1f),
            color = palette.textStrong,
            style = MaterialTheme.typography.labelLarge,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

// ManualOrganizeList.kt: a picked row's check is green, as the web's organizer marks a highlighted feed.
@Composable
private fun checkboxColors(palette: OrganizePalette.Colors) =
    CheckboxDefaults.colors(
        checkedColor = palette.greenSolid,
        uncheckedColor = palette.textFaint,
        checkmarkColor = palette.onSolid,
        disabledCheckedColor = palette.greenSolid.copy(alpha = 0.5f),
        disabledUncheckedColor = palette.border,
        disabledIndeterminateColor = palette.greenSolid.copy(alpha = 0.5f),
    )

// ManualOrganizeList.kt: a site's own icon when the reader set one, as FeedChooserAdapter.java draws it, else its favicon.
@Composable
internal fun SiteIcon(
    site: OrganizerSite,
    loader: ImageLoader,
) {
    val sizePx = with(LocalDensity.current) { 18.dp.roundToPx() }
    AndroidView(
        modifier = Modifier.size(18.dp),
        factory = { ImageView(it).apply { scaleType = ImageView.ScaleType.FIT_CENTER } },
        update = { view ->
            if (view.tag == site.id) return@AndroidView
            view.tag = site.id
            val custom = BlurDatabaseHelper.getFeedIcon(site.id)?.let { CustomIconRenderer.renderIcon(view.context, it, sizePx) }
            if (custom != null) {
                view.setImageBitmap(custom)
            } else {
                view.setImageResource(R.drawable.ic_world)
                if (!site.faviconUrl.isNullOrBlank()) loader.displayImage(site.faviconUrl, view, sizePx, true)
            }
        },
    )
}

// ManualOrganizeList.kt: a folder's own icon when the reader set one, as FolderListAdapter.java draws it.
@Composable
internal fun FolderIcon(
    folder: OrganizerFolder,
    palette: OrganizePalette.Colors,
) {
    val context = LocalContext.current
    val sizePx = with(LocalDensity.current) { 18.dp.roundToPx() }
    val custom =
        remember(folder.path) {
            BlurDatabaseHelper.getFolderIcon(folder.path.joinToString(" ▸ "))?.let { CustomIconRenderer.renderIcon(context, it, sizePx) }
        }
    if (custom != null) {
        ComposeImage(custom.asImageBitmap(), contentDescription = null, modifier = Modifier.size(18.dp))
    } else {
        androidx.compose.material3.Icon(
            painterResource(R.drawable.ic_folder_closed),
            contentDescription = null,
            modifier = Modifier.size(18.dp),
            tint = palette.textMuted,
        )
    }
}

@Composable
private fun siteStat(
    site: OrganizerSite,
    sort: OrganizerSort,
    numbers: NumberFormat,
): String =
    when (sort) {
        OrganizerSort.NAME, OrganizerSort.OPENS ->
            pluralStringResource(R.plurals.organize_manual_opens, site.opens, numbers.format(site.opens))

        OrganizerSort.SUBSCRIBERS ->
            pluralStringResource(R.plurals.organize_manual_subscribers, site.subscribers, numbers.format(site.subscribers))

        OrganizerSort.FREQUENCY ->
            pluralStringResource(R.plurals.organize_manual_stories_per_month, site.storiesPerMonth, numbers.format(site.storiesPerMonth))

        OrganizerSort.RECENCY ->
            when (val age = storyAge(site.lastStorySecondsAgo)) {
                StoryAge.Never -> stringResource(R.string.organize_manual_never)
                is StoryAge.Minutes -> pluralStringResource(R.plurals.organize_manual_minutes_ago, age.count.toInt(), numbers.format(age.count))
                is StoryAge.Hours -> pluralStringResource(R.plurals.organize_manual_hours_ago, age.count.toInt(), numbers.format(age.count))
                is StoryAge.Days -> pluralStringResource(R.plurals.organize_manual_days_ago, age.count.toInt(), numbers.format(age.count))
            }
    }
