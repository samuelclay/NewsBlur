package com.newsblur.organize.ai

import com.newsblur.R
import com.newsblur.team.TeamActivityText
import com.newsblur.team.TeamReorganizeOutcome
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/**
 * ReorganizeTeamText.kt: every sentence the team's run of Reorganize with AI says in place of a person's own, in the
 * web dialog's words (reader_organizer_ai.js), as [UiText] so the rules run in plain JVM tests. [team] is always the
 * team's name, from the limits' team_name. "You" is the account every answer names (user_id), compared with
 * the people a team's proposal names.
 */
object ReorganizeTeamText {
    /** TEAM_UNDO_DAYS in reader_organizer_ai.js: how long the team's record of an apply is kept for its undo. */
    const val UNDO_DAYS = 7

    /** TEAM_PROPOSAL_DAYS: how long a ready team proposal waits for its choices before it expires. */
    const val PROPOSAL_DAYS = 7

    fun isMe(
        person: ReorganizePerson?,
        userId: Long?,
    ): Boolean = person?.userId != null && person.userId == userId

    // =========
    // = Dates =
    // =========

    /** An ISO date from the server as a time of day in the reader's language and zone (format_time). */
    fun formatTime(
        iso: String?,
        locale: Locale = Locale.getDefault(),
        zone: ZoneId = ZoneId.systemDefault(),
    ): String? {
        val instant = iso?.let { runCatching { Instant.parse(it) }.getOrNull() } ?: return null
        return DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(locale).format(instant.atZone(zone))
    }

    fun isToday(
        iso: String?,
        now: Instant,
        zone: ZoneId = ZoneId.systemDefault(),
    ): Boolean {
        val instant = iso?.let { runCatching { Instant.parse(it) }.getOrNull() } ?: return false
        return instant.atZone(zone).toLocalDate() == now.atZone(zone).toLocalDate()
    }

    // ==========
    // = Set up =
    // ==========

    fun levelText(level: String): UiText =
        if (level == "tidy") UiText.Res(R.string.organize_ai_team_level_tidy_text) else ReorganizeText.levelText(level)

    fun sendsNote(sites: Int): UiText = UiText.Plural(R.plurals.organize_ai_team_sends, sites, listOf(ReorganizeText.count(sites)))

    /** Why a team folder is left out, short for its row (left_out_text). */
    fun leftOutNote(reason: String): UiText =
        UiText.Res(if (reason == "audience") R.string.organize_ai_team_left_out_audience else R.string.organize_ai_team_left_out_read_mode)

    /** The same in full, which the web gives the row as its title and the app reads out with the row. */
    fun leftOutTitle(reason: String): UiText =
        UiText.Res(
            if (reason == "audience") {
                R.string.organize_ai_team_left_out_audience_title
            } else {
                R.string.organize_ai_team_left_out_read_mode_title
            },
        )

    /** Why the team's run can't start now (propose_refusal on Team folders), or null. */
    fun proposeRefusal(
        limits: ReorganizeLimits?,
        sitesSent: Int,
        date: String?,
        team: String,
    ): UiText? {
        if (limits == null) return ReorganizeText.proposeRefusal(null, sitesSent, date)
        if (limits.running) return errorMessage("already_running", team)
        if (limits.remaining <= 0) return ReorganizeText.proposeRefusal(limits, sitesSent, date)
        if (sitesSent == 0) return UiText.Res(R.string.organize_ai_team_nothing_sent)
        return null
    }

    /** "Start a new proposal?" before the team's ready proposal is set aside (set_aside_question). */
    fun setAsideQuestion(
        proposal: ReorganizeProposal,
        userId: Long?,
    ): UiText {
        val madeBy = proposal.team?.madeBy
        return when {
            isMe(madeBy, userId) -> UiText.Res(R.string.organize_ai_team_set_aside_yours)
            madeBy != null -> UiText.Res(R.string.organize_ai_team_set_aside_named, listOf(madeBy.username))
            else -> UiText.Res(R.string.organize_ai_team_set_aside_waiting)
        }
    }

