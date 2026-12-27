package com.newsblur.compose

import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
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
    onDeleteRecentSearch: (query: String?, clearAll: Boolean) -> Unit = { _, _ -> },
) {
    val palette = remember(theme) { TimelessPalette.colors(theme) }
    val focusManager = LocalFocusManager.current
    var searchDraft by remember(filters.query) { mutableStateOf(filters.query) }
    var searchFocused by remember { mutableStateOf(false) }
    var drawerOpen by remember { mutableStateOf(false) }
    var customDraft by remember { mutableStateOf("") }
    val filteredRecent =
        remember(profile.recentSearches, searchDraft) {
            val needle = searchDraft.trim()
            if (needle.isEmpty()) {
                profile.recentSearches
            } else {
                profile.recentSearches.filter { it.contains(needle, ignoreCase = true) }
            }
        }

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
                    keyboardActions =
                        KeyboardActions(
                            onSearch = {
                                focusManager.clearFocus()
                                onQuerySubmitted(searchDraft)
                            },
                        ),
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .onFocusChanged { searchFocused = it.isFocused },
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
                                focusManager.clearFocus()
                                onQuerySubmitted("")
                            }.padding(horizontal = 4.dp),
                )
            }
            Spacer(modifier = Modifier.width(6.dp))
            Text(
                text = stringResource(R.string.timeless_search_go),
                color = palette.moreTint,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                modifier =
                    Modifier
                        .clickable {
                            focusManager.clearFocus()
                            onQuerySubmitted(searchDraft)
                        }
                        .padding(horizontal = 4.dp),
            )
        }

        // Recent searches dropdown card shown when the search input is focused
        AnimatedVisibility(visible = searchFocused && filteredRecent.isNotEmpty()) {
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(palette.surfaceCard)
                        .border(1.dp, palette.barBorder, RoundedCornerShape(8.dp)),
            ) {
                Row(
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = stringResource(R.string.timeless_recent_searches).uppercase(),
                        color = palette.textSecondary,
                        fontSize = 10.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = stringResource(R.string.timeless_recent_searches_clear),
                        color = palette.textSecondary,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Medium,
                        modifier =
                            Modifier
                                .clickable {
                                    focusManager.clearFocus()
                                    onDeleteRecentSearch(null, true)
                                }.padding(horizontal = 4.dp, vertical = 2.dp),
                    )
                }
                HorizontalDivider(thickness = 1.dp, color = palette.divider)
                filteredRecent.forEachIndexed { idx, recentQuery ->
                    if (idx > 0) {
                        HorizontalDivider(thickness = 1.dp, color = palette.divider)
                    }
                    Row(
                        modifier =
                            Modifier
                                .fillMaxWidth()
                                .clickable {
                                    searchDraft = recentQuery
                                    focusManager.clearFocus()
                                    onQuerySubmitted(recentQuery)
                                }.padding(start = 10.dp, end = 6.dp, top = 7.dp, bottom = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = recentQuery,
                            color = palette.textPrimary,
                            fontSize = 12.5.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "✕",
                            color = palette.textSecondary,
                            fontSize = 12.sp,
                            modifier =
                                Modifier
                                    .clickable { onDeleteRecentSearch(recentQuery, false) }
                                    .padding(horizontal = 6.dp, vertical = 2.dp),
                        )
                    }
                }
            }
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
            TimelessReadsState.SORT_OPTION_ITEMS.forEach { option ->
                val label = stringResource(option.labelRes)
                val selected = filters.sort == option.key
                TimelessChip(
                    label = if (option.key == "for_you" && !profile.isArchive) "$label ★" else label,
                    selected = selected,
                    palette = palette,
                    onClick = { onSortSelected(option.key) },
                )
            }

            Box(
                modifier =
                    Modifier
                        .width(1.dp)
                        .height(16.dp)
                        .background(palette.divider),
            )

            TimelessReadsState.READING_TIME_OPTION_ITEMS.forEach { option ->
                val selected = filters.readingTime == option.key
                TimelessChip(
                    label = stringResource(option.labelRes),
                    selected = selected,
                    palette = palette,
                    onClick = { onReadingTimeSelected(option.key) },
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
                label =
                    if (activeSteering > 0) {
                        stringResource(R.string.timeless_tags_count_label, activeSteering)
                    } else {
                        stringResource(R.string.timeless_tags_label)
                    },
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
                    text =
                        stringResource(
                            if (profile.isArchive) {
                                R.string.timeless_drawer_hint_archive
                            } else {
                                R.string.timeless_drawer_hint_filter
                            },
                        ),
                    color = palette.textSecondary,
                    fontSize = 11.sp,
                )

                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    val boostedLower =
                        (profile.boostedThemes + profile.customInterests).map { it.lowercase() }.toSet()
                    val mutedLower = profile.mutedThemes.map { it.lowercase() }.toSet()
                    val filteredLower = filters.tags.map { it.lowercase() }.toSet()
                    val allPills =
                        (
                            profile.customInterests +
                                profile.boostedThemes +
                                profile.mutedThemes +
                                filters.tags +
                                TimelessReadsState.STARTER_PILLS
                        ).map { it.trim() }
                            .filter { it.isNotEmpty() }
                            .distinctBy { it.lowercase() }
                    allPills.forEach { label ->
                        val lower = label.lowercase()
                        val isBoosted = boostedLower.contains(lower)
                        val isMuted = mutedLower.contains(lower)
                        val isFiltered = filteredLower.contains(lower)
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
                                    text = stringResource(R.string.timeless_custom_interest_hint),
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
                            label = stringResource(R.string.timeless_add_interest),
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
    canSteerTopics: Boolean = profile.isArchive,
    onVote: (Int) -> Unit,
    onTopicAction: (action: String, label: String) -> Unit,
    onRequireArchive: () -> Unit = {},
) {
    val palette = remember(theme) { TimelessPalette.colors(theme) }
    val currentVote = meta?.userVote ?: 0
    val hook = meta?.hook?.trim().orEmpty()
    val themeNameText =
        TimelessReadsState.themeNameResForSlug(meta?.theme)?.let { stringResource(it) }
            ?: meta?.themeName.orEmpty()
    val minutes = meta?.readingMinutes ?: 0
    val minutesText = if (minutes > 0) pluralStringResource(R.plurals.timeless_min_read, minutes, minutes) else ""
    val saves = meta?.saveCount ?: 0
    val savesText = if (saves > 0) pluralStringResource(R.plurals.timeless_saves_count, saves, saves) else ""
    val factsText =
        listOf(themeNameText, minutesText, savesText)
            .filter { it.isNotBlank() }
            .joinToString(" · ")
    val topicLabels =
        remember(meta) {
            buildList {
                meta?.subtopics?.forEach { add(it) }
                meta?.styleTags?.forEach { add(it) }
            }.map { it.trim() }
                .filter { it.isNotEmpty() }
                .distinctBy { it.lowercase() }
                .take(5)
        }
    val boostedLower =
        remember(profile.boostedThemes, profile.customInterests) {
            (profile.boostedThemes + profile.customInterests).map { it.lowercase() }.toSet()
        }
    val mutedLower =
        remember(profile.mutedThemes) {
            profile.mutedThemes.map { it.lowercase() }.toSet()
        }

    // TimelessReadsComposables.kt: Full-width seam band (compass + summary + metadata)
    // with compact thumbs More/Less feedback controls and classifier topic tag pills.
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(palette.seamBackground),
    ) {
        HorizontalDivider(thickness = 1.dp, color = palette.seamBorder)
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (hook.isNotEmpty() || factsText.isNotEmpty()) {
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    if (hook.isNotEmpty()) {
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(7.dp),
                            verticalAlignment = Alignment.Top,
                        ) {
                            Icon(
                                painter = painterResource(R.drawable.ic_timeless_reads),
                                contentDescription = null,
                                tint = palette.seamAccent,
                                modifier =
                                    Modifier
                                        .padding(top = 2.dp)
                                        .size(14.dp),
                            )
                            Text(
                                text = hook,
                                color = palette.seamSummary,
                                fontSize = 13.sp,
                                lineHeight = 18.sp,
                                fontStyle = FontStyle.Normal,
                                fontWeight = FontWeight.Normal,
                                maxLines = 3,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    if (factsText.isNotEmpty()) {
                        Text(
                            text = factsText,
                            color = palette.seamMuted,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.padding(start = if (hook.isNotEmpty()) 21.dp else 0.dp),
                        )
                    }
                }
            }

            Row(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                // Compact segmented More like this / Less like this thumbs control
                Row(
                    modifier =
                        Modifier
                            .clip(RoundedCornerShape(4.dp))
                            .background(palette.controlBackground)
                            .border(1.dp, palette.controlBorder, RoundedCornerShape(4.dp)),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    val moreActive = currentVote == 1
                    Row(
                        modifier =
                            Modifier
                                .background(if (moreActive) palette.tagUpBackground else palette.controlBackground)
                                .clickable { onVote(if (moreActive) 0 else 1) }
                                .padding(horizontal = 9.dp, vertical = 5.dp),
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            painter = painterResource(R.drawable.ic_thumb_up_green),
                            contentDescription = null,
                            tint = if (moreActive) palette.onSolidTag else palette.moreTint,
                            modifier = Modifier.size(12.dp),
                        )
                        Text(
                            text = stringResource(R.string.timeless_more_like_this),
                            color = if (moreActive) palette.onSolidTag else palette.controlText,
                            fontSize = 11.5.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                        )
                    }
                    Box(
                        modifier =
                            Modifier
                                .width(1.dp)
                                .height(22.dp)
                                .background(palette.controlBorder),
                    )
                    val lessActive = currentVote == -1
                    Row(
                        modifier =
                            Modifier
                                .background(if (lessActive) palette.tagDownBackground else palette.controlBackground)
                                .clickable { onVote(if (lessActive) 0 else -1) }
                                .padding(horizontal = 9.dp, vertical = 5.dp),
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            painter = painterResource(R.drawable.ic_thumb_down_red),
                            contentDescription = null,
                            tint = if (lessActive) palette.onSolidTag else palette.lessTint,
                            modifier = Modifier.size(12.dp),
                        )
                        Text(
                            text = stringResource(R.string.timeless_less_like_this),
                            color = if (lessActive) palette.onSolidTag else palette.controlText,
                            fontSize = 11.5.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                        )
                    }
                }

                // Classifier topic tag pills
                topicLabels.forEach { label ->
                    val lower = label.lowercase()
                    val boosted = boostedLower.contains(lower)
                    val muted = mutedLower.contains(lower)
                    SolidClassifierTagPill(
                        label = label,
                        boosted = boosted,
                        muted = muted,
                        palette = palette,
                        onClick = {
                            if (!canSteerTopics) {
                                onRequireArchive()
                            } else if (boosted) {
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
        HorizontalDivider(thickness = 1.dp, color = palette.seamBorder)
    }
}

@Composable
private fun SolidClassifierTagPill(
    label: String,
    boosted: Boolean,
    muted: Boolean,
    palette: TimelessPalette.Colors,
    onClick: () -> Unit,
) {
    val bg =
        when {
            boosted -> palette.tagUpBackground
            muted -> palette.tagDownBackground
            else -> palette.tagNeutralBackground
        }
    val textColor =
        when {
            boosted || muted -> palette.onSolidTag
            else -> palette.tagNeutralText
        }
    val iconRes = if (muted) R.drawable.ic_thumb_down_red else R.drawable.ic_thumb_up_green
    val iconTint =
        when {
            boosted || muted -> palette.onSolidTag
            else -> palette.tagNeutralText.copy(alpha = 0.45f)
        }

    Row(
        modifier =
            Modifier
                .clip(RoundedCornerShape(4.dp))
                .background(bg)
                .clickable(onClick = onClick)
                .padding(horizontal = 8.dp, vertical = 5.dp),
        horizontalArrangement = Arrangement.spacedBy(5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            color = textColor,
            fontSize = 11.5.sp,
            fontWeight = FontWeight.Medium,
            textDecoration = if (muted) TextDecoration.LineThrough else TextDecoration.None,
            maxLines = 1,
        )
        Icon(
            painter = painterResource(iconRes),
            contentDescription = null,
            tint = iconTint,
            modifier = Modifier.size(11.dp),
        )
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
