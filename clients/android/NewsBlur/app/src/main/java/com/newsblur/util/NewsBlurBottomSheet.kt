package com.newsblur.util

import android.app.Dialog
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Outline
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.google.android.material.bottomsheet.BottomSheetBehavior
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.google.android.material.button.MaterialButton
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import kotlin.math.roundToInt

/**
 * NewsBlurBottomSheet.kt configures BottomSheetDialog windows with Window Light's 24dp rounded
 * top corners, clean child clipping, half-height sizing, circular close buttons, and a shared
 * XML sheet container builder.
 */
object NewsBlurBottomSheet {
    private const val TOP_CORNER_RADIUS_DP = 24f
    private const val CLOSE_CIRCLE_DP = 30f
    private const val CLOSE_ICON_DP = 15f
    private const val CLOSE_TAP_TARGET_DP = 48f

    @JvmStatic
    @JvmOverloads
    fun createDialog(
        fragment: androidx.fragment.app.DialogFragment,
        softInputMode: Int = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE,
    ): Dialog =
        BottomSheetDialog(fragment.requireContext()).apply {
            behavior.skipCollapsed = true
            behavior.isFitToContents = true
            window?.setSoftInputMode(softInputMode)
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        }

    @JvmStatic
    fun expandWithTheme(
        dialog: Dialog,
        theme: PrefConstants.ThemeValue,
    ) {
        expandWithColor(dialog, ReaderSheetPalette.backgroundArgb(theme))
    }

