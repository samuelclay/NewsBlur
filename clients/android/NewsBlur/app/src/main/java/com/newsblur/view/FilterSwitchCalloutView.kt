package com.newsblur.view

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ArgbEvaluator
import android.animation.ValueAnimator
import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityManager
import android.view.animation.DecelerateInterpolator
import android.view.animation.LinearInterpolator
import android.view.animation.OvershootInterpolator
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.widget.ImageViewCompat
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.StateFilter
import kotlin.math.max
import kotlin.math.min

/**
 * FilterSwitchCalloutView.kt presents a single non-blocking Liquid Ink Stamp (with a live count chip,
 * animated vector emblem, expanding dot ink ripple, and micro-sparkle motes) when switching intelligence
 * filters, mirroring IntelligenceFilterCalloutView.swift across Light, Sepia, Dark, and Black themes.
 */
class FilterSwitchCalloutView(context: Context) : FrameLayout(context) {
    data class Palette(
        val accent: Int,
        val ink: Int,
        val badgeFill: Int,
        val countFill: Int,
        val rippleFill: Int,
        val highlightBorder: Int,
        val unreadInactiveRing: Int,
        val isDark: Boolean,
    )

    data class PillPlacement(
        val left: Float,
        val stemCenterX: Float,
    )

    private data class Ripple(
        val cx: Float,
        val cy: Float,
        val color: Int,
        val fillColor: Int,
        var progress: Float = 0f,
    )

    private data class Spark(
        val xFrac: Float,
        val radiusPx: Float,
        val dxPx: Float,
        val dyPx: Float,
        val color: Int,
        var progress: Float = 0f,
    )

    private val density = context.resources.displayMetrics.density
    private val pillView: LinearLayout
    private val pillBackground = GradientDrawable()
    private val badgeView: FrameLayout
    private val badgeBackground = GradientDrawable()
    private val emblemView: EmblemView
    private val titleClip: FrameLayout
    private val titleView: TextView
    private val countView: TextView
    private val countBackground = GradientDrawable()

