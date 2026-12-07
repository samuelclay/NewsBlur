package com.newsblur.discover

import android.text.format.DateUtils
import androidx.annotation.StringRes
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.Eco
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LocationCity
import androidx.compose.material.icons.rounded.LocationOn
import androidx.compose.material.icons.rounded.MenuBook
import androidx.compose.material.icons.rounded.PedalBike
import androidx.compose.material.icons.rounded.PhotoCamera
import androidx.compose.material.icons.rounded.Public
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.RssFeed
import androidx.compose.material.icons.rounded.Science
import androidx.compose.material.icons.rounded.Smartphone
import androidx.compose.material.icons.rounded.SportsEsports
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R
import com.newsblur.design.DescribePalette
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.windowLightCard
import com.newsblur.design.withContentDirection
import com.newsblur.util.DiscoverFeedFreshnessFormatter
import com.newsblur.util.ImageLoader
import com.newsblur.util.PrefConstants.ThemeValue
import java.text.NumberFormat

// DescribeTab.kt renders the Describe tab of DiscoveryScreen.kt (Variation C — Editorial Prompt Studio):
// editorial header, single elevated composer with concentric recessed well, history rail, connected
// 5-step phase stepper / collapsible completed summary, verdict-decorated result cards, and a
// 2-column starter topic card grid. Mirrors DescribeTabView.swift and describe_feeds_view.js.
internal fun LazyGridScope.describeItems(
    state: DiscoveryState,
    model: DiscoveryViewModel,
    theme: ThemeValue,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    loader: ImageLoader,
    thumbnailLoader: ImageLoader,
    onUpgrade: () -> Unit,
) {
    val describe = state.describe
    val search = describe.search
    item(key = "describe-header", span = { GridItemSpan(maxLineSpan) }) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (describe.showsUpgrade) {
                DescribeUpgradeCard(describe.upgradeMessage.orEmpty(), colors, palette, onUpgrade)
            } else {
                Column(
                    modifier = Modifier.padding(horizontal = 2.dp, vertical = 2.dp),
                    verticalArrangement = Arrangement.spacedBy(3.dp),
                ) {
                    Text(
                        stringResource(R.string.describe_upgrade_title),
                        color = colors.textPrimary,
                        fontSize = 21.sp,
                        lineHeight = 25.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = (-0.4).sp,
                    )
                    Text(
                        stringResource(R.string.describe_editorial_subtitle),
                        color = colors.textSecondary,
                        fontSize = 13.sp,
                        lineHeight = 18.sp,
                    )
                }
                DescribeComposer(describe, colors, palette, model)
            }
            describe.error?.let {
                Text(
                    describeErrorText(it),
                    modifier = Modifier.padding(horizontal = 2.dp),
                    color = colors.errorForeground,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }
    }
    if (describe.history.isNotEmpty()) {
        item(key = "describe-history", span = { GridItemSpan(maxLineSpan) }) {
            DescribeHistoryRail(describe, colors, palette, model)
        }
    }
    if (describe.loading || search != null) {
        item(key = "describe-status", span = { GridItemSpan(maxLineSpan) }) {
            DescribeStatusCard(describe, colors, palette, model)
        }
    }
    if (search != null) {
        items(search.results, key = { "describe-result-${it.feedId}" }) { result ->
            DescribeResultCard(result, state, model, theme, colors, palette, loader, thumbnailLoader)
        }
    }
    if (search == null && !describe.loading && !describe.showsUpgrade) {
        item(key = "describe-examples", span = { GridItemSpan(maxLineSpan) }) {
            DescribeExamples(describe, colors, palette, model)
        }
    }
}

