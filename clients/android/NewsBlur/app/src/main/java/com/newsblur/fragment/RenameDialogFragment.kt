package com.newsblur.fragment

import android.app.Dialog
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.bundleOf
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightSheetHandle
import com.newsblur.design.WindowLightSheetHeader
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.toVariant
import com.newsblur.design.windowLightCard
import com.newsblur.design.windowLightPressScale
import com.newsblur.network.FolderPath
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.viewModel.RenameDialogViewModel
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * RenameDialogFragment.kt presents the feed and folder rename form directly as a single
 * Window Light bottom sheet (fixing the prior double-nested AlertDialog + dynamic color leak).
 */
@AndroidEntryPoint
class RenameDialogFragment : BottomSheetDialogFragment() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    companion object {
        private const val RENAME_TYPE = "rename_type"
        private const val TYPE_FEED = "feed"
        private const val TYPE_FOLDER = "folder"

        private const val FEED_ID = "feed_id"
        private const val FEED_TITLE = "feed_title"

        private const val FOLDER_NAME = "folder_name"
        private const val FOLDER_PARENT = "folder_parent"

        @JvmStatic
        fun newFeedInstance(
            feedId: String,
            feedTitle: String,
        ) = RenameDialogFragment().apply {
            arguments =
                bundleOf(
                    RENAME_TYPE to TYPE_FEED,
                    FEED_ID to feedId,
                    FEED_TITLE to feedTitle,
                )
        }

        @JvmStatic
        fun newFolderInstance(
            folderName: String,
            folderParent: String?,
        ) = RenameDialogFragment().apply {
            arguments =
                bundleOf(
                    RENAME_TYPE to TYPE_FOLDER,
                    FOLDER_NAME to folderName,
                    FOLDER_PARENT to folderParent,
                )
        }
    }

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog =
        NewsBlurBottomSheet.createDialog(
            this,
            WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE or WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE,
        )

    override fun onStart() {
        super.onStart()
        dialog?.let { NewsBlurBottomSheet.expandWithTheme(it, prefsRepo.getResolvedTheme(requireContext())) }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val type = requireArguments().getString(RENAME_TYPE)!!
        val renameType =
            when (type) {
                TYPE_FEED ->
                    RenameType.Feed(
                        feedId = requireArguments().getString(FEED_ID)!!,
                        currentTitle = requireArguments().getString(FEED_TITLE)!!,
                    )

                else ->
                    RenameType.Folder(
                        currentName = requireArguments().getString(FOLDER_NAME)!!,
                        parent = requireArguments().getString(FOLDER_PARENT),
                    )
            }
        val resolvedTheme = prefsRepo.getResolvedTheme(requireContext())
        return ComposeView(requireContext()).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                NewsBlurTheme(variant = prefsRepo.getSelectedTheme().toVariant(), dynamic = false) {
                    RenameDialogContent(
                        type = renameType,
                        theme = resolvedTheme,
                        onLoadingChanged = { loading -> isCancelable = !loading },
                        onDismiss = { dismissAllowingStateLoss() },
                        onDone = { dismissAllowingStateLoss() },
                    )
                }
            }
        }
    }
}

sealed interface RenameType {
    data class Feed(
        val feedId: String,
        val currentTitle: String,
    ) : RenameType

    data class Folder(
        val currentName: String,
        val parent: String?,
    ) : RenameType
}

