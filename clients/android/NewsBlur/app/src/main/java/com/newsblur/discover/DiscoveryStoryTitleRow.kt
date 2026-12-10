package com.newsblur.discover

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Color as AndroidColor
import android.view.ContextThemeWrapper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.RelativeLayout
import androidx.annotation.StyleRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.doOnLayout
import com.newsblur.R
import com.newsblur.database.StoryRowByline
import com.newsblur.database.StoryRowPieces
import com.newsblur.database.StoryRowStyle
import com.newsblur.database.StoryRowViews
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.design.StoryRowPalette
import com.newsblur.design.WindowLightSheetMetrics
import com.newsblur.util.ImageLoader
import com.newsblur.util.ImageLoader.PhotoToLoad
import com.newsblur.util.PrefConstants
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.StoryHeaderFacts
import com.newsblur.util.StoryRowImage
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StoryRowThumbnailVerticalMode
import com.newsblur.util.StoryRowTypography
import com.newsblur.util.StoryUtils
import com.newsblur.util.ThumbnailStyle
import com.newsblur.util.UIUtils
import com.newsblur.util.storyRowLayout
import com.newsblur.view.StoryRowCanvas
import com.newsblur.view.StoryThumbnailView
import kotlin.math.roundToInt

/**
 * DiscoveryStoryTitleRow.kt renders Discover feed card story previews with the reader's real
 * `view_story_row.xml` + [StoryRowStyle] + [StoryRowLayoutStyle] renderer in single-feed unread mode,
 * keeping all 16 `st_row` layouts and live Style changes aligned with [com.newsblur.database.StoryViewAdapter].
 */
@Composable
internal fun DiscoveryStoryTitleRows(
    feed: DiscoveryFeed,
    stories: List<DiscoveryStory>,
    theme: ThemeValue,
    colors: ReaderSheetPalette.Colors,
    iconLoader: ImageLoader,
    thumbnailLoader: ImageLoader,
    enabled: Boolean,
    selectedStoryHash: String?,
    onOpenStory: (DiscoveryStory) -> Unit,
) {
    val hostContext = LocalContext.current
    val prefs =
        remember(hostContext) {
            hostContext.getSharedPreferences(PrefConstants.PREFERENCES, Context.MODE_PRIVATE)
        }
    val themedContext =
        remember(hostContext, theme) {
            ContextThemeWrapper(hostContext, themeResFor(theme))
        }
    val appearance = remember(prefs) { ReaderAppearance(prefs) }
    val rowStyle = remember(themedContext, appearance) { StoryRowStyle(themedContext, appearance) }

    var revision by remember { mutableIntStateOf(0) }
    DisposableEffect(prefs) {
        val prefListener =
            SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
                if (key == null || isStoryRowPreferenceKey(key)) {
                    revision++
                }
            }
        val appearanceListener = ReaderAppearance.Listener { revision++ }
        prefs.registerOnSharedPreferenceChangeListener(prefListener)
        ReaderAppearance.addListener(appearanceListener)
        onDispose {
            prefs.unregisterOnSharedPreferenceChangeListener(prefListener)
            ReaderAppearance.removeListener(appearanceListener)
        }
    }

    val snapshot =
        remember(revision, prefs, appearance) {
            StoryRowPreferenceSnapshot.read(prefs, appearance, revision)
        }
    val layout = snapshot.layout
    val listGround = rowStyle.layouts.listGround(layout, theme)
    val usesStandardDivider = layoutUsesStandardDivider(layout)
    val screenWidthDp = LocalConfiguration.current.screenWidthDp
    val fallbackWidthPx =
        remember(themedContext, screenWidthDp) {
            UIUtils.dp2px(themedContext, (screenWidthDp - 24).coerceAtLeast(200))
        }

    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .then(if (listGround != null) Modifier.background(Color(listGround)) else Modifier)
                .then(if (layout.isBlock) Modifier.padding(vertical = 4.dp) else Modifier),
    ) {
        stories.forEachIndexed { index, story ->
            if (index > 0 && usesStandardDivider) {
                HorizontalDivider(
                    thickness = WindowLightSheetMetrics.hairlineBorder,
                    color = colors.separator,
                )
            }
            val rowKey = story.hash.ifBlank { "$index:${story.permalink}:${story.title}" }
            key(rowKey) {
                DiscoveryStoryTitleRow(
                    feed = feed,
                    story = story,
                    index = index,
                    isLast = index == stories.lastIndex,
                    theme = theme,
                    themedContext = themedContext,
                    rowStyle = rowStyle,
                    snapshot = snapshot,
                    fallbackWidthPx = fallbackWidthPx,
                    iconLoader = iconLoader,
                    thumbnailLoader = thumbnailLoader,
                    enabled = enabled,
                    isSelected = story.hash.isNotBlank() && selectedStoryHash == story.hash,
                    onClick = { onOpenStory(story) },
                )
            }
        }
    }
}

