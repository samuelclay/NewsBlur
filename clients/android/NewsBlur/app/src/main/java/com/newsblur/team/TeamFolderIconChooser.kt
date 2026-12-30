package com.newsblur.team

import android.app.Dialog
import android.content.ContentResolver
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.ImageDecoder
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.text.InputType
import android.util.LruCache
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.newsblur.R
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.IOException

/**
 * TeamFolderIconChooser.kt: the icon chooser of a team folder's settings (TeamFoldersPane.kt), for whoever may change
 * the team's folders (TeamFolderRules.Controls.icon). It offers what the web's icon picker offers
 * (media/js/newsblur/common/icon_picker.js) that the app draws (util/CustomIconRenderer.java): the outline icons
 * (lucide) and filled icons (heroicons-solid) the app bundles, in its colors, emoji, and an image from the photo picker,
 * which the server makes into the icon. The choice shows in a preview and goes out with Save to the team's own endpoint
 * (TeamRequests.folderIcon), never into the person's own folder icons; closing it leaves the folder as it was.
 *
 * It is a full screen dialog over the team dialog, drawn in the dialog's theme colors (TeamSheetViews.kt). The choice
 * being made is TeamFolderIconDraft (TeamFolderIcons.kt), and its photos TeamIconChooserPhotos: a photo is read and
 * written as a copy (copies) off the main thread, one at a time, and a newer pick of any kind, Save and closing all
 * stop the one being read. A copy that stops being the pick is let go through release (TeamIconChooserReturns.release),
 * which keeps one the team dialog's last saved state still names. folderId is the folder it is for, null for the top
 * level folder while it has none; picked and kept are the icon picked in the chooser before it, or the copy of its
 * photo, when the team dialog was made again (TeamFoldersPane.kt reopenIconChooser).
 */
