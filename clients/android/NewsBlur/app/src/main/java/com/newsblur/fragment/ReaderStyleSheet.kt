package com.newsblur.fragment

import android.app.Dialog
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.bundleOf
import androidx.fragment.app.FragmentManager
import com.google.android.material.bottomsheet.BottomSheetBehavior
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.activity.ItemsList
import com.newsblur.activity.Reading
import com.newsblur.design.NewsBlurTheme
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightCloseButton
import com.newsblur.design.WindowLightSheetHandle
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.toVariant
import com.newsblur.preference.ListenPreferences
import com.newsblur.preference.PrefsRepo
import com.newsblur.preference.ViewSettingsSync
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.ReaderAppearancePreset
import com.newsblur.util.ReaderAppearanceScope
import com.newsblur.util.ReaderAppearanceSetting
import com.newsblur.util.ReaderStyleVariant
import com.newsblur.util.StoryButtonLayout
import com.newsblur.util.StoryListStyle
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

    // ReaderStyleSheet.kt syncs per-feed/folder layout and style overrides to /profile/{set,clear}_view_setting.
    @Inject
    lateinit var viewSettingsSync: ViewSettingsSync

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
        val metrics = resources.displayMetrics
        val halfHeight = (metrics.heightPixels * SHEET_HEIGHT_FRACTION).toInt()
        val minPeekPx = (SHEET_MIN_PEEK_DP * metrics.density).toInt()
        val peekPx = maxOf(minPeekPx, (metrics.heightPixels * SHEET_PEEK_FRACTION).toInt()).coerceAtMost(maxOf(1, halfHeight - 1))
        dialog.findViewById<View>(com.google.android.material.R.id.design_bottom_sheet)?.let { sheet ->
            sheet.layoutParams = sheet.layoutParams.apply { height = ViewGroup.LayoutParams.MATCH_PARENT }
        }
        // ReaderStyleSheet.kt: allow 25% peek, 55% default half-sheet, and full-height expansion so the reader
        // can slide the sheet down to inspect story titles above it without dismissing.
        dialog.behavior.maxWidth = (SHEET_MAX_WIDTH_DP * metrics.density).toInt()
        dialog.behavior.isFitToContents = false
        dialog.behavior.halfExpandedRatio = SHEET_HEIGHT_FRACTION
        dialog.behavior.peekHeight = peekPx
        dialog.behavior.skipCollapsed = false
        dialog.behavior.isHideable = true
        dialog.behavior.state = BottomSheetBehavior.STATE_HALF_EXPANDED
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val colors = ReaderSheetPalette.colors(prefsRepo.getResolvedTheme(requireContext()))
        val appearance = ReaderAppearance(requireContext(), viewSettingsSync)
        val startArea =
            ReaderAppearanceArea.entries.getOrElse(arguments?.getInt(ARG_AREA) ?: 0) { ReaderAppearanceArea.TITLES }
        val hostItemsList = activity as? ItemsList
        val reader = activity as? Reading
        val feedSet = hostItemsList?.feedSet ?: reader?.fs
        val singleFeed = feedSet?.isSingleNormal
        val hasWidget = WidgetUtils.hasActiveAppWidgets(requireContext())
        val initialTitlesArea =
            when {
                startArea.isStoryTitlesMode -> startArea
                hostItemsList != null -> hostItemsList.activeStoryTitlesArea()
                feedSet != null -> ReaderAppearanceArea.forStoryListStyle(prefsRepo.getStoryListStyle(feedSet))
                else -> ReaderAppearanceArea.TITLES
            }
        return ComposeView(requireContext()).apply {
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                NewsBlurTheme(variant = prefsRepo.getSelectedTheme().toVariant(), dynamic = false) {
                    ReaderStyleScreen(
                        appearance = appearance,
                        startArea = startArea,
                        initialTitlesArea = initialTitlesArea,
                        singleFeed = singleFeed,
                        hasActiveFeedSet = feedSet != null,
                        hasWidget = hasWidget,
                        colors = colors,
                        hasLayoutOverride = { feedSet != null && prefsRepo.hasStoryListStyleOverride(feedSet) },
                        defaultStoryListStyle = { prefsRepo.getDefaultStoryListStyle() },
                        onSelectStoryView = { chosenStyle ->
                            // ReaderStyleSheet.kt updates the live feed/folder behind the half-height sheet.
                            if (hostItemsList != null) {
                                hostItemsList.applyStoryListStyle(chosenStyle)
                            } else if (feedSet != null) {
                                val canonical = chosenStyle.canonical()
                                prefsRepo.updateStoryListStyle(feedSet, canonical)
                                viewSettingsSync.saveLayoutOverride(feedSet, canonical)
                                reader?.let { ItemsList.peekReadingLaunchParent(it.taskId)?.refreshStoryListStyleFromPrefs() }
                            }
                        },
                        onClearLayoutOverride = {
                            if (hostItemsList != null) {
                                hostItemsList.clearStoryListStyleOverride()
                            } else if (feedSet != null) {
                                prefsRepo.clearStoryListStyleOverride(feedSet)
                                viewSettingsSync.clearLayoutOverride(feedSet)
                                reader?.let { ItemsList.peekReadingLaunchParent(it.taskId)?.refreshStoryListStyleFromPrefs() }
                                prefsRepo.getStoryListStyle(feedSet)
                            } else {
                                prefsRepo.getDefaultStoryListStyle()
                            }
                        },
                        onMakeDefaultLayout = { currentStyle ->
                            if (hostItemsList != null) {
                                hostItemsList.makeCurrentStoryListStyleDefault(currentStyle)
                            } else {
                                prefsRepo.setDefaultStoryListStyle(currentStyle.canonical())
                                if (feedSet != null) {
                                    prefsRepo.clearStoryListStyleOverride(feedSet)
                                    viewSettingsSync.clearLayoutOverride(feedSet)
                                }
                            }
                        },
                        isStoryChoiceOn = listenPreferences::isStoryChoiceOn,
                        hasStoryActions = {
                            StoryButtonLayout.hasActions(
                                prefsRepo.getMarkStoryReadBehavior(),
                                feedSet,
                                reader?.currentStoryFeedId,
                                listenPreferences::isStoryChoiceOn,
                            )
                        },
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
        private const val SHEET_PEEK_FRACTION = 0.25f
        private const val SHEET_MIN_PEEK_DP = 150
        private const val SHEET_HEIGHT_FRACTION = 0.55f
        private const val SHEET_MAX_WIDTH_DP = 500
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

// ReaderStyleSheet.kt: the measures of the web's style menu (media/css/reader/appearance_popover.css), a little
// larger where a finger has to land on them.
private val PILL_HEIGHT = 32.dp
private val PILL_GAP = 4.dp
private val ROW_GAP = 6.dp
private val SIDE_PADDING = 14.dp
private val PILL_SHAPE = RoundedCornerShape(8.dp)

/** ReaderStyleSheet.kt rounds a sharing service's brand image as the web does (.NB-appearance-switch-icon). */
private val BRAND_ICON_SHAPE = RoundedCornerShape(3.dp)

/** One row of the screen: a Show chip row, an evenly-weighted spectrum track, choices, toggles, or switches. */
private sealed interface StyleRow {
    data class ShowRow(val setting: ReaderAppearanceSetting) : StyleRow

    data class Spectrum(val setting: ReaderAppearanceSetting) : StyleRow

    data class Choices(val setting: ReaderAppearanceSetting) : StyleRow

    data class Toggles(val settings: List<ReaderAppearanceSetting>) : StyleRow

    data class Switches(val setting: ReaderAppearanceSetting) : StyleRow
}

/** The group's settings as rows. */
private fun styleRows(settings: List<ReaderAppearanceSetting>): List<StyleRow> {
    val rows = mutableListOf<StyleRow>()
    settings.forEach { setting ->
        val last = rows.lastOrNull()
        when {
            setting.switches.isNotEmpty() -> rows.add(StyleRow.Switches(setting))
            setting.isShowRow -> rows.add(StyleRow.ShowRow(setting))
            setting.isSpectrum -> rows.add(StyleRow.Spectrum(setting))
            setting.isToggle && last is StyleRow.Toggles -> rows[rows.lastIndex] = StyleRow.Toggles(last.settings + setting)
            setting.isToggle -> rows.add(StyleRow.Toggles(listOf(setting)))
            else -> rows.add(StyleRow.Choices(setting))
        }
    }
    return rows
}

@Composable
private fun ReaderStyleScreen(
    appearance: ReaderAppearance,
    startArea: ReaderAppearanceArea,
    initialTitlesArea: ReaderAppearanceArea,
    singleFeed: Boolean?,
    hasActiveFeedSet: Boolean,
    hasWidget: Boolean,
    colors: ReaderSheetPalette.Colors,
    hasLayoutOverride: () -> Boolean,
    defaultStoryListStyle: () -> StoryListStyle,
    onSelectStoryView: (StoryListStyle) -> Unit,
    onClearLayoutOverride: () -> StoryListStyle,
    onMakeDefaultLayout: (StoryListStyle) -> Unit,
    isStoryChoiceOn: (String) -> Boolean,
    hasStoryActions: () -> Boolean,
    onStoryChoice: (String, Boolean) -> Unit,
    onDone: () -> Unit,
) {
    var area by remember { mutableStateOf(startArea) }
    var lastTitlesArea by remember { mutableStateOf(initialTitlesArea) }
    val widthDp = LocalConfiguration.current.screenWidthDp
    // Reading the revision redraws every pill after a choice, preset, or active scope changes.
    var revision by remember { mutableIntStateOf(0) }
    var viewScopeRevision by remember { mutableIntStateOf(0) }
    DisposableEffect(Unit) {
        val listener = ReaderAppearance.Listener { revision++ }
        ReaderAppearance.addListener(listener)
        onDispose { ReaderAppearance.removeListener(listener) }
    }
    val scope = remember(revision) { ReaderAppearance.activeScope }

    val sheetShape =
        RoundedCornerShape(
            topStart = WindowLightSheetMetrics.topCornerRadius,
            topEnd = WindowLightSheetMetrics.topCornerRadius,
        )
    val closeOverhang = (WindowLightSheetMetrics.minTapSize - WindowLightSheetMetrics.closeCircleSize) / 2
    val headerEndPadding = (SIDE_PADDING - closeOverhang).coerceAtLeast(0.dp)

    BoxWithConstraints(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(sheetShape)
                .background(colors.background)
                .navigationBarsPadding(),
    ) {
        // ReaderStyleSheet.kt: a phone has no room for the area's name beside its tabs, and the selected tab
        // already says it. Its label column is narrower too, so five choices still fit on one line.
        val isWide = maxWidth >= 480.dp
        val labelWidth = if (isWide) 116.dp else 100.dp
        Column(modifier = Modifier.fillMaxWidth()) {
            WindowLightSheetHandle(colors)
            Row(
                modifier = Modifier.fillMaxWidth().padding(start = SIDE_PADDING, end = headerEndPadding, bottom = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (isWide) {
                    Text(
                        text = stringResource(area.title),
                        color = colors.textPrimary,
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = (-0.3).sp,
                        maxLines = 1,
                        modifier = Modifier.weight(1f),
                    )
                }
                val onTabSelect: (ReaderAppearanceArea) -> Unit = { tab ->
                    area = if (tab == ReaderAppearanceArea.TITLES) lastTitlesArea else tab
                }
                if (isWide) {
                    AreaTabs(area, colors, onTabSelect)
                } else {
                    Box(Modifier.weight(1f)) { AreaTabs(area, colors, onTabSelect) }
                }
                Spacer(Modifier.width(4.dp))
                WindowLightCloseButton(
                    colors = colors,
                    onClick = onDone,
                )
            }

            // ReaderStyleSheet.kt keeps the per-feed/folder View switcher sticky above Presets inside Story titles.
            if (area.isStoryTitlesMode) {
                val showViewScopeRow = scope != null && hasActiveFeedSet
                val layoutOverridden = remember(viewScopeRevision, revision) { hasLayoutOverride() }
                val defaultLayout = remember(viewScopeRevision, revision) { defaultStoryListStyle() }
                StoryViewModeBar(
                    activeArea = area,
                    labelWidth = if (isWide) labelWidth else null,
                    bottomPadding = if (showViewScopeRow) 3.dp else 6.dp,
                    colors = colors,
                    onSelect = { nextArea ->
                        area = nextArea
                        lastTitlesArea = nextArea
                        onSelectStoryView(nextArea.toStoryListStyle())
                        viewScopeRevision++
                    },
                )
                if (showViewScopeRow && scope != null) {
                    StoryViewScopeRow(
                        scope = scope,
                        hasLayoutOverride = layoutOverridden,
                        defaultStoryListStyle = defaultLayout,
                        colors = colors,
                        onClearOverride = {
                            val revertedStyle = onClearLayoutOverride()
                            val nextArea = ReaderAppearanceArea.forStoryListStyle(revertedStyle)
                            area = nextArea
                            lastTitlesArea = nextArea
                            viewScopeRevision++
                        },
                        onMakeDefault = {
                            onMakeDefaultLayout(area.toStoryListStyle())
                            viewScopeRevision++
                        },
                    )
                }
                Box(
                    Modifier
                        .padding(horizontal = SIDE_PADDING)
                        .fillMaxWidth()
                        .height(1.dp)
                        .background(colors.rule),
                )
            }

            // Each area starts at its Styles section, not wherever the last one was scrolled to.
            val scroll = rememberScrollState()
            LaunchedEffect(area) { scroll.scrollTo(0) }
            Column(modifier = Modifier.fillMaxWidth().verticalScroll(scroll).padding(top = 4.dp, bottom = 12.dp)) {
                val activeStyle = remember(area, revision) { appearance.currentStyle(area) }
                val activeVariant = remember(area, revision) { appearance.currentVariant(area) }
                val isModified = remember(area, revision) { appearance.isModified(area) }
                val hasStyleOverride = remember(area, revision) { appearance.hasStyleOverride(area) }
                val activeStyleTitle = stringResource(activeStyle.title)
                val resetContentDesc = stringResource(R.string.reader_style_reset_to, activeStyleTitle)

                // ReaderStyleSheet.kt: clean fixed-height STYLES row with compact Reset (when modified) and Variant B inline scope pill.
                Row(
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .height(28.dp)
                            .padding(horizontal = SIDE_PADDING),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    GroupTitle(stringResource(R.string.reader_style_styles), colors)
                    if (isModified) {
                        Spacer(Modifier.width(7.dp))
                        Row(
                            modifier =
                                Modifier
                                    .clip(RoundedCornerShape(6.dp))
                                    .background(colors.resetBackground)
                                    .border(0.75.dp, colors.resetBorder, RoundedCornerShape(6.dp))
                                    .clickable(role = Role.Button) {
                                        appearance.resetStyle(area)
                                    }.semantics { contentDescription = resetContentDesc }
                                    .testTag("appearance-reset")
                                    .padding(horizontal = 7.dp, vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "↺ " + stringResource(R.string.reader_style_reset),
                                color = colors.textPrimary,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 1,
                            )
                        }
                    }
                    Spacer(Modifier.weight(1f))
                    if (area != ReaderAppearanceArea.FEEDS && scope != null) {
                        StyleScopePill(
                            area = area,
                            scope = scope,
                            hasStyleOverride = hasStyleOverride,
                            colors = colors,
                            onSelectGlobal = {
                                if (hasStyleOverride) {
                                    appearance.clearStyleOverrideForActiveFeed(area)
                                }
                            },
                            onSelectLocal = {
                                if (!hasStyleOverride) {
                                    appearance.pinCurrentStyleToActiveFeed(area)
                                }
                            },
                        )
                    }
                }
                Spacer(Modifier.height(4.dp))
                Column(verticalArrangement = Arrangement.spacedBy(ROW_GAP)) {
                    ReaderAppearance.presetFamilies(area).forEachIndexed { index, family ->
                        if (index > 0) {
                            Box(
                                Modifier
                                    .padding(horizontal = SIDE_PADDING)
                                    .fillMaxWidth()
                                    .height(1.dp)
                                    .background(colors.rule.copy(alpha = colors.rule.alpha * 0.6f)),
                            )
                        }
                        StyleRowLayout(
                            labelWidth = labelWidth,
                            label = {
                                RowLabel(ReaderStyleIcons.preset, family.label ?: stringResource(family.title), colors, isQuiet = true)
                            },
                        ) {
                            ReaderAppearance.presets(area, family.name).forEach { style ->
                                StylePill(
                                    appearance = appearance,
                                    area = area,
                                    style = style,
                                    isSelected = style.name == activeStyle.name,
                                    colors = colors,
                                )
                            }
                        }
                    }
                }

                // ReaderStyleSheet.kt: 1-line Per-Style Variant bar directly under Styles (never marks modified).
                if (activeStyle.variants.size > 1) {
                    VariantBar(
                        variants = activeStyle.variants,
                        activeVariantId = activeVariant.id,
                        colors = colors,
                        onSelect = { variantId -> appearance.applyVariant(variantId, area) },
                    )
                }

                val groups =
                    remember(area, revision, singleFeed, widthDp, hasWidget) {
                        appearance.groups(
                            area,
                            singleFeed,
                            widthDp,
                            hasWidget,
                            hasStoryActions = area != ReaderAppearanceArea.DETAIL || hasStoryActions(),
                        )
                    }
                groups.forEach { group ->
                    Box(
                        Modifier
                            .padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 10.dp)
                            .fillMaxWidth()
                            .height(1.dp)
                            .background(colors.rule),
                    )
                    GroupTitle(
                        stringResource(group.title),
                        colors,
                        Modifier.padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 9.dp, bottom = 5.dp),
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(ROW_GAP)) {
                        styleRows(group.settings).forEach { row ->
                            when (row) {
                                is StyleRow.ShowRow -> ShowChipsRow(appearance, row.setting, revision, labelWidth, colors)
                                is StyleRow.Spectrum -> SpectrumRow(appearance, row.setting, revision, labelWidth, colors)
                                is StyleRow.Choices -> ChoicesRow(appearance, row.setting, revision, labelWidth, colors)
                                is StyleRow.Toggles -> TogglesRow(appearance, row.settings, revision, labelWidth, colors)
                                is StyleRow.Switches ->
                                    SwitchesRow(row.setting, revision, labelWidth, colors, isStoryChoiceOn, onStoryChoice)
                            }
                        }
                    }
                }
            }
        }
    }
}

/** A group's name in small spaced capitals: Byline, Tags, or the Presets heading over the families. */
@Composable
private fun GroupTitle(
    title: String,
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
) {
    Text(
        text = title.uppercase(),
        color = colors.textSecondary,
        fontSize = 11.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = 1.sp,
        modifier = modifier,
    )
}

/** One Style pill, always sticky while active. */
@Composable
private fun StylePill(
    appearance: ReaderAppearance,
    area: ReaderAppearanceArea,
    style: ReaderAppearancePreset,
    isSelected: Boolean,
    colors: ReaderSheetPalette.Colors,
) {
    val ink = if (isSelected) colors.onChipSelected else colors.textPrimary
    Row(
        modifier =
            Modifier
                .clip(PILL_SHAPE)
                .background(if (isSelected) colors.chipSelected else colors.chip)
                .clickable(role = Role.RadioButton) { appearance.applyStyle(style.name, area) }
                .semantics { selected = isSelected }
                .testTag("appearance-preset-${style.name}")
                .height(PILL_HEIGHT)
                .widthIn(min = PILL_HEIGHT)
                .padding(horizontal = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
    ) {
        Text(
            text = stringResource(style.title),
            color = ink,
            fontSize = 13.sp,
            fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
        )
    }
}

/** 1-line Per-Style Variant bar directly below Styles (tailored flavors, never triggers Modified). */
@Composable
private fun VariantBar(
    variants: List<ReaderStyleVariant>,
    activeVariantId: String,
    colors: ReaderSheetPalette.Colors,
    onSelect: (String) -> Unit,
) {
    Row(
        modifier =
            Modifier
                .padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 8.dp)
                .fillMaxWidth()
                .clip(RoundedCornerShape(10.dp))
                .background(colors.variantBarBackground)
                .border(0.75.dp, colors.rule, RoundedCornerShape(10.dp))
                .padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = stringResource(R.string.reader_style_variant).uppercase(),
            color = colors.textSecondary,
            fontSize = 10.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 0.8.sp,
            maxLines = 1,
            modifier = Modifier.padding(end = 8.dp),
        )
        Row(
            modifier = Modifier.weight(1f).horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(5.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            variants.forEach { variant ->
                val isSelected = variant.id == activeVariantId
                Row(
                    modifier =
                        Modifier
                            .clip(RoundedCornerShape(7.dp))
                            .background(if (isSelected) colors.chipSelected else colors.chip)
                            .clickable(role = Role.RadioButton) { onSelect(variant.id) }
                            .semantics { selected = isSelected }
                            .testTag("appearance-variant-${variant.id}")
                            .height(26.dp)
                            .padding(horizontal = 9.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.Center,
                ) {
                    Text(
                        text = variant.title,
                        color = if (isSelected) colors.onChipSelected else colors.textPrimary,
                        fontSize = 12.sp,
                        fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Medium,
                        maxLines = 1,
                    )
                }
            }
        }
    }
}

/** Streamlined single-row Show chip toggles (dimmed with strikethrough when off). */
@Composable
private fun ShowChipsRow(
    appearance: ReaderAppearance,
    setting: ReaderAppearanceSetting,
    revision: Int,
    labelWidth: Dp,
    colors: ReaderSheetPalette.Colors,
) {
    StyleRowLayout(
        labelWidth = labelWidth,
        label = { RowLabel(ReaderStyleIcons.show, stringResource(setting.title), colors) },
    ) {
        setting.options.forEach { option ->
            val on = remember(option.value, revision) { appearance.value(option.value) == option.onValue }
            val ink = if (on) colors.onChipSelected else colors.textSecondary
            val iconRes = ReaderStyleIcons.toggle(option.value)
            Row(
                modifier =
                    Modifier
                        .clip(PILL_SHAPE)
                        .background(if (on) colors.chipSelected else colors.chip)
                        .toggleable(value = on, role = Role.Switch) {
                            appearance.set(option.value, if (on) option.offValue else option.onValue)
                        }
                        .testTag("appearance-${option.value}")
                        .height(PILL_HEIGHT)
                        .padding(horizontal = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                if (iconRes != 0) {
                    Icon(
                        painter = painterResource(iconRes),
                        contentDescription = null,
                        tint = ink.copy(alpha = if (on) 0.9f else 0.65f),
                        modifier = Modifier.size(14.dp),
                    )
                }
                Text(
                    text = option.label ?: stringResource(option.title),
                    color = ink,
                    fontSize = 12.5.sp,
                    fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                    textDecoration = if (on) TextDecoration.None else TextDecoration.LineThrough,
                    maxLines = 1,
                    modifier = Modifier.padding(start = if (iconRes != 0) 4.dp else 0.dp),
                )
            }
        }
    }
}

/** Evenly-weighted segmented spectrum track (`Hide` leftmost muted, active style's default marked by bottom dot). */
@Composable
private fun SpectrumRow(
    appearance: ReaderAppearance,
    setting: ReaderAppearanceSetting,
    revision: Int,
    labelWidth: Dp,
    colors: ReaderSheetPalette.Colors,
) {
    val selectedVal =
        remember(setting, revision) {
            val raw = if (setting.isVirtual) appearance.virtualValue(setting.key) else appearance.value(setting.key)
            setting.selectedValue(raw)
        }
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = SIDE_PADDING),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(modifier = Modifier.width(labelWidth).padding(end = 6.dp)) {
            RowLabel(ReaderStyleIcons.setting(setting.key), stringResource(setting.title), colors)
        }
        Row(
            modifier =
                Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(9.dp))
                    .background(colors.spectrumTrack)
                    .padding(2.dp),
            horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            setting.options.forEach { option ->
                val isSelected = option.value == selectedVal
                val isDefault = option.value == setting.defaultOptionValue
                val title = option.label ?: stringResource(option.title)
                val ink =
                    when {
                        isSelected -> colors.onChipSelected
                        option.isHide -> colors.textSecondary
                        else -> colors.textPrimary
                    }
                val dotColor = if (isSelected) colors.onChipSelected.copy(alpha = 0.75f) else colors.spectrumDefaultDot
                val segWeight =
                    if (setting.options.size >= 5 && title.length > 6) {
                        1f + (title.length - 6) * 0.14f
                    } else {
                        1f
                    }
                Box(
                    modifier =
                        Modifier
                            .weight(segWeight)
                            .clip(RoundedCornerShape(7.dp))
                            .background(if (isSelected) colors.chipSelected else Color.Transparent)
                            .clickable(role = Role.RadioButton) { appearance.set(setting.key, option.value) }
                            .semantics { selected = isSelected }
                            .testTag("appearance-${setting.key}-${option.value}")
                            .height(30.dp)
                            .padding(horizontal = 2.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = title,
                        color = ink,
                        fontSize =
                            SIZE_PILL_FONT_SIZES[title]
                                ?: if (setting.options.size >= 5) 10.5.sp else 11.5.sp,
                        fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Medium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(bottom = if (isDefault) 3.dp else 0.dp),
                    )
                    if (isDefault) {
                        Box(
                            Modifier
                                .align(Alignment.BottomCenter)
                                .padding(bottom = 2.5.dp)
                                .size(3.dp)
                                .clip(CircleShape)
                                .background(dotColor),
                        )
                    }
                }
            }
        }
    }
}

/**
 * The three areas as one track with the open one raised on it, each with its glyph. The track is as wide as
 * its words, and scrolls sideways in a language whose words are wider than the phone.
 */
@Composable
private fun AreaTabs(
    area: ReaderAppearanceArea,
    colors: ReaderSheetPalette.Colors,
    onSelect: (ReaderAppearanceArea) -> Unit,
) {
    Row(modifier = Modifier.clip(RoundedCornerShape(9.dp)).background(colors.chip).horizontalScroll(rememberScrollState()).padding(2.dp)) {
        ReaderAppearanceArea.topTabs.forEach { tab ->
            val isSelected = tab == area || (tab == ReaderAppearanceArea.TITLES && area.isStoryTitlesMode)
            val ink = if (isSelected) colors.textPrimary else colors.textSecondary
            Row(
                modifier =
                    Modifier
                        .clip(RoundedCornerShape(7.dp))
                        .background(if (isSelected) colors.cardBackground else Color.Transparent)
                        .clickable(role = Role.Tab) { onSelect(tab) }
                        .semantics { selected = isSelected }
                        .testTag("appearance-area-${tab.name.lowercase()}")
                        .height(30.dp)
                        .padding(horizontal = 9.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                Icon(
                    painter = painterResource(ReaderStyleIcons.area(tab)),
                    contentDescription = null,
                    tint = ink,
                    modifier = Modifier.size(13.dp),
                )
                Text(
                    text = stringResource(tab.title),
                    color = ink,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(start = 5.dp),
                )
            }
        }
    }
}

/**
 * ReaderStyleSheet.kt: sticky per-feed/folder View switcher pinned above Presets whenever the
 * Story titles tab is active. Switches the live view behind the sheet and swaps between independent
 * List (st_*), Magazine (sm_*), and Grid (sg_*) presets.
 */
@Composable
private fun StoryViewModeBar(
    activeArea: ReaderAppearanceArea,
    labelWidth: Dp?,
    bottomPadding: Dp = 6.dp,
    colors: ReaderSheetPalette.Colors,
    onSelect: (ReaderAppearanceArea) -> Unit,
) {
    val modes =
        listOf(
            Triple(ReaderAppearanceArea.TITLES, R.string.list_style_list, R.drawable.ic_reader_style_list_stacked),
            Triple(ReaderAppearanceArea.MAGAZINE, R.string.list_style_magazine, R.drawable.ic_magazine),
            Triple(ReaderAppearanceArea.GRID, R.string.list_style_grid, R.drawable.ic_discover_view_grid),
        )
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 6.dp, bottom = bottomPadding),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val labelModifier =
            if (labelWidth != null) {
                Modifier.width(labelWidth).padding(end = 6.dp)
            } else {
                Modifier.padding(end = 10.dp)
            }
        Box(modifier = labelModifier) {
            RowLabel(ReaderStyleIcons.area(activeArea), stringResource(R.string.reader_style_view), colors)
        }
        Row(
            modifier =
                Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(9.dp))
                    .background(colors.chip)
                    .padding(2.dp),
            horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            modes.forEach { (modeArea, labelRes, iconRes) ->
                val isSelected = activeArea == modeArea
                val ink = if (isSelected) colors.textPrimary else colors.textSecondary
                Row(
                    modifier =
                        Modifier
                            .weight(if (modeArea == ReaderAppearanceArea.MAGAZINE) 1.28f else 0.86f)
                            .clip(RoundedCornerShape(7.dp))
                            .background(if (isSelected) colors.cardBackground else Color.Transparent)
                            .clickable(role = Role.RadioButton) { onSelect(modeArea) }
                            .semantics { selected = isSelected }
                            .testTag("appearance-view-${modeArea.toStoryListStyle().parameterValue}")
                            .height(30.dp)
                            .padding(horizontal = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.Center,
                ) {
                    Icon(
                        painter = painterResource(iconRes),
                        contentDescription = null,
                        tint = ink,
                        modifier = Modifier.size(12.5.dp),
                    )
                    Text(
                        text = stringResource(labelRes),
                        color = ink,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(start = 3.5.dp),
                    )
                }
            }
        }
    }
}