@Composable
internal fun DiscoveryStoryTitleRow(
    feed: DiscoveryFeed,
    story: DiscoveryStory,
    index: Int,
    isLast: Boolean,
    theme: ThemeValue,
    themedContext: Context,
    rowStyle: StoryRowStyle,
    snapshot: StoryRowPreferenceSnapshot,
    fallbackWidthPx: Int,
    iconLoader: ImageLoader,
    thumbnailLoader: ImageLoader,
    enabled: Boolean,
    isSelected: Boolean,
    onClick: () -> Unit,
) {
    val layout = snapshot.layout
    val canOpen = enabled && story.hash.isNotBlank()
    val interaction = remember { MutableInteractionSource() }
    val titleText = remember(story.title) { UIUtils.fromHtml(story.title).toString().trim() }
    val authorText = remember(story.authors) { UIUtils.fromHtml(story.authors).toString().trim().takeIf(String::isNotEmpty) }
    val previewText = remember(story.excerpt) { UIUtils.fromHtml(story.excerpt).toString().trim() }
    // DiscoveryStory.timestamp is stored in Unix seconds; StoryUtils and StoryRowPieces expect milliseconds.
    val timestampMillis = story.timestamp?.times(1000L)
    val accessibleDate =
        remember(themedContext, timestampMillis) {
            timestampMillis?.let { StoryUtils.formatShortDate(themedContext, it) }
        }
    val rowDescription =
        remember(titleText, authorText, accessibleDate, previewText, snapshot.previewStyle, layout) {
            val includePreview = snapshot.previewStyle != StoryContentPreviewStyle.NONE && layout != StoryRowLayout.COVER
            listOfNotNull(
                titleText.takeIf(String::isNotEmpty),
                authorText,
                accessibleDate,
                previewText.takeIf { includePreview && it.isNotEmpty() },
            ).joinToString(", ")
        }
    val selectionFill = selectionFillColor(theme)

    Box(
        modifier =
            Modifier
                .fillMaxWidth()
                .heightIn(min = 44.dp)
                .then(if (isSelected && !layout.isBlock) Modifier.background(selectionFill) else Modifier)
                .clickable(
                    enabled = canOpen,
                    role = Role.Button,
                    interactionSource = interaction,
                    indication = ripple(),
                    onClick = onClick,
                ).semantics(mergeDescendants = true) {
                    selected = isSelected
                    if (rowDescription.isNotEmpty()) contentDescription = rowDescription
                },
    ) {
        AndroidView(
            modifier = Modifier.fillMaxWidth(),
            factory = { context ->
                val inflaterContext =
                    if (context === themedContext) context else ContextThemeWrapper(context, themeResFor(theme))
                // DiscoveryStoryTitleRow.kt wraps view_story_row.xml in a FrameLayout so StoryRowLayoutStyle.decorate
                // can apply MarginLayoutParams and elevation for block layouts (Card, Tinted, Cover, Banner).
                val container =
                    FrameLayout(inflaterContext).apply {
                        layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                        clipChildren = false
                        clipToPadding = false
                        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                    }
                val row = LayoutInflater.from(inflaterContext).inflate(R.layout.view_story_row, container, false)
                container.addView(
                    row,
                    FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT),
                )
                container.tag = DiscoveryStoryRowHolder(container, createStoryRowViews(row))
                container
            },
            update = { container ->
                val holder = container.tag as DiscoveryStoryRowHolder
                bindDiscoveryStoryRow(
                    holder = holder,
                    themedContext = themedContext,
                    rowStyle = rowStyle,
                    snapshot = snapshot,
                    theme = theme,
                    feed = feed,
                    story = story,
                    titleText = titleText,
                    authorText = authorText,
                    previewText = previewText,
                    timestampMillis = timestampMillis,
                    index = index,
                    isLast = isLast,
                    fallbackWidthPx = fallbackWidthPx,
                    iconLoader = iconLoader,
                    thumbnailLoader = thumbnailLoader,
                )
            },
            onRelease = { container ->
                val holder = container.tag as? DiscoveryStoryRowHolder ?: return@AndroidView
                cancelThumbnailLoad(holder, thumbnailLoader)
                cancelEmblemLoad(holder, iconLoader)
            },
        )
        if (isSelected && layout.isBlock) {
            val sideInset = if (layout == StoryRowLayout.CARD) 12.dp else 10.dp
            val verticalInset = if (layout == StoryRowLayout.TINTED || layout == StoryRowLayout.COVER) 4.dp else 5.dp
            val blockShape = RoundedCornerShape(if (layout == StoryRowLayout.TINTED) 10.dp else 12.dp)
            Box(
                modifier =
                    Modifier
                        .matchParentSize()
                        .padding(horizontal = sideInset, vertical = verticalInset)
                        .background(selectionFill, blockShape)
                        .border(1.dp, selectionStrokeColor(theme), blockShape),
            )
        }
    }
}

