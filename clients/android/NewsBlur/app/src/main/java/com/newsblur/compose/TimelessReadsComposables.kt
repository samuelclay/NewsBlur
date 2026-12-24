package com.newsblur.compose

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R
import com.newsblur.design.TimelessPalette
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.TimelessReadsState

/**
 * TimelessReadsComposables.kt provides the story-list filter bar (semantic/keyword search, sort,
 * reading time, boost/mute interest drawer, Archive upgrade banner) and the in-story
 * More like this / Less like this + topic pill steering bar, themed via TimelessPalette.kt.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TimelessFilterBar(
    theme: ThemeValue,
    filters: TimelessReadsState.FilterState,
    profile: TimelessReadsState.ProfileState,
    onSortSelected: (String) -> Unit,
    onReadingTimeSelected: (String) -> Unit,
    onQuerySubmitted: (String) -> Unit,
    onToggleTag: (String) -> Unit,
    onTopicAction: (action: String, label: String) -> Unit,
    onAddCustomInterest: (String) -> Unit,
) {
    val palette = remember(theme) { TimelessPalette.colors(theme) }
    var searchDraft by remember(filters.query) { mutableStateOf(filters.query) }
    var drawerOpen by remember { mutableStateOf(false) }
    var customDraft by remember { mutableStateOf("") }

    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(palette.barBackground)
                .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        // Search row
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(palette.inputBackground)
                    .border(1.dp, palette.barBorder, RoundedCornerShape(8.dp))
                    .padding(horizontal = 10.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(modifier = Modifier.weight(1f)) {
                if (searchDraft.isEmpty()) {
                    Text(
                        text = stringResource(R.string.timeless_search_hint),
                        color = palette.textSecondary,
                        fontSize = 13.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                BasicTextField(
                    value = searchDraft,
                    onValueChange = { searchDraft = it },
                    singleLine = true,
                    textStyle = TextStyle(color = palette.textPrimary, fontSize = 13.sp),
                    cursorBrush = SolidColor(palette.moreTint),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { onQuerySubmitted(searchDraft) }),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (searchDraft.isNotEmpty()) {
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "✕",
                    color = palette.textSecondary,
                    fontSize = 13.sp,
                    modifier =
                        Modifier
                            .clickable {
                                searchDraft = ""
                                onQuerySubmitted("")
                            }.padding(horizontal = 4.dp),
                )
            }
            Spacer(modifier = Modifier.width(6.dp))
            Text(
                text = "Go",
                color = palette.moreTint,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                modifier =
                    Modifier
                        .clickable { onQuerySubmitted(searchDraft) }
                        .padding(horizontal = 4.dp),
            )
        }

        // Sort + reading time + drawer toggle row
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TimelessReadsState.SORT_OPTIONS.forEach { (key, label) ->
                val selected = filters.sort == key
                TimelessChip(
                    label = if (key == "for_you" && !profile.isArchive) "$label ★" else label,
                    selected = selected,
                    palette = palette,
                    onClick = { onSortSelected(key) },
                )
            }

            Box(
                modifier =
                    Modifier
                        .width(1.dp)
                        .height(16.dp)
                        .background(palette.divider),
            )

            TimelessReadsState.READING_TIME_OPTIONS.forEach { (key, label) ->
                val selected = filters.readingTime == key
                TimelessChip(
                    label = label,
                    selected = selected,
                    palette = palette,
                    onClick = { onReadingTimeSelected(key) },
                )
            }

            Box(
                modifier =
                    Modifier
                        .width(1.dp)
                        .height(16.dp)
                        .background(palette.divider),
            )

            val activeSteering =
                filters.tags.size + profile.boostedThemes.size + profile.mutedThemes.size + profile.customInterests.size
            TimelessChip(
                label = if (activeSteering > 0) "Tags ($activeSteering)" else "Tags",
                selected = drawerOpen || activeSteering > 0,
                palette = palette,
                onClick = { drawerOpen = !drawerOpen },
            )
        }

        // Expandable topic steering drawer
        AnimatedVisibility(visible = drawerOpen) {
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(palette.surfaceCard)
                        .border(1.dp, palette.barBorder, RoundedCornerShape(8.dp))
                        .padding(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    text = if (profile.isArchive) "Tap a topic to boost (+), tap again to mute (−)" else "Tap tags to filter essays",
                    color = palette.textSecondary,
                    fontSize = 11.sp,
                )

                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    val allPills =
                        (TimelessReadsState.STARTER_PILLS + profile.customInterests).distinct()
                    allPills.forEach { label ->
                        val isBoosted = profile.boostedThemes.contains(label) || profile.customInterests.contains(label)
                        val isMuted = profile.mutedThemes.contains(label)
                        val isFiltered = filters.tags.contains(label)
                        TopicSteerPill(
                            label = label,
                            boosted = isBoosted || isFiltered,
                            muted = isMuted,
                            palette = palette,
                            onClick = {
                                if (!profile.isArchive) {
                                    onToggleTag(label)
                                } else if (isBoosted) {
                                    onTopicAction("mute", label)
                                } else if (isMuted) {
                                    onTopicAction("remove", label)
                                } else {
                                    onTopicAction("boost", label)
                                }
                            },
                        )
                    }
                }

                if (profile.isArchive) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Box(
                            modifier =
                                Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(6.dp))
                                    .background(palette.inputBackground)
                                    .border(1.dp, palette.barBorder, RoundedCornerShape(6.dp))
                                    .padding(horizontal = 8.dp, vertical = 6.dp),
                        ) {
                            if (customDraft.isEmpty()) {
                                Text(
                                    text = "Add custom interest (e.g. urbanism, compilers)…",
                                    color = palette.textSecondary,
                                    fontSize = 12.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            BasicTextField(
                                value = customDraft,
                                onValueChange = { customDraft = it },
                                singleLine = true,
                                textStyle = TextStyle(color = palette.textPrimary, fontSize = 12.sp),
                                cursorBrush = SolidColor(palette.moreTint),
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                                keyboardActions =
                                    KeyboardActions(
                                        onDone = {
                                            val trimmed = customDraft.trim()
                                            if (trimmed.isNotEmpty()) {
                                                onAddCustomInterest(trimmed)
                                                customDraft = ""
                                            }
                                        },
                                    ),
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                        TimelessChip(
                            label = "Add",
                            selected = customDraft.isNotBlank(),
                            palette = palette,
                            onClick = {
                                val trimmed = customDraft.trim()
                                if (trimmed.isNotEmpty()) {
                                    onAddCustomInterest(trimmed)
                                    customDraft = ""
                                }
                            },
                        )
                    }
                }
            }
        }

        // Inline Archive upgrade notice when a non-Archive user triggers a gated feature
        if (profile.archiveRequired && !profile.isArchive) {
            Box(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(6.dp))
                        .background(palette.upgradeBannerBackground)
                        .border(1.dp, palette.upgradeBannerBorder, RoundedCornerShape(6.dp))
                        .padding(horizontal = 10.dp, vertical = 6.dp),
            ) {
                Text(
                    text = stringResource(R.string.timeless_archive_gate),
                    color = palette.upgradeBannerText,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
}

@Composable
fun TimelessStoryFeedbackBar(
    theme: ThemeValue,
    meta: TimelessReadsState.StoryMeta?,
    profile: TimelessReadsState.ProfileState,
    onVote: (Int) -> Unit,
    onTopicAction: (action: String, label: String) -> Unit,
) {
    val palette = remember(theme) { TimelessPalette.colors(theme) }
    val currentVote = meta?.userVote ?: 0
    val topicLabels =
        remember(meta) {
            buildList {
                if (!meta?.themeName.isNullOrBlank()) add(meta!!.themeName)
                meta?.styleTags?.take(2)?.forEach { add(it) }
                meta?.subtopics?.take(3)?.forEach { add(it) }
            }.distinct()
        }

    Surface(
        shape = RoundedCornerShape(12.dp),
        color = palette.surfaceCard,
        border = BorderStroke(1.dp, palette.barBorder),
        shadowElevation = 3.dp,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 8.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            // Segmented More like this / Less like this pill matching NewsBlur house style
            Row(
                modifier =
                    Modifier
                        .clip(RoundedCornerShape(999.dp))
                        .border(1.dp, palette.barBorder, RoundedCornerShape(999.dp)),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val moreActive = currentVote == 1
                Box(
                    modifier =
                        Modifier
                            .background(if (moreActive) palette.moreActiveBackground else palette.chipBackground)
                            .clickable { onVote(if (moreActive) 0 else 1) }
                            .padding(horizontal = 10.dp, vertical = 5.dp),
                ) {
                    Text(
                        text = "✦ ${stringResource(R.string.timeless_more_like_this)}",
                        color = if (moreActive) palette.moreActiveText else palette.moreTint,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                Box(
                    modifier =
                        Modifier
                            .width(1.dp)
                            .height(20.dp)
                            .background(palette.barBorder),
                )
                val lessActive = currentVote == -1
                Box(
                    modifier =
                        Modifier
                            .background(if (lessActive) palette.lessActiveBackground else palette.chipBackground)
                            .clickable { onVote(if (lessActive) 0 else -1) }
                            .padding(horizontal = 10.dp, vertical = 5.dp),
                ) {
                    Text(
                        text = "− ${stringResource(R.string.timeless_less_like_this)}",
                        color = if (lessActive) palette.lessActiveText else palette.lessTint,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }

            if (topicLabels.isNotEmpty()) {
                Box(
                    modifier =
                        Modifier
                            .width(1.dp)
                            .height(16.dp)
                            .background(palette.divider),
                )
                topicLabels.forEach { label ->
                    val boosted = profile.boostedThemes.contains(label)
                    val muted = profile.mutedThemes.contains(label)
                    TopicSteerPill(
                        label = label,
                        boosted = boosted,
                        muted = muted,
                        palette = palette,
                        onClick = {
                            if (boosted) {
                                onTopicAction("mute", label)
                            } else if (muted) {
                                onTopicAction("remove", label)
                            } else {
                                onTopicAction("boost", label)
                            }
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun TimelessChip(
    label: String,
    selected: Boolean,
    palette: TimelessPalette.Colors,
    onClick: () -> Unit,
) {
    Box(
        modifier =
            Modifier
                .clip(RoundedCornerShape(999.dp))
                .background(if (selected) palette.chipSelectedBackground else palette.chipBackground)
                .border(
                    width = 1.dp,
                    color = if (selected) palette.chipSelectedBackground else palette.chipBorder,
                    shape = RoundedCornerShape(999.dp),
                ).clickable(onClick = onClick)
                .padding(horizontal = 10.dp, vertical = 5.dp),
    ) {
        Text(
            text = label,
            color = if (selected) palette.chipSelectedText else palette.chipText,
            fontSize = 12.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
            maxLines = 1,
        )
    }
}

@Composable
private fun TopicSteerPill(
    label: String,
    boosted: Boolean,
    muted: Boolean,
    palette: TimelessPalette.Colors,
    onClick: () -> Unit,
) {
    val bg =
        when {
            boosted -> palette.boostedBackground
            muted -> palette.mutedBackground
            else -> palette.chipBackground
        }
    val border =
        when {
            boosted -> palette.boostedBorder
            muted -> palette.mutedBorder
            else -> palette.chipBorder
        }
    val textColor =
        when {
            boosted -> palette.boostedText
            muted -> palette.mutedText
            else -> palette.chipText
        }
    val prefix =
        when {
            boosted -> "+ "
            muted -> "− "
            else -> ""
        }
    Box(
        modifier =
            Modifier
                .clip(RoundedCornerShape(999.dp))
                .background(bg)
                .border(1.dp, border, RoundedCornerShape(999.dp))
                .clickable(onClick = onClick)
                .padding(horizontal = 9.dp, vertical = 4.dp),
    ) {
        Text(
            text = "$prefix$label",
            color = textColor,
            fontSize = 11.sp,
            fontWeight = if (boosted || muted) FontWeight.SemiBold else FontWeight.Medium,
            maxLines = 1,
        )
    }
}
