package com.newsblur.fragment

import android.app.Dialog
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.bundleOf
import androidx.fragment.app.FragmentManager
import com.google.android.material.bottomsheet.BottomSheetBehavior
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.toVariant
import com.newsblur.preference.ListenPreferences
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.ReaderAppearanceSetting
import com.newsblur.widget.WidgetStoryRow
import com.newsblur.widget.WidgetUtils
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * ReaderStyleSheet.kt is the Style screen: presets and every style choice for the feed list, story titles and
 * the story, with tabs to move between the three. It opens from the Style row of each screen's own menu
 * (MainFeedListMenuPopup.kt, ItemListMenuPopup.kt, ReadingStoryMenuPopup.kt) as a half-height sheet that does
 * not dim the screen, so changes show behind it as they are made. The choices live in ReaderAppearance.kt.
 */
@AndroidEntryPoint
class ReaderStyleSheet : BottomSheetDialogFragment() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    // ReaderStyleSheet.kt: the Buttons and Sharing rows are account preferences, read and saved through here.
    @Inject
    lateinit var listenPreferences: ListenPreferences

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog =
        NewsBlurBottomSheet.createDialog(this).also { dialog ->
            // The list or story being styled stays visible and bright above the sheet.
            dialog.window?.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
        }

    // ReaderStyleSheet.kt: a home screen widget draws its stories from the Story titles choices
    // (widget/WidgetStoryRow.kt), so it is redrawn once the sheet closes, if one of those changed.
    private var widgetStyleAtOpen: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // A sheet recreated after a rotation keeps the snapshot from when it first opened.
        widgetStyleAtOpen =
            savedInstanceState?.getString(WIDGET_STYLE_AT_OPEN)
                ?: WidgetStoryRow.styleSnapshot(ReaderAppearance(requireContext()))
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(WIDGET_STYLE_AT_OPEN, widgetStyleAtOpen)
    }

    override fun onDismiss(dialog: android.content.DialogInterface) {
        super.onDismiss(dialog)
        // A rotation tears the dialog down and calls this too; the recreated sheet's own dismissal does the comparing.
        if (activity?.isChangingConfigurations == true) return
        val context = context ?: return
        val changed = WidgetStoryRow.styleSnapshot(ReaderAppearance(context)) != widgetStyleAtOpen
        if (changed && WidgetUtils.hasActiveAppWidgets(context)) {
            WidgetUtils.updateWidget(context)
        }
    }

    override fun onStart() {
        super.onStart()
        val dialog = dialog as? BottomSheetDialog ?: return
        NewsBlurBottomSheet.expandWithTheme(dialog, prefsRepo.getResolvedTheme(requireContext()))
        // ReaderStyleSheet.kt: the sheet never grows past the lower half of the screen, so its choices scroll
        // inside it and the list or story being styled stays in view above. Dragging it down closes it.
        dialog.behavior.maxHeight = (resources.displayMetrics.heightPixels * SHEET_HEIGHT_FRACTION).toInt()
        dialog.behavior.isFitToContents = true
        dialog.behavior.skipCollapsed = true
        dialog.behavior.state = BottomSheetBehavior.STATE_EXPANDED
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val colors = ReaderSheetPalette.colors(prefsRepo.getResolvedTheme(requireContext()))
        val appearance = ReaderAppearance(requireContext())
        val startArea = ReaderAppearanceArea.entries[arguments?.getInt(ARG_AREA) ?: 0]
        return ComposeView(requireContext()).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                NewsBlurTheme(variant = prefsRepo.getSelectedTheme().toVariant(), dynamic = false) {
                    ReaderStyleScreen(
                        appearance,
                        startArea,
                        colors,
                        isStoryChoiceOn = listenPreferences::isStoryChoiceOn,
                        onStoryChoice = { prefKey, on ->
                            listenPreferences.setStoryChoice(prefKey, on)
                            ReaderAppearance.notifyStoryChoiceChanged(prefKey)
                        },
                        onDone = { dismissAllowingStateLoss() },
                    )
                }
            }
        }
    }

    companion object {
        private const val ARG_AREA = "area"
        private const val TAG = "reader_style"
        private const val SHEET_HEIGHT_FRACTION = 0.55f
        private const val WIDGET_STYLE_AT_OPEN = "widget_style_at_open"

        @JvmStatic
        fun show(
            fragmentManager: FragmentManager,
            area: ReaderAppearanceArea,
        ) {
            if (fragmentManager.findFragmentByTag(TAG) != null || fragmentManager.isStateSaved) return
            ReaderStyleSheet().apply { arguments = bundleOf(ARG_AREA to area.ordinal) }.show(fragmentManager, TAG)
        }
    }
}

private val SELECTED = Color(0xFF3F6FBF)