internal data class StoryRowPreferenceSnapshot(
    val layout: StoryRowLayout,
    val previewStyle: StoryContentPreviewStyle,
    val thumbnailStyle: ThumbnailStyle,
    val spacingStyle: SpacingStyle,
    val textSize: Float,
    val revision: Int,
) {
    companion object {
        fun read(
            prefs: SharedPreferences,
            appearance: ReaderAppearance,
            revision: Int,
        ): StoryRowPreferenceSnapshot =
            StoryRowPreferenceSnapshot(
                layout = StoryRowLayout.of(appearance.value("st_row")),
                previewStyle = readPreviewStyle(prefs),
                thumbnailStyle = readThumbnailStyle(prefs),
                spacingStyle = appearance.titleSpacingStyle,
                textSize = appearance.titleTextSize,
                revision = revision,
            )

        private fun readPreviewStyle(prefs: SharedPreferences): StoryContentPreviewStyle {
            val raw = prefs.getString(PrefConstants.STORIES_SHOW_PREVIEWS_STYLE, null) ?: return StoryContentPreviewStyle.MEDIUM
            return StoryContentPreviewStyle.entries.firstOrNull { it.name == raw } ?: StoryContentPreviewStyle.MEDIUM
        }

        private fun readThumbnailStyle(prefs: SharedPreferences): ThumbnailStyle {
            val raw = prefs.getString(PrefConstants.STORIES_THUMBNAIL_STYLE, null) ?: return ThumbnailStyle.RIGHT_LARGE
            return ThumbnailStyle.entries.firstOrNull { it.name == raw } ?: ThumbnailStyle.RIGHT_LARGE
        }
    }
}

private class DiscoveryStoryRowHolder(
    val container: FrameLayout,
    val views: StoryRowViews,
) {
    val pieces = StoryRowPieces()
    var bindKey: String = ""
    var boundThumbnailStyle: ThumbnailStyle = ThumbnailStyle.OFF
    var thumbLoader: PhotoToLoad? = null
    var lastThumbView: ImageView? = null
    var lastThumbUrl: String? = null
    var emblemLoader: PhotoToLoad? = null
    var lastEmblemUrl: String? = null
}

