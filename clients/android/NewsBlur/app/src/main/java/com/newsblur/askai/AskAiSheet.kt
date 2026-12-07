package com.newsblur.askai

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.automirrored.rounded.FactCheck
import androidx.compose.material.icons.automirrored.rounded.FormatListBulleted
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.rounded.ShortText
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Public
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material.icons.rounded.UnfoldMore
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.rememberNestedScrollInteropConnection
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightSectionLabel
import com.newsblur.design.WindowLightSheetHandle
import com.newsblur.design.WindowLightSheetHeader
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.windowLightCard
import com.newsblur.design.windowLightPressScale
import com.newsblur.util.PrefConstants.ThemeValue

@Composable
fun AskAiSheet(
    state: AskAiUiState,
    theme: ThemeValue,
    onQuestionSelected: (AskAiQuestionType) -> Unit,
    onCustomQuestionChanged: (String) -> Unit,
    onAskCustomQuestion: () -> Unit,
    onSendFollowUp: () -> Unit,
    onReask: () -> Unit,
    onModelSelected: (AskAiProvider) -> Unit,
    onUpgrade: () -> Unit,
    onVoiceClick: () -> Unit,
    onDismiss: () -> Unit = {},
) {
    val sheetColors = remember(theme) { ReaderSheetPalette.colors(theme) }
    val palette = remember(sheetColors) { askAiPalette(sheetColors) }
    val configuration = LocalConfiguration.current
    val isLandscape = configuration.screenWidthDp > configuration.screenHeightDp
    // AskAiSheet.kt starts fitted around half-height for the selector and expands once a question is asked.
    val heightFraction =
        when {
            state.hasAskedQuestion || isLandscape -> 0.88f
            else -> 0.66f
        }
    val maxHeight = configuration.screenHeightDp.dp * heightFraction
    val sheetShape =
        RoundedCornerShape(
            topStart = WindowLightSheetMetrics.topCornerRadius,
            topEnd = WindowLightSheetMetrics.topCornerRadius,
        )

    Surface(
        modifier =
            Modifier
                .fillMaxWidth()
                .heightIn(max = maxHeight)
                .animateContentSize(),
        shape = sheetShape,
        color = sheetColors.background,
    ) {
        // AskAiSheet.kt uses NewsBlurBottomSheet's resized window; adding IME padding again collapses the composer.
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding(),
        ) {
            WindowLightSheetHandle(sheetColors)
            WindowLightSheetHeader(
                title = stringResource(R.string.ask_ai),
                colors = sheetColors,
                onClose = onDismiss,
            )

            if (state.hasAskedQuestion) {
                AskAiResponseContent(
                    state = state,
                    palette = palette,
                    sheetColors = sheetColors,
                    onCustomQuestionChanged = onCustomQuestionChanged,
                    onSendFollowUp = onSendFollowUp,
                    onReask = onReask,
                    onModelSelected = onModelSelected,
                    onUpgrade = onUpgrade,
                    onVoiceClick = onVoiceClick,
                )
            } else {
                AskAiQuestionContent(
                    state = state,
                    sheetColors = sheetColors,
                    onQuestionSelected = onQuestionSelected,
                    onCustomQuestionChanged = onCustomQuestionChanged,
                    onAskCustomQuestion = onAskCustomQuestion,
                    onModelSelected = onModelSelected,
                    onVoiceClick = onVoiceClick,
                )
            }
        }
    }
}