@Composable
fun RenameDialogContent(
    viewModel: RenameDialogViewModel = hiltViewModel(),
    type: RenameType,
    theme: ThemeValue = ThemeValue.LIGHT,
    onLoadingChanged: (Boolean) -> Unit = {},
    onDismiss: () -> Unit,
    onDone: () -> Unit,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val sheetColors = remember(theme) { ReaderSheetPalette.colors(theme) }
    val isLoading = state is RenameDialogViewModel.UiState.Loading
    val isValidationError = state is RenameDialogViewModel.UiState.ValidationError

    val entityTitle =
        when (type) {
            is RenameType.Feed -> type.currentTitle
            is RenameType.Folder -> FolderPath.leaf(type.currentName)
        }
    val titleRes =
        when (type) {
            is RenameType.Feed -> R.string.title_rename_feed
            is RenameType.Folder -> R.string.title_rename_folder
        }
    val submit = {
        when (type) {
            is RenameType.Feed -> viewModel.renameFeed(type.feedId)
            is RenameType.Folder -> viewModel.renameFolder(type.currentName, type.parent)
        }
    }

    LaunchedEffect(type) {
        when (type) {
            is RenameType.Feed -> viewModel.setInitialText(type.currentTitle)
            is RenameType.Folder -> viewModel.setInitialText(FolderPath.leaf(type.currentName))
        }
    }

    LaunchedEffect(isLoading) {
        onLoadingChanged(isLoading)
    }

    LaunchedEffect(state) {
        if (state is RenameDialogViewModel.UiState.Done) onDone()
    }

    val sheetShape =
        RoundedCornerShape(
            topStart = WindowLightSheetMetrics.topCornerRadius,
            topEnd = WindowLightSheetMetrics.topCornerRadius,
        )

    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(sheetShape)
                .background(sheetColors.background)
                .navigationBarsPadding()
                .padding(bottom = 16.dp),
    ) {
        WindowLightSheetHandle(sheetColors)
        WindowLightSheetHeader(
            title = stringResource(titleRes, entityTitle),
            colors = sheetColors,
            closeEnabled = !isLoading,
            onClose = onDismiss,
        )
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = WindowLightSheetMetrics.horizontalPadding)
                    .padding(top = 6.dp),
        ) {
            if (isLoading) {
                Row(
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .padding(vertical = 18.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        color = sheetColors.primaryAction,
                        strokeWidth = 2.dp,
                    )
                    Text(
                        text =
                            when (type) {
                                is RenameType.Feed -> stringResource(R.string.renaming_feed_message, entityTitle)
                                is RenameType.Folder -> stringResource(R.string.renaming_folder_message, entityTitle)
                            },
                        color = sheetColors.textSecondary,
                        fontSize = 14.5.sp,
                        lineHeight = 19.sp,
                    )
                }
            } else {
                RenameTextField(
                    value = viewModel.text,
                    onValueChange = viewModel::onTextChanged,
                    sheetColors = sheetColors,
                    isError = isValidationError,
                    onDone = submit,
                )

                if (isValidationError) {
                    Spacer(Modifier.height(8.dp))
                    Row(
                        modifier =
                            Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius))
                                .background(sheetColors.errorBackground)
                                .padding(horizontal = 12.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.WarningAmber,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                            tint = sheetColors.errorForeground,
                        )
                        Text(
                            text = stringResource(R.string.add_folder_name),
                            color = sheetColors.errorForeground,
                            fontSize = 13.sp,
                            lineHeight = 17.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }

                Spacer(Modifier.height(14.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    val cancelShape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius)
                    Box(
                        modifier =
                            Modifier
                                .heightIn(min = WindowLightSheetMetrics.controlHeight)
                                .clip(cancelShape)
                                .clickable(role = Role.Button, onClick = onDismiss)
                                .padding(horizontal = 14.dp, vertical = 10.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = stringResource(R.string.alert_dialog_cancel),
                            color = sheetColors.textSecondary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                    val primaryShape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius)
                    val primaryInteraction = remember { MutableInteractionSource() }
                    Box(
                        modifier =
                            Modifier
                                .heightIn(min = WindowLightSheetMetrics.controlHeight)
                                .windowLightPressScale(primaryInteraction)
                                .clip(primaryShape)
                                .background(sheetColors.primaryAction, primaryShape)
                                .clickable(
                                    interactionSource = primaryInteraction,
                                    indication = ripple(color = Color.White),
                                    role = Role.Button,
                                    onClick = submit,
                                ).padding(horizontal = 20.dp, vertical = 10.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = stringResource(R.string.rename),
                            color = Color.White,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun RenameTextField(
    value: String,
    onValueChange: (String) -> Unit,
    sheetColors: ReaderSheetPalette.Colors,
    hintRes: Int = R.string.new_folder_name_hint,
    modifier: Modifier = Modifier,
    isError: Boolean = false,
    onDone: () -> Unit = {},
) {
    var isFocused by remember { mutableStateOf(false) }
    val borderColor =
        when {
            isError -> sheetColors.errorForeground
            isFocused -> sheetColors.primaryAction
            else -> sheetColors.border
        }
    val borderWidth = if (isFocused || isError) 1.5.dp else WindowLightSheetMetrics.hairlineBorder

    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier.fillMaxWidth().onFocusChanged { isFocused = it.isFocused },
        singleLine = true,
        textStyle = TextStyle(color = sheetColors.textPrimary, fontSize = 15.sp, lineHeight = 20.sp),
        cursorBrush = SolidColor(sheetColors.primaryAction),
        keyboardOptions =
            KeyboardOptions(
                capitalization = KeyboardCapitalization.Sentences,
                imeAction = ImeAction.Done,
            ),
        keyboardActions = KeyboardActions(onDone = { onDone() }),
        decorationBox = { field ->
            Box(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .heightIn(min = WindowLightSheetMetrics.inputHeight)
                        .windowLightCard(
                            cornerRadius = WindowLightSheetMetrics.cardCornerRadius,
                            backgroundColor = sheetColors.cardBackground,
                            borderColor = borderColor,
                            borderWidth = borderWidth,
                            shadowColor = sheetColors.shadow,
                        ).padding(horizontal = 14.dp, vertical = 11.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (value.isEmpty()) {
                    Text(
                        text = stringResource(hintRes),
                        color = sheetColors.textTertiary,
                        fontSize = 15.sp,
                        lineHeight = 20.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                field()
            }
        },
    )
}
