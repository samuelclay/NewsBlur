package com.newsblur.addsite

import android.widget.ImageView
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.rounded.TrendingUp
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CreateNewFolder
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.Key
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.Mail
import androidx.compose.material.icons.rounded.Newspaper
import androidx.compose.material.icons.rounded.Podcasts
import androidx.compose.material.icons.rounded.Public
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.SmartDisplay
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.WindowLightSectionLabel
import com.newsblur.design.WindowLightSheetHandle
import com.newsblur.design.WindowLightSheetHeader
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.design.windowLightCard
import com.newsblur.design.windowLightPressScale
import com.newsblur.discover.DiscoveryTab
import com.newsblur.domain.FeedLogin
import com.newsblur.domain.FeedResult
import com.newsblur.network.APIConstants
import com.newsblur.util.AppConstants
import com.newsblur.util.BidiText
import com.newsblur.util.ImageLoader
import com.newsblur.util.PrefConstants.ThemeValue
import java.text.NumberFormat

// AddSiteSheet.kt presents the 6 channel destinations as a 3x2 grid below the 2 hero cards,
// with TRENDING pinned beneath as a full-width horizontal row so all 9 shortcuts stay visible.
private val CHANNEL_SHORTCUTS =
    listOf(
        AddSiteDiscoveryShortcut.POPULAR,
        AddSiteDiscoveryShortcut.YOUTUBE,
        AddSiteDiscoveryShortcut.REDDIT,
        AddSiteDiscoveryShortcut.NEWSLETTERS,
        AddSiteDiscoveryShortcut.PODCASTS,
        AddSiteDiscoveryShortcut.GOOGLE,
    )