private fun createStoryRowViews(row: View): StoryRowViews =
    StoryRowViews(
        row = row,
        canvas = row.findViewById(R.id.story_item_canvas),
        barOne = row.findViewById(R.id.story_item_favicon_borderbar_1),
        barTwo = row.findViewById(R.id.story_item_favicon_borderbar_2),
        dot = row.findViewById(R.id.story_item_inteldot),
        bylineIcon = row.findViewById(R.id.story_item_feedicon),
        byline = row.findViewById(R.id.story_item_feedtitle),
        bylineTime = row.findViewById(R.id.story_item_byline_time),
        title = row.findViewById(R.id.story_item_title),
        preview = row.findViewById(R.id.story_item_content),
        oldMetadata = row.findViewById(R.id.story_item_metadata),
        saved = row.findViewById(R.id.story_item_saved_icon),
        shared = row.findViewById(R.id.story_item_shared_icon),
        borderTop = row.findViewById(R.id.story_item_border_top),
        borderBottom = row.findViewById(R.id.story_item_border_bottom),
        thumbLeft = row.findViewById(R.id.story_item_thumbnail_left),
        thumbRight = row.findViewById(R.id.story_item_thumbnail_right),
    )

private fun bindDiscoveryStoryRow(
    holder: DiscoveryStoryRowHolder,
    themedContext: Context,
    rowStyle: StoryRowStyle,
    snapshot: StoryRowPreferenceSnapshot,
    theme: ThemeValue,
    feed: DiscoveryFeed,
    story: DiscoveryStory,
    titleText: String,
    authorText: String?,
    previewText: String,
    timestampMillis: Long?,
    index: Int,
    isLast: Boolean,
    fallbackWidthPx: Int,
    iconLoader: ImageLoader,
    thumbnailLoader: ImageLoader,
) {
    val views = holder.views
    val layout = snapshot.layout
    val spacingStyle = snapshot.spacingStyle
    val baseThumbnailStyle = snapshot.thumbnailStyle
    val typography = StoryRowTypography.forScale(snapshot.textSize)
    val rowLayouts = rowStyle.layouts
    val nowMillis = System.currentTimeMillis()
    val boundKey = "${feed.url}|${story.hash.ifBlank { story.permalink.ifBlank { story.title } }}|$index"
    holder.bindKey = boundKey
    holder.boundThumbnailStyle = baseThumbnailStyle

    // Flat layouts stay transparent so they sit seamlessly on the Discover card surface.
    if (!layout.isBlock) {
        views.row.background = null
    }

    val feedColor = parseFeedColor(feed.faviconFade.ifBlank { feed.faviconColor }, StoryRowLayoutPalette.SITE_FALLBACK)
    views.barOne.setBackgroundColor(parseFeedColor(feed.faviconColor, feedColor))
    views.barTwo.setBackgroundColor(parseFeedColor(feed.faviconFade, AndroidColor.LTGRAY))

    views.dot.setImageResource(
        if (layout == StoryRowLayout.INBOX) R.drawable.ic_indicator_inbox_unread else R.drawable.ic_indicator_unread,
    )
    views.dot.imageAlpha = 255
    views.saved.visibility = View.GONE
    views.shared.visibility = View.GONE
    views.oldMetadata.visibility = View.GONE
    views.bylineIcon.visibility = View.GONE

    views.title.text = titleText

    val sideThumbnailStyle =
        when {
            layout.image != StoryRowImage.SIDE -> ThumbnailStyle.OFF
            layout != StoryRowLayout.DATELINE && layout != StoryRowLayout.BLOCK -> baseThumbnailStyle
            baseThumbnailStyle == ThumbnailStyle.LEFT_SMALL -> ThumbnailStyle.RIGHT_SMALL
            baseThumbnailStyle == ThumbnailStyle.LEFT_LARGE -> ThumbnailStyle.RIGHT_LARGE
            else -> baseThumbnailStyle
        }
    val imageUrl = story.imageUrl.takeIf(String::isNotBlank)
    val hasSideThumbnail = !sideThumbnailStyle.isOff() && imageUrl != null
    val showRightThumbnail = hasSideThumbnail && sideThumbnailStyle.isRight()

    if (snapshot.previewStyle != StoryContentPreviewStyle.NONE && layout != StoryRowLayout.COVER) {
        views.title.maxLines = 3
        views.preview.maxLines =
            when (snapshot.previewStyle) {
                StoryContentPreviewStyle.LARGE -> 6
                StoryContentPreviewStyle.MEDIUM -> 4
                StoryContentPreviewStyle.SMALL -> if (spacingStyle == SpacingStyle.COMPACT) 1 else 2
                StoryContentPreviewStyle.NONE -> 0
            }
        if (previewText.isNotEmpty()) {
            views.preview.visibility = View.VISIBLE
            views.preview.text = previewText
        } else {
            views.preview.text = ""
            views.preview.visibility = View.GONE
        }
    } else {
        views.title.maxLines = if (layout == StoryRowLayout.COVER) 3 else 6
        views.preview.text = ""
        views.preview.visibility = View.GONE
    }

    val contentEndPadding =
        spacingStyle.getStoryContentRightPadding(
            themedContext,
            if (showRightThumbnail) sideThumbnailStyle else ThumbnailStyle.OFF,
        )
    val titleVerticalPadding = spacingStyle.getStoryTitleVerticalPadding(themedContext)
    views.title.setPaddingRelative(
        views.title.paddingStart,
        titleVerticalPadding,
        contentEndPadding,
        titleVerticalPadding,
    )
    val contentVerticalPadding = spacingStyle.getStoryContentVerticalPadding(themedContext)
    views.preview.setPaddingRelative(
        views.preview.paddingStart,
        views.preview.paddingTop,
        contentEndPadding,
        contentVerticalPadding,
    )

    val verticalContainerMargin = spacingStyle.getStoryContainerMargin(themedContext)
    val largeWidthPx = themedContext.resources.getDimensionPixelSize(R.dimen.thumbnails_size)
    val smallWidthPx = themedContext.resources.getDimensionPixelSize(R.dimen.thumbnails_small_width)
    val smallMinHeightPx = themedContext.resources.getDimensionPixelSize(R.dimen.thumbnails_small_min_height)
    val rowWidth = holder.container.width.takeIf { it > 0 } ?: fallbackWidthPx

    val thumbLeft = views.thumbLeft
    val thumbRight = views.thumbRight
    var activeThumbView: StoryThumbnailView? = null
    if (hasSideThumbnail && thumbLeft != null && thumbRight != null) {
        val target = if (sideThumbnailStyle.isLeft()) thumbLeft else thumbRight
        val other = if (sideThumbnailStyle.isLeft()) thumbRight else thumbLeft
        other.visibility = View.GONE
        other.setImageBitmap(null)
        val thumbSizeGuess =
            target.measuredHeight.takeIf { it > 0 }
                ?: if (sideThumbnailStyle.isSmall()) smallWidthPx else largeWidthPx
        if (bindThumbnail(holder, thumbnailLoader, target, imageUrl!!, thumbSizeGuess)) {
            target.visibility = View.VISIBLE
        }
        target.imageAlpha = 255
        target.setThumbnailStyle(sideThumbnailStyle)
        activeThumbView = target

        val params = target.layoutParams as RelativeLayout.LayoutParams
        val verticalMargin = verticalContainerMargin + UIUtils.dp2px(themedContext, 2)
        val sideMargin = UIUtils.dp2px(themedContext, 8)
        val thumbLayout = sideThumbnailStyle.storyRowLayout(largeWidthPx, smallWidthPx, verticalMargin, sideMargin)

        params.removeRule(RelativeLayout.ALIGN_BOTTOM)
        params.removeRule(RelativeLayout.CENTER_VERTICAL)
        params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
        params.removeRule(RelativeLayout.ALIGN_PARENT_BOTTOM)

        val hasSetShape = rowStyle.applyImageShape(target, params, sideThumbnailStyle.isSmall(), thumbLayout.widthPx)
        if (!hasSetShape) {
            when (thumbLayout.verticalMode) {
                StoryRowThumbnailVerticalMode.CENTERED -> {
                    params.addRule(RelativeLayout.CENTER_VERTICAL)
                    val verticalInsetPx = UIUtils.dp2px(themedContext, 8)
                    val existingHeight = views.row.height
                    val initialHeight =
                        if (existingHeight > 0) {
                            centeredThumbnailHeight(existingHeight, verticalInsetPx, smallMinHeightPx, thumbLayout.rowHeightFraction)
                        } else {
                            smallMinHeightPx
                        }
                    target.setExpandedLayout(
                        thumbLayout.widthPx,
                        initialHeight,
                        thumbLayout.startMarginPx,
                        thumbLayout.topMarginPx,
                        thumbLayout.endMarginPx,
                        thumbLayout.bottomMarginPx,
                    )
                    views.row.doOnLayout { rowView ->
                        if (holder.bindKey != boundKey || holder.boundThumbnailStyle != baseThumbnailStyle) return@doOnLayout
                        val targetHeight =
                            centeredThumbnailHeight(rowView.height, verticalInsetPx, smallMinHeightPx, thumbLayout.rowHeightFraction)
                        target.setExpandedLayout(
                            thumbLayout.widthPx,
                            targetHeight,
                            thumbLayout.startMarginPx,
                            thumbLayout.topMarginPx,
                            thumbLayout.endMarginPx,
                            thumbLayout.bottomMarginPx,
                        )
                        if (target.height != targetHeight) {
                            target.post {
                                if (holder.bindKey == boundKey && holder.boundThumbnailStyle == baseThumbnailStyle) {
                                    target.requestLayout()
                                }
                            }
                        }
                    }
                }
                StoryRowThumbnailVerticalMode.MATCH_ROW_HEIGHT -> {
                    params.addRule(RelativeLayout.ALIGN_PARENT_TOP)
                    params.addRule(RelativeLayout.ALIGN_PARENT_BOTTOM)
                    target.setExpandedLayout(
                        thumbLayout.widthPx,
                        0,
                        thumbLayout.startMarginPx,
                        thumbLayout.topMarginPx,
                        thumbLayout.endMarginPx,
                        thumbLayout.bottomMarginPx,
                    )
                }
            }
        }
    } else {
        if (layout.image == StoryRowImage.SIDE) {
            cancelThumbnailLoad(holder, thumbnailLoader)
        }
        thumbLeft?.apply {
            visibility = View.GONE
            setImageBitmap(null)
        }
        thumbRight?.apply {
            visibility = View.GONE
            setImageBitmap(null)
        }
    }

    val wideImage = rowLayouts.wideImage(views, layout, typography)
    if (wideImage != null) {
        if (!baseThumbnailStyle.isOff() && imageUrl != null) {
            val wideSizeGuess = wideImage.measuredWidth.takeIf { it > 0 } ?: rowWidth
            if (bindThumbnail(holder, thumbnailLoader, wideImage, imageUrl, wideSizeGuess)) {
                wideImage.visibility = View.VISIBLE
            } else if (wideImage.visibility != View.VISIBLE) {
                wideImage.visibility = wideImage.missingVisibility
            }
            wideImage.imageAlpha = 255
        } else {
            cancelThumbnailLoad(holder, thumbnailLoader)
            wideImage.setImageDrawable(null)
            wideImage.visibility = wideImage.missingVisibility
        }
    }

    val emblem = rowLayouts.emblem(views, layout, typography, verticalContainerMargin)
    if (emblem != null) {
        bindEmblem(holder, iconLoader, emblem, discoveryFeedFaviconUrl(feed))
    } else {
        cancelEmblemLoad(holder, iconLoader)
    }

    // DiscoveryStoryTitleRow.kt binds rows in single-feed mode so the site title is not repeated below the card header.
    val pieces = holder.pieces
    pieces.siteColor = feedColor
    pieces.siteTitle = null
    pieces.siteDomain = StoryHeaderFacts.siteDomain(feed.link.ifBlank { feed.url }).takeIf(String::isNotEmpty)
    pieces.tags = story.tags.takeIf { it.isNotEmpty() }?.toTypedArray()
    pieces.timestamp = timestampMillis ?: 0L
    pieces.number = index + 1
    val sideImageWidth =
        if (activeThumbView?.visibility == View.VISIBLE) {
            if (sideThumbnailStyle.isSmall()) smallWidthPx else largeWidthPx
        } else {
            0
        }
    pieces.textWidth = (rowWidth - sideImageWidth - UIUtils.dp2px(themedContext, 48)).coerceAtLeast(0)

    val timeText =
        timestampMillis?.let { millis ->
            when (layout) {
                StoryRowLayout.TERMINAL -> rowLayouts.facts.stamp(millis, nowMillis)
                StoryRowLayout.DATELINE -> null
                else -> StoryUtils.formatShortDate(themedContext, millis)
            }
        }

    rowStyle.apply(
        views = views,
        parts = StoryRowByline(site = null, author = authorText, time = timeText),
        typography = typography,
        spacing = spacingStyle,
        isRead = false,
        feedColor = feedColor,
        layout = layout,
        pieces = pieces,
        theme = theme,
    )

    // Avoid showing the Unix epoch clock in Dateline when a preview headline has no timestamp.
    if (layout == StoryRowLayout.DATELINE && timestampMillis == null) {
        views.clockLead?.visibility = View.GONE
        views.clockRest?.visibility = View.GONE
    }

    // DiscoveryStoryTitleRows draws full-width Compose HorizontalDividers for standard rules instead of XML hairlines.
    views.borderTop.visibility = View.GONE
    views.borderBottom.visibility = View.GONE
    if (isLast && views.canvas.rule != StoryRowCanvas.Rule.NONE) {
        views.canvas.rule = StoryRowCanvas.Rule.NONE
        views.canvas.invalidate()
    }

    val unreadHeading = StoryRowPalette.storyTitleArgb(theme, false)
    val unreadMetadata = StoryRowPalette.metadataArgb(theme, false)
    val unreadFeed = StoryRowPalette.feedTitleArgb(theme, false)
    val unreadColors = StoryRowStyle.RowColors(unreadFeed, unreadMetadata, unreadHeading)
    val isCover = layout == StoryRowLayout.COVER
    val bylineColor =
        if (isCover) {
            StoryRowLayoutPalette.COVER_META
        } else {
            rowStyle.textColor("st_mcolor", unreadColors, unreadColors, isRead = false)
        }
    val titleColor =
        if (isCover) {
            StoryRowLayoutPalette.COVER_TITLE
        } else {
            rowStyle.textColor("st_color", unreadColors, unreadColors, isRead = false)
        }
    val previewColor = rowStyle.textColor("st_pcolor", unreadColors, unreadColors, isRead = false)
    views.byline.setTextColor(bylineColor)
    views.bylineTime.setTextColor(bylineColor)
    views.title.setTextColor(titleColor)
    views.preview.setTextColor(previewColor)
    views.byline.alpha = 1f
    views.bylineTime.alpha = 1f
    views.title.alpha = 1f
    views.preview.alpha = 1f
    views.barOne.background?.alpha = 255
    views.barTwo.background?.alpha = 255
    rowLayouts.applyReadState(views, theme, isRead = false, titleColor = titleColor, bylineColor = bylineColor, siteTypeface = rowStyle.siteTypeface())
}