@Composable
private fun AskAiQuestionContent(
    state: AskAiUiState,
    sheetColors: ReaderSheetPalette.Colors,
    onQuestionSelected: (AskAiQuestionType) -> Unit,
    onCustomQuestionChanged: (String) -> Unit,
    onAskCustomQuestion: () -> Unit,
    onModelSelected: (AskAiProvider) -> Unit,
    onVoiceClick: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .weight(1f, fill = false)
                    .nestedScroll(rememberNestedScrollInteropConnection())
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = WindowLightSheetMetrics.horizontalPadding)
                    .padding(bottom = 14.dp),
        ) {
            WindowLightSectionLabel(
                text = stringResource(R.string.ask_ai_section_summarize),
                colors = sheetColors,
                modifier = Modifier.padding(top = 2.dp, bottom = WindowLightSheetMetrics.sectionHeaderBottom),
            )
            Row(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .height(IntrinsicSize.Min),
                horizontalArrangement = Arrangement.spacedBy(WindowLightSheetMetrics.gridSpacing),
            ) {
                listOf(
                    AskAiQuestionType.SENTENCE,
                    AskAiQuestionType.BULLETS,
                    AskAiQuestionType.PARAGRAPH,
                ).forEach { type ->
                    AskAiPromptButton(
                        modifier =
                            Modifier
                                .weight(1f)
                                .fillMaxHeight(),
                        type = type,
                        sheetColors = sheetColors,
                        onClick = { onQuestionSelected(type) },
                    )
                }
            }

            WindowLightSectionLabel(
                text = stringResource(R.string.ask_ai_section_understand),
                colors = sheetColors,
                modifier =
                    Modifier.padding(
                        top = WindowLightSheetMetrics.sectionHeaderTop,
                        bottom = WindowLightSheetMetrics.sectionHeaderBottom,
                    ),
            )
            // AskAiSheet.kt groups Understand prompts inside one raised card with semantic icon chips, matching iOS AskAIView.swift.
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .windowLightCard(
                            cornerRadius = WindowLightSheetMetrics.heroCornerRadius,
                            backgroundColor = sheetColors.cardBackground,
                            borderColor = sheetColors.border,
                            shadowColor = sheetColors.shadow,
                        ),
            ) {
                val understandTypes =
                    listOf(
                        AskAiQuestionType.CONTEXT,
                        AskAiQuestionType.PEOPLE,
                        AskAiQuestionType.ARGUMENTS,
                        AskAiQuestionType.FACTCHECK,
                    )
                understandTypes.forEachIndexed { index, type ->
                    AskAiListButton(
                        type = type,
                        sheetColors = sheetColors,
                        showDivider = index < understandTypes.lastIndex,
                        onClick = { onQuestionSelected(type) },
                    )
                }
            }
        }

        HorizontalDivider(thickness = WindowLightSheetMetrics.hairlineBorder, color = sheetColors.separator)
        AskAiComposer(
            value = state.customQuestion,
            placeholder = stringResource(R.string.ask_ai_ask_question),
            selectedModel = state.selectedModel,
            sheetColors = sheetColors,
            isRecording = state.isRecording,
            isTranscribing = state.isTranscribing,
            onValueChange = onCustomQuestionChanged,
            onModelSelected = onModelSelected,
            onVoiceClick = onVoiceClick,
            onPrimaryAction = onAskCustomQuestion,
        )
    }
}

@Composable
private fun AskAiResponseContent(
    state: AskAiUiState,
    palette: AskAiPalette,
    sheetColors: ReaderSheetPalette.Colors,
    onCustomQuestionChanged: (String) -> Unit,
    onSendFollowUp: () -> Unit,
    onReask: () -> Unit,
    onModelSelected: (AskAiProvider) -> Unit,
    onUpgrade: () -> Unit,
    onVoiceClick: () -> Unit,
) {
    val listState = rememberLazyListState()
    val lastIndex =
        state.completedBlocks.size +
            if (state.isStreaming || state.currentResponseText.isNotBlank()) 1 else 0 +
            if (state.errorMessage != null) 1 else 0 +
            if (state.usageMessage != null) 1 else 0

    LaunchedEffect(lastIndex, state.currentResponseText, state.isStreaming) {
        if (lastIndex > 0) {
            listState.animateScrollToItem(lastIndex - 1)
        }
    }

    Column(modifier = Modifier.fillMaxWidth()) {
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f, fill = false).nestedScroll(rememberNestedScrollInteropConnection()),
            contentPadding = PaddingValues(horizontal = WindowLightSheetMetrics.horizontalPadding, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            itemsIndexed(state.completedBlocks) { index, block ->
                AskAiCompletedBlock(
                    block = block,
                    previousModel = state.completedBlocks.getOrNull(index - 1)?.model,
                    storyTitle = state.story?.storyTitle.orEmpty(),
                    palette = palette,
                )
            }

            if (state.isStreaming || state.currentResponseText.isNotBlank()) {
                item {
                    AskAiStreamingBlock(state = state, palette = palette)
                }
            }

            state.errorMessage?.let { error ->
                item {
                    AskAiBanner(
                        message = error,
                        sheetColors = sheetColors,
                        isError = true,
                        showUpgrade = isUpgradeMessage(error) && !state.isArchiveTier,
                        onUpgrade = onUpgrade,
                    )
                }
            }

            state.usageMessage?.let { usage ->
                item {
                    AskAiBanner(
                        message = usage,
                        sheetColors = sheetColors,
                        isError = false,
                        showUpgrade = isUpgradeMessage(usage) && !state.isArchiveTier,
                        onUpgrade = onUpgrade,
                    )
                }
            }
        }

        if (state.isComplete || state.errorMessage != null || (!state.isStreaming && state.currentResponseText.isNotBlank())) {
            HorizontalDivider(thickness = WindowLightSheetMetrics.hairlineBorder, color = sheetColors.separator)
            AskAiComposer(
                value = state.customQuestion,
                placeholder = stringResource(R.string.ask_ai_follow_up),
                selectedModel = state.selectedModel,
                sheetColors = sheetColors,
                isRecording = state.isRecording,
                isTranscribing = state.isTranscribing,
                showReaskWhenBlank = true,
                onValueChange = onCustomQuestionChanged,
                onModelSelected = onModelSelected,
                onVoiceClick = onVoiceClick,
                onPrimaryAction = onSendFollowUp,
                onReask = onReask,
            )
        }
    }
}