    fun runningBy(person: ReorganizePerson): UiText = UiText.Res(R.string.organize_ai_team_running_by, listOf(person.username))

    // ============
    // = Progress =
    // ============

    /** Who started the team's run on screen, or who asked for its revision and what (progress_starter). */
    fun progressStarter(
        proposal: ReorganizeProposal,
        userId: Long?,
    ): UiText? {
        val team = proposal.team ?: return null
        if (proposal.revises != null) {
            val request = proposal.revisionRequest.orEmpty()
            if (isMe(team.revisedBy, userId)) return UiText.Res(R.string.organize_ai_team_you_asked, listOf(request))
            val reviser = team.revisedBy ?: return null
            return UiText.Res(R.string.organize_ai_team_named_asked, listOf(reviser.username, request))
        }
        if (isMe(team.madeBy, userId)) return UiText.Res(R.string.organize_ai_team_you_started)
        val madeBy = team.madeBy ?: return null
        return UiText.Res(R.string.organize_ai_team_named_started, listOf(madeBy.username))
    }

    // ==========
    // = Review =
    // ==========

    /**
     * Who made the team's proposal and when, and who revised it and when (made_by_sentence). A date today is a time.
     * The first proposal's date is made_date, kept through every revision; a revision stored before it was kept has
     * none, and its line dates only the revision.
     */
    fun madeBy(
        proposal: ReorganizeProposal,
        now: Instant = Instant.now(),
        locale: Locale = Locale.getDefault(),
        zone: ZoneId = ZoneId.systemDefault(),
    ): UiText? {
        val team = proposal.team ?: return null
        val made = team.madeDate ?: if (proposal.revises == null) proposal.createdDate else null
        val maker = team.madeBy?.username

        fun date(iso: String?) = ReorganizeText.formatDate(iso, withTime = false, locale, zone).orEmpty()

        fun time(iso: String?) = formatTime(iso, locale, zone).orEmpty()
        val reviser = team.revisedBy?.username
        if (proposal.revises != null && reviser != null) {
            val revised = team.revisedDate ?: proposal.createdDate
            val revisedToday = isToday(revised, now, zone)
            if (maker != null && made != null) {
                if (isToday(made, now, zone)) {
                    return UiText.Res(R.string.organize_ai_team_made_at_revised_at, listOf(maker, time(made), reviser, time(revised)))
                }
                return if (revisedToday) {
                    UiText.Res(R.string.organize_ai_team_made_on_revised_at, listOf(maker, date(made), reviser, time(revised)))
                } else {
                    UiText.Res(R.string.organize_ai_team_made_on_revised_on, listOf(maker, date(made), reviser, date(revised)))
                }
            }
            if (maker != null) {
                return if (revisedToday) {
                    UiText.Res(R.string.organize_ai_team_made_revised_at, listOf(maker, reviser, time(revised)))
                } else {
                    UiText.Res(R.string.organize_ai_team_made_revised_on, listOf(maker, reviser, date(revised)))
                }
            }
            return if (revisedToday) {
                UiText.Res(R.string.organize_ai_team_revised_at, listOf(reviser, time(revised)))
            } else {
                UiText.Res(R.string.organize_ai_team_revised_on, listOf(reviser, date(revised)))
            }
        }
        if (maker == null || made == null) return null
        return if (isToday(made, now, zone)) {
            UiText.Res(R.string.organize_ai_team_made_at, listOf(maker, time(made)))
        } else {
            UiText.Res(R.string.organize_ai_team_made_on, listOf(maker, date(made)))
        }
    }

    /** "Revised as you asked", naming a teammate who asked, or no one for an account deleted since (fill_revise_box). */
    fun revisedAs(
        proposal: ReorganizeProposal,
        request: String,
        userId: Long?,
    ): UiText {
        val reviser = proposal.team?.revisedBy
        return when {
            proposal.team == null || isMe(reviser, userId) -> UiText.Res(R.string.organize_ai_revised_as, listOf(request))
            reviser != null -> UiText.Res(R.string.organize_ai_team_revised_as_named, listOf(reviser.username, request))
            else -> UiText.Res(R.string.organize_ai_team_revised_as, listOf(request))
        }
    }