private fun centeredThumbnailHeight(
    rowHeight: Int,
    verticalInsetPx: Int,
    minHeightPx: Int,
    fraction: Float,
): Int {
    val maxAllowed = (rowHeight - verticalInsetPx).coerceAtLeast(1)
    val scaled = (rowHeight * fraction).roundToInt()
    return if (maxAllowed >= minHeightPx) scaled.coerceIn(minHeightPx, maxAllowed) else maxAllowed
}

private fun bindThumbnail(
    holder: DiscoveryStoryRowHolder,
    thumbnailLoader: ImageLoader,
    target: ImageView,
    url: String,
    size: Int,
): Boolean {
    if (holder.lastThumbView === target && holder.lastThumbUrl == url && holder.thumbLoader?.cancel == false) {
        return false
    }
    holder.thumbLoader?.cancel = true
    holder.lastThumbView?.takeIf { it !== target }?.let(thumbnailLoader::cancel)
    target.setImageBitmap(null)
    holder.thumbLoader = thumbnailLoader.displayImage(url, target, size, true)
    holder.lastThumbView = target
    holder.lastThumbUrl = url
    return true
}

private fun cancelThumbnailLoad(
    holder: DiscoveryStoryRowHolder,
    thumbnailLoader: ImageLoader,
) {
    holder.thumbLoader?.cancel = true
    holder.thumbLoader = null
    holder.lastThumbView?.let(thumbnailLoader::cancel)
    holder.views.thumbLeft?.let(thumbnailLoader::cancel)
    holder.views.thumbRight?.let(thumbnailLoader::cancel)
    holder.views.image?.let(thumbnailLoader::cancel)
    holder.lastThumbView = null
    holder.lastThumbUrl = null
}