@Composable
fun AddSiteSheet(
    state: AddSiteState,
    loginAllowed: Boolean,
    onToggleLogin: () -> Unit,
    onUpgrade: () -> Unit,
    theme: ThemeValue,
    iconLoader: ImageLoader,
    onQueryChanged: (String) -> Unit,
    onFolderNameChanged: (String) -> Unit,
    onChooseFolder: (String) -> Unit,
    onToggleFolder: () -> Unit,
    onSubmit: (String, FeedLogin?) -> Unit,
    onDiscover: (DiscoveryTab) -> Unit,
    onDescribe: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val colors = ReaderSheetPalette.colors(theme)
    val configuration = LocalConfiguration.current
    val heightFraction = if (configuration.screenWidthDp > configuration.screenHeightDp) 0.88f else 0.72f
    val maxHeight = configuration.screenHeightDp.dp * heightFraction
    var choosingFolder by remember { mutableStateOf(false) }
    val enabled = !state.submitting
    val folderOnly = state.query.isBlank() && state.creatingFolder
    val editing = state.editingFeedId != null
    val address = state.query.trim()
    val hasUserInfo = FeedLogin.hasUserInfo(address)
    val secureServer = APIConstants.buildUrl(APIConstants.PATH_ADD_FEED).startsWith("https://", ignoreCase = true)
    val canLogin = loginAllowed && !state.upgradeRequired && secureServer
    // AddSiteSheet.kt intentionally forgets all fields on rotation, dismissal, or a new destination.
    var draft by remember(state.loginOpen, address) { mutableStateOf<FeedLogin?>(null) }
    val login = draft ?: FeedLogin(state.savedLoginMethod ?: FeedLogin.Method.Basic)
    val canSubmit = enabled && !hasUserInfo &&
        if (state.loginOpen) canLogin && login.complete else address.isNotBlank() || (folderOnly && state.newFolder.isNotBlank())
    // AddSiteSheet.kt: a description with spaces runs a Describe search (DescribeTab.kt) instead of an add-by-URL attempt.
    val describePrompt = remember(state.query) { if (hasUserInfo || editing) null else AddSiteDescribeDecision.prompt(state.query) }
    val submit = {
        if (canSubmit) {
            if (describePrompt != null) onDescribe(describePrompt) else onSubmit(address, login.takeIf { state.loginOpen })
        }
    }
    val sheetShape =
        RoundedCornerShape(
            topStart = WindowLightSheetMetrics.topCornerRadius,
            topEnd = WindowLightSheetMetrics.topCornerRadius,
        )

    Column(
        Modifier
            .fillMaxWidth()
            .heightIn(max = maxHeight)
            .clip(sheetShape)
            .background(colors.background)
            .navigationBarsPadding()
            .animateContentSize(),
    ) {
        WindowLightSheetHandle(colors)
        WindowLightSheetHeader(
            title = stringResource(if (editing) R.string.feed_login else R.string.i18n_add_site),
            colors = colors,
            closeEnabled = enabled,
            onClose = onDismiss,
        )
        // AddSiteSheet.kt scrolls the whole form so folder creation and shortcuts stay reachable above the keyboard.
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f, fill = false)
                .nestedScroll(rememberNestedScrollInteropConnection())
                .verticalScroll(rememberScrollState())
                .padding(horizontal = WindowLightSheetMetrics.horizontalPadding)
                .padding(bottom = 18.dp),
        ) form@{
            if (editing) {
                Text(
                    text = BidiText.isolateLeftToRight(state.privateOrigin ?: address),
                    color = colors.textSecondary,
                    fontSize = 14.sp,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
                if (canLogin) {
                    FeedLoginFields(login, colors, enabled, { draft = it }, submit, isPrivate = state.privateOrigin != null)
                    state.error?.let { ErrorBanner(it, colors, Modifier.padding(top = 8.dp)) }
                    Button(
                        onClick = submit,
                        enabled = canSubmit,
                        modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = colors.primaryAction, contentColor = Color.White),
                    ) {
                        Text(stringResource(if (state.privateOrigin == null) R.string.feed_login_save else R.string.feed_login_update))
                    }
                } else {
                    FeedLoginUnavailable(secureServer, colors, onUpgrade)
                }
                return@form
            }
            SiteInput(
                value = state.query,
                // AddSiteSheet.kt isolates the URL scheme so "https://" reads left to right inside Arabic and Hebrew.
                placeholder =
                    stringResource(
                        R.string.add_site_url_or_search,
                        BidiText.isolateLeftToRight("https://"),
                    ),
                icon = Icons.Rounded.Search,
                enabled = enabled,
                colors = colors,
                modifier = Modifier.fillMaxWidth(),
                minHeight = WindowLightSheetMetrics.inputHeight,
                cornerRadius = WindowLightSheetMetrics.cardCornerRadius,
                keyboardType = KeyboardType.Uri,
                loading = state.searching,
                clearDescription = stringResource(R.string.feed_list_clear_search),
                onChange = onQueryChanged,
                onGo = submit,
            )
            if (hasUserInfo) {
                ErrorBanner(stringResource(R.string.feed_login_in_url), colors, Modifier.padding(top = 8.dp))
            } else if (FeedLogin.supports(address)) {
                if (canLogin) {
                    TextButton(onClick = onToggleLogin, enabled = enabled) {
                        Icon(Icons.Rounded.Key, null, Modifier.size(18.dp), tint = colors.primaryAction)
                        Spacer(Modifier.width(6.dp))
                        Text(stringResource(R.string.feed_login), color = colors.primaryAction)
                        Spacer(Modifier.width(6.dp))
                        Icon(if (state.loginOpen) Icons.Rounded.Cancel else Icons.Rounded.ExpandMore, null, Modifier.size(16.dp), colors.textSecondary)
                    }
                    if (state.loginOpen) FeedLoginFields(login, colors, enabled, { draft = it }, submit)
                } else if (state.loginOpen || state.upgradeRequired) {
                    FeedLoginUnavailable(secureServer, colors, onUpgrade)
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(
                horizontalArrangement = Arrangement.spacedBy(WindowLightSheetMetrics.gridSpacing),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.weight(1f)) {
                    val chooseFolderLabel = stringResource(R.string.add_site_choose_folder)
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .heightIn(min = WindowLightSheetMetrics.controlHeight)
                            .windowLightCard(
                                cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                                backgroundColor = colors.cardBackground,
                                borderColor = colors.border,
                                shadowColor = colors.shadow,
                            ).clickable(
                                enabled = enabled,
                                role = Role.Button,
                                onClickLabel = chooseFolderLabel,
                                onClick = { choosingFolder = true },
                            ).padding(horizontal = 12.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Rounded.Folder, null, Modifier.size(16.dp), colors.textSecondary)
                        Spacer(Modifier.width(7.dp))
                        Text(
                            text =
                                if (state.parent == AppConstants.ROOT_FOLDER) {
                                    stringResource(R.string.discover_folder_top_level)
                                } else {
                                    state.parent
                                },
                            modifier = Modifier.weight(1f),
                            color = colors.textPrimary,
                            fontSize = 13.5.sp,
                            lineHeight = 18.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Icon(
                            imageVector = Icons.Rounded.ExpandMore,
                            contentDescription = null,
                            modifier = Modifier.padding(start = 4.dp).size(17.dp),
                            tint = colors.textTertiary,
                        )
                    }
                    DropdownMenu(
                        expanded = choosingFolder,
                        onDismissRequest = { choosingFolder = false },
                        modifier = Modifier.width(300.dp).heightIn(max = 430.dp),
                        containerColor = colors.cardBackground,
                        shape = RoundedCornerShape(16.dp),
                        border = BorderStroke(WindowLightSheetMetrics.hairlineBorder, colors.border),
                    ) {
                        state.folders.forEach { folder ->
                            val path = folder.flatName()
                            val selected = path == state.parent
                            DropdownMenuItem(
                                text = {
                                    Row(
                                        Modifier.fillMaxWidth().padding(start = (folder.depth() * 20).dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Icon(
                                            imageVector = Icons.Rounded.Folder,
                                            contentDescription = null,
                                            modifier = Modifier.size(18.dp),
                                            tint = if (selected) colors.primaryAction else colors.textSecondary,
                                        )
                                        Spacer(Modifier.width(10.dp))
                                        Text(
                                            text =
                                                if (folder.name == AppConstants.ROOT_FOLDER) {
                                                    stringResource(R.string.discover_folder_top_level)
                                                } else {
                                                    folder.name
                                                },
                                            modifier = Modifier.weight(1f),
                                            color = colors.textPrimary,
                                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                            fontSize = 15.sp,
                                            lineHeight = 20.sp,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                        if (selected) {
                                            Icon(
                                                imageVector = Icons.Rounded.Check,
                                                contentDescription = null,
                                                modifier = Modifier.padding(start = 8.dp).size(16.dp),
                                                tint = colors.primaryAction,
                                            )
                                        }
                                    }
                                },
                                modifier = Modifier.semantics { contentDescription = path },
                                onClick = {
                                    onChooseFolder(path)
                                    choosingFolder = false
                                },
                            )
                        }
                    }
                }
                val newFolderDescription =
                    stringResource(
                        if (state.creatingFolder) {
                            R.string.add_site_cancel_new_folder
                        } else {
                            R.string.add_site_create_new_folder
                        },
                    )
                val folderToggleInteraction = remember { MutableInteractionSource() }
                Box(
                    Modifier
                        .size(WindowLightSheetMetrics.controlHeight)
                        .windowLightPressScale(folderToggleInteraction)
                        .windowLightCard(
                            cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                            backgroundColor = colors.cardBackground,
                            borderColor = if (state.creatingFolder) colors.primaryAction else colors.border,
                            borderWidth =
                                if (state.creatingFolder) {
                                    1.25.dp
                                } else {
                                    WindowLightSheetMetrics.hairlineBorder
                                },
                            shadowColor = colors.shadow,
                        ).clickable(
                            interactionSource = folderToggleInteraction,
                            indication = ripple(),
                            enabled = enabled,
                            role = Role.Button,
                            onClick = onToggleFolder,
                        ).semantics { contentDescription = newFolderDescription },
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        imageVector = Icons.Rounded.CreateNewFolder,
                        contentDescription = null,
                        modifier = Modifier.size(19.dp),
                        tint = if (state.creatingFolder) colors.primaryAction else colors.textSecondary,
                    )
                }
                val submitShape = RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius)
                val submitActive = canSubmit || state.submitting
                val submitInteraction = remember { MutableInteractionSource() }
                val submitShadow =
                    if (submitActive) {
                        Modifier.shadow(
                            elevation = 3.dp,
                            shape = submitShape,
                            clip = false,
                            ambientColor = colors.primaryAction,
                            spotColor = colors.primaryAction,
                        )
                    } else {
                        Modifier
                    }
                Box(
                    Modifier
                        .heightIn(min = WindowLightSheetMetrics.controlHeight)
                        .windowLightPressScale(submitInteraction)
                        .then(submitShadow)
                        .clip(submitShape)
                        .background(if (submitActive) colors.primaryAction else colors.disabledActionBackground)
                        .clickable(
                            interactionSource = submitInteraction,
                            indication = ripple(color = Color.White),
                            enabled = canSubmit,
                            role = Role.Button,
                            onClick = submit,
                        ).padding(horizontal = 18.dp, vertical = 10.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    if (state.submitting) {
                        val addingSite = stringResource(R.string.add_site_adding_site)
                        CircularProgressIndicator(
                            Modifier.size(18.dp).semantics { contentDescription = addingSite },
                            color = Color.White,
                            strokeWidth = 2.dp,
                        )
                    } else {
                        Text(
                            text =
                                stringResource(
                                    when {
                                        folderOnly -> R.string.add_site_add_folder
                                        describePrompt != null -> R.string.describe_find_feeds
                                        else -> R.string.i18n_add
                                    },
                                ),
                            color = if (canSubmit) Color.White else colors.disabledActionForeground,
                            fontSize = 14.sp,
                            lineHeight = 18.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                        )
                    }
                }
            }
            AnimatedVisibility(state.creatingFolder) {
                SiteInput(
                    value = state.newFolder,
                    placeholder = stringResource(R.string.add_site_new_folder_name),
                    icon = Icons.Rounded.CreateNewFolder,
                    iconTintOverride = colors.primaryAction,
                    enabled = enabled,
                    colors = colors,
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                    minHeight = WindowLightSheetMetrics.controlHeight,
                    cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                    clearDescription = stringResource(R.string.listen_clear),
                    onChange = onFolderNameChanged,
                    onGo = submit,
                )
            }
            state.error?.let { message ->
                ErrorBanner(message = message, colors = colors, modifier = Modifier.padding(top = 9.dp))
            }
            if (state.query.isEmpty()) {
                DiscoveryShortcutsSection(colors = colors, enabled = enabled, onDiscover = onDiscover)
            } else if (describePrompt != null || state.results.isNotEmpty()) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .padding(top = 12.dp)
                        .windowLightCard(
                            cornerRadius = WindowLightSheetMetrics.heroCornerRadius,
                            backgroundColor = colors.cardBackground,
                            borderColor = colors.border,
                            shadowColor = colors.shadow,
                        ),
                ) {
                    if (describePrompt != null) {
                        DescribeRow(
                            prompt = describePrompt,
                            colors = colors,
                            enabled = enabled,
                            showDivider = state.results.isNotEmpty(),
                            onClick = { onDescribe(describePrompt) },
                        )
                    }
                    state.results.forEachIndexed { index, result ->
                        SiteResultRow(
                            result = result,
                            colors = colors,
                            loader = iconLoader,
                            enabled = enabled,
                            showDivider = index < state.results.lastIndex,
                            onClick = { onSubmit(result.url, null) },
                        )
                    }
                }
            } else if (state.searched && !state.searching && state.error == null) {
                Text(
                    text = stringResource(R.string.i18n_no_sites_found_you_can_also_add_a_site_by_url),
                    modifier = Modifier.padding(horizontal = 4.dp, vertical = 18.dp),
                    color = colors.textSecondary,
                    fontSize = 14.sp,
                    lineHeight = 19.sp,
                )
            }
        }
    }
}