@Composable
private fun AskAiCompletedBlock(
    block: AskAiResponseBlock,
    previousModel: AskAiProvider?,
    storyTitle: String,
    palette: AskAiPalette,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (block.isFollowUp) {
            FollowUpQuestionHeader(text = block.questionText, palette = palette)
        } else {
            QuestionHeader(text = block.questionText, storyTitle = storyTitle, palette = palette)
        }

        if (previousModel == null || previousModel != block.model) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                ModelPill(model = block.model, palette = palette)
            }
        }

        AskAiMarkdownText(text = block.responseText, palette = palette)
    }
}

@Composable
private fun AskAiStreamingBlock(
    state: AskAiUiState,
    palette: AskAiPalette,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (state.completedBlocks.isEmpty()) {
            QuestionHeader(
                text = state.currentQuestionText,
                storyTitle = state.story?.storyTitle.orEmpty(),
                palette = palette,
            )
        } else {
            FollowUpQuestionHeader(text = state.currentQuestionText, palette = palette)
        }

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            ModelPill(model = state.selectedModel, palette = palette, isLoading = state.isStreaming)
        }

        if (state.currentResponseText.isNotBlank()) {
            AskAiMarkdownText(text = state.currentResponseText, palette = palette)
        }
    }
}

@Composable
private fun AskAiComposer(
    value: String,
    placeholder: String,
    selectedModel: AskAiProvider,
    sheetColors: ReaderSheetPalette.Colors,
    isRecording: Boolean,
    isTranscribing: Boolean,
    onValueChange: (String) -> Unit,
    onModelSelected: (AskAiProvider) -> Unit,
    onVoiceClick: () -> Unit,
    onPrimaryAction: () -> Unit,
    onReask: () -> Unit = {},
    showReaskWhenBlank: Boolean = false,
) {
    val actionLabel =
        when {
            showReaskWhenBlank && value.isBlank() -> stringResource(R.string.ask_ai_reask)
            showReaskWhenBlank -> stringResource(R.string.ask_ai_send)
            else -> stringResource(R.string.ask_ai_ask)
        }
    val actionEnabled = !isRecording && !isTranscribing && (showReaskWhenBlank || value.isNotBlank())

    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(sheetColors.background)
                .padding(horizontal = WindowLightSheetMetrics.horizontalPadding, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            AskAiVoiceButton(
                isRecording = isRecording,
                isEnabled = !isTranscribing,
                sheetColors = sheetColors,
                onClick = onVoiceClick,
            )

            AskAiTextField(
                modifier = Modifier.weight(1f),
                value = value,
                placeholder = placeholder,
                sheetColors = sheetColors,
                enabled = !isRecording && !isTranscribing,
                onValueChange = onValueChange,
                onSubmit = {
                    if (showReaskWhenBlank && value.isBlank()) {
                        onReask()
                    } else if (value.isNotBlank()) {
                        onPrimaryAction()
                    }
                },
            )

            ModelSelector(
                selectedModel = selectedModel,
                sheetColors = sheetColors,
                enabled = !isTranscribing,
                onSelected = onModelSelected,
            )

            AskAiActionButton(
                text = actionLabel,
                sheetColors = sheetColors,
                isEnabled = actionEnabled,
                emphasized = !showReaskWhenBlank || value.isNotBlank(),
                onClick = {
                    if (showReaskWhenBlank && value.isBlank()) {
                        onReask()
                    } else {
                        onPrimaryAction()
                    }
                },
            )
        }

        if (isRecording || isTranscribing) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                CircularProgressIndicator(
                    modifier = Modifier.size(14.dp),
                    color = sheetColors.primaryAction,
                    strokeWidth = 2.dp,
                )
                Text(
                    text =
                        if (isRecording) {
                            stringResource(R.string.ask_ai_recording)
                        } else {
                            stringResource(R.string.ask_ai_transcribing)
                        },
                    color = sheetColors.textSecondary,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}

@Composable
private fun AskAiPromptButton(
    modifier: Modifier = Modifier,
    type: AskAiQuestionType,
    sheetColors: ReaderSheetPalette.Colors,
    onClick: () -> Unit,
) {
    val tint = sheetColors.tints.describe
    val shape = RoundedCornerShape(WindowLightSheetMetrics.cardCornerRadius)
    val interactionSource = remember { MutableInteractionSource() }
    val gradient =
        remember(tint.background) {
            Brush.linearGradient(
                0.45f to Color.Transparent,
                1.0f to tint.background.copy(alpha = tint.background.alpha * 0.65f),
            )
        }
    Column(
        modifier =
            modifier
                .windowLightPressScale(interactionSource)
                .shadow(
                    elevation = 1.dp,
                    shape = shape,
                    clip = false,
                    ambientColor = sheetColors.shadow,
                    spotColor = sheetColors.shadow,
                ).clip(shape)
                .background(sheetColors.cardBackground, shape)
                .background(gradient, shape)
                .border(WindowLightSheetMetrics.hairlineBorder, sheetColors.border, shape)
                .clickable(
                    interactionSource = interactionSource,
                    indication = ripple(),
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 8.dp, vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(7.dp),
    ) {
        Box(
            modifier =
                Modifier
                    .size(WindowLightSheetMetrics.iconChipSize)
                    .clip(RoundedCornerShape(WindowLightSheetMetrics.iconChipCornerRadius))
                    .background(tint.background),
            contentAlignment = Alignment.Center,
        ) {
            when (type) {
                AskAiQuestionType.SENTENCE -> {
                    Box(
                        modifier =
                            Modifier
                                .width(14.dp)
                                .height(2.5.dp)
                                .clip(CircleShape)
                                .background(tint.foreground),
                    )
                }

                AskAiQuestionType.BULLETS -> {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.FormatListBulleted,
                        contentDescription = null,
                        tint = tint.foreground,
                        modifier = Modifier.size(16.dp),
                    )
                }

                else -> {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.ShortText,
                        contentDescription = null,
                        tint = tint.foreground,
                        modifier = Modifier.size(16.dp),
                    )
                }
            }
        }

        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                text = type.displayTitle,
                color = sheetColors.textPrimary,
                fontSize = 13.sp,
                lineHeight = 16.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = type.subtitle,
                color = sheetColors.textSecondary,
                fontSize = 11.sp,
                textAlign = TextAlign.Center,
                lineHeight = 13.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun AskAiListButton(
    type: AskAiQuestionType,
    sheetColors: ReaderSheetPalette.Colors,
    showDivider: Boolean,
    onClick: () -> Unit,
) {
    val tint = askAiUnderstandTint(type, sheetColors)
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .clickable(role = Role.Button, onClick = onClick)
                    .padding(horizontal = 13.dp, vertical = 11.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(11.dp),
        ) {
            Box(
                modifier =
                    Modifier
                        .size(WindowLightSheetMetrics.iconChipSize)
                        .clip(RoundedCornerShape(WindowLightSheetMetrics.iconChipCornerRadius))
                        .background(tint.background),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = askAiListIcon(type),
                    contentDescription = null,
                    tint = tint.foreground,
                    modifier = Modifier.size(16.dp),
                )
            }
            Text(
                text = type.displayTitle,
                modifier = Modifier.weight(1f),
                color = sheetColors.textPrimary,
                fontSize = 14.sp,
                lineHeight = 18.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                contentDescription = null,
                tint = sheetColors.textTertiary,
                modifier = Modifier.size(16.dp),
            )
        }
        if (showDivider) {
            HorizontalDivider(
                modifier = Modifier.padding(start = 52.dp),
                thickness = WindowLightSheetMetrics.hairlineBorder,
                color = sheetColors.separator,
            )
        }
    }
}