private fun bindEmblem(
    holder: DiscoveryStoryRowHolder,
    iconLoader: ImageLoader,
    target: ImageView,
    url: String,
) {
    if (holder.lastEmblemUrl == url && target.tag == url) return
    holder.emblemLoader?.cancel = true
    target.tag = url
    holder.lastEmblemUrl = url
    target.setImageResource(R.drawable.ic_world)
    holder.emblemLoader = if (url.isNotBlank()) iconLoader.displayImage(url, target) else null
}

private fun cancelEmblemLoad(
    holder: DiscoveryStoryRowHolder,
    iconLoader: ImageLoader,
) {
    holder.emblemLoader?.cancel = true
    holder.emblemLoader = null
    holder.views.emblem?.let(iconLoader::cancel)
    holder.lastEmblemUrl = null
}

// DiscoveryStoryTitleRow.kt mirrors StoryRowLayoutStyle.decorate's hairline rule across all row layouts.
internal fun layoutUsesStandardDivider(layout: StoryRowLayout): Boolean =
    !layout.isBlock &&
        layout != StoryRowLayout.QUIET &&
        layout != StoryRowLayout.DATELINE &&
        layout != StoryRowLayout.TERMINAL &&
        layout != StoryRowLayout.GAZETTE

internal fun isStoryRowPreferenceKey(key: String): Boolean =
    key.startsWith("st_") ||
        key == PrefConstants.STORIES_SHOW_PREVIEWS_STYLE ||
        key == PrefConstants.STORIES_THUMBNAIL_STYLE ||
        key == PrefConstants.PREFERENCE_LIST_TEXT_SIZE ||
        key == PrefConstants.SPACING_STYLE ||
        key == "story_list_text_size" ||
        key == "story_list_spacing_style"