    fun changedBy(person: ReorganizePerson): UiText = UiText.Res(R.string.organize_ai_team_changed, listOf(person.username))

    /** A move row's pill: on the team's proposal "Chosen instead", since a teammate may have chosen it (chosen_label). */
    fun pill(
        pill: MovePill,
        folder: UiText?,
        team: Boolean,
    ): UiText? = if (team && pill.code == "chosen") UiText.Res(R.string.organize_ai_team_pill_chosen) else ReorganizeText.pill(pill, folder)

    /** Why an approved folder change won't happen with the other choices, which on a team are everyone's. */
    fun opBlocked(
        blocked: OpBlocked,
        team: Boolean,
    ): UiText =
        when {
            !team || blocked.code in listOf("not_empty", "empty", "name_taken") -> ReorganizeText.opBlocked(blocked)
            blocked.code == "folder_rejected" -> UiText.Res(R.string.organize_ai_team_blocked_rejected)
            else -> UiText.Res(R.string.organize_ai_team_blocked_other)
        }

    /** Why a suggested site can't be added, in the team's applied screen's words on the team's proposal. */
    fun addBlocked(
        code: String,
        team: String?,
    ): UiText =
        when {
            team == null -> ReorganizeText.addBlocked(code)
            code == "folder_rejected" -> UiText.Res(R.string.organize_ai_team_blocked_rejected)
            else -> skipReason(code, team)
        }

    /**
     * How many more sites the team has room for once this apply has run (team_room): the limits' sites_left, the
     * team's, plus what the apply frees, which the review sends as `frees`. An older answer's `room` without `frees`
     * is read as it is. Null for no limit, and for a reader who can't apply.
     */
    fun room(
        suggest: SuggestModule,
        limits: ReorganizeLimits?,
    ): Int? {
        val frees = suggest.frees ?: return suggest.room
        if (limits == null || !limits.canApply) return null
        val left = limits.sitesLeft ?: return null
        return left + frees
    }

    /**
     * One line when the team's room can't take every site set to be added. The room is shared and the app knows only
     * the reader's own sites, so it says what may happen, never what will (suggest_room_sentence).
     */
    fun roomSentence(
        room: Int?,
        adding: Int,
        team: String,
    ): UiText? {
        if (room == null || adding <= room) return null
        if (room == 0) return UiText.Res(R.string.organize_ai_team_no_room, listOf(team))
        return UiText.Plural(R.plurals.organize_ai_team_room, room, listOf(ReorganizeText.count(room), team))
    }

    // ===========
    // = Confirm =
    // ===========

    /**
     * What the confirm screen says before the team's proposal is applied (confirm_team_lines): that it is everyone's
     * on the team with the team's undo, then, when the team's status names one, whose reorganization it ends the undo
     * of. Every line after the first is a warning.
     */
    fun confirmLines(
        team: String,
        superseded: ReorganizeSupersededUndo?,
        userId: Long?,
        locale: Locale = Locale.getDefault(),
        zone: ZoneId = ZoneId.systemDefault(),
    ): List<UiText> {
        val everyone = UiText.Plural(R.plurals.organize_ai_team_confirm_undo_days, UNDO_DAYS, listOf(ReorganizeText.count(UNDO_DAYS), team))
        val lines = mutableListOf<UiText>(everyone)
        if (superseded != null) {
            val date = ReorganizeText.formatDate(superseded.date, withTime = false, locale, zone).orEmpty()
            val appliedBy = superseded.appliedBy
            lines +=
                when {
                    isMe(appliedBy, userId) -> UiText.Res(R.string.organize_ai_team_superseded_yours, listOf(date))
                    appliedBy != null -> UiText.Res(R.string.organize_ai_team_superseded_named, listOf(appliedBy.username, date))
                    else -> UiText.Res(R.string.organize_ai_team_superseded, listOf(date))
                }
        }
        return lines
    }