@Composable
private fun AskAiVoiceButton(
    isRecording: Boolean,
    isEnabled: Boolean,
    sheetColors: ReaderSheetPalette.Colors,
    onClick: () -> Unit,
) {
    val tint = if (isRecording) sheetColors.errorForeground else sheetColors.textSecondary
    val background = if (isRecording) sheetColors.errorBackground else sheetColors.cardBackground
    val borderColor = if (isRecording) sheetColors.errorForeground.copy(alpha = 0.45f) else sheetColors.border
    val interactionSource = remember { MutableInteractionSource() }

    Box(
        modifier =
            Modifier
                .size(38.dp)
                .windowLightPressScale(interactionSource)
                .windowLightCard(
                    cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                    backgroundColor = background,
                    borderColor = borderColor,
                    shadowColor = sheetColors.shadow,
                ).clickable(
                    interactionSource = interactionSource,
                    indication = ripple(),
                    enabled = isEnabled,
                    role = Role.Button,
                    onClick = onClick,
                ),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = if (isRecording) Icons.Rounded.StopCircle else Icons.Rounded.Mic,
            contentDescription = null,
            tint = tint,
            modifier = Modifier.size(18.dp),
        )
    }
}

@Composable
private fun AskAiTextField(
    modifier: Modifier = Modifier,
    value: String,
    placeholder: String,
    sheetColors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    onValueChange: (String) -> Unit,
    onSubmit: () -> Unit,
) {
    var isFocused by remember { mutableStateOf(false) }
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier.onFocusChanged { isFocused = it.isFocused },
        enabled = enabled,
        singleLine = true,
        textStyle = TextStyle(color = sheetColors.textPrimary, fontSize = 14.sp, lineHeight = 18.sp),
        cursorBrush = SolidColor(sheetColors.primaryAction),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
        keyboardActions = KeyboardActions(onSend = { onSubmit() }),
        decorationBox = { innerTextField ->
            Box(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .heightIn(min = 38.dp)
                        .windowLightCard(
                            cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                            backgroundColor = sheetColors.cardBackground,
                            borderColor = if (isFocused) sheetColors.primaryAction else sheetColors.border,
                            borderWidth = if (isFocused) 1.5.dp else WindowLightSheetMetrics.hairlineBorder,
                            shadowColor = sheetColors.shadow,
                        ).padding(horizontal = 12.dp, vertical = 9.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (value.isBlank()) {
                    Text(
                        text = placeholder,
                        color = sheetColors.textTertiary,
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                innerTextField()
            }
        },
    )
}

@Composable
private fun ModelSelector(
    selectedModel: AskAiProvider,
    sheetColors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    onSelected: (AskAiProvider) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }

    Box {
        Row(
            modifier =
                Modifier
                    .heightIn(min = 38.dp)
                    .clip(RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius))
                    .background(Color(selectedModel.colorHex))
                    .clickable(enabled = enabled, role = Role.Button) { expanded = true }
                    .padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Text(
                text = selectedModel.shortName,
                color = Color.White,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
            )
            Icon(
                imageVector = Icons.Rounded.UnfoldMore,
                contentDescription = null,
                tint = Color.White,
                modifier = Modifier.size(14.dp),
            )
        }

        DropdownMenu(
            expanded = expanded,
            onDismissRequest = { expanded = false },
            containerColor = sheetColors.cardBackground,
            shape = RoundedCornerShape(14.dp),
            border = BorderStroke(WindowLightSheetMetrics.hairlineBorder, sheetColors.border),
        ) {
            AskAiProvider.entries.forEach { model ->
                DropdownMenuItem(
                    text = {
                        Text(
                            text = model.displayName,
                            color = sheetColors.textPrimary,
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    },
                    onClick = {
                        expanded = false
                        onSelected(model)
                    },
                    trailingIcon = {
                        if (model == selectedModel) {
                            Icon(
                                imageVector = Icons.Rounded.AutoAwesome,
                                contentDescription = null,
                                tint = sheetColors.primaryAction,
                                modifier = Modifier.size(16.dp),
                            )
                        }
                    },
                )
            }
        }
    }
}

@Composable
private fun AskAiActionButton(
    text: String,
    sheetColors: ReaderSheetPalette.Colors,
    isEnabled: Boolean,
    emphasized: Boolean,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius)
    val interactionSource = remember { MutableInteractionSource() }
    val primaryActive = emphasized && isEnabled
    val background =
        when {
            !isEnabled -> sheetColors.disabledActionBackground
            emphasized -> sheetColors.primaryAction
            else -> sheetColors.cardBackground
        }
    val contentColor =
        when {
            !isEnabled -> sheetColors.disabledActionForeground
            emphasized -> Color.White
            else -> sheetColors.textPrimary
        }
    val borderColor =
        when {
            primaryActive -> Color.Transparent
            !isEnabled -> Color.Transparent
            else -> sheetColors.border
        }
    val buttonShadow =
        if (primaryActive) {
            Modifier.shadow(
                elevation = 2.dp,
                shape = shape,
                clip = false,
                ambientColor = sheetColors.primaryAction,
                spotColor = sheetColors.primaryAction,
            )
        } else {
            Modifier
        }

    Box(
        modifier =
            Modifier
                .heightIn(min = 38.dp)
                .windowLightPressScale(interactionSource)
                .then(buttonShadow)
                .clip(shape)
                .background(background, shape)
                .then(
                    if (borderColor != Color.Transparent) {
                        Modifier.border(WindowLightSheetMetrics.hairlineBorder, borderColor, shape)
                    } else {
                        Modifier
                    },
                ).clickable(
                    interactionSource = interactionSource,
                    indication = ripple(color = if (primaryActive) Color.White else Color.Unspecified),
                    enabled = isEnabled,
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 13.dp, vertical = 9.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            color = contentColor,
            fontSize = 13.sp,
            lineHeight = 16.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
        )
    }
}