internal fun parseFeedColor(
    hex: String?,
    fallback: Int,
): Int {
    val cleaned = normalizeFeedColorHex(hex)
    if (cleaned.isEmpty()) return fallback
    return try {
        AndroidColor.parseColor("#$cleaned")
    } catch (_: IllegalArgumentException) {
        fallback
    }
}

@StyleRes
private fun themeResFor(theme: ThemeValue): Int =
    when (theme) {
        ThemeValue.SEPIA -> R.style.NewsBlurSepiaTheme
        ThemeValue.DARK -> R.style.NewsBlurDarkTheme
        ThemeValue.BLACK -> R.style.NewsBlurBlackTheme
        else -> R.style.NewsBlurTheme
    }

private fun selectionFillColor(theme: ThemeValue): Color =
    when (theme) {
        ThemeValue.SEPIA -> Color(0x1F54833F)
        ThemeValue.DARK -> Color(0x246AA84F)
        ThemeValue.BLACK -> Color(0x286AA84F)
        else -> Color(0x1C588B43)
    }

private fun selectionStrokeColor(theme: ThemeValue): Color =
    when (theme) {
        ThemeValue.SEPIA -> Color(0x7354833F)
        ThemeValue.DARK -> Color(0x806AA84F)
        ThemeValue.BLACK -> Color(0x886AA84F)
        else -> Color(0x73588B43)
    }