    @JvmStatic
    fun expandWithColor(
        dialog: Dialog,
        colorArgb: Int,
    ) {
        val bottomSheetDialog = dialog as? BottomSheetDialog ?: return
        val bottomSheet =
            bottomSheetDialog.findViewById<FrameLayout>(com.google.android.material.R.id.design_bottom_sheet) ?: return
        val radius = TOP_CORNER_RADIUS_DP * dialog.context.resources.displayMetrics.density
        val radiusPx = radius.roundToInt()

        bottomSheet.backgroundTintList = null
        bottomSheet.background =
            GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadii = floatArrayOf(radius, radius, radius, radius, 0f, 0f, 0f, 0f)
                setColor(colorArgb)
            }
        // NewsBlurBottomSheet.kt extends the round-rect outline below the bottom edge so Outline.canClip()
        // stays true for top-only rounded corners on every supported API level (API 26+).
        bottomSheet.outlineProvider =
            object : ViewOutlineProvider() {
                override fun getOutline(
                    view: View,
                    outline: Outline,
                ) {
                    outline.setRoundRect(0, 0, view.width, view.height + radiusPx, radius)
                }
            }
        bottomSheet.clipToOutline = true
        bottomSheetDialog.behavior.state = BottomSheetBehavior.STATE_EXPANDED
    }

    @JvmStatic
    @JvmOverloads
    fun configureHalfHeight(
        dialog: Dialog,
        heightFraction: Float = 0.58f,
    ) {
        val bottomSheetDialog = dialog as? BottomSheetDialog ?: return
        val screenHeight = dialog.context.resources.displayMetrics.heightPixels
        bottomSheetDialog.behavior.maxHeight = (screenHeight * heightFraction).roundToInt()
    }

    /**
     * NewsBlurBottomSheet.kt builds a raised rounded card drawable (cardSurface + hairline border)
     * for XML bottom sheets and dialogs.
     */
    @JvmStatic
    @JvmOverloads
    fun makeCardDrawable(
        context: Context,
        theme: PrefConstants.ThemeValue,
        cornerRadiusDp: Float = 13f,
        strokeColorArgb: Int = ReaderSheetPalette.borderArgb(theme),
        strokeWidthDp: Float = 0.75f,
    ): GradientDrawable {
        val density = context.resources.displayMetrics.density
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = cornerRadiusDp * density
            setColor(ReaderSheetPalette.cardBackgroundArgb(theme))
            setStroke((strokeWidthDp * density).roundToInt().coerceAtLeast(1), strokeColorArgb)
        }
    }

    /**
     * NewsBlurBottomSheet.kt creates a continuous Window Light XML sheet shell with a 36x4dp grab
     * handle, bold 19sp title header + circular × close button, safe navigation-bar bottom padding,
     * and optional footer buttons (11dp NewsBlur green primary CTA + flat secondary button).
     */
    @JvmStatic
    @JvmOverloads
    fun buildSheetContainer(
        context: Context,
        title: CharSequence,
        theme: PrefConstants.ThemeValue,
        onClose: View.OnClickListener,
        contentView: View,
        subtitle: CharSequence? = null,
        primaryLabel: CharSequence? = null,
        onPrimary: View.OnClickListener? = null,
        secondaryLabel: CharSequence? = null,
        onSecondary: View.OnClickListener? = null,
        flexibleContent: Boolean = false,
    ): LinearLayout {
        val density = context.resources.displayMetrics.density

        fun dp(value: Float): Int = (value * density).roundToInt()

        val baseTop = dp(8f)
        val baseBottom = dp(16f)
        val root =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                    )
                setBackgroundColor(ReaderSheetPalette.backgroundArgb(theme))
                setPadding(0, baseTop, 0, baseBottom)
            }
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val navBottom = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom
            view.setPadding(0, baseTop, 0, baseBottom + navBottom)
            insets
        }

        val handle =
            View(context).apply {
                background =
                    GradientDrawable().apply {
                        shape = GradientDrawable.RECTANGLE
                        cornerRadius = 2f * density
                        setColor(ReaderSheetPalette.grabberArgb(theme))
                    }
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }
        root.addView(
            handle,
            LinearLayout.LayoutParams(dp(36f), dp(4f)).apply {
                gravity = Gravity.CENTER_HORIZONTAL
                bottomMargin = dp(4f)
            },
        )

        val headerRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPaddingRelative(dp(20f), 0, dp(7f), dp(4f))
            }
        val titleStack =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
            }
        titleStack.addView(
            TextView(context).apply {
                text = title
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 19f)
                setTypeface(typeface, Typeface.BOLD)
                letterSpacing = -0.02f
                maxLines = 2
                ellipsize = TextUtils.TruncateAt.END
                setTextColor(ReaderSheetPalette.textPrimaryArgb(theme))
            },
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ),
        )
        if (!subtitle.isNullOrEmpty()) {
            titleStack.addView(
                TextView(context).apply {
                    text = subtitle
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                    maxLines = 2
                    ellipsize = TextUtils.TruncateAt.END
                    setTextColor(ReaderSheetPalette.textSecondaryArgb(theme))
                    setPadding(0, dp(2f), 0, 0)
                },
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ),
            )
        }
        headerRow.addView(
            titleStack,
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(4f)
            },
        )
        val closeButton =
            ImageButton(context).apply {
                styleCloseButton(this, theme)
                setOnClickListener(onClose)
            }
        headerRow.addView(closeButton, LinearLayout.LayoutParams(dp(48f), dp(48f)))
        root.addView(
            headerRow,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ),
        )

        val contentParams =
            if (flexibleContent) {
                LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
            } else {
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                )
            }
        root.addView(contentView, contentParams)

        if (!secondaryLabel.isNullOrEmpty() || !primaryLabel.isNullOrEmpty()) {
            val footer =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.END or Gravity.CENTER_VERTICAL
                    setPaddingRelative(dp(16f), dp(12f), dp(16f), 0)
                }
            if (!secondaryLabel.isNullOrEmpty()) {
                val secondaryButton =
                    MaterialButton(context).apply {
                        text = secondaryLabel
                        isAllCaps = false
                        letterSpacing = 0f
                        insetTop = 0
                        insetBottom = 0
                        minWidth = 0
                        minimumWidth = 0
                        cornerRadius = dp(11f)
                        elevation = 0f
                        stateListAnimator = null
                        strokeWidth = 0
                        backgroundTintList = ColorStateList.valueOf(Color.TRANSPARENT)
                        setPadding(dp(14f), 0, dp(14f), 0)
                        setTextColor(ReaderSheetPalette.textSecondaryArgb(theme))
                        rippleColor = ColorStateList.valueOf(ReaderSheetPalette.menuRowHighlightArgb(theme))
                        setOnClickListener(onSecondary ?: onClose)
                    }
                footer.addView(
                    secondaryButton,
                    LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(42f)),
                )
            }
            if (!primaryLabel.isNullOrEmpty()) {
                val primaryButton =
                    MaterialButton(context).apply {
                        text = primaryLabel
                        isAllCaps = false
                        letterSpacing = 0f
                        insetTop = 0
                        insetBottom = 0
                        minWidth = dp(96f)
                        cornerRadius = dp(11f)
                        setPadding(dp(18f), 0, dp(18f), 0)
                        setTypeface(typeface, Typeface.BOLD)
                        backgroundTintList = ColorStateList.valueOf(ReaderSheetPalette.primaryActionArgb(theme))
                        setTextColor(Color.WHITE)
                        setOnClickListener(onPrimary ?: onClose)
                    }
                footer.addView(
                    primaryButton,
                    LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(42f)).apply {
                        if (!secondaryLabel.isNullOrEmpty()) marginStart = dp(8f)
                    },
                )
            }
            root.addView(
                footer,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ),
            )
        }

        return root
    }

    /**
     * NewsBlurBottomSheet.kt styles a 48x48dp XML [ImageButton] to match WindowLightCloseButton:
     * a centered 30dp tinted circle with a 15dp × glyph and circular ripple.
     */
    @JvmStatic
    fun styleCloseButton(
        button: ImageButton,
        theme: PrefConstants.ThemeValue,
    ) {
        val density = button.resources.displayMetrics.density
        val minTapPx = (CLOSE_TAP_TARGET_DP * density).roundToInt()
        val circleInsetPx = (((CLOSE_TAP_TARGET_DP - CLOSE_CIRCLE_DP) / 2f) * density).roundToInt()
        val iconPaddingPx = (((CLOSE_TAP_TARGET_DP - CLOSE_ICON_DP) / 2f) * density).roundToInt()

        val circle =
            GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(ReaderSheetPalette.closeFillArgb(theme))
            }
        val mask =
            GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.WHITE)
            }
        val rippleColor = ColorStateList.valueOf(ReaderSheetPalette.menuRowHighlightArgb(theme))
        button.background =
            RippleDrawable(
                rippleColor,
                InsetDrawable(circle, circleInsetPx),
                InsetDrawable(mask, circleInsetPx),
            )
        button.setImageResource(R.drawable.ic_window_light_close)
        button.imageTintList = ColorStateList.valueOf(ReaderSheetPalette.textSecondaryArgb(theme))
        button.scaleType = ImageView.ScaleType.FIT_CENTER
        button.minimumWidth = minTapPx
        button.minimumHeight = minTapPx
        button.setPadding(iconPaddingPx, iconPaddingPx, iconPaddingPx, iconPaddingPx)
        if (button.contentDescription.isNullOrEmpty()) {
            button.contentDescription = button.context.getString(R.string.ui_bbfa773e5a63)
        }
    }
}