@Composable
private fun DescribeComposer(
    describe: DescribeState,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    model: DiscoveryViewModel,
) {
    val placeholder = stringResource(R.string.describe_placeholder)
    val inputInteraction = remember { MutableInteractionSource() }
    val focused by inputInteraction.collectIsFocusedAsState()
    val isCompactResults = describe.search?.let { !it.running } == true
    val isReady = describe.prompt.isNotBlank() && !describe.starting && describe.search?.running != true

    val wellBackground by animateColorAsState(
        targetValue = if (focused) colors.cardBackground else palette.promptWell,
        animationSpec = tween(durationMillis = 150),
        label = "describeWellBg",
    )
    val wellBorder by animateColorAsState(
        targetValue = if (focused) colors.primaryAction else colors.separator,
        animationSpec = tween(durationMillis = 150),
        label = "describeWellBorder",
    )
    val wellShape = RoundedCornerShape(12.dp)

    // Outer raised Window Light card with concentric 12dp recessed prompt well (18 - 8 padding).
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .windowLightCard(
                    cornerRadius = 18.dp,
                    backgroundColor = colors.cardBackground,
                    borderColor = colors.border,
                    elevation = 1.5.dp,
                    shadowColor = colors.shadow,
                ).padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        BasicTextField(
            value = describe.prompt,
            onValueChange = model::describeEdit,
            modifier =
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = if (isCompactResults) 52.dp else 72.dp)
                    .clip(wellShape)
                    .background(wellBackground)
                    .border(if (focused) 1.5.dp else WindowLightSheetMetrics.hairlineBorder, wellBorder, wellShape)
                    .padding(horizontal = 12.dp, vertical = 10.dp)
                    .semantics { contentDescription = placeholder },
            enabled = !describe.starting,
            textStyle =
                MaterialTheme.typography.bodyMedium.withContentDirection().copy(
                    color = if (describe.starting) colors.textSecondary else colors.textPrimary,
                    fontSize = 14.5.sp,
                    lineHeight = 20.sp,
                ),
            keyboardOptions =
                KeyboardOptions(
                    capitalization = KeyboardCapitalization.Sentences,
                    imeAction = ImeAction.Search,
                ),
            keyboardActions = KeyboardActions(onSearch = { if (isReady) model.describeStart() }),
            maxLines = if (isCompactResults) 5 else 6,
            interactionSource = inputInteraction,
            cursorBrush = SolidColor(colors.primaryAction),
            decorationBox = { innerTextField ->
                Box(contentAlignment = Alignment.TopStart) {
                    if (describe.prompt.isEmpty()) {
                        Text(
                            text = placeholder,
                            color = colors.textTertiary,
                            fontSize = 14.sp,
                            lineHeight = 19.5.sp,
                        )
                    }
                    innerTextField()
                }
            },
        )

        // DescribeTab.kt shows no searches-left count. Once the daily limit is used up, the server refuses
        // the next start and describeItems shows its message under this card.
        Row(
            modifier = Modifier.fillMaxWidth().padding(start = 6.dp, end = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(
                modifier = Modifier.weight(1f),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Icon(
                    imageVector = Icons.Rounded.Public,
                    contentDescription = null,
                    modifier = Modifier.size(13.dp),
                    tint = colors.primaryAction,
                )
                Text(
                    text = stringResource(R.string.describe_composer_meta),
                    color = colors.textSecondary,
                    fontSize = 11.5.sp,
                    lineHeight = 15.sp,
                    fontWeight = FontWeight.Medium,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Button(
                onClick = { model.describeStart() },
                enabled = isReady,
                shape = CircleShape,
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 0.dp),
                modifier = Modifier.height(36.dp),
                colors =
                    ButtonDefaults.buttonColors(
                        containerColor = colors.primaryAction,
                        contentColor = Color.White,
                        disabledContainerColor = colors.disabledActionBackground,
                        disabledContentColor = colors.disabledActionForeground,
                    ),
            ) {
                Icon(
                    imageVector = Icons.Rounded.AutoAwesome,
                    contentDescription = null,
                    modifier = Modifier.size(14.dp),
                )
                Spacer(Modifier.width(5.dp))
                Text(
                    text = stringResource(if (describe.starting) R.string.describe_starting else R.string.describe_find_feeds),
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}

@Composable
private fun DescribeUpgradeCard(
    message: String,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    onUpgrade: () -> Unit,
) {
    DescribeCard(colors, cornerRadius = 18.dp, padding = 24.dp, horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            modifier =
                Modifier
                    .size(52.dp)
                    .clip(CircleShape)
                    .background(palette.accentSoft),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Rounded.AutoAwesome, null, Modifier.size(24.dp), palette.sparkle)
        }
        Text(
            stringResource(R.string.describe_upgrade_title),
            fontSize = 18.sp,
            fontWeight = FontWeight.Bold,
            color = colors.textPrimary,
            textAlign = TextAlign.Center,
        )
        Text(
            message.ifBlank { stringResource(R.string.describe_upgrade_message) },
            color = colors.textSecondary,
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(2.dp))
        Button(
            onClick = onUpgrade,
            shape = CircleShape,
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 10.dp),
            colors = ButtonDefaults.buttonColors(containerColor = palette.upgradeButton, contentColor = palette.onUpgradeButton),
        ) {
            Text(stringResource(R.string.describe_upgrade_button), fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun DescribeHistoryRail(
    describe: DescribeState,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    model: DiscoveryViewModel,
) {
    val canStartNew = describe.search != null || describe.loading || describe.prompt.isNotBlank() || describe.error != null
    Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                stringResource(R.string.describe_your_searches),
                Modifier.weight(1f),
                color = colors.textSecondary,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
            if (canStartNew) {
                Row(
                    modifier =
                        Modifier
                            .clip(CircleShape)
                            .clickable(role = Role.Button, onClick = model::describeNew)
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(3.dp),
                ) {
                    Icon(Icons.Rounded.Add, null, Modifier.size(14.dp), colors.primaryAction)
                    Text(
                        stringResource(R.string.describe_new_search),
                        color = colors.primaryAction,
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
        }
        // DescribeTab.kt: a keyed row holds its place when a card is added in front of it, which would leave a
        // search that was just started off the left edge. The rail goes back to its start whenever its first card
        // changes. The last first card is saved, so a rail that scrolls off screen and comes back keeps the
        // place the reader left it in.
        val railState = rememberLazyListState()
        val firstSearchId = describe.history.firstOrNull()?.id
        var shownFirstSearchId by rememberSaveable { mutableStateOf(firstSearchId) }
        LaunchedEffect(firstSearchId) {
            if (firstSearchId != shownFirstSearchId) {
                shownFirstSearchId = firstSearchId
                railState.scrollToItem(0)
            }
        }
        LazyRow(
            state = railState,
            contentPadding = PaddingValues(vertical = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            items(describe.history, key = { it.id }) { entry ->
                DescribeHistoryCard(
                    entry,
                    active = entry.id == describe.search?.id,
                    colors,
                    palette,
                    onOpen = { model.describeOpen(entry.id) },
                    onDelete = { model.describeDelete(entry.id) },
                )
            }
        }
    }
}

@Composable
private fun DescribeHistoryCard(
    entry: DescribeSummary,
    active: Boolean,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    onOpen: () -> Unit,
    onDelete: () -> Unit,
) {
    val removeDescription = stringResource(R.string.describe_remove_from_history)
    val meta =
        when {
            entry.failed -> stringResource(R.string.describe_history_failed)
            entry.running -> stringResource(R.string.describe_history_searching)
            else -> pluralStringResource(R.plurals.describe_history_feeds, entry.resultCount, entry.resultCount)
        }
    // Composite the active green wash onto cardBackground so card elevation shadows never bleed through.
    val cardFill = if (active) palette.historyActive.compositeOver(colors.cardBackground) else colors.cardBackground
    val cardBorder = if (active) palette.historyActiveBorder else colors.border
    val borderWidth = if (active) 1.5.dp else WindowLightSheetMetrics.hairlineBorder
    val shape = RoundedCornerShape(14.dp)

    Row(
        Modifier
            .width(214.dp)
            .windowLightCard(
                cornerRadius = 14.dp,
                backgroundColor = cardFill,
                borderColor = cardBorder,
                borderWidth = borderWidth,
                elevation = 1.dp,
                shadowColor = colors.shadow,
            ).clip(shape)
            .clickable(role = Role.Button, onClick = onOpen)
            .semantics { selected = active }
            .padding(start = 12.dp, top = 9.dp, bottom = 9.dp, end = 6.dp),
        verticalAlignment = Alignment.Top,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(
                entry.prompt,
                modifier = Modifier.heightIn(min = 32.dp),
                color = colors.textPrimary,
                style = MaterialTheme.typography.bodyMedium.withContentDirection(),
                fontSize = 12.5.sp,
                lineHeight = 16.5.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                // DescribeTab.kt: the count and the day are separated by a dot like the story rows in DiscoveryFeedCard.kt.
                listOf(meta, describeRelativeDate(entry.createdDate)).filter { it.isNotBlank() }.joinToString(" · "),
                color = colors.textSecondary,
                style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                fontSize = 11.sp,
                lineHeight = 14.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Box(
            modifier =
                Modifier
                    .size(28.dp)
                    .clip(CircleShape)
                    .clickable(
                        interactionSource = remember { MutableInteractionSource() },
                        indication = ripple(bounded = false, radius = 16.dp),
                        role = Role.Button,
                        onClick = onDelete,
                    ).semantics { contentDescription = removeDescription },
            contentAlignment = Alignment.Center,
        ) {
            Box(
                modifier =
                    Modifier
                        .size(21.dp)
                        .clip(CircleShape)
                        .background(colors.recessed),
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Rounded.Close, null, Modifier.size(12.dp), colors.textSecondary)
            }
        }
    }
}

@Composable
private fun describeRelativeDate(isoDate: String): String {
    val millis = DiscoverFeedFreshnessFormatter.parseApiDateMillis(isoDate) ?: return ""
    return DateUtils
        .getRelativeTimeSpanString(millis, System.currentTimeMillis(), DateUtils.DAY_IN_MILLIS, DateUtils.FORMAT_ABBREV_RELATIVE)
        .toString()
}

// DescribeTab.kt: shows a connected 5-step track while running, then collapses into a slim expandable
// summary bar once results arrive so the first matched feeds are visible above the fold.
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DescribeStatusCard(
    describe: DescribeState,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    model: DiscoveryViewModel,
) {
    val search = describe.search
    if (search == null) {
        DescribeCard(colors, cornerRadius = 14.dp, padding = 12.dp) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                CircularProgressIndicator(Modifier.size(18.dp), color = colors.primaryAction, strokeWidth = 2.dp)
                Text(stringResource(R.string.describe_loading_search), color = colors.textSecondary)
            }
        }
        return
    }

    val count = search.results.size
    val isCollapsibleComplete = search.complete && count > 0
    var expanded by rememberSaveable(search.id) { mutableStateOf(false) }
    val chevronRotation by animateFloatAsState(
        targetValue = if (expanded) 180f else 0f,
        animationSpec = tween(durationMillis = 180),
        label = "describeStatusChevron",
    )
    val message =
        when {
            search.failed -> search.error.ifBlank { stringResource(R.string.describe_status_error) }
            search.complete && count > 0 -> pluralStringResource(R.plurals.describe_status_found, count, count)
            search.complete -> stringResource(R.string.describe_status_none)
            search.phaseMessage.isNotBlank() -> search.phaseMessage
            else -> stringResource(R.string.describe_status_starting)
        }

    DescribeCard(
        colors = colors,
        cornerRadius = 14.dp,
        padding = if (isCollapsibleComplete) 10.dp else 12.dp,
    ) {
        if (isCollapsibleComplete) {
            val summarySub =
                if (search.subQueries.isNotEmpty()) {
                    pluralStringResource(R.plurals.describe_queries_summary, search.subQueries.size, search.subQueries.size)
                } else {
                    stringResource(if (expanded) R.string.describe_hide_steps else R.string.describe_show_steps)
                }
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Row(
                    modifier =
                        Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(10.dp))
                            .clickable(role = Role.Button) { expanded = !expanded }
                            .padding(vertical = 2.dp, horizontal = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(9.dp),
                ) {
                    Box(
                        modifier =
                            Modifier
                                .size(24.dp)
                                .clip(CircleShape)
                                .background(palette.accentSoft),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Check,
                            contentDescription = null,
                            modifier = Modifier.size(14.dp),
                            tint = colors.primaryAction,
                        )
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
                        Text(
                            text = message,
                            color = colors.textPrimary,
                            style = MaterialTheme.typography.bodyMedium.copy(fontFeatureSettings = "tnum"),
                            fontSize = 13.sp,
                            lineHeight = 16.5.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            Text(
                                text = summarySub,
                                color = colors.textSecondary,
                                fontSize = 11.sp,
                                lineHeight = 14.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Icon(
                                imageVector = Icons.Rounded.ExpandMore,
                                contentDescription = null,
                                modifier = Modifier.size(14.dp).rotate(chevronRotation),
                                tint = colors.textTertiary,
                            )
                        }
                    }
                }
                DescribeSearchAgainPill(enabled = !describe.starting, colors = colors, onClick = model::describeAgain)
            }
            AnimatedVisibility(
                visible = expanded,
                enter = expandVertically(tween(180)) + fadeIn(tween(150)),
                exit = shrinkVertically(tween(160)) + fadeOut(tween(120)),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    HorizontalDivider(
                        modifier = Modifier.padding(top = 2.dp),
                        thickness = WindowLightSheetMetrics.hairlineBorder,
                        color = colors.separator,
                    )
                    DescribeStatusDetails(search, colors, palette)
                }
            }
        } else {
            val phaseIndex = DescribePhase.indexOf(search.phase).coerceAtLeast(0)
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (search.running) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(top = 2.dp).size(16.dp),
                        color = palette.stepCurrent,
                        strokeWidth = 2.dp,
                    )
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = message,
                        color = if (search.failed) colors.errorForeground else colors.textPrimary,
                        fontSize = 13.5.sp,
                        lineHeight = 18.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (search.running && count > 0) {
                        Text(
                            text = pluralStringResource(R.plurals.describe_status_so_far, count, count),
                            color = colors.textSecondary,
                            style = MaterialTheme.typography.labelMedium.copy(fontFeatureSettings = "tnum"),
                            fontSize = 11.5.sp,
                        )
                    }
                }
                if (search.running) {
                    Text(
                        text = stringResource(R.string.describe_step_progress, phaseIndex + 1, DescribePhase.entries.size),
                        color = colors.textSecondary,
                        style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                } else {
                    DescribeSearchAgainPill(enabled = !describe.starting, colors = colors, onClick = model::describeAgain)
                }
            }
            DescribeStatusDetails(search, colors, palette)
        }
    }
}

@Composable
private fun DescribeSearchAgainPill(
    enabled: Boolean,
    colors: ReaderSheetPalette.Colors,
    onClick: () -> Unit,
) {
    Row(
        modifier =
            Modifier
                .clip(CircleShape)
                .background(colors.recessed)
                .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
                .padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(
            imageVector = Icons.Rounded.Refresh,
            contentDescription = null,
            modifier = Modifier.size(13.dp),
            tint = if (enabled) colors.textPrimary else colors.textTertiary,
        )
        Text(
            text = stringResource(R.string.describe_search_again),
            color = if (enabled) colors.textPrimary else colors.textTertiary,
            fontSize = 11.5.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DescribeStatusDetails(
    search: DescribeSearch,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
) {
    DescribeStepper(search, colors, palette)
    if (search.subQueries.isNotEmpty()) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(
                stringResource(R.string.describe_searching_for),
                Modifier.align(Alignment.CenterVertically).padding(end = 2.dp),
                color = colors.textSecondary,
                fontSize = 11.sp,
                fontWeight = FontWeight.Medium,
            )
            search.subQueries.forEach { query ->
                Text(
                    query,
                    Modifier.clip(CircleShape).background(palette.chip).padding(horizontal = 8.dp, vertical = 3.dp),
                    color = palette.onChip,
                    style = MaterialTheme.typography.labelSmall.withContentDirection(),
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
    if (search.note.isNotBlank()) {
        Text(search.note, color = colors.textSecondary, style = MaterialTheme.typography.bodySmall)
    }
}

// DescribeTab.kt: connected 5-step horizontal progress track (Reading → Searching feeds → Judging → Searching the web → Done).
@Composable
private fun DescribeStepper(
    search: DescribeSearch,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
) {
    val entries = DescribePhase.entries
    val phaseIndex = if (search.complete) entries.lastIndex else DescribePhase.indexOf(search.phase)
    Row(
        modifier = Modifier.fillMaxWidth().padding(top = 2.dp),
        verticalAlignment = Alignment.Top,
    ) {
        entries.forEachIndexed { index, phase ->
            val done = search.complete || phaseIndex > index
            val current = !done && search.running && phaseIndex == index
            val leftLineColor =
                when {
                    index == 0 -> Color.Transparent
                    done || current -> palette.stepDone
                    else -> colors.separator
                }
            val rightLineColor =
                when {
                    index == entries.lastIndex -> Color.Transparent
                    done -> palette.stepDone
                    else -> colors.separator
                }
            Column(
                modifier = Modifier.weight(1f),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().height(24.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(Modifier.weight(1f).height(2.dp).background(leftLineColor))
                    Box(
                        modifier = Modifier.size(24.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (current) {
                            Box(Modifier.size(24.dp).clip(CircleShape).background(palette.stepCurrentHalo))
                        }
                        Box(
                            modifier =
                                Modifier
                                    .size(18.dp)
                                    .clip(CircleShape)
                                    .background(
                                        when {
                                            done -> palette.stepDone
                                            current -> palette.stepCurrentHalo
                                            else -> colors.recessed
                                        },
                                    ).border(
                                        width = 1.5.dp,
                                        color =
                                            when {
                                                done -> palette.stepDone
                                                current -> palette.stepCurrent
                                                else -> palette.stepPending
                                            },
                                        shape = CircleShape,
                                    ),
                            contentAlignment = Alignment.Center,
                        ) {
                            when {
                                done -> Icon(Icons.Rounded.Check, null, Modifier.size(11.dp), Color.White)
                                current -> Box(Modifier.size(6.dp).clip(CircleShape).background(palette.stepCurrent))
                                else ->
                                    Text(
                                        text = "${index + 1}",
                                        color = colors.textTertiary,
                                        style = MaterialTheme.typography.labelSmall.copy(fontFeatureSettings = "tnum"),
                                        fontSize = 9.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                            }
                        }
                    }
                    Box(Modifier.weight(1f).height(2.dp).background(rightLineColor))
                }
                Text(
                    text = stringResource(describePhaseLabel(phase)),
                    modifier = Modifier.padding(horizontal = 2.dp),
                    color =
                        when {
                            current -> palette.stepCurrent
                            done -> colors.textSecondary
                            else -> colors.textTertiary
                        },
                    fontSize = 9.5.sp,
                    lineHeight = 11.5.sp,
                    fontWeight = if (current) FontWeight.Bold else FontWeight.SemiBold,
                    textAlign = TextAlign.Center,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@StringRes
private fun describePhaseLabel(phase: DescribePhase): Int =
    when (phase) {
        DescribePhase.EXPANDING -> R.string.describe_phase_reading
        DescribePhase.SEARCHING -> R.string.describe_phase_searching
        DescribePhase.JUDGING -> R.string.describe_phase_judging
        DescribePhase.HUNTING -> R.string.describe_phase_hunting
        DescribePhase.COMPLETE -> R.string.describe_phase_done
    }

@Composable
private fun DescribeResultCard(
    result: DescribeResult,
    state: DiscoveryState,
    model: DiscoveryViewModel,
    theme: ThemeValue,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    loader: ImageLoader,
    thumbnailLoader: ImageLoader,
) {
    val feed = result.feed
    // DescribeTab.kt always shows stored Describe headlines/stories with DiscoveryStoryTitleRow even when state.grid is on.
    DiscoveryFeedCard(
        feed,
        feed.url in state.added,
        !state.busy,
        grid = false,
        theme = theme,
        colors = colors,
        loader = loader,
        thumbnailLoader = thumbnailLoader,
        onAdd = { model.add(feed) },
        onPreview = { model.preview(feed) },
        state = state,
        onChooseFolder = model::chooseFolder,
        onOpenStory = { story -> model.preview(feed, story) },
    ) { DescribeVerdict(result, colors, palette) }
}

// DescribeTab.kt: the judge's verdict sits under the card header, above the stories the shared card already shows.
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ColumnScope.DescribeVerdict(
    result: DescribeResult,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        DescribeScorePill(result, palette)
        DescribeSourceBadge(result.fromWeb, palette)
    }
    val judged = result.judged && result.reason.isNotBlank()
    Text(
        when {
            judged -> result.reason
            result.matchedQuery.isNotBlank() -> stringResource(R.string.describe_matched_query, result.matchedQuery)
            else -> stringResource(R.string.describe_waiting_verdict)
        },
        color = if (judged) colors.textPrimary else colors.textSecondary,
        style = MaterialTheme.typography.bodyMedium.withContentDirection(),
        fontStyle = if (judged) FontStyle.Normal else FontStyle.Italic,
    )
    val meta = listOfNotNull(describeStoriesPerMonth(result.feed), describeFreshness(result.feed))
    if (meta.isNotEmpty()) {
        Text(meta.joinToString(" · "), color = colors.textSecondary, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
private fun describeStoriesPerMonth(feed: DiscoveryFeed): String? {
    if (feed.storiesPerMonth <= 0) return null
    val count = NumberFormat.getIntegerInstance().format(feed.storiesPerMonth)
    return pluralStringResource(R.plurals.discover_stories_per_month, feed.storiesPerMonth, count)
}

@Composable
private fun describeFreshness(feed: DiscoveryFeed): String? {
    val millis = DiscoverFeedFreshnessFormatter.parseApiDateMillis(feed.lastStoryDate) ?: return null
    val now = System.currentTimeMillis()
    val relative = DateUtils.getRelativeTimeSpanString(millis, now, DateUtils.MINUTE_IN_MILLIS).toString()
    val stale = now - millis >= DateUtils.YEAR_IN_MILLIS
    return stringResource(if (stale) R.string.discover_stale_updated_relative else R.string.discover_updated_relative, relative)
}

@Composable
private fun DescribeScorePill(
    result: DescribeResult,
    palette: DescribePalette.Colors,
) {
    // DescribeTab.kt: green for 8 to 10, amber for 5 to 7, grey below, like the web's NB-describe-score levels.
    val score = result.score?.takeIf { result.judged }
    val background =
        when {
            score == null -> palette.pending
            score >= 8 -> palette.scoreHigh
            score >= 5 -> palette.scoreMedium
            else -> palette.scoreLow
        }
    val foreground =
        when {
            score == null -> palette.onPending
            score >= 8 -> palette.onScoreHigh
            score >= 5 -> palette.onScoreMedium
            else -> palette.onScoreLow
        }
    val description = stringResource(R.string.describe_score_description)
    Text(
        if (score == null) stringResource(R.string.describe_judging) else stringResource(R.string.describe_score, score),
        Modifier
            .clip(CircleShape)
            .background(background)
            .semantics { stateDescription = description }
            .padding(horizontal = 8.dp, vertical = 3.dp),
        color = foreground,
        style = MaterialTheme.typography.labelMedium.copy(fontFeatureSettings = "tnum"),
        fontWeight = FontWeight.Bold,
    )
}

@Composable
private fun DescribeSourceBadge(
    fromWeb: Boolean,
    palette: DescribePalette.Colors,
) {
    val foreground = if (fromWeb) palette.onSourceWeb else palette.onSourceIndex
    Row(
        Modifier
            .clip(CircleShape)
            .background(if (fromWeb) palette.sourceWeb else palette.sourceIndex)
            .padding(horizontal = 8.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(if (fromWeb) Icons.Rounded.Public else Icons.Rounded.RssFeed, null, Modifier.size(13.dp), foreground)
        Text(
            stringResource(if (fromWeb) R.string.describe_source_web else R.string.describe_source_index),
            color = foreground,
            style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.Medium,
        )
    }
}

private data class DescribeExampleCardSpec(
    @StringRes val eyebrowRes: Int,
    @StringRes val promptRes: Int,
    val icon: ImageVector,
    val tone: DescribePalette.TopicTone,
)

// DescribeTab.kt: the same eleven examples as describe_feeds_view.js EXAMPLES, in the same order.
private val describeExampleSpecs =
    listOf(
        DescribeExampleCardSpec(R.string.describe_topic_apps, R.string.describe_example_apps, Icons.Rounded.Smartphone, DescribePalette.TopicTone.BLUE),
        DescribeExampleCardSpec(R.string.describe_topic_cities, R.string.describe_example_cities, Icons.Rounded.LocationCity, DescribePalette.TopicTone.INDIGO),
        DescribeExampleCardSpec(R.string.describe_topic_games, R.string.describe_example_games, Icons.Rounded.SportsEsports, DescribePalette.TopicTone.PURPLE),
        DescribeExampleCardSpec(R.string.describe_topic_recipes, R.string.describe_example_recipes, Icons.Rounded.Eco, DescribePalette.TopicTone.GREEN),
        DescribeExampleCardSpec(R.string.describe_topic_research, R.string.describe_example_research, Icons.Rounded.Science, DescribePalette.TopicTone.TEAL),
        DescribeExampleCardSpec(R.string.describe_topic_houses, R.string.describe_example_houses, Icons.Rounded.Home, DescribePalette.TopicTone.AMBER),
        DescribeExampleCardSpec(R.string.describe_topic_film, R.string.describe_example_film, Icons.Rounded.PhotoCamera, DescribePalette.TopicTone.SLATE),
        DescribeExampleCardSpec(R.string.describe_topic_local, R.string.describe_example_local, Icons.Rounded.LocationOn, DescribePalette.TopicTone.RED),
        DescribeExampleCardSpec(R.string.describe_topic_books, R.string.describe_example_books, Icons.Rounded.MenuBook, DescribePalette.TopicTone.ORANGE),
        DescribeExampleCardSpec(R.string.describe_topic_systems, R.string.describe_example_systems, Icons.Rounded.Dns, DescribePalette.TopicTone.BLUE),
        DescribeExampleCardSpec(R.string.describe_topic_cycling, R.string.describe_example_cycling, Icons.Rounded.PedalBike, DescribePalette.TopicTone.GREEN),
    )

// DescribeTab.kt: Variation C 2-column editorial topic card grid with the 11th card spanning full width.
@Composable
private fun DescribeExamples(
    describe: DescribeState,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    model: DiscoveryViewModel,
) {
    val trimmedPrompt = describe.prompt.trim()
    val rows = remember { describeExampleSpecs.chunked(2) }
    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
        Text(
            stringResource(R.string.describe_examples_title),
            modifier = Modifier.padding(horizontal = 2.dp),
            color = colors.textSecondary,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
        )
        rows.forEach { pair ->
            if (pair.size == 2) {
                Row(
                    modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Max),
                    horizontalArrangement = Arrangement.spacedBy(9.dp),
                ) {
                    DescribeExampleTile(
                        spec = pair[0],
                        fullWidth = false,
                        enabled = !describe.starting,
                        trimmedPrompt = trimmedPrompt,
                        colors = colors,
                        palette = palette,
                        onPick = { model.describeStart(it) },
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                    DescribeExampleTile(
                        spec = pair[1],
                        fullWidth = false,
                        enabled = !describe.starting,
                        trimmedPrompt = trimmedPrompt,
                        colors = colors,
                        palette = palette,
                        onPick = { model.describeStart(it) },
                        modifier = Modifier.weight(1f).fillMaxHeight(),
                    )
                }
            } else {
                DescribeExampleTile(
                    spec = pair[0],
                    fullWidth = true,
                    enabled = !describe.starting,
                    trimmedPrompt = trimmedPrompt,
                    colors = colors,
                    palette = palette,
                    onPick = { model.describeStart(it) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
        if (describe.historyLoaded && describe.history.isEmpty()) {
            Text(
                stringResource(R.string.describe_history_empty),
                modifier = Modifier.padding(horizontal = 2.dp, vertical = 2.dp),
                color = colors.textTertiary,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

@Composable
private fun DescribeExampleTile(
    spec: DescribeExampleCardSpec,
    fullWidth: Boolean,
    enabled: Boolean,
    trimmedPrompt: String,
    colors: ReaderSheetPalette.Colors,
    palette: DescribePalette.Colors,
    onPick: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val eyebrow = stringResource(spec.eyebrowRes)
    val text = stringResource(spec.promptRes)
    val tint = palette.topicTint(spec.tone, colors)
    val picked = trimmedPrompt == text
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed) 0.97f else 1f,
        animationSpec = tween(durationMillis = 120),
        label = "describeTileScale",
    )
    val shape = RoundedCornerShape(14.dp)
    val tileModifier =
        modifier
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
            }.windowLightCard(
                cornerRadius = 14.dp,
                backgroundColor = colors.cardBackground,
                borderColor = if (picked) colors.primaryAction else colors.border,
                borderWidth = if (picked) 1.5.dp else WindowLightSheetMetrics.hairlineBorder,
                elevation = 1.dp,
                shadowColor = colors.shadow,
            ).clip(shape)
            .clickable(
                interactionSource = interaction,
                indication = ripple(),
                enabled = enabled,
                role = Role.Button,
                onClick = { onPick(text) },
            ).padding(11.dp)

    if (fullWidth) {
        Row(
            modifier = tileModifier,
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            DescribeTopicBadge(spec.icon, tint, size = 28.dp, iconSize = 15.dp)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    text = eyebrow,
                    color = colors.textPrimary,
                    fontSize = 12.sp,
                    lineHeight = 15.sp,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = text,
                    color = colors.textSecondary,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                )
            }
        }
    } else {
        Column(
            modifier = tileModifier,
            verticalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                DescribeTopicBadge(spec.icon, tint, size = 24.dp, iconSize = 13.dp)
                Text(
                    text = eyebrow,
                    color = colors.textPrimary,
                    fontSize = 11.5.sp,
                    lineHeight = 14.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Text(
                text = text,
                color = colors.textSecondary,
                fontSize = 12.sp,
                lineHeight = 16.sp,
            )
        }
    }
}

@Composable
private fun DescribeTopicBadge(
    icon: ImageVector,
    tint: ReaderSheetPalette.SemanticTint,
    size: Dp,
    iconSize: Dp,
) {
    Box(
        modifier =
            Modifier
                .size(size)
                .clip(RoundedCornerShape(7.dp))
                .background(tint.background),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            modifier = Modifier.size(iconSize),
            tint = tint.foreground,
        )
    }
}

@Composable
private fun DescribeCard(
    colors: ReaderSheetPalette.Colors,
    cornerRadius: Dp = 14.dp,
    padding: Dp = 12.dp,
    horizontalAlignment: Alignment.Horizontal = Alignment.Start,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .windowLightCard(
                cornerRadius = cornerRadius,
                backgroundColor = colors.cardBackground,
                borderColor = colors.border,
                elevation = 1.dp,
                shadowColor = colors.shadow,
            ).padding(padding),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        horizontalAlignment = horizontalAlignment,
        content = content,
    )
}

@Composable
private fun describeErrorText(error: DescribeError): String =
    when (error) {
        is DescribeError.Message -> error.text
        DescribeError.StartFailed -> stringResource(R.string.describe_start_failed)
        DescribeError.LoadFailed -> stringResource(R.string.describe_load_failed)
        DescribeError.DeleteFailed -> stringResource(R.string.describe_delete_failed)
    }