@Composable
private fun QuestionHeader(
    text: String,
    storyTitle: String,
    palette: AskAiPalette,
) {
    Surface(
        shape = RoundedCornerShape(WindowLightSheetMetrics.cardCornerRadius),
        color = palette.cardBackground,
        border = BorderStroke(WindowLightSheetMetrics.hairlineBorder, palette.border),
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = text,
                color = palette.textPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
            )
            if (storyTitle.isNotBlank()) {
                Text(
                    text = storyTitle,
                    color = palette.textSecondary,
                    fontSize = 12.sp,
                    fontFamily = FontFamily.Serif,
                    lineHeight = 15.sp,
                )
            }
        }
    }
}

@Composable
private fun FollowUpQuestionHeader(
    text: String,
    palette: AskAiPalette,
) {
    Surface(
        shape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius),
        color = palette.cardBackground,
        border = BorderStroke(WindowLightSheetMetrics.hairlineBorder, palette.border),
    ) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.ArrowForward,
                contentDescription = null,
                tint = palette.textSecondary,
                modifier = Modifier.size(14.dp),
            )
            Text(
                text = text,
                color = palette.textPrimary,
                fontSize = 13.sp,
                fontWeight = FontWeight.Medium,
                lineHeight = 17.sp,
            )
        }
    }
}

