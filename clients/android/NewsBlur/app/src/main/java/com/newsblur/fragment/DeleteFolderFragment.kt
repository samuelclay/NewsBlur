package com.newsblur.fragment

import android.app.Dialog
import android.graphics.drawable.ColorDrawable
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.view.WindowManager
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.bundleOf
import androidx.fragment.app.DialogFragment
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.newsblur.R
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightSheetHeader
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.toVariant
import com.newsblur.design.windowLightPressScale
import com.newsblur.network.FolderPath
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.viewModel.DeleteFolderViewModel
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * DeleteFolderFragment.kt renders a single-window 18dp Window Light confirmation card
 * (fixing the prior double-nested MaterialAlertDialogBuilder + Compose AlertDialog and dynamic color leak).
 */
@AndroidEntryPoint
class DeleteFolderDialogFragment : DialogFragment() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    companion object {
        private const val FOLDER_NAME = "folder_name"
        private const val FOLDER_PARENT = "folder_parent"

        @JvmStatic
        fun newInstance(
            folderName: String,
            folderParent: String?,
        ) = DeleteFolderDialogFragment().apply {
            arguments =
                bundleOf(
                    FOLDER_NAME to folderName,
                    FOLDER_PARENT to folderParent,
                )
        }
    }

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog =
        Dialog(requireContext()).apply {
            requestWindowFeature(Window.FEATURE_NO_TITLE)
            window?.setBackgroundDrawable(ColorDrawable(android.graphics.Color.TRANSPARENT))
            window?.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            window?.setDimAmount(0.5f)
        }

    override fun onStart() {
        super.onStart()
        dialog?.window?.setLayout(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        )
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val folderName = requireArguments().getString(FOLDER_NAME)!!
        val folderParent = requireArguments().getString(FOLDER_PARENT)
        val resolvedTheme = prefsRepo.getResolvedTheme(requireContext())
        return ComposeView(requireContext()).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                NewsBlurTheme(variant = prefsRepo.getSelectedTheme().toVariant(), dynamic = false) {
                    DeleteFolderDialogContent(
                        folderName = folderName,
                        folderParent = folderParent,
                        theme = resolvedTheme,
                        onDeletingChanged = { deleting -> isCancelable = !deleting },
                        onDismiss = { dismissAllowingStateLoss() },
                        onDeleted = { dismissAllowingStateLoss() },
                    )
                }
            }
        }
    }
}

@Composable
fun DeleteFolderDialogContent(
    viewModel: DeleteFolderViewModel = hiltViewModel(),
    folderName: String,
    folderParent: String?,
    theme: ThemeValue = ThemeValue.LIGHT,
    onDeletingChanged: (Boolean) -> Unit = {},
    onDismiss: () -> Unit,
    onDeleted: () -> Unit,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val sheetColors = remember(theme) { ReaderSheetPalette.colors(theme) }
    val isConfirm = state is DeleteFolderViewModel.UiState.Confirm
    val leafName = FolderPath.leaf(folderName)
    val cardShape = RoundedCornerShape(18.dp)

    LaunchedEffect(isConfirm) {
        onDeletingChanged(!isConfirm)
    }

    LaunchedEffect(state) {
        if (state is DeleteFolderViewModel.UiState.Done) {
            onDeleted()
        }
    }

    Box(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .widthIn(max = 400.dp)
                    .clip(cardShape)
                    .background(sheetColors.background, cardShape)
                    .border(WindowLightSheetMetrics.hairlineBorder, sheetColors.border, cardShape)
                    .padding(bottom = 16.dp),
        ) {
            WindowLightSheetHeader(
                title = stringResource(R.string.menu_delete_folder),
                colors = sheetColors,
                topPadding = 10.dp,
                bottomPadding = 2.dp,
                closeEnabled = isConfirm,
                onClose = onDismiss,
            )
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .padding(horizontal = WindowLightSheetMetrics.horizontalPadding)
                        .padding(top = 4.dp),
            ) {
                if (isConfirm) {
                    Text(
                        text = stringResource(R.string.delete_folder_message, leafName),
                        modifier = Modifier.padding(horizontal = WindowLightSheetMetrics.headerTitleInset),
                        color = sheetColors.textSecondary,
                        fontSize = 14.5.sp,
                        lineHeight = 20.sp,
                    )
                    Spacer(Modifier.height(18.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        val buttonShape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius)
                        Box(
                            modifier =
                                Modifier
                                    .heightIn(min = WindowLightSheetMetrics.controlHeight)
                                    .clip(buttonShape)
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
                        val destructiveInteraction = remember { MutableInteractionSource() }
                        Box(
                            modifier =
                                Modifier
                                    .heightIn(min = WindowLightSheetMetrics.controlHeight)
                                    .windowLightPressScale(destructiveInteraction)
                                    .clip(buttonShape)
                                    .background(sheetColors.errorBackground, buttonShape)
                                    .border(
                                        WindowLightSheetMetrics.hairlineBorder,
                                        sheetColors.errorForeground.copy(alpha = 0.35f),
                                        buttonShape,
                                    ).clickable(
                                        interactionSource = destructiveInteraction,
                                        indication = ripple(color = sheetColors.errorForeground),
                                        role = Role.Button,
                                        onClick = { viewModel.deleteFolder(folderName, folderParent) },
                                    ).padding(horizontal = 20.dp, vertical = 10.dp),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = stringResource(R.string.alert_dialog_ok),
                                color = sheetColors.errorForeground,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                } else {
                    Row(
                        modifier =
                            Modifier
                                .fillMaxWidth()
                                .padding(vertical = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            color = sheetColors.errorForeground,
                            strokeWidth = 2.dp,
                        )
                        Text(
                            text = stringResource(R.string.deleting_folder_message, leafName),
                            color = sheetColors.textSecondary,
                            fontSize = 14.5.sp,
                            lineHeight = 19.sp,
                        )
                    }
                }
            }
        }
    }
}
