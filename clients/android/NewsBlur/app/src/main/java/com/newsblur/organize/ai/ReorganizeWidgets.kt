package com.newsblur.organize.ai

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.LockOpen
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R
import com.newsblur.design.OrganizePalette

/**
 * ReorganizeWidgets.kt: the small parts every Reorganize with AI screen shares, each the Android form of one of the
 * web dialog's (reader.css .NB-organizer-ai-*): sidebar titles and panels, notes and errors, the green, grey and red
 * buttons, the ✗ a row turns its change down with, the lock toggle, tags and pills, the wide choice buttons
 * (Keep / Mute / Unsubscribe, Move / Both / Stay) and the Premium Archive callout.
 */
@Composable
fun SideTitle(
    text: String,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Text(
        text,
        modifier.padding(top = 16.dp, bottom = 6.dp),
        color = palette.textMuted,
        style = MaterialTheme.typography.labelLarge,
        fontWeight = FontWeight.Bold,
    )
}

@Composable
fun Panel(
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier
            .fillMaxWidth()
            .clip(shape)
            .background(palette.surface)
            .border(1.dp, palette.border, shape)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        content = content,
    )
}

@Composable
fun NoteText(
    text: String,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
    color: Color = palette.textMuted,
) {
    Text(text, modifier, color = color, style = MaterialTheme.typography.bodySmall)
}

@Composable
fun ErrorText(
    text: String,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Text(
        text,
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(6.dp))
            .background(palette.redWash)
            .padding(horizontal = 10.dp, vertical = 8.dp),
        color = palette.error,
        style = MaterialTheme.typography.bodySmall,
        fontWeight = FontWeight.SemiBold,
    )
}

enum class ButtonKind { GREEN, GREY, RED }

@Composable
fun OrganizeButton(
    text: String,
    kind: ButtonKind,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(8.dp)
    val background =
        when (kind) {
            ButtonKind.GREEN -> palette.greenSolid
            ButtonKind.RED -> palette.redSolid
            ButtonKind.GREY -> palette.fill
        }
    val foreground = if (kind == ButtonKind.GREY) palette.textStrong else palette.onSolid
    Box(
        modifier
            .heightIn(min = 44.dp)
            .clip(shape)
            .background(if (enabled) background else background.copy(alpha = 0.45f))
            .then(if (kind == ButtonKind.GREY) Modifier.border(1.dp, palette.border, shape) else Modifier)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text,
            color = if (enabled) foreground else foreground.copy(alpha = 0.7f),
            style = MaterialTheme.typography.labelLarge,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
    }
}

/** The ✗ that turns a change down; pressed, it is solid red and brings the change back. */
@Composable
fun RejectButton(
    pressed: Boolean,
    label: String,
    palette: OrganizePalette.Colors,
    onClick: () -> Unit,
) {
    Box(
        Modifier
            .size(36.dp)
            .clickable(role = Role.Checkbox, onClick = onClick)
            .semantics {
                contentDescription = label
                selected = pressed
            },
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier
                .size(24.dp)
                .clip(CircleShape)
                .background(if (pressed) palette.redSolid else Color.Transparent)
                .border(1.dp, if (pressed) palette.redSolid else palette.border, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Rounded.Close, null, Modifier.size(15.dp), tint = if (pressed) palette.onSolid else palette.textQuiet)
        }
    }
}

/** A folder's lock (make_lock_toggle): the open lock alone, or the lock with "Locked" on the lock color. */
@Composable
fun LockToggle(
    locked: Boolean,
    palette: OrganizePalette.Colors,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(12.dp)
    val description = stringResource(if (locked) R.string.organize_ai_locked_hint else R.string.organize_ai_lock_this)
    val stateText = stringResource(R.string.organize_ai_locked)
    Row(
        Modifier
            .heightIn(min = 32.dp)
            .clip(shape)
            .background(if (locked) palette.lock else Color.Transparent)
            .border(1.dp, if (locked) palette.lock else palette.border, shape)
            .clickable(role = Role.Switch, onClick = onClick)
            .semantics {
                contentDescription = description
                if (locked) stateDescription = stateText
            }.padding(horizontal = 9.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            if (locked) Icons.Rounded.Lock else Icons.Rounded.LockOpen,
            null,
            Modifier.size(15.dp),
            tint = if (locked) palette.lockText else palette.textQuiet,
        )
        if (locked) {
            Text(
                stateText,
                Modifier.padding(start = 4.dp),
                color = palette.lockText,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.Bold,
            )
        }
    }
}