@Composable
private fun ModelPill(
    model: AskAiProvider,
    palette: AskAiPalette,
    isLoading: Boolean = false,
) {
    val transition = rememberInfiniteTransition(label = "ask_ai_model_pill")
    val alpha by transition.animateFloat(
        initialValue = if (isLoading) 1f else 1f,
        targetValue = if (isLoading) 0.55f else 1f,
        animationSpec =
            infiniteRepeatable(
                animation = tween(durationMillis = 800),
                repeatMode = RepeatMode.Reverse,
            ),
        label = "ask_ai_model_pill_alpha",
    )

    Surface(
        modifier = Modifier.alpha(if (isLoading) alpha else 1f),
        shape = CircleShape,
        color = Color(model.colorHex),
    ) {
        Text(
            text = model.shortName,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
            color = Color.White,
            fontSize = 12.sp,
            fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
private fun AskAiBanner(
    message: String,
    sheetColors: ReaderSheetPalette.Colors,
    isError: Boolean,
    showUpgrade: Boolean,
    onUpgrade: () -> Unit,
) {
    val isUpgradeMessage = isUpgradeMessage(message)
    val bannerColor =
        when {
            isUpgradeMessage -> sheetColors.tints.trending.background
            isError -> sheetColors.errorBackground
            else -> sheetColors.primaryAction.copy(alpha = 0.12f)
        }
    val icon =
        when {
            isUpgradeMessage -> Icons.Rounded.Warning
            isError -> Icons.Rounded.Warning
            else -> Icons.Rounded.Info
        }
    val iconColor =
        when {
            isUpgradeMessage -> sheetColors.tints.trending.foreground
            isError -> sheetColors.errorForeground
            else -> sheetColors.primaryAction
        }

    Surface(
        shape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius),
        color = bannerColor,
        border = BorderStroke(WindowLightSheetMetrics.hairlineBorder, sheetColors.border),
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(
                verticalAlignment = Alignment.Top,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    imageVector = icon,
                    contentDescription = null,
                    tint = iconColor,
                    modifier = Modifier.size(16.dp),
                )
                Text(
                    text = message,
                    color = if (isError && !isUpgradeMessage) sheetColors.errorForeground else sheetColors.textPrimary,
                    fontSize = if (isError) 13.sp else 12.sp,
                    lineHeight = 18.sp,
                )
            }

            if (showUpgrade) {
                AskAiActionButton(
                    text = stringResource(R.string.ask_ai_upgrade_archive),
                    sheetColors = sheetColors,
                    isEnabled = true,
                    emphasized = true,
                    onClick = onUpgrade,
                )
            }
        }
    }
}

