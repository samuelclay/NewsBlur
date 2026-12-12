package com.newsblur.team

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.util.TypedValue
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.graphics.ColorUtils
import com.google.android.material.color.MaterialColors
import com.google.android.material.imageview.ShapeableImageView
import com.google.android.material.shape.ShapeAppearanceModel
import com.newsblur.util.ImageLoader
import com.newsblur.util.UIUtils

/**
 * TeamFaces.kt: a teammate's face, the web's make_face (media/js/newsblur/views/folder_view.js): their photo when they
 * have one, or the first letter of their username on a circle whose hue comes from the username, so a face is the same
 * color here, on the web and in the team dialog.
 */
object TeamFaces {
    /** The hue the web gives a username (common/team_feed_list.js hue). */
    fun hue(username: String): Int = username.fold(0) { sum, letter -> (sum * 31 + letter.code) % 360 }

    fun color(
        username: String,
        dark: Boolean,
    ): Int =
        if (dark) {
            ColorUtils.HSLToColor(floatArrayOf(hue(username).toFloat(), 0.30f, 0.44f))
        } else {
            ColorUtils.HSLToColor(floatArrayOf(hue(username).toFloat(), 0.34f, 0.54f))
        }

    /**
     * Fills a row of faces with up to three teammates and "+N" for the rest. The container's TalkBack label is the
     * caller's; each face is decorative.
     */
    fun bind(
        container: LinearLayout,
        members: List<TeamMember>,
        sizeDp: Int,
        dark: Boolean,
        iconLoader: ImageLoader?,
    ) {
        container.removeAllViews()
        val context = container.context
        val size = UIUtils.dp2px(context, sizeDp)
        val overlap = UIUtils.dp2px(context, 3)
        members.take(MAX_FACES).forEachIndexed { index, member ->
            val face = ShapeableImageView(context)
            face.shapeAppearanceModel = ShapeAppearanceModel.builder().setAllCornerSizes(size / 2f).build()
            face.scaleType = ImageView.ScaleType.CENTER_CROP
            face.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            val params = LinearLayout.LayoutParams(size, size)
            if (index > 0) params.marginStart = -overlap
            face.layoutParams = params
            val letter = FaceDrawable(member.username, color(member.username, dark), size)
            face.setImageDrawable(letter)
            if (!member.photoUrl.isNullOrBlank() && iconLoader != null) iconLoader.displayImage(member.photoUrl, face)
            container.addView(face)
        }
        val more = members.size - MAX_FACES
        if (more > 0) {
            val label = TextView(context)
            label.text = "+$more"
            label.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
            label.setTypeface(label.typeface, Typeface.BOLD)
            label.setTextColor(MaterialColors.getColor(context, com.newsblur.R.attr.teamAccentTextColor, Color.GRAY))
            label.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            val params = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
            params.marginStart = UIUtils.dp2px(context, 3)
            label.layoutParams = params
            container.addView(label)
        }
        container.visibility = if (members.isEmpty()) View.GONE else View.VISIBLE
    }

    private const val MAX_FACES = 3

    /** One teammate's letter face as a drawable, for a chip or a cell of the team dialog (TeamSheetViews.kt). */
    fun drawable(
        username: String,
        dark: Boolean,
        sizePx: Int,
    ): Drawable = FaceDrawable(username, color(username, dark), sizePx).apply { setBounds(0, 0, sizePx, sizePx) }

    /** TeamFaces.kt: the first letter of a username, white on its colored circle. */
    private class FaceDrawable(
        username: String,
        private val color: Int,
        private val size: Int,
    ) : Drawable() {
        private val letter = (username.firstOrNull()?.toString() ?: "?").uppercase()
        private val circle = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = this@FaceDrawable.color }
        private val text =
            Paint(Paint.ANTI_ALIAS_FLAG).apply {
                this.color = Color.WHITE
                textAlign = Paint.Align.CENTER
                typeface = Typeface.DEFAULT_BOLD
                textSize = size * 0.56f
            }

        override fun draw(canvas: Canvas) {
            val bounds = bounds
            val radius = minOf(bounds.width(), bounds.height()) / 2f
            canvas.drawCircle(bounds.exactCenterX(), bounds.exactCenterY(), radius, circle)
            val baseline = bounds.exactCenterY() - (text.descent() + text.ascent()) / 2f
            canvas.drawText(letter, bounds.exactCenterX(), baseline, text)
        }

        override fun getIntrinsicWidth(): Int = size

        override fun getIntrinsicHeight(): Int = size

        override fun setAlpha(alpha: Int) {
            circle.alpha = alpha
            text.alpha = alpha
        }

        override fun setColorFilter(colorFilter: ColorFilter?) {
            circle.colorFilter = colorFilter
            text.colorFilter = colorFilter
        }

        @Deprecated("Deprecated in Java")
        override fun getOpacity(): Int = PixelFormat.TRANSLUCENT
    }
}
