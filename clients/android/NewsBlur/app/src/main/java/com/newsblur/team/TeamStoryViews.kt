package com.newsblur.team

import android.app.AlertDialog
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextWatcher
import android.text.style.BackgroundColorSpan
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.Menu
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.text.HtmlCompat
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.imageview.ShapeableImageView
import com.google.android.material.shape.ShapeAppearanceModel
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.AiClassifierPalette
import com.newsblur.domain.Story
import com.newsblur.util.ImageLoader
import com.newsblur.util.UIUtils
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * TeamStoryViews.kt renders the S10 ("Quiet Stream") team header and comments inside an open story
 * (ReadingItemFragment.kt):
 *  1. Action Line: one calm understated horizontal row of flat borderless text/icon actions (Claim /
 *     `<name> has this`, `In review ▾`, Assign, Must read, Translate, Send to…, compact reactions,
 *     and quiet `Read by` / `1 of 4 read`).
 *  2. Must Read Line: flat horizontal hairline-bounded row with zero rounded amber box and zero
 *     curved left accent border, plus a clean flat outlined `Got it` button (`✓ You got it` when acked).
 *  3. Assignment / Sent line and Shared team note, both flat and hairline-bounded.
 *  4. Team Comments: when >=1 comment, an inline quiet stream with 18dp circular avatars, bold author
 *     name on the same baseline as the comment text (via SpannableStringBuilder), and a minimal
 *     underline-style entry row; when 0 comments, collapsed into a single quiet clickable line
 *     (`Comment for <folder>…`).
 *
 * Every color resolves from AiClassifierPalette.Colors across light, sepia, dark, and black with zero
 * raw hex literals.
 */
object TeamStoryViews {
    interface Host {
        val scope: CoroutineScope
        val teamApi: TeamApi
        val dbHelper: BlurDatabaseHelper
        val viewerId: Long?
        val viewerUsername: String?
        val colors: AiClassifierPalette.Colors
        val dark: Boolean get() = false
        val iconLoader: ImageLoader? get() = null

        fun onStoryStateUpdated(
            teamStoryJson: String?,
            notes: String? = null,
            notesBy: String? = null,
            starred: Boolean? = null,
        )
    }

