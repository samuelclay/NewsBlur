package com.newsblur.util

import android.app.Dialog
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Outline
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.graphics.drawable.RippleDrawable
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ImageView
import com.google.android.material.bottomsheet.BottomSheetBehavior
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import kotlin.math.roundToInt

/**
 * NewsBlurBottomSheet.kt configures BottomSheetDialog windows with Window Light's 24dp rounded
 * top corners, clean child clipping, half-height sizing, and circular close buttons for XML sheets.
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
