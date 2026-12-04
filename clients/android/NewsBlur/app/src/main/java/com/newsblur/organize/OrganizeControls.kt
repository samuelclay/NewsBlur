package com.newsblur.organize

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.newsblur.design.OrganizePalette

/**
 * OrganizeControls.kt: a segmented switch, the control Organize Sites uses wherever the web dialog has a
 * `segmented-control` or an NB-organizer-ai-switch: the two tabs, the review's three views, Nested / Flat, the
 * dead site groups and the Suggested sites level. [pressedColor] paints the pressed segment solid (the dead site
 * group switches); without it the pressed segment is the raised surface with bold text.
 */
@Composable
fun <T> OrganizeSegmented(
    options: List<Pair<T, String>>,
    selected: T?,
    onSelect: (T) -> Unit,
    palette: OrganizePalette.Colors,
    modifier: Modifier = Modifier,
    pressedColor: (T) -> Color? = { null },
    enabled: Boolean = true,
) {
    val shape = RoundedCornerShape(8.dp)
    Row(
        modifier
            .height(IntrinsicSize.Min)
            .clip(shape)
            .background(palette.fill)
            .border(1.dp, palette.border, shape),
    ) {
        options.forEachIndexed { index, (value, label) ->
            if (index > 0) Box(Modifier.width(1.dp).fillMaxHeight().background(palette.border))
            val isSelected = value == selected
            val solid = if (isSelected) pressedColor(value) else null
            Box(
                Modifier
                    .weight(1f)
                    .heightIn(min = 40.dp)
                    .background(
                        when {
                            solid != null -> solid
                            isSelected -> palette.surface
                            else -> Color.Transparent
                        },
                    ).semantics { this.selected = isSelected }
                    .clickable(enabled = enabled, role = Role.Tab) { onSelect(value) }
                    .padding(horizontal = 8.dp, vertical = 8.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    label,
                    color =
                        when {
                            solid != null -> palette.onSolid
                            isSelected -> palette.textStrong
                            else -> palette.textMuted
                        },
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal,
                    textAlign = TextAlign.Center,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}