    /** Formats the quiet single-line story row summary drawn under the date line (StoryViewAdapter.kt). */
    fun formatRowSummary(
        context: Context,
        state: TeamStoryState?,
        team: TeamState,
        viewerId: Long?,
        colors: AiClassifierPalette.Colors,
    ): CharSequence? {
        val strings = TeamStoryStrings.from(context)
        val locale = context.resources.configuration.locales[0] ?: java.util.Locale.getDefault()
        val summary =
            TeamStoryRules.rowSummary(
                state = state,
                members = team.members,
                viewerId = viewerId,
                formerNames = TeamStateStore.formerReaders(),
                locale = locale,
                strings = strings,
            ) ?: return null

        val sb = SpannableStringBuilder()
        fun toneColor(tone: TeamStoryRules.WordTone): Int =
            when (tone) {
                TeamStoryRules.WordTone.MUST -> colors.mustReadAccent
                TeamStoryRules.WordTone.OVERDUE -> colors.pausedText
                TeamStoryRules.WordTone.FOR_YOU, TeamStoryRules.WordTone.ACCENT -> colors.scopeActive
                TeamStoryRules.WordTone.DONE -> colors.matchText
                TeamStoryRules.WordTone.QUIET -> colors.textSecondary
            }

        summary.words.forEachIndexed { idx, word ->
            if (idx > 0) {
                val sepStart = sb.length
                sb.append(" · ")
                sb.setSpan(ForegroundColorSpan(colors.textSecondary), sepStart, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            val start = sb.length
            sb.append(word.text)
            sb.setSpan(ForegroundColorSpan(toneColor(word.tone)), start, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            if (word.tone == TeamStoryRules.WordTone.MUST || word.tone == TeamStoryRules.WordTone.OVERDUE || word.tone == TeamStoryRules.WordTone.FOR_YOU) {
                sb.setSpan(StyleSpan(Typeface.BOLD), start, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }

        if (summary.counts.isNotEmpty()) {
            if (sb.isNotEmpty()) sb.append("  ")
            summary.counts.forEachIndexed { idx, count ->
                if (idx > 0) sb.append(" ")
                val start = sb.length
                if (count.isComments) {
                    sb.append("💬 ${count.count}")
                    sb.setSpan(
                        ForegroundColorSpan(if (count.mentioned) colors.scopeActive else colors.textSecondary),
                        start,
                        sb.length,
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,
                    )
                    if (count.mentioned) sb.setSpan(StyleSpan(Typeface.BOLD), start, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                } else if (count.emoji != null) {
                    sb.append("${count.emoji}${count.count}")
                    sb.setSpan(ForegroundColorSpan(colors.textSecondary), start, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                }
            }
        }
        return sb.takeIf { it.isNotEmpty() }
    }

    /** Renders the S10 Quiet Stream open story team area right under the header and above the story body. */
    fun bind(
        container: LinearLayout,
        story: Story?,
        host: Host,
    ) {
        val context = container.context
        val team = TeamStateStore.peek()
        if (team == null || story == null || story.storyHash.isNullOrBlank()) {
            container.removeAllViews()
            container.visibility = View.GONE
            return
        }

        val colors = host.colors
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val isTeamSite = team.isTeamSite(story.feedId)
        val parsedState = TeamStoryState.fromJsonString(story.teamStoryJson)

        container.removeAllViews()
        container.visibility = View.VISIBLE
        container.background = null
        container.setPadding(0, 0, 0, 0)

        // Private story (Q10): quiet single-line hairline-bounded Send to a teammate / Add to team board.
        if (!isTeamSite && parsedState == null) {
            addHairline(container, colors, dp)
            val row =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(16), dp(6), dp(16), dp(6))
                }
            row.addView(
                quietAction(context, context.getString(R.string.team_story_send), colors.textSecondary, bold = false, dp = dp) {
                    showPickerDialog(context, story, team, handed = true, host = host)
                },
            )
            row.addView(
                quietAction(context, context.getString(R.string.team_board_add), colors.textSecondary, bold = false, dp = dp) {
                    addToTeamBoard(context, story, host)
                }.apply {
                    (layoutParams as? LinearLayout.LayoutParams)?.marginStart = dp(14)
                },
            )
            container.addView(row)
            addHairline(container, colors, dp)
            return
        }

        val state = parsedState ?: TeamStoryState()
        val viewerId = host.viewerId
        val former = TeamStateStore.formerReaders()
        val teamText = TeamText(context)
        val strings = TeamStoryStrings.from(context)
        val locale = context.resources.configuration.locales[0] ?: java.util.Locale.getDefault()
        val nowSec = System.currentTimeMillis() / 1000L

        // 1. S10 Action Line (one calm understated horizontal row of flat borderless text/icon actions)
        addHairline(container, colors, dp)
        val actionScroll =
            HorizontalScrollView(context).apply {
                isHorizontalScrollBarEnabled = false
                overScrollMode = View.OVER_SCROLL_NEVER
                clipToPadding = false
            }
        val bar =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(16), dp(6), dp(16), dp(6))
            }

        fun addBarItem(
            view: View,
            gapDp: Int = 12,
        ) {
            val lp =
                (view.layoutParams as? LinearLayout.LayoutParams)
                    ?: LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            if (bar.childCount > 0) lp.marginStart = dp(gapDp)
            bar.addView(view, lp)
        }

        fun addBarSeparator() {
            if (bar.childCount == 0) return
            val sep =
                View(context).apply {
                    setBackgroundColor(colors.hairline)
                }
            bar.addView(
                sep,
                LinearLayout.LayoutParams(dp(1), dp(12)).apply {
                    marginStart = dp(10)
                    marginEnd = dp(2)
                },
            )
        }

        // 1a. Claim / Release / "<name> has this"
        when {
            state.claimedBy == null -> {
                addBarItem(
                    quietAction(context, context.getString(R.string.team_story_claim), colors.textSecondary, bold = false, dp = dp) {
                        sendStoryAction(story, "/team/stories/claim", listOf("story_hash" to story.storyHash), host)
                    },
                )
            }
            viewerId != null && state.claimedBy == viewerId -> {
                addBarItem(
                    quietAction(context, context.getString(R.string.team_story_release), colors.scopeActive, bold = true, dp = dp) {
                        sendStoryAction(story, "/team/stories/release", listOf("story_hash" to story.storyHash), host)
                    },
                )
            }
            else -> {
                val claimText = TeamStoryRules.claimWords(state, team.members, viewerId, former, strings).orEmpty()
                val claimerName = TeamStoryRules.personName(state.claimedBy, team.members, viewerId, former, strings = strings)
                val claimerMember = team.member(state.claimedBy)
                val claimView =
                    LinearLayout(context).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        setPadding(0, dp(4), 0, dp(4))
                        applyBorderlessRipple(context)
                        isClickable = true
                        isFocusable = true
                        if (claimerMember != null) {
                            addView(
                                avatarView(context, claimerMember.username, claimerMember.photoUrl, 16, host.dark, host.iconLoader, dp),
                                LinearLayout.LayoutParams(dp(16), dp(16)).apply { marginEnd = dp(5) },
                            )
                        }
                        addView(
                            TextView(context).apply {
                                text = claimText
                                textSize = 12.5f
                                maxLines = 1
                                setTypeface(typeface, Typeface.BOLD)
                                setTextColor(colors.textPrimary)
                            },
                        )
                        setOnClickListener {
                            AlertDialog
                                .Builder(context)
                                .setTitle(R.string.team_story_take_over_title)
                                .setMessage(context.getString(R.string.team_story_take_over_body, claimerName))
                                .setNegativeButton(android.R.string.cancel, null)
                                .setPositiveButton(R.string.team_story_take_over) { _, _ ->
                                    sendStoryAction(story, "/team/stories/claim", listOf("story_hash" to story.storyHash, "take" to "1"), host)
                                }.show()
                        }
                    }
                addBarItem(claimView)
            }
        }

        // 1b. Status ("In review ▾" / "Status ▾")
        val statusActive = !state.status.isNullOrEmpty() && state.status != "new"
        val statusLabel =
            if (statusActive) {
                "${TeamStoryRules.statusLabel(state.status, strings)} ▾"
            } else {
                "${context.getString(R.string.team_story_status)} ▾"
            }
        val statusColor =
            when (state.status) {
                "done" -> colors.matchText
                "in_review" -> colors.scopeActive
                else -> colors.textSecondary
            }
        addBarItem(
            quietAction(context, statusLabel, statusColor, bold = statusActive, dp = dp) {
                showStatusDialog(context, story, state, host)
            },
        )

        // 1c. Assign
        val assign = TeamStoryRules.assignmentWords(state, team.members, viewerId, former, locale = locale, strings = strings)
        val assignColor =
            when {
                assign == null -> colors.textSecondary
                assign.dueState == TeamStoryRules.DueState.OVERDUE -> colors.pausedText
                assign.dueState == TeamStoryRules.DueState.DONE -> colors.matchText
                else -> colors.scopeActive
            }
        addBarItem(
            quietAction(context, assign?.short ?: context.getString(R.string.team_story_assign), assignColor, bold = assign != null, dp = dp) {
                showPickerDialog(context, story, team, handed = false, host = host)
            },
        )

        // 1d. Must read (flat-team active members)
        if (team.isManagerOrOwner) {
            val on = state.mustRead != null
            val mrLabel =
                if (on) {
                    "⚑ ${context.getString(R.string.team_story_must_read)}"
                } else {
                    context.getString(R.string.team_story_must_read)
                }
            addBarItem(
                quietAction(context, mrLabel, if (on) colors.mustReadAccent else colors.textSecondary, bold = on, dp = dp) {
                    sendStoryAction(
                        story,
                        "/team/stories/must_read",
                        listOf("story_hash" to story.storyHash, "on" to if (on) "0" else "1"),
                        host,
                    )
                },
            )
        }

        // 1e. Translate
        addBarItem(
            quietAction(context, context.getString(R.string.team_search_ai_translate_story), colors.textSecondary, bold = false, dp = dp) {
                showTranslateDialog(context, story, team, host)
            },
        )

        // 1f. Send to… (connectors: Jira, Linear, Asana, Trello, Notion, Sheets, Salesforce, HubSpot)
        addBarItem(
            quietAction(context, context.getString(R.string.team_story_send_to), colors.textSecondary, bold = false, dp = dp) {
                TeamIntegrationsViews.showPushStoryDialog(
                    context = context,
                    scope = host.scope,
                    teamId = team.teamId,
                    storyHash = story.storyHash,
                    storyTitle = story.title,
                    colors = colors,
                    dark = host.dark,
                    send = { req -> host.teamApi.send(req) },
                )
            },
        )

        // 1g. Compact reactions ("👀 2  ✅ 1  +")
        addBarSeparator()
        val reactions = TeamStoryRules.sortedReactions(state)
        reactions.forEachIndexed { idx, entry ->
            val mine = viewerId != null && viewerId in entry.userIds
            addBarItem(
                quietAction(
                    context = context,
                    label = "${entry.emoji} ${entry.userIds.size}",
                    color = if (mine) colors.scopeActive else colors.textSecondary,
                    bold = mine,
                    dp = dp,
                ) {
                    sendStoryAction(
                        story,
                        "/team/stories/react",
                        listOf("story_hash" to story.storyHash, "reaction" to entry.emoji, "on" to if (mine) "0" else "1"),
                        host,
                    )
                },
                gapDp = if (idx == 0) 8 else 10,
            )
        }
        addBarItem(
            quietAction(context, "+", colors.textSecondary, bold = true, dp = dp) {
                showEmojiPickerDialog(context, story, host)
            }.apply {
                contentDescription = context.getString(R.string.team_story_react_add_description)
            },
            gapDp = if (reactions.isEmpty()) 8 else 8,
        )

        // 1h. Quiet Read by / "1 of 4 read" inline (replaces heavy blue Read by box)
        val siteMode = team.siteMode(story.feedId)
        val readList = TeamReads.toList(story.teamReads)
        val readPill =
            TeamReadStatus.pill(
                teamReads = readList,
                members = team.members,
                viewerId = viewerId,
                mode = siteMode,
                receivers = team.siteReceivers[story.feedId],
                formerNames = former,
            )
        if (readPill != null) {
            val readers =
                TeamReadStatus.readByLine(
                    teamReads = readList,
                    members = team.members,
                    viewerId = viewerId,
                    mode = siteMode,
                    receivers = team.siteReceivers[story.feedId],
                    formerNames = former,
                )
            addBarSeparator()
            val readByView =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(0, dp(4), 0, dp(4))
                    applyBorderlessRipple(context)
                    isClickable = true
                    isFocusable = true
                    contentDescription = teamText.pillDescription(readPill)
                    addView(
                        ImageView(context).apply {
                            setImageResource(
                                if (readPill is TeamReadStatus.Pill.Receipts) {
                                    R.drawable.ic_team_receipts_small
                                } else {
                                    R.drawable.ic_team_shared_small
                                },
                            )
                            imageTintList = ColorStateList.valueOf(colors.textSecondary)
                            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                        },
                        LinearLayout.LayoutParams(dp(12), dp(12)).apply { marginEnd = dp(4) },
                    )
                    addView(
                        TextView(context).apply {
                            text = teamText.pill(readPill)
                            textSize = 12f
                            maxLines = 1
                            setTextColor(colors.textSecondary)
                        },
                    )
                    setOnClickListener { showReadByDialog(context, readers, colors) }
                }
            addBarItem(readByView, gapDp = 8)
        }

        actionScroll.addView(bar)
        container.addView(actionScroll)

        // 2. Must Read Line (flat hairline-bounded row, ZERO rounded amber box, ZERO curved left border!)
        val viewerIds = team.siteViewers(story.feedId, state.privateStory).map { it.userId }
        TeamStoryRules.mustReadInfo(state, team.members, viewerId, former, viewerIds, strings)?.let { mr ->
            addHairline(container, colors, dp)
            val line =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(16), dp(7), dp(16), dp(7))
                }
            val mrText = SpannableStringBuilder()
            val headText = "⚑ ${context.getString(R.string.team_story_must_read_by, mr.byName)}"
            mrText.append(headText)
            mrText.setSpan(StyleSpan(Typeface.BOLD), 0, headText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            mrText.setSpan(
                ForegroundColorSpan(if (mr.acked) colors.textSecondary else colors.mustReadAccent),
                0,
                headText.length,
                Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,
            )
            val metaStart = mrText.length
            mr.at?.let { flaggedAt ->
                mrText.append(" · ").append(teamText.compactAgo(TeamReadStatus.ago(nowSec - flaggedAt)))
            }
            mrText.append(" · ").append(mr.countWords)
            mrText.setSpan(ForegroundColorSpan(colors.textSecondary), metaStart, mrText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)

            line.addView(
                TextView(context).apply {
                    text = mrText
                    textSize = 12f
                    textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                    textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    setOnClickListener { showAcksDialog(context, state, team, viewerId, viewerIds) }
                },
            )
            if (!mr.acked) {
                line.addView(
                    outlinedButton(
                        context = context,
                        label = context.getString(R.string.team_must_read_got_it),
                        textColor = colors.mustReadAccent,
                        borderColor = colors.mustReadBorder,
                        dp = dp,
                    ) {
                        sendStoryAction(story, "/team/stories/acknowledge", listOf("story_hash" to story.storyHash), host)
                    },
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(10)
                    },
                )
            } else {
                line.addView(
                    TextView(context).apply {
                        text = "✓ ${context.getString(R.string.team_must_read_you_got_it)}"
                        textSize = 12f
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(colors.matchText)
                    },
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(10)
                    },
                )
            }
            container.addView(line)
        }

        // 3. Assignment / Sent line (flat hairline-bounded row)
        if (assign != null) {
            addHairline(container, colors, dp)
            val line =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(16), dp(7), dp(16), dp(7))
                }
            val detail =
                buildString {
                    append(assign.long)
                    if (!state.note.isNullOrEmpty()) append(" — ${state.note}")
                }
            line.addView(
                TextView(context).apply {
                    text = detail
                    textSize = 12f
                    setTextColor(if (assign.dueState == TeamStoryRules.DueState.OVERDUE) colors.pausedText else colors.textPrimary)
                    if (assign.dueState == TeamStoryRules.DueState.OVERDUE) setTypeface(typeface, Typeface.BOLD)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                },
            )
            if (viewerId != null && (state.assignee == viewerId || state.assignedBy == viewerId || team.isManagerOrOwner)) {
                val isDone = state.assignDoneAt != null
                val toggleText = context.getString(if (isDone) R.string.team_story_reopen else R.string.team_story_done)
                line.addView(
                    outlinedButton(
                        context = context,
                        label = toggleText,
                        textColor = colors.scopeActive,
                        borderColor = colors.cardBorder,
                        dp = dp,
                    ) {
                        sendStoryAction(
                            story,
                            "/team/stories/assignment_done",
                            listOf("story_hash" to story.storyHash, "done" to if (isDone) "0" else "1"),
                            host,
                        )
                    },
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(10)
                    },
                )
            }
            container.addView(line)
        }

        // 4. Shared team note (flat hairline-bounded row)
        val noteText = story.userNotes?.trim().orEmpty()
        val notesBy = story.teamNotesBy?.trim().orEmpty()
        if (story.starred || notesBy.isNotEmpty() || noteText.isNotEmpty()) {
            addHairline(container, colors, dp)
            val noteRow =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(16), dp(6), dp(16), if (noteText.isNotEmpty()) dp(2) else dp(6))
                }
            val headText =
                if (notesBy.isNotEmpty()) {
                    "${context.getString(R.string.team_story_note_title)} · ${context.getString(R.string.team_story_note_by, notesBy)}"
                } else {
                    context.getString(R.string.team_story_note_title)
                }
            noteRow.addView(
                TextView(context).apply {
                    text = headText
                    textSize = 12f
                    setTextColor(colors.textSecondary)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                },
            )
            noteRow.addView(
                quietAction(context, context.getString(R.string.team_story_note_edit), colors.scopeActive, bold = true, dp = dp) {
                    showNoteDialog(context, story, host)
                },
            )
            container.addView(noteRow)
            if (noteText.isNotEmpty()) {
                container.addView(
                    TextView(context).apply {
                        text = noteText
                        textSize = 13f
                        setTextColor(colors.textPrimary)
                        setPadding(dp(16), 0, dp(16), dp(7))
                        textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                        textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                    },
                )
            }
        }

        // 5. Team Comments (S10: inline quiet stream when >=1 comment; collapsed single clickable line when 0 comments)
        addHairline(container, colors, dp)
        val folderLabel = TeamStoryRules.commentFolderLabel(team, story.feedId)
        if (!TeamStoryRules.hasCommentsToStream(state)) {
            val collapsedLabel =
                if (!folderLabel.isNullOrBlank()) {
                    context.getString(R.string.team_story_comment_for_folder, folderLabel)
                } else {
                    context.getString(R.string.team_story_comment_add)
                }
            container.addView(
                TextView(context).apply {
                    text = collapsedLabel
                    textSize = 12.5f
                    setTextColor(colors.textSecondary)
                    applySelectableRipple(context)
                    isClickable = true
                    isFocusable = true
                    setPadding(dp(16), dp(8), dp(16), dp(8))
                    textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                    textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    setOnClickListener { showCommentDialog(context, story, team, null, host) }
                },
            )
        } else {
            val stream =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(16), dp(6), dp(16), dp(4))
                }
            if (state.commentThreadMore) {
                stream.addView(
                    quietAction(context, context.getString(R.string.team_story_comment_earlier), colors.scopeActive, bold = true, dp = dp) {
                        loadAllComments(story, host)
                    },
                )
            }

            state.commentThread.forEach { comment ->
                if (comment.removed) {
                    stream.addView(
                        TextView(context).apply {
                            text = context.getString(R.string.team_story_comment_deleted)
                            textSize = 12f
                            setTypeface(typeface, Typeface.ITALIC)
                            setTextColor(colors.textSecondary)
                            setPadding(0, dp(3), 0, dp(3))
                        },
                    )
                    return@forEach
                }

                val row =
                    LinearLayout(context).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.TOP
                        setPadding(0, dp(4), 0, dp(4))
                    }

                // 18dp circular avatar
                val author = TeamStoryRules.personName(comment.userId, team.members, viewerId, former, capitalize = true, strings = strings)
                val member = team.member(comment.userId)
                val avatarName = member?.username ?: author
                row.addView(
                    avatarView(context, avatarName, member?.photoUrl, 18, host.dark, host.iconLoader, dp),
                    LinearLayout.LayoutParams(dp(18), dp(18)).apply {
                        topMargin = dp(1)
                        marginEnd = dp(8)
                    },
                )

                val bodyCol =
                    LinearLayout(context).apply {
                        orientation = LinearLayout.VERTICAL
                    }

                // Optional highlight quote: flat straight unrounded 2dp left rule (zero rounded amber box!)
                if (!comment.highlight.isNullOrEmpty()) {
                    val quoteRow =
                        LinearLayout(context).apply {
                            orientation = LinearLayout.HORIZONTAL
                            setPadding(0, 0, 0, dp(3))
                        }
                    quoteRow.addView(
                        View(context).apply { setBackgroundColor(colors.cardBorder) },
                        LinearLayout.LayoutParams(dp(2), ViewGroup.LayoutParams.MATCH_PARENT).apply { marginEnd = dp(6) },
                    )
                    quoteRow.addView(
                        TextView(context).apply {
                            text = "“${comment.highlight}”"
                            textSize = 12f
                            setTypeface(typeface, Typeface.ITALIC)
                            setTextColor(colors.textSecondary)
                            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        },
                    )
                    bodyCol.addView(quoteRow)
                }

                // Inline bold author name on the SAME baseline as comment text + muted relative timestamp
                val inlineLine = SpannableStringBuilder()
                inlineLine.append(author)
                inlineLine.setSpan(StyleSpan(Typeface.BOLD), 0, author.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                inlineLine.setSpan(ForegroundColorSpan(colors.textPrimary), 0, author.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                inlineLine.append(' ')

                TeamStoryRules.parseMentions(comment.text, team.members, viewerId).forEach { seg ->
                    val start = inlineLine.length
                    inlineLine.append(seg.text)
                    if (seg.isMention && seg.isActive) {
                        inlineLine.setSpan(ForegroundColorSpan(colors.scopeActive), start, inlineLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                        inlineLine.setSpan(StyleSpan(Typeface.BOLD), start, inlineLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                        if (seg.isYou) {
                            inlineLine.setSpan(BackgroundColorSpan(colors.focusBackground), start, inlineLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                        }
                    }
                }

                val whenStr =
                    if (comment.createdAt > 0L) {
                        teamText.compactAgo(TeamReadStatus.ago(nowSec - comment.createdAt))
                    } else {
                        ""
                    }
                val editedSuffix = if (comment.editedAt != null) " · ${context.getString(R.string.team_story_comment_edited)}" else ""
                val metaText = "$whenStr$editedSuffix".trim()
                if (metaText.isNotEmpty()) {
                    val metaStart = inlineLine.length
                    inlineLine.append("  ").append(metaText)
                    inlineLine.setSpan(ForegroundColorSpan(colors.textSecondary), metaStart, inlineLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    inlineLine.setSpan(RelativeSizeSpan(0.88f), metaStart, inlineLine.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                }

                bodyCol.addView(
                    TextView(context).apply {
                        text = inlineLine
                        textSize = 13f
                        setTextColor(colors.textPrimary)
                        setLineSpacing(0f, 1.15f)
                        textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                        textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                    },
                )

                row.addView(bodyCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))

                // Subtle overflow button for Edit / Delete so author + body stay tight on one baseline
                val canEdit = viewerId == comment.userId
                val canDelete = canEdit || team.isManagerOrOwner
                if (canEdit || canDelete) {
                    val moreBtn =
                        ImageView(context).apply {
                            setImageResource(R.drawable.ic_more_vertical)
                            imageTintList = ColorStateList.valueOf(colors.textSecondary)
                            alpha = 0.7f
                            setPadding(dp(4), dp(2), 0, dp(2))
                            applyBorderlessRipple(context)
                            isClickable = true
                            isFocusable = true
                            contentDescription = context.getString(R.string.team_story_comment_actions_description)
                            setOnClickListener { anchor ->
                                val menu = PopupMenu(context, anchor)
                                if (canEdit) menu.menu.add(Menu.NONE, MENU_COMMENT_EDIT, 0, R.string.team_story_note_edit)
                                if (canDelete) menu.menu.add(Menu.NONE, MENU_COMMENT_DELETE, 1, R.string.team_story_delete)
                                menu.setOnMenuItemClickListener { item ->
                                    when (item.itemId) {
                                        MENU_COMMENT_EDIT -> {
                                            showCommentDialog(context, story, team, comment, host)
                                            true
                                        }
                                        MENU_COMMENT_DELETE -> {
                                            confirmDeleteComment(context, story, comment.id, host)
                                            true
                                        }
                                        else -> false
                                    }
                                }
                                menu.show()
                            }
                        }
                    row.addView(
                        moreBtn,
                        LinearLayout.LayoutParams(dp(22), dp(22)).apply { marginStart = dp(4) },
                    )
                }

                stream.addView(row)
            }

            // Minimal underline-style comment entry row (zero rounded card box)
            val replyLabel =
                if (!folderLabel.isNullOrBlank()) {
                    context.getString(R.string.team_story_comment_reply_for_folder, folderLabel)
                } else {
                    context.getString(R.string.team_story_comment_reply)
                }
            stream.addView(
                TextView(context).apply {
                    text = replyLabel
                    textSize = 12.5f
                    setTextColor(colors.textSecondary)
                    applySelectableRipple(context)
                    isClickable = true
                    isFocusable = true
                    setPadding(0, dp(7), 0, dp(6))
                    textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                    textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                    layoutParams =
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                            topMargin = dp(2)
                        }
                    setOnClickListener { showCommentDialog(context, story, team, null, host) }
                },
            )
            stream.addView(
                View(context).apply { setBackgroundColor(colors.cardBorder) },
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                    bottomMargin = dp(6)
                },
            )
            container.addView(stream)
        }

        addHairline(container, colors, dp)
    }

    // ===== UI helpers =====

    private const val MENU_COMMENT_EDIT = 1
    private const val MENU_COMMENT_DELETE = 2

    private fun quietAction(
        context: Context,
        label: String,
        color: Int,
        bold: Boolean,
        dp: (Int) -> Int,
        onClick: () -> Unit,
    ): TextView =
        TextView(context).apply {
            text = label
            textSize = 12.5f
            maxLines = 1
            if (bold) setTypeface(typeface, Typeface.BOLD)
            setTextColor(color)
            setPadding(0, dp(4), 0, dp(4))
            applyBorderlessRipple(context)
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }

    private fun outlinedButton(
        context: Context,
        label: String,
        textColor: Int,
        borderColor: Int,
        dp: (Int) -> Int,
        onClick: () -> Unit,
    ): TextView =
        TextView(context).apply {
            text = label
            textSize = 12f
            maxLines = 1
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(textColor)
            background =
                GradientDrawable().apply {
                    setColor(Color.TRANSPARENT)
                    setStroke(dp(1), borderColor)
                    cornerRadius = dp(4).toFloat()
                }
            setPadding(dp(10), dp(4), dp(10), dp(4))
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }

    private fun avatarView(
        context: Context,
        username: String,
        photoUrl: String?,
        sizeDp: Int,
        dark: Boolean,
        iconLoader: ImageLoader?,
        dp: (Int) -> Int,
    ): ShapeableImageView {
        val sizePx = dp(sizeDp)
        return ShapeableImageView(context).apply {
            shapeAppearanceModel = ShapeAppearanceModel.builder().setAllCornerSizes(sizePx / 2f).build()
            scaleType = ImageView.ScaleType.CENTER_CROP
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            setImageDrawable(TeamFaces.drawable(username, dark, sizePx))
            if (!photoUrl.isNullOrBlank() && iconLoader != null) {
                iconLoader.displayImage(photoUrl, this)
            }
        }
    }

    private fun addHairline(
        container: LinearLayout,
        colors: AiClassifierPalette.Colors,
        dp: (Int) -> Int,
    ) {
        container.addView(
            View(container.context).apply {
                setBackgroundColor(colors.hairline)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1))
            },
        )
    }

    private fun View.applyBorderlessRipple(context: Context) {
        val out = TypedValue()
        if (context.theme.resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, out, true) && out.resourceId != 0) {
            setBackgroundResource(out.resourceId)
        }
    }

    private fun View.applySelectableRipple(context: Context) {
        val out = TypedValue()
        if (context.theme.resolveAttribute(android.R.attr.selectableItemBackground, out, true) && out.resourceId != 0) {
            setBackgroundResource(out.resourceId)
        }
    }

    // ===== Dialogs =====

    private fun showReadByDialog(
        context: Context,
        readers: List<TeamReadStatus.Reader>,
        colors: AiClassifierPalette.Colors,
    ) {
        if (readers.isEmpty()) return
        val teamText = TeamText(context)
        val now = System.currentTimeMillis() / 1000L
        val sheet = TeamSheetViews(context, colors)
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(20), dp(12), dp(20), dp(8))
            }
        readers.forEachIndexed { idx, reader ->
            body.addView(
                sheet.text(teamText.readByEntry(reader, now), 14f, colors.textPrimary).apply {
                    if (idx > 0) setPadding(0, dp(6), 0, 0)
                },
            )
        }
        MaterialAlertDialogBuilder(context)
            .setTitle(R.string.team_read_by_label)
            .setView(ScrollView(context).apply { setBackgroundColor(colors.cardBackground); addView(body) })
            .setPositiveButton(android.R.string.ok, null)
            .show()
    }

    private fun showTranslateDialog(
        context: Context,
        story: Story,
        team: TeamState,
        host: Host,
    ) {
        val colors = host.colors
        val sheet = TeamSheetViews(context, colors)
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        var languages: List<TeamTranslationLanguage> = TeamSearchAIRules.DEFAULT_LANGUAGES
        var selectedCode = languages.firstOrNull()?.code ?: "es"
        var cachedTranslations: List<TeamStoryTranslation> = emptyList()
        var activeResult: TeamStoryTranslationRunResult? = null
        var loading = false
        var errorMessage: String? = null

        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(18), dp(12), dp(18), dp(10))
            }
        val scroll =
            ScrollView(context).apply {
                setBackgroundColor(colors.cardBackground)
                addView(body)
            }

        lateinit var rebuild: () -> Unit

        fun runTranslate(code: String) {
            selectedCode = code
            loading = true
            errorMessage = null
            rebuild()
            host.scope.launch {
                val ans =
                    host.teamApi.send(
                        TeamSearchAIRequests.runTranslation(
                            teamId = team.teamId,
                            storyHash = story.storyHash,
                            targetLanguage = code,
                            feedId = story.feedId?.toLongOrNull(),
                        ),
                    )
                loading = false
                val parsed = if (ans.ok) TeamStoryTranslationRunResult.from(ans.body) else null
                if (parsed != null) {
                    activeResult = parsed
                    if (cachedTranslations.none { it.targetLanguage == parsed.translation.targetLanguage }) {
                        cachedTranslations = listOf(parsed.translation) + cachedTranslations
                    }
                } else {
                    errorMessage = ans.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_story_translate_failed)
                }
                rebuild()
            }
        }

        rebuild = {
            body.removeAllViews()
            val langName = languages.firstOrNull { it.code == selectedCode }?.name ?: selectedCode
            val pickerRow =
                sheet.line(
                    sheet.fill(context.getString(R.string.team_search_ai_translate_language_label), 13f, colors.textSecondary, bold = true),
                    sheet.picker(langName, enabled = !loading) {
                        val labels = languages.map { it.name }.toTypedArray()
                        val checkedIdx = languages.indexOfFirst { it.code == selectedCode }.coerceAtLeast(0)
                        MaterialAlertDialogBuilder(context)
                            .setTitle(R.string.team_search_ai_translate_choose_language)
                            .setSingleChoiceItems(labels, checkedIdx) { dlg, which ->
                                dlg.dismiss()
                                runTranslate(languages[which].code)
                            }.setNegativeButton(android.R.string.cancel, null)
                            .show()
                    },
                )
            body.addView(pickerRow)

            if (cachedTranslations.isNotEmpty()) {
                body.addView(
                    sheet.text(context.getString(R.string.team_search_ai_translate_cached_heading), 12f, colors.textSecondary, bold = true).apply {
                        setPadding(0, dp(10), 0, dp(2))
                    },
                )
                sheet.chips(
                    body,
                    cachedTranslations.map { tr ->
                        TeamSheetViews.ChipItem(
                            label = tr.targetLanguageName.ifBlank { tr.targetLanguage },
                            checked = activeResult?.translation?.targetLanguage == tr.targetLanguage,
                            enabled = !loading,
                        ) { checked ->
                            if (checked) {
                                selectedCode = tr.targetLanguage
                                activeResult = TeamStoryTranslationRunResult(tr, cached = true)
                                errorMessage = null
                                rebuild()
                            }
                        }
                    },
                    dark = host.dark,
                    single = true,
                )
            }

            if (loading) {
                body.addView(
                    sheet.secondary(context.getString(R.string.team_search_ai_translate_translating)).apply {
                        setPadding(0, dp(10), 0, 0)
                    },
                )
            }
            errorMessage?.let { body.addView(sheet.error(it)) }

            activeResult?.let { res ->
                val tr = res.translation
                body.addView(
                    View(context).apply { setBackgroundColor(colors.hairline) },
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                        topMargin = dp(10)
                        bottomMargin = dp(8)
                    },
                )
                val badge =
                    context.getString(
                        if (res.cached) R.string.team_search_ai_translate_cached_badge else R.string.team_search_ai_translate_fresh_badge,
                    )
                val meta =
                    listOfNotNull(
                        badge,
                        tr.sourceLanguage.takeIf { it.isNotBlank() }?.let { context.getString(R.string.team_search_ai_translate_meta_source, it) },
                        tr.translatedBy?.takeIf { it.isNotBlank() }?.let { context.getString(R.string.team_search_ai_translate_meta_by, it) },
                    ).joinToString(" · ")
                body.addView(sheet.secondary(meta))
                if (tr.translatedTitle.isNotBlank()) {
                    body.addView(
                        sheet.text(tr.translatedTitle, 15f, colors.textPrimary, bold = true).apply {
                            setPadding(0, dp(6), 0, dp(4))
                        },
                    )
                }
                if (tr.translatedHtml.isNotBlank()) {
                    body.addView(
                        sheet.text(
                            HtmlCompat.fromHtml(tr.translatedHtml, HtmlCompat.FROM_HTML_MODE_COMPACT),
                            13.5f,
                            colors.textPrimary,
                        ),
                    )
                }
            }
        }

        rebuild()
        val dialog =
            MaterialAlertDialogBuilder(context)
                .setTitle(R.string.team_story_translate_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_search_ai_translate_button, null)
                .setNegativeButton(android.R.string.cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.setOnClickListener {
                if (!loading) runTranslate(selectedCode)
            }
        }
        dialog.show()

        host.scope.launch {
            val ans = host.teamApi.send(TeamSearchAIRequests.listTranslations(team.teamId, story.storyHash))
            val listed = if (ans.ok) TeamStoryTranslationListPayload.from(ans.body) else null
            if (listed != null && dialog.isShowing) {
                languages = listed.languages
                cachedTranslations = listed.translations
                if (cachedTranslations.isNotEmpty() && activeResult == null) {
                    val first = cachedTranslations.first()
                    selectedCode = first.targetLanguage
                    activeResult = TeamStoryTranslationRunResult(first, cached = true)
                }
                rebuild()
            }
        }
    }

    private fun showStatusDialog(
        context: Context,
        story: Story,
        state: TeamStoryState,
        host: Host,
    ) {
        val strings = TeamStoryStrings.from(context)
        val items =
            TeamStoryRules.STATUSES.map { status ->
                "${TeamStoryRules.statusLabel(status, strings)} — ${TeamStoryRules.statusHint(status, strings)}"
            }.toTypedArray()
        val checked = TeamStoryRules.STATUSES.indexOf(state.status ?: "new").coerceAtLeast(0)
        AlertDialog
            .Builder(context)
            .setTitle(R.string.team_story_status)
            .setSingleChoiceItems(items, checked) { dialog, which ->
                dialog.dismiss()
                val chosen = TeamStoryRules.STATUSES[which]
                sendStoryAction(story, "/team/stories/status", listOf("story_hash" to story.storyHash, "status" to chosen), host)
            }.setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    private fun showPickerDialog(
        context: Context,
        story: Story,
        team: TeamState,
        handed: Boolean,
        host: Host,
    ) {
        val state = TeamStoryState.fromJsonString(story.teamStoryJson) ?: TeamStoryState()
        val isPrivate = !team.isTeamSite(story.feedId)
        val candidates = team.siteViewers(story.feedId, isPrivate || state.privateStory)
        if (candidates.isEmpty()) return

        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val root =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(18), dp(12), dp(18), dp(8))
            }
        if (isPrivate) {
            root.addView(
                TextView(context).apply {
                    text = context.getString(R.string.team_story_private_hint)
                    textSize = 12f
                    setTextColor(host.colors.textSecondary)
                    setPadding(0, 0, 0, dp(8))
                },
            )
        }
        var selectedUserId: Long? =
            if (!handed) state.assignee?.takeIf { id -> candidates.any { it.userId == id } } else null
        var selectedDue: String? = if (!handed) state.due else null
        var dialog: AlertDialog? = null

        fun updatePositiveButton() {
            dialog?.getButton(AlertDialog.BUTTON_POSITIVE)?.isEnabled = selectedUserId != null
        }

        val memberGroup = ChipGroup(context).apply { isSingleSelection = true }
        candidates.forEach { member ->
            val chip =
                Chip(context).apply {
                    text = member.username
                    isCheckable = true
                    isChecked = member.userId == selectedUserId
                    setOnCheckedChangeListener { _, isChecked ->
                        if (isChecked) {
                            selectedUserId = member.userId
                        } else if (selectedUserId == member.userId) {
                            selectedUserId = null
                        }
                        updatePositiveButton()
                    }
                }
            memberGroup.addView(chip)
        }
        root.addView(memberGroup)

        if (!handed) {
            val dueGroup =
                ChipGroup(context).apply {
                    isSingleSelection = true
                    setPadding(0, dp(8), 0, dp(4))
                }
            val today = LocalDate.now()
            val options =
                listOf(
                    context.getString(R.string.team_story_due_today) to today.toString(),
                    context.getString(R.string.team_story_due_tomorrow) to today.plusDays(1).toString(),
                    context.getString(R.string.team_story_due_next_week) to today.plusDays(7).toString(),
                    context.getString(R.string.team_story_due_clear) to null,
                )
            options.forEach { (label, ymd) ->
                dueGroup.addView(
                    Chip(context).apply {
                        text = label
                        isCheckable = true
                        isChecked = ymd == selectedDue
                        setOnCheckedChangeListener { _, isChecked ->
                            if (isChecked) {
                                selectedDue = ymd
                            } else if (selectedDue == ymd) {
                                selectedDue = null
                            }
                        }
                    },
                )
            }
            root.addView(dueGroup)
        }

        val noteInput =
            EditText(context).apply {
                hint = context.getString(R.string.team_story_note_optional)
                if (!handed && !state.note.isNullOrEmpty()) setText(state.note)
            }
        root.addView(noteInput)

        val builder =
            AlertDialog
                .Builder(context)
                .setTitle(if (handed) R.string.team_story_send else R.string.team_story_assign)
                .setView(ScrollView(context).apply { addView(root) })
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(if (handed) R.string.team_story_post else R.string.team_story_assign) { _, _ ->
                    val uid = selectedUserId ?: return@setPositiveButton
                    val params = mutableListOf("story_hash" to story.storyHash, "user_id" to uid.toString())
                    selectedDue?.takeIf { !handed && it.isNotEmpty() }?.let { params += "due" to it }
                    noteInput.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }?.let { params += "note" to it }
                    if (handed) params += "handed" to "1"
                    sendStoryAction(story, "/team/stories/assign", params, host)
                }
        if (!handed && state.assignee != null) {
            builder.setNeutralButton(R.string.team_story_clear_assignment) { _, _ ->
                sendStoryAction(story, "/team/stories/unassign", listOf("story_hash" to story.storyHash), host)
            }
        }
        dialog = builder.create()
        dialog.setOnShowListener { updatePositiveButton() }
        dialog.show()
    }

    /** Q3: Quick picks + categorized Unicode emoji grid + custom single-emoji input. */
    private fun showEmojiPickerDialog(
        context: Context,
        story: Story,
        host: Host,
    ) {
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val root =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(16), dp(12), dp(16), dp(12))
            }
        var dialog: AlertDialog? = null

        fun choose(emoji: String) {
            dialog?.dismiss()
            val existing = TeamStoryState.fromJsonString(story.teamStoryJson)?.reactions?.get(emoji).orEmpty()
            val mine = host.viewerId != null && host.viewerId in existing
            sendStoryAction(
                story,
                "/team/stories/react",
                listOf("story_hash" to story.storyHash, "reaction" to emoji, "on" to if (mine) "0" else "1"),
                host,
            )
        }

        val customRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
        val customInput =
            EditText(context).apply {
                hint = context.getString(R.string.team_story_react_custom_hint)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val useBtn =
            TextView(context).apply {
                text = context.getString(R.string.team_story_react_use)
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(host.colors.scopeActive)
                setPadding(dp(12), dp(8), dp(8), dp(8))
                setOnClickListener {
                    val trimmed = customInput.text?.toString()?.trim().orEmpty()
                    if (trimmed.isNotEmpty()) choose(trimmed)
                }
            }
        customRow.addView(customInput)
        customRow.addView(useBtn)
        root.addView(customRow)

        TeamStoryRules.EMOJI_GROUPS.forEach { group ->
            root.addView(
                TextView(context).apply {
                    text = context.getString(group.labelRes)
                    textSize = 12f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(host.colors.textSecondary)
                    setPadding(0, dp(10), 0, dp(4))
                },
            )
            val chips = ChipGroup(context).apply { chipSpacingHorizontal = dp(4) }
            group.emojis.forEach { emoji ->
                chips.addView(
                    Chip(context).apply {
                        text = emoji
                        textSize = 18f
                        setEnsureMinTouchTargetSize(false)
                        setOnClickListener { choose(emoji) }
                    },
                )
            }
            root.addView(chips)
        }

        dialog =
            AlertDialog
                .Builder(context)
                .setTitle(R.string.team_story_react)
                .setView(ScrollView(context).apply { addView(root) })
                .setNegativeButton(android.R.string.cancel, null)
                .show()
    }

    private fun showAcksDialog(
        context: Context,
        state: TeamStoryState,
        team: TeamState,
        viewerId: Long?,
        viewerIds: List<Long>,
    ) {
        val former = TeamStateStore.formerReaders()
        val strings = TeamStoryStrings.from(context)
        val info = TeamStoryRules.mustReadInfo(state, team.members, viewerId, former, viewerIds, strings) ?: return
        val lines = mutableListOf<String>()
        lines += info.countWords
        state.mustRead?.acks?.forEach { ack ->
            lines += "✓ ${TeamStoryRules.personName(ack.userId, team.members, viewerId, former, capitalize = true, strings = strings)}"
        }
        if (info.waitingIds.isNotEmpty()) {
            lines += ""
            lines += context.getString(R.string.team_story_acks_waiting) + ":"
            info.waitingIds.forEach { uid ->
                lines += "• ${TeamStoryRules.personName(uid, team.members, viewerId, former, capitalize = true, strings = strings)}"
            }
        }
        AlertDialog
            .Builder(context)
            .setTitle(R.string.team_story_must_read)
            .setMessage(lines.joinToString("\n"))
            .setPositiveButton(android.R.string.ok, null)
            .show()
    }

    private fun showCommentDialog(
        context: Context,
        story: Story,
        team: TeamState,
        editing: TeamStoryComment?,
        host: Host,
    ) {
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val state = TeamStoryState.fromJsonString(story.teamStoryJson)
        val offered = team.siteViewers(story.feedId, state?.privateStory == true)
        val root =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(16), dp(12), dp(16), dp(8))
            }
        val input =
            EditText(context).apply {
                hint = context.getString(R.string.team_story_comment_mention_hint)
                minLines = 3
                if (editing != null) setText(editing.text)
            }
        val suggestionRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        val suggestionScroll = HorizontalScrollView(context).apply { addView(suggestionRow) }

        fun refreshSuggestions(s: String) {
            suggestionRow.removeAllViews()
            val q = TeamStoryRules.activeMentionQuery(s, input.selectionEnd.coerceAtLeast(0)) ?: return
            val needle = q.query.lowercase()
            offered.filter { needle.isEmpty() || it.username.lowercase().contains(needle) }.forEach { member ->
                suggestionRow.addView(
                    Chip(context).apply {
                        text = "@${member.username}"
                        setOnClickListener {
                            val current = input.text?.toString().orEmpty()
                            val prefix = current.substring(0, q.start.coerceIn(0, current.length))
                            val suffix = current.substring(q.end.coerceIn(0, current.length))
                            val replaced = "$prefix@${member.username} $suffix"
                            input.setText(replaced)
                            input.setSelection((prefix.length + member.username.length + 2).coerceAtMost(replaced.length))
                        }
                    },
                )
            }
        }
        input.addTextChangedListener(
            object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit

                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit

                override fun afterTextChanged(s: Editable?) = refreshSuggestions(s?.toString().orEmpty())
            },
        )
        root.addView(input)
        root.addView(suggestionScroll)

        AlertDialog
            .Builder(context)
            .setTitle(if (editing == null) R.string.team_story_comment_add else R.string.team_story_note_edit)
            .setView(root)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.team_story_post) { _, _ ->
                val text = input.text?.toString()?.trim().orEmpty()
                if (text.isEmpty()) return@setPositiveButton
                val mentions = TeamStoryRules.extractMentionIds(text, offered, host.viewerId)
                val params = mutableListOf("story_hash" to story.storyHash, "text" to text)
                mentions.forEach { uid -> params += "mentions[]" to uid.toString() }
                if (editing != null) {
                    params += "comment_id" to editing.id
                    sendCommentAction(story, "/team/stories/comment/edit", params, host)
                } else {
                    sendCommentAction(story, "/team/stories/comment", params, host)
                }
            }.show()
    }

    private fun confirmDeleteComment(
        context: Context,
        story: Story,
        commentId: String,
        host: Host,
    ) {
        AlertDialog
            .Builder(context)
            .setTitle(R.string.team_story_comment_delete_title)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.team_story_delete) { _, _ ->
                sendCommentAction(
                    story,
                    "/team/stories/comment/delete",
                    listOf("story_hash" to story.storyHash, "comment_id" to commentId),
                    host,
                )
            }.show()
    }

    private fun showNoteDialog(
        context: Context,
        story: Story,
        host: Host,
    ) {
        val input =
            EditText(context).apply {
                hint = context.getString(R.string.team_story_note_title)
                minLines = 3
                if (!story.userNotes.isNullOrEmpty()) {
                    setText(story.userNotes)
                    setSelection(story.userNotes.length)
                }
            }
        AlertDialog
            .Builder(context)
            .setTitle(R.string.team_story_note_title)
            .setView(input)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.team_story_post) { _, _ ->
                val note = input.text?.toString()?.trim().orEmpty()
                host.scope.launch {
                    val req =
                        TeamStoryRules.saveNoteRequest(
                            storyHash = story.storyHash,
                            feedId = story.feedId,
                            note = note,
                            userTags = story.userTags,
                            highlights = story.highlights,
                        )
                    val ans = host.teamApi.send(req)
                    if (ans.ok) {
                        val by = ans.body?.get("team_notes_by")?.takeIf { it.isJsonPrimitive }?.asString ?: host.viewerUsername
                        (ans.body?.get("team_saved") as? JsonObject)?.let {
                            TeamStateStore.updateSavedSummary(TeamSavedSummary.fromJson(it))
                        }
                        host.dbHelper.updateStoryUserNotes(story.storyHash, note, by, true)
                        host.onStoryStateUpdated(story.teamStoryJson, notes = note, notesBy = by, starred = true)
                    }
                }
            }.show()
    }

    // ===== API wiring =====

    private fun applyIncomingTeamStory(
        story: Story,
        incomingTeamStoryJson: String?,
        commentJson: String? = null,
        host: Host,
        starred: Boolean? = null,
    ) {
        val merged =
            host.dbHelper.mergeStoryTeamStory(story.storyHash, incomingTeamStoryJson, commentJson)
                ?: TeamStoryRules.mergeTeamStoryJson(story.teamStoryJson, incomingTeamStoryJson, commentJson)
                ?: return
        host.onStoryStateUpdated(merged, starred = starred)
    }

    private fun sendStoryAction(
        story: Story,
        path: String,
        params: List<Pair<String, String>>,
        host: Host,
    ) {
        host.scope.launch {
            val ans = host.teamApi.send(TeamRequests.Request(path, params, post = true))
            val ts = ans.body?.get("team_story")?.takeIf { it.isJsonObject }?.toString()
            if (ts != null) {
                applyIncomingTeamStory(story, ts, host = host)
            }
        }
    }

    private fun sendCommentAction(
        story: Story,
        path: String,
        params: List<Pair<String, String>>,
        host: Host,
    ) {
        host.scope.launch {
            val ans = host.teamApi.send(TeamRequests.Request(path, params, post = true))
            val ts = ans.body?.get("team_story")?.takeIf { it.isJsonObject }?.toString()
            val comment = ans.body?.get("comment")?.takeIf { it.isJsonObject }?.toString()
            if (ts == null && comment == null) return@launch
            applyIncomingTeamStory(story, ts, commentJson = comment, host = host)
        }
    }

    private fun loadAllComments(
        story: Story,
        host: Host,
    ) {
        host.scope.launch {
            val existingState = TeamStoryState.fromJsonString(story.teamStoryJson)
            val req = TeamStoryRules.earlierCommentsRequest(story.storyHash, existingState)
            val ans = host.teamApi.send(req)
            val arr = (ans.body?.get("comment_thread") as? JsonArray) ?: (ans.body?.get("comments") as? JsonArray) ?: return@launch
            val hasMore = ans.body?.get("comment_thread_more")?.takeIf { it.isJsonPrimitive }?.asBoolean == true
            (ans.body?.get("team_former_readers") as? JsonObject)?.let { formerObj ->
                val map =
                    formerObj.entrySet().mapNotNull { (k, v) ->
                        val name = v.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                        if (name != null) k to name else null
                    }.toMap()
                TeamStateStore.addFormerReaders(map)
            }
            val updated = TeamStoryRules.prependCommentsIntoJson(story.teamStoryJson, arr, hasMore)
            host.dbHelper.updateStoryTeamStory(story.storyHash, updated)
            host.onStoryStateUpdated(updated)
        }
    }

    private fun addToTeamBoard(
        context: Context,
        story: Story,
        host: Host,
    ) {
        host.scope.launch {
            val ans = host.teamApi.send(TeamRequests.Request("/team/board/add", listOf("story_hash" to story.storyHash), post = true))
            (ans.body?.get("team_saved") as? JsonObject)?.let {
                TeamStateStore.updateSavedSummary(TeamSavedSummary.fromJson(it))
            }
            val ts = ans.body?.get("team_story")?.takeIf { it.isJsonObject }?.toString()
            if (ts != null) {
                applyIncomingTeamStory(story, ts, host = host, starred = true)
            }
            Toast.makeText(context, ans.message ?: context.getString(R.string.team_board_added), Toast.LENGTH_SHORT).show()
        }
    }
}
