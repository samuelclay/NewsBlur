package com.newsblur.team

import android.media.ExifInterface
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.domain.CustomIcon
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.util.Base64
import java.util.UUID
import java.util.concurrent.Executors

/**
 * TeamFolderIcons.kt: a team folder's icon in the shape the server takes and gives (apps/reader/views.py
 * _clean_icon_payload) and the feed list draws (util/CustomIconRenderer.java): a preset of an icon set with its color,
 * an emoji, or an uploaded image. type is never "none": no icon is null.
 */
data class TeamFolderIcon(
    val type: String,
    val data: String,
    val color: String? = null,
    val set: String? = null,
) {
    /**
     * A preset with no color of its own, which the web picks as #000000, is drawn in the theme's text color, as the
     * web's team dialog draws it (reader_team.js make_folder_icon), so it reads in the dark themes too.
     */
    val takesTextColor: Boolean get() = type == CustomIcon.TYPE_PRESET && (color == null || color == NO_COLOR)

    fun toCustomIcon(): CustomIcon =
        CustomIcon().also {
            it.iconType = type
            it.iconData = data
            it.iconColor = color
            it.iconSet = set
        }

    companion object {
        /** The color the web gives a preset picked with no color of its own (reader_team.js pick_folder_icon). */
        const val NO_COLOR = "#000000"

        /** The icon a folder's payload names, null for none. */
        fun from(icon: CustomIcon?): TeamFolderIcon? {
            val type = icon?.iconType?.takeIf { it.isNotEmpty() && it != CustomIcon.TYPE_NONE } ?: return null
            val data = icon.iconData?.takeIf { it.isNotEmpty() } ?: return null
            return TeamFolderIcon(type, data, icon.iconColor?.takeIf { it.isNotEmpty() }, icon.iconSet?.takeIf { it.isNotEmpty() })
        }
    }
}

/** What Save sends: an icon of the chooser's own (null for the plain one), or an image for the server to make into one. */
sealed interface TeamFolderIconChoice {
    data class Icon(
        val icon: TeamFolderIcon?,
    ) : TeamFolderIconChoice

    class Image(
        val png: ByteArray,
    ) : TeamFolderIconChoice
}

/**
 * TeamFolderIcons.kt: what the icon chooser's picks make of the icon being chosen, as the web's team folder settings
 * apply the icon picker's choices (reader_team.js pick_folder_icon): a preset or an emoji keeps the color picked, and
 * a color picked with no icon yet gives the open folder in that color.
 */
object TeamFolderIconRules {
    const val OUTLINE = CustomIcon.ICON_SET_LUCIDE
    const val FILLED = CustomIcon.ICON_SET_HEROICONS

    /** The longest side of an image made into an icon; the server then makes a 128 point square of it. */
    const val IMAGE_SIDE = 256

    fun preset(
        name: String,
        set: String,
        current: TeamFolderIcon?,
    ): TeamFolderIcon = TeamFolderIcon(CustomIcon.TYPE_PRESET, name, current?.color ?: TeamFolderIcon.NO_COLOR, set)

    fun emoji(
        emoji: String,
        current: TeamFolderIcon?,
    ): TeamFolderIcon = TeamFolderIcon(CustomIcon.TYPE_EMOJI, emoji, current?.color ?: TeamFolderIcon.NO_COLOR)

    fun color(
        color: String,
        current: TeamFolderIcon?,
    ): TeamFolderIcon = current?.copy(color = color) ?: TeamFolderIcon(CustomIcon.TYPE_PRESET, "folder-open", color, OUTLINE)

    /**
     * What the server keeps of an icon (apps/reader/views.py _clean_icon_payload): an emoji or an image keeps no color
     * or icon set. A color picked over an emoji is kept for the next preset picked, as the web's picker keeps it, but
     * changes nothing the folder would show.
     */
    fun kept(icon: TeamFolderIcon?): TeamFolderIcon? =
        if (icon != null && (icon.type == CustomIcon.TYPE_EMOJI || icon.type == CustomIcon.TYPE_UPLOAD)) {
            TeamFolderIcon(icon.type, icon.data)
        } else {
            icon
        }

    /**
     * What a folder shows while a choice goes to the server (TeamFoldersPane.kt): the icon as the server keeps it, or
     * the image as the upload it becomes.
     */
    fun shown(choice: TeamFolderIconChoice): TeamFolderIcon? =
        when (choice) {
            is TeamFolderIconChoice.Icon -> kept(choice.icon)
            is TeamFolderIconChoice.Image -> upload(choice.png)
        }

    fun upload(png: ByteArray): TeamFolderIcon = TeamFolderIcon(CustomIcon.TYPE_UPLOAD, Base64.getEncoder().encodeToString(png))

    /** What the team's own endpoint takes for a chosen icon, the web's save_folder_icon; null sends the plain one. */
    fun params(icon: TeamFolderIcon?): List<Pair<String, String>> =
        listOf(
            "icon_type" to (icon?.type ?: CustomIcon.TYPE_NONE),
            "icon_data" to icon?.data.orEmpty(),
            "icon_color" to icon?.color.orEmpty(),
            "icon_set" to (icon?.set ?: OUTLINE),
        )

    /**
     * The power of two an image is decoded down by so its longest side is still at least IMAGE_SIDE, so a camera photo
     * is never decoded whole (BitmapFactory.Options.inSampleSize).
     */
    fun sampleSize(
        width: Int,
        height: Int,
    ): Int {
        var sample = 1
        while (maxOf(width, height) / (sample * 2) >= IMAGE_SIDE) sample *= 2
        return sample
    }

    /** The size an image is drawn at for the icon: its longest side IMAGE_SIDE at most, its shape kept. */
    fun fitted(
        width: Int,
        height: Int,
    ): Pair<Int, Int> {
        val longest = maxOf(width, height)
        if (longest <= IMAGE_SIDE || width <= 0 || height <= 0) return width to height
        return (width * IMAGE_SIDE / longest).coerceAtLeast(1) to (height * IMAGE_SIDE / longest).coerceAtLeast(1)
    }

