package com.newsblur.organize.ai

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R

/**
 * ReorganizePreview.kt: the Final preview, every folder and site as applying would leave them with the decisions as
 * they stand (the review's `preview`, fill_review_preview in reader_organizer_ai.js). Folders open and close; a
 * folder the reader locked starts closed. A site that is part of a change has a ✗ that turns that change down or,
 * pressed, brings it back.
 */
sealed interface PreviewItem {
    val key: String

    data class Folder(
        val node: PreviewNode,
        val depth: Int,
        val collapsed: Boolean,
    ) : PreviewItem {
        override val key get() = "preview-folder:" + node.id
    }

    data class Site(
        val node: PreviewNode,
        val site: PreviewSite,
        val depth: Int,
    ) : PreviewItem {
        override val key get() = "preview-site:" + node.id + ":" + site.feedId
    }
}

fun previewCollapsed(
    node: PreviewNode,
    collapsed: Map<String, Boolean>,
): Boolean = collapsed[node.id] ?: (node.lock == "own")

/** The tree as rows, a closed folder's contents left out. */
fun flattenPreview(
    nodes: List<PreviewNode>,
    collapsed: Map<String, Boolean>,
    depth: Int = 0,
    out: MutableList<PreviewItem> = mutableListOf(),
): List<PreviewItem> {
    nodes.forEach { node ->
        val closed = previewCollapsed(node, collapsed)
        out += PreviewItem.Folder(node, depth, closed)
        if (!closed) {
            node.sites.forEach { out += PreviewItem.Site(node, it, depth + 1) }
            flattenPreview(node.children, collapsed, depth + 1, out)
        }
    }
    return out
}

