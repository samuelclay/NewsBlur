package com.newsblur.view

import android.content.Context
import android.graphics.Outline
import android.util.AttributeSet
import android.view.View
import android.view.ViewOutlineProvider
import androidx.appcompat.widget.AppCompatImageView

/**
 * StoryRowImageView.kt is the story's image in the row layouts that draw it wide (database/StoryRowLayoutStyle.kt):
 * under the text (Timeline, Front Page), across the top of the card (Banner) or behind the whole row (Cover). It
 * is cropped to fill a shape the layout decides: as wide as it is given, up to [widthLimit], at a set [aspectRatio]
 * and no taller than [heightLimit]; or, with no ratio, whatever size its row gives it. It never asks for the
 * image's own height, so a tall photograph cannot stretch a row. When util/ImageLoader.java gives up on the
 * image it steps aside ([missingVisibility]), so the row closes up or shows what is behind it.
 */
class StoryRowImageView
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : AppCompatImageView(context, attrs) {
        /** Width over height, or 0 to take the size its layout gives it. */
        var aspectRatio: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        var widthLimit: Int = Int.MAX_VALUE
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        var heightLimit: Int = Int.MAX_VALUE
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        var cornerRadius: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                clipToOutline = value > 0f
                invalidateOutline()
            }

        /** What the view becomes when its image cannot be had: GONE to close the row up, INVISIBLE to show what is behind. */
        var missingVisibility: Int = View.GONE

        /** StoryRowStyle.kt closes the gap around a failed image when the text moves into its place. */
        var onImageCollapsed: (() -> Unit)? = null

        init {
            scaleType = ScaleType.CENTER_CROP
            outlineProvider =
                object : ViewOutlineProvider() {
                    override fun getOutline(
                        view: View,
                        outline: Outline,
                    ) {
                        outline.setRoundRect(0, 0, view.width, view.height, cornerRadius)
                    }
                }
        }

        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            val width = getDefaultSize(0, widthMeasureSpec).coerceAtMost(widthLimit)
            val height =
                when {
                    aspectRatio > 0f -> (width / aspectRatio).toInt().coerceAtMost(heightLimit)
                    MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.EXACTLY -> MeasureSpec.getSize(heightMeasureSpec)
                    else -> 0
                }
            setMeasuredDimension(width, height)
        }

        // ImageLoader.java sets its placeholder resource when an image cannot be had.
        override fun setImageResource(resId: Int) {
            super.setImageDrawable(null)
            visibility = missingVisibility
            if (missingVisibility == View.GONE) onImageCollapsed?.invoke()
        }
    }