@Composable
private fun ReaderStyleScreen(
    appearance: ReaderAppearance,
    startArea: ReaderAppearanceArea,
    colors: ReaderSheetPalette.Colors,
    isStoryChoiceOn: (String) -> Boolean,
    onStoryChoice: (String, Boolean) -> Unit,
    onDone: () -> Unit,
) {
    var area by remember { mutableStateOf(startArea) }
    // Reading the revision redraws every chip after a choice or preset changes.
    var revision by remember { mutableIntStateOf(0) }
    DisposableEffect(Unit) {
        val listener = ReaderAppearance.Listener { revision++ }
        ReaderAppearance.addListener(listener)
        onDispose { ReaderAppearance.removeListener(listener) }
    }

    Column(modifier = Modifier.fillMaxWidth().background(colors.background).navigationBarsPadding()) {
        Box(modifier = Modifier.fillMaxWidth().padding(top = 8.dp), contentAlignment = Alignment.Center) {
            Box(Modifier.width(36.dp).height(4.dp).clip(RoundedCornerShape(2.dp)).background(colors.border))
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                modifier =
                    Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(10.dp))
                        .background(colors.inputBackground)
                        .padding(3.dp),
            ) {
                ReaderAppearanceArea.entries.forEach { tab ->
                    val isSelected = tab == area
                    Box(
                        modifier =
                            Modifier
                                .weight(1f)
                                .clip(RoundedCornerShape(8.dp))
                                .background(if (isSelected) SELECTED else Color.Transparent)
                                .clickable(role = Role.Tab) { area = tab }
                                .semantics { selected = isSelected }
                                .testTag("appearance-area-${tab.name.lowercase()}")
                                .padding(vertical = 7.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = stringResource(tab.title),
                            color = if (isSelected) Color.White else colors.textPrimary,
                            fontSize = 14.sp,
                            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
                            maxLines = 1,
                        )
                    }
                }
            }
            Text(
                text = stringResource(R.string.reader_style_done),
                color = SELECTED,
                fontSize = 16.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 6.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onDone).padding(8.dp),
            )
        }

        Column(
            modifier = Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            val current = remember(area, revision) { appearance.currentPreset(area)?.name }
            Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
                Row(modifier = Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                    SettingTitle(stringResource(R.string.reader_style_preset), colors)
                    if (current == null) {
                        Text(
                            text = stringResource(R.string.reader_style_custom),
                            color = colors.textSecondary,
                            fontSize = 13.sp,
                            fontStyle = FontStyle.Italic,
                            modifier = Modifier.padding(start = 8.dp),
                        )
                    }
                }
                ChipRow {
                    ReaderAppearance.presets(area).forEach { preset ->
                        Chip(stringResource(preset.title), preset.name == current, colors, "appearance-preset-${preset.name}") {
                            appearance.applyPreset(preset.name, area)
                        }
                    }
                }
            }
            ReaderAppearance.groups(area).forEach { group ->
                Box(Modifier.padding(horizontal = 16.dp).fillMaxWidth().height(1.dp).background(colors.border))
                Text(
                    text = stringResource(group.title).uppercase(),
                    color = colors.textSecondary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    letterSpacing = 1.1.sp,
                    modifier = Modifier.padding(horizontal = 16.dp),
                )
                group.settings.forEach { setting ->
                    if (setting.switches.isNotEmpty()) {
                        SwitchesRow(setting, revision, colors, isStoryChoiceOn, onStoryChoice)
                    } else {
                        SettingRow(appearance, setting, revision, colors)
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingTitle(
    text: String,
    colors: ReaderSheetPalette.Colors,
) {
    Text(text = text, color = colors.textPrimary, fontSize = 15.sp, fontWeight = FontWeight.Medium)
}

@Composable
private fun SettingRow(
    appearance: ReaderAppearance,
    setting: ReaderAppearanceSetting,
    revision: Int,
    colors: ReaderSheetPalette.Colors,
) {
    val value = remember(setting.key, revision) { appearance.value(setting.key) }
    if (setting.isToggle) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.weight(1f)) { SettingTitle(stringResource(setting.title), colors) }
            Switch(
                checked = value != "off",
                onCheckedChange = { appearance.set(setting.key, if (it) "on" else "off") },
                colors = SwitchDefaults.colors(checkedTrackColor = SELECTED, checkedThumbColor = Color.White),
                modifier = Modifier.testTag("appearance-${setting.key}"),
            )
        }
    } else {
        Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Box(Modifier.padding(horizontal = 16.dp)) { SettingTitle(stringResource(setting.title), colors) }
            ChipRow {
                setting.options.forEach { option ->
                    val title = option.label ?: stringResource(option.title)
                    Chip(title, option.value == value, colors, "appearance-${setting.key}-${option.value}") {
                        appearance.set(setting.key, option.value)
                    }
                }
            }
        }
    }
}

/**
 * A setting whose chips are each on or off on their own: the story's buttons and the services it can be sent
 * to. They are account preferences (ListenPreferences.kt), so no preset changes them and they wrap onto as many
 * lines as they need instead of scrolling sideways.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SwitchesRow(
    setting: ReaderAppearanceSetting,
    revision: Int,
    colors: ReaderSheetPalette.Colors,
    isOn: (String) -> Boolean,
    onChange: (String, Boolean) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
        Box(Modifier.padding(horizontal = 16.dp)) { SettingTitle(stringResource(setting.title), colors) }
        FlowRow(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            setting.switches.forEach { item ->
                val on = remember(item.prefKey, revision) { isOn(item.prefKey) }
                val title = item.label ?: stringResource(item.title)
                Chip(title, on, colors, "appearance-${item.prefKey}", role = Role.Switch) { onChange(item.prefKey, !on) }
            }
        }
    }
}

/** A row of chips that scrolls sideways when the choices are wider than the screen. */
@Composable
private fun ChipRow(content: @Composable () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        content()
    }
}

@Composable
private fun Chip(
    title: String,
    isSelected: Boolean,
    colors: ReaderSheetPalette.Colors,
    tag: String,
    role: Role = Role.RadioButton,
    onClick: () -> Unit,
) {
    Surface(
        color = if (isSelected) SELECTED else colors.cardBackground,
        shape = RoundedCornerShape(8.dp),
        border = if (isSelected) null else BorderStroke(1.dp, colors.border),
        modifier =
            Modifier
                .clip(RoundedCornerShape(8.dp))
                .clickable(role = role, onClick = onClick)
                .semantics { selected = isSelected }
                .testTag(tag),
    ) {
        Text(
            text = title,
            color = if (isSelected) Color.White else colors.textPrimary,
            fontSize = 14.sp,
            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
        )
    }
    Spacer(Modifier.width(0.dp))
}
