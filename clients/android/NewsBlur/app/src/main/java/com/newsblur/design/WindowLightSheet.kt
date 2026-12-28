package com.newsblur.design

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.newsblur.R

/**
 * WindowLightSheet.kt holds the shared Window Light (Variation C) sheet geometry, grabber,
 * circular close button, continuous inline header, section label, and raised card modifier,
 * matching iOS WindowLightSheet.swift.
 */
object WindowLightSheetMetrics {
    val topCornerRadius: Dp = 24.dp
    val horizontalPadding: Dp = 16.dp
    val headerTitleInset: Dp = 4.dp
    val headerTopPadding: Dp = 0.dp
    val headerBottomPadding: Dp = 4.dp
    val heroCornerRadius: Dp = 14.dp
    val cardCornerRadius: Dp = 13.dp
    val controlCornerRadius: Dp = 11.dp
    val iconChipSize: Dp = 28.dp
    val iconChipCornerRadius: Dp = 8.dp
    val closeCircleSize: Dp = 30.dp
    val closeIconSize: Dp = 15.dp
    val minTapSize: Dp = 48.dp
    val inputHeight: Dp = 44.dp
    val controlHeight: Dp = 42.dp
    val sectionHeaderTop: Dp = 14.dp
    val sectionHeaderBottom: Dp = 7.dp
    val gridSpacing: Dp = 8.dp
    val hairlineBorder: Dp = 0.75.dp
}

// WindowLightSheet.kt: subtle centered grabber sitting directly on the continuous sheet background.
@Composable
fun WindowLightSheetHandle(
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier =
            modifier
                .fillMaxWidth()
                .padding(top = 8.dp, bottom = 4.dp),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier =
                Modifier
                    .width(36.dp)
                    .height(4.dp)
                    .clip(CircleShape)
                    .background(colors.grabber),
        )
    }
}

// WindowLightSheet.kt: 30dp circular close button centered inside a 48x48dp accessible hit target.
@Composable
fun WindowLightCloseButton(
    colors: ReaderSheetPalette.Colors,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    contentDescription: String = stringResource(R.string.ui_bbfa773e5a63),
) {
    val interactionSource = remember { MutableInteractionSource() }
    val pressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed) 0.96f else 1f,
        animationSpec = tween(durationMillis = 120),
        label = "windowLightCloseScale",
    )
    val alpha by animateFloatAsState(
        targetValue = if (pressed) 0.88f else 1f,
        animationSpec = tween(durationMillis = 120),
        label = "windowLightCloseAlpha",
    )
    Box(
        modifier =
            modifier
                .size(WindowLightSheetMetrics.minTapSize)
                .clickable(
                    interactionSource = interactionSource,
                    indication = ripple(bounded = false, radius = 20.dp),
                    enabled = enabled,
                    role = Role.Button,
                    onClick = onClick,
                ).semantics { this.contentDescription = contentDescription },
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier =
                Modifier
                    .size(WindowLightSheetMetrics.closeCircleSize)
                    .graphicsLayer {
                        scaleX = scale
                        scaleY = scale
                        this.alpha = alpha
                    }.clip(CircleShape)
                    .background(colors.closeFill),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                imageVector = Icons.Rounded.Close,
                contentDescription = null,
                tint = colors.textSecondary,
                modifier = Modifier.size(WindowLightSheetMetrics.closeIconSize),
            )
        }
    }
}

/**
 * WindowLightSheet.kt: continuous sheet header with no separate card band. Aligns the visual
 * 30dp close circle flush with [horizontalPadding] while preserving the full 48dp touch target.
 */
@Composable
fun WindowLightSheetHeader(
    title: String,
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    horizontalPadding: Dp = WindowLightSheetMetrics.horizontalPadding,
    topPadding: Dp = WindowLightSheetMetrics.headerTopPadding,
    bottomPadding: Dp = WindowLightSheetMetrics.headerBottomPadding,
    closeEnabled: Boolean = true,
    closeContentDescription: String = stringResource(R.string.ui_bbfa773e5a63),
    onClose: (() -> Unit)? = null,
    leading: @Composable RowScope.() -> Unit = {},
    trailing: @Composable RowScope.() -> Unit = {},
) {
    val closeOverhang = (WindowLightSheetMetrics.minTapSize - WindowLightSheetMetrics.closeCircleSize) / 2
    val endPadding =
        if (onClose != null) {
            (horizontalPadding - closeOverhang).coerceAtLeast(0.dp)
        } else {
            horizontalPadding
        }
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .padding(start = horizontalPadding, end = endPadding, top = topPadding, bottom = bottomPadding),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        leading()
        Column(
            modifier =
                Modifier
                    .weight(1f)
                    .padding(start = WindowLightSheetMetrics.headerTitleInset),
        ) {
            Text(
                text = title,
                color = colors.textPrimary,
                fontSize = 19.sp,
                lineHeight = 23.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = (-0.35).sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (!subtitle.isNullOrEmpty()) {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = subtitle,
                    color = colors.textSecondary,
                    fontSize = 12.5.sp,
                    lineHeight = 16.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Spacer(Modifier.width(8.dp))
        trailing()
        if (onClose != null) {
            WindowLightCloseButton(
                colors = colors,
                onClick = onClose,
                enabled = closeEnabled,
                contentDescription = closeContentDescription,
            )
        }
    }
}

@Composable
fun WindowLightSectionLabel(
    text: String,
    colors: ReaderSheetPalette.Colors,
    modifier: Modifier = Modifier,
) {
    Text(
        text = text,
        color = colors.textSecondary,
        fontSize = 12.sp,
        lineHeight = 16.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = modifier.padding(start = WindowLightSheetMetrics.headerTitleInset),
    )
}

fun Modifier.windowLightCard(
    cornerRadius: Dp = WindowLightSheetMetrics.cardCornerRadius,
    backgroundColor: Color,
    borderColor: Color,
    borderWidth: Dp = WindowLightSheetMetrics.hairlineBorder,
    elevation: Dp = 1.dp,
    shadowColor: Color = Color.Unspecified,
): Modifier {
    val shape = RoundedCornerShape(cornerRadius)
    val shadowModifier =
        if (elevation > 0.dp) {
            if (shadowColor != Color.Unspecified) {
                Modifier.shadow(elevation, shape, clip = false, ambientColor = shadowColor, spotColor = shadowColor)
            } else {
                Modifier.shadow(elevation, shape, clip = false)
            }
        } else {
            Modifier
        }
    return this
        .then(shadowModifier)
        .clip(shape)
        .background(backgroundColor, shape)
        .border(borderWidth, borderColor, shape)
}

// WindowLightSheet.kt: subtle 0.96f press scale pairing with Material ripple on cards and CTAs.
fun Modifier.windowLightPressScale(
    interactionSource: InteractionSource,
    pressedScale: Float = 0.96f,
): Modifier =
    composed {
        val pressed by interactionSource.collectIsPressedAsState()
        val scale by animateFloatAsState(
            targetValue = if (pressed) pressedScale else 1f,
            animationSpec = tween(durationMillis = 120),
            label = "windowLightPressScale",
        )
        graphicsLayer {
            scaleX = scale
            scaleY = scale
        }
    }