@Composable
private fun FeedLoginUnavailable(
    secureServer: Boolean,
    colors: ReaderSheetPalette.Colors,
    onUpgrade: () -> Unit,
) {
    Text(
        stringResource(if (secureServer) R.string.feed_login_upgrade else R.string.feed_login_insecure),
        color = colors.textSecondary,
        modifier = Modifier.padding(top = 8.dp),
        fontSize = 14.sp,
    )
    if (secureServer) {
        TextButton(onClick = onUpgrade) {
            Text(stringResource(R.string.main_menu_upgrade_archive), color = colors.primaryAction)
        }
    }
}

private val FeedLogin.Method.label: Int
    get() = when (this) {
        FeedLogin.Method.Basic -> R.string.feed_login_basic
        FeedLogin.Method.Bearer -> R.string.feed_login_bearer
        FeedLogin.Method.Cookie -> R.string.feed_login_cookie
        FeedLogin.Method.Header -> R.string.feed_login_header
    }

@Composable
private fun FeedLoginFields(
    login: FeedLogin,
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    onChange: (FeedLogin) -> Unit,
    submit: () -> Unit,
    isPrivate: Boolean = false,
) {
    var choosing by remember { mutableStateOf(false) }
    val method = login.method
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Box {
            Row(
                Modifier.fillMaxWidth()
                    .windowLightCard(
                        cornerRadius = WindowLightSheetMetrics.controlCornerRadius,
                        backgroundColor = colors.cardBackground,
                        borderColor = colors.border,
                        shadowColor = colors.shadow,
                    ).clickable(enabled = enabled, role = Role.Button) { choosing = true }
                    .padding(horizontal = 13.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(stringResource(method.label), modifier = Modifier.weight(1f), color = colors.textPrimary, fontSize = 15.sp)
                Icon(Icons.Rounded.ExpandMore, null, Modifier.size(18.dp), colors.textSecondary)
            }
            DropdownMenu(
                expanded = choosing,
                onDismissRequest = { choosing = false },
                containerColor = colors.cardBackground,
            ) {
                FeedLogin.Method.entries.forEach { choice ->
                    DropdownMenuItem(
                        text = { Text(stringResource(choice.label), color = colors.textPrimary) },
                        onClick = {
                            choosing = false
                            onChange(if (method == choice) login else FeedLogin(choice))
                        },
                    )
                }
            }
        }
        if (method == FeedLogin.Method.Basic || method == FeedLogin.Method.Header) {
            SiteInput(
                value = login.name,
                placeholder = stringResource(if (method == FeedLogin.Method.Basic) R.string.onboarding_username_or_email else R.string.feed_login_header_name),
                icon = if (method == FeedLogin.Method.Basic) Icons.Rounded.Mail else Icons.Rounded.Key,
                enabled = enabled,
                colors = colors,
                keyboardType = if (method == FeedLogin.Method.Basic) KeyboardType.Email else KeyboardType.Ascii,
                onChange = { onChange(FeedLogin(method, it, login.secret)) },
                onGo = null,
            )
        }
        SiteInput(
            value = login.secret,
            placeholder = stringResource(
                when (method) {
                    FeedLogin.Method.Basic -> R.string.feed_login_password
                    FeedLogin.Method.Header -> R.string.feed_login_header_value
                    else -> method.label
                },
            ),
            icon = Icons.Rounded.Lock,
            enabled = enabled,
            colors = colors,
            keyboardType = KeyboardType.Password,
            secret = true,
            onChange = { onChange(FeedLogin(method, login.name, it)) },
            onGo = submit,
        )
        val privacy = stringResource(if (isPrivate) R.string.feed_login_private else R.string.feed_login_saving)
        Text(
            "$privacy\n\n${stringResource(R.string.feed_login_storage)}",
            color = colors.textSecondary,
            fontSize = 12.sp,
            lineHeight = 16.sp,
            modifier = Modifier.padding(horizontal = 4.dp),
        )
    }
}