    /**
     * A photo as it was taken, from its pixels as the camera stored them and its EXIF orientation (TIFF tag 274, read
     * with android.media.ExifInterface): turned a quarter, a half or three quarters, mirrored, or both, so the icon is
     * upright and unmirrored. The four orientations that turn it a quarter swap its sides. Any other value leaves it as
     * stored. TeamFolderIconChooser.kt applies it where the decoder doesn't, before Android 9.
     */
    fun upright(
        image: TeamIconPixels,
        orientation: Int,
    ): TeamIconPixels {
        val width = image.width
        val height = image.height
        val swapped =
            orientation == ExifInterface.ORIENTATION_TRANSPOSE ||
                orientation == ExifInterface.ORIENTATION_ROTATE_90 ||
                orientation == ExifInterface.ORIENTATION_TRANSVERSE ||
                orientation == ExifInterface.ORIENTATION_ROTATE_270
        val shownWidth = if (swapped) height else width
        val shown = IntArray(image.pixels.size)
        for (y in 0 until height) {
            for (x in 0 until width) {
                // TeamFolderIcons.kt: where the stored pixel at (x, y) goes in the photo as it was taken.
                val (toX, toY) =
                    when (orientation) {
                        ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> (width - 1 - x) to y
                        ExifInterface.ORIENTATION_ROTATE_180 -> (width - 1 - x) to (height - 1 - y)
                        ExifInterface.ORIENTATION_FLIP_VERTICAL -> x to (height - 1 - y)
                        ExifInterface.ORIENTATION_TRANSPOSE -> y to x
                        ExifInterface.ORIENTATION_ROTATE_90 -> (height - 1 - y) to x
                        ExifInterface.ORIENTATION_TRANSVERSE -> (height - 1 - y) to (width - 1 - x)
                        ExifInterface.ORIENTATION_ROTATE_270 -> y to (width - 1 - x)
                        else -> x to y
                    }
                shown[toY * shownWidth + toX] = image.pixels[y * width + x]
            }
        }
        return TeamIconPixels(shownWidth, if (swapped) width else height, shown)
    }
}

/** An image's pixels row by row, as Bitmap.getPixels gives them, so turning a photo upright is checked off a device. */
class TeamIconPixels(
    val width: Int,
    val height: Int,
    val pixels: IntArray,
)

/**
 * TeamFolderIcons.kt: the choice being made in the icon chooser (TeamFolderIconChooser.kt), kept apart from drawing so
 * Test_TeamFolders.kt can check it. Every pick is a new choice. The draft is the folder's own icon until something is
 * picked, then an icon picked (preset, emoji or color), a photo loading (its choice number taken, the icon before it
 * still showing), or a photo applied (its PNG, which Save sends, and the copy it is kept as, TeamIconPhotoCopies). What
 * a photo's load gives is used only while it is still the newest choice. A chooser made again after the team dialog
 * was (TeamFoldersPane.kt saveIconChooser) starts from the icon the one before had picked (picked), or from the copy of
 * its photo (kept), which TeamIconChooserPhotos reads back.
 */
class TeamFolderIconDraft(
    val current: TeamFolderIcon?,
    picked: TeamFolderIcon? = null,
    kept: String? = null,
) {
    enum class PhotoOutcome { APPLIED, UNREADABLE, STALE }

    var icon: TeamFolderIcon? = picked ?: current
        private set

    /** The PNG of the photo picked, which Save sends. */
    var image: ByteArray? = null
        private set

    /**
     * The copy the photo picked is kept as, whole on disk: the photo applied's, or, for a chooser made again, the copy
     * of its photo still to be read back (image null until it is). Null when the pick is no photo, or its copy could
     * not be written.
     */
    var copy: String? = kept
        private set

    private var choice = 0

    /**
     * The icon a chooser made again needs to show these picks, as it is, so a color picked over an emoji still goes to
     * the next preset. Null when nothing was picked, or the pick is a photo (copy names it).
     */
    fun picked(): TeamFolderIcon? {
        if (image != null || copy != null) return null
        return icon?.takeIf { it != current }
    }

    /**
     * Whether Save would change the folder: a photo picked, or an icon the server keeps differently from the folder's
     * own. A color tapped over an emoji changes nothing the server keeps, so Save stays off for it.
     */
    val changed: Boolean get() = image != null || TeamFolderIconRules.kept(icon) != TeamFolderIconRules.kept(current)

    /**
     * The icon a pick builds on: a photo picked has no color or name to keep, including one whose copy is still being
     * read back (copy set, the folder's own icon showing meanwhile), so a color tapped then starts from the default
     * preset, as it does once the photo shows.
     */
    val base: TeamFolderIcon? get() = icon?.takeIf { copy == null && it.type != CustomIcon.TYPE_UPLOAD }

    fun pickColor(color: String) = pick(TeamFolderIconRules.color(color, base))

    fun pickPreset(
        name: String,
        set: String,
    ) = pick(TeamFolderIconRules.preset(name, set, base))

    fun pickEmoji(emoji: String) = pick(TeamFolderIconRules.emoji(emoji, base))

    /** A photo was picked: every choice before it is out of date, and its load answers with the number this gives. */
    fun startPhoto(): Int {
        choice += 1
        return choice
    }

    /** What a photo's load gave, the icon's PNG or null, and the copy it was kept as, used only while its choice is still the newest one. */
    fun finishPhoto(
        png: ByteArray?,
        choice: Int,
        copy: String? = null,
    ): PhotoOutcome {
        if (choice != this.choice) return PhotoOutcome.STALE
        if (png == null) return PhotoOutcome.UNREADABLE
        image = png
        icon = TeamFolderIconRules.upload(png)
        this.copy = copy
        return PhotoOutcome.APPLIED
    }

    /** The copy a chooser made again came back with, read back: its photo applied, while that copy is still the pick. */
    fun keptRead(png: ByteArray) {
        image = png
        icon = TeamFolderIconRules.upload(png)
    }

    /** The copy a chooser made again came back with could not be read back: the pick goes back to the icon before it. */
    fun keptLost() {
        copy = null
    }

    /** What Save sends: the photo picked, or the icon chosen as the server keeps it. */
    fun choiceToSave(): TeamFolderIconChoice {
        val png = image ?: return TeamFolderIconChoice.Icon(TeamFolderIconRules.kept(icon))
        return TeamFolderIconChoice.Image(png)
    }

    private fun pick(picked: TeamFolderIcon) {
        choice += 1
        icon = picked
        image = null
        copy = null
    }
}

/** One category of preset icons, by their names in the icon set. */
data class TeamIconCategory(
    @StringRes val label: Int,
    val items: List<String>,
)

/** One category of emoji, each with the English name the filter matches, as the web's picker has them. label 0 goes on from the one before. */
data class TeamEmojiCategory(
    @StringRes val label: Int,
    val items: List<Pair<String, String>>,
)

/**
 * TeamFolderIcons.kt: the web picker's icons, emoji and colors, in its order (media/js/newsblur/common/icon_picker.js
 * PRESET_ICON_CATEGORIES, FILLED_ICON_CATEGORIES, EMOJI_CATEGORIES, COLOR_PALETTE). Every icon named here is bundled
 * in assets/icons, which Test_TeamFolders.kt checks.
 *
 * The four lists are tables: names several to a row, as icon_picker.js has them, and the colors twelve to a row, as the
 * chooser draws them (COLOR_COLUMNS). ktlint's rule of one argument a line, and for the colors its line length, would
 * undo that, so those rules are suppressed on these lists alone.
 */
