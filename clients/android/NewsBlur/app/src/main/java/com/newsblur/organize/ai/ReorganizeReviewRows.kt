package com.newsblur.organize.ai

import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.Bedtime
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.HeartBroken
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.R
import com.newsblur.design.OrganizePalette
import kotlinx.coroutines.delay

/**
 * ReorganizeReviewRows.kt: the review's rows and cards, each drawn from the server's review as the web's fill_*
 * functions draw them (reader_organizer_ai.js): a folder's card with its folder changes, Arriving, Suggested and
 * Leaving sections and their bulk links; a move's two rows; a folder change; a dead site; a suggested site; and All
 * moves' route rows. The controls the reader tapped show the overlay's value until the server's answer is drawn.
 */
class ReviewContext(
    val review: Review,
    val overlay: ReviewOverlay,
    val filter: String,
    val palette: OrganizePalette.Colors,
    val focusRow: String?,
    val busy: Boolean,
    /** The team's name when the review is of the team's proposal, whose choices are everyone's; null for a reader's own. */
    val team: String? = null,
) {
    fun shows(filters: List<String>) = filters.contains(filter)

    fun folder(id: String?) = id?.let { review.folders[it] }

    fun title(feedId: Int) = review.titles[feedId].orEmpty()
}

class ReviewActions(
    val toggleMove: (ReviewMove) -> Unit,
    val route: (ReviewMove, String) -> Unit,
    val openChooser: (ReviewMove) -> Unit,
    val jump: (ReviewMove, String) -> Unit,
    val toggleOp: (ReviewOp) -> Unit,
    val dead: (ReviewDead, String) -> Unit,
    val toggleAdd: (ReviewAdd) -> Unit,
    val toggleIcon: (ReviewIcon) -> Unit,
    val bulk: (ReviewCard, String) -> Unit,
    val toggleCardLock: (ReviewCard) -> Unit,
    val previewChange: (PreviewSite) -> Unit,
    val openLink: (String) -> Unit,
)

// ReorganizeReviewRows.kt: a row the list jumps to scrolls into view and flashes, as flash_review_row does.
@Composable
private fun Modifier.focusable(
    key: String,
    ctx: ReviewContext,
    background: Color,
): Modifier {
    val requester = remember { BringIntoViewRequester() }
    var flashing by remember { mutableStateOf(false) }
    LaunchedEffect(ctx.focusRow) {
        if (ctx.focusRow == key) {
            delay(120)
            requester.bringIntoView()
            flashing = true
            delay(900)
            flashing = false
        }
    }
    val color by animateColorAsState(if (flashing) ctx.palette.amberWash else background, label = "flash")
    return this.bringIntoViewRequester(requester).background(color)
}