    private val rippleStrokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = dp(2f) }
    private val rippleFillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val sparkPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val stemPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }

    private val ripples = mutableListOf<Ripple>()
    private val sparks = mutableListOf<Spark>()
    private var stemCenterX: Float = 0f
    private var showStemDot: Boolean = false
    private var currentAccent: Int = Color.TRANSPARENT
    private var isShowing: Boolean = false
    private var dismissGeneration: Int = 0
    private var dismissRunnable: Runnable? = null
    private var hopAnimator: ValueAnimator? = null
    private var glideAnimator: ValueAnimator? = null
    private var colorAnimator: ValueAnimator? = null
    private var alphaAnimator: ValueAnimator? = null
    private var titleAnimator: ValueAnimator? = null

    init {
        isClickable = false
        isFocusable = false
        clipChildren = false
        clipToPadding = false
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        setWillNotDraw(false)
        visibility = GONE

        pillBackground.cornerRadius = dp(12f)
        pillView = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = pillBackground
            elevation = dp(8f)
            isClickable = false
            isFocusable = false
            clipChildren = false
            clipToPadding = false
            layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, dpInt(36f))
            setPadding(dpInt(8f), 0, dpInt(8f), 0)
        }

        badgeBackground.cornerRadius = dp(7f)
        badgeView = FrameLayout(context).apply {
            background = badgeBackground
            clipChildren = false
            clipToPadding = false
            layoutParams = LinearLayout.LayoutParams(dpInt(22f), dpInt(22f))
        }
        emblemView = EmblemView(context).apply {
            layoutParams = LayoutParams(dpInt(15f), dpInt(15f), Gravity.CENTER)
        }
        badgeView.addView(emblemView)

        titleClip = FrameLayout(context).apply {
            clipChildren = true
            clipToPadding = true
            layoutParams = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = dpInt(7f)
            }
        }
        titleView = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            isSingleLine = true
            ellipsize = TextUtils.TruncateAt.END
            letterSpacing = -0.012f
            includeFontPadding = false
            layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER_VERTICAL)
        }
        titleClip.addView(titleView)

        countBackground.cornerRadius = dp(999f)
        countView = TextView(context).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5f)
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            fontFeatureSettings = "tnum"
            isSingleLine = true
            includeFontPadding = false
            gravity = Gravity.CENTER
            background = countBackground
            minWidth = dpInt(22f)
            setPadding(dpInt(6.5f), dpInt(2f), dpInt(6.5f), dpInt(2f))
            layoutParams = LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dpInt(20f)).apply {
                marginStart = dpInt(7f)
            }
        }

        pillView.addView(badgeView)
        pillView.addView(titleClip)
        pillView.addView(countView)
        addView(pillView)
    }

    private fun dp(value: Float): Float = value * density
    private fun dpInt(value: Float): Int = (value * density + 0.5f).toInt()

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        for (r in ripples) {
            val scale = 0.42f + (2.10f - 0.42f) * easeOut(r.progress)
            val alphaFrac = when {
                r.progress < 0.68f -> 0.80f + (0.26f - 0.80f) * (r.progress / 0.68f)
                else -> 0.26f * (1f - (r.progress - 0.68f) / 0.32f)
            }.coerceIn(0f, 1f)
            val radius = dp(19f) * scale
            rippleFillPaint.color = withAlpha(r.fillColor, (Color.alpha(r.fillColor) * alphaFrac).toInt())
            rippleStrokePaint.color = withAlpha(r.color, (255 * alphaFrac).toInt())
            canvas.drawCircle(r.cx, r.cy, radius, rippleFillPaint)
            canvas.drawCircle(r.cx, r.cy, radius, rippleStrokePaint)
        }
    }

    override fun dispatchDraw(canvas: Canvas) {
        super.dispatchDraw(canvas)
        val pillAlpha = pillView.alpha
        if (showStemDot && pillView.width > 0 && pillAlpha > 0.01f) {
            stemPaint.color = withAlpha(currentAccent, (232 * pillAlpha).toInt())
            val dotCy = pillView.y + pillView.height + dp(6.5f)
            canvas.drawCircle(stemCenterX, dotCy, dp(2.75f), stemPaint)
        }
        if (sparks.isNotEmpty() && pillView.width > 0) {
            val baseX = pillView.x
            val baseY = pillView.y
            val pw = pillView.width.toFloat()
            for (s in sparks) {
                val t = easeOut(s.progress)
                val alpha = ((1f - t) * 238f).toInt().coerceIn(0, 255)
                val sc = 0.4f + 0.65f * t
                sparkPaint.color = withAlpha(s.color, alpha)
                val sx = baseX + pw * s.xFrac + s.dxPx * t
                val sy = baseY + dp(2f) + s.dyPx * t
                canvas.drawCircle(sx, sy, s.radiusPx * sc, sparkPaint)
            }
        }
    }

    fun show(
        state: StateFilter,
        previousState: StateFilter?,
        title: String,
        countText: String?,
        theme: ThemeValue,
        anchorView: View?,
    ) {
        dismissRunnable?.let { removeCallbacks(it) }
        dismissGeneration += 1
        val generation = dismissGeneration

        val wasVisible = isShowing && visibility == VISIBLE
        val canSlide = ReaderMotion.canSlide(context)
        val direction = if (orderIndex(state) >= orderIndex(previousState ?: state)) 1f else -1f
        val palette = paletteFor(state, theme)

        val trimmedCount = countText?.trim()?.takeIf { it.isNotEmpty() }
        val accessibility = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as? AccessibilityManager
        if (accessibility?.isEnabled == true) {
            val announcement = if (trimmedCount != null) "$title, $trimmedCount" else title
            anchorView?.announceForAccessibility(announcement) ?: announceForAccessibility(announcement)
        }
        val haptic = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            HapticFeedbackConstants.SEGMENT_TICK
        } else {
            HapticFeedbackConstants.CLOCK_TICK
        }
        (anchorView ?: this).performHapticFeedback(haptic)

        titleView.text = title
        titleView.setTextColor(palette.ink)
        if (trimmedCount != null) {
            countView.text = trimmedCount
            countView.setTextColor(palette.ink)
            countBackground.setColor(palette.countFill)
            countView.visibility = VISIBLE
            pillView.setPadding(dpInt(8f), 0, dpInt(8f), 0)
        } else {
            countView.visibility = GONE
            pillView.setPadding(dpInt(8f), 0, dpInt(13f), 0)
        }
        badgeBackground.setColor(palette.badgeFill)
        pillBackground.setStroke(max(1, dpInt(0.75f)), palette.highlightBorder)
        emblemView.configure(state, palette.ink, palette.accent, animate = canSlide)

        visibility = VISIBLE
        isShowing = true

        val applyLayoutAndAnimate = {
            if (generation == dismissGeneration) {
                val hostW = width.toFloat()
                val hostH = height.toFloat()
                if (hostW > 0f && hostH > 0f) {
                    val margin = dp(10f)
                    val maxPillW = max(dpInt(120f), (hostW - margin * 2f).toInt())
                    titleView.maxWidth = maxPillW
                    pillView.measure(
                        MeasureSpec.makeMeasureSpec(maxPillW, MeasureSpec.AT_MOST),
                        MeasureSpec.makeMeasureSpec(dpInt(36f), MeasureSpec.EXACTLY),
                    )
                    val pillW = min(maxPillW, pillView.measuredWidth).toFloat()
                    val pillH = dp(36f)
                    val lp = pillView.layoutParams as LayoutParams
                    lp.width = pillW.toInt()
                    lp.height = pillH.toInt()
                    pillView.layoutParams = lp
                    pillView.layout(0, 0, pillW.toInt(), pillH.toInt())
                    pillView.pivotX = pillW / 2f
                    pillView.pivotY = pillH / 2f

                    val hostLoc = IntArray(2)
                    getLocationInWindow(hostLoc)
                    val hasAnchor = anchorView != null && anchorView.isAttachedToWindow && anchorView.width > 0 && anchorView.height > 0
                    val targetX: Float
                    val targetY: Float
                    val pillTop: Float
                    if (hasAnchor && anchorView != null) {
                        val aLoc = IntArray(2)
                        anchorView.getLocationInWindow(aLoc)
                        targetX = (aLoc[0] - hostLoc[0]) + anchorView.width / 2f
                        targetY = (aLoc[1] - hostLoc[1]) + anchorView.height / 2f
                        pillTop = max(margin, (aLoc[1] - hostLoc[1]) - dp(15f) - pillH)
                    } else {
                        targetX = hostW / 2f
                        targetY = hostH - dp(24f)
                        pillTop = max(margin, hostH - dp(68f) - pillH)
                    }
                    showStemDot = hasAnchor
                    val placement = computePillLayout(hostW, pillW, targetX, margin, dp(14f))

                    alphaAnimator?.cancel()
                    hopAnimator?.cancel()
                    glideAnimator?.cancel()
                    colorAnimator?.cancel()
                    titleAnimator?.cancel()

                    if (!canSlide) {
                        currentAccent = palette.accent
                        pillBackground.setColor(palette.accent)
                        pillView.translationX = placement.left
                        pillView.translationY = pillTop
                        pillView.scaleX = 1f
                        pillView.scaleY = 1f
                        stemCenterX = placement.stemCenterX
                        if (!wasVisible) {
                            pillView.alpha = 0f
                            alphaAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
                                duration = 160L
                                addUpdateListener {
                                    pillView.alpha = it.animatedValue as Float
                                    invalidate()
                                }
                                start()
                            }
                        } else {
                            pillView.alpha = 1f
                            invalidate()
                        }
                    } else {
                        if (hasAnchor) spawnRipple(targetX, targetY, palette.accent, palette.rippleFill)
                        if (wasVisible) {
                            val startX = pillView.translationX
                            val startStem = stemCenterX
                            val startAccent = if (currentAccent == Color.TRANSPARENT) palette.accent else currentAccent
                            pillView.alpha = 1f
                            glideAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
                                duration = 280L
                                interpolator = OvershootInterpolator(0.75f)
                                addUpdateListener {
                                    val f = it.animatedValue as Float
                                    pillView.translationX = startX + (placement.left - startX) * f
                                    stemCenterX = startStem + (placement.stemCenterX - startStem) * f
                                    invalidate()
                                }
                                start()
                            }
                            colorAnimator = ValueAnimator.ofObject(ArgbEvaluator(), startAccent, palette.accent).apply {
                                duration = 220L
                                addUpdateListener {
                                    val c = it.animatedValue as Int
                                    currentAccent = c
                                    pillBackground.setColor(c)
                                    invalidate()
                                }
                                start()
                            }
                            startArcHop(pillTop)
                            val rtlSign = if (layoutDirection == LAYOUT_DIRECTION_RTL) -1f else 1f
                            val startShift = direction * rtlSign * dp(11f)
                            titleView.translationX = startShift
                            titleView.alpha = 0.15f
                            titleAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
                                duration = 210L
                                interpolator = DecelerateInterpolator(2f)
                                addUpdateListener {
                                    val f = it.animatedValue as Float
                                    titleView.translationX = startShift * (1f - f)
                                    titleView.alpha = 0.15f + 0.85f * f
                                }
                                start()
                            }
                        } else {
                            currentAccent = palette.accent
                            pillBackground.setColor(palette.accent)
                            pillView.translationX = placement.left
                            stemCenterX = placement.stemCenterX
                            pillView.alpha = 0f
                            alphaAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
                                duration = 160L
                                addUpdateListener {
                                    pillView.alpha = it.animatedValue as Float
                                    invalidate()
                                }
                                start()
                            }
                            startSquashHop(pillTop)
                        }
                        if (state == StateFilter.BEST || state == StateFilter.SAVED) {
                            spawnSparks(palette.accent)
                        }
                    }

                    val runnable = Runnable { dismissIfCurrent(generation) }
                    dismissRunnable = runnable
                    postDelayed(runnable, HOLD_DURATION_MS)
                }
            }
        }

        if (width > 0 && height > 0) applyLayoutAndAnimate() else post(applyLayoutAndAnimate)
    }

    private fun startSquashHop(restY: Float) {
        hopAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 410L
            interpolator = LinearInterpolator()
            addUpdateListener {
                val t = it.animatedValue as Float
                val (dy, sx, sy) = when {
                    t < 0.42f -> {
                        val f = easeOut(t / 0.42f)
                        Triple(lerp(16f, -6f, f), lerp(0.80f, 1.05f, f), lerp(1.16f, 0.94f, f))
                    }
                    t < 0.74f -> {
                        val f = easeInOut((t - 0.42f) / 0.32f)
                        Triple(lerp(-6f, 1f, f), lerp(1.05f, 0.985f, f), lerp(0.94f, 1.015f, f))
                    }
                    else -> {
                        val f = easeOut((t - 0.74f) / 0.26f)
                        Triple(lerp(1f, 0f, f), lerp(0.985f, 1f, f), lerp(1.015f, 1f, f))
                    }
                }
                pillView.translationY = restY + dp(dy)
                pillView.scaleX = sx
                pillView.scaleY = sy
                invalidate()
            }
            start()
        }
    }

    private fun startArcHop(restY: Float) {
        hopAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 310L
            interpolator = LinearInterpolator()
            addUpdateListener {
                val t = it.animatedValue as Float
                val (dy, sx, sy) = if (t < 0.45f) {
                    val f = easeOut(t / 0.45f)
                    Triple(lerp(0f, -8f, f), lerp(0.95f, 1.04f, f), lerp(1.05f, 0.96f, f))
                } else {
                    val f = easeOut((t - 0.45f) / 0.55f)
                    Triple(lerp(-8f, 0f, f), lerp(1.04f, 1f, f), lerp(0.96f, 1f, f))
                }
                pillView.translationY = restY + dp(dy)
                pillView.scaleX = sx
                pillView.scaleY = sy
                invalidate()
            }
            start()
        }
    }

    private fun spawnRipple(cx: Float, cy: Float, color: Int, fillColor: Int) {
        val ripple = Ripple(cx, cy, color, fillColor)
        ripples.add(ripple)
        ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 480L
            interpolator = LinearInterpolator()
            addUpdateListener {
                ripple.progress = it.animatedValue as Float
                invalidate()
            }
            addListener(object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(animation: Animator) {
                    ripples.remove(ripple)
                    invalidate()
                }
            })
            start()
        }
    }

    private fun spawnSparks(color: Int) {
        val batch = listOf(
            Spark(0.16f, dp(2.25f), dp(-11f), dp(-13f), color),
            Spark(0.84f, dp(1.75f), dp(11f), dp(-12f), color),
            Spark(0.52f, dp(1.5f), dp(2f), dp(-16f), color),
        )
        sparks.addAll(batch)
        batch.forEachIndexed { index, spark ->
            ValueAnimator.ofFloat(0f, 1f).apply {
                duration = when (index) {
                    0 -> 440L
                    1 -> 460L
                    else -> 420L
                }
                interpolator = LinearInterpolator()
                addUpdateListener {
                    spark.progress = it.animatedValue as Float
                    invalidate()
                }
                addListener(object : AnimatorListenerAdapter() {
                    override fun onAnimationEnd(animation: Animator) {
                        sparks.remove(spark)
                        invalidate()
                    }
                })
                start()
            }
        }
    }

    private fun dismissIfCurrent(generation: Int) {
        if (generation != dismissGeneration || !isShowing) return
        isShowing = false
        val canSlide = ReaderMotion.canSlide(context)
        val startY = pillView.translationY
        val startAlpha = pillView.alpha
        alphaAnimator?.cancel()
        alphaAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = if (canSlide) 240L else 160L
            addUpdateListener {
                val f = it.animatedValue as Float
                pillView.alpha = startAlpha * (1f - f)
                if (canSlide) {
                    pillView.translationY = startY - dp(10f) * f
                    val sc = lerp(1f, 0.92f, f)
                    pillView.scaleX = sc
                    pillView.scaleY = sc
                }
                invalidate()
            }
            addListener(object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(animation: Animator) {
                    if (generation == dismissGeneration) {
                        visibility = GONE
                        pillView.scaleX = 1f
                        pillView.scaleY = 1f
                        pillView.alpha = 1f
                    }
                }
            })
            start()
        }
    }

    /** Custom vector emblem drawing animated NewsBlur globe, unread ring, focus bullseye + sonar, or saved clock. */
    private class EmblemView(context: Context) : View(context) {
        private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        private val ovalRect = RectF()
        private var state: StateFilter = StateFilter.SOME
        private var inkColor: Int = Color.WHITE
        private var accentColor: Int = Color.BLACK
        private var progress: Float = 1f
        private var animator: ValueAnimator? = null

        fun configure(state: StateFilter, ink: Int, accent: Int, animate: Boolean) {
            this.state = state
            this.inkColor = ink
            this.accentColor = accent
            animator?.cancel()
            if (!animate) {
                progress = 1f
                invalidate()
                return
            }
            progress = 0f
            animator = ValueAnimator.ofFloat(0f, 1f).apply {
                duration = if (state == StateFilter.BEST) 540L else 430L
                interpolator = LinearInterpolator()
                addUpdateListener {
                    progress = it.animatedValue as Float
                    invalidate()
                }
                start()
            }
        }

        override fun onDraw(canvas: Canvas) {
            val s = min(width, height).toFloat()
            if (s <= 0f) return
            val cx = width / 2f
            val cy = height / 2f
            val t = progress
            when (state) {
                StateFilter.ALL -> {
                    val rot = if (t < 0.62f) lerp(-32f, 6f, easeOut(t / 0.62f)) else lerp(6f, 0f, easeOut((t - 0.62f) / 0.38f))
                    val sc = if (t < 0.62f) lerp(0.72f, 1.12f, easeOut(t / 0.62f)) else lerp(1.12f, 1f, easeOut((t - 0.62f) / 0.38f))
                    canvas.save()
                    canvas.translate(cx, cy)
                    canvas.scale(sc, sc)
                    canvas.rotate(rot)
                    val r = s * 0.41f
                    strokePaint.color = inkColor
                    strokePaint.strokeWidth = s * 0.085f
                    canvas.drawCircle(0f, 0f, r, strokePaint)
                    ovalRect.set(-r * 0.46f, -r, r * 0.46f, r)
                    canvas.drawOval(ovalRect, strokePaint)
                    canvas.drawLine(-r * 0.92f, -r * 0.30f, r * 0.92f, -r * 0.30f, strokePaint)
                    canvas.drawLine(-r * 0.92f, r * 0.30f, r * 0.92f, r * 0.30f, strokePaint)
                    canvas.restore()
                }
                StateFilter.BEST -> {
                    if (t < 0.99f) {
                        val st = easeOut(t)
                        strokePaint.color = withAlpha(inkColor, ((1f - st) * 184f).toInt().coerceIn(0, 255))
                        strokePaint.strokeWidth = s * 0.09f
                        canvas.drawCircle(cx, cy, s * 0.45f * lerp(0.78f, 1.95f, st), strokePaint)
                    }
                    strokePaint.color = inkColor
                    strokePaint.strokeWidth = s * 0.135f
                    canvas.drawCircle(cx, cy, s * 0.41f, strokePaint)
                    val ct = (t / 0.72f).coerceIn(0f, 1f)
                    val coreScale = if (ct < 0.55f) lerp(0.25f, 1.28f, easeOut(ct / 0.55f)) else lerp(1.28f, 1f, easeOut((ct - 0.55f) / 0.45f))
                    fillPaint.color = inkColor
                    canvas.drawCircle(cx, cy, s * 0.21f * coreScale, fillPaint)
                }
                StateFilter.SAVED -> {
                    fillPaint.color = inkColor
                    canvas.drawCircle(cx, cy, s * 0.43f, fillPaint)
                    val rot = when {
                        t < 0.58f -> lerp(-48f, 10f, easeOut(t / 0.58f))
                        t < 0.82f -> lerp(10f, -3f, easeOut((t - 0.58f) / 0.24f))
                        else -> lerp(-3f, 0f, easeOut((t - 0.82f) / 0.18f))
                    }
                    canvas.save()
                    canvas.translate(cx, cy)
                    canvas.rotate(rot)
                    strokePaint.color = accentColor
                    strokePaint.strokeWidth = s * 0.105f
                    canvas.drawLine(0f, 0f, 0f, -s * 0.24f, strokePaint)
                    canvas.drawLine(0f, 0f, s * 0.17f, s * 0.17f, strokePaint)
                    canvas.restore()
                }
                else -> {
                    val r = s * 0.35f
                    val sc = if (t < 0.65f) lerp(0.80f, 1.10f, easeOut(t / 0.65f)) else lerp(1.10f, 1f, easeOut((t - 0.65f) / 0.35f))
                    canvas.save()
                    canvas.translate(cx, cy)
                    canvas.scale(sc, sc)
                    strokePaint.strokeWidth = s * 0.16f
                    strokePaint.color = withAlpha(inkColor, 66)
                    canvas.drawCircle(0f, 0f, r, strokePaint)
                    strokePaint.color = inkColor
                    ovalRect.set(-r, -r, r, r)
                    canvas.drawArc(ovalRect, -90f, 360f * easeOut(t), false, strokePaint)
                    canvas.restore()
                }
            }
        }
    }

    companion object {
        private const val HOLD_DURATION_MS = 1150L

        @JvmStatic
        fun present(
            activity: Activity,
            state: StateFilter,
            previousState: StateFilter?,
            title: String,
            countText: String?,
            theme: ThemeValue,
            anchorView: View?,
        ) {
            val host = activity.findViewById<ViewGroup>(android.R.id.content) ?: return
            val existing = (0 until host.childCount)
                .map { host.getChildAt(it) }
                .firstOrNull { it is FilterSwitchCalloutView } as? FilterSwitchCalloutView
            val callout = existing ?: FilterSwitchCalloutView(activity).also {
                it.layoutParams = LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT)
                host.addView(it)
            }
            callout.bringToFront()
            callout.show(state, previousState, title, countText, theme, anchorView)
        }

        /** Centralized theme tokens covering Light, Sepia, Dark, and Black (matching iOS & Web). */
        @JvmStatic
        fun paletteFor(state: StateFilter, theme: ThemeValue): Palette =
            when (theme) {
                ThemeValue.BLACK -> {
                    val accent = accentColor(state, 0xFFBABCC3.toInt(), 0xFFF2C057.toInt(), 0xFF7BD98D.toInt(), 0xFF74B2F2.toInt())
                    Palette(
                        accent = accent,
                        ink = 0xFF0B0C0B.toInt(),
                        badgeFill = 0x26000000,
                        countFill = 0x29000000,
                        rippleFill = withAlpha(accent, 61),
                        highlightBorder = 0x52FFFFFF,
                        unreadInactiveRing = 0xFFC5C2B6.toInt(),
                        isDark = true,
                    )
                }
                ThemeValue.DARK -> {
                    val accent = accentColor(state, 0xFFB0B2B9.toInt(), 0xFFEAB64A.toInt(), 0xFF74CF85.toInt(), 0xFF6CA9EA.toInt())
                    Palette(
                        accent = accent,
                        ink = 0xFF0E100F.toInt(),
                        badgeFill = 0x24000000,
                        countFill = 0x26000000,
                        rippleFill = withAlpha(accent, 56),
                        highlightBorder = 0x47FFFFFF,
                        unreadInactiveRing = 0xFFB8B5A8.toInt(),
                        isDark = true,
                    )
                }
                ThemeValue.SEPIA -> {
                    val accent = accentColor(state, 0xFF766B5E.toInt(), 0xFFB87E1A.toInt(), 0xFF459553.toInt(), 0xFF326CAE.toInt())
                    Palette(
                        accent = accent,
                        ink = 0xFFFFFFFF.toInt(),
                        badgeFill = 0x36FFFFFF,
                        countFill = 0x38FFFFFF,
                        rippleFill = withAlpha(accent, 46),
                        highlightBorder = 0x4DFFFFFF,
                        unreadInactiveRing = 0xFF8A7C6A.toInt(),
                        isDark = false,
                    )
                }
                else -> {
                    val accent = accentColor(state, 0xFF686C63.toInt(), 0xFFBA8016.toInt(), 0xFF429450.toInt(), 0xFF2B66A8.toInt())
                    Palette(
                        accent = accent,
                        ink = 0xFFFFFFFF.toInt(),
                        badgeFill = 0x33FFFFFF,
                        countFill = 0x38FFFFFF,
                        rippleFill = withAlpha(accent, 41),
                        highlightBorder = 0x52FFFFFF,
                        unreadInactiveRing = 0xFF807D72.toInt(),
                        isDark = false,
                    )
                }
            }

        @JvmStatic
        fun tintToolbarIcons(
            someIcon: ImageView,
            focusIcon: ImageView,
            savedIcon: ImageView,
            activeState: StateFilter,
            theme: ThemeValue,
        ) {
            val unreadPalette = paletteFor(StateFilter.SOME, theme)
            val focusPalette = paletteFor(StateFilter.BEST, theme)
            val savedPalette = paletteFor(StateFilter.SAVED, theme)
            val unreadTint = if (activeState == StateFilter.SOME) unreadPalette.accent else unreadPalette.unreadInactiveRing
            ImageViewCompat.setImageTintList(someIcon, ColorStateList.valueOf(unreadTint))
            ImageViewCompat.setImageTintList(focusIcon, ColorStateList.valueOf(focusPalette.accent))
            ImageViewCompat.setImageTintList(savedIcon, ColorStateList.valueOf(savedPalette.accent))
        }

        @JvmStatic
        fun computePillLayout(
            hostWidth: Float,
            pillWidth: Float,
            targetX: Float,
            margin: Float,
            dotInset: Float,
        ): PillPlacement {
            val clampedLeft = (targetX - pillWidth / 2f).coerceIn(margin, max(margin, hostWidth - margin - pillWidth))
            val stemX = targetX.coerceIn(clampedLeft + dotInset, max(clampedLeft + dotInset, clampedLeft + pillWidth - dotInset))
            return PillPlacement(left = clampedLeft, stemCenterX = stemX)
        }

        private fun accentColor(state: StateFilter, all: Int, unread: Int, focus: Int, saved: Int): Int =
            when (state) {
                StateFilter.ALL -> all
                StateFilter.BEST -> focus
                StateFilter.SAVED -> saved
                else -> unread
            }

        private fun orderIndex(state: StateFilter): Int =
            when (state) {
                StateFilter.ALL -> 0
                StateFilter.BEST -> 2
                StateFilter.SAVED -> 3
                else -> 1
            }

        private fun withAlpha(color: Int, alpha: Int): Int =
            (color and 0x00FFFFFF) or (alpha.coerceIn(0, 255) shl 24)

        private fun lerp(a: Float, b: Float, f: Float): Float = a + (b - a) * f
        private fun easeOut(t: Float): Float {
            val c = t.coerceIn(0f, 1f)
            return 1f - (1f - c) * (1f - c) * (1f - c)
        }
        private fun easeInOut(t: Float): Float {
            val c = t.coerceIn(0f, 1f)
            return if (c < 0.5f) 4f * c * c * c else 1f - ((-2f * c + 2f).let { it * it * it } / 2f)
        }
    }
}