@Composable
private fun ErrorBanner(
    message: String,
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(WindowLightSheetMetrics.controlCornerRadius))
                .background(colors.errorBackground)
                .padding(horizontal = 12.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(
            imageVector = Icons.Rounded.WarningAmber,
            contentDescription = null,
            modifier = Modifier.size(16.dp),
            tint = colors.errorForeground,
        )
        Text(
            text = message,
            color = colors.errorForeground,
            fontSize = 13.sp,
            lineHeight = 17.sp,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
private fun DiscoveryShortcutsSection(
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    onDiscover: (DiscoveryTab) -> Unit,
) {
    WindowLightSectionLabel(
        text = stringResource(R.string.i18n_discover_more_to_read),
        colors = colors,
        modifier =
            Modifier.padding(
                top = WindowLightSheetMetrics.sectionHeaderTop,
                bottom = WindowLightSheetMetrics.sectionHeaderBottom,
            ),
    )
    // AddSiteSheet.kt elevates Describe and Web Feed as equal-height 2-up hero cards over the 3x2 channel grid.
    Row(
        modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Min),
        horizontalArrangement = Arrangement.spacedBy(WindowLightSheetMetrics.gridSpacing),
    ) {
        HeroShortcutCard(
            shortcut = AddSiteDiscoveryShortcut.DESCRIBE,
            subtitle = stringResource(R.string.add_site_describe_subtitle),
            tint = colors.tints.describe,
            colors = colors,
            enabled = enabled,
            modifier = Modifier.weight(1f).fillMaxHeight(),
            onClick = { onDiscover(AddSiteDiscoveryShortcut.DESCRIBE.tab) },
        )
        HeroShortcutCard(
            shortcut = AddSiteDiscoveryShortcut.WEB,
            subtitle = stringResource(R.string.add_site_web_feed_subtitle),
            tint = colors.tints.webFeed,
            colors = colors,
            enabled = enabled,
            modifier = Modifier.weight(1f).fillMaxHeight(),
            onClick = { onDiscover(AddSiteDiscoveryShortcut.WEB.tab) },
        )
    }
    Spacer(Modifier.height(WindowLightSheetMetrics.gridSpacing))
    Column(verticalArrangement = Arrangement.spacedBy(WindowLightSheetMetrics.gridSpacing)) {
        CHANNEL_SHORTCUTS.chunked(3).forEach { rowShortcuts ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(WindowLightSheetMetrics.gridSpacing),
            ) {
                rowShortcuts.forEach { shortcut ->
                    ChannelTile(
                        shortcut = shortcut,
                        tint = shortcutTint(shortcut, colors),
                        colors = colors,
                        enabled = enabled,
                        modifier = Modifier.weight(1f),
                        onClick = { onDiscover(shortcut.tab) },
                    )
                }
            }
        }
    }
    Spacer(Modifier.height(WindowLightSheetMetrics.gridSpacing))
    TrendingShortcutBar(
        colors = colors,
        enabled = enabled,
        onClick = { onDiscover(AddSiteDiscoveryShortcut.TRENDING.tab) },
    )
}