@Composable
private fun AskAiMarkdownText(
    text: String,
    palette: AskAiPalette,
) {
    val paragraphSpacing = 12.dp

    SelectionContainer {
        Column(verticalArrangement = Arrangement.spacedBy(paragraphSpacing)) {
            text
                .lines()
                .filter { it.isNotBlank() }
                .forEachIndexed { index, line ->
                    val numberedMatch = NUMBERED_LIST_REGEX.matchEntire(line)
                    when {
                        line.startsWith("# ") -> {
                            MarkdownParagraph(
                                text = line.removePrefix("# ").trim(),
                                palette = palette,
                                fontSize = 20.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }

                        line.startsWith("## ") -> {
                            MarkdownParagraph(
                                text = line.removePrefix("## ").trim(),
                                palette = palette,
                                fontSize = 18.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }

                        line.startsWith("### ") -> {
                            MarkdownParagraph(
                                text = line.removePrefix("### ").trim(),
                                palette = palette,
                                fontSize = 16.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }

                        line.startsWith("- ") || line.startsWith("* ") -> {
                            MarkdownBulletLine(
                                text = line.drop(2).trim(),
                                palette = palette,
                            )
                        }

                        numberedMatch != null -> {
                            MarkdownNumberedLine(
                                number = numberedMatch.groupValues[1],
                                text = numberedMatch.groupValues[2],
                                palette = palette,
                            )
                        }

                        line.startsWith("---") -> {
                            HorizontalDivider(color = palette.border.copy(alpha = 0.8f))
                        }

                        else -> {
                            MarkdownParagraph(
                                text = line.trim(),
                                palette = palette,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Normal,
                            )
                        }
                    }
                }
        }
    }
}

@Composable
private fun MarkdownParagraph(
    text: String,
    palette: AskAiPalette,
    fontSize: androidx.compose.ui.unit.TextUnit,
    fontWeight: FontWeight,
) {
    Text(
        text = inlineMarkdown(text, palette, fontWeight, fontSize),
        color = palette.textBody,
        fontSize = fontSize,
        fontWeight = fontWeight,
        lineHeight = (fontSize.value + 4).sp,
    )
}

@Composable
private fun MarkdownBulletLine(
    text: String,
    palette: AskAiPalette,
) {
    Row(
        verticalAlignment = Alignment.Top,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = "•",
            color = palette.accent,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = inlineMarkdown(text, palette),
            color = palette.textBody,
            fontSize = 15.sp,
            lineHeight = 19.sp,
        )
    }
}

@Composable
private fun MarkdownNumberedLine(
    number: String,
    text: String,
    palette: AskAiPalette,
) {
    Row(
        verticalAlignment = Alignment.Top,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = "$number.",
            color = palette.accent,
            fontSize = 14.sp,
            fontWeight = FontWeight.Medium,
        )
        Text(
            text = inlineMarkdown(text, palette),
            color = palette.textBody,
            fontSize = 15.sp,
            lineHeight = 19.sp,
        )
    }
}

private fun inlineMarkdown(
    text: String,
    palette: AskAiPalette,
    defaultWeight: FontWeight = FontWeight.Normal,
    defaultSize: androidx.compose.ui.unit.TextUnit = 15.sp,
): AnnotatedString =
    buildAnnotatedString {
        var cursor = 0
        INLINE_MARKDOWN_REGEX.findAll(text).forEach { match ->
            if (match.range.first > cursor) {
                withStyle(SpanStyle(color = palette.textBody, fontWeight = defaultWeight, fontSize = defaultSize)) {
                    append(text.substring(cursor, match.range.first))
                }
            }

            val token = match.value
            val content =
                when {
                    token.startsWith("**") && token.endsWith("**") -> token.drop(2).dropLast(2)
                    token.startsWith("__") && token.endsWith("__") -> token.drop(2).dropLast(2)
                    token.startsWith("*") && token.endsWith("*") -> token.drop(1).dropLast(1)
                    token.startsWith("_") && token.endsWith("_") -> token.drop(1).dropLast(1)
                    else -> token
                }

            val style =
                when {
                    token.startsWith("**") || token.startsWith("__") ->
                        SpanStyle(
                            color = palette.textBody,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = defaultSize,
                        )

                    else ->
                        SpanStyle(
                            color = palette.textBody,
                            fontStyle = FontStyle.Italic,
                            fontWeight = defaultWeight,
                            fontSize = defaultSize,
                        )
                }

            withStyle(style) {
                append(content)
            }
            cursor = match.range.last + 1
        }

        if (cursor < text.length) {
            withStyle(SpanStyle(color = palette.textBody, fontWeight = defaultWeight, fontSize = defaultSize)) {
                append(text.substring(cursor))
            }
        }
    }

private fun askAiListIcon(type: AskAiQuestionType): ImageVector =
    when (type) {
        AskAiQuestionType.CONTEXT -> Icons.Rounded.Public
        AskAiQuestionType.PEOPLE -> Icons.Rounded.Groups
        AskAiQuestionType.ARGUMENTS -> Icons.Rounded.AccountTree
        AskAiQuestionType.FACTCHECK -> Icons.AutoMirrored.Rounded.FactCheck
        else -> Icons.Rounded.AutoAwesome
    }

private fun askAiUnderstandTint(
    type: AskAiQuestionType,
    sheetColors: ReaderSheetPalette.Colors,
): ReaderSheetPalette.SemanticTint =
    when (type) {
        AskAiQuestionType.CONTEXT -> sheetColors.tints.newsletters
        AskAiQuestionType.PEOPLE -> sheetColors.tints.podcasts
        AskAiQuestionType.ARGUMENTS -> sheetColors.tints.popular
        AskAiQuestionType.FACTCHECK -> sheetColors.tints.webFeed
        else -> sheetColors.tints.describe
    }

private fun askAiPalette(theme: ThemeValue): AskAiPalette = askAiPalette(ReaderSheetPalette.colors(theme))

private fun askAiPalette(palette: ReaderSheetPalette.Colors): AskAiPalette =
    AskAiPalette(
        background = palette.background,
        cardBackground = palette.cardBackground,
        border = palette.border,
        textPrimary = palette.textPrimary,
        textSecondary = palette.textSecondary,
        inputBackground = palette.inputBackground,
        accent = palette.primaryAction,
    )

internal fun askAiSheetBackgroundColor(theme: ThemeValue): Color = askAiPalette(theme).background

private fun isUpgradeMessage(message: String): Boolean {
    val lowered = message.lowercase()
    return lowered.contains("limit") || lowered.contains("used all") || lowered.contains("reached")
}

private data class AskAiPalette(
    val background: Color,
    val cardBackground: Color,
    val border: Color,
    val textPrimary: Color,
    val textSecondary: Color,
    val inputBackground: Color,
    val accent: Color = Color(0xFF709E5D),
) {
    val textBody: Color
        get() = textPrimary
}

private val NUMBERED_LIST_REGEX = Regex("""^(\d+)\.\s+(.*)$""")
private val INLINE_MARKDOWN_REGEX = Regex("""(\*\*[^*]+\*\*|__[^_]+__|\*[^*]+\*|_[^_]+_)""")