    /** The apply was refused for choices a teammate changed since the screen drew them (redraw_changed_choices). */
    fun changedSince(
        decidedBy: ReorganizePerson?,
        userId: Long?,
    ): UiText =
        if (decidedBy != null && !isMe(decidedBy, userId)) {
            UiText.Res(R.string.organize_ai_team_changed_since_named, listOf(decidedBy.username))
        } else {
            UiText.Res(R.string.organize_ai_team_error_decisions_changed)
        }

    // ===========
    // = Applied =
    // ===========

    /** Who applied the team's proposal and when (make_team_applied_screen), or null without a date. */
    fun appliedBy(
        proposal: ReorganizeProposal,
        userId: Long?,
    ): UiText? {
        val date = ReorganizeText.formatDate(proposal.appliedDate, withTime = true) ?: return null
        val appliedBy = proposal.team?.appliedBy
        return when {
            isMe(appliedBy, userId) -> UiText.Res(R.string.organize_ai_team_you_applied, listOf(date))
            appliedBy != null -> UiText.Res(R.string.organize_ai_team_applied_by, listOf(appliedBy.username, date))
            else -> UiText.Res(R.string.organize_ai_applied_on, listOf(date))
        }
    }

    /** Why the team's apply skipped a change (skip_reason on the team's proposal), some said of the team. */
    fun skipReason(
        reason: String?,
        team: String,
    ): UiText =
        when (reason) {
            "locked" -> UiText.Res(R.string.organize_ai_team_reason_locked)
            "folder_rejected" -> UiText.Res(R.string.organize_ai_team_blocked_rejected)
            "already_subscribed" -> UiText.Res(R.string.organize_ai_team_reason_already_subscribed)
            "site_limit" -> UiText.Res(R.string.organize_ai_team_reason_site_limit, listOf(team))
            "unavailable" -> UiText.Res(R.string.organize_ai_team_reason_unavailable)
            else -> ReorganizeText.skipReason(reason)
        }

    fun undoUntil(date: String): UiText = UiText.Res(R.string.team_activity_reorganize_undo_until, listOf(date))

    /** What Undo asks first on the team's proposal, the team dialog's Activity's words: a title, then its sentence. */
    fun undoQuestion(team: String): List<UiText> =
        listOf(
            UiText.Res(R.string.team_activity_reorganize_undo_question, listOf(team)),
            UiText.Res(R.string.team_activity_reorganize_undo_question_text),
        )

    // ==========
    // = Undone =
    // ==========

    /** Who undid the team's proposal and when (undone_by_sentence), or null once the summary no longer says. */
    fun undoneBy(
        proposal: ReorganizeProposal,
        userId: Long?,
    ): UiText? {
        val team = proposal.team ?: return null
        val date = ReorganizeText.formatDate(team.undoneDate, withTime = true) ?: return null
        return when {
            isMe(team.undoneBy, userId) -> UiText.Res(R.string.organize_ai_team_you_undid, listOf(date))
            team.undoneBy != null -> UiText.Res(R.string.organize_ai_team_undid, listOf(team.undoneBy.username, date))
            else -> UiText.Res(R.string.organize_ai_team_undone_on, listOf(date))
        }
    }

    /**
     * What the team's undo put back and left, in the team dialog's Activity's words (TeamActivityText.kt
     * reorganizeUndoLines, the web's team_reorganize.js undo_lines), as the Reorganize screens draw text.
     */
    fun undoLines(outcome: TeamReorganizeOutcome): List<UiText> =
        TeamActivityText.reorganizeUndoLines(outcome).map { sentence ->
            val values =
                sentence.args.map { arg ->
                    when (arg) {
                        is TeamActivityText.Arg.Text -> arg.value
                        is TeamActivityText.Arg.Number -> ReorganizeText.count(arg.value)
                        else -> ""
                    }
                }
            if (sentence.plural != 0) UiText.Plural(sentence.plural, sentence.quantity, values) else UiText.Res(sentence.text, values)
        }