@Composable
private fun HeroShortcutCard(
    shortcut: AddSiteDiscoveryShortcut,
    subtitle: String,
    tint: ReaderSheetPalette.SemanticTint,
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(WindowLightSheetMetrics.heroCornerRadius)
    val interactionSource = remember { MutableInteractionSource() }
    val gradient =
        remember(tint.background) {
            Brush.linearGradient(
                0.42f to Color.Transparent,
                1.0f to tint.background,
            )
        }
    Column(
        modifier =
            modifier
                .heightIn(min = 82.dp)
                .windowLightPressScale(interactionSource)
                .shadow(
                    elevation = 1.dp,
                    shape = shape,
                    clip = false,
                    ambientColor = colors.shadow,
                    spotColor = colors.shadow,
                ).clip(shape)
                .background(colors.cardBackground, shape)
                .background(gradient, shape)
                .border(WindowLightSheetMetrics.hairlineBorder, colors.border, shape)
                .clickable(
                    interactionSource = interactionSource,
                    indication = ripple(),
                    enabled = enabled,
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier =
                    Modifier
                        .size(WindowLightSheetMetrics.iconChipSize)
                        .clip(RoundedCornerShape(WindowLightSheetMetrics.iconChipCornerRadius))
                        .background(tint.background),
                contentAlignment = Alignment.Center,
            ) {
                ShortcutIcon(shortcut.tab, tint.foreground, 16.dp)
            }
            Spacer(Modifier.weight(1f))
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                contentDescription = null,
                modifier = Modifier.size(16.dp),
                tint = colors.textTertiary,
            )
        }
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                text = shortcutTitle(shortcut),
                color = colors.textPrimary,
                fontSize = 14.sp,
                lineHeight = 18.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = (-0.2).sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = subtitle,
                color = colors.textSecondary,
                fontSize = 11.sp,
                lineHeight = 14.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun ChannelTile(
    shortcut: AddSiteDiscoveryShortcut,
    tint: ReaderSheetPalette.SemanticTint,
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val interactionSource = remember { MutableInteractionSource() }
    Column(
        modifier =
            modifier
                .heightIn(min = 60.dp)
                .windowLightPressScale(interactionSource)
                .windowLightCard(
                    cornerRadius = WindowLightSheetMetrics.cardCornerRadius,
                    backgroundColor = colors.cardBackground,
                    borderColor = colors.border,
                    shadowColor = colors.shadow,
                ).clickable(
                    interactionSource = interactionSource,
                    indication = ripple(),
                    enabled = enabled,
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 6.dp, vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(5.dp, Alignment.CenterVertically),
    ) {
        ShortcutIcon(shortcut.tab, tint.foreground, 20.dp)
        Text(
            text = shortcutTitle(shortcut),
            color = colors.textPrimary,
            fontSize = 11.5.sp,
            lineHeight = 14.sp,
            fontWeight = FontWeight.Medium,
            textAlign = TextAlign.Center,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun TrendingShortcutBar(
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val tint = colors.tints.trending
    val interactionSource = remember { MutableInteractionSource() }
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .heightIn(min = 52.dp)
                .windowLightPressScale(interactionSource)
                .windowLightCard(
                    cornerRadius = WindowLightSheetMetrics.cardCornerRadius,
                    backgroundColor = colors.cardBackground,
                    borderColor = colors.border,
                    shadowColor = colors.shadow,
                ).clickable(
                    interactionSource = interactionSource,
                    indication = ripple(),
                    enabled = enabled,
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box(
            modifier =
                Modifier
                    .size(WindowLightSheetMetrics.iconChipSize)
                    .clip(RoundedCornerShape(WindowLightSheetMetrics.iconChipCornerRadius))
                    .background(tint.background),
            contentAlignment = Alignment.Center,
        ) {
            ShortcutIcon(DiscoveryTab.SEARCH, tint.foreground, 16.dp)
        }
        Column(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(1.dp),
        ) {
            Text(
                text = shortcutTitle(AddSiteDiscoveryShortcut.TRENDING),
                color = colors.textPrimary,
                fontSize = 13.5.sp,
                lineHeight = 17.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = stringResource(R.string.add_site_trending_subtitle),
                color = colors.textSecondary,
                fontSize = 11.5.sp,
                lineHeight = 15.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Icon(
            imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
            contentDescription = null,
            modifier = Modifier.size(16.dp),
            tint = colors.textTertiary,
        )
    }
}

@Composable
private fun shortcutTitle(shortcut: AddSiteDiscoveryShortcut): String = shortcut.titleRes?.let { stringResource(it) } ?: shortcut.tab.title

@Composable
private fun ShortcutIcon(
    tab: DiscoveryTab,
    tint: Color,
    size: Dp,
) {
    if (tab == DiscoveryTab.REDDIT) {
        Icon(painterResource(R.drawable.ic_discover_reddit), null, Modifier.size(size), tint)
    } else {
        val icon =
            when (tab) {
                DiscoveryTab.SEARCH -> Icons.AutoMirrored.Rounded.TrendingUp
                DiscoveryTab.DESCRIBE -> Icons.Rounded.AutoAwesome
                DiscoveryTab.WEB -> Icons.Rounded.Public
                DiscoveryTab.POPULAR -> Icons.Rounded.LocalFireDepartment
                DiscoveryTab.YOUTUBE -> Icons.Rounded.SmartDisplay
                DiscoveryTab.NEWSLETTERS -> Icons.Rounded.Mail
                DiscoveryTab.PODCASTS -> Icons.Rounded.Podcasts
                DiscoveryTab.GOOGLE -> Icons.Rounded.Newspaper
                DiscoveryTab.REDDIT -> Icons.Rounded.Public
            }
        Icon(icon, null, Modifier.size(size), tint)
    }
}

private fun shortcutTint(
    shortcut: AddSiteDiscoveryShortcut,
    colors: ReaderSheetPalette.Colors,
): ReaderSheetPalette.SemanticTint =
    when (shortcut) {
        AddSiteDiscoveryShortcut.DESCRIBE -> colors.tints.describe
        AddSiteDiscoveryShortcut.WEB -> colors.tints.webFeed
        AddSiteDiscoveryShortcut.POPULAR -> colors.tints.popular
        AddSiteDiscoveryShortcut.YOUTUBE -> colors.tints.youtube
        AddSiteDiscoveryShortcut.REDDIT -> colors.tints.reddit
        AddSiteDiscoveryShortcut.NEWSLETTERS -> colors.tints.newsletters
        AddSiteDiscoveryShortcut.PODCASTS -> colors.tints.podcasts
        AddSiteDiscoveryShortcut.GOOGLE -> colors.tints.googleNews
        AddSiteDiscoveryShortcut.TRENDING -> colors.tints.trending
    }

// AddSiteSheet.kt: the Describe row sits above the site matches, like the web's add-site "Find feeds about" row.
@Composable
private fun DescribeRow(
    prompt: String,
    colors: ReaderSheetPalette.Colors,
    enabled: Boolean,
    showDivider: Boolean,
    onClick: () -> Unit,
) {
    val tint = colors.tints.describe
    val rowGradient =
        remember(tint.background) {
            Brush.horizontalGradient(
                0.45f to Color.Transparent,
                1.0f to tint.background.copy(alpha = tint.background.alpha * 0.65f),
            )
        }
    Column(Modifier.fillMaxWidth().background(rowGradient)) {
        Row(
            Modifier
                .fillMaxWidth()
                .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
                .padding(horizontal = 13.dp, vertical = 11.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                modifier =
                    Modifier
                        .size(30.dp)
                        .clip(RoundedCornerShape(WindowLightSheetMetrics.iconChipCornerRadius))
                        .background(tint.background),
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Rounded.AutoAwesome, null, Modifier.size(16.dp), tint.foreground)
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    text = stringResource(R.string.add_site_describe_row, BidiText.isolate(prompt)),
                    color = colors.textPrimary,
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = stringResource(R.string.add_site_describe_row_subtitle),
                    color = colors.textSecondary,
                    fontSize = 12.sp,
                    lineHeight = 15.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                contentDescription = null,
                modifier = Modifier.size(16.dp),
                tint = colors.textTertiary,
            )
        }
        if (showDivider) {
            HorizontalDivider(
                modifier = Modifier.padding(start = 53.dp),
                thickness = WindowLightSheetMetrics.hairlineBorder,
                color = colors.separator,
            )
        }
    }
}

@Composable
private fun SiteInput(
    value: String,
    placeholder: String,
    icon: ImageVector,
    enabled: Boolean,
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
    minHeight: Dp = WindowLightSheetMetrics.inputHeight,
    cornerRadius: Dp = WindowLightSheetMetrics.cardCornerRadius,
    keyboardType: KeyboardType = KeyboardType.Text,
    secret: Boolean = false,
    iconTintOverride: Color? = null,
    loading: Boolean = false,
    clearDescription: String = stringResource(R.string.listen_clear),
    onChange: (String) -> Unit,
    onGo: (() -> Unit)?,
) {
    var isFocused by remember { mutableStateOf(false) }
    val showClear = !loading && value.isNotEmpty() && enabled
    val leadingTint = iconTintOverride ?: if (isFocused) colors.primaryAction else colors.textTertiary
    Row(
        modifier
            .heightIn(min = minHeight)
            .windowLightCard(
                cornerRadius = cornerRadius,
                backgroundColor = colors.cardBackground,
                borderColor = if (isFocused) colors.primaryAction else colors.border,
                borderWidth = if (isFocused) 1.5.dp else WindowLightSheetMetrics.hairlineBorder,
                shadowColor = colors.shadow,
            ).padding(start = 13.dp, end = if (showClear) 4.dp else 13.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, null, Modifier.size(18.dp), leadingTint)
        Spacer(Modifier.width(9.dp))
        BasicTextField(
            value = value,
            onValueChange = onChange,
            modifier =
                Modifier
                    .weight(1f)
                    .padding(vertical = 10.dp)
                    .onFocusChanged { isFocused = it.isFocused }
                    .semantics { contentDescription = placeholder },
            enabled = enabled,
            singleLine = true,
            visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
            textStyle = TextStyle(color = colors.textPrimary, fontSize = 15.sp, lineHeight = 20.sp),
            cursorBrush = SolidColor(colors.primaryAction),
            keyboardOptions =
                KeyboardOptions(
                    keyboardType = keyboardType,
                    autoCorrectEnabled = if (secret || keyboardType == KeyboardType.Email) false else null,
                    imeAction = if (onGo == null) ImeAction.Next else ImeAction.Go,
                ),
            keyboardActions = KeyboardActions(onGo = { onGo?.invoke() }),
            decorationBox = { field ->
                Box(contentAlignment = Alignment.CenterStart) {
                    if (value.isEmpty()) {
                        Text(
                            text = placeholder,
                            color = colors.textTertiary,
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
        if (loading) {
            val searchingSites = stringResource(R.string.add_site_searching_sites)
            CircularProgressIndicator(
                Modifier.padding(start = 6.dp).size(18.dp).semantics {
                    contentDescription = searchingSites
                },
                color = colors.textSecondary,
                strokeWidth = 2.dp,
            )
        } else if (showClear) {
            Box(
                modifier =
                    Modifier
                        .size(36.dp)
                        .clip(CircleShape)
                        .clickable(
                            role = Role.Button,
                            onClick = { onChange("") },
                        ).semantics { contentDescription = clearDescription },
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Rounded.Cancel,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                    tint = colors.textTertiary,
                )
            }
        }
    }
}

// AddSiteSheet.kt words a result's age with plural resources so each language counts it natively.
@Composable
private fun freshnessText(freshness: SiteFreshness): String =
    when (freshness) {
        is SiteFreshness.Recent -> pluralStringResource(freshness.unit.plural, freshness.count, freshness.count)
        is SiteFreshness.Stale -> stringResource(R.string.add_site_freshness_stale, freshness.month)
    }

@Composable
private fun SiteResultRow(
    result: FeedResult,
    colors: ReaderSheetPalette.Colors,
    loader: ImageLoader,
    enabled: Boolean,
    showDivider: Boolean,
    onClick: () -> Unit,
) {
    val subscriberCount =
        remember(result.numberOfSubscriber) { NumberFormat.getIntegerInstance().format(result.numberOfSubscriber) }
    val locale = LocalConfiguration.current.locales[0]
    val freshness =
        remember(result.lastStorySecondsAgo, locale) {
            SiteFreshness.from(result.lastStorySecondsAgo, locale = locale)
        }
    val faviconShape = RoundedCornerShape(6.dp)
    val tabularStyle = remember { TextStyle(fontFeatureSettings = "tnum") }
    Column(Modifier.fillMaxWidth()) {
        Row(
            Modifier
                .fillMaxWidth()
                .clickable(
                    enabled = enabled,
                    role = Role.Button,
                    onClick = onClick,
                ).padding(horizontal = 13.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                modifier =
                    Modifier
                        .size(30.dp)
                        .clip(faviconShape)
                        .background(colors.recessed)
                        .border(0.5.dp, colors.border, faviconShape),
                contentAlignment = Alignment.Center,
            ) {
                AndroidView(
                    modifier = Modifier.size(30.dp).clip(faviconShape),
                    factory = { context -> ImageView(context).apply { scaleType = ImageView.ScaleType.FIT_CENTER } },
                    update = { view ->
                        if (view.tag != result.faviconUrl) {
                            view.tag = result.faviconUrl
                            view.setImageResource(R.drawable.ic_world)
                            if (result.id > 0) loader.displayImage(result.faviconUrl, view)
                        }
                    },
                )
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    text = result.label,
                    color = colors.textPrimary,
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = result.url,
                    color = colors.siteLink,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(
                    text = pluralStringResource(R.plurals.discover_subscribers, result.numberOfSubscriber, subscriberCount),
                    style = tabularStyle,
                    color = colors.textSecondary,
                    fontSize = 11.sp,
                    lineHeight = 14.sp,
                )
                if (freshness != null) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        val color = if (freshness.stale) colors.stale else colors.fresh
                        Box(Modifier.size(5.dp).clip(CircleShape).background(color))
                        Text(
                            text = freshnessText(freshness),
                            style = tabularStyle,
                            color = color,
                            fontSize = 11.sp,
                            lineHeight = 14.sp,
                        )
                    }
                }
            }
        }
        if (showDivider) {
            HorizontalDivider(
                modifier = Modifier.padding(start = 53.dp),
                thickness = WindowLightSheetMetrics.hairlineBorder,
                color = colors.separator,
            )
        }
    }
}
