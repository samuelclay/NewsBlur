package com.newsblur.view

import android.content.Context
import android.graphics.Canvas
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.util.AttributeSet
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.widget.FrameLayout
import androidx.appcompat.widget.AppCompatImageView
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * StoryCardImageView.kt draws rounded/aspect-locked thumbnails for Grid and Magazine cards
 * (StoryGridCardView.kt, StoryMagazineCardView.kt) with a subtle 1px inset image outline, cached
 * desaturation filters for read/Terminal states, and a failure callback when ImageLoader.java
 * falls back to its placeholder resource.
 */
class StoryCardImageView
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : AppCompatImageView(context, attrs) {
        enum class Tone {
            NORMAL,
            READ,
            TERMINAL,
            TERMINAL_READ,
            GLASS_READ,
        }

        /** Width over height, or 0f to take the layout's own measured height. */
        var aspectRatio: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        var cornerRadiusPx: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                updateOutlineState()
            }

        /** When true, only the top two corners are clipped to [cornerRadiusPx]. */
        var roundTopOnly: Boolean = false
            set(value) {
                if (field == value) return
                field = value
                updateOutlineState()
            }

        /** When true, only the bottom two corners are clipped to [cornerRadiusPx]. */
        var roundBottomOnly: Boolean = false
            set(value) {
                if (field == value) return
                field = value
                updateOutlineState()
            }

        /** Subtle 1px inset border drawn over the image (0 disables the outline). */
        var outlineColor: Int = 0
            set(value) {
                if (field == value) return
                field = value
                outlinePaint.color = value
                invalidate()
            }

        var tone: Tone = Tone.NORMAL
            set(value) {
                if (field == value) return
                field = value
                colorFilter =
                    when (value) {
                        Tone.NORMAL -> null
                        Tone.READ -> FILTER_READ
                        Tone.TERMINAL -> FILTER_TERMINAL
                        Tone.TERMINAL_READ -> FILTER_TERMINAL_READ
                        Tone.GLASS_READ -> FILTER_GLASS_READ
                    }
            }

        /** Invoked once when ImageLoader.java reports a missing/failed bitmap via setImageResource. */
        var onImageFailed: (() -> Unit)? = null

        private val outlineStrokePx = max(1f, resources.displayMetrics.density * 0.75f)
        private val outlinePaint =
            Paint(Paint.ANTI_ALIAS_FLAG).apply {
                style = Paint.Style.STROKE
                strokeWidth = outlineStrokePx
            }
        private val outlineRect = RectF()
        private val clipPath = Path()
        private val cornerRadii = FloatArray(8)

        init {
            scaleType = ScaleType.CENTER_CROP
            outlineProvider =
                object : ViewOutlineProvider() {
                    override fun getOutline(
                        view: View,
                        outline: Outline,
                    ) {
                        val w = view.width
                        val h = view.height
                        if (w <= 0 || h <= 0) return
                        val r = cornerRadiusPx
                        when {
                            r <= 0f -> outline.setRect(0, 0, w, h)
                            roundTopOnly -> outline.setRoundRect(0, 0, w, h + r.roundToInt(), r)
                            roundBottomOnly -> outline.setRoundRect(0, -r.roundToInt(), w, h, r)
                            else -> outline.setRoundRect(0, 0, w, h, r)
                        }
                    }
                }
        }

        private fun updateOutlineState() {
            clipToOutline = cornerRadiusPx > 0f
            invalidateOutline()
            invalidate()
        }

        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            // StoryGridCardBinder.kt uses a full-bleed photo behind Cover and Glass. Let the text and
            // chosen minimum size the frame first. FrameLayout then measures the photo to fill it.
            if (parent is AspectFrameLayout &&
                layoutParams.height == ViewGroup.LayoutParams.MATCH_PARENT &&
                MeasureSpec.getMode(heightMeasureSpec) != MeasureSpec.EXACTLY
            ) {
                super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(0, MeasureSpec.EXACTLY))
                return
            }
            if (aspectRatio > 0f) {
                val widthMode = MeasureSpec.getMode(widthMeasureSpec)
                val width = MeasureSpec.getSize(widthMeasureSpec)
                if (widthMode != MeasureSpec.UNSPECIFIED && width > 0) {
                    val height = (width / aspectRatio).roundToInt().coerceAtLeast(1)
                    val finalHeight =
                        if (MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.EXACTLY) {
                            MeasureSpec.getSize(heightMeasureSpec)
                        } else if (MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.AT_MOST) {
                            height.coerceAtMost(MeasureSpec.getSize(heightMeasureSpec))
                        } else {
                            height
                        }
                    setMeasuredDimension(width, finalHeight)
                    return
                }
            }
            super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            if (outlineColor == 0 || width <= 0 || height <= 0) return
            val inset = outlineStrokePx * 0.5f
            outlineRect.set(inset, inset, width - inset, height - inset)
            val r = (cornerRadiusPx - inset).coerceAtLeast(0f)
            when {
                r <= 0f -> canvas.drawRect(outlineRect, outlinePaint)
                roundTopOnly || roundBottomOnly -> {
                    val topR = if (roundTopOnly) r else 0f
                    val botR = if (roundBottomOnly) r else 0f
                    cornerRadii[0] = topR
                    cornerRadii[1] = topR
                    cornerRadii[2] = topR
                    cornerRadii[3] = topR
                    cornerRadii[4] = botR
                    cornerRadii[5] = botR
                    cornerRadii[6] = botR
                    cornerRadii[7] = botR
                    clipPath.reset()
                    clipPath.addRoundRect(outlineRect, cornerRadii, Path.Direction.CW)
                    canvas.drawPath(clipPath, outlinePaint)
                }
                else -> canvas.drawRoundRect(outlineRect, r, r, outlinePaint)
            }
        }

        // ImageLoader.java calls setImageResource when a thumbnail URL fails or returns empty.
        override fun setImageResource(resId: Int) {
            super.setImageDrawable(null)
            onImageFailed?.invoke()
        }

        companion object {
            private fun saturationFilter(
                saturation: Float,
                contrast: Float = 1f,
            ): ColorMatrixColorFilter {
                val cm = ColorMatrix()
                cm.setSaturation(saturation)
                if (contrast != 1f) {
                    val translate = (-.5f * contrast + .5f) * 255f
                    val contrastMatrix =
                        ColorMatrix(
                            floatArrayOf(
                                contrast, 0f, 0f, 0f, translate,
                                0f, contrast, 0f, 0f, translate,
                                0f, 0f, contrast, 0f, translate,
                                0f, 0f, 0f, 1f, 0f,
                            ),
                        )
                    cm.postConcat(contrastMatrix)
                }
                return ColorMatrixColorFilter(cm)
            }

            private val FILTER_READ = saturationFilter(0.75f)
            private val FILTER_TERMINAL = saturationFilter(0.84f, 1.04f)
            private val FILTER_TERMINAL_READ = saturationFilter(0.60f, 1.02f)
            private val FILTER_GLASS_READ = saturationFilter(0.50f)
        }
    }