    // ==========
    // = Errors =
    // ==========

    /**
     * A refusal or run error on the team's run in words (error_message, the contract's section 4), the team's where
     * they differ from a person's own, never the code itself.
     */
    fun errorMessage(
        code: String?,
        team: String,
    ): UiText =
        when (code) {
            "not_allowed" -> UiText.Res(R.string.organize_ai_team_error_not_allowed)
            "team_inactive" -> UiText.Res(R.string.organize_ai_team_error_inactive, listOf(team))
            "team_moving" -> UiText.Res(R.string.organize_ai_team_error_moving, listOf(team))
            "proposal_waiting" -> UiText.Res(R.string.organize_ai_team_error_waiting)
            "daily_revisions" -> UiText.Res(R.string.organize_ai_team_error_daily_revisions)
            "invalid_decisions" -> UiText.Res(R.string.organize_ai_team_error_invalid_decisions)
            "proposal_expired" ->
                UiText.Plural(R.plurals.organize_ai_team_error_expired, PROPOSAL_DAYS, listOf(ReorganizeText.count(PROPOSAL_DAYS)))
            "decisions_changed" -> UiText.Res(R.string.organize_ai_team_error_decisions_changed)
            "proposal_outdated" -> UiText.Res(R.string.organize_ai_team_error_outdated)
            "undo_not_found" -> UiText.Res(R.string.organize_ai_team_error_undo_not_found)
            "already_undone" -> UiText.Res(R.string.organize_ai_team_error_already_undone)
            "undo_expired" -> UiText.Plural(R.plurals.organize_ai_error_expired, UNDO_DAYS, listOf(ReorganizeText.count(UNDO_DAYS)))
            "handed_over" -> UiText.Res(R.string.organize_ai_team_error_handed_over)
            "superseded" -> UiText.Res(R.string.organize_ai_team_error_superseded)
            "nothing_to_organize" -> UiText.Res(R.string.organize_ai_team_error_nothing_to_organize)
            "already_running" -> UiText.Res(R.string.organize_ai_team_error_already_running)
            "invalid_locks", "locks_failed" -> UiText.Res(R.string.organize_ai_team_error_locks_failed)
            "model_declined" -> UiText.Res(R.string.organize_ai_team_error_model_declined)
            else -> ReorganizeText.errorMessage(code)
        }

    /** Why the team's run failed, its proposal's `error` (run_error_message, the contract's section 5). */
    fun runErrorMessage(
        code: String?,
        proposal: ReorganizeProposal,
        team: String,
        userId: Long?,
    ): UiText {
        val days = ReorganizeText.count(PROPOSAL_DAYS)
        return when (code) {
            "proposal_expired" -> {
                val date = ReorganizeText.formatDate(proposal.createdDate, withTime = false).orEmpty()
                val madeBy = proposal.team?.madeBy
                when {
                    isMe(madeBy, userId) -> UiText.Plural(R.plurals.organize_ai_team_run_expired_yours, PROPOSAL_DAYS, listOf(days, date))
                    madeBy != null ->
                        UiText.Plural(R.plurals.organize_ai_team_run_expired_named, PROPOSAL_DAYS, listOf(days, madeBy.username, date))
                    else -> UiText.Plural(R.plurals.organize_ai_team_run_expired, PROPOSAL_DAYS, listOf(days, date))
                }
            }
            "not_started" -> UiText.Res(R.string.organize_ai_team_run_not_started)
            "not_queued" -> UiText.Res(R.string.organize_ai_team_run_not_queued)
            "not_allowed" -> UiText.Res(R.string.organize_ai_team_run_not_allowed)
            "team_inactive" -> UiText.Res(R.string.organize_ai_team_run_inactive)
            "team_moving" -> UiText.Res(R.string.organize_ai_team_run_moving)
            else -> errorMessage(code, team)
        }
    }
}