// =========
// = Cards =
// =========

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ReviewCardView(
    card: ReviewCard,
    ctx: ReviewContext,
    actions: ReviewActions,
    modifier: Modifier = Modifier,
) {
    val palette = ctx.palette
    val folder = ctx.folder(card.folderId) ?: return
    val icon = folder.icon
    val iconState = icon?.let { ctx.overlay.iconState(it) }
    val ops = card.ops.mapNotNull { ctx.review.opsById[it] }.filter { ctx.shows(it.filters) }
    val arriving = card.arriving.mapNotNull { ctx.review.movesById[it] }.filter { it.inSide != null && ctx.shows(it.filters) }
    val suggested = card.suggested.mapNotNull { ctx.review.addsById[it] }.filter { ctx.shows(it.filters) }
    val leaving = card.leaving.mapNotNull { ctx.review.movesById[it] }.filter { it.outSide != null && ctx.shows(it.filters) }
    val bulk = card.bulkByFilter[ctx.filter]
    val shape = RoundedCornerShape(10.dp)
    Column(
        modifier
            .fillMaxWidth()
            .clip(shape)
            .background(palette.surface)
            .border(1.dp, palette.border, shape),
    ) {
        Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 8.dp, top = 10.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            ReviewFolderIcon(folder, iconState, palette, 18.dp)
            Column(Modifier.weight(1f).padding(start = 8.dp)) {
                if (folder.parentName.isNotEmpty()) {
                    Text(
                        folder.parentName + " ›",
                        color = palette.textQuiet,
                        style = MaterialTheme.typography.labelSmall,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                Text(
                    ReorganizeText.folderName(folder).text(),
                    color = if (card.gone) palette.textQuiet else palette.textStrong,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                    textDecoration = if (card.gone) TextDecoration.LineThrough else null,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            when (card.lockTool) {
                "toggle" -> LockToggle(ctx.overlay.cardLocked(card), palette) { actions.toggleCardLock(card) }
                "with_parent" -> LockedWithParent(palette)
            }
        }
        FlowRow(
            Modifier.fillMaxWidth().padding(start = 38.dp, end = 8.dp, bottom = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                ReorganizeText.cardCount(card.before, card.after).text(),
                Modifier.align(Alignment.CenterVertically),
                color = palette.textMuted,
                style = MaterialTheme.typography.labelMedium,
            )
            if (icon != null && iconState != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (iconState == "new") {
                        Tag(stringResource(R.string.organize_ai_icon_new), palette.greenWash, palette.green)
                    } else {
                        Tag(stringResource(R.string.organize_ai_icon_skipped), palette.fill, palette.textMuted)
                    }
                    RejectButton(iconState == "skipped", stringResource(R.string.organize_ai_skip_icon), palette) { actions.toggleIcon(icon) }
                }
            }
        }
        ops.forEach { op -> OpLine(op, ctx, actions) }
        CardSection("arriving", "arriving", arriving.size, card, bulk, ctx, actions) {
            arriving.forEach { MoveRow(it, "in", ctx, actions) }
        }
        CardSection("suggested", "suggested", suggested.size, card, bulk, ctx, actions) {
            suggested.forEach { AddRow(it, ctx, actions, inList = false) }
        }
        CardSection("leaving", if (card.leavingMode == "copies") "copies" else "leaving", leaving.size, card, bulk, ctx, actions) {
            leaving.forEach { MoveRow(it, "out", ctx, actions) }
        }
        val note = if (ctx.filter == "all") card.note?.let(ReorganizeText::cardNote) else null
        if (note != null) {
            NoteText(note.text(), palette, Modifier.padding(horizontal = 12.dp, vertical = 8.dp))
        } else {
            Box(Modifier.heightIn(min = 6.dp))
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CardSection(
    side: String,
    mode: String,
    rows: Int,
    card: ReviewCard,
    bulk: CardBulk?,
    ctx: ReviewContext,
    actions: ReviewActions,
    content: @Composable () -> Unit,
) {
    if (rows == 0) return
    val palette = ctx.palette
    val bulkCount = bulk?.counts?.get(side) ?: 0
    val choices = bulk?.choices?.get(side).orEmpty()
    val color =
        when (mode) {
            "arriving" -> palette.green
            "suggested" -> palette.link
            "copies" -> palette.amber
            else -> palette.red
        }
    HorizontalDivider(color = palette.divider)
    FlowRow(
        Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = 8.dp, bottom = 2.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (mode == "suggested") SuggestIcon(palette, Modifier.padding(end = 4.dp))
            Text(
                ReorganizeText.sectionTitle(mode, rows).text().uppercase(),
                color = color,
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.Bold,
            )
        }
        choices.forEach { choice ->
            val pending = ctx.overlay.bulkPending(card.folderId, choice)
            Text(
                ReorganizeText.bulkLabel(choice, bulkCount).text(),
                Modifier
                    .clip(RoundedCornerShape(4.dp))
                    .clickable(enabled = !pending, role = Role.Button) { actions.bulk(card, choice) },
                color = if (pending) palette.textFaint else palette.link,
                style = MaterialTheme.typography.labelMedium,
            )
        }
    }
    content()
}

// ========
// = Rows =
// ========

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun MoveRow(
    move: ReviewMove,
    sideName: String,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val side = (if (sideName == "in") move.inSide else move.outSide) ?: return
    val palette = ctx.palette
    val overlay = ctx.overlay
    val chosen = if (sideName == "out") overlay.chosenFolder(move) else null
    val flipped = overlay.values[ReviewOverlay.MOVE + move.id]
    val pressed =
        when {
            chosen != null -> chosen == move.sourceId
            flipped != null -> flipped == ReviewOverlay.ON
            else -> side.pressed
        }
    val declined = if (chosen != null || flipped != null) pressed && side.choices else side.declined
    val other = ctx.folder(if (chosen != null && chosen != move.sourceId) chosen else side.folderId)
    val otherName = ReorganizeText.folderName(other).text()
    val stay = move.outcome == "stay" || move.outcome == "ask"
    val title = ctx.title(move.feedId)
    val label = ReorganizeText.sideLabel(side.label, UiText.Raw(otherName)).text()
    val reason =
        if (sideName != "in") {
            null
        } else {
            move.reason?.takeIf { it.isNotBlank() }
                ?: move.mergeFrom?.let { UiText.Res(R.string.organize_ai_merge_reason, listOf(ReorganizeText.folderName(ctx.folder(it)))).text() }
        }
    val pillFolder = side.pill?.folderId?.let { ReorganizeText.folderName(ctx.folder(it)) }
    val pill = side.pill?.let { ReorganizeTeamText.pill(it, pillFolder, team = ctx.team != null) }?.text()
    Row(
        Modifier
            .fillMaxWidth()
            .focusable(sideName + ":" + move.id, ctx, if (declined) palette.redWash else Color.Transparent)
            .padding(start = 12.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Box(Modifier.padding(top = 3.dp)) { SiteIcon(move.feedId) }
        Column(Modifier.weight(1f).padding(start = 8.dp)) {
            TitleLine(title, if (declined || stay) palette.textQuiet else palette.text, if (move.stale) move.staleSince else null, move.stale, move.fate, palette)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                if (side.jump) {
                    val opensChooser = sideName == "out" && side.chooser
                    val jumpTitle =
                        when {
                            sideName == "in" -> stringResource(R.string.organize_ai_show_move_in, otherName)
                            opensChooser -> stringResource(R.string.organize_ai_choose_another)
                            else -> label
                        }
                    Row(
                        Modifier
                            .clip(RoundedCornerShape(4.dp))
                            .clickable(role = Role.Button) {
                                if (opensChooser) actions.openChooser(move) else actions.jump(move, if (sideName == "in") "out" else "in")
                            }.semantics { contentDescription = "$label. $jumpTitle" }
                            .padding(vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        if (sideName == "out") Arrow(palette)
                        FolderIcon(other, palette, 13.dp)
                        Text(
                            otherName,
                            Modifier.padding(start = 4.dp).widthIn(max = 220.dp),
                            color = palette.link,
                            style = MaterialTheme.typography.labelMedium,
                            textDecoration = if (stay) TextDecoration.LineThrough else null,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        if (side.folderLocked) LockIcon(palette, Modifier.padding(start = 3.dp))
                        if (sideName == "in") Arrow(palette)
                        if (opensChooser) Icon(Icons.Rounded.ExpandMore, null, Modifier.size(16.dp), tint = palette.link)
                    }
                }
                if (pill != null) {
                    val (background, color) = pillColors(side.pill.code, move.removesCopy, palette)
                    Pill(pill, background, color, Modifier.align(Alignment.CenterVertically))
                }
            }
            if (!reason.isNullOrBlank()) {
                Text(reason, color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
            }
        }
        if (side.choices) {
            RejectButton(
                pressed,
                stringResource(if (sideName == "in") R.string.organize_ai_do_not_put else R.string.organize_ai_keep_here),
                palette,
            ) { actions.toggleMove(move) }
        } else {
            Box(Modifier.size(width = 12.dp, height = 1.dp))
        }
    }
}

@Composable
private fun Arrow(palette: OrganizePalette.Colors) {
    Icon(Icons.AutoMirrored.Rounded.ArrowForward, null, Modifier.padding(horizontal = 3.dp).size(13.dp), tint = palette.textQuiet)
}

private fun pillColors(
    code: String,
    removesCopy: Boolean,
    palette: OrganizePalette.Colors,
): Pair<Color, Color> =
    when {
        code == "chosen" -> palette.lock to palette.link
        code == "copy_undecided" -> palette.amberWash to palette.amber
        code == "no_copy" || (code == "also_in" && removesCopy) -> palette.fill to palette.textMuted
        else -> palette.purpleWash to palette.purple
    }

/** A row's title, with a dead site's stale mark after it and, for a move row, what applying does to it. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TitleLine(
    title: String,
    color: Color,
    since: String?,
    stale: Boolean,
    fate: String?,
    palette: OrganizePalette.Colors,
    decoration: TextDecoration? = null,
) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(
            title,
            color = color,
            style = MaterialTheme.typography.bodyMedium,
            textDecoration = decoration,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
        if (stale) {
            StaleMark(since, palette, Modifier.align(Alignment.CenterVertically))
            if (fate != null) Tag(ReorganizeText.fateBadge(fate).text(), palette.fill, palette.textMuted, Modifier.align(Alignment.CenterVertically))
        }
    }
}

/** Discover's freshness mark for a dead site: "Stale Jun 2019", or "No stories" for one that never had one. */
@Composable
fun StaleMark(
    since: String?,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    val short = ReorganizeText.formatMonth(since, short = true)
    val long = ReorganizeText.formatMonth(since, short = false)
    val cause = if (long != null) stringResource(R.string.organize_ai_no_stories_since, long) else stringResource(R.string.organize_ai_never_story)
    Row(modifier.semantics { contentDescription = cause }, verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(6.dp).clip(CircleShape).background(if (short != null) palette.amberMark else palette.textFaint))
        Text(
            if (short != null) stringResource(R.string.organize_ai_stale, short) else stringResource(R.string.organize_ai_no_stories),
            Modifier.padding(start = 4.dp),
            color = if (short != null) palette.amber else palette.textQuiet,
            style = MaterialTheme.typography.labelSmall,
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun OpLine(
    op: ReviewOp,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val approved = ctx.overlay.opApproved(op)
    val (tagBackground, tagColor) =
        when (op.type) {
            "create" -> palette.greenWash to palette.green
            "rename", "nest" -> palette.amberWash to palette.amber
            else -> palette.redWash to palette.red
        }
    val detail = op.detail?.let { ReorganizeText.opDetail(it, ReorganizeText.folderName(ctx.folder(it.folderId))) }
    val reason = ReorganizeText.opReason(op)
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (approved) Color.Transparent else palette.redWash)
            .padding(start = 12.dp, top = 6.dp, bottom = 6.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Column(Modifier.weight(1f)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Tag(ReorganizeText.opTag(op.type).text(), tagBackground, tagColor, Modifier.align(Alignment.CenterVertically))
                if (detail != null) {
                    Text(
                        detail.text(),
                        color = if (approved) palette.text else palette.textQuiet,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
            if (reason != null) Text(reason.text(), color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
            op.blocked?.let {
                val blocked = ReorganizeTeamText.opBlocked(it, team = ctx.team != null)
                Text(blocked.text(), color = palette.amber, style = MaterialTheme.typography.bodySmall)
            }
        }
        RejectButton(!approved, stringResource(R.string.organize_ai_reject), palette) { actions.toggleOp(op) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DeadRow(
    dead: ReviewDead,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val action = ctx.overlay.deadAction(dead)
    val quiet = ctx.overlay.values[ReviewOverlay.DEAD + dead.id] == null && dead.suggestedChoice
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Box(Modifier.padding(top = 3.dp)) { SiteIcon(dead.feedId) }
            Column(Modifier.weight(1f).padding(start = 8.dp)) {
                TitleLine(ctx.title(dead.feedId), palette.text, dead.since, true, null, palette)
            }
        }
        FlowRow(
            Modifier.padding(start = 24.dp, top = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            DEAD_ACTIONS.forEach { choice ->
                val (solid, wash, washText) = deadColors(choice, palette)
                WideChoice(
                    ReorganizeText.deadAction(choice).text(),
                    pressed = action == choice,
                    solid = solid,
                    wash = wash,
                    washText = washText,
                    quiet = quiet,
                    palette = palette,
                ) { actions.dead(dead, choice) }
            }
        }
    }
}

val DEAD_ACTIONS = listOf("keep", "mute", "unsubscribe")

fun deadColors(
    action: String,
    palette: OrganizePalette.Colors,
): Triple<Color, Color, Color> =
    when (action) {
        "mute" -> Triple(palette.amberSolid, palette.amberWash, palette.amber)
        "unsubscribe" -> Triple(palette.redSolid, palette.redWash, palette.red)
        else -> Triple(palette.greenSolid, palette.greenWash, palette.green)
    }

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AddRow(
    add: ReviewAdd,
    ctx: ReviewContext,
    actions: ReviewActions,
    inList: Boolean,
) {
    val palette = ctx.palette
    val rejected = ctx.overlay.addRejected(add)
    val feed = LocalReorganizeIcons.current?.suggested?.get(add.feedId)
    val title = ctx.title(add.feedId).ifEmpty { feed?.title.orEmpty() }
    val link = feed?.link?.takeIf { Regex("^https?://", RegexOption.IGNORE_CASE).containsMatchIn(it) }
    val stats = ReorganizeText.addStats(feed).map { it.text() }.joinToString(" · ")
    val destination = if (inList) ctx.folder(add.destinationId) else null
    Row(
        Modifier
            .fillMaxWidth()
            .background(if (rejected) palette.redWash else Color.Transparent)
            .padding(start = 12.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Box(Modifier.padding(top = 3.dp)) { SiteIcon(add.feedId) }
        Column(Modifier.weight(1f).padding(start = 8.dp)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    title,
                    Modifier.then(if (link != null) Modifier.clickable(role = Role.Button) { actions.openLink(link) } else Modifier),
                    color = if (rejected) palette.textQuiet else if (link != null) palette.link else palette.text,
                    style = MaterialTheme.typography.bodyMedium,
                    textDecoration = if (rejected) TextDecoration.LineThrough else null,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (stats.isNotEmpty()) {
                    Text(stats, Modifier.align(Alignment.CenterVertically), color = palette.textQuiet, style = MaterialTheme.typography.labelSmall)
                }
            }
            if (destination != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Arrow(palette)
                    FolderIcon(destination, palette, 13.dp)
                    Text(
                        ReorganizeText.folderName(destination).text(),
                        Modifier.padding(start = 4.dp),
                        color = palette.textMuted,
                        style = MaterialTheme.typography.labelMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            add.reason?.takeIf { it.isNotBlank() }?.let { Text(it, color = palette.textMuted, style = MaterialTheme.typography.bodySmall) }
            add.blocked?.let {
                Text(ReorganizeTeamText.addBlocked(it, ctx.team).text(), color = palette.amber, style = MaterialTheme.typography.bodySmall)
            }
        }
        if (add.blocked == null) {
            RejectButton(rejected, stringResource(R.string.organize_ai_skip_site), palette) { actions.toggleAdd(add) }
        } else {
            Box(Modifier.size(width = 12.dp, height = 1.dp))
        }
    }
}

/** A move in All moves: its site, the route from its folder to the new one, and Move, Both and Stay. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RouteRow(
    move: ReviewMove,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val pressed = ctx.overlay.route(move)
    val source = ctx.folder(move.sourceId)
    val chosen = ctx.overlay.chosenFolder(move)
    val destination = ctx.folder(if (chosen != null && chosen != move.sourceId) chosen else move.destinationId)
    val reason =
        move.reason?.takeIf { it.isNotBlank() }
            ?: move.mergeFrom?.let { UiText.Res(R.string.organize_ai_merge_reason, listOf(ReorganizeText.folderName(ctx.folder(it)))).text() }
    Column(Modifier.fillMaxWidth().focusable("route:" + move.id, ctx, Color.Transparent).padding(horizontal = 12.dp, vertical = 8.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Box(Modifier.padding(top = 3.dp)) { SiteIcon(move.feedId) }
            Column(Modifier.weight(1f).padding(start = 8.dp)) {
                Text(
                    ctx.title(move.feedId),
                    color = if (pressed == "stay") palette.textQuiet else palette.text,
                    style = MaterialTheme.typography.bodyMedium,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (move.route.moveDisabled) LockIcon(palette, Modifier.padding(end = 3.dp))
                        FolderIcon(source, palette, 13.dp)
                        Text(
                            ReorganizeText.folderName(source).text(),
                            Modifier.padding(start = 4.dp).widthIn(max = 160.dp),
                            color = palette.textMuted,
                            style = MaterialTheme.typography.labelMedium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    if (move.removesCopy) {
                        move.keptIn?.let { kept ->
                            Pill(
                                stringResource(R.string.organize_ai_also_in, ReorganizeText.folderName(ctx.folder(kept)).text()),
                                palette.fill,
                                palette.textMuted,
                                Modifier.align(Alignment.CenterVertically),
                            )
                        }
                    } else {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Arrow(palette)
                            FolderIcon(destination, palette, 13.dp)
                            Text(
                                ReorganizeText.folderName(destination).text(),
                                Modifier.padding(start = 4.dp).widthIn(max = 160.dp),
                                color = palette.textMuted,
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                }
                if (!reason.isNullOrBlank()) Text(reason, color = palette.textMuted, style = MaterialTheme.typography.bodySmall)
            }
        }
        // ReorganizeReviewRows.kt: the choices wrap to a second line rather than run off a narrow screen in a long language.
        FlowRow(
            Modifier.padding(start = 24.dp, top = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            move.route.buttons.forEach { route ->
                val (solid, wash, washText) =
                    when (route) {
                        "move" -> Triple(palette.greenSolid, palette.greenWash, palette.green)
                        "both" -> Triple(palette.purpleSolid, palette.purpleWash, palette.purple)
                        else -> Triple(palette.redSolid, palette.redWash, palette.red)
                    }
                WideChoice(
                    stringResource(
                        when (route) {
                            "move" -> R.string.organize_ai_route_move
                            "both" -> R.string.organize_ai_route_both
                            else -> R.string.organize_ai_route_stay
                        },
                    ),
                    pressed = pressed == route,
                    solid = solid,
                    wash = wash,
                    washText = washText,
                    quiet = false,
                    palette = palette,
                    enabled = !(route == "move" && move.route.moveDisabled),
                ) { actions.route(move, route) }
            }
        }
        if (move.route.moveDisabled) NoteText(stringResource(R.string.organize_ai_locked_keep), palette, Modifier.padding(start = 24.dp, top = 4.dp))
    }
}

// ==============
// = Dead sites =
// ==============

/** The Dead sites card: a section for each group, its sites in the review's order. */
@Composable
fun DeadCard(
    rows: List<ReviewDead>,
    ctx: ReviewContext,
    actions: ReviewActions,
) {
    val palette = ctx.palette
    val shape = RoundedCornerShape(10.dp)
    Column(
        Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(palette.surface)
            .border(1.dp, palette.border, shape),
    ) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.HeartBroken, null, Modifier.size(18.dp), tint = palette.textMuted)
            Text(
                stringResource(R.string.organize_ai_dead_sites),
                Modifier.weight(1f).padding(start = 8.dp),
                color = palette.textStrong,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
            )
            Text(
                pluralStringResource(R.plurals.organize_ai_flagged, rows.size, ReorganizeText.count(rows.size)),
                color = palette.textMuted,
                style = MaterialTheme.typography.labelMedium,
            )
        }
        if (ctx.filter == "all") NoteText(stringResource(R.string.organize_ai_dead_intro), palette, Modifier.padding(start = 12.dp, end = 12.dp, bottom = 8.dp))
        listOf("failing", "quiet").forEach { group ->
            val groupRows = rows.filter { it.group == group }
            if (groupRows.isNotEmpty()) {
                HorizontalDivider(color = palette.divider)
                Text(
                    ReorganizeText.deadSectionTitle(group, groupRows.size).text().uppercase(),
                    Modifier.padding(start = 12.dp, top = 8.dp),
                    color = palette.textMuted,
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                )
                groupRows.forEach { DeadRow(it, ctx, actions) }
            }
        }
    }
}

@Composable
fun DeadGroupIcon(
    group: String,
    palette: OrganizePalette.Colors,
) {
    Icon(if (group == "failing") Icons.Rounded.Warning else Icons.Rounded.Bedtime, null, Modifier.size(16.dp), tint = palette.textMuted)
}

/** "Top level", the folder's name, or nothing, for a folder the review doesn't know. */
@Composable
fun folderLabel(folder: ReviewFolder?): String = ReorganizeText.folderName(folder).text()

@Composable
fun openLinkAction(): (String) -> Unit {
    val context = LocalContext.current
    // ReorganizeReviewRows.kt: a suggested site's title opens the site itself, so the reader can look before deciding.
    return { url -> runCatching { context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(url))) } }
}