/**
 * AspectFrameLayout sizes a card to `width / aspectRatio` when [aspectRatio] > 0, respecting its
 * minimum height, the space needed by a Cover overlay and an exact height set by the parent.
 */
class AspectFrameLayout
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : FrameLayout(context, attrs) {
        private var coverOverlay: View? = null

        fun addCoverOverlay(overlay: View) {
            coverOverlay = overlay
            addView(overlay)
        }

        var aspectRatio: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        var cornerRadiusPx: Float = 0f
            set(value) {
                if (field == value) return
                field = value
                clipToOutline = value > 0f
                invalidateOutline()
            }

        init {
            outlineProvider =
                object : ViewOutlineProvider() {
                    override fun getOutline(
                        view: View,
                        outline: Outline,
                    ) {
                        if (view.width <= 0 || view.height <= 0) return
                        if (cornerRadiusPx > 0f) {
                            outline.setRoundRect(0, 0, view.width, view.height, cornerRadiusPx)
                        } else {
                            outline.setRect(0, 0, view.width, view.height)
                        }
                    }
                }
        }

        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            if (aspectRatio > 0f && MeasureSpec.getMode(widthMeasureSpec) != MeasureSpec.UNSPECIFIED) {
                val width = MeasureSpec.getSize(widthMeasureSpec)
                if (width > 0) {
                    val exactWidth = MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY)
                    val targetHeight =
                        if (MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.EXACTLY) {
                            MeasureSpec.getSize(heightMeasureSpec)
                        } else {
                            // The weighted spacer in StoryGridCardBinder.kt and StoryMagazineCardBinder.kt
                            // can shrink to zero, but the title, preview and byline must still fit.
                            coverOverlay?.measure(exactWidth, MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED))
                            val aspectHeight = (width / aspectRatio).roundToInt().coerceAtLeast(1)
                            maxOf(aspectHeight, suggestedMinimumHeight, coverOverlay?.measuredHeight ?: 0)
                        }
                    super.onMeasure(
                        exactWidth,
                        MeasureSpec.makeMeasureSpec(targetHeight, MeasureSpec.EXACTLY),
                    )
                    return
                }
            }
            super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        }
    }
