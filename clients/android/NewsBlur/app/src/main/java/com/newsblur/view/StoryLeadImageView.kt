package com.newsblur.view

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Outline
import android.util.AttributeSet
import android.view.View
import android.view.ViewOutlineProvider
import androidx.appcompat.widget.AppCompatImageView

/**
 * StoryLeadImageView.kt shows a story's lead image in its header (fragment_readingitem.xml), cropped to fill a
 * shape the header layout decides (fragment/ReadingStoryHeader.kt): as wide as the header at a set
 * [aspectRatio], a fixed square, or, with no ratio and a height that matches its parent, the whole header behind
 * the title. It never asks for the image's own height, so a tall photograph cannot stretch the header. It tells
 * [onLoaded] whether util/ImageLoader.java gave it a picture or gave up.
 */
class StoryLeadImageView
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

        var cornerRadius: Float = 0f
            set(value) {
                field = value
                clipToOutline = value > 0f
                invalidateOutline()
            }

        var onLoaded: ((loaded: Boolean, sourceWidth: Int, sourceHeight: Int) -> Unit)? = null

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
            val width = getDefaultSize(0, widthMeasureSpec)
            val height =
                when {
                    aspectRatio > 0f -> (width / aspectRatio).toInt()
                    MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.EXACTLY -> MeasureSpec.getSize(heightMeasureSpec)
                    else -> 0
                }
            setMeasuredDimension(width, height)
        }

        fun setImageBitmap(
            bitmap: Bitmap?,
            sourceWidth: Int,
            sourceHeight: Int,
        ) {
            super.setImageBitmap(bitmap)
            if (bitmap != null) {
                onLoaded?.invoke(true, sourceWidth, sourceHeight)
            } else {
                onLoaded?.invoke(false, 0, 0)
            }
        }

        override fun setImageBitmap(bitmap: Bitmap?) {
            setImageBitmap(bitmap, bitmap?.width ?: 0, bitmap?.height ?: 0)
        }

        // ImageLoader.java sets its placeholder resource when an image cannot be had.
        override fun setImageResource(resId: Int) {
            super.setImageResource(resId)
            onLoaded?.invoke(false, 0, 0)
        }
    }