@Composable
fun LockedWithParent(palette: OrganizePalette.Colors) {
    LockedNote(stringResource(R.string.organize_ai_locked_with_parent), palette)
}

/**
 * A lock and why a folder takes no toggle of its own, in a lock's place: its parent is locked, it is the team's folder
 * on a teammate's own Set up, or a run of the team's folders leaves it out (ReorganizeSetupScreen.kt).
 */
@Composable
fun LockedNote(
    text: String,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Rounded.Lock, null, Modifier.size(13.dp), tint = palette.textQuiet)
        Text(
            text,
            Modifier.padding(start = 4.dp),
            color = palette.textQuiet,
            style = MaterialTheme.typography.labelSmall,
        )
    }
}

@Composable
fun LockIcon(
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Icon(Icons.Rounded.Lock, null, modifier.size(12.dp), tint = palette.textQuiet)
}

/** An uppercase tag: New folder, Rename, New icon, Muted (.NB-organizer-ai-op-tag). */
@Composable
fun Tag(
    text: String,
    background: Color,
    color: Color,
    modifier: Modifier = Modifier,
) {
    Text(
        text.uppercase(),
        modifier
            .clip(RoundedCornerShape(3.dp))
            .background(background)
            .padding(horizontal = 6.dp, vertical = 1.dp),
        color = color,
        fontSize = 10.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = 0.5.sp,
        maxLines = 1,
    )
}

@Composable
fun Pill(
    text: String,
    background: Color,
    color: Color,
    modifier: Modifier = Modifier,
) {
    Text(
        text,
        modifier
            .clip(RoundedCornerShape(10.dp))
            .background(background)
            .padding(horizontal = 8.dp, vertical = 2.dp),
        color = color,
        style = MaterialTheme.typography.labelSmall,
        fontWeight = FontWeight.SemiBold,
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
    )
}

/** One of a row's wide choices, solid in its color when pressed, or a wash of it when it is only the suggestion. */
@Composable
fun WideChoice(
    label: String,
    pressed: Boolean,
    solid: Color,
    wash: Color,
    washText: Color,
    quiet: Boolean,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(6.dp)
    val background =
        when {
            pressed && quiet -> wash
            pressed -> solid
            else -> Color.Transparent
        }
    val border =
        when {
            pressed && quiet -> wash
            pressed -> solid
            else -> palette.border
        }
    val color =
        when {
            pressed && quiet -> washText
            pressed -> palette.onSolid
            enabled -> palette.text
            else -> palette.textFaint
        }
    Box(
        modifier
            .heightIn(min = 34.dp)
            .clip(shape)
            .background(background)
            .border(1.dp, border, shape)
            .clickable(enabled = enabled, role = Role.RadioButton, onClick = onClick)
            .semantics { selected = pressed }
            .padding(horizontal = 10.dp, vertical = 6.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = color, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, maxLines = 1)
    }
}

/** Premium Archive's callout with its upgrade button (NEWSBLUR.utils.make_archive_callout). */
@Composable
fun ArchiveCallout(
    text: String,
    palette: OrganizePalette.Colors,
    onUpgrade: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier
            .fillMaxWidth()
            .clip(shape)
            .background(palette.amberWash)
            .border(1.dp, palette.amberMark.copy(alpha = 0.5f), shape)
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(text, color = palette.text, style = MaterialTheme.typography.bodySmall)
        OrganizeButton(stringResource(R.string.organize_ai_upgrade), ButtonKind.GREEN, palette, Modifier.fillMaxWidth(), onClick = onUpgrade)
    }
}

/** Suggested sites' mark (nouns/direction.svg), in their color, before the words that name them. */
@Composable
fun SuggestIcon(
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
) {
    Icon(painterResource(R.drawable.ic_discover), null, modifier.size(13.dp), tint = palette.link)
}

@Composable
fun Gap(width: Int) = Spacer(Modifier.width(width.dp))