/**
 * ReaderStyleSheet.kt: Variant B per-feed/folder View scope row pinned below StoryViewModeBar.
 * Shows "Saved for <Name>  ×" + "Make default" when overridden, or "Using default (<Layout>) · per <kind>" otherwise.
 */
@Composable
private fun StoryViewScopeRow(
    scope: ReaderAppearanceScope,
    hasLayoutOverride: Boolean,
    defaultStoryListStyle: StoryListStyle,
    colors: ReaderSheetPalette.Colors,
    onClearOverride: () -> Unit,
    onMakeDefault: () -> Unit,
) {
    if (hasLayoutOverride) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 1.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(
                modifier =
                    Modifier
                        .weight(1f, fill = false)
                        .padding(end = 8.dp)
                        .clip(RoundedCornerShape(7.dp))
                        .background(colors.scopeBadgeBackground)
                        .border(0.75.dp, colors.scopeBadgeBorder, RoundedCornerShape(7.dp))
                        .clickable(role = Role.Button, onClick = onClearOverride)
                        .testTag("appearance-view-scope-clear")
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = stringResource(R.string.reader_style_saved_for, scope.name),
                    color = colors.scopeBadgeForeground,
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                Text(
                    text = "  ×",
                    color = colors.scopeBadgeForeground.copy(alpha = 0.85f),
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                )
            }
            Text(
                text = stringResource(R.string.reader_style_make_default),
                color = colors.action,
                fontSize = 11.5.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                modifier =
                    Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable(role = Role.Button, onClick = onMakeDefault)
                        .testTag("appearance-view-make-default")
                        .padding(horizontal = 6.dp, vertical = 3.dp),
            )
        }
    } else {
        val defaultLabel =
            when (defaultStoryListStyle.canonical()) {
                StoryListStyle.MAGAZINE -> stringResource(R.string.list_style_magazine)
                StoryListStyle.GRID -> stringResource(R.string.list_style_grid)
                else -> stringResource(R.string.list_style_list)
            }
        val kindLabel =
            when (scope.kind) {
                ReaderAppearanceScope.KIND_FOLDER -> stringResource(R.string.reader_style_scope_kind_folder)
                ReaderAppearanceScope.KIND_VIEW -> stringResource(R.string.reader_style_scope_kind_view)
                else -> stringResource(R.string.reader_style_scope_kind_feed)
            }
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(start = SIDE_PADDING, end = SIDE_PADDING, top = 1.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.reader_style_using_default, defaultLabel, kindLabel),
                color = colors.textSecondary,
                fontSize = 11.5.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.testTag("appearance-view-scope-default"),
            )
        }
    }
}