object TeamFolderIconPalette {
    @Suppress("ktlint:standard:argument-list-wrapping")
    val outline: List<TeamIconCategory> =
        listOf(
            TeamIconCategory(
                R.string.team_icon_category_files,
                listOf(
                    "folder", "folder-open", "folder-archive", "folder-check", "folder-cog", "folder-heart", "folder-minus",
                    "folder-plus", "folders", "file", "file-text", "file-badge", "file-check", "file-cog", "file-lock", "files",
                    "archive", "clipboard", "inbox", "layers",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_places,
                listOf(
                    "home", "house", "building", "building-2", "store", "landmark", "factory", "warehouse", "castle", "church",
                    "hospital", "tent", "mountain", "fence", "school",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_favorites,
                listOf(
                    "star", "heart", "heart-handshake", "bookmark", "flag", "tag", "tags", "award", "crown", "gem", "diamond",
                    "sparkles", "trophy", "medal",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_reading,
                listOf(
                    "book", "book-open", "book-marked", "library", "newspaper", "scroll", "notebook", "graduation-cap", "brain",
                    "kanban", "sticker",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_audio,
                listOf(
                    "music", "headphones", "headset", "mic", "radio", "podcast", "disc", "album", "boom-box", "cassette-tape",
                    "speaker", "drum", "bluetooth", "signal",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_visual,
                listOf(
                    "video", "video-off", "film", "tv", "monitor", "camera", "image", "images", "eye", "eye-off",
                    "picture-in-picture", "youtube",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_games,
                listOf("gamepad-2", "joystick", "dice-5", "puzzle", "drama", "wand", "wand-2", "origami"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_sports,
                listOf("volleyball", "dumbbell", "target", "bike", "trophy", "medal", "thumbs-up"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_travel,
                listOf(
                    "plane", "ship", "sailboat", "rocket", "train", "bus", "car", "tractor", "cable-car", "backpack", "compass",
                    "navigation", "map", "map-pin",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_tech,
                listOf(
                    "code", "terminal", "database", "server", "cpu", "hard-drive", "laptop", "computer", "keyboard", "mouse",
                    "printer", "usb", "wifi", "globe", "rss", "git-merge", "git-branch", "webhook", "scan", "settings",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_nature,
                listOf(
                    "sun", "sun-dim", "sun-snow", "sunrise", "sunset", "moon", "cloud", "umbrella", "tree-pine", "tree-deciduous",
                    "flower-2", "leaf", "clover", "droplets", "snowflake", "wind", "haze", "orbit", "earth",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_animals,
                listOf("bird", "cat", "dog", "fish", "rabbit", "turtle", "bug", "feather", "egg", "baby", "shrimp"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_food,
                listOf(
                    "coffee", "utensils", "chef-hat", "pizza", "sandwich", "croissant", "apple", "banana", "cherry", "citrus",
                    "grape", "carrot", "beef", "drumstick", "soup", "popcorn", "cake", "cookie", "lollipop", "popsicle",
                    "ice-cream-cone", "flame", "wine", "martini", "bottle-wine", "cup-soda", "milk",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_shopping,
                listOf(
                    "shopping-cart", "shopping-bag", "shopping-basket", "gift", "package", "wallet", "credit-card", "coins",
                    "piggy-bank", "box", "briefcase", "ticket", "barcode",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_home,
                listOf("bed", "bath", "lamp", "lamp-ceiling", "lamp-desk", "lamp-floor", "refrigerator", "washing-machine"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_health,
                listOf("stethoscope", "syringe", "thermometer", "thermometer-sun", "test-tube", "microscope"),
            ),
            TeamIconCategory(R.string.team_icon_category_fashion, listOf("shirt", "glasses", "watch")),
            TeamIconCategory(
                R.string.team_icon_category_tools,
                listOf(
                    "hammer", "wrench", "scissors", "ruler", "highlighter", "paintbrush", "palette", "brush", "pen", "pencil-line",
                    "stamp", "key", "lock", "link", "magnet", "plug", "battery", "flashlight", "hourglass", "timer", "clock",
                    "calendar",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_social,
                listOf(
                    "mail", "mailbox", "message-square", "message-circle", "phone", "at-sign", "send", "users", "user", "contact",
                    "hand", "handshake", "megaphone", "share-2",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_status,
                listOf("circle-check", "circle-x", "repeat", "undo", "upload", "search", "trash", "x", "recycle"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_misc,
                listOf(
                    "anchor", "axe", "barrel", "bell", "binoculars", "bone", "candy", "cone", "construction", "fan", "fuel", "hash",
                    "hop", "logs", "milestone", "pin", "satellite", "skull", "slice", "sword", "table", "telescope",
                    "traffic-cone", "vegan", "weight", "wheat", "zap", "atom", "dna", "hexagon", "triangle", "circle", "square",
                    "octagon", "lightbulb",
                ),
            ),
        )

    @Suppress("ktlint:standard:argument-list-wrapping")
    val filled: List<TeamIconCategory> =
        listOf(
            TeamIconCategory(
                R.string.team_icon_category_files,
                listOf(
                    "folder", "folder-open", "folder-plus", "folder-minus", "folder-arrow-down", "document", "document-text",
                    "document-chart-bar", "document-check", "document-duplicate", "document-plus", "document-minus",
                    "document-arrow-down", "document-arrow-up", "document-magnifying-glass", "archive-box", "clipboard",
                    "clipboard-document", "clipboard-document-check", "clipboard-document-list", "inbox", "inbox-arrow-down",
                    "inbox-stack", "rectangle-stack", "circle-stack", "square-3-stack-3d",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_places,
                listOf(
                    "home", "home-modern", "building-office", "building-office-2", "building-library", "building-storefront", "map",
                    "map-pin", "globe-alt", "globe-americas", "globe-asia-australia", "globe-europe-africa", "academic-cap",
                    "briefcase",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_people,
                listOf(
                    "users", "user", "user-circle", "user-group", "user-plus", "user-minus", "face-smile", "face-frown",
                    "identification", "hand-raised", "hand-thumb-up", "hand-thumb-down",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_messages,
                listOf(
                    "envelope", "envelope-open", "phone", "megaphone", "chat-bubble-left", "chat-bubble-bottom-center",
                    "chat-bubble-left-right", "chat-bubble-oval-left", "chat-bubble-oval-left-ellipsis", "paper-airplane",
                    "at-symbol", "hashtag", "signal", "signal-slash", "share",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_media,
                listOf(
                    "musical-note", "film", "camera", "photo", "video-camera", "tv", "radio", "play", "play-circle", "pause",
                    "pause-circle", "play-pause", "stop", "backward", "forward", "speaker-wave", "speaker-x-mark", "microphone",
                    "gif",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_markers,
                listOf(
                    "star", "heart", "bookmark", "bookmark-square", "bookmark-slash", "flag", "tag", "sparkles", "trophy", "gift",
                    "ticket", "cake", "check-badge",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_creative,
                listOf(
                    "book-open", "newspaper", "pencil", "paint-brush", "scissors", "paper-clip", "light-bulb", "puzzle-piece",
                    "swatch", "eye", "eye-slash", "eye-dropper", "viewfinder-circle", "italic", "underline", "strikethrough",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_finance,
                listOf(
                    "shopping-cart", "shopping-bag", "wallet", "banknotes", "credit-card", "currency-dollar", "receipt-percent",
                    "calculator", "chart-bar", "chart-bar-square", "chart-pie", "presentation-chart-bar",
                    "presentation-chart-line", "table-cells", "arrow-trending-up", "arrow-trending-down",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_devices,
                listOf(
                    "computer-desktop", "device-phone-mobile", "device-tablet", "printer", "server", "server-stack", "cpu-chip",
                    "wifi", "code-bracket", "command-line", "window", "battery-100", "battery-50", "battery-0", "power",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_tools,
                listOf(
                    "cog-6-tooth", "cog-8-tooth", "cog", "wrench", "wrench-screwdriver", "adjustments-horizontal", "funnel",
                    "bars-3", "bars-2", "bars-4", "list-bullet", "numbered-list", "queue-list", "magnifying-glass", "key",
                    "lock-closed", "lock-open", "bell", "bell-alert", "bell-slash", "trash",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_security,
                listOf("finger-print", "shield-check", "link", "qr-code", "rss", "no-symbol"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_weather,
                listOf("sun", "moon", "cloud", "cloud-arrow-down", "cloud-arrow-up", "fire", "bolt", "bolt-slash"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_science,
                listOf("beaker", "bug-ant", "scale", "lifebuoy", "variable", "cube", "cube-transparent"),
            ),
            TeamIconCategory(
                R.string.team_icon_category_objects,
                listOf(
                    "truck", "rocket-launch", "square-2-stack", "squares-2x2", "squares-plus", "view-columns", "language", "clock",
                    "calendar", "calendar-days", "calendar-date-range",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_arrows,
                listOf(
                    "arrow-path", "arrow-down-tray", "arrow-up-tray", "arrow-up-circle", "arrow-down-circle", "arrows-pointing-out",
                    "arrows-pointing-in", "chevron-up", "chevron-down", "chevron-left", "chevron-right", "chevron-double-up",
                    "chevron-double-down", "chevron-double-left", "chevron-double-right", "backspace",
                ),
            ),
            TeamIconCategory(
                R.string.team_icon_category_status,
                listOf(
                    "check-circle", "check", "x-circle", "x-mark", "plus-circle", "plus", "minus-circle", "minus",
                    "question-mark-circle", "exclamation-circle", "exclamation-triangle", "information-circle",
                    "ellipsis-horizontal", "ellipsis-vertical", "ellipsis-horizontal-circle",
                ),
            ),
            TeamIconCategory(R.string.team_icon_category_cursors, listOf("cursor-arrow-rays", "cursor-arrow-ripple")),
        )

    @Suppress("ktlint:standard:argument-list-wrapping")
    val emoji: List<TeamEmojiCategory> =
        listOf(
            TeamEmojiCategory(
                R.string.team_icon_category_files,
                listOf(
                    "📁" to "Folder", "📂" to "Open folder", "📚" to "Books", "📖" to "Open book", "📰" to "Newspaper",
                    "📄" to "Document", "📑" to "Bookmarks", "📋" to "Clipboard", "📝" to "Memo", "✏️" to "Pencil",
                    "🗂️" to "Card dividers", "📎" to "Paperclip", "📌" to "Pushpin", "🗃️" to "Card file box", "📓" to "Notebook",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_tech,
                listOf(
                    "💻" to "Laptop", "📱" to "Phone", "📺" to "Television", "🎬" to "Clapperboard", "🎵" to "Music",
                    "🎧" to "Headphones", "🎮" to "Game controller", "📷" to "Camera", "📹" to "Video camera", "🖨️" to "Printer",
                    "⌨️" to "Keyboard", "🖥️" to "Desktop", "🖱️" to "Mouse", "💾" to "Floppy disk", "📡" to "Satellite dish",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_stars,
                listOf(
                    "⭐" to "Star", "🌟" to "Glowing star", "✨" to "Sparkles", "💫" to "Dizzy star", "⚡" to "Lightning",
                    "🔥" to "Fire", "💥" to "Explosion", "❄️" to "Snowflake", "🌈" to "Rainbow", "🎇" to "Sparkler",
                    "🎆" to "Fireworks", "💎" to "Gem", "🔮" to "Crystal ball", "🪩" to "Disco ball", "☄️" to "Comet",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_weather,
                listOf(
                    "☀️" to "Sun", "🌙" to "Crescent moon", "☁️" to "Cloud", "🌧️" to "Rain", "⛈️" to "Thunderstorm",
                    "🌪️" to "Tornado", "🌊" to "Wave", "💧" to "Droplet", "🌤️" to "Mostly sunny", "🌥️" to "Mostly cloudy",
                    "🌦️" to "Sun and rain", "🌬️" to "Wind", "☔" to "Umbrella", "🌫️" to "Fog", "⛅" to "Partly cloudy",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_nature,
                listOf(
                    "🌲" to "Evergreen", "🌳" to "Deciduous tree", "🌴" to "Palm tree", "🌻" to "Sunflower", "🌺" to "Hibiscus",
                    "🌸" to "Cherry blossom", "🌷" to "Tulip", "🌹" to "Rose", "🍀" to "Four leaf clover", "🌿" to "Herb",
                    "💐" to "Bouquet", "🪻" to "Hyacinth", "🪷" to "Lotus", "🌼" to "Blossom", "🏵️" to "Rosette",
                ),
            ),
            TeamEmojiCategory(
                0,
                listOf(
                    "🍂" to "Fallen leaf", "🍁" to "Maple leaf", "🌵" to "Cactus", "🌾" to "Sheaf of rice", "🌱" to "Seedling",
                    "🪴" to "Potted plant", "🎋" to "Tanabata tree", "🎍" to "Pine decoration", "🍃" to "Leaves",
                    "☘️" to "Shamrock", "🪹" to "Nest", "🪸" to "Coral", "🍄" to "Mushroom", "🪵" to "Wood", "🪨" to "Rock",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_food,
                listOf(
                    "☕" to "Coffee", "🍵" to "Tea", "🍺" to "Beer", "🍷" to "Wine", "🥤" to "Cup with straw",
                    "🧃" to "Juice box", "🍽️" to "Place setting", "🍴" to "Fork and knife", "🥢" to "Chopsticks",
                    "🧂" to "Salt", "🍶" to "Sake", "🥂" to "Clinking glasses", "🍸" to "Cocktail", "🫖" to "Teapot",
                    "🥛" to "Milk",
                ),
            ),
            TeamEmojiCategory(
                0,
                listOf(
                    "🍕" to "Pizza", "🍔" to "Hamburger", "🍟" to "French fries", "🌮" to "Taco", "🍜" to "Noodles",
                    "🍣" to "Sushi", "🍰" to "Cake", "🍩" to "Doughnut", "🍎" to "Apple", "🍇" to "Grapes", "🥑" to "Avocado",
                    "🍓" to "Strawberry", "🌽" to "Corn", "🧁" to "Cupcake", "🥐" to "Croissant",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_animals,
                listOf(
                    "🐶" to "Dog", "🐱" to "Cat", "🐦" to "Bird", "🐟" to "Fish", "🦋" to "Butterfly", "🐝" to "Bee",
                    "🦊" to "Fox", "🐼" to "Panda", "🦁" to "Lion", "🐸" to "Frog", "🐧" to "Penguin", "🦜" to "Parrot",
                    "🐙" to "Octopus", "🐞" to "Ladybug", "🦒" to "Giraffe",
                ),
            ),
            TeamEmojiCategory(
                0,
                listOf(
                    "🦄" to "Unicorn", "🐯" to "Tiger", "🐻" to "Bear", "🐨" to "Koala", "🐰" to "Rabbit", "🦉" to "Owl",
                    "🦅" to "Eagle", "🐢" to "Turtle", "🐬" to "Dolphin", "🦈" to "Shark", "🐘" to "Elephant",
                    "🦩" to "Flamingo", "🐺" to "Wolf", "🦝" to "Raccoon", "🐳" to "Whale",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_places,
                listOf(
                    "🏠" to "House", "🏢" to "Office building", "🏫" to "School", "🏥" to "Hospital", "🏰" to "Castle",
                    "⛪" to "Church", "🕌" to "Mosque", "🗼" to "Tower", "🏛️" to "Classical building", "🎪" to "Circus tent",
                    "🏟️" to "Stadium", "🗽" to "Statue of Liberty", "⛩️" to "Shrine", "🏗️" to "Construction",
                    "🏘️" to "Houses",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_transport,
                listOf(
                    "✈️" to "Airplane", "🚗" to "Car", "🚲" to "Bicycle", "🚀" to "Rocket", "⛵" to "Sailboat", "🚂" to "Train",
                    "🚁" to "Helicopter", "🛸" to "Flying saucer", "🏎️" to "Race car", "🚌" to "Bus", "🛶" to "Canoe",
                    "🚢" to "Ship", "🛵" to "Scooter", "🚃" to "Railway car", "🛩️" to "Small airplane",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_sports,
                listOf(
                    "⚽" to "Soccer", "🏀" to "Basketball", "🎾" to "Tennis", "🎯" to "Bullseye", "🏆" to "Trophy",
                    "🎭" to "Performing arts", "🎨" to "Art palette", "🎸" to "Guitar", "🎹" to "Piano",
                    "🏋️" to "Weightlifting", "🏈" to "Football", "🎳" to "Bowling", "🏓" to "Ping pong", "🥊" to "Boxing",
                    "🎺" to "Trumpet",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_hearts,
                listOf(
                    "❤️" to "Red heart", "💛" to "Yellow heart", "💚" to "Green heart", "💙" to "Blue heart",
                    "💜" to "Purple heart", "🧡" to "Orange heart", "🖤" to "Black heart", "🤍" to "White heart",
                    "💖" to "Sparkling heart", "💝" to "Heart with ribbon", "💗" to "Growing heart", "💞" to "Revolving hearts",
                    "💕" to "Two hearts", "🤎" to "Brown heart", "❣️" to "Heart exclamation",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_status,
                listOf(
                    "✅" to "Check mark", "❌" to "Cross mark", "⚠️" to "Warning", "ℹ️" to "Info", "❓" to "Question",
                    "🔔" to "Bell", "🔒" to "Lock", "🔑" to "Key", "💡" to "Light bulb", "🎁" to "Gift", "🔗" to "Link",
                    "⏰" to "Alarm clock", "📢" to "Loudspeaker", "🚫" to "Prohibited", "✳️" to "Sparkle",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_objects,
                listOf(
                    "💰" to "Money bag", "💼" to "Briefcase", "🎓" to "Graduation cap", "🏅" to "Medal", "💎" to "Gem stone",
                    "🛒" to "Shopping cart", "🌍" to "Globe Europe", "🌎" to "Globe Americas", "🌏" to "Globe Asia",
                    "🗺️" to "World map", "🧲" to "Magnet", "🔭" to "Telescope", "🧪" to "Test tube", "💊" to "Pill",
                    "🪙" to "Coin",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_faces,
                listOf(
                    "😀" to "Grinning", "😊" to "Smiling", "🥳" to "Party face", "🤔" to "Thinking", "😎" to "Cool",
                    "🤩" to "Star-struck", "🙄" to "Eye roll", "😴" to "Sleeping", "🤗" to "Hugging", "🥰" to "Love face",
                    "😂" to "Laughing", "🫡" to "Salute", "😇" to "Halo", "🤓" to "Nerd", "😏" to "Smirk",
                ),
            ),
            TeamEmojiCategory(
                R.string.team_icon_category_gestures,
                listOf(
                    "👍" to "Thumbs up", "👎" to "Thumbs down", "👋" to "Wave", "✋" to "Raised hand", "🤝" to "Handshake",
                    "🙏" to "Pray", "👏" to "Clap", "🎉" to "Party popper", "🎊" to "Confetti", "🔖" to "Bookmark",
                    "✌️" to "Peace", "🤞" to "Crossed fingers", "👆" to "Point up", "💪" to "Flexed bicep",
                    "🫶" to "Heart hands",
                ),
            ),
        )

    @Suppress("ktlint:standard:argument-list-wrapping", "ktlint:standard:max-line-length")
    val colors: List<String> =
        listOf(
            "#f5f5f5", "#ffcdd2", "#f8bbd0", "#e1bee7", "#c5cae9", "#bbdefb", "#b3e5fc", "#b2dfdb", "#c8e6c9", "#dcedc8", "#fff9c4", "#ffe0b2",
            "#e0e0e0", "#ef9a9a", "#f48fb1", "#ce93d8", "#9fa8da", "#90caf9", "#81d4fa", "#80cbc4", "#a5d6a7", "#c5e1a5", "#fff59d", "#ffcc80",
            "#bdbdbd", "#e57373", "#f06292", "#ba68c8", "#7986cb", "#64b5f6", "#4fc3f7", "#4db6ac", "#81c784", "#aed581", "#fff176", "#ffb74d",
            "#9e9e9e", "#f44336", "#ec407a", "#ab47bc", "#5c6bc0", "#42a5f5", "#29b6f6", "#26a69a", "#66bb6a", "#9ccc65", "#ffee58", "#ffa726",
            "#757575", "#e53935", "#d81b60", "#8e24aa", "#3f51b5", "#1e88e5", "#039be5", "#00897b", "#43a047", "#7cb342", "#fdd835", "#ff9800",
            "#616161", "#c62828", "#ad1457", "#6a1b9a", "#303f9f", "#1565c0", "#0277bd", "#00695c", "#2e7d32", "#558b2f", "#f9a825", "#ef6c00",
            "#424242", "#b71c1c", "#880e4f", "#4a148c", "#1a237e", "#0d47a1", "#01579b", "#004d40", "#1b5e20", "#33691e", "#f57f17", "#e65100",
        )

    /** The palette's colors in a row, its twelve hues from gray to orange, light to dark down the rows. */
    const val COLOR_COLUMNS = 12

    private val SPACES = Regex("\\s+")

    /**
     * What is typed in the filter as the words it is matched by, lowercased. The chooser makes them once each time it
     * draws the grid again (TeamFolderIconChooser.kt), and none means the filter keeps every icon and emoji.
     */
    fun words(query: String): List<String> = query.lowercase().split(SPACES).filter { it.isNotEmpty() }

    /**
     * Whether an icon or emoji stays under the filter's words: every one of them is in its name or its category, as
     * the web's filter keeps an icon only when every word matches (icon_picker.js filter_icons).
     */
    fun matches(
        words: List<String>,
        name: String,
        category: String,
    ): Boolean {
        if (words.isEmpty()) return true
        val haystack = "$name $category".lowercase()
        return words.all { it in haystack }
    }
}

/**
 * TeamFolderIcons.kt: an icon chooser that was open when the team dialog was destroyed to be made again (a rotation, a
 * theme change, the system taking it back while the photo picker was in front), as the dialog's saved state holds it,
 * names and a Uri only: the team and folder it was for, where the folder's settings were opened from
 * (TeamFoldersPane.From), the icon picked in it, the copy of the photo picked (keptPhoto, TeamIconPhotoCopies), a photo
 * to read for it (photo: one still being read, one whose copy could not be written, or one the picker gave while no
 * chooser was open), and whether the photo picker was out for it.
 */
data class TeamIconChooserReturn<P : Any>(
    val teamId: Long,
    val folderId: Long?,
    val from: String,
    val icon: TeamFolderIcon?,
    val keptPhoto: String?,
    val photo: P?,
    val photoOut: Boolean,
)

/**
 * TeamFolderIcons.kt: brings an icon chooser back in the team dialog made again (TeamFoldersPane.kt) with the photo
 * picked for it, whatever its size and whether or not it had finished being read. It works on names alone and touches
 * no file: the copy its return names is the one the chooser wrote when the photo was read (TeamIconChooserPhotos), and
 * the dialog made again, once or twice, goes on naming that same copy. The picker's answer reaches the new dialog
 * before its folders have been read, so a photo is held until they are. The chooser comes back only for the same team
 * and a folder still listed whose icon the person may still change; otherwise nothing opens, the photo goes, its copy
 * is let go (release), and nothing is sent. P is the photo, a Uri in the app.
 *
 * A copy the dialog's last saved state names stays on disk while that state can still make the dialog again, even
 * once its chooser has let it go: the state is superseded when a newer one is saved (save), when the dialog resumes,
 * since Android drops an activity's saved state as it does (resumed), and when the dialog finishes (finishing). Only
 * then does a copy it alone kept go. A dialog destroyed, finishing or not, holds nothing (destroyed): the copy its
 * state names is kept for the dialog made again by its time alone. Every file operation is TeamIconPhotoCopies', off
 * the main thread.
 */
class TeamIconChooserReturns<P : Any>(
    private val copies: TeamIconPhotoCopies,
) {
    /** What the chooser coming back is given: its folder, its icon or the copy of its photo, a photo to read, and whether the picker is still out. */
    class Reopen<P : Any>(
        val folder: TeamListedFolder,
        val from: String,
        val icon: TeamFolderIcon?,
        val keptPhoto: String?,
        val photo: P?,
        val photoStillOut: Boolean,
    )

    private var waiting: TeamIconChooserReturn<P>? = null

    // TeamFolderIcons.kt: the copy the dialog's last saved state names, while that state can still make the dialog
    // again, and that same copy once its chooser has let it go (release), kept only for that state.
    private var savedCopy: String? = null
    private var spared: String? = null

    /**
     * What the dialog keeps in its saved state (onSaveInstanceState): the chooser showing (open), or, with none
     * showing, the chooser still to come back, as a dialog made anew once more before its folders were read keeps it.
     * Null when there is no chooser to bring back. The copy it names is still wanted (TeamIconPhotoCopies.touch), and
     * a copy kept only for the state before it goes, unless this one names it too.
     */
    fun save(open: TeamIconChooserReturn<P>?): TeamIconChooserReturn<P>? {
        val saved = open ?: waiting
        stateSuperseded(saved?.keptPhoto)
        saved?.keptPhoto?.let { copies.touch(it) }
        return saved
    }

    /** The dialog resumed (onResume): Android has dropped the state it last saved, so no dialog will be made from it. */
    fun resumed() {
        stateSuperseded(null)
    }

    /**
     * A copy the chooser lets go (its photo replaced, an icon, emoji or color picked, the chooser closed for good, or
     * nothing to bring it back to): forgotten, unless the dialog's last saved state names it and can still make the
     * dialog again, in which case it stays until that state no longer can.
     */
    fun release(copy: String) {
        if (copy == savedCopy) spared = copy else copies.forget(copy)
    }

    /**
     * The dialog is destroyed to be made again with its chooser open (TeamDialogActivity.onDestroy), which keeps the
     * copy its saved state names, whether the chooser still holds it or let it go since. A copy the chooser came to
     * hold after that state was saved (its photo's write finished in between) is named by nothing the dialog made
     * again reads, so it is forgotten; the saved state carries that photo to be read again.
     */
    fun goingAway(kept: String?) {
        if (kept != null && kept != savedCopy) copies.forget(kept)
    }

    /**
     * The chooser to bring back, from the dialog's saved state (onCreate), null when none was open. The copy it names
     * is held, so no dialog's sweep removes it while this dialog has a use for it (TeamIconPhotoCopies.hold): until it
     * is let go, or this dialog is destroyed (destroyed).
     */
    fun restore(saved: TeamIconChooserReturn<P>?) {
        waiting = saved
        saved?.keptPhoto?.let { copies.hold(it) }
    }

    /**
     * The photo picker answered with no chooser open to take it: the photo is held for the chooser coming back when the
     * picker was out for it, or dropped. Null is a pick given up, which leaves a photo still being read when the dialog
     * went, as the chooser itself does. True when the answer was for the chooser coming back.
     */
    fun photoReturned(picked: P?): Boolean {
        val waiting = waiting?.takeIf { it.photoOut } ?: return false
        this.waiting = waiting.copy(photoOut = false, photo = picked ?: waiting.photo)
        return true
    }

    /** The team's folders were read: the chooser to open again, once, or null, its copy then let go (release). */
    fun foldersRead(
        teamId: Long,
        teamStatus: String?,
        listing: TeamFolderListing,
    ): Reopen<P>? {
        val waiting = waiting ?: return null
        this.waiting = null
        val folder = TeamFolderRules.listedFolder(listing, waiting.folderId)?.takeIf { waiting.teamId == teamId }
        if (folder == null || !TeamFolderRules.controls(listing, folder, teamStatus).icon) {
            waiting.keptPhoto?.let { release(it) }
            return null
        }
        return Reopen(folder, waiting.from, waiting.icon, waiting.keptPhoto, waiting.photo, waiting.photoOut)
    }

    /**
     * The dialog finishes: no dialog will be made from its saved state, so a copy kept for that state goes, and so
     * does a chooser's still to come back. Its open chooser closes for good after this (its dismiss listener runs
     * later), so the copy it lets go then is forgotten at once.
     */
    fun finishing() {
        stateSuperseded(null)
        waiting?.keptPhoto?.let { copies.forget(it) }
        waiting = null
    }

    /**
     * The dialog is destroyed, finishing or to be made again (TeamDialogActivity.onDestroy, after goingAway or
     * finishing): every hold its copies began ends (TeamIconPhotoCopies.endHolds), since no dialog alive has a use for
     * them. The copy its last saved state names, for the dialog that state may make again, stays on disk by its time
     * alone, brought up to now, since a dialog stopped long before kept the state it saved then: it is there for a day
     * for the dialog made again, which holds it again (restore), and a state the system drops without making the
     * dialog again leaves it to a sweep once the day has passed. A dialog finishing names none by then.
     */
    fun destroyed() {
        savedCopy?.let { copies.touch(it) }
        copies.endHolds()
    }

    // TeamFolderIcons.kt: the state saved before no longer counts; named is the copy the state replacing it names, null
    // when none does. A copy kept only for the state before goes, unless the new one names it too.
    private fun stateSuperseded(named: String?) {
        if (spared != named) {
            spared?.let { copies.forget(it) }
            spared = null
        }
        savedCopy = named
    }
}

/**
 * TeamFolderIcons.kt: the photo side of an icon chooser (TeamFolderIconChooser.kt), kept apart from drawing so
 * Test_TeamFolders.kt can check it. A photo picked is read (decode, which the chooser runs on Dispatchers.IO) and
 * written as a copy (TeamIconPhotoCopies.keep, off the main thread too) before the draft takes it, so whenever the
 * draft holds a photo its copy is already whole on disk and the team dialog's saved state only names it (kept). Until
 * then, and when its copy could not be written, the saved state carries the photo itself to be read again (reading).
 * The copy lasts as long as its photo is the pick: another photo applied, an icon, emoji or color picked, and the
 * chooser closing for good each let it go (release: TeamIconChooserReturns.release in the app, which keeps one the
 * dialog's last saved state names until that state can no longer be used), and a chooser made again reads it back
 * (keptBack), never writing it again.
 */
class TeamIconChooserPhotos<P : Any>(
    val draft: TeamFolderIconDraft,
    private val copies: TeamIconPhotoCopies,
    private val release: (String) -> Unit,
    private val decode: suspend (P) -> ByteArray?,
) {
    // TeamFolderIcons.kt: the photo being read and written, and an applied photo whose copy could not be written.
    private var loading: P? = null
    private var unkept: P? = null
    private var closed = false

    /** The photo the saved state carries to be read again: one still being read or written, or one with no copy. */
    val reading: P? get() = loading ?: unkept

    /** The copy the saved state names, whole on disk: the photo applied's, or one still to be read back. */
    val kept: String? get() = draft.copy

    /**
     * A photo picked: read, written as a copy, then applied with it, unless a newer pick came first. It runs in the
     * chooser's photo load, which a newer pick and closing cancel; a copy written for a load given up is forgotten,
     * never named (TeamIconPhotoCopies.keep).
     */
    suspend fun read(photo: P): TeamFolderIconDraft.PhotoOutcome {
        val choice = draft.startPhoto()
        loading = photo
        val png = decode(photo)
        val copy = png?.let { copies.keep(it) }
        val before = draft.copy
        val outcome = if (closed) TeamFolderIconDraft.PhotoOutcome.STALE else draft.finishPhoto(png, choice, copy)
        when (outcome) {
            TeamFolderIconDraft.PhotoOutcome.APPLIED -> {
                loading = null
                unkept = if (copy == null) photo else null
                before?.let(release)
            }
            TeamFolderIconDraft.PhotoOutcome.UNREADABLE -> loading = null
            TeamFolderIconDraft.PhotoOutcome.STALE -> copy?.let { copies.forget(it) }
        }
        return outcome
    }

    /**
     * A chooser made again with the copy of its photo reads it back, off the main thread, once, and applies it while it
     * is still the pick. A copy gone or unreadable is forgotten and the pick goes back to the icon before it; false
     * then, for the chooser to say the image couldn't be read, unless a newer photo is still being read to take its
     * place, which says for itself whether it could be.
     */
    suspend fun keptBack(): Boolean {
        val copy = draft.copy?.takeIf { draft.image == null } ?: return true
        val png = copies.read(copy)
        if (closed || draft.copy != copy) return true
        if (png == null) {
            draft.keptLost()
            release(copy)
            return loading != null
        }
        draft.keptRead(png)
        return true
    }

    fun pickColor(color: String) = picked { draft.pickColor(color) }

    fun pickPreset(
        name: String,
        set: String,
    ) = picked { draft.pickPreset(name, set) }

    fun pickEmoji(emoji: String) = picked { draft.pickEmoji(emoji) }

    /** The chooser closed for good (Cancel, Save, back, the folder gone or no longer the person's, the dialog finishing): its copy is let go. */
    fun closed() {
        if (closed) return
        closed = true
        draft.copy?.let(release)
    }

    // TeamFolderIcons.kt: an icon, emoji or color picked: a photo that was the pick goes, its copy let go, and a read
    // back still under way finds the pick changed and applies nothing (keptBack).
    private inline fun picked(pick: () -> Unit) {
        val before = draft.copy
        pick()
        loading = null
        unkept = null
        before?.let(release)
    }
}

/**
 * TeamFolderIcons.kt: the copies of icon choosers' photos, in a folder of the app's own cache (dir), which no other
 * app reads and backups leave out, since a photo of up to 256 by 256 is too big for a dialog's saved state.
 *
 * Every file operation on the folder (keep's write, read, forget, touch, sweep) runs on queue, one at a time and in the
 * order it was asked, never on the thread that asks: keep and read are suspended until theirs is done, the others are
 * handed to it and not waited on. The app makes every TeamIconPhotoCopies with inCache, which gives them all the
 * process's one queue (processQueue), so two dialogs' work is ordered too: a sweep asked after a touch sees the time
 * the touch set, one asked after a write sees the whole file, and a forget asked after a write removes it. Reading
 * and decoding a picked photo is not on it (TeamFolderIconChooser.kt runs that on Dispatchers.IO), so a slow photo
 * never holds up another dialog's copies: the longest thing on it is writing or reading one copy, at most about
 * 260 KB, or a sweep of the folder's few files.
 *
 * Each copy has a name of its own, so a copy reaches only the chooser whose state names it. A sweep never removes a
 * copy a dialog alive in this process still has a use for (held: each copy its chooser wrote, keep, and the one it
 * was made again from, hold), whatever order its dialogs were made and saved in. A hold ends when its copy is
 * forgotten or its dialog is destroyed (endHolds), finishing or to be made again. held is given to every instance
 * the way the queue is: inCache gives every dialog's copies the process's one set, and each instance ends only the
 * holds it began. Of the rest, it removes those no saved state has named for ABANDONED_AFTER_MS: every saved state
 * that names a copy, and the dialog destroyed to be made again from it, bring its time up to now (touch), so the day
 * counts from the last time the app said it still wanted it. A copy a dialog destroyed to be made again was holding
 * is there for that day for the dialog made again, which holds it again; one whose state the system dropped without
 * making the dialog again, as when it discards the dialog's task, is removed once the day has passed.
 *
 * What stays possible, as a choice: a dialog brought back more than a day after its copy's time was last brought up
 * to now (its last save, when the system closed the app, or its destruction, when it was destroyed to be made again),
 * and only after another team dialog was made, finds the copy removed by that dialog's sweep and comes back without
 * the photo, saying the image couldn't be read. Which dialogs could still be brought back is not tracked, since that
 * would have to outlast the app being closed.
 */
class TeamIconPhotoCopies(
    private val dir: File,
    internal val queue: CoroutineDispatcher,
    private val held: MutableSet<String>,
) {
    // TeamFolderIcons.kt: forget, touch, hold, endHolds and sweep are handed to the queue and not waited on. Nothing
    // cancels this scope, so a removal asked as a dialog goes still runs.
    private val handedOver = CoroutineScope(SupervisorJob() + queue)

    // TeamFolderIcons.kt: the holds this instance began (keep, hold), its dialog's, which endHolds ends. Like held,
    // only the queue's work reads or changes it.
    private val holding = mutableSetOf<String>()

    /**
     * png written as a new copy; its name once the copy is whole, or null when it could not be written (a file cut
     * short is removed). A copy whose writer was given up (its coroutine cancelled) is forgotten, never named.
     */
    suspend fun keep(png: ByteArray): String? {
        val name = "icon-${UUID.randomUUID()}.png"
        try {
            return withContext(queue) {
                val file = File(dir, name)
                try {
                    dir.mkdirs()
                    file.writeBytes(png)
                    held += name
                    holding += name
                    name
                } catch (_: IOException) {
                    file.delete()
                    null
                }
            }
        } catch (givenUp: CancellationException) {
            forget(name)
            throw givenUp
        }
    }

    /** The copy named, read; null when it is gone or can't be read. */
    suspend fun read(name: String): ByteArray? =
        withContext(queue) {
            try {
                ours(name)?.readBytes()
            } catch (_: IOException) {
                null
            }
        }

    /** The copy named is removed, and its dialog has no more use for it. */
    fun forget(name: String) {
        handedOver.launch {
            held -= name
            holding -= name
            ours(name)?.delete()
        }
    }

    /**
     * The copy named is still wanted, as a saved state names it: its time is brought up to now. A copy that is gone
     * stays gone, since File.setLastModified creates nothing.
     */
    fun touch(name: String) {
        val now = System.currentTimeMillis()
        handedOver.launch { ours(name)?.setLastModified(now) }
    }

    /**
     * A dialog was made again from a state that names this copy (TeamIconChooserReturns.restore), which may have been
     * written before the app was last closed: that dialog has a use for it until it is forgotten or the dialog is
     * destroyed (endHolds).
     */
    fun hold(name: String) {
        handedOver.launch {
            held += name
            holding += name
        }
    }

    /**
     * This instance's dialog is destroyed, finishing or to be made again (TeamIconChooserReturns.destroyed): every hold
     * it began ends, and its copies are left to their time (sweep). Holds other dialogs began stay. Asked after every
     * keep and hold of that dialog, so it runs after them on the queue.
     */
    fun endHolds() {
        handedOver.launch {
            held -= holding
            holding.clear()
        }
    }

    /**
     * Every copy in the folder no dialog alive has a use for (not held) and whose time (when it was written, or when a
     * saved state last named it) is more than ABANDONED_AFTER_MS before now is removed.
     */
    fun sweep(now: Long = System.currentTimeMillis()) {
        handedOver.launch {
            dir.listFiles()?.forEach { file ->
                if (file.name !in held && now - file.lastModified() > ABANDONED_AFTER_MS) file.delete()
            }
        }
    }

    // TeamFolderIcons.kt: only a name this class gives is ever read or removed.
    private fun ours(name: String): File? = File(dir, name).takeIf { COPY_NAME.matches(name) }

    companion object {
        const val ABANDONED_AFTER_MS = 24L * 60 * 60 * 1000
        private const val FOLDER = "team_icon_photos"
        private val COPY_NAME = Regex("icon-[0-9a-f-]+\\.png")

        /**
         * The process's one queue for the copies' file work: a single thread, which runs what it is given one at a
         * time in the order given (Executors.newSingleThreadExecutor). A daemon, so it never keeps a JVM running.
         */
        val processQueue: CoroutineDispatcher =
            Executors.newSingleThreadExecutor { work -> Thread(work, "team-icon-copies").apply { isDaemon = true } }.asCoroutineDispatcher()

        // TeamFolderIcons.kt: the copies a dialog alive in this process still has a use for, which no sweep removes,
        // the one set every dialog's copies share. Only processQueue's work reads or changes it, one at a time and in
        // the order it was asked.
        private val processHeld: MutableSet<String> = mutableSetOf()

        /**
         * The copies as the app makes them for every team dialog: the folder in the app's cache, on processQueue, with
         * the process's one set of held copies (processHeld).
         */
        fun inCache(cacheDir: File) = TeamIconPhotoCopies(File(cacheDir, FOLDER), processQueue, processHeld)
    }
}
