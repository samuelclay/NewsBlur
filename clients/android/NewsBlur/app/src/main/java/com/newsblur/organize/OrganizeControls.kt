package com.newsblur.organize

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.design.OrganizePalette

/**
 * OrganizeControls.kt: a segmented switch, the control Organize Sites uses wherever the web dialog has a
 * `segmented-control` or an NB-organizer-ai-switch: the two tabs, the review's three views, Nested / Flat, the
 * dead site groups and the Suggested sites level. [pressedColor] paints the pressed segment solid (the dead site
 * group switches); without it the pressed segment is the raised surface with bold text.
 *
 * Segments share the width equally when every label fits that way, and otherwise take widths from their labels
 * (segmentWidths()), so a long word such as "Unsubscribe", or a long translation, isn't cut off. A label that still
 * can't fit shrinks.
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
    val style = MaterialTheme.typography.labelLarge
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    BoxWithConstraints(modifier) {
        // OrganizeControls.kt: measured bold, as a pressed label is, so pressing a segment never moves the others.
        val bold = style.copy(fontWeight = FontWeight.Bold)
        val padding = with(density) { (SEGMENT_PADDING * 2).roundToPx() }
        val labels = options.map { it.second }
        val natural = labels.map { measurer.measure(it, bold, maxLines = 1).size.width + padding }
        val longestWord =
            labels.map { label ->
                label.split(' ').maxOf { word -> measurer.measure(word, bold, maxLines = 1).size.width } + padding
            }
        val dividers = with(density) { 1.dp.roundToPx() } * (options.size - 1).coerceAtLeast(0)
        val available = if (constraints.hasBoundedWidth) constraints.maxWidth - dividers else Int.MAX_VALUE
        val widths = segmentWidths(natural, longestWord, available)
        Row(
            Modifier
                .fillMaxWidth()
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
                        .weight(widths[index])
                        .heightIn(min = 40.dp)
                        .background(
                            when {
                                solid != null -> solid
                                isSelected -> palette.surface
                                else -> Color.Transparent
                            },
                        ).semantics { this.selected = isSelected }
                        .clickable(enabled = enabled, role = Role.Tab) { onSelect(value) }
                        .padding(horizontal = SEGMENT_PADDING, vertical = 8.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    BasicText(
                        label,
                        style =
                            style.copy(
                                color =
                                    when {
                                        solid != null -> palette.onSolid
                                        isSelected -> palette.textStrong
                                        else -> palette.textMuted
                                    },
                                fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal,
                                textAlign = TextAlign.Center,
                            ),
                        // OrganizeControls.kt: a one-word label never breaks inside the word; it shrinks instead.
                        maxLines = if (' ' in label.trim()) 2 else 1,
                        overflow = TextOverflow.Ellipsis,
                        autoSize = TextAutoSize.StepBased(minFontSize = 9.sp, maxFontSize = style.fontSize, stepSize = 0.5.sp),
                    )
                }
            }
        }
    }
}

private val SEGMENT_PADDING = 8.dp

/**
 * Each segment's share of [available] pixels, from its label's width on one line ([natural]) and the width of its
 * longest word ([longestWord]), both with padding. Equal shares when the widest label fits in one; shares that fit
 * every label on one line when they all fit side by side; otherwise each segment gets its longest word, so labels
 * wrap only between words, and what's left goes to those that wrap. With too little room even for that, shares
 * follow the longest words and labels shrink.
 */
fun segmentWidths(
    natural: List<Int>,
    longestWord: List<Int>,
    available: Int,
): List<Float> {
    if (natural.isEmpty()) return emptyList()
    if (natural.max() * natural.size <= available) return natural.map { 1f }
    if (natural.sum() <= available) {
        // OrganizeSegmented: the room left after every label is shared equally, which keeps short labels from
        // looking cramped beside a long one.
        val extra = (available - natural.sum()).toFloat() / natural.size
        return natural.map { it + extra }
    }
    if (longestWord.sum() <= available) {
        val spare = (available - longestWord.sum()).toFloat()
        val wants = natural.zip(longestWord) { full, word -> (full - word).toFloat() }
        val wanted = wants.sum()
        return longestWord.mapIndexed { index, word -> word + if (wanted > 0f) spare * wants[index] / wanted else 0f }
    }
    return longestWord.map { it.toFloat() }
}
