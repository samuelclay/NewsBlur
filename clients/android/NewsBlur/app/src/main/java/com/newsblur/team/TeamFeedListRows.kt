package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.LayerDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.ImageSpan
import android.text.style.RelativeSizeSpan
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.widget.TooltipCompat
import androidx.core.content.ContextCompat
import com.google.android.material.color.MaterialColors
import com.newsblur.R
import com.newsblur.domain.Feed
import com.newsblur.domain.Folder
import com.newsblur.util.ImageLoader

/**
 * TeamFeedListRows.kt: draws TeamFeedList.kt's answers on FolderListAdapter.java's rows. Rows are recycled between the
 * team's folders and the person's own, so every call puts a row back as the reader draws it when it isn't the team's.
 */
class TeamFeedListRows(
    private val context: Context,
    private val iconLoader: ImageLoader?,
) {
    private val text = TeamText(context)

    /**
     * A folder row: on the band inside the team's folders; the team's top level folder with the team's glyph and how
     * many teammates there are; a read receipts or personal folder with its mark; the faces of who is assigned.
     * Returns whether the row is the team's, so the caller leaves its own icon alone.
     */
    fun bindFolder(
        row: View,
        folder: Folder,
        team: TeamState?,
        dark: Boolean,
    ): Boolean {
        val title = row.findViewById<TextView>(R.id.row_foldername)
        val icon = row.findViewById<ImageView>(R.id.row_folder_icon)
        val faces = row.findViewById<LinearLayout>(R.id.row_folder_team_faces)
        val inBand = TeamFeedList.inBand(team, folder)
        setBand(row, inBand)
        icon?.imageTintList = null
        val teamFolder = TeamFeedList.teamFolder(team, folder)
        if (team == null || teamFolder == null) {
            faces?.removeAllViews()
            faces?.visibility = View.GONE
            faces?.contentDescription = null
            return false
        }

        val accentText = MaterialColors.getColor(context, R.attr.teamAccentTextColor, title.currentTextColor)
        val label = SpannableStringBuilder(folder.name)
        val description = StringBuilder(folder.name)
        if (teamFolder.root) {
            if (icon != null && icon.visibility == View.VISIBLE && icon.colorFilter == null) {
                icon.setImageResource(R.drawable.ic_team_people)
                icon.imageTintList = ColorStateList.valueOf(MaterialColors.getColor(context, R.attr.teamAccentColor, accentText))
            }
            val count = text.memberCount(team.members.size)
            val start = label.length + 2
            label.append("  ").append(count)
            label.setSpan(ForegroundColorSpan(accentText), start, label.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            label.setSpan(RelativeSizeSpan(0.82f), start, label.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            description
                .append(". ")
                .append(context.getString(R.string.team_root_description, team.teamName))
                .append(' ')
                .append(count)
        }
        TeamFeedList.modeMark(team, teamFolder)?.let { mark ->
            val glyph = if (mark.mode == TeamState.MODE_RECEIPTS) R.drawable.ic_team_receipts else R.drawable.ic_team_personal
            ContextCompat.getDrawable(context, glyph)?.mutate()?.let { drawable ->
                val size = (title.textSize * 0.9f).toInt()
                drawable.setBounds(0, 0, size, size)
                drawable.setTint(MaterialColors.getColor(context, R.attr.teamAccentColor, accentText))
                label.append("  ")
                val start = label.length
                label.append(" ")
                label.setSpan(ImageSpan(drawable, ImageSpan.ALIGN_BASELINE), start, label.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            description.append(". ").append(text.modeMark(mark))
        }
        title.text = label
        title.contentDescription = description

        val assigned = TeamFeedList.assignees(team, teamFolder)
        if (faces != null) {
            TeamFaces.bind(faces, assigned, 16, dark, iconLoader)
            faces.contentDescription = if (assigned.isEmpty()) null else text.assignedTo(assigned.map { it.username })
            faces.importantForAccessibility =
                if (assigned.isEmpty()) View.IMPORTANT_FOR_ACCESSIBILITY_NO else View.IMPORTANT_FOR_ACCESSIBILITY_YES
            if (assigned.isNotEmpty()) TooltipCompat.setTooltipText(faces, faces.contentDescription)
        }
        return true
    }

    /**
     * A site row: on the band inside the team's folders; "Muted for the team by devon" under a team site a teammate
     * muted; the team badge on a team site placed in one of the person's own folders, saying which team folders hold it
     * and what reading, saving, training or muting it here means.
     */
    fun bindFeed(
        row: View,
        feed: Feed,
        groupFolder: Folder?,
        team: TeamState?,
    ) {
        setBand(row, TeamFeedList.inBand(team, groupFolder))
        val note = row.findViewById<TextView>(R.id.row_feed_team_note)
        val mutedBy = TeamFeedList.mutedBy(team, feed.feedId, feed.active)
        note?.visibility = if (mutedBy == null) View.GONE else View.VISIBLE
        note?.text = mutedBy?.let(text::mutedBy)

        val badge = row.findViewById<ImageView>(R.id.row_feed_team_badge)
        if (badge != null) {
            if (team != null && TeamFeedList.privateCopy(team, feed.feedId, groupFolder)) {
                val tip = text.privateCopy(team.siteMode(feed.feedId), team.foldersHolding(feed.feedId).map { it.title })
                badge.visibility = View.VISIBLE
                badge.contentDescription = tip
                badge.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                TooltipCompat.setTooltipText(badge, tip)
            } else {
                badge.visibility = View.GONE
                badge.contentDescription = null
                badge.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                TooltipCompat.setTooltipText(badge, null)
            }
        }
    }

    /**
     * TeamFeedListRows.kt: unwraps any team band layer before FeedListLayoutStyle.kt inspects or updates the row's
     * background, so layout switches and view recycling never trap the team band inside FeedRowDecor.
     */
    fun clearBand(row: View) {
        val base = row.getTag(R.id.team_row_background) ?: return
        val paddingStart = row.paddingStart
        val paddingTop = row.paddingTop
        val paddingEnd = row.paddingEnd
        val paddingBottom = row.paddingBottom
        row.background = base as? Drawable
        row.setTag(R.id.team_row_background, null)
        row.setPaddingRelative(paddingStart, paddingTop, paddingEnd, paddingBottom)
    }

    // TeamFeedListRows.kt: the band is drawn over the row's current background (default selector or FeedRowDecor),
    // keeping pressed and selected states, and unwrapped cleanly via clearBand before the next layout pass.
    private fun setBand(
        row: View,
        on: Boolean,
    ) {
        clearBand(row)
        if (!on) return
        val own = row.background
        row.setTag(R.id.team_row_background, own ?: NO_BACKGROUND)
        val paddingStart = row.paddingStart
        val paddingTop = row.paddingTop
        val paddingEnd = row.paddingEnd
        val paddingBottom = row.paddingBottom
        val band = ColorDrawable(MaterialColors.getColor(context, R.attr.teamBandColor, 0))
        row.background = if (own == null) band else LayerDrawable(arrayOf(own, band))
        row.setPaddingRelative(paddingStart, paddingTop, paddingEnd, paddingBottom)
    }

    private companion object {
        val NO_BACKGROUND = Any()
    }
}
