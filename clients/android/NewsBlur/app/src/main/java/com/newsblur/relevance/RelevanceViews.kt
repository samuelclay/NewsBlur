package com.newsblur.relevance

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.view.Gravity
import android.view.Menu
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.color.MaterialColors
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.activity.SubscriptionActivity
import com.newsblur.domain.Story
import com.newsblur.team.TeamStateStore
import com.newsblur.util.FeedSet
import com.newsblur.util.UIUtils

/**
 * RelevanceViews.kt: what relevance draws in the story list (StoryViewAdapter.kt): a group's header with its four
 * bars, name, unread count, the bottom group's stories hidden by training, Mark as read and the collapse chevron; the
 * lines under a list that has paged to its end; the mark on a pressed story's title; and the offer of Premium Archive
 * to an account that chooses Relevance without it.
 */
object RelevanceViews {
    /** The web's words for Relevance, with Premium Archive offered through the app's premium screen. */
    fun offerPlan(activity: Activity) {
        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.relevance_order)
                .setMessage(R.string.relevance_offer_text)
                .setPositiveButton(R.string.relevance_get_archive) { _, _ ->
                    activity.startActivity(Intent(activity, SubscriptionActivity::class.java))
                }.setNegativeButton(android.R.string.cancel, null)
                .show()
        dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE)?.setTextColor(ContextCompat.getColor(activity, R.color.positive))
        dialog.getButton(android.app.AlertDialog.BUTTON_NEGATIVE)?.setTextColor(
            MaterialColors.getColor(activity, android.R.attr.textColorSecondary, 0),
        )
    }

    /**
     * More like this and Less like this in a story's menu (a row's menu, the open story's menu), for an account with
     * relevance on a list that offers it, then "Why it's here" (RelevanceWhySheet.kt). Each press says what pressing it
     * does now; on a team site the press is the team's, and the chosen one says who chose it.
     */
    fun addPresses(
        activity: NbActivity,
        menu: Menu,
        fs: FeedSet?,
        story: Story,
    ) {
        val hash = story.storyHash ?: return
        if (!RelevanceRules.hasPlan(activity.prefsRepo) || !RelevanceRules.offers(fs)) return
        val current = RelevanceLists.shownVote(hash)
        val onTeam = TeamStateStore.peek()?.isTeamSite(story.feedId) == true
        val held = RelevanceLists.held(hash)
        for ((id, value) in listOf(R.id.menu_relevance_more to RelevancePress.MORE, R.id.menu_relevance_less to RelevancePress.LESS)) {
            val words = RelevancePress.words(value, current, onTeam, held.votedBy, activity.prefsRepo.getUserName())
            val title = activity.getString(words.title)
            val said = words.subtitle?.takeIf { onTeam }?.let { activity.getString(it, words.chooser.orEmpty()) }
            menu
                .add(Menu.NONE, id, Menu.NONE, if (said == null) title else "$title \u00B7 $said")
                .setIcon(if (value > 0) R.drawable.ic_relevance_more else R.drawable.ic_relevance_less)
        }
        if (RelevanceWhy.offersWhy(true, true, hash)) {
            menu.add(Menu.NONE, R.id.menu_relevance_why, Menu.NONE, R.string.relevance_why_menu).setIcon(R.drawable.ic_trainer_info)
        }
    }

    /** A press, or "Why it's here", from a story's menu; false for any other item. */
    fun pressed(
        activity: NbActivity,
        itemId: Int,
        fs: FeedSet?,
        story: Story?,
    ): Boolean {
        val value =
            when (itemId) {
                R.id.menu_relevance_more -> RelevancePress.MORE
                R.id.menu_relevance_less -> RelevancePress.LESS
                R.id.menu_relevance_why -> {
                    story?.let { RelevanceWhySheet.show(activity, it, fs) }
                    return true
                }
                else -> return false
            }
        val hash = story?.storyHash ?: return true
        RelevancePresser(activity, activity.teamApi, activity.storyApi, activity.dbHelper, activity.prefsRepo).press(hash, fs, value)
        return true
    }

    /** A pressed story's title, led by an up arrow for More like this or a down arrow for Less like this. */
    fun markTitle(
        context: Context,
        title: CharSequence?,
        vote: Int,
    ): CharSequence? {
        if (vote == RelevancePress.NONE || title == null) return title
        val mark = if (vote > 0) "▲ " else "▼ "
        val color = ContextCompat.getColor(context, if (vote > 0) R.color.positive else R.color.negative)
        return SpannableStringBuilder(mark).apply {
            setSpan(ForegroundColorSpan(color), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            append(title)
        }
    }

    /** A group's header row. */
    class HeaderHolder(
        val row: LinearLayout,
        val bars: LinearLayout,
        val label: TextView,
        val count: TextView,
        val hidden: TextView,
        val markRead: TextView,
        val chevron: ImageView,
    ) : RecyclerView.ViewHolder(row)

    fun header(parent: ViewGroup): HeaderHolder {
        val context = parent.context

        fun dp(value: Int) = UIUtils.dp2px(context, value)
        val primary = MaterialColors.getColor(parent, android.R.attr.textColorPrimary)
        val secondary = MaterialColors.getColor(parent, android.R.attr.textColorSecondary)
        val row =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(12), dp(10), dp(8), dp(6))
                layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                isClickable = true
                isFocusable = true
            }
        val bars =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.BOTTOM
                // RelevanceViews.kt: the bars rise short to tall, a level, in either reading direction.
                layoutDirection = View.LAYOUT_DIRECTION_LTR
            }
        for (index in 0 until 4) {
            bars.addView(
                View(context),
                LinearLayout.LayoutParams(dp(3), dp(5 + index * 3)).apply { rightMargin = dp(2) },
            )
        }
        row.addView(bars, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(16)))
        // RelevanceViews.kt: the gap sits on the label, since the bars always lay out left to right.
        val label =
            TextView(context).apply {
                textSize = 13f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(primary)
                setPaddingRelative(dp(6), 0, 0, 0)
            }
        row.addView(label)
        val count =
            TextView(context).apply {
                textSize = 12f
                setTextColor(secondary)
                setPaddingRelative(dp(8), 0, 0, 0)
            }
        row.addView(count)
        val hidden =
            TextView(context).apply {
                textSize = 12f
                setTextColor(secondary)
                setPaddingRelative(dp(8), 0, 0, 0)
            }
        row.addView(hidden, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val markRead =
            TextView(context).apply {
                textSize = 12f
                setTextColor(secondary)
                setPadding(dp(8), dp(4), dp(8), dp(4))
                setText(R.string.relevance_mark_group_read)
                isClickable = true
                isFocusable = true
            }
        row.addView(markRead)
        val chevron =
            ImageView(context).apply {
                setImageResource(R.drawable.ic_arrow_down)
                setColorFilter(secondary)
            }
        row.addView(chevron, LinearLayout.LayoutParams(dp(20), dp(20)))
        return HeaderHolder(row, bars, label, count, hidden, markRead, chevron)
    }

    fun bindHeader(
        holder: HeaderHolder,
        group: RelevanceList.Group,
        onToggle: () -> Unit,
        onMarkRead: () -> Unit,
    ) {
        val context = holder.row.context
        val name = context.getString(RelevanceRules.tierLabel(group.tier))
        holder.label.text = name
        holder.count.text = context.resources.getQuantityString(R.plurals.relevance_group_unread, group.count, group.count)
        holder.hidden.text =
            if (group.hidden > 0) context.resources.getQuantityString(R.plurals.relevance_hidden, group.hidden, group.hidden) else ""
        val level = group.tier + 2
        val filled = MaterialColors.getColor(holder.row, android.R.attr.textColorSecondary)
        for (index in 0 until holder.bars.childCount) {
            holder.bars.getChildAt(index).background =
                GradientDrawable().apply {
                    cornerRadius = UIUtils.dp2px(context, 1).toFloat()
                    setColor(filled)
                    alpha = if (index < level) 255 else 60
                }
        }
        holder.markRead.visibility = if (group.count > 0 && !group.collapsed) View.VISIBLE else View.GONE
        holder.markRead.setOnClickListener { onMarkRead() }
        holder.chevron.rotation = if (group.collapsed) -90f else 0f
        holder.row.contentDescription =
            context.getString(if (group.collapsed) R.string.relevance_show_group else R.string.relevance_collapse_group, name)
        holder.row.setOnClickListener { onToggle() }
    }

    /** What sits above a list in relevance order (RelevanceList.intro): the first run card and one line. */
    class IntroHolder(
        val column: LinearLayout,
    ) : RecyclerView.ViewHolder(column)

    fun intro(parent: ViewGroup): IntroHolder {
        val context = parent.context
        val column =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(UIUtils.dp2px(context, 12), UIUtils.dp2px(context, 10), UIUtils.dp2px(context, 12), UIUtils.dp2px(context, 4))
                layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        return IntroHolder(column)
    }

    /**
     * The first run card says what relevance does, or that it has nothing to go on yet, with the way to what it has
     * learned, Got it and Dismiss, both of which put it away for good. The line under it says how many stories are still
     * being ranked, then offers Sort again, which opens the list afresh; for new stories that arrived after the order was
     * made it offers Refresh (onSort too), which sorts them in.
     */
    fun bindIntro(
        holder: IntroHolder,
        intro: RelevanceList.Intro,
        onLearned: () -> Unit,
        onDismiss: () -> Unit,
        onSort: () -> Unit,
    ) {
        val context = holder.column.context

        fun dp(value: Int) = UIUtils.dp2px(context, value)
        val primary = MaterialColors.getColor(holder.column, android.R.attr.textColorPrimary)
        val secondary = MaterialColors.getColor(holder.column, android.R.attr.textColorSecondary)
        val accent = MaterialColors.getColor(holder.column, R.attr.teamAccentTextColor)

        fun action(
            title: Int,
            onClick: () -> Unit,
        ) = TextView(context).apply {
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(accent)
            setPadding(dp(8), dp(8), dp(8), dp(8))
            setText(title)
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }
        holder.column.removeAllViews()
        intro.card?.let { card ->
            val box =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(12), dp(10), dp(4), dp(4))
                    background =
                        GradientDrawable().apply {
                            cornerRadius = dp(8).toFloat()
                            setStroke(dp(1), (secondary and 0x00FFFFFF) or 0x40000000)
                        }
                }
            val top = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
            top.addView(
                TextView(context).apply {
                    textSize = 14f
                    setTextColor(primary)
                    setText(if (card == RelevanceList.Intro.Card.NOTHING) R.string.relevance_intro_nothing else R.string.relevance_intro_first)
                },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f),
            )
            top.addView(
                ImageView(context).apply {
                    setImageResource(R.drawable.ic_trainer_clear)
                    imageTintList = android.content.res.ColorStateList.valueOf(secondary)
                    contentDescription = context.getString(R.string.relevance_intro_dismiss)
                    setPadding(dp(6), dp(6), dp(6), dp(6))
                    isClickable = true
                    isFocusable = true
                    setOnClickListener { onDismiss() }
                },
                LinearLayout.LayoutParams(dp(32), dp(32)),
            )
            box.addView(top)
            val actions =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
            actions.addView(action(if (card == RelevanceList.Intro.Card.NOTHING) R.string.relevance_intro_how_link else R.string.relevance_intro_learned_link, onLearned))
            actions.addView(action(R.string.relevance_intro_got_it, onDismiss))
            box.addView(actions)
            holder.column.addView(box)
        }
        intro.line?.let { line ->
            val row =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    minimumHeight = dp(36)
                    setPadding(dp(4), if (intro.card != null) dp(6) else 0, 0, 0)
                    accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
                }
            row.addView(
                TextView(context).apply {
                    textSize = 13f
                    setTextColor(secondary)
                    text = introLineText(context, line)
                },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f),
            )
            if (line.kind == RelevanceList.Intro.LineKind.RANKED) row.addView(action(R.string.relevance_sort_again, onSort))
            if (line.kind == RelevanceList.Intro.LineKind.STALE) row.addView(action(R.string.relevance_refresh, onSort))
            holder.column.addView(row)
        }
    }

    private fun introLineText(
        context: Context,
        line: RelevanceList.Intro.Line,
    ): String {
        val count =
            java.text.NumberFormat
                .getIntegerInstance()
                .format(line.count)
        return when (line.kind) {
            RelevanceList.Intro.LineKind.STALE -> context.getString(R.string.relevance_stale_line)
            RelevanceList.Intro.LineKind.RANKING -> context.resources.getQuantityString(R.plurals.relevance_ranking, line.count, count)
            RelevanceList.Intro.LineKind.RANKED ->
                if (line.count > 0) {
                    context.resources.getQuantityString(R.plurals.relevance_ranked, line.count, count)
                } else {
                    context.getString(R.string.relevance_ranked_more)
                }
            RelevanceList.Intro.LineKind.NOTHING -> context.getString(R.string.relevance_nothing_line)
        }
    }

    /** The lines under a list in relevance order that has paged to its end (RelevanceList.endLines). */
    class EndHolder(
        val column: LinearLayout,
    ) : RecyclerView.ViewHolder(column)

    fun end(parent: ViewGroup): EndHolder {
        val context = parent.context
        val column =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(UIUtils.dp2px(context, 16), UIUtils.dp2px(context, 10), UIUtils.dp2px(context, 8), UIUtils.dp2px(context, 10))
                layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        return EndHolder(column)
    }

    fun bindEnd(
        holder: EndHolder,
        lines: List<RelevanceList.EndLine>,
        onRefresh: () -> Unit,
        onShow: () -> Unit,
    ) {
        val context = holder.column.context

        fun dp(value: Int) = UIUtils.dp2px(context, value)
        val secondary = MaterialColors.getColor(holder.column, android.R.attr.textColorSecondary)
        val accent = MaterialColors.getColor(holder.column, R.attr.teamAccentTextColor)
        holder.column.removeAllViews()
        for (line in lines) {
            val row =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    minimumHeight = dp(36)
                }
            row.addView(
                TextView(context).apply {
                    textSize = 13f
                    setTextColor(secondary)
                    text = endText(context, line)
                },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f),
            )
            val action =
                when (line.kind) {
                    RelevanceList.EndLine.Kind.REFUSED -> R.string.relevance_refresh to onRefresh
                    RelevanceList.EndLine.Kind.COLLAPSED -> R.string.relevance_show to onShow
                    RelevanceList.EndLine.Kind.OLDER -> null
                }
            if (action != null) {
                row.addView(
                    TextView(context).apply {
                        textSize = 13f
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(accent)
                        setPadding(dp(12), dp(8), dp(12), dp(8))
                        setText(action.first)
                        isClickable = true
                        isFocusable = true
                        setOnClickListener { action.second() }
                    },
                )
            }
            holder.column.addView(row)
        }
    }

    private fun endText(
        context: Context,
        line: RelevanceList.EndLine,
    ): String =
        when (line.kind) {
            RelevanceList.EndLine.Kind.REFUSED -> context.getString(R.string.relevance_end_refused)
            RelevanceList.EndLine.Kind.COLLAPSED -> {
                val count =
                    java.text.NumberFormat
                        .getIntegerInstance()
                        .format(line.count)
                val words = if (line.groups == 1) R.plurals.relevance_end_collapsed_group else R.plurals.relevance_end_collapsed_groups
                context.resources.getQuantityString(words, line.count, count)
            }
            RelevanceList.EndLine.Kind.OLDER -> context.getString(R.string.relevance_end_older)
        }
}