class TeamFolderIconChooser(
    private val activity: TeamDialogActivity,
    copies: TeamIconPhotoCopies,
    release: (String) -> Unit,
    val folderId: Long?,
    private val folderTitle: String,
    private val root: Boolean,
    current: TeamFolderIcon?,
    picked: TeamFolderIcon?,
    kept: String?,
    private val onSave: (TeamFolderIconChoice) -> Unit,
) {
    private val views = activity.views
    private val colors = views.colors
    private val resolver = activity.contentResolver
    private val photos =
        TeamIconChooserPhotos<Uri>(TeamFolderIconDraft(current, picked, kept), copies, release) { uri ->
            withContext(Dispatchers.IO) { iconImage(resolver, uri) }
        }
    private val draft get() = photos.draft
    private var filter = ""
    private var photoError: String? = null
    private var photoLoad: Job? = null
    private var keptLoad: Job? = null

    // TeamFolderIconChooser.kt: set when the chooser is dismissed only because the team dialog is being made again, so
    // its photo's copy stays for the dialog that comes back.
    private var keepingCopy = false
    private val dialog = Dialog(activity, android.R.style.Theme_DeviceDefault_NoActionBar)
    private val previewBox = FrameLayout(activity)
    private lateinit var saveButton: MaterialButton
    private val adapter = Adapter()
    private val spanCount: Int
    private val presets = PresetBitmaps()

    init {
        val widthDp = activity.resources.configuration.screenWidthDp
        spanCount = ((widthDp - 32) / CELL_DP).coerceAtLeast(MIN_SPAN)
    }

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(id: Int): String = activity.getString(id)

    fun show() {
        dialog.setContentView(content())
        // TeamFolderIconChooser.kt: every way the chooser closes (Cancel, Save, back, the team dialog's own closing)
        // stops the photo being read, and all but the dialog being made again forget its photo's copy.
        dialog.setOnDismissListener {
            stopPhoto()
            keptLoad?.cancel()
            if (!keepingCopy) photos.closed()
        }
        dialog.window?.let { window ->
            window.setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT)
            window.setBackgroundDrawable(ColorDrawable(colors.screenBackground))
            WindowCompat.setDecorFitsSystemWindows(window, false)
            // TeamFolderIconChooser.kt: before Android 15 draws every window edge to edge, the bars take the screen's color.
            @Suppress("DEPRECATION")
            window.statusBarColor = colors.screenBackground
            @Suppress("DEPRECATION")
            window.navigationBarColor = colors.screenBackground
            WindowCompat.getInsetsController(window, window.decorView).apply {
                isAppearanceLightStatusBars = !activity.dark
                isAppearanceLightNavigationBars = !activity.dark
            }
        }
        refresh()
        dialog.show()
        if (draft.copy != null) readKeptPhoto()
    }

    /**
     * Closes the chooser. forGood is false only when the team dialog is destroyed to be made again
     * (TeamDialogActivity.onDestroy), which keeps the copy of its photo for the chooser that comes back.
     */
    fun dismiss(forGood: Boolean = true) {
        keepingCopy = !forGood
        stopPhoto()
        keptLoad?.cancel()
        if (dialog.isShowing) {
            dialog.dismiss()
        } else if (forGood) {
            photos.closed()
        }
    }

    val isShowing: Boolean get() = dialog.isShowing

    /** The icon picked so far, which a chooser made again starts from (TeamFolderIconDraft.picked). */
    fun picked(): TeamFolderIcon? = draft.picked()

    /** The copy of the photo picked, whole on disk, which the team dialog's saved state names (TeamIconChooserPhotos.kept). */
    val kept: String? get() = photos.kept

    /** A photo picked whose copy is not whole yet, which a chooser made again reads for itself (TeamIconChooserPhotos.reading). */
    val reading: Uri? get() = photos.reading

    // TeamFolderIconChooser.kt: the copy of the photo of the chooser before this one, read back off the main thread.
    // The chooser shows the folder's own icon, Save off, until it is read, then the photo with Save on; a copy gone
    // or unreadable says the image couldn't be read, unless a newer photo is on its way (TeamIconChooserPhotos.keptBack).
    private fun readKeptPhoto() {
        keptLoad =
            activity.lifecycleScope.launch {
                if (!photos.keptBack()) photoError = string(R.string.team_folder_icon_unreadable)
                keptLoad = null
                refresh()
            }
    }

    // ===== Picks =====

    private fun pickColor(color: String) {
        stopPhoto()
        photoError = null
        photos.pickColor(color)
        refresh()
    }

    private fun pickPreset(
        name: String,
        set: String,
    ) {
        stopPhoto()
        photoError = null
        photos.pickPreset(name, set)
        refresh()
    }

    private fun pickEmoji(emoji: String) {
        stopPhoto()
        photoError = null
        photos.pickEmoji(emoji)
        refresh()
    }

    /**
     * The photo picker's answer (TeamDialogActivity.pickIconPhoto): the image is read, made the icon's size and written
     * as a copy, all off the main thread, then shown (TeamIconChooserPhotos.read).
     */
    fun photoPicked(uri: Uri?) {
        if (uri == null || !dialog.isShowing) return
        stopPhoto()
        photoError = null
        photoLoad =
            activity.lifecycleScope.launch {
                val outcome = photos.read(uri)
                if (!isActive) return@launch
                photoLoad = null
                if (outcome == TeamFolderIconDraft.PhotoOutcome.UNREADABLE) {
                    photoError = string(R.string.team_folder_icon_unreadable)
                }
                refresh()
            }
        refresh()
    }

    private fun stopPhoto() {
        photoLoad?.cancel()
        photoLoad = null
    }

    private fun save() {
        if (!draft.changed) return
        stopPhoto()
        val choice = draft.choiceToSave()
        dismiss()
        onSave(choice)
    }

    // ===== Drawing =====

    private fun content(): View {
        val screen =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.screenBackground)
            }
        ViewCompat.setOnApplyWindowInsetsListener(screen) { view, insets ->
            val bars =
                insets.getInsets(
                    WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime(),
                )
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            WindowInsetsCompat.CONSUMED
        }
        screen.addView(bar())
        val top =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(16), dp(4), dp(16), dp(4))
            }
        top.addView(preview())
        val filterInput =
            views.input(filter, R.string.team_folder_icon_filter) { typed ->
                if (typed == filter) return@input
                filter = typed
                adapter.rebuild()
            }
        filterInput.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        filterInput.tag = "team-icon-filter"
        (filterInput.layoutParams as LinearLayout.LayoutParams).topMargin = dp(12)
        top.addView(filterInput)
        screen.addView(top)
        val grid =
            RecyclerView(activity).apply {
                layoutManager =
                    GridLayoutManager(activity, spanCount).apply {
                        spanSizeLookup =
                            object : GridLayoutManager.SpanSizeLookup() {
                                override fun getSpanSize(position: Int): Int =
                                    if (this@TeamFolderIconChooser.adapter.isCell(position)) 1 else spanCount
                            }
                    }
                adapter = this@TeamFolderIconChooser.adapter
                clipToPadding = false
                setPadding(dp(12), dp(4), dp(12), dp(24))
            }
        screen.addView(grid, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        return screen
    }

    // TeamFolderIconChooser.kt: the dialog's bar, a full screen dialog's: close, the title, and Save.
    private fun bar(): View {
        val bar =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(4), dp(4), dp(12), dp(4))
            }
        bar.addView(
            ImageButton(activity).apply {
                setImageResource(R.drawable.ic_clear)
                imageTintList = ColorStateList.valueOf(colors.textPrimary)
                background = null
                contentDescription = string(R.string.team_cancel)
                setPadding(dp(12), dp(12), dp(12), dp(12))
                setOnClickListener { dismiss() }
            },
        )
        bar.addView(
            views.fill(string(R.string.team_folder_icon), 20f, bold = true).also { ViewCompat.setAccessibilityHeading(it, true) },
        )
        saveButton =
            views.button(string(R.string.team_menu_save), TeamSheetViews.Kind.MAIN) { save() }.apply {
                tag = "team-icon-save"
            }
        bar.addView(saveButton)
        return bar
    }

    private fun preview(): View {
        previewBox.background = views.rounded(colors.cardBackground, colors.cardBorder, 12)
        previewBox.setPadding(dp(12), dp(12), dp(12), dp(12))
        val texts = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        texts.addView(views.text(folderTitle, 17f, bold = true).apply { maxLines = 2 })
        texts.addView(views.secondary(string(R.string.team_folder_icon_hint)))
        texts.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        return views.line(previewBox, texts).apply {
            setPadding(0, dp(8), 0, 0)
        }
    }

    // TeamFolderIconChooser.kt: every pick draws the preview, Save and the grid's picked cell and color again.
    private fun refresh() {
        previewBox.removeAllViews()
        previewBox.addView(
            views.folderIcon(draft.icon?.toCustomIcon(), root, 40),
            FrameLayout.LayoutParams(dp(40), dp(40), Gravity.CENTER),
        )
        saveButton.isEnabled = draft.changed
        saveButton.alpha = if (draft.changed) 1f else 0.5f
        adapter.rebuild()
    }

    /** The color the grid's icons are drawn in: the one picked, or the text color a preset with none takes. */
    private val tint: Int
        get() =
            draft.icon
                ?.color
                ?.takeIf { it != TeamFolderIcon.NO_COLOR }
                ?.let { CustomIconRenderer.parseColor(it) }
                ?: colors.textPrimary

    // ===== The grid =====

    private sealed interface Item {
        data object Upload : Item

        data class Error(
            val text: String,
        ) : Item

        data class Heading(
            val text: String,
        ) : Item

        data class Label(
            val text: String,
        ) : Item

        data object Colors : Item

        data class Preset(
            val name: String,
            val set: String,
        ) : Item

        data class Emoji(
            val emoji: String,
            val title: String,
        ) : Item

        data class NoMatch(
            val text: String,
        ) : Item
    }

    private inner class Adapter : RecyclerView.Adapter<RecyclerView.ViewHolder>() {
        private var items: List<Item> = emptyList()

        fun isCell(position: Int): Boolean = items.getOrNull(position).let { it is Item.Preset || it is Item.Emoji }

        // TeamFolderIconChooser.kt: the upload and the colors always show; the filter keeps the icons and emoji whose
        // names or categories hold every word typed, and a category left empty goes with its heading. What is typed is
        // made into words once for the whole grid, and with none typed every icon and emoji shows unlooked at.
        fun rebuild() {
            val words = TeamFolderIconPalette.words(filter)
            val filtering = words.isNotEmpty()
            val list = mutableListOf<Item>(Item.Upload)
            photoError?.let { list += Item.Error(it) }
            list += Item.Heading(string(R.string.team_folder_icon_color))
            list += Item.Colors
            var matched = false
            for ((title, set, categories) in listOf(
                Triple(R.string.team_folder_icon_outline, TeamFolderIconRules.OUTLINE, TeamFolderIconPalette.outline),
                Triple(R.string.team_folder_icon_filled, TeamFolderIconRules.FILLED, TeamFolderIconPalette.filled),
            )) {
                val shown =
                    categories.mapNotNull { category ->
                        val label = string(category.label)
                        val names =
                            if (filtering) category.items.filter { TeamFolderIconPalette.matches(words, it, label) } else category.items
                        if (names.isEmpty()) null else label to names
                    }
                if (shown.isEmpty()) continue
                matched = true
                list += Item.Heading(string(title))
                shown.forEach { (label, names) ->
                    if (!filtering) list += Item.Label(label)
                    names.forEach { list += Item.Preset(it, set) }
                }
            }
            var heading = ""
            val emoji =
                TeamFolderIconPalette.emoji.mapNotNull { category ->
                    if (category.label != 0) heading = string(category.label)
                    val entries =
                        if (filtering) {
                            category.items.filter { TeamFolderIconPalette.matches(words, it.second, heading) }
                        } else {
                            category.items
                        }
                    if (entries.isEmpty()) null else (if (category.label != 0) heading else null) to entries
                }
            if (emoji.isNotEmpty()) {
                matched = true
                list += Item.Heading(string(R.string.team_folder_icon_emoji))
                emoji.forEach { (label, entries) ->
                    if (label != null && !filtering) list += Item.Label(label)
                    entries.forEach { list += Item.Emoji(it.first, it.second) }
                }
            }
            if (!matched) list += Item.NoMatch(activity.getString(R.string.team_folder_icon_no_match, filter.trim()))
            items = list
            notifyDataSetChanged()
        }

        override fun getItemCount(): Int = items.size

        override fun getItemViewType(position: Int): Int =
            when (items[position]) {
                Item.Upload -> TYPE_UPLOAD
                is Item.Error -> TYPE_TEXT
                is Item.Heading -> TYPE_TEXT
                is Item.Label -> TYPE_TEXT
                Item.Colors -> TYPE_COLORS
                is Item.Preset -> TYPE_PRESET
                is Item.Emoji -> TYPE_EMOJI
                is Item.NoMatch -> TYPE_TEXT
            }

        override fun onCreateViewHolder(
            parent: ViewGroup,
            viewType: Int,
        ): RecyclerView.ViewHolder {
            val view =
                when (viewType) {
                    TYPE_UPLOAD -> uploadRow()
                    TYPE_COLORS -> LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
                    TYPE_PRESET, TYPE_EMOJI -> cell(viewType)
                    else -> TextView(activity)
                }
            if (view.layoutParams == null) {
                view.layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
            return object : RecyclerView.ViewHolder(view) {}
        }

        override fun onBindViewHolder(
            holder: RecyclerView.ViewHolder,
            position: Int,
        ) {
            when (val item = items[position]) {
                Item.Upload -> Unit
                is Item.Error -> bindText(holder.itemView as TextView, item.text, 13f, colors.pausedText, bold = true, top = 4)
                is Item.Heading -> {
                    bindText(holder.itemView as TextView, item.text.uppercase(), 12f, colors.textSecondary, bold = true, top = 18)
                    ViewCompat.setAccessibilityHeading(holder.itemView, true)
                }
                is Item.Label -> bindText(holder.itemView as TextView, item.text, 13f, colors.textSecondary, bold = false, top = 8)
                is Item.NoMatch -> bindText(holder.itemView as TextView, item.text, 14f, colors.textSecondary, bold = false, top = 16)
                Item.Colors -> bindColors(holder.itemView as LinearLayout)
                is Item.Preset -> bindPreset(holder.itemView as FrameLayout, item)
                is Item.Emoji -> bindEmoji(holder.itemView as FrameLayout, item)
            }
        }
    }

    private fun bindText(
        view: TextView,
        text: String,
        sizeSp: Float,
        color: Int,
        bold: Boolean,
        top: Int,
    ) {
        view.text = text
        view.textSize = sizeSp
        view.setTextColor(color)
        view.setTypeface(null, if (bold) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
        view.textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        view.setPadding(dp(4), dp(top), dp(4), dp(4))
        ViewCompat.setAccessibilityHeading(view, false)
    }

    // TeamFolderIconChooser.kt: "Upload Custom Image", which opens the system's photo picker.
    private fun uploadRow(): View {
        val row =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = views.rounded(colors.cardBackground, colors.cardBorder, 12)
                setPadding(dp(12), dp(12), dp(12), dp(12))
                isClickable = true
                isFocusable = true
                setOnClickListener { activity.pickIconPhoto(this@TeamFolderIconChooser) }
            }
        val glyph =
            ImageView(activity).apply {
                setImageBitmap(presets.get("image", TeamFolderIconRules.OUTLINE))
                imageTintList = ColorStateList.valueOf(colors.accent)
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }
        val texts = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        texts.addView(views.text(string(R.string.team_folder_icon_upload), 15f, bold = true))
        texts.addView(views.secondary(string(R.string.team_folder_icon_upload_hint)))
        row.addView(glyph, LinearLayout.LayoutParams(dp(24), dp(24)))
        row.addView(
            texts,
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(12) },
        )
        row.contentDescription = string(R.string.team_folder_icon_upload) + ". " + string(R.string.team_folder_icon_upload_hint)
        return FrameLayout(activity).apply {
            setPadding(dp(4), dp(8), dp(4), 0)
            addView(row)
        }
    }

    // TeamFolderIconChooser.kt: the palette in its rows of twelve hues; the picked color is ringed. Each color is as
    // wide as a twelfth of a phone's width allows, and no wider than SWATCH_DP on a tablet.
    private fun bindColors(box: LinearLayout) {
        box.removeAllViews()
        box.setPadding(dp(4), dp(4), dp(4), dp(4))
        val picked = draft.base?.color
        val across = activity.resources.configuration.screenWidthDp - GRID_SIDES_DP
        val side = dp(minOf(SWATCH_DP, across / TeamFolderIconPalette.COLOR_COLUMNS - SWATCH_GAP_DP * 2))
        TeamFolderIconPalette.colors.chunked(TeamFolderIconPalette.COLOR_COLUMNS).forEach { hues ->
            val line = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
            hues.forEach { hex ->
                val swatch =
                    Square(activity).apply {
                        val chosen = hex == picked
                        val ring = if (chosen) colors.textPrimary else colors.cardBorder
                        val fill = CustomIconRenderer.parseColor(hex) ?: colors.cardBorder
                        background =
                            GradientDrawable().apply {
                                shape = GradientDrawable.OVAL
                                setColor(fill)
                                setStroke(dp(if (chosen) 3 else 1), ring)
                            }
                        isSelected = chosen
                        isClickable = true
                        isFocusable = true
                        contentDescription = hex
                        setOnClickListener { pickColor(hex) }
                    }
                line.addView(
                    swatch,
                    LinearLayout.LayoutParams(side, side).apply {
                        setMargins(dp(SWATCH_GAP_DP), dp(SWATCH_GAP_DP), dp(SWATCH_GAP_DP), dp(SWATCH_GAP_DP))
                    },
                )
            }
            box.addView(line)
        }
    }

    private fun cell(viewType: Int): FrameLayout =
        Square(activity).apply {
            isClickable = true
            isFocusable = true
            layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            val size = if (viewType == TYPE_PRESET) dp(24) else ViewGroup.LayoutParams.WRAP_CONTENT
            val inner =
                if (viewType == TYPE_PRESET) {
                    ImageView(activity).apply { importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO }
                } else {
                    TextView(activity).apply {
                        textSize = 24f
                        gravity = Gravity.CENTER
                        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                    }
                }
            addView(inner, FrameLayout.LayoutParams(size, size, Gravity.CENTER))
        }

    private fun cellBackground(picked: Boolean) =
        if (picked) {
            views.rounded(colors.focusBackground, colors.accent, 8).also { it.setStroke(dp(2), colors.accent) }
        } else {
            null
        }

    private fun bindPreset(
        cell: FrameLayout,
        item: Item.Preset,
    ) {
        val base = draft.base
        val picked =
            base?.type == com.newsblur.domain.CustomIcon.TYPE_PRESET &&
                base.data == item.name &&
                (base.set ?: TeamFolderIconRules.OUTLINE) == item.set
        (cell.getChildAt(0) as ImageView).apply {
            setImageBitmap(presets.get(item.name, item.set))
            imageTintList = ColorStateList.valueOf(tint)
        }
        cell.background = cellBackground(picked)
        cell.isSelected = picked
        cell.contentDescription = item.name.replace('-', ' ')
        cell.setOnClickListener { pickPreset(item.name, item.set) }
    }

    private fun bindEmoji(
        cell: FrameLayout,
        item: Item.Emoji,
    ) {
        val base = draft.base
        val picked = base?.type == com.newsblur.domain.CustomIcon.TYPE_EMOJI && base.data == item.emoji
        (cell.getChildAt(0) as TextView).text = item.emoji
        cell.background = cellBackground(picked)
        cell.isSelected = picked
        cell.contentDescription = item.emoji
        cell.setOnClickListener { pickEmoji(item.emoji) }
    }

    /** A cell as tall as it is wide, so the grid's cells and the palette's colors stay square at any width. */
    private class Square(
        context: android.content.Context,
    ) : FrameLayout(context) {
        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            super.onMeasure(widthMeasureSpec, widthMeasureSpec)
        }
    }

    // TeamFolderIconChooser.kt: the bundled icons decoded once while the chooser is open, untinted, so a color picked
    // only tints the cells again.
    private inner class PresetBitmaps {
        private val size = dp(24)
        private val cache =
            object : LruCache<String, Bitmap>(PRESET_CACHE_KB) {
                override fun sizeOf(
                    key: String,
                    value: Bitmap,
                ): Int = value.byteCount / 1024
            }

        fun get(
            name: String,
            set: String,
        ): Bitmap? {
            val key = "$set/$name"
            cache.get(key)?.let { return it }
            return CustomIconRenderer.renderPreset(activity, name, set, size, null)?.also { cache.put(key, it) }
        }
    }

    private companion object {
        const val TYPE_UPLOAD = 1
        const val TYPE_TEXT = 2
        const val TYPE_COLORS = 3
        const val TYPE_PRESET = 4
        const val TYPE_EMOJI = 5

        // TeamFolderIconChooser.kt: a cell of the grid, and the fewest cells across a narrow phone.
        const val CELL_DP = 48
        const val MIN_SPAN = 6

        // TeamFolderIconChooser.kt: the grid's padding and the palette's own, on both sides; a color's largest size
        // and the room around it.
        const val GRID_SIDES_DP = 32
        const val SWATCH_DP = 40
        const val SWATCH_GAP_DP = 3
        const val PRESET_CACHE_KB = 12 * 1024

        /**
         * A photo as the icon's PNG, made the way the server makes its 128 point icon (apps/reader/views.py
         * _process_icon_upload): its longest side TeamFolderIconRules.IMAGE_SIDE at most, its shape kept, centered on a
         * clear square, so the chooser's preview is the icon the folder gets. It is decoded straight to that size, so a
         * camera photo is never decoded whole, and turned the way it was taken: from Android 9 the decoder does that
         * itself, and before it BitmapFactory leaves the photo as the camera stored it, so its EXIF orientation is read
         * and applied here (TeamFolderIconRules.upright). Null when it can't be read as an image.
         */
        fun iconImage(
            resolver: ContentResolver,
            uri: Uri,
        ): ByteArray? =
            try {
                val bitmap =
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                        ImageDecoder.decodeBitmap(ImageDecoder.createSource(resolver, uri)) { decoder, info, _ ->
                            val (width, height) = TeamFolderIconRules.fitted(info.size.width, info.size.height)
                            decoder.setTargetSize(width, height)
                            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                        }
                    } else {
                        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
                        val options =
                            BitmapFactory.Options().apply {
                                inSampleSize = TeamFolderIconRules.sampleSize(bounds.outWidth, bounds.outHeight)
                            }
                        val decoded = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
                        decoded?.let {
                            val (width, height) = TeamFolderIconRules.fitted(it.width, it.height)
                            upright(Bitmap.createScaledBitmap(it, width, height, true), orientation(resolver, uri))
                        }
                    }
                bitmap?.let { png(squared(it)) }
            } catch (_: IOException) {
                null
            } catch (_: SecurityException) {
                null
            } catch (_: IllegalArgumentException) {
                null
            }

        // TeamFolderIconChooser.kt: the photo's EXIF orientation, read with the framework's ExifInterface as
        // StoryImageLoader.kt reads it; a photo without one, or whose EXIF can't be read, is taken as stored.
        private fun orientation(
            resolver: ContentResolver,
            uri: Uri,
        ): Int =
            runCatching {
                resolver.openInputStream(uri)?.use { stream ->
                    ExifInterface(stream).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
                }
            }.getOrNull() ?: ExifInterface.ORIENTATION_NORMAL

        // TeamFolderIconChooser.kt: the square icon as the PNG Save sends.
        private fun png(image: Bitmap): ByteArray {
            val out = ByteArrayOutputStream()
            image.compress(Bitmap.CompressFormat.PNG, 100, out)
            return out.toByteArray()
        }

        // TeamFolderIconChooser.kt: the scaled photo turned and mirrored the way it was taken, its sides swapped by a
        // quarter turn; one already upright is kept as it is.
        private fun upright(
            image: Bitmap,
            orientation: Int,
        ): Bitmap {
            if (orientation == ExifInterface.ORIENTATION_NORMAL || orientation == ExifInterface.ORIENTATION_UNDEFINED) return image
            val stored = IntArray(image.width * image.height)
            image.getPixels(stored, 0, image.width, 0, 0, image.width, image.height)
            val shown = TeamFolderIconRules.upright(TeamIconPixels(image.width, image.height, stored), orientation)
            return Bitmap.createBitmap(shown.pixels, shown.width, shown.height, Bitmap.Config.ARGB_8888)
        }

        private fun squared(image: Bitmap): Bitmap {
            val side = maxOf(image.width, image.height)
            if (image.width == image.height) return image
            val square = Bitmap.createBitmap(side, side, Bitmap.Config.ARGB_8888)
            Canvas(square).drawBitmap(image, (side - image.width) / 2f, (side - image.height) / 2f, null)
            return square
        }
    }
}
