package com.newsblur.team

import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.graphics.Typeface
import android.os.Bundle
import android.text.format.DateUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.activity.FeedItemsList
import com.newsblur.activity.NbActivity
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.databinding.ActivityTeamDialogBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedSet
import com.newsblur.util.UIUtils
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * TeamPlacesActivity.kt presents the Reading together (Step 17 A1–A3) team places on Android:
 *  - For you (unread notices + assigned/sent + must-read)
 *  - Must read (with explicit "Got it" button, Q4)
 *  - Saved by the team (Board columns first + List toggle + Move across columns via /team/board/move, Q9)
 *  - Shared by the team (Q11)
 *  - While you were out (5 sections + one-line empty state + Dismiss)
 * All colors route through AiClassifierPalette.colors(theme) + TeamSheetViews for light, sepia (Sapia), dark, and black.
 */
@AndroidEntryPoint
class TeamPlacesActivity : NbActivity() {
    enum class Place(
        val titleRes: Int,
    ) {
        FOR_YOU(R.string.team_place_for_you),
        MUST_READ(R.string.team_place_must_read),
        BOARD(R.string.team_place_board),
        SHARES(R.string.team_place_shares),
        WHILE_AWAY(R.string.team_place_while_away),
    }

    private lateinit var binding: ActivityTeamDialogBinding
    private lateinit var views: TeamSheetViews
    private var place: Place = Place.FOR_YOU
    private var boardListMode = false
    private var loading = true
    private var errorMessage: String? = null
    private var payload: JsonObject? = null
    private var noticesPayload: JsonObject? = null
    private var loadJob: Job? = null
    private var loadToken = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityTeamDialogBinding.inflate(layoutInflater)
        applyView(binding)
        place = intent.getStringExtra(EXTRA_PLACE)?.let { name -> Place.entries.firstOrNull { it.name == name } } ?: Place.FOR_YOU
        UIUtils.setupToolbar(this, R.drawable.logo, getString(place.titleRes), true)
        views = TeamSheetViews(this, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this)))
        binding.container.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.setOnRefreshListener { load() }
        listOf(R.id.toolbar_arrow, R.id.toolbar_text, R.id.toolbar_icon).forEach { id ->
            findViewById<View>(id)?.setOnClickListener { finish() }
        }
        load()
    }

    private fun renderPlaceBar(content: LinearLayout) {
        val hScroll = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        Place.entries.forEach { item ->
            val selected = item == place
            val tv =
                TextView(this).apply {
                    text = getString(item.titleRes)
                    textSize = 13f
                    setTypeface(typeface, if (selected) Typeface.BOLD else Typeface.NORMAL)
                    setTextColor(if (selected) views.colors.accent else views.colors.textSecondary)
                    setPadding(UIUtils.dp2px(context, 10), UIUtils.dp2px(context, 6), UIUtils.dp2px(context, 10), UIUtils.dp2px(context, 10))
                    setOnClickListener {
                        if (place != item) {
                            place = item
                            payload = null
                            noticesPayload = null
                            errorMessage = null
                            UIUtils.setupToolbar(this@TeamPlacesActivity, R.drawable.logo, getString(place.titleRes), true)
                            load()
                        }
                    }
                }
            row.addView(tv)
        }
        hScroll.addView(row)
        content.addView(hScroll)
    }

    private fun load() {
        loadJob?.cancel()
        val requestedPlace = place
        val token = ++loadToken
        loading = true
        errorMessage = null
        binding.refresh.isRefreshing = true
        render()
        loadJob =
            lifecycleScope.launch {
                when (requestedPlace) {
                    Place.FOR_YOU -> {
                        val noticesAns = teamApi.send(TeamRequests.Request("/team/notices", listOf("mark_seen" to "1"), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        if (noticesAns.ok) TeamStateStore.setNoticesUnread(0)
                        val storiesAns = teamApi.send(TeamRequests.Request("/team/stories/assigned", emptyList(), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        noticesPayload = noticesAns.body
                        payload = storiesAns.body
                        errorMessage = if (!storiesAns.ok && !noticesAns.ok) storiesAns.message ?: getString(R.string.team_undo_no_answer) else null
                    }
                    Place.MUST_READ -> {
                        val ans = teamApi.send(TeamRequests.Request("/team/stories/must_read", emptyList(), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        payload = ans.body
                        errorMessage = if (!ans.ok) ans.message ?: getString(R.string.team_undo_no_answer) else null
                    }
                    Place.BOARD -> {
                        val ans = teamApi.send(TeamRequests.Request("/reader/starred_stories", listOf("team" to "1", "v" to "2"), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        payload = ans.body
                        errorMessage = if (!ans.ok) ans.message ?: getString(R.string.team_undo_no_answer) else null
                    }
                    Place.SHARES -> {
                        val ans = teamApi.send(TeamRequests.Request("/team/shares", emptyList(), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        payload = ans.body
                        errorMessage = if (!ans.ok) ans.message ?: getString(R.string.team_undo_no_answer) else null
                    }
                    Place.WHILE_AWAY -> {
                        val ans = teamApi.send(TeamRequests.Request("/team/while_away", emptyList(), post = false))
                        if (token != loadToken || place != requestedPlace) return@launch
                        payload = ans.body
                        errorMessage = if (!ans.ok) ans.message ?: getString(R.string.team_undo_no_answer) else null
                    }
                }
                loading = false
                binding.refresh.isRefreshing = false
                render()
            }
    }

    private fun render() {
        val content = binding.content
        content.removeAllViews()
        renderPlaceBar(content)
        if (loading && payload == null) {
            content.addView(views.secondary(getString(R.string.team_loading)))
            return
        }
        errorMessage?.let { msg ->
            views.notice(content, null, msg, warning = true)
            return
        }
        when (place) {
            Place.FOR_YOU -> renderForYou(content)
            Place.MUST_READ -> renderMustRead(content)
            Place.BOARD -> renderBoard(content)
            Place.SHARES -> renderShares(content)
            Place.WHILE_AWAY -> renderWhileAway(content)
        }
    }

    private fun renderForYou(content: LinearLayout) {
        val notices = (noticesPayload?.get("notices") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val stories = (payload?.get("stories") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        if (notices.isEmpty() && stories.isEmpty()) {
            content.addView(views.secondary(getString(R.string.team_for_you_empty)))
            return
        }
        val team = TeamStateStore.peek()
        val viewerId = prefsRepo.getUserId()?.toLongOrNull()
        val scheduleNotices =
            notices.filter { item ->
                val kind = item.get("kind")?.takeIf { it.isJsonPrimitive }?.asString
                TeamScheduleRules.isScheduleNoticeKind(kind)
            }
        val readingNotices =
            notices.filter { item ->
                val kind = item.get("kind")?.takeIf { it.isJsonPrimitive }?.asString
                !TeamScheduleRules.isScheduleNoticeKind(kind)
            }
        if (scheduleNotices.isNotEmpty()) {
            val group = views.group(content, getString(R.string.team_for_you_schedules))
            scheduleNotices.forEach { item ->
                val kind = item.get("kind")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val folderTitle = item.get("folder_title")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val storyTitle = item.get("story_title")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val text = item.get("text")?.takeIf { it.isJsonPrimitive }?.asString
                val feedId = item.get("story_feed_id")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val hash = item.get("story_hash")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val extraObj = item.get("extra") as? JsonObject
                val (title, subtitle) =
                    if (TeamAlertRules.isAlertNoticeKind(kind)) {
                        val alertName = extraObj?.alertString("alert_name") ?: item.alertString("alert_name")
                        val query = extraObj?.alertString("query") ?: item.alertString("query")
                        val count = extraObj?.alertInt("count") ?: item.alertInt("count")
                        val windowMin = extraObj?.alertInt("window_minutes") ?: item.alertInt("window_minutes")
                        val feedTitle = extraObj?.alertString("feed_title") ?: item.alertString("feed_title")
                        val reason = extraObj?.alertString("reason") ?: item.alertString("reason")
                        val alertTitle =
                            when (kind) {
                                "keyword_alert" ->
                                    getString(
                                        R.string.team_notice_keyword_alert_title,
                                        alertName ?: query ?: getString(R.string.team_notice_keyword_alert_fallback),
                                    )
                                "spike_alert" -> {
                                    val name = alertName ?: query ?: getString(R.string.team_notice_spike_alert_fallback)
                                    if (count != null && count > 0) {
                                        getString(R.string.team_notice_spike_alert_title, name, count, windowMin ?: 60)
                                    } else {
                                        getString(R.string.team_notice_spike_alert_simple, name)
                                    }
                                }
                                "broken_feed" -> {
                                    val feedName = feedTitle ?: getString(R.string.team_notice_broken_feed_fallback)
                                    if (reason == "silent") {
                                        getString(R.string.team_notice_broken_feed_silent, feedName)
                                    } else {
                                        getString(R.string.team_notice_broken_feed_failing, feedName)
                                    }
                                }
                                else -> getString(TeamScheduleRules.scheduleNoticeTitleRes(kind))
                            }
                        val fallbackBody =
                            when (kind) {
                                "keyword_alert" -> getString(R.string.team_notice_keyword_alert_body)
                                "spike_alert" -> getString(R.string.team_notice_spike_alert_body)
                                "broken_feed" -> getString(R.string.team_notice_broken_feed_body)
                                else -> null
                            }
                        val bodyText =
                            listOfNotNull(
                                storyTitle.takeIf { it.isNotEmpty() },
                                text?.takeIf { it.isNotEmpty() },
                            ).joinToString(" — ").ifEmpty { fallbackBody.orEmpty() }
                        alertTitle to bodyText
                    } else {
                        val titleRes = TeamScheduleRules.scheduleNoticeTitleRes(kind)
                        val schedTitle =
                            when (kind) {
                                "covering", "rotation_turn", "handoff", "unread_folder" ->
                                    getString(titleRes, folderTitle.ifEmpty { getString(R.string.team_notify_top_folder) })
                                else -> getString(titleRes)
                            }
                        val schedSub = listOfNotNull(storyTitle.takeIf { it.isNotEmpty() }, text?.takeIf { it.isNotEmpty() }).joinToString(" — ")
                        schedTitle to schedSub
                    }
                val row = views.row(group, title, subtitle.takeIf { it.isNotEmpty() })
                if (feedId.isNotEmpty() && hash.isNotEmpty()) {
                    row.setOnClickListener { openStory(feedId, hash) }
                }
            }
        }
        if (readingNotices.isNotEmpty()) {
            val strings = TeamStoryStrings.from(this)
            val group = views.group(content, getString(R.string.team_for_you_notices))
            readingNotices.forEach { item ->
                val actorId = item.get("actor_id")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
                val actor = TeamStoryRules.personName(actorId, team?.members.orEmpty(), viewerId, capitalize = true, strings = strings)
                val kind = item.get("kind")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val title = item.get("story_title")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val text = item.get("text")?.takeIf { it.isJsonPrimitive }?.asString
                val feedId = item.get("story_feed_id")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val hash = item.get("story_hash")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                val row = views.row(group, title.ifEmpty { getString(R.string.team_place_for_you) }, listOfNotNull("$actor · $kind", text).joinToString(" — "))
                row.setOnClickListener { openStory(feedId, hash) }
            }
        }
        if (stories.isNotEmpty()) {
            val group = views.group(content, getString(R.string.team_for_you_assigned))
            stories.forEach { addStoryRow(group, it) }
        }
    }

    private fun renderMustRead(content: LinearLayout) {
        val stories = (payload?.get("stories") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        if (stories.isEmpty()) {
            content.addView(views.secondary(getString(R.string.team_must_read_empty)))
            return
        }
        val team = TeamStateStore.peek()
        val viewerId = prefsRepo.getUserId()?.toLongOrNull()
        val strings = TeamStoryStrings.from(this)
        val group = views.group(content, getString(R.string.team_place_must_read))
        stories.forEach { storyObj ->
            val hash = storyObj.get("story_hash")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
            val row = addStoryRow(group, storyObj)
            val state = TeamStoryState.fromJson(storyObj.get("team_story") as? JsonObject)
            val info = state?.let { TeamStoryRules.mustReadInfo(it, team?.members.orEmpty(), viewerId, strings = strings) }
            if (info != null && !info.acked && hash.isNotEmpty()) {
                views.buttons(
                    row,
                    views.button("${getString(R.string.team_must_read_got_it)} (${info.countWords})", TeamSheetViews.Kind.MAIN) {
                        lifecycleScope.launch {
                            teamApi.send(TeamRequests.Request("/team/stories/acknowledge", listOf("story_hash" to hash), post = true))
                            load()
                        }
                    },
                )
            }
        }
    }

    /** Q9: Saved by the team opens in Board columns first with Board / List toggle + Move across columns. */
    private fun renderBoard(content: LinearLayout) {
        val rawCols = (payload?.get("columns") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val columns =
            if (rawCols.isNotEmpty()) {
                rawCols.map { col ->
                    val tag = col.get("tag")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                    val stories = (col.get("stories") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
                    tag to stories
                }
            } else {
                val stories = (payload?.get("stories") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
                stories
                    .groupBy { s ->
                        (s.get("user_tags") as? JsonArray)?.firstOrNull()?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                    }.entries
                    .sortedWith(compareBy<Map.Entry<String, List<JsonObject>>> { it.key.isEmpty() }.thenBy { it.key.lowercase() })
                    .map { it.key to it.value }
            }

        views.buttons(
            content,
            views.button(getString(R.string.team_board_mode_board), if (!boardListMode) TeamSheetViews.Kind.MAIN else TeamSheetViews.Kind.PLAIN) {
                boardListMode = false
                render()
            },
            views.button(getString(R.string.team_board_mode_list), if (boardListMode) TeamSheetViews.Kind.MAIN else TeamSheetViews.Kind.PLAIN) {
                boardListMode = true
                render()
            },
        )

        if (columns.all { it.second.isEmpty() }) {
            content.addView(views.secondary(getString(R.string.team_board_empty)))
            return
        }

        val allColumnTags = columns.map { it.first }
        if (!boardListMode) {
            val dp = { v: Int -> UIUtils.dp2px(this, v) }
            val hScroll = HorizontalScrollView(this)
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            columns.forEach { (tag, items) ->
                val colBox =
                    LinearLayout(this).apply {
                        orientation = LinearLayout.VERTICAL
                        background = views.rounded(views.colors.cardBackground, views.colors.cardBorder, 10)
                        setPadding(dp(12), dp(10), dp(12), dp(10))
                        layoutParams =
                            LinearLayout.LayoutParams(dp(270), ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                marginEnd = dp(12)
                                topMargin = dp(10)
                            }
                    }
                val label = if (tag.isEmpty()) getString(R.string.team_board_no_tag) else tag
                colBox.addView(views.text("$label (${items.size})", 14f, bold = true))
                items.forEach { storyObj ->
                    val cardRow = addStoryRow(colBox, storyObj)
                    val hash = storyObj.get("story_hash")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                    val destinations = allColumnTags.filter { it != tag }
                    if (destinations.isNotEmpty() && hash.isNotEmpty()) {
                        cardRow.addView(
                            views.link(getString(R.string.team_board_move)) {
                                showMoveCardDialog(hash, tag, destinations)
                            },
                        )
                    }
                }
                row.addView(colBox)
            }
            hScroll.addView(row)
            content.addView(hScroll)
        } else {
            columns.forEach { (tag, items) ->
                if (items.isEmpty()) return@forEach
                val label = if (tag.isEmpty()) getString(R.string.team_board_no_tag) else tag
                val group = views.group(content, "$label (${items.size})")
                items.forEach { addStoryRow(group, it) }
            }
        }
    }

    private fun showMoveCardDialog(
        storyHash: String,
        fromTag: String,
        destinations: List<String>,
    ) {
        val labels = destinations.map { if (it.isEmpty()) getString(R.string.team_board_no_tag) else it }.toTypedArray()
        AlertDialog
            .Builder(this)
            .setTitle(R.string.team_board_move)
            .setItems(labels) { _, which ->
                val toTag = destinations[which]
                lifecycleScope.launch {
                    val params = mutableListOf("story_hash" to storyHash, "to_tag" to toTag)
                    if (fromTag.isNotEmpty()) params += "from_tag" to fromTag
                    val ans = teamApi.send(TeamRequests.Request("/team/board/move", params, post = true))
                    (ans.body?.get("team_saved") as? JsonObject)?.let {
                        TeamStateStore.updateSavedSummary(TeamSavedSummary.fromJson(it))
                    }
                    load()
                }
            }.show()
    }

    private fun renderShares(content: LinearLayout) {
        val stories = (payload?.get("stories") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        if (stories.isEmpty()) {
            content.addView(views.secondary(getString(R.string.team_shares_empty)))
            return
        }
        val group = views.group(content, getString(R.string.team_place_shares))
        stories.forEach { storyObj ->
            val sharers =
                (storyObj.get("shared_by_usernames") as? JsonArray)
                    ?.mapNotNull { it.takeIf { e -> e.isJsonPrimitive }?.asString }
                    .orEmpty()
            val comment = storyObj.get("shared_comment")?.takeIf { it.isJsonPrimitive }?.asString?.trim()
            val sub =
                listOfNotNull(
                    sharers.takeIf { it.isNotEmpty() }?.let { getString(R.string.team_shares_by, it.joinToString(", ")) },
                    comment?.takeIf { it.isNotEmpty() },
                ).joinToString(" — ")
            addStoryRow(group, storyObj, subtitleOverride = sub)
        }
    }

    private fun renderWhileAway(content: LinearLayout) {
        val p = payload ?: return
        val sinceTs = p.get("since")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
        val sinceLabel =
            if (sinceTs != null) {
                DateUtils.getRelativeTimeSpanString(sinceTs * 1000L, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS).toString()
            } else {
                ""
            }
        val readEntries = (p.get("reads") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val totalReads =
            p.get("total_reads")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt
                ?: readEntries.sumOf { it.get("count")?.takeIf { c -> c.isJsonPrimitive && c.asJsonPrimitive.isNumber }?.asInt ?: 0 }
        val mustReads =
            ((p.get("must_read") as? JsonArray) ?: (p.get("must_reads") as? JsonArray))
                ?.mapNotNull { it as? JsonObject }
                .orEmpty()
        val assigned = (p.get("assigned") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val mentions = (p.get("mentions") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val reacted =
            (((p.get("activity") as? JsonObject)?.get("stories") as? JsonArray) ?: (p.get("reacted") as? JsonArray))
                ?.mapNotNull { it as? JsonObject }
                .orEmpty()
        val mostRead = (p.get("most_read") as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

        views.buttons(
            content,
            views.button(getString(R.string.team_while_away_dismiss)) {
                lifecycleScope.launch {
                    teamApi.send(TeamRequests.Request("/team/while_away/dismiss", emptyList(), post = true))
                    TeamStateStore.setAwaySince(null)
                    finish()
                }
            },
        )

        if (mustReads.isEmpty() && assigned.isEmpty() && mentions.isEmpty() && reacted.isEmpty() && mostRead.isEmpty()) {
            val strings = TeamStoryStrings.from(this)
            val label = sinceLabel.ifEmpty { getString(R.string.team_while_away_earlier) }
            content.addView(views.secondary(TeamStoryRules.whileAwayEmptyText(label, totalReads, strings)))
            return
        }
        if (mustReads.isNotEmpty()) {
            val g = views.group(content, getString(R.string.team_place_must_read))
            mustReads.forEach { addStoryRow(g, it) }
        }
        if (assigned.isNotEmpty()) {
            val g = views.group(content, getString(R.string.team_while_away_assigned))
            assigned.forEach { addStoryRow(g, it) }
        }
        if (mentions.isNotEmpty()) {
            val g = views.group(content, getString(R.string.team_while_away_mentions))
            mentions.forEach { addStoryRow(g, it) }
        }
        if (reacted.isNotEmpty()) {
            val g = views.group(content, getString(R.string.team_while_away_picks))
            reacted.forEach { addStoryRow(g, it) }
        }
        if (mostRead.isNotEmpty()) {
            val g = views.group(content, getString(R.string.team_while_away_most_read))
            mostRead.forEach { item ->
                val count = item.get("reader_count")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt ?: 1
                addStoryRow(g, item, subtitleOverride = getString(R.string.team_while_away_readers, count))
            }
        }
    }

    private fun addStoryRow(
        group: LinearLayout,
        storyObj: JsonObject,
        subtitleOverride: String? = null,
    ): LinearLayout {
        val title = storyObj.get("story_title")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
        val feedId = storyObj.get("story_feed_id")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
        val hash = storyObj.get("story_hash")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
        val note = storyObj.get("user_notes")?.takeIf { it.isJsonPrimitive }?.asString?.trim()
        val notesBy = storyObj.get("team_notes_by")?.takeIf { it.isJsonPrimitive }?.asString?.trim()
        val fallbackSub =
            when {
                !note.isNullOrEmpty() && !notesBy.isNullOrEmpty() -> "$notesBy: $note"
                !note.isNullOrEmpty() -> note
                else -> null
            }
        val row = views.row(group, title, subtitleOverride ?: fallbackSub)
        row.setOnClickListener { openStory(feedId, hash) }
        return row
    }

    private fun openStory(
        feedId: String,
        storyHash: String,
    ) {
        if (feedId.isEmpty() || storyHash.isEmpty()) return
        val feed = dbHelper.getFeed(feedId)
        FeedItemsList.startStoryActivity(this, FeedSet.singleFeed(feedId), feed, null, storyHash)
    }

    companion object {
        private const val EXTRA_PLACE = "place"

        @JvmStatic
        fun open(
            context: Context,
            place: Place = Place.FOR_YOU,
        ) {
            context.startActivity(Intent(context, TeamPlacesActivity::class.java).putExtra(EXTRA_PLACE, place.name))
        }
    }
}
