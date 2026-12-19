package com.newsblur.relevance

import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import androidx.core.widget.NestedScrollView
import androidx.lifecycle.lifecycleScope
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.design.AiClassifierPalette
import com.newsblur.domain.Story
import com.newsblur.fragment.StoryIntelTrainerFragment
import com.newsblur.team.TeamRequests
import com.newsblur.team.TeamSheetViews
import com.newsblur.util.FeedSet
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * RelevanceWhySheet.kt: "Why it's here", the web's views/relevance_why_popover.js as a sheet from the bottom of the
 * screen. It opens from "Why it's here" in a story's menu, the row's and the open story's alike, asks GET
 * /relevance/why once, and shows the story's group with its bars, whose taste ranked it, one line for each reason in
 * the web's words (RelevanceWhy.kt) with the stories a reason names, and the ways to change them: Edit training opens
 * the trainer on the story, an interest's link opens the Interests tab, and the foot opens "What relevance has learned"
 * on the side that ranked the story. A refusal says the server's words; no answer offers Try again.
 */
class RelevanceWhySheet private constructor(
    private val activity: NbActivity,
    private val story: Story,
    private val fs: FeedSet?,
) {
    private val views = TeamSheetViews(activity, AiClassifierPalette.colors(activity.prefsRepo.getResolvedTheme(activity)))
    private val dialog = BottomSheetDialog(activity)
    private val body = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
    private val fixtures = RelevanceFixtures.enabled(activity)
    private val viewerId = activity.prefsRepo.getUserId()?.toLongOrNull()
    private var explained: RelevanceWhy.Explained? = null
    private var refusal: RelevanceWhy.Refusal? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun show() {
        val scroll =
            NestedScrollView(activity).apply {
                setBackgroundColor(views.colors.screenBackground)
                addView(body, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            }
        body.setPadding(dp(16), dp(12), dp(16), dp(24))
        dialog.setContentView(scroll)
        dialog.setOnShowListener {
            dialog.findViewById<View>(com.google.android.material.R.id.design_bottom_sheet)?.setBackgroundColor(views.colors.screenBackground)
        }
        dialog.show()
        draw()
        ask()
    }

    // RelevanceWhySheet.kt: the one request an opening sends, again on Try again. The sentences are written off the
    // main thread, since a site a reason names is looked up in the reader's own feed list.
    private fun ask() {
        val hash = story.storyHash ?: return
        refusal = null
        draw()
        activity.lifecycleScope.launch {
            val request = TeamRequests.Request(PATH, RelevanceWhy.request(hash), post = false)
            val answer = if (fixtures) RelevanceFixtures.send(request, viewerId) else activity.teamApi.send(request)
            val body = answer.body
            if (answer.ok && body != null) {
                explained = withContext(Dispatchers.IO) { explain(body) }
            } else {
                refusal = RelevanceWhy.refusal(answer.code, answer.reason, answer.message)
            }
            if (dialog.isShowing) draw()
        }
    }

    private fun explain(answer: JsonObject): RelevanceWhy.Explained {
        val titles = mutableMapOf<String, String?>()
        return RelevanceWhy.explained(answer, viewerId) { feedId -> titles.getOrPut(feedId) { activity.dbHelper.getFeed(feedId)?.title } }
    }

    private fun draw() {
        body.removeAllViews()
        val explained = explained
        drawHeader(explained)
        body.addView(
            views.text(story.title.orEmpty(), 16f, bold = true).apply {
                setPadding(0, dp(8), 0, dp(4))
                textDirection = View.TEXT_DIRECTION_FIRST_STRONG
            },
        )
        if (explained == null) {
            drawWaiting()
            return
        }
        drawTaste(explained)
        explained.lines.forEach(::drawReason)
        body.addView(
            views.line(
                views.action(activity.getString(explained.learned), null, true) {
                    dialog.dismiss()
                    RelevanceLearnedActivity.start(activity, RelevanceLearned.Tab.INTERESTS, explained.scope)
                },
            ).apply { setPadding(0, dp(12), 0, 0) },
        )
    }

    // RelevanceWhySheet.kt: the group's name with its bars once the answer says it, ahead of Close.
    private fun drawHeader(explained: RelevanceWhy.Explained?) {
        val pieces = mutableListOf<View>()
        if (explained != null) pieces += bars(explained.tier + 2)
        pieces +=
            views.fill(
                activity.getString(if (explained != null) RelevanceRules.tierLabel(explained.tier) else R.string.relevance_why_menu),
                15f,
                bold = true,
            )
        pieces +=
            ImageView(activity).apply {
                setImageResource(R.drawable.ic_trainer_clear)
                imageTintList = android.content.res.ColorStateList.valueOf(views.colors.textSecondary)
                contentDescription = activity.getString(R.string.relevance_close)
                setPadding(dp(4), dp(4), dp(4), dp(4))
                isClickable = true
                isFocusable = true
                setOnClickListener { dialog.dismiss() }
                layoutParams = LinearLayout.LayoutParams(dp(32), dp(32))
            }
        body.addView(views.line(*pieces.toTypedArray()))
    }

    // RelevanceWhySheet.kt: four bars filled by the group's rank, as the group headers draw them (RelevanceViews.kt).
    private fun bars(level: Int): View {
        val bars =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.BOTTOM
                layoutDirection = View.LAYOUT_DIRECTION_LTR
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(16))
            }
        for (index in 0 until 4) {
            bars.addView(
                View(activity).apply {
                    background =
                        GradientDrawable().apply {
                            cornerRadius = dp(1).toFloat()
                            setColor(views.colors.textSecondary)
                            alpha = if (index < level) 255 else 60
                        }
                },
                LinearLayout.LayoutParams(dp(3), dp(5 + index * 3)).apply { rightMargin = dp(2) },
            )
        }
        return bars
    }

    private fun drawWaiting() {
        val refusal = refusal
        if (refusal == null) {
            body.addView(
                FrameLayout(activity).apply {
                    setPadding(0, dp(20), 0, dp(20))
                    contentDescription = activity.getString(R.string.loading)
                    addView(ProgressBar(activity).apply { isIndeterminate = true }, FrameLayout.LayoutParams(dp(28), dp(28), Gravity.CENTER))
                },
            )
            return
        }
        body.addView(views.error(refusal.message ?: activity.getString(refusal.text)))
        if (refusal.retry) views.buttons(body, views.button(activity.getString(R.string.relevance_try_again)) { ask() })
    }

    // RelevanceWhySheet.kt: whose taste ranked the story: the team's, with the team's name, or the person's own.
    private fun drawTaste(explained: RelevanceWhy.Explained) {
        val pieces = mutableListOf<View>()
        pieces +=
            views.glyph(if (explained.team) R.drawable.ic_team_people else R.drawable.ic_history, if (explained.team) views.colors.accent else views.colors.textSecondary, 16)
        pieces += views.word(activity.getString(explained.taste), 13f, views.colors.textSecondary)
        explained.teamName?.let { pieces += views.word(it, 13f, views.colors.textPrimary, bold = true) }
        body.addView(views.line(*pieces.toTypedArray()).apply { setPadding(0, 0, 0, dp(8)) })
    }

    private fun drawReason(line: RelevanceWhy.Line) {
        val row = views.line(icon(line.icon))
        row.gravity = Gravity.TOP
        row.setPadding(0, dp(10), 0, 0)
        val column = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        column.addView(views.text(RelevanceText.text(activity, line.phrase), 14f))
        if (line.facts.isNotEmpty()) {
            column.addView(views.secondary(line.facts.joinToString(SEPARATOR) { RelevanceText.text(activity, it) }))
        }
        line.description?.let { column.addView(views.secondary(it)) }
        line.examples.forEach { column.addView(example(it)) }
        line.note?.let { column.addView(views.secondary(activity.getString(it)).apply { setPadding(0, dp(4), 0, 0) }) }
        if (line.editTraining && story.feedId != "0") {
            column.addView(
                views.action(activity.getString(R.string.relevance_edit_training), null, true) {
                    dialog.dismiss()
                    StoryIntelTrainerFragment.newInstance(story, fs).show(activity.supportFragmentManager, StoryIntelTrainerFragment::class.java.name)
                },
            )
        }
        line.interestsLink?.let { link ->
            column.addView(
                views.action(activity.getString(link), null, true) {
                    dialog.dismiss()
                    RelevanceLearnedActivity.start(activity, RelevanceLearned.Tab.INTERESTS, explainedScope())
                },
            )
        }
        row.addView(column, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(10) })
        body.addView(row)
    }

    private fun explainedScope(): String = explained?.scope ?: RelevanceLearned.PERSONAL

    // RelevanceWhySheet.kt: a story a reason names: its title, a link to it, its site, what it was when the examples
    // differ, and whether it is no longer in the person's feeds.
    private fun example(example: RelevanceWhy.Example): View {
        val box =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(0, dp(6), 0, 0)
            }
        val title =
            views.text(example.title.ifEmpty { activity.getString(R.string.relevance_untitled_story) }, 14f, views.colors.accent).apply {
                textDirection = View.TEXT_DIRECTION_FIRST_STRONG
            }
        example.link?.let { link ->
            title.isClickable = true
            title.isFocusable = true
            title.setOnClickListener { UIUtils.handleUri(activity, activity.prefsRepo, Uri.parse(link)) }
        }
        box.addView(title)
        val meta =
            listOfNotNull<CharSequence>(
                example.siteTitle.takeIf { it.isNotEmpty() },
                example.tag?.let { RelevanceText.text(activity, it) },
                activity.getString(R.string.relevance_no_longer_in_feeds).takeIf { example.expired },
            )
        if (meta.isNotEmpty()) box.addView(views.secondary(meta.joinToString(SEPARATOR)))
        return box
    }

    private fun icon(icon: RelevanceWhy.Icon): View =
        when (icon) {
            RelevanceWhy.Icon.MORE -> views.glyph(R.drawable.ic_relevance_more, views.colors.textSecondary, 18)
            RelevanceWhy.Icon.LESS -> views.glyph(R.drawable.ic_relevance_less, views.colors.textSecondary, 18)
            RelevanceWhy.Icon.LIKE -> plain(R.drawable.ic_thumb_up_green)
            RelevanceWhy.Icon.DISLIKE -> plain(R.drawable.ic_thumb_down_red)
            RelevanceWhy.Icon.BOOKMARK -> views.glyph(R.drawable.ic_saved, views.colors.textSecondary, 18)
            RelevanceWhy.Icon.BOOK -> views.glyph(R.drawable.ic_trending_well_read, views.colors.textSecondary, 18)
            RelevanceWhy.Icon.WAITING -> views.glyph(R.drawable.ic_history, views.colors.textSecondary, 18)
            RelevanceWhy.Icon.NEUTRAL -> views.glyph(R.drawable.ic_trainer_info, views.colors.textSecondary, 18)
        }

    // RelevanceWhySheet.kt: the trainer's thumbs keep their own like and dislike colors.
    private fun plain(drawable: Int): ImageView =
        ImageView(activity).apply {
            setImageResource(drawable)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            layoutParams = LinearLayout.LayoutParams(dp(18), dp(18))
        }

    companion object {
        private const val PATH = "/relevance/why"
        private const val SEPARATOR = " · "

        /** Opens "Why it's here" on a story of the list fs. */
        fun show(
            activity: NbActivity,
            story: Story,
            fs: FeedSet?,
        ) {
            RelevanceWhySheet(activity, story, fs).show()
        }
    }
}