/**
 * ReaderStyleSheet.kt: Variant B inline 2-segment recessed scope pill on the right side of the STYLES header row.
 * Toggles between the global style (All List / All Magazine / All Grid / All Stories) and "Just <Name>".
 */
@Composable
private fun StyleScopePill(
    area: ReaderAppearanceArea,
    scope: ReaderAppearanceScope,
    hasStyleOverride: Boolean,
    colors: ReaderSheetPalette.Colors,
    onSelectGlobal: () -> Unit,
    onSelectLocal: () -> Unit,
) {
    val globalLabel =
        when (area) {
            ReaderAppearanceArea.MAGAZINE -> stringResource(R.string.reader_style_scope_all_magazine)
            ReaderAppearanceArea.GRID -> stringResource(R.string.reader_style_scope_all_grid)
            ReaderAppearanceArea.DETAIL -> stringResource(R.string.reader_style_scope_all_stories)
            else -> stringResource(R.string.reader_style_scope_all_list)
        }
    val localLabel = stringResource(R.string.reader_style_scope_just, scope.name)
    Row(
        modifier =
            Modifier
                .clip(RoundedCornerShape(8.dp))
                .background(colors.spectrumTrack)
                .padding(2.dp),
        horizontalArrangement = Arrangement.spacedBy(2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val globalSelected = !hasStyleOverride
        Box(
            modifier =
                Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .background(if (globalSelected) colors.scopeNeutralActive else Color.Transparent)
                    .clickable(role = Role.RadioButton, onClick = onSelectGlobal)
                    .semantics { selected = globalSelected }
                    .testTag("appearance-scope-global")
                    .height(22.dp)
                    .padding(horizontal = 7.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = globalLabel,
                color = if (globalSelected) colors.textPrimary else colors.textSecondary,
                fontSize = 11.sp,
                fontWeight = if (globalSelected) FontWeight.SemiBold else FontWeight.Medium,
                maxLines = 1,
            )
        }
        Box(
            modifier =
                Modifier
                    .widthIn(max = 120.dp)
                    .clip(RoundedCornerShape(6.dp))
                    .background(if (hasStyleOverride) colors.chipSelected else Color.Transparent)
                    .clickable(role = Role.RadioButton, onClick = onSelectLocal)
                    .semantics { selected = hasStyleOverride }
                    .testTag("appearance-scope-local")
                    .height(22.dp)
                    .padding(horizontal = 7.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = localLabel,
                color = if (hasStyleOverride) colors.onChipSelected else colors.textSecondary,
                fontSize = 11.sp,
                fontWeight = if (hasStyleOverride) FontWeight.SemiBold else FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/**
 * One row of the screen: the label column at a fixed width, then the pills beside it on the same line. Pills
 * that do not fit flow onto further lines under the first, still to the right of the label column, so nothing
 * is cut off or scrolled out of sight on a narrow phone.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StyleRowLayout(
    labelWidth: Dp,
    label: @Composable () -> Unit,
    pills: @Composable () -> Unit,
) {
    Row(modifier = Modifier.fillMaxWidth().padding(horizontal = SIDE_PADDING), verticalAlignment = Alignment.Top) {
        Column(modifier = Modifier.width(labelWidth).padding(end = 6.dp)) { label() }
        FlowRow(
            modifier = Modifier.weight(1f),
            horizontalArrangement = Arrangement.spacedBy(PILL_GAP),
            verticalArrangement = Arrangement.spacedBy(PILL_GAP),
        ) {
            pills()
        }
    }
}

/** A row's gray glyph and bold name, as tall as a pill so the two share a center line. [isQuiet] names it in gray. */
@Composable
private fun RowLabel(
    @DrawableRes icon: Int,
    text: String?,
    colors: ReaderSheetPalette.Colors,
    isQuiet: Boolean = false,
) {
    Row(modifier = Modifier.heightIn(min = PILL_HEIGHT), verticalAlignment = Alignment.CenterVertically) {
        if (icon != 0) {
            Icon(painter = painterResource(icon), contentDescription = null, tint = colors.textSecondary, modifier = Modifier.size(15.dp))
        } else {
            Spacer(Modifier.width(15.dp))
        }
        if (text != null) {
            Text(
                text = text,
                // A family of presets is named more quietly than a setting, as on the web.
                color = if (isQuiet) colors.textSecondary else colors.textPrimary,
                fontSize = 13.sp,
                lineHeight = 15.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(start = 5.dp),
            )
        }
    }
}

@Composable
private fun ChoicesRow(
    appearance: ReaderAppearance,
    setting: ReaderAppearanceSetting,
    revision: Int,
    labelWidth: Dp,
    colors: ReaderSheetPalette.Colors,
) {
    val value = remember(setting, revision) { setting.selectedValue(appearance.value(setting.key)) }
    StyleRowLayout(labelWidth, label = { RowLabel(ReaderStyleIcons.setting(setting.key), stringResource(setting.title), colors) }) {
        setting.options.forEach { option ->
            Pill(
                title = option.label ?: stringResource(option.title),
                isSelected = option.value == value,
                colors = colors,
                tag = "appearance-${setting.key}-${option.value}",
                icon = if (option.showIcon) ReaderStyleIcons.option(setting.key, option.value) else 0,
                isGlyphOnly = option.showIcon && ReaderStyleIcons.isGlyphOnly(setting.key, option.value),
            ) {
                appearance.set(setting.key, option.value)
            }
        }
    }
}

/**
 * On and off settings that sit together (the byline's site, author, time and unread mark) as one row of pills
 * under the eye, each lit while it is on: the web's "Show" row.
 */
@Composable
private fun TogglesRow(
    appearance: ReaderAppearance,
    settings: List<ReaderAppearanceSetting>,
    revision: Int,
    labelWidth: Dp,
    colors: ReaderSheetPalette.Colors,
) {
    StyleRowLayout(labelWidth, label = { RowLabel(ReaderStyleIcons.show, null, colors) }) {
        settings.forEach { setting ->
            val on = remember(setting.key, revision) { appearance.isOn(setting.key) }
            Pill(
                title = stringResource(setting.title),
                isSelected = on,
                colors = colors,
                tag = "appearance-${setting.key}",
                icon = ReaderStyleIcons.toggle(setting.key),
                role = Role.Switch,
            ) {
                appearance.set(setting.key, if (on) "off" else "on")
            }
        }
    }
}

/**
 * A setting whose pills are each on or off on their own: the story's buttons and the services it can be sent
 * to. They are account preferences (ListenPreferences.kt), so no preset changes them.
 */
@Composable
private fun SwitchesRow(
    setting: ReaderAppearanceSetting,
    revision: Int,
    labelWidth: Dp,
    colors: ReaderSheetPalette.Colors,
    isOn: (String) -> Boolean,
    onChange: (String, Boolean) -> Unit,
) {
    StyleRowLayout(labelWidth, label = { RowLabel(ReaderStyleIcons.setting(setting.key), stringResource(setting.title), colors) }) {
        setting.switches.forEach { item ->
            val on = remember(item.prefKey, revision) { isOn(item.prefKey) }
            val title = item.label ?: stringResource(item.title)
            Pill(
                title,
                on,
                colors,
                "appearance-${item.prefKey}",
                icon = item.icon,
                isIconTinted = item.isIconTinted,
                role = Role.Switch,
            ) { onChange(item.prefKey, !on) }
        }
    }
}

/**
 * ReaderStyleSheet.kt: a size is written at its own size, so XS to XL read smallest to largest (the web does the
 * same in appearance_popover.css .NB-appearance-size-*).
 */
private val SIZE_PILL_FONT_SIZES = mapOf("XS" to 10.sp, "S" to 11.5.sp, "M" to 13.sp, "L" to 15.sp, "XL" to 17.sp, "XXL" to 19.sp)

/**
 * One choice: a faint pill at rest, NewsBlur blue once chosen, with the web's glyph before its name when it has
 * one. An on and off pill ([Role.Switch]) that is off dims its name too, so it reads as off. A glyph takes the
 * pill's ink unless it is a brand image ([isIconTinted] false, StoryButtons.kt's sharing services), which keeps
 * its own colours on a small rounded square.
 */
@Composable
private fun Pill(
    title: String,
    isSelected: Boolean,
    colors: ReaderSheetPalette.Colors,
    tag: String,
    @DrawableRes icon: Int = 0,
    isGlyphOnly: Boolean = false,
    isIconTinted: Boolean = true,
    role: Role = Role.RadioButton,
    onClick: () -> Unit,
) {
    val ink =
        when {
            isSelected -> colors.onChipSelected
            role == Role.Switch -> colors.textPrimary.copy(alpha = colors.offSwitchLabelAlpha)
            else -> colors.textPrimary
        }
    Row(
        modifier =
            Modifier
                .clip(PILL_SHAPE)
                .background(if (isSelected) colors.chipSelected else colors.chip)
                // ReaderStyleSheet.kt: an on and off pill is a switch to a screen reader, which hears whether it
                // is on. A pill that is one choice of several is selected or not.
                .then(
                    if (role == Role.Switch) {
                        Modifier.toggleable(value = isSelected, role = Role.Switch, onValueChange = { onClick() })
                    } else {
                        Modifier.clickable(role = role, onClick = onClick).semantics { selected = isSelected }
                    },
                ).semantics {
                    // A pill drawn as its glyph alone still says its name to a screen reader.
                    if (isGlyphOnly) contentDescription = title
                }.testTag(tag)
                .height(PILL_HEIGHT)
                .widthIn(min = PILL_HEIGHT)
                .padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
    ) {
        if (icon != 0 && isIconTinted) {
            Icon(painter = painterResource(icon), contentDescription = null, tint = ink.copy(alpha = 0.85f), modifier = Modifier.size(15.dp))
        } else if (icon != 0) {
            Image(
                painter = painterResource(icon),
                contentDescription = null,
                modifier = Modifier.size(15.dp).clip(BRAND_ICON_SHAPE),
            )
        }
        if (!(isGlyphOnly && icon != 0)) {
            Text(
                text = title,
                color = ink,
                fontSize = SIZE_PILL_FONT_SIZES[title] ?: 13.sp,
                maxLines = 1,
                modifier = Modifier.padding(start = if (icon != 0) 4.dp else 0.dp),
            )
        }
    }
}