/** The ids of the folders around [folderId], outermost first, so going to it can open them. */
fun previewAncestors(
    nodes: List<PreviewNode>,
    folderId: String,
    trail: List<String> = emptyList(),
): List<String>? {
    nodes.forEach { node ->
        if (node.id == folderId) return trail
        previewAncestors(node.children, folderId, trail + node.id)?.let { return it }
    }
    return null
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PreviewFolderRow(
    item: PreviewItem.Folder,
    ctx: ReviewContext,
    onToggle: () -> Unit,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val node = item.node
    val folder = ctx.folder(node.id)
    val iconState = node.iconId?.let { ctx.overlay.values[ReviewOverlay.ICON + it] } ?: node.icon
    val name = ReorganizeText.placeName(if (node.id == ReviewFolder.TOP_ID) "" else node.name).text()
    val expanded = stringResource(if (item.collapsed) R.string.organize_ai_show_them else R.string.organize_ai_hide_them)
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 40.dp)
            .clickable(role = Role.Button, onClick = onToggle)
            .semantics { stateDescription = expanded }
            .padding(start = (4 + item.depth * 16).dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            Icons.Rounded.ExpandMore,
            null,
            Modifier.size(18.dp).rotate(if (item.collapsed) -90f else 0f),
            tint = palette.textQuiet,
        )
        Box(Modifier.padding(start = 2.dp, end = 6.dp)) { ReviewFolderIcon(folder, iconState, palette, 16.dp) }
        Column(Modifier.weight(1f)) {
            Text(
                name,
                color = palette.textStrong,
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Bold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            val tags = node.isNew || iconState != null || node.renamedFrom != null || node.lock != null
            if (tags) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (node.isNew) Tag(stringResource(R.string.organize_ai_new_folder), palette.greenWash, palette.green)
                    if (iconState == "new") Tag(stringResource(R.string.organize_ai_icon_new), palette.greenWash, palette.green)
                    if (iconState == "skipped") Tag(stringResource(R.string.organize_ai_icon_skipped), palette.fill, palette.textMuted)
                    node.renamedFrom?.let { old ->
                        val sentence = stringResource(R.string.organize_ai_rename_detail, old, name)
                        Tag(stringResource(R.string.organize_ai_renamed), palette.amberWash, palette.amber, Modifier.semantics { contentDescription = sentence })
                    }
                    if (node.lock == "own") {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            LockIcon(palette)
                            Text(stringResource(R.string.organize_ai_locked), Modifier.padding(start = 2.dp), color = palette.textQuiet, style = MaterialTheme.typography.labelSmall)
                        }
                    } else if (node.lock == "inherited") {
                        LockIcon(palette, Modifier.align(Alignment.CenterVertically))
                    }
                }
            }
        }
        Text(ReorganizeText.count(node.count), Modifier.padding(horizontal = 6.dp), color = palette.textMuted, style = MaterialTheme.typography.labelMedium)
        val icon = folder?.icon
        if (iconState != null && icon != null) {
            RejectButton(iconState == "skipped", stringResource(R.string.organize_ai_skip_icon), palette) { actions.toggleIcon(icon) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PreviewSiteRow(
    item: PreviewItem.Site,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val site = item.site
    val change = site.change
    val flipped = change?.let { ctx.overlay.values[ReviewOverlay.PREVIEW + it.kind + ":" + it.id] }
    val declinedKind =
        when {
            flipped == ReviewOverlay.ON -> change.kind.let { if (it == "add" || it == "dead") it else "move" }
            flipped == ReviewOverlay.OFF -> null
            else -> site.declined
        }
    val dim = site.muted || (declinedKind != null && declinedKind != "dead")
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 36.dp)
            .padding(start = (24 + item.depth * 16).dp, end = 4.dp, top = 2.dp, bottom = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SiteIcon(site.feedId)
        Column(Modifier.weight(1f).padding(start = 8.dp)) {
            Text(
                ctx.title(site.feedId),
                color = if (dim) palette.textQuiet else palette.text,
                style = MaterialTheme.typography.bodyMedium,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            val marks = site.muted || site.from != null || site.suggested || site.off != null || declinedKind != null
            if (marks) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (site.muted) Tag(stringResource(R.string.organize_ai_muted), palette.fill, palette.textMuted)
                    site.from?.let { from -> PreviewFrom(ctx.folder(from), site.copy, ctx) }
                    if (site.suggested) {
                        Row(
                            Modifier.clip(RoundedCornerShape(3.dp)).background(palette.lock).padding(horizontal = 6.dp, vertical = 1.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            SuggestIcon(palette, Modifier.padding(end = 3.dp))
                            Text(stringResource(R.string.organize_ai_suggested_mark), color = palette.link, style = MaterialTheme.typography.labelSmall)
                        }
                    }
                    site.off?.let { names ->
                        val list = UiText.Names(names.map { name -> if (name == null) UiText.Res(R.string.organize_ai_top_level) else UiText.Raw(name) }).text()
                        Pill(stringResource(R.string.organize_ai_no_longer_in, list), palette.fill, palette.textMuted)
                    }
                    declinedKind?.let { Pill(ReorganizeText.previewDeclined(it).text(), palette.fill, palette.textMuted) }
                }
            }
        }
        if (change != null) {
            RejectButton(declinedKind != null, stringResource(R.string.organize_ai_turn_down), palette) { actions.previewChange(site) }
        }
    }
}

/** "From Tech" or "Copy from Tech", the folder with its icon in the sentence's own place, on a green tint. */
@Composable
private fun PreviewFrom(
    source: ReviewFolder?,
    copy: Boolean,
    ctx: ReviewContext,
) {
    val palette = ctx.palette
    val name = ReorganizeText.folderName(source).text()
    val sentence = stringResource(if (copy) R.string.organize_ai_copy_from else R.string.organize_ai_from, "\u0000")
    val parts = sentence.split("\u0000")
    Row(
        Modifier
            .clip(RoundedCornerShape(3.dp))
            .background(palette.greenWash)
            .padding(horizontal = 6.dp, vertical = 1.dp)
            .semantics { contentDescription = sentence.replace("\u0000", name) },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        parts.getOrNull(0)?.takeIf { it.isNotEmpty() }?.let { Text(it, color = palette.green, style = MaterialTheme.typography.labelSmall) }
        FolderIcon(source, palette, 12.dp)
        Text(
            name,
            Modifier.padding(start = 3.dp).widthIn(max = 160.dp),
            color = palette.green,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        parts.getOrNull(1)?.takeIf { it.isNotEmpty() }?.let { Text(it, color = palette.green, style = MaterialTheme.typography.labelSmall) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PreviewFootLine(
    foot: PreviewFoot,
    ctx: ReviewContext,
) {
    val lines = ReorganizeText.previewFoot(foot)
    if (lines.isEmpty()) return
    FlowRow(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        lines.forEach { Text(it.text(), color = ctx.palette.textMuted, style = MaterialTheme.typography.bodySmall) }
    }
}
