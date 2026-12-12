package com.newsblur.organize.ai

import android.widget.ImageView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.OrganizePalette
import com.newsblur.domain.CustomIcon
import com.newsblur.network.APIConstants
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.ImageLoader

/**
 * ReorganizeIcons.kt: the icons the review draws beside sites and folders, from the app's own data as the web's
 * make_site_icon and make_folder_icon draw them from the page's: a site's custom icon or favicon, a suggested site's
 * favicon from the proposal's suggested_feeds, a folder's custom icon under the path it has now, the preset icon the
 * proposal gives a folder, and a house for the top level.
 */
class ReorganizeIconSource(
    val loader: ImageLoader,
    val favicons: Map<Int, String>,
    val suggested: Map<Int, SuggestedFeed>,
)

val LocalReorganizeIcons = staticCompositionLocalOf<ReorganizeIconSource?> { null }

/**
 * Whether the folder paths drawn are the team's, below its top level folder (Team folders in ReorganizeTab.kt). The
 * app keeps folder icons under the paths of the reader's own feed list, where those paths can name a folder of the
 * reader's own, so a team folder draws the plain folder icon.
 */
val LocalReorganizeTeamPaths = staticCompositionLocalOf { false }

@Composable
fun SiteIcon(
    feedId: Int,
    size: Dp = 16.dp,
) {
    val custom = remember(feedId) { BlurDatabaseHelper.getFeedIcon(feedId.toString()) }
    if (custom != null && custom.isValid) {
        CustomIconImage(custom, size)
        return
    }
    val source = LocalReorganizeIcons.current
    val url =
        source?.favicons?.get(feedId)
            ?: source?.suggested?.get(feedId)?.faviconUrl?.takeIf { it.isNotBlank() }
            ?: APIConstants.buildUrl(APIConstants.PATH_FEED_FAVICON_URL) + feedId
    val sizePx = with(LocalDensity.current) { size.roundToPx() }
    if (source == null) {
        Image(painterResource(R.drawable.ic_world), null, Modifier.size(size))
        return
    }
    AndroidView(
        modifier = Modifier.size(size).clip(RoundedCornerShape(2.dp)),
        factory = { ImageView(it).apply { scaleType = ImageView.ScaleType.FIT_CENTER } },
        update = { view ->
            if (view.tag != url) {
                view.tag = url
                view.setImageResource(R.drawable.ic_world)
                source.loader.displayImage(url, view, sizePx, false)
            }
        },
    )
}

/** A folder as it is now: its custom icon, a house for the top level, or the folder icon for a new one. */
@Composable
fun FolderIcon(
    folder: ReviewFolder?,
    palette: OrganizePalette.Colors,
    size: Dp = 16.dp,
) {
    if (folder?.isTop == true) {
        Icon(Icons.Rounded.Home, null, Modifier.size(size), tint = palette.textMuted)
        return
    }
    val path = folder?.takeIf { !it.isNew }?.let { folderIdPath(it.id) }
    LocalFolderIcon(path, palette, size)
}

/** A folder's icon as it will be: the preset the proposal gives it while that icon is on, else as it is now. */
@Composable
fun ReviewFolderIcon(
    folder: ReviewFolder?,
    iconState: String?,
    palette: OrganizePalette.Colors,
    size: Dp = 16.dp,
) {
    val icon = folder?.icon
    if (icon == null || iconState != "new") {
        FolderIcon(folder, palette, size)
        return
    }
    val preset =
        remember(icon) {
            CustomIcon().apply {
                iconType = CustomIcon.TYPE_PRESET
                iconData = icon.icon
                iconSet = icon.set
                iconColor = icon.color
            }
        }
    CustomIconImage(preset, size) { LocalFolderIcon(null, palette, size) }
}

/** The setup list's folder by its path, with the reader's own icon for it when it has one. */
@Composable
fun LocalFolderIcon(
    path: List<String>?,
    palette: OrganizePalette.Colors,
    size: Dp = 16.dp,
) {
    val team = LocalReorganizeTeamPaths.current
    val custom =
        remember(path, team) {
            path?.takeIf { it.isNotEmpty() && !team }?.let { BlurDatabaseHelper.getFolderIcon(it.joinToString(" ▸ ")) }
        }
    val fallback = @Composable { Image(painterResource(R.drawable.ic_folder_closed), null, Modifier.size(size)) }
    if (custom != null && custom.isValid) CustomIconImage(custom, size, fallback) else fallback()
}

@Composable
private fun CustomIconImage(
    icon: CustomIcon,
    size: Dp,
    fallback: @Composable () -> Unit = { Image(painterResource(R.drawable.ic_world), null, Modifier.size(size)) },
) {
    val context = LocalContext.current
    val sizePx = with(LocalDensity.current) { size.roundToPx() }
    val bitmap = remember(icon, sizePx) { CustomIconRenderer.renderIcon(context, icon, sizePx) }
    if (bitmap == null) {
        fallback()
        return
    }
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Image(bitmap.asImageBitmap(), null, Modifier.size(size))
    }
}
