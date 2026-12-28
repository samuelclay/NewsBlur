package com.newsblur.view

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.content.Context
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.LinearGradient
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.text.TextUtils
import android.util.AttributeSet
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewOutlineProvider
import android.view.animation.DecelerateInterpolator
import android.view.animation.LinearInterpolator
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.ColorInt
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.google.android.material.progressindicator.CircularProgressIndicator
import com.newsblur.R
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.UIUtils

/**
 * ReaderToastCardView.kt: unified 6F Top Band-Strip Card toast for Android story reader,
 * story list, and status notifications. Matches iOS ReaderToastCardView.swift with a clipped
 * 3.5dp top accent strip (animated shimmer while loading), concentric 32dp icon well,
 * 1- or 2-line copy, optional Cancel button (loading only, never Retry), and × dismiss on error.
 */
class ReaderToastCardView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0,
) : FrameLayout(context, attrs, defStyleAttr) {

    enum class Style {
        LOADING,
        SAVED,
        SUCCESS,
        INFO,
        ERROR,
    }

    data class Palette(
        @ColorInt val surfaceColor: Int,
        @ColorInt val borderColor: Int,
        @ColorInt val titleColor: Int,
        @ColorInt val subtitleColor: Int,
        @ColorInt val buttonBorderColor: Int,
        @ColorInt val buttonTextColor: Int,
        @ColorInt val dismissBackgroundColor: Int,
        val isDark: Boolean,
    )

    companion object {
        @ColorInt const val COLOR_SUNRISE_GOLD = 0xFFD9A621.toInt()
        @ColorInt const val COLOR_SUCCESS_GREEN = 0xFF3D8B40.toInt()
        @ColorInt const val COLOR_ERROR_CRIMSON = 0xFFC94A38.toInt()
        @ColorInt const val COLOR_INFO_STEEL = 0xFF2C5E8A.toInt()

        private const val CARD_CORNER_RADIUS_DP = 15f
        private const val TOP_BAND_HEIGHT_DP = 3.5f
        private const val ICON_WELL_SIZE_DP = 32
        private const val ICON_WELL_RADIUS_DP = 9f
        private const val MAX_CARD_WIDTH_DP = 400
        private const val SHIMMER_DURATION_MS = 1350L

        /**
         * ReaderToastCardView.kt centralizes all 4 NewsBlur theme palettes (light, sepia, dark, black).
         */
        @JvmStatic
        fun paletteFor(theme: ThemeValue, isSystemNightMode: Boolean = false): Palette {
            val resolved = when (theme) {
                ThemeValue.AUTO -> if (isSystemNightMode) ThemeValue.DARK else ThemeValue.LIGHT
                else -> theme
            }
            return when (resolved) {
                ThemeValue.BLACK -> Palette(
                    surfaceColor = 0xFF1C1D21.toInt(),
                    borderColor = 0x2EFFFFFF,
                    titleColor = 0xFFF5F3EE.toInt(),
                    subtitleColor = 0x91F5F3EE.toInt(),
                    buttonBorderColor = 0x33FFFFFF,
                    buttonTextColor = 0xEBF5F3EE.toInt(),
                    dismissBackgroundColor = 0x1AFFFFFF,
                    isDark = true,
                )
                ThemeValue.DARK -> Palette(
                    surfaceColor = 0xFF2E3035.toInt(),
                    borderColor = 0x26FFFFFF,
                    titleColor = 0xFFF3F0EB.toInt(),
                    subtitleColor = 0x94F3F0EB.toInt(),
                    buttonBorderColor = 0x2EFFFFFF,
                    buttonTextColor = 0xEBF3F0EB.toInt(),
                    dismissBackgroundColor = 0x1AFFFFFF,
                    isDark = true,
                )
                ThemeValue.SEPIA -> Palette(
                    surfaceColor = 0xFFFCF4E6.toInt(),
                    borderColor = 0x335F4820,
                    titleColor = 0xFF2C2316.toInt(),
                    subtitleColor = 0x942C2316.toInt(),
                    buttonBorderColor = 0x334A3718,
                    buttonTextColor = 0xEB2C2316.toInt(),
                    dismissBackgroundColor = 0x144A3718,
                    isDark = false,
                )
                ThemeValue.LIGHT, ThemeValue.AUTO -> Palette(
                    surfaceColor = 0xFFFFFFFF.toInt(),
                    borderColor = 0x1F000000,
                    titleColor = 0xFF1D1B18.toInt(),
                    subtitleColor = 0x8F1D1B18.toInt(),
                    buttonBorderColor = 0x22000000,
                    buttonTextColor = 0xEB1D1B18.toInt(),
                    dismissBackgroundColor = 0x10000000,
                    isDark = false,
                )
            }
        }

        @JvmStatic
        @ColorInt
        fun resolveBandColor(style: Style, @ColorInt accentColor: Int?): Int =
            when (style) {
                Style.LOADING -> accentColor ?: COLOR_SUNRISE_GOLD
                Style.SAVED -> COLOR_SUNRISE_GOLD
                Style.SUCCESS -> COLOR_SUCCESS_GREEN
                Style.INFO -> accentColor ?: COLOR_INFO_STEEL
                Style.ERROR -> COLOR_ERROR_CRIMSON
            }

        @JvmStatic
        @ColorInt
        fun foregroundAccent(@ColorInt bandColor: Int, isDark: Boolean): Int =
            if (isDark) ColorUtils.blendARGB(bandColor, Color.WHITE, 0.45f) else bandColor

        /**
         * ReaderToastCardView.kt parses a clean host subtitle like "theverge.com · Text" from a permalink.
         */
        @JvmStatic
        fun hostSubtitle(permalink: String?, suffix: String?): String? {
            var host = ""
            if (!permalink.isNullOrBlank()) {
                val parsedHost = try {
                    java.net.URI(permalink.trim()).host
                } catch (_: Exception) {
                    Uri.parse(permalink.trim()).host
                }
                host = (parsedHost ?: "").lowercase()
                if (host.startsWith("www.")) {
                    host = host.removePrefix("www.")
                }
            }
            val cleanSuffix = suffix?.trim().orEmpty()
            return when {
                host.isNotEmpty() && cleanSuffix.isNotEmpty() -> "$host · $cleanSuffix"
                host.isNotEmpty() -> host
                cleanSuffix.isNotEmpty() -> cleanSuffix
                else -> null
            }
        }

        @JvmStatic
        @ColorInt
        fun bandColorFromHex(hex: String?): Int? {
            if (hex.isNullOrBlank()) return null
            val fallback = Color.TRANSPARENT
            val parsed = UIUtils.decodeColourValue(hex, fallback)
            return if (parsed == fallback) null else parsed
        }

        /**
         * ReaderToastCardView.kt shows or updates a floating 6F Top Band-Strip card attached to any
         * FrameLayout container (such as android.R.id.content or StoryImageViewer).
         */
        @JvmStatic
        @JvmOverloads
        fun showInContainer(
            container: FrameLayout,
            title: String,
            subtitle: String? = null,
            style: Style = Style.INFO,
            @ColorInt accentColor: Int? = null,
            showsDismissButton: Boolean = (style == Style.ERROR),
            autoDismissMs: Long = if (style == Style.ERROR) 3200L else 1800L,
            theme: ThemeValue = ThemeValue.LIGHT,
            bottomMarginDp: Int = 24,
        ): ReaderToastCardView {
            val tagKey = "reader_toast_card_overlay"
            val existing = (0 until container.childCount)
                .map { container.getChildAt(it) }
                .firstOrNull { it is ReaderToastCardView && it.tag == tagKey } as? ReaderToastCardView
            val marginH = UIUtils.dp2px(container.context, 13)
            val navBottom = androidx.core.view.ViewCompat.getRootWindowInsets(container)
                ?.getInsets(androidx.core.view.WindowInsetsCompat.Type.navigationBars())
                ?.bottom ?: 0
            val targetBottomMargin = navBottom + UIUtils.dp2px(container.context, bottomMarginDp)
            val toast = existing?.also { view ->
                (view.layoutParams as? LayoutParams)?.let { lp ->
                    if (lp.bottomMargin != targetBottomMargin) {
                        lp.bottomMargin = targetBottomMargin
                        view.layoutParams = lp
                    }
                }
            } ?: ReaderToastCardView(container.context).apply {
                tag = tagKey
                val params = LayoutParams(
                    LayoutParams.MATCH_PARENT,
                    LayoutParams.WRAP_CONTENT,
                    Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL,
                ).apply {
                    leftMargin = marginH
                    rightMargin = marginH
                    bottomMargin = targetBottomMargin
                }
                container.addView(this, params)
            }
            toast.bringToFront()
            toast.show(
                title = title,
                subtitle = subtitle,
                style = style,
                accentColor = accentColor,
                onCancel = null,
                showsDismissButton = showsDismissButton,
                autoDismissMs = autoDismissMs,
                theme = theme,
            )
            return toast
        }

        /**
         * ReaderToastCardView.kt builds a compact 6F Top Band-Strip card drawable for feed-list
         * sync indicators (Main.java) and story-list status banners (ItemsList.java).
         */
        @JvmStatic
        fun buildCompactBandBackground(
            context: Context,
            theme: ThemeValue,
            @ColorInt bandColor: Int,
            cornerRadiusDp: Float = 9f,
            bandHeightDp: Float = 2.5f,
        ): Drawable {
            val isNight = (context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) ==
                Configuration.UI_MODE_NIGHT_YES
            val palette = paletteFor(theme, isNight)
            return CompactBandCardDrawable(
                surfaceColor = palette.surfaceColor,
                borderColor = palette.borderColor,
                bandColor = bandColor,
                cornerRadiusPx = UIUtils.dp2px(context, cornerRadiusDp),
                bandHeightPx = UIUtils.dp2px(context, bandHeightDp),
                borderWidthPx = UIUtils.dp2px(context, 1f).coerceAtLeast(1f),
            )
        }
    }

    private val cardRoot: FrameLayout
    private val topBandView: TopBandShimmerView
    private val iconWell: FrameLayout
    private val spinner: CircularProgressIndicator
    private val badgeIcon: ImageView
    private val titleView: TextView
    private val subtitleView: TextView
    private val cancelButton: TextView
    private val dismissButton: ImageButton
    private val cardBorderDrawable: GradientDrawable

    private var currentTheme: ThemeValue = ThemeValue.LIGHT
    private var currentStyle: Style = Style.LOADING
    @ColorInt private var currentAccentColor: Int? = null
    private var onCancelHandler: (() -> Unit)? = null
    private var presentationGeneration: Long = 0
    private var autoDismissRunnable: Runnable? = null

    val style: Style get() = currentStyle
    val currentTitle: String get() = titleView.text?.toString().orEmpty()
    val currentSubtitle: String get() = subtitleView.text?.toString().orEmpty()
    val isCancelVisible: Boolean get() = cancelButton.visibility == View.VISIBLE
    val isDismissVisible: Boolean get() = dismissButton.visibility == View.VISIBLE
    @get:ColorInt val resolvedBandColor: Int get() = resolveBandColor(currentStyle, currentAccentColor)

    init {
        clipChildren = false
        clipToPadding = false
        visibility = View.GONE

        val cornerPx = UIUtils.dp2px(context, CARD_CORNER_RADIUS_DP)
        val bandHeightPx = UIUtils.dp2px(context, TOP_BAND_HEIGHT_DP).toInt().coerceAtLeast(3)
        val iconWellPx = UIUtils.dp2px(context, ICON_WELL_SIZE_DP)
        val iconSizePx = UIUtils.dp2px(context, 16)
        val padH = UIUtils.dp2px(context, 11)
        val padV = UIUtils.dp2px(context, 10)
        val gap = UIUtils.dp2px(context, 10)

        cardBorderDrawable = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = cornerPx
        }

        cardRoot = FrameLayout(context).apply {
            background = cardBorderDrawable
            elevation = UIUtils.dp2px(context, 8f)
            clipToOutline = true
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, cornerPx)
                }
            }
            isClickable = true
            isFocusable = true
        }
        addView(
            cardRoot,
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL),
        )

        val column = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
        }
        cardRoot.addView(column, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        topBandView = TopBandShimmerView(context)
        column.addView(topBandView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, bandHeightPx))

        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(padH, padV, padH, padV)
        }
        column.addView(row, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT))

        iconWell = FrameLayout(context)
        row.addView(iconWell, LinearLayout.LayoutParams(iconWellPx, iconWellPx))

        spinner = CircularProgressIndicator(context).apply {
            isIndeterminate = true
            indicatorSize = iconSizePx
            trackThickness = UIUtils.dp2px(context, 2)
            trackCornerRadius = UIUtils.dp2px(context, 2)
        }
        iconWell.addView(spinner, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER))

        badgeIcon = ImageView(context).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            visibility = View.GONE
        }
        iconWell.addView(badgeIcon, LayoutParams(iconSizePx, iconSizePx, Gravity.CENTER))

        val textColumn = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
        }
        val textParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
            marginStart = gap
        }
        row.addView(textColumn, textParams)

        titleView = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f)
            typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
        }
        textColumn.addView(titleView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT))

        subtitleView = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
            visibility = View.GONE
        }
        val subtitleParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            topMargin = UIUtils.dp2px(context, 2)
        }
        textColumn.addView(subtitleView, subtitleParams)

        cancelButton = TextView(context).apply {
            text = context.getString(android.R.string.cancel)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            gravity = Gravity.CENTER
            val btnPadH = UIUtils.dp2px(context, 10)
            val btnPadV = UIUtils.dp2px(context, 5)
            setPadding(btnPadH, btnPadV, btnPadH, btnPadV)
            isClickable = true
            isFocusable = true
            visibility = View.GONE
            setOnClickListener {
                val handler = onCancelHandler
                onCancelHandler = null
                hide(animated = true)
                handler?.invoke()
            }
        }
        val cancelParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginStart = gap
        }
        row.addView(cancelButton, cancelParams)

        val dismissSize = UIUtils.dp2px(context, 26)
        val dismissPad = UIUtils.dp2px(context, 6)
        dismissButton = ImageButton(context).apply {
            setImageResource(R.drawable.ic_window_light_close)
            scaleType = ImageView.ScaleType.FIT_CENTER
            setPadding(dismissPad, dismissPad, dismissPad, dismissPad)
            contentDescription = context.getString(android.R.string.cancel)
            visibility = View.GONE
            setOnClickListener { hide(animated = true) }
        }
        val dismissParams = LinearLayout.LayoutParams(dismissSize, dismissSize).apply {
            marginStart = gap
        }
        row.addView(dismissButton, dismissParams)

        applyThemeAndStyle()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val maxWidthPx = UIUtils.dp2px(context, MAX_CARD_WIDTH_DP)
        val specSize = MeasureSpec.getSize(widthMeasureSpec)
        val constrainedSpec = if (specSize > maxWidthPx) {
            MeasureSpec.makeMeasureSpec(maxWidthPx, MeasureSpec.getMode(widthMeasureSpec))
        } else {
            widthMeasureSpec
        }
        super.onMeasure(constrainedSpec, heightMeasureSpec)
    }

    override fun onDetachedFromWindow() {
        cancelAutoDismiss()
        topBandView.stopShimmer()
        super.onDetachedFromWindow()
    }

    fun updateTheme(theme: ThemeValue) {
        currentTheme = theme
        applyThemeAndStyle()
    }

    @JvmOverloads
    fun show(
        title: String,
        subtitle: String? = null,
        style: Style = Style.INFO,
        @ColorInt accentColor: Int? = null,
        onCancel: (() -> Unit)? = null,
        showsDismissButton: Boolean = (style == Style.ERROR),
        autoDismissMs: Long = 0L,
        theme: ThemeValue = currentTheme,
    ) {
        cancelAutoDismiss()
        presentationGeneration += 1
        currentTheme = theme
        currentStyle = style
        currentAccentColor = accentColor
        onCancelHandler = if (style == Style.LOADING) onCancel else null

        titleView.text = title
        val cleanSubtitle = subtitle?.trim().orEmpty()
        subtitleView.text = cleanSubtitle
        subtitleView.visibility = if (cleanSubtitle.isEmpty()) View.GONE else View.VISIBLE

        val showCancel = (style == Style.LOADING && onCancel != null)
        cancelButton.visibility = if (showCancel) View.VISIBLE else View.GONE
        dismissButton.visibility = if (!showCancel && showsDismissButton) View.VISIBLE else View.GONE

        applyThemeAndStyle()

        animate().cancel()
        val wasHidden = visibility != View.VISIBLE || alpha < 0.99f
        if (wasHidden) {
            visibility = View.VISIBLE
            alpha = 0f
            translationY = UIUtils.dp2px(context, 12f)
            animate()
                .alpha(1f)
                .translationY(0f)
                .setDuration(240L)
                .setInterpolator(DecelerateInterpolator(1.8f))
                .setListener(null)
                .start()
        } else {
            alpha = 1f
            translationY = 0f
        }

        if (autoDismissMs > 0L) {
            val targetGen = presentationGeneration
            val runnable = Runnable {
                if (presentationGeneration == targetGen) {
                    hide(animated = true)
                }
            }
            autoDismissRunnable = runnable
            postDelayed(runnable, autoDismissMs)
        }
    }

    @JvmOverloads
    fun hide(animated: Boolean = true) {
        cancelAutoDismiss()
        presentationGeneration += 1
        onCancelHandler = null
        topBandView.stopShimmer()
        animate().cancel()

        if (visibility != View.VISIBLE) return
        if (!animated) {
            visibility = View.GONE
            alpha = 0f
            translationY = 0f
            return
        }

        val targetGen = presentationGeneration
        animate()
            .alpha(0f)
            .translationY(UIUtils.dp2px(context, 10f))
            .setDuration(180L)
            .setListener(object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(animation: Animator) {
                    if (presentationGeneration == targetGen) {
                        visibility = View.GONE
                        translationY = 0f
                    }
                }
            })
            .start()
    }

    private fun cancelAutoDismiss() {
        autoDismissRunnable?.let(::removeCallbacks)
        autoDismissRunnable = null
    }

    private fun applyThemeAndStyle() {
        val isNight = (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) ==
            Configuration.UI_MODE_NIGHT_YES
        val palette = paletteFor(currentTheme, isNight)
        val bandColor = resolveBandColor(currentStyle, currentAccentColor)
        val fgAccent = foregroundAccent(bandColor, palette.isDark)

        cardBorderDrawable.setColor(palette.surfaceColor)
        cardBorderDrawable.setStroke(UIUtils.dp2px(context, 1).coerceAtLeast(1), palette.borderColor)

        topBandView.setBandColor(bandColor)

        val wellBg = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = UIUtils.dp2px(context, ICON_WELL_RADIUS_DP)
            setColor(ColorUtils.setAlphaComponent(bandColor, if (palette.isDark) 76 else 34))
        }
        iconWell.background = wellBg

        titleView.setTextColor(palette.titleColor)
        subtitleView.setTextColor(palette.subtitleColor)

        cancelButton.setTextColor(palette.buttonTextColor)
        cancelButton.background = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = UIUtils.dp2px(context, 8f)
            setColor(Color.TRANSPARENT)
            setStroke(UIUtils.dp2px(context, 1).coerceAtLeast(1), palette.buttonBorderColor)
        }

        dismissButton.background = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = UIUtils.dp2px(context, 8f)
            setColor(palette.dismissBackgroundColor)
        }
        dismissButton.imageTintList = ColorStateList.valueOf(palette.subtitleColor)

        when (currentStyle) {
            Style.LOADING -> {
                spinner.visibility = View.VISIBLE
                badgeIcon.visibility = View.GONE
                spinner.setIndicatorColor(fgAccent)
                spinner.trackColor = ColorUtils.setAlphaComponent(fgAccent, 60)
                topBandView.startShimmer()
            }
            Style.SAVED -> {
                spinner.visibility = View.GONE
                badgeIcon.visibility = View.VISIBLE
                badgeIcon.setImageDrawable(ContextCompat.getDrawable(context, R.drawable.ic_star_active))
                badgeIcon.imageTintList = ColorStateList.valueOf(fgAccent)
                topBandView.stopShimmer()
            }
            Style.SUCCESS -> {
                spinner.visibility = View.GONE
                badgeIcon.visibility = View.VISIBLE
                badgeIcon.setImageDrawable(ContextCompat.getDrawable(context, R.drawable.ic_checkmark))
                badgeIcon.imageTintList = ColorStateList.valueOf(fgAccent)
                topBandView.stopShimmer()
            }
            Style.INFO -> {
                spinner.visibility = View.GONE
                badgeIcon.visibility = View.VISIBLE
                badgeIcon.setImageDrawable(ContextCompat.getDrawable(context, R.drawable.ic_trainer_info))
                badgeIcon.imageTintList = ColorStateList.valueOf(fgAccent)
                topBandView.stopShimmer()
            }
            Style.ERROR -> {
                spinner.visibility = View.GONE
                badgeIcon.visibility = View.VISIBLE
                badgeIcon.setImageDrawable(ContextCompat.getDrawable(context, R.drawable.ic_offline))
                badgeIcon.imageTintList = ColorStateList.valueOf(fgAccent)
                topBandView.stopShimmer()
            }
        }
    }

    /**
     * ReaderToastCardView.kt renders the 3.5dp top accent strip with a subtle luminous shimmer sweep while loading.
     */
    private class TopBandShimmerView(context: Context) : View(context) {
        private val basePaint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val shimmerPaint = Paint(Paint.ANTI_ALIAS_FLAG)
        private var shimmerFraction = -0.5f
        private var shimmerAnimator: ValueAnimator? = null
        private var shimmering = false

        fun setBandColor(@ColorInt color: Int) {
            basePaint.color = color
            invalidate()
        }

        fun startShimmer() {
            if (shimmering) return
            shimmering = true
            shimmerAnimator?.cancel()
            shimmerAnimator = ValueAnimator.ofFloat(-0.5f, 1.5f).apply {
                duration = SHIMMER_DURATION_MS
                repeatCount = ValueAnimator.INFINITE
                interpolator = LinearInterpolator()
                addUpdateListener {
                    shimmerFraction = it.animatedValue as Float
                    invalidate()
                }
                start()
            }
        }

        fun stopShimmer() {
            shimmering = false
            shimmerAnimator?.cancel()
            shimmerAnimator = null
            invalidate()
        }

        override fun onDraw(canvas: Canvas) {
            val w = width.toFloat()
            val h = height.toFloat()
            if (w <= 0f || h <= 0f) return
            canvas.drawRect(0f, 0f, w, h, basePaint)
            if (shimmering) {
                val bandW = (w * 0.45f).coerceAtLeast(48f)
                val centerX = w * shimmerFraction
                shimmerPaint.shader = LinearGradient(
                    centerX - bandW / 2f,
                    0f,
                    centerX + bandW / 2f,
                    0f,
                    intArrayOf(Color.TRANSPARENT, Color.argb(190, 255, 255, 255), Color.TRANSPARENT),
                    floatArrayOf(0f, 0.5f, 1f),
                    Shader.TileMode.CLAMP,
                )
                canvas.drawRect(0f, 0f, w, h, shimmerPaint)
            }
        }
    }

    /**
     * ReaderToastCardView.kt draws a compact 6F Top Band-Strip card for the feed list sync pill and story list banner.
     */
    private class CompactBandCardDrawable(
        @ColorInt private val surfaceColor: Int,
        @ColorInt private val borderColor: Int,
        @ColorInt private val bandColor: Int,
        private val cornerRadiusPx: Float,
        private val bandHeightPx: Float,
        private val borderWidthPx: Float,
    ) : Drawable() {
        private val surfacePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = surfaceColor
            style = Paint.Style.FILL
        }
        private val bandPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = bandColor
            style = Paint.Style.FILL
        }
        private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = borderColor
            style = Paint.Style.STROKE
            strokeWidth = borderWidthPx
        }
        private val rect = RectF()
        private val clipPath = Path()

        override fun draw(canvas: Canvas) {
            val b = bounds
            if (b.isEmpty) return
            rect.set(b)
            clipPath.reset()
            clipPath.addRoundRect(rect, cornerRadiusPx, cornerRadiusPx, Path.Direction.CW)

            val save = canvas.save()
            canvas.clipPath(clipPath)
            canvas.drawRect(rect, surfacePaint)
            canvas.drawRect(rect.left, rect.top, rect.right, rect.top + bandHeightPx, bandPaint)
            canvas.restoreToCount(save)

            val halfStroke = borderWidthPx / 2f
            rect.inset(halfStroke, halfStroke)
            canvas.drawRoundRect(rect, cornerRadiusPx, cornerRadiusPx, borderPaint)
        }

        override fun setAlpha(alpha: Int) {
            surfacePaint.alpha = alpha
            bandPaint.alpha = alpha
            borderPaint.alpha = alpha
        }

        override fun setColorFilter(colorFilter: ColorFilter?) {
            surfacePaint.colorFilter = colorFilter
            bandPaint.colorFilter = colorFilter
            borderPaint.colorFilter = colorFilter
        }

        @Deprecated("Deprecated in Java")
        override fun getOpacity(): Int = PixelFormat.TRANSLUCENT
    }
}
