package com.newsblur.team

import android.app.AlertDialog
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextWatcher
import android.text.format.DateUtils
import android.text.style.BackgroundColorSpan
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.AiClassifierPalette
import com.newsblur.domain.Story
import com.newsblur.util.UIUtils
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * TeamStoryViews.kt renders the Reading together (Step 17 A1–A3) controls inside an open story
 * (ReadingItemFragment.kt): team bar (Claim/Release/Take over, Status, Assign/Send, Must read, Reactions + custom
 * Unicode emoji picker Q3), Must-read bar line with explicit "Got it" (Q4), Assignment/Sent bar line with Done/Reopen,
 * shared team note naming team_notes_by (Q8), and the inline team comment thread right under the team bar, above the
 * story body (Sam's prototype override) with @mention autocomplete, Earlier comments, Edit, and Delete. Uses
 * AiClassifierPalette.Colors so light, sepia (Sapia), dark, and black themes all render coherently.
 */
object TeamStoryViews {
    interface Host {
        val scope: CoroutineScope
        val teamApi: TeamApi
        val dbHelper: BlurDatabaseHelper
        val viewerId: Long?
        val viewerUsername: String?
        val colors: AiClassifierPalette.Colors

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
        val summary =
            TeamStoryRules.rowSummary(
                state = state,
                members = team.members,
                viewerId = viewerId,
                formerNames = TeamStateStore.formerReaders(),
            ) ?: return null

        val sb = SpannableStringBuilder()
        fun toneColor(tone: TeamStoryRules.WordTone): Int =
            when (tone) {
                TeamStoryRules.WordTone.MUST, TeamStoryRules.WordTone.OVERDUE -> colors.pausedText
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

    /** Renders the open story's team area right under the header and above the story body. */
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
        container.background =
            GradientDrawable().apply {
                setColor(colors.billingBackground)
                setStroke(dp(1), colors.billingBorder)
                cornerRadius = dp(10).toFloat()
            }
        container.setPadding(dp(12), dp(10), dp(12), dp(10))

        // Private story (Q10): offer Send to a teammate & Add to team board when not yet carrying team state.
        if (!isTeamSite && parsedState == null) {
            val row = ChipGroup(context).apply { chipSpacingHorizontal = dp(6) }
            row.addView(pillChip(context, context.getString(R.string.team_story_send), false, false, colors) {
                showPickerDialog(context, story, team, handed = true, host = host)
            })
            row.addView(pillChip(context, context.getString(R.string.team_board_add), false, false, colors) {
                addToTeamBoard(context, story, host)
            })
            container.addView(row)
            return
        }

        val state = parsedState ?: TeamStoryState()
        val viewerId = host.viewerId
        val former = TeamStateStore.formerReaders()

        // 1. Primary team bar
        val bar =
            ChipGroup(context).apply {
                chipSpacingHorizontal = dp(6)
                chipSpacingVertical = dp(4)
            }

        // Claim / Release / Take over
        when {
            state.claimedBy == null -> {
                bar.addView(pillChip(context, context.getString(R.string.team_story_claim), false, false, colors) {
                    sendStoryAction(story, "/team/stories/claim", listOf("story_hash" to story.storyHash), host)
                })
            }
            viewerId != null && state.claimedBy == viewerId -> {
                bar.addView(pillChip(context, context.getString(R.string.team_story_release), true, false, colors) {
                    sendStoryAction(story, "/team/stories/release", listOf("story_hash" to story.storyHash), host)
                })
            }
            else -> {
                val claimer = TeamStoryRules.personName(state.claimedBy, team.members, viewerId, former)
                val label = "$claimer · ${context.getString(R.string.team_story_take_over)}"
                bar.addView(pillChip(context, label, true, false, colors) {
                    AlertDialog
                        .Builder(context)
                        .setTitle(R.string.team_story_take_over_title)
                        .setMessage(context.getString(R.string.team_story_take_over_body, claimer))
                        .setNegativeButton(android.R.string.cancel, null)
                        .setPositiveButton(R.string.team_story_take_over) { _, _ ->
                            sendStoryAction(story, "/team/stories/claim", listOf("story_hash" to story.storyHash, "take" to "1"), host)
                        }.show()
                })
            }
        }

        // Status
        val statusActive = !state.status.isNullOrEmpty() && state.status != "new"
        val statusLabel = if (statusActive) TeamStoryRules.statusLabel(state.status) else context.getString(R.string.team_story_status)
        bar.addView(pillChip(context, statusLabel, statusActive, false, colors) {
            showStatusDialog(context, story, state, host)
        })

        // Assign
        val assign = TeamStoryRules.assignmentWords(state, team.members, viewerId, former)
        bar.addView(pillChip(context, assign?.short ?: context.getString(R.string.team_story_assign), assign != null, false, colors) {
            showPickerDialog(context, story, team, handed = false, host = host)
        })

        // Must read (managers/owners)
        if (team.isManagerOrOwner) {
            val on = state.mustRead != null
            val mrLabel = context.getString(if (on) R.string.team_story_must_read_on else R.string.team_story_must_read)
            bar.addView(pillChip(context, mrLabel, on, on, colors) {
                sendStoryAction(
                    story,
                    "/team/stories/must_read",
                    listOf("story_hash" to story.storyHash, "on" to if (on) "0" else "1"),
                    host,
                )
            })
        }

        // Reactions + "+" picker (Q3)
        TeamStoryRules.sortedReactions(state).forEach { entry ->
            val mine = viewerId != null && viewerId in entry.userIds
            bar.addView(pillChip(context, "${entry.emoji} ${entry.userIds.size}", mine, false, colors) {
                sendStoryAction(
                    story,
                    "/team/stories/react",
                    listOf("story_hash" to story.storyHash, "reaction" to entry.emoji, "on" to if (mine) "0" else "1"),
                    host,
                )
            })
        }
        bar.addView(pillChip(context, "+", false, false, colors) {
            showEmojiPickerDialog(context, story, host)
        })
        container.addView(bar)

        // 2. Must-read bar line (Q4: explicit "Got it")
        val viewerIds = team.siteViewers(story.feedId, state.privateStory).map { it.userId }
        TeamStoryRules.mustReadInfo(state, team.members, viewerId, former, viewerIds)?.let { mr ->
            addDivider(container, colors, dp)
            val line =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
            val label =
                TextView(context).apply {
                    text = "${context.getString(R.string.team_story_must_read_from, mr.byName)} · ${mr.countWords}"
                    textSize = 12f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(colors.pausedText)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    setOnClickListener { showAcksDialog(context, state, team, viewerId, viewerIds) }
                }
            line.addView(label)
            if (!mr.acked) {
                line.addView(actionPill(context, context.getString(R.string.team_must_read_got_it), colors.pausedText, 0xFFFFFFFF.toInt(), dp) {
                    sendStoryAction(story, "/team/stories/acknowledge", listOf("story_hash" to story.storyHash), host)
                })
            } else {
                line.addView(
                    TextView(context).apply {
                        text = context.getString(R.string.team_must_read_you_got_it)
                        textSize = 11f
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(colors.matchText)
                    },
                )
            }
            container.addView(line)
        }

        // 3. Assignment / Sent bar line
        if (assign != null) {
            addDivider(container, colors, dp)
            val line =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
            val detail = buildString {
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
                line.addView(actionPill(context, toggleText, colors.scopeActive, 0xFFFFFFFF.toInt(), dp) {
                    sendStoryAction(
                        story,
                        "/team/stories/assignment_done",
                        listOf("story_hash" to story.storyHash, "done" to if (isDone) "0" else "1"),
                        host,
                    )
                })
            }
            container.addView(line)
        }

        // 4. Shared team note (Q8)
        val notesBy = story.teamNotesBy?.trim().orEmpty()
        if (story.starred || notesBy.isNotEmpty()) {
            addDivider(container, colors, dp)
            val noteRow =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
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
                TextView(context).apply {
                    text = context.getString(R.string.team_story_note_edit)
                    textSize = 12f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(colors.scopeActive)
                    setPadding(dp(8), dp(2), dp(2), dp(2))
                    setOnClickListener { showNoteDialog(context, story, host) }
                },
            )
            container.addView(noteRow)
        }

        // 5. Inline team comment thread right under the team bar, above the story body (Sam's prototype override)
        addDivider(container, colors, dp)
        if (state.commentThreadMore) {
            container.addView(
                TextView(context).apply {
                    text = context.getString(R.string.team_story_comment_earlier)
                    textSize = 12f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(colors.scopeActive)
                    setPadding(0, dp(2), 0, dp(6))
                    setOnClickListener { loadAllComments(story, host) }
                },
            )
        }

        val nowMs = System.currentTimeMillis()
        state.commentThread.forEach { comment ->
            if (comment.removed) {
                container.addView(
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
            val block =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(0, dp(4), 0, dp(4))
                }
            val author = TeamStoryRules.personName(comment.userId, team.members, viewerId, former, capitalize = true)
            val whenStr =
                if (comment.createdAt > 0L) {
                    DateUtils.getRelativeTimeSpanString(comment.createdAt * 1000L, nowMs, DateUtils.MINUTE_IN_MILLIS).toString()
                } else {
                    ""
                }
            val editedSuffix = if (comment.editedAt != null) " · ${context.getString(R.string.team_story_comment_edited)}" else ""

            val metaRow =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
            metaRow.addView(
                TextView(context).apply {
                    text = "$author  $whenStr$editedSuffix".trim()
                    textSize = 11f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(colors.textSecondary)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                },
            )
            val canEdit = viewerId == comment.userId
            val canDelete = canEdit || team.isManagerOrOwner
            if (canEdit) {
                metaRow.addView(
                    TextView(context).apply {
                        text = context.getString(R.string.team_story_note_edit)
                        textSize = 11f
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(colors.scopeActive)
                        setPadding(dp(8), 0, dp(4), 0)
                        setOnClickListener { showCommentDialog(context, story, team, comment, host) }
                    },
                )
            }
            if (canDelete) {
                metaRow.addView(
                    TextView(context).apply {
                        text = context.getString(R.string.team_story_delete)
                        textSize = 11f
                        setTypeface(typeface, Typeface.BOLD)
                        setTextColor(colors.pausedText)
                        setPadding(dp(6), 0, 0, 0)
                        setOnClickListener { confirmDeleteComment(context, story, comment.id, host) }
                    },
                )
            }
            block.addView(metaRow)

            if (!comment.highlight.isNullOrEmpty()) {
                block.addView(
                    TextView(context).apply {
                        text = "“${comment.highlight}”"
                        textSize = 12f
                        setTextColor(colors.textSecondary)
                        setBackgroundColor(colors.warningBackground)
                        setPadding(dp(8), dp(4), dp(8), dp(4))
                    },
                )
            }

            val styledBody = SpannableStringBuilder()
            TeamStoryRules.parseMentions(comment.text, team.members, viewerId).forEach { seg ->
                val start = styledBody.length
                styledBody.append(seg.text)
                if (seg.isMention && seg.isActive) {
                    styledBody.setSpan(ForegroundColorSpan(colors.scopeActive), start, styledBody.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    styledBody.setSpan(StyleSpan(Typeface.BOLD), start, styledBody.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    if (seg.isYou) {
                        styledBody.setSpan(BackgroundColorSpan(colors.focusBackground), start, styledBody.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    }
                }
            }
            block.addView(
                TextView(context).apply {
                    text = styledBody
                    textSize = 13f
                    setTextColor(colors.textPrimary)
                    setPadding(0, dp(2), 0, 0)
                },
            )
            container.addView(block)
        }

        // Compose button
        val composeLabel =
            context.getString(
                if (state.comments > 0) R.string.team_story_comment_reply else R.string.team_story_comment_add,
            )
        container.addView(
            TextView(context).apply {
                text = composeLabel
                textSize = 12f
                setTextColor(colors.textSecondary)
                background =
                    GradientDrawable().apply {
                        setColor(colors.cardBackground)
                        setStroke(dp(1), colors.cardBorder)
                        cornerRadius = dp(8).toFloat()
                    }
                setPadding(dp(10), dp(8), dp(10), dp(8))
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(6)
                    }
                setOnClickListener { showCommentDialog(context, story, team, null, host) }
            },
        )
    }

    // ===== UI helpers =====

    private fun pillChip(
        context: Context,
        label: String,
        active: Boolean,
        must: Boolean,
        colors: AiClassifierPalette.Colors,
        onClick: () -> Unit,
    ): Chip =
        Chip(context).apply {
            text = label
            textSize = 12f
            isCheckable = false
            setEnsureMinTouchTargetSize(false)
            chipMinHeight = UIUtils.dp2px(context, 28).toFloat()
            chipBackgroundColor =
                ColorStateList.valueOf(
                    when {
                        must -> colors.pausedBackground
                        active -> colors.focusBackground
                        else -> colors.cardBackground
                    },
                )
            chipStrokeColor =
                ColorStateList.valueOf(
                    when {
                        must -> colors.pausedBorder
                        active -> colors.scopeActive
                        else -> colors.cardBorder
                    },
                )
            chipStrokeWidth = UIUtils.dp2px(context, 1).toFloat()
            setTextColor(
                when {
                    must -> colors.pausedText
                    else -> colors.scopeActive
                },
            )
            setOnClickListener { onClick() }
        }

    private fun actionPill(
        context: Context,
        label: String,
        bgColor: Int,
        fgColor: Int,
        dp: (Int) -> Int,
        onClick: () -> Unit,
    ): TextView =
        TextView(context).apply {
            text = label
            textSize = 11f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(fgColor)
            background =
                GradientDrawable().apply {
                    setColor(bgColor)
                    cornerRadius = dp(12).toFloat()
                }
            setPadding(dp(10), dp(4), dp(10), dp(4))
            setOnClickListener { onClick() }
        }

    private fun addDivider(
        container: LinearLayout,
        colors: AiClassifierPalette.Colors,
        dp: (Int) -> Int,
    ) {
        container.addView(
            View(container.context).apply {
                setBackgroundColor(colors.billingBorder)
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                        topMargin = dp(8)
                        bottomMargin = dp(6)
                    }
            },
        )
    }

    // ===== Dialogs =====

    private fun showStatusDialog(
        context: Context,
        story: Story,
        state: TeamStoryState,
        host: Host,
    ) {
        val items =
            TeamStoryRules.STATUSES.map { status ->
                "${TeamStoryRules.statusLabel(status)} — ${TeamStoryRules.statusHint(status)}"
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
        var selectedUserId: Long? = if (!handed) state.assignee else null
        var selectedDue: String? = if (!handed) state.due else null

        val memberGroup = ChipGroup(context).apply { isSingleSelection = true }
        candidates.forEach { member ->
            val chip =
                Chip(context).apply {
                    text = member.username
                    isCheckable = true
                    isChecked = member.userId == selectedUserId
                    setOnClickListener { selectedUserId = member.userId }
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
                        setOnClickListener { selectedDue = ymd }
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
                    val uid = selectedUserId ?: candidates.first().userId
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
        builder.show()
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
                    text = group.label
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
        val info = TeamStoryRules.mustReadInfo(state, team.members, viewerId, former, viewerIds) ?: return
        val lines = mutableListOf<String>()
        lines += info.countWords
        state.mustRead?.acks?.forEach { ack ->
            lines += "✓ ${TeamStoryRules.personName(ack.userId, team.members, viewerId, former, capitalize = true)}"
        }
        if (info.waitingIds.isNotEmpty()) {
            lines += ""
            lines += context.getString(R.string.team_story_acks_waiting) + ":"
            info.waitingIds.forEach { uid ->
                lines += "• ${TeamStoryRules.personName(uid, team.members, viewerId, former, capitalize = true)}"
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
                        TeamRequests.Request(
                            path = "/reader/mark_story_as_starred",
                            params =
                                listOf(
                                    "story_id" to story.storyHash,
                                    "feed_id" to story.feedId.orEmpty(),
                                    "user_notes" to note,
                                ),
                            post = true,
                        )
                    val ans = host.teamApi.send(req)
                    if (ans.ok) {
                        val by = ans.body?.get("team_notes_by")?.takeIf { it.isJsonPrimitive }?.asString ?: host.viewerUsername
                        (ans.body?.get("team_saved") as? JsonObject)?.let {
                            TeamStateStore.updateSavedSummary(TeamSavedSummary.fromJson(it))
                        }
                        host.onStoryStateUpdated(story.teamStoryJson, notes = note, notesBy = by, starred = true)
                    }
                }
            }.show()
    }

    // ===== API wiring =====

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
                host.dbHelper.updateStoryTeamStory(story.storyHash, ts)
                host.onStoryStateUpdated(ts)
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
            val updated =
                ts ?: ans.body?.get("comment")?.takeIf { it.isJsonObject }?.toString()?.let {
                    TeamStoryRules.mergeCommentIntoJson(story.teamStoryJson, it)
                } ?: return@launch
            host.dbHelper.updateStoryTeamStory(story.storyHash, updated)
            host.onStoryStateUpdated(updated)
        }
    }

    private fun loadAllComments(
        story: Story,
        host: Host,
    ) {
        host.scope.launch {
            val ans = host.teamApi.send(TeamRequests.Request("/team/stories/comments", listOf("story_hash" to story.storyHash), post = false))
            val arr = (ans.body?.get("comment_thread") as? JsonArray) ?: (ans.body?.get("comments") as? JsonArray) ?: return@launch
            val hasMore = ans.body?.get("comment_thread_more")?.takeIf { it.isJsonPrimitive }?.asBoolean == true
            val root =
                try {
                    story.teamStoryJson?.let { com.google.gson.JsonParser.parseString(it) as? JsonObject }
                } catch (_: Exception) {
                    null
                } ?: JsonObject()
            root.add("comment_thread", arr)
            root.addProperty("comment_thread_more", hasMore)
            root.addProperty("comments", arr.count { el -> (el as? JsonObject)?.get("removed")?.asBoolean != true })
            val updated = root.toString()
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
                host.dbHelper.updateStoryTeamStory(story.storyHash, ts)
                host.onStoryStateUpdated(ts, starred = true)
            }
            Toast.makeText(context, ans.message ?: context.getString(R.string.team_board_added), Toast.LENGTH_SHORT).show()
        }
    }
}
